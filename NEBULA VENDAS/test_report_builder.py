import io
import json
import sqlite3
import unittest
from zipfile import ZipFile
import app
import reports
import report_builder as builder
from access import ALL
from report_exports import excel,pdf


class ReportBuilderTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript((app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.executescript("""
            INSERT INTO users(name,secret,role) VALUES('Ana','x','admin'),('Bia','x','operador');
            INSERT INTO customers(name) VALUES('Cliente');
            INSERT INTO notes_sales(customer,operator_name,created,due,total) VALUES
            (1,'Ana','2025-01-02','2025-02-01',1234),(1,'Ana','2025-01-12','2025-02-01',1000);
        """)
        self.user=dict(id=1,role="admin",csrf="x",name="Ana")
        self.cfg=dict(source="sales",columns=["c1"],metric="c5",rules=[dict(field="c5",op="ge",value="10,00")],
                      grouped=True,grain="month",name="Receita mensal",charts=["c3"])

    def run_action(self,action):
        return reports.save(self.db,self.user,action,{"builder":json.dumps(self.cfg)},ALL)

    def test_snapshot_presets_history_and_permissions(self):
        self.run_action("report_save")
        token=self.run_action("report_run").split("=")[1]
        self.db.execute("DELETE FROM notes_sales")
        result=reports.load(self.db,1,token,ALL)
        self.assertEqual(result["rows"],[["2025-01",2234]])
        self.assertTrue(pdf(result).startswith(b"%PDF"))
        with ZipFile(io.BytesIO(excel(result))) as workbook:self.assertIn("xl/charts/chart1.xml",workbook.namelist())
        for uid,permissions in ((2,ALL),(1,ALL-{"report_sales"})):
            with self.assertRaises(ValueError):reports.load(self.db,uid,token,permissions)
        screen=app.Screens(self.db,self.user,"criar_relatorios",{"recuperar":token},(app.NAV,app.METRICS,app.br))
        self.assertIn("Reutilizar filtros",builder.editor(screen))
        self.db.execute("UPDATE report_history SET created=datetime('now','-7 days')")
        self.assertNotIn("Reutilizar filtros</a>",builder.editor(screen))
        with self.assertRaises(ValueError):reports.load(self.db,1,token,ALL)
        self.assertEqual(self.db.execute("SELECT count(*) FROM builder_presets").fetchone()[0],1)

    def test_standard_runs_stay_outside_creator_history(self):
        token=reports.save(self.db,self.user,"report_run",{"model":"base"},ALL).split("=")[1]
        self.assertIsNone(self.db.execute("SELECT token FROM report_history WHERE token=?",(token,)).fetchone())
        self.db.execute("INSERT INTO report_history(token,created) VALUES(?,datetime('now','-8 days'))",(token,))
        screen=app.Screens(self.db,self.user,"criar_relatorios",{},(app.NAV,app.METRICS,app.br))
        self.assertNotIn(token,builder.editor(screen))
        self.assertEqual(reports.load(self.db,1,token,ALL)["title"],"Lançamento Geral")
        self.db.execute("UPDATE report_history SET created=CURRENT_TIMESTAMP")
        self.assertNotIn(token,builder.editor(screen))

    def test_available_sources_and_private_messages(self):
        self.db.executescript("""
            INSERT INTO users(name,secret,role) VALUES('Cris','x','operador');
            INSERT INTO chat_messages(sender,recipient,body) VALUES(2,3,'privada'),(2,NULL,'geral');
        """)
        for key,(_,_,fields,_) in builder.SOURCES.items():
            cfg=dict(source=key,columns=["c"+str(i) for i in range(len(fields))])
            config,opts=builder.prepare(json.dumps(cfg),ALL|{"dados"},1)
            data=builder.capture(self.db,config,opts)
            if key=="messages":self.assertEqual([r[-1] for r in data["rows"]],["geral"])
