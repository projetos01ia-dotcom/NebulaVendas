import io
import sqlite3
import unittest
from pathlib import Path
from zipfile import ZipFile

import app
import reports
from access import ALL
from report_exports import excel, pdf

class ReportsTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript(Path(app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.executescript("""
            INSERT INTO users(name,secret,role) VALUES ('Ana','x','admin');
            INSERT INTO suppliers(name) VALUES ('Qualificação');
            INSERT INTO refs(code,description,kind,amount) VALUES ('3759','Bolsa','UN',1000);
            INSERT INTO variants(ref,size,color,name) VALUES (1,'','13N','Preto');
            INSERT INTO dests(name) VALUES ('Doação');
            INSERT INTO lots(supplier,creator,created) VALUES (1,1,'2025-05-02 12:00:00'),(1,1,'2025-05-04 12:00:00');
            INSERT INTO units(lot,variant,dest,amount) VALUES (1,1,1,1000),(1,1,2,2000);
        """)

    def test_stock_balance_and_turnover(self):
        db=self.db
        db.executescript("""
            UPDATE lots SET phase='Conclusão' WHERE id=1;
            INSERT INTO groups_(supplier,name) VALUES(1,'Usados');
            INSERT INTO prices(grp,code,amount,barcode) VALUES(1,'US10',1000,'123');
            UPDATE units SET price=1 WHERE id=1;
            INSERT INTO units(variant,amount,dest) VALUES(1,1000,1);
            INSERT INTO units(lot,variant,amount,dest) VALUES(2,1,1000,1);
            INSERT INTO stock_exits VALUES(1,'Venda');
        """)
        for mid in reports.STOCK_MODELS:
            data=reports.stock_snapshot(db,mid,{},True)
            self.assertTrue(pdf(data).startswith(b"%PDF"))
            with ZipFile(io.BytesIO(excel(data))) as workbook:self.assertIsNone(workbook.testzip())
            self.assertIn("3759",reports.preview(data,"test",ALL,"1","detalhes"))
            self.assertIn("Fornecedores por valor de entrada" if mid=="valuation" else "Referências com mais",reports.preview(data,"test",ALL,"1","dashboard"))
            with self.assertRaises(ValueError):reports.save(db,{"id":1},"report_run",{"model":mid},{"report_run"})
        db.execute("ALTER TABLE lots ADD COLUMN approved_at TEXT")
        db.execute("UPDATE lots SET approved_at='2025-05-05 12:00:00' WHERE id=1")
        values=reports.stock_snapshot(db,"valuation",{"start":"2025-05-05","end":"2025-05-05","supplier":"1"},True)
        self.assertEqual(values["money_metrics"],{"Valor em estoque":0,"Valor das entradas":1000,"Valor das baixas":1000})
        self.assertEqual(values["rows"][0][-6:],[1,1,0,1000,1000,0])
        self.assertEqual(reports.stock_snapshot(db,"valuation",{"end":"2025-05-04"},True)["rows"],[])
        stock=reports.stock_snapshot(db,"stock",{},True)
        self.assertEqual(stock["metrics"]["Peças em estoque"],1)
        self.assertEqual(stock["rows"][0][4],"Entrada direta")
        movement=reports.stock_snapshot(db,"movements",{"supplier":"1","price":"US10"},True)
        self.assertEqual(movement["rows"][0][4:],["Qualificação","US10",1,1,2])
        self.assertEqual(movement["metrics"]["Movimentações"],2)

    def test_sales_reports(self):
        self.db.executescript("""
            INSERT INTO customers(name) VALUES('Cliente');
            INSERT INTO notes_sales(customer,operator_name,created,due,total)
              VALUES(1,'Ana','2025-05-02 12:00:00','2025-06-01',3000),
                    (1,'Ana','2025-06-02 12:00:00','2025-07-01',1200);
            INSERT INTO notes_items VALUES(1,1,'3759 · Bolsa','US10',1000),
                                         (1,2,'3759 · Bolsa','US20',2000),
                                         (2,15,'999 · Cinto','US12',1200);
        """)
        for mid in reports.sales_reports.MODELS:
            fields={"model":mid,"chart":"on"}
            with self.assertRaises(ValueError):
                reports.save(self.db,{"id":1},"report_run",fields,{"report_run","report_charts"})
            token=reports.save(self.db,{"id":1},"report_run",fields,ALL).split("=")[1]
            with self.assertRaises(ValueError):reports.load(self.db,1,token,{"report_run"})
            data=reports.load(self.db,1,token,ALL)
            self.assertEqual(data["money_metrics"]["Faturamento"],4200)
            self.assertEqual(data["metrics"],{"Vendas":2,"Peças vendidas":3})
            first=data["indicators"][0]
            expected="05/2025" if mid=="sales_revenue" else "Qualificação"
            self.assertIn([expected,1,2,3000],first["values"])
            self.assertIn(expected,reports.preview(data,token,ALL,"1","indicador-1"))
            with ZipFile(io.BytesIO(excel(data))) as book:
                self.assertEqual(len([k for k in book.namelist() if k.startswith("xl/charts/chart")]),len(data["indicators"]))
            self.assertTrue(pdf(data).startswith(b"%PDF"))
        fields.update(start="2025-06-01",ref="999")
        token=reports.save(self.db,{"id":1},"report_run",fields,ALL).split("=")[1]
        data=reports.load(self.db,1,token,ALL)
        self.assertEqual(data["money_metrics"]["Faturamento"],1200)
        self.assertEqual(data["rows"][0][5],"Origem não registrada")

    def test_snapshot_filters_and_exports(self):
        fields=dict(model="base",start="2025-05-02",end="2025-05-02",supplier="1",dest="2",ref="3759",chart="on")
        user=dict(id=1,role="admin")
        app.mutate(self.db,user,"report_save",{**fields,"name":"Doações"})
        self.assertEqual(reports.model(self.db,1)[1]["dest"],"2")
        token=app.mutate(self.db,user,"report_run",fields).split("=")[1]
        self.db.execute("UPDATE units SET amount=0")
        data=reports.load(self.db,1,token,ALL)
        self.assertEqual((data["lots"],data["pieces"],data["total"]),(1,1,0))
        self.assertFalse(reports.load(self.db,1,token,{"report_run"})["charts"])
        with self.assertRaises(ValueError):reports.load(self.db,2,token,ALL)
        with ZipFile(io.BytesIO(excel(data))) as workbook:
            self.assertIsNone(workbook.testzip())
            self.assertIn("xl/charts/chart2.xml",workbook.namelist())
        self.assertTrue(pdf(data).startswith(b"%PDF-"))
        self.assertEqual(reports.capture(self.db,{},"Geral",False)["lots"],2)
        empty=reports.capture(self.db,{"ref":"inexistente"},"Vazio",True)
        self.assertEqual(empty["rows"],[])
        self.assertTrue(pdf(empty).startswith(b"%PDF-"))
