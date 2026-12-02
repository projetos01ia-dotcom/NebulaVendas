import sqlite3
import unittest
from pathlib import Path

import app
import inventory
from report_exports import excel, pdf


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.executescript(Path(app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.execute("ALTER TABLE users ADD COLUMN grants TEXT")
        self.db.execute("INSERT INTO users(name,role,secret) VALUES('Admin','admin',?)",(app.password("test-pass"),))
        self.db.execute("INSERT INTO sessions VALUES('session',1,'csrf',9999999999)")
        self.admin=dict(self.db.execute("SELECT * FROM users").fetchone(),token="session")
        self.worker=dict(self.admin,role="operador",grants="lotes inventory_entry")
        self.db.executescript("""
            INSERT INTO suppliers(name) VALUES('Fornecedor');
            INSERT INTO groups_(supplier,name) VALUES(1,'Grupo');
            INSERT INTO prices(grp,code,amount,barcode) VALUES(1,'US20',2000,'00123');
            INSERT INTO refs(code,description) VALUES('R','Peça');
            INSERT INTO variants(ref,size,color,name) VALUES(1,'M','A','Azul'),(1,'P','A','Azul');
            INSERT INTO units(variant,price,dest,amount) VALUES(1,1,1,2000),(2,1,1,2000);
        """)

    def run_action(self,a,user=None,**fields):
        with self.db:
            return app.mutate(self.db,user or self.admin,a,fields)

    def test_freeze_snapshot_scan_and_close(self):
        with self.assertRaises(ValueError):self.run_action("count_start",self.worker)
        self.run_action("count_start")
        for a in ("direct","approve","stock_exit"):
            with self.assertRaisesRegex(ValueError,"congelado"):self.run_action(a)
        with self.assertRaises(ValueError):self.run_action("count_finish",inventory="1")
        scan=dict(inventory="1",barcode="00123",ticket="unique-ticket-123")
        self.assertIn("codigo=00123",self.run_action("count_scan",self.worker,**scan))
        for _ in range(2):self.run_action("count_scan",self.worker,line="1",**scan)
        self.run_action("count_manual",self.worker,inventory="1",line="2",version="0",quantity="0")
        with self.assertRaises(ValueError):self.run_action("count_manual",self.worker,inventory="1",line="2",version="0",quantity="3")
        self.run_action("count_finish",inventory="1")
        data=inventory.report(self.db,1)
        self.assertEqual([r[-3:] for r in data["rows"]],[[1,0,"Conferido"],[0,-1,"Falta"]])
        self.assertTrue(pdf(data).startswith(b"%PDF"))
        self.assertTrue(excel(data).startswith(b"PK"))
        self.assertIsNone(inventory.active(self.db))
        self.assertEqual(self.db.execute("SELECT count(*) FROM units").fetchone()[0],2)

    def test_selective_purge(self):
        with self.assertRaises(ValueError):self.run_action("purge_unlock",self.worker,pw="test-pass")
        with self.assertRaises(ValueError):self.run_action("purge_execute",username="Admin",pw="test-pass")
        self.run_action("purge_unlock",pw="test-pass")
        nonce=lambda:self.db.execute("SELECT nonce FROM purge_steps").fetchone()[0]
        self.run_action("purge_select",nonce=nonce(),products="on")
        final=dict(nonce=nonce(),username="Admin",pw="test-pass")
        with self.assertRaises(ValueError):self.run_action("purge_execute",**{**final,"pw":"incorrect"})
        self.run_action("purge_execute",**final)
        self.assertEqual(self.db.execute("SELECT count(*) FROM refs").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM units").fetchone()[0],0)
        with self.assertRaises(ValueError):self.run_action("purge_execute",**final)

    def test_full_purge_with_delivered_notices(self):
        self.db.executescript("""
            INSERT INTO users(name,role,secret) VALUES('Operador','operador','x');
            INSERT INTO notices(category,summary) VALUES('usuarios','Cadastro');
            INSERT INTO notice_inbox(uid,notice) VALUES(1,1),(2,1);
        """)
        self.run_action("purge_unlock",pw="test-pass")
        def nonce():return self.db.execute("SELECT nonce FROM purge_steps").fetchone()[0]
        self.run_action("purge_select",nonce=nonce(),**dict.fromkeys(inventory.CATEGORIES,"on"))
        self.assertEqual(self.run_action("purge_execute",nonce=nonce(),username="Admin",pw="test-pass"),"/dados?excluido=1")
        for table in ("notice_inbox","notices","units","suppliers","refs"):
            self.assertEqual(self.db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)
        self.assertEqual([r[0] for r in self.db.execute("SELECT name FROM users")],["Admin"])
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
