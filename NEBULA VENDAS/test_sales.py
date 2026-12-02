import sqlite3
import unittest
from datetime import date
from pathlib import Path

import app
import sales


class StoreTest(unittest.TestCase):
    def test_sale_and_competing_carts(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.executescript(Path(app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        db.executescript("""
            INSERT INTO users(name,role,secret) VALUES('Ana','admin','x'),('Bia','admin','x');
            INSERT INTO refs(code,description,amount) VALUES('R1','Bolsa',2300);
            INSERT INTO variants(ref,size,color,name) VALUES(1,'','P','Preta');
            INSERT INTO units(variant,amount,dest,direct_by) VALUES(1,2300,1,1);
        """)
        ana,bia=db.execute("SELECT * FROM users").fetchall()
        def run(user,action,**p):
            with db:return app.mutate(db,user,action,p)
        run(ana,"customer_create",name="Cliente")
        profile=dict(ana,csrf="test")
        shop_page=app.Screens(db,profile,"loja",{"modo":"promissoria"},(app.NAV,app.METRICS,app.br)).render()
        self.assertIn('data-first-unit="1"',shop_page)
        self.assertIn('id="shop-gallery"',shop_page)
        with self.assertRaises(ValueError):
            run(dict(ana,role="operador",grants="loja cart_add"),"cart_add",customer="1",unit="1")
        run(ana,"cart_add",customer="1",unit="1")
        run(bia,"cart_start",customer="1")
        def add(u):run(u,"cart_add",unit="1",revision=sales.get_cart(db,u["id"])["revision"])
        with self.assertRaises(ValueError):add(bia)
        with self.assertRaises(ValueError):run(bia,"stock_exit",id="1",reason="Saída")
        run(ana,"cart_remove",unit="1",revision=sales.get_cart(db,1)["revision"])
        add(bia)
        run(bia,"cart_cancel",revision=sales.get_cart(db,2)["revision"])
        run(bia,"cart_start",customer="1")
        add(ana)
        sale=dict(revision=sales.get_cart(db,1)["revision"],due=date.today().isoformat(),pieces="1")
        with self.assertRaises(ValueError):run(dict(ana,role="operador",grants="loja cart_add"),"note_sell",**sale)
        run(ana,"count_start")
        with self.assertRaisesRegex(ValueError,"congelado"):run(ana,"note_sell",**sale)
        db.execute("UPDATE inventories SET closed=CURRENT_TIMESTAMP")
        run(ana,"note_sell",**sale)
        with self.assertRaises(ValueError):run(ana,"note_sell",**sale)
        with self.assertRaises(ValueError):run(bia,"note_sell",**{**sale,"revision":sales.get_cart(db,2)["revision"]})
        self.assertEqual(tuple(db.execute("SELECT customer,total FROM notes_sales").fetchone()),(1,2300))
        self.assertEqual(db.execute(app.METRICS["estoque"][1]).fetchone()[0],0)
        self.assertEqual(db.execute("SELECT count(*) FROM stock_exits").fetchone()[0],1)
        for keys,visible in (("clientes customer_history",True),("clientes",False)):
            profile=dict(ana,csrf="test",role="operador",grants=keys)
            page=app.Screens(db,profile,"clientes",{"cliente":"1"},(app.NAV,app.METRICS,app.br)).render()
            self.assertEqual("Promissória #1" in page,visible)
