from datetime import date
import sqlite3
import unittest

import app
import sales


class OrdersFinanceTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript((app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.executescript("""
            INSERT INTO users(name,role,secret) VALUES('Ana','admin','x'),('Eva','admin','x');
            INSERT INTO customers(name) VALUES('Cliente');
            INSERT INTO refs(code,description,amount) VALUES('A1','Bolsa',1000);
            INSERT INTO variants(ref,size,color,name) VALUES(1,'','P','Preta');
            INSERT INTO units(variant,amount,dest,direct_by) VALUES(1,1000,1,1);
        """)
        self.admin=dict(id=1,name="Ana",role="admin",csrf="test")

    def perform(self,action,user=None,**params):
        with self.db:return app.mutate(self.db,user or self.admin,action,params)

    def screen(self,page,query):
        return app.Screens(self.db,self.admin,page,query,(app.NAV,app.METRICS,app.br)).render()

    def test_order_reservation_and_checkout(self):
        self.assertIn('data-first-unit="1"',self.screen("pedidos",{}))
        self.perform("order_add",unit="1",customer="1")
        rev=sales.get_cart(self.db,1)["revision"]
        other=dict(self.admin,id=2,name="Eva")
        with self.assertRaises(ValueError):self.perform("cart_add",other,unit="1",customer="1")
        params=dict(revision=rev,pieces="1",method="Pix",due=date.today().isoformat())
        with self.assertRaises(ValueError):self.perform("note_sell",**params)
        with self.assertRaises(ValueError):self.perform("order_finish",dict(self.admin,role="operador",grants="pedidos"),**params)
        self.assertEqual(self.perform("order_finish",**params),"/pedidos?pedido=1")
        with self.assertRaises(ValueError):self.perform("order_finish",**params)
        self.assertIn("Cliente",self.screen("pedidos",{"pedido":"1"}))
        self.assertIn("Pedido · Pix",self.screen("clientes",{"cliente":"1"}))
        self.assertEqual(self.db.execute("SELECT reason FROM stock_exits").fetchone()[0],"Pedido #1")
        self.assertEqual(self.db.execute("SELECT count(*) FROM payable_bills").fetchone()[0],0)
        self.assertEqual(tuple(self.db.execute("SELECT sale,debtor,method FROM receivable_bills").fetchone()),(1,"Cliente","Pix"))
        self.assertIn("Pedido #1",self.screen("receber",{}))

    def test_receivables_note_and_manual_installments(self):
        self.perform("cart_add",unit="1",customer="1")
        self.perform("note_sell",revision=sales.get_cart(self.db,1)["revision"],due=date.today().isoformat(),pieces="1")
        self.assertEqual(tuple(self.db.execute("SELECT description,method FROM receivable_bills").fetchone()),("Venda por promissória #1","A combinar"))
        params=dict(token="b"*32,customer="1",description="Serviço",amount="50,01",parts="2",due="2026-01-31",method="Pix")
        self.perform("receivable_create",**params)
        self.perform("receivable_create",**params)
        self.assertEqual([tuple(r) for r in self.db.execute("SELECT amount,due FROM receivable_parts WHERE bill=2 ORDER BY seq")],[(2501,"2026-01-31"),(2500,"2026-02-28")])
        receipt=dict(id="2",balance="2501",amount="5,01",paid=date.today().isoformat(),method="Dinheiro")
        with self.assertRaises(ValueError):
            self.perform("receivable_receive",dict(self.admin,role="operador",grants="receber payable_pay"),**receipt)
        self.perform("receivable_receive",**receipt)
        with self.assertRaises(ValueError):self.perform("receivable_receive",**receipt)
        with self.assertRaises(ValueError):self.perform("receivable_cancel",id="2",balance="2000",confirm="sim")
        self.perform("receivable_defer",id="2",balance="2000",previous="2026-01-31",due="2027-01-31",reason="Acordo")
        self.perform("receivable_receive",**dict(receipt,balance="2000",amount="20"))
        self.perform("receivable_cancel",id="3",balance="2500",confirm="sim")
        page=self.screen("receber",{"parcela":"2","situacao":"Recebida"})
        self.assertIn("Dinheiro",page)
        self.assertIn("Valor recebido",page)
        self.assertEqual(self.db.execute("SELECT count(*) FROM payable_payments").fetchone()[0],0)

    def test_installments_partial_and_duplicate_payment(self):
        params=dict(token="a"*32,creditor="Transporte",description="Frete",amount="100,00",
                    parts="3",due="2026-01-31",method="Boleto")
        self.perform("payable_create",**params)
        self.perform("payable_create",**params)
        rows=self.db.execute("SELECT amount,due FROM payable_parts ORDER BY seq").fetchall()
        self.assertEqual([tuple(r) for r in rows],[(3334,"2026-01-31"),(3333,"2026-02-28"),(3333,"2026-03-31")])
        pay=dict(id="1",balance="3334",amount="10",method="Pix",paid=date.today().isoformat())
        with self.assertRaises(ValueError):self.perform("payable_pay",dict(self.admin,role="operador",grants="pagar"),**pay)
        self.perform("payable_pay",**pay)
        with self.assertRaises(ValueError):self.perform("payable_pay",**pay)
        with self.assertRaises(ValueError):self.perform("payable_cancel",id="1",balance="2334",confirm="sim")
        self.perform("payable_defer",id="1",balance="2334",previous="2026-01-31",due="2027-01-01",reason="Acordo")
        self.perform("payable_pay",**dict(pay,balance="2334",amount="23,34"))
        self.perform("payable_cancel",id="2",balance="3333",confirm="sim")
        html=self.screen("pagar",{"situacao":"Paga","parcela":"1"})
        self.assertIn("Frete",html)
        self.assertIn("Pix",html)
        self.assertNotIn("Registrar pagamento</button>",html)
