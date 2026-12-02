import json
import sqlite3
import unittest
from datetime import date

import app
import ecommerce


class StorefrontTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript((app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.executescript("""
          INSERT INTO users(name,role,secret) VALUES('Ana','admin','x');
          INSERT INTO refs(code,description,amount) VALUES('R1','Bolsa',2300);
          INSERT INTO variants(ref,size,color,name) VALUES(1,'M','P','Preta');
          INSERT INTO units(variant,amount,dest,direct_by) VALUES(1,2300,1,1);
        """)
        self.admin=dict(id=1,name="Ana",role="admin",csrf="test")
        self.product=dict(ref="1",price="",discount="10",category="Bolsas",copy="Couro",published="on")
        self.cart=dict(request="1"*32,items=json.dumps([[1,1840,1]]),name="Cliente",contact="123456789",method="Pix",address="Retirada")
        self.token="2"*48

    def test_site_sections_save_independently(self):
        appearance=dict(section="appearance",surface="Vidro",accent="#334455",typeface="Contemporânea",cards="Reto")
        app.mutate(self.db,self.admin,"web_settings",appearance)
        identity=dict(section="identity",brand="Minha loja",headline="Coleção de verão",m0="on")
        app.mutate(self.db,self.admin,"web_settings",identity)
        cfg=ecommerce.config(self.db)
        self.assertEqual(cfg["accent"],"#334455")
        self.assertEqual(cfg["methods"],["Pix"])
        app.mutate(self.db,self.admin,"web_settings",dict(appearance,surface="Salmão"))
        self.assertEqual(ecommerce.config(self.db)["brand"],"Minha loja")
        html=ecommerce.store(self.db,{},self.token,app.br)
        self.assertIn('data-typeface="Contemporânea" data-cards="Reto" data-surface="Salmão"',html)
        page=app.Screens(self.db,self.admin,"meusite",{},(app.NAV,app.METRICS,app.br)).render()
        for title in ("Identidade e atendimento","Personalização do site"):
            self.assertIn('<details class="box"><summary>'+title+'</summary>',page)

    def test_sale_from_public_catalog(self):
        self.assertFalse(list(ecommerce.catalog(self.db)))
        app.mutate(self.db,self.admin,"web_product",self.product)
        today=date.today().isoformat()
        app.mutate(self.db,self.admin,"web_campaign",dict(title="Especial",starts=today,ends=today,discount="20",active="on",category="Bolsas"))
        html=ecommerce.store(self.db,{},self.token,app.br)
        self.assertIn("Especial",html)
        self.assertIn('data-price="1840"',html)
        with self.assertRaises(ValueError):
            ecommerce.checkout(self.db,dict(self.cart,items="[[1,1,1]]"),self.token)
        with self.db:sid=ecommerce.checkout(self.db,self.cart,self.token)
        with self.db:self.assertEqual(ecommerce.checkout(self.db,self.cart,self.token),sid)
        self.assertEqual(tuple(self.db.execute("SELECT total,operator_name FROM notes_sales").fetchone()),(1840,"Loja online"))
        self.assertEqual(self.db.execute("SELECT amount FROM receivable_parts").fetchone()[0],1840)
        self.assertFalse(list(ecommerce.catalog(self.db)))
        self.assertIn(f"Pedido #{sid} confirmado",ecommerce.store(self.db,{"confirmado":str(sid)},self.token,app.br))
        self.assertNotIn("data-confirmed",ecommerce.store(self.db,{"confirmado":str(sid)},"outro",app.br))
        detail=app.Screens(self.db,self.admin,"pedidos",{"pedido":str(sid)},(app.NAV,app.METRICS,app.br)).render()
        self.assertIn("Retirada",detail)

    def test_permissions_and_reserved_stock(self):
        user=dict(self.admin,role="operador",grants="vitrine")
        with self.assertRaises(ValueError):app.mutate(self.db,user,"web_product",self.product)
        app.mutate(self.db,self.admin,"web_product",self.product)
        app.mutate(self.db,self.admin,"customer_create",dict(name="Outro"))
        app.mutate(self.db,self.admin,"cart_add",dict(customer="1",unit="1"))
        self.assertFalse(list(ecommerce.catalog(self.db)))
