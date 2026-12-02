import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import app
import dashboard
from screens import Screens

class StockFlow(unittest.TestCase):
    def test_independent_units_and_review(self):
        with tempfile.TemporaryDirectory() as temp:
            old = app.DATABASE
            self.addCleanup(setattr, app, "DATABASE", old)
            app.DATABASE = str(Path(temp) / "test.sqlite3")
            app.initialize()
            with closing(app.db()) as db, db:
                for name in ("Ana","Bia"):
                    app.create_user(db,{"name":name,"pw":"tested123","role":"admin"})
                ana,bia = db.execute("SELECT *, 'x' AS csrf FROM users ORDER BY id").fetchall()
                def run(action,user=ana,**fields):
                    return app.mutate(db,user,action,fields)
                run("supplier",name="Qualificação")
                run("group",supplier="1",name="Avarias")
                run("price",grp="1",code="AV10",amount="10")
                run("supplier",name="Devolução")
                run("group",supplier="2",name="Outros")
                run("price",grp="2",code="DV20",amount="20",barcode="000123")
                run("ref",code="CM149",description="Cinto",kind="GRD",amount="65")
                run("variant",ref="1",size="P",color="001",name="Canvas")
                run("lot",supplier="1")
                with self.assertRaises(ValueError):
                    run("item",lot="1",price="2",variant="1",qty="2")
                run("item",lot="1",variant="1",qty="2")
                run("advance",lot="1",pw="tested123")
                with self.assertRaises(ValueError):
                    run("accept",lot="1")
                run("user",name="Caio",pw="tested123",perm_accept="on",perm_assign="on")
                caio=db.execute("SELECT *, 'x' AS csrf FROM users WHERE name='Caio'").fetchone()
                with self.assertRaises(ValueError):
                    run("direct",caio,variant="1",qty="1")
                with self.assertRaises(ValueError):
                    Screens(db,caio,"usuarios",{},(app.NAV,app.METRICS,app.br)).render()
                html=Screens(db,caio,"lotes",{"id":"1"},(app.NAV,app.METRICS,app.br)).render()
                self.assertIn("CM149 · 2 un.",html)
                self.assertIn('name="unit_2"',html)
                with self.assertRaises(ValueError):
                    run("assign",ana,lot="1",unit_1="1")
                run("accept",caio,lot="1",unit_1="1",unit_2="")
                self.assertEqual(db.execute("SELECT dest FROM units WHERE id=1").fetchone()[0],1)
                run("permissions",uid=str(caio["id"]),perm_lotes="on")
                caio=db.execute("SELECT * FROM users WHERE id=?",(caio["id"],)).fetchone()
                with self.assertRaises(ValueError):
                    run("assign",caio,lot="1",unit_2="2")
                with self.assertRaises(ValueError):
                    run("finish",lot="1",pw="tested123")
                run("assign",lot="1",unit_1="1",unit_2="2")
                count = lambda: db.execute(app.METRICS["estoque"][1]).fetchone()[0]
                self.assertEqual(count(),0)
                self.assertIsNone(db.execute("SELECT price FROM units WHERE id=1").fetchone()[0])
                fields=dict(lot="1",pw="tested123",dest_1="1",dest_2="2",price_1="1",price_2="2")
                with self.assertRaises(ValueError):
                    run("finish",bia,**fields)
                del fields["price_2"]
                run("finish",bia,**fields)
                self.assertEqual(count(),0)
                self.assertEqual(db.execute("SELECT phase FROM lots").fetchone()[0],"Revisão")
                with self.assertRaises(ValueError):
                    run("approve",caio,lot="1",pw="tested123")
                with self.assertRaises(ValueError):
                    run("approve",ana,lot="1",pw="incorreta")
                db.execute("UPDATE users SET role='operador', grants='lotes' WHERE id=?",(ana["id"],))
                creator=db.execute("SELECT * FROM users WHERE id=?",(ana["id"],)).fetchone()
                balance=lambda: tuple(dashboard.stock_value(db))
                self.assertEqual(balance(),(0,0,0))
                run("approve",creator,lot="1",pw="tested123")
                with self.assertRaises(ValueError):
                    run("approve",bia,lot="1",pw="tested123")
                self.assertEqual(count(),1)
                self.assertEqual(db.execute("SELECT amount FROM units WHERE dest=1").fetchone()[0],1000)
                for page in app.NAV:
                    screen=Screens(db,ana,page,{},(app.NAV,app.METRICS,app.br)).render()
                    self.assertIn(app.NAV[page][1],screen)
                    if page=="produtos":
                        self.assertIn("produto=1",screen)
                        self.assertIn("LT-0001",Screens(db,ana,page,{"produto":"1"},(app.NAV,app.METRICS,app.br)).render())
                run("direct",variant="1",qty="1")
                self.assertEqual(count(),2)
                def products(query):
                    return Screens(db,ana,"produtos",query,(app.NAV,app.METRICS,app.br)).produtos()
                result=products({"busca":"av10","valor":"code:AV10","produto":"1"})
                self.assertIn("CM149 · Cinto · 1 un.",result)
                self.assertIn("Código de valor: AV10",result)
                self.assertIn("valor=code%3AAV10",result)
                self.assertIn("Sem código × 1",products({"valor":"none"}))
                self.assertIn("fornecedor=1",products({"busca":"cinto","valor":"code:AV10","fornecedor":"1"}))
                self.assertIn("Sem código × 1",products({"fornecedor":"direct"}))
                self.assertIn("Nenhuma peça encontrada",products({"fornecedor":"2","valor":"code:AV10"}))
                self.assertIn("Nenhuma peça encontrada",products({"busca":"inexistente"}))
                run("delete",table="units",id="3")
                self.assertEqual(count(),1)

                run("direct",variant="1",qty="1")
                self.assertEqual(balance(),(1000,6500,1))
                db.execute("UPDATE variants SET amount=4500 WHERE id=1")
                self.assertEqual(balance(),(1000,4500,1))
                cycles=db.execute("SELECT count(DISTINCT cycle) FROM piece_trace WHERE unit=3").fetchone()[0]
                self.assertEqual(cycles,2)
                with self.assertRaises(ValueError):
                    run("stock_exit",caio,id="1",reason="Expedição")
                run("stock_exit",bia,id="1",reason="Expedição")
                with self.assertRaises(ValueError):
                    run("stock_exit",bia,id="1",reason="Expedição")
                self.assertEqual(count(),1)
                self.assertEqual(balance(),(0,0,0))
                trace=Screens(db,bia,"logs",{"modo":"rastreio","peca":"1"},(app.NAV,app.METRICS,app.br)).render()
                self.assertIn("Saída: Expedição",trace)
                self.assertIn("AV10",trace)
                self.assertIn("Qualificação",trace)
                self.assertNotIn("tested123",trace)
                reader=dict(bia,role="operador",grants="logs")
                with self.assertRaises(ValueError):
                    Screens(db,reader,"logs",{"modo":"rastreio"},(app.NAV,app.METRICS,app.br)).render()

if __name__=="__main__":unittest.main()
