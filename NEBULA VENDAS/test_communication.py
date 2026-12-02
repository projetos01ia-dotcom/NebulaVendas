import sqlite3
import unittest
from pathlib import Path
import communication as comm

class CommunicationTest(unittest.TestCase):
    def test_delivery_and_direct_messages(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8-sig"))
        db.executemany("INSERT INTO users(name,role,secret) VALUES(?,?,'test')",[("Admin","admin"),("Ana","operador"),("Bia","operador"),("Caio","operador")])
        admin,ana,bia,caio=db.execute("SELECT * FROM users ORDER BY id").fetchall()
        with self.assertRaises(ValueError):comm.save_settings(db,ana,{"uid":"3","cat_lotes":"on"})
        comm.save_settings(db,admin,{"uid":"3","cat_lotes":"on"})
        comm.event(db,ana,"advance",{"lot":"42","pw":"secret"})
        comm.event(db,ana,"supplier",{"name":"Fornecedor"})
        for u,count in [(admin,2),(ana,0),(bia,1),(caio,0)]:
            self.assertEqual(comm.read(db,u["id"],{})["alerts"],count)
        comm.write(db,ana,"chat_send",{"peer":"3","message":"Mensagem privada"})
        for u,peer,count in [(bia,2,1),(caio,2,0),(admin,3,0)]:
            data=comm.read(db,u["id"],{"view":"chat","peer":peer})
            self.assertEqual(len(data["rows"]),count)
            self.assertEqual(data["messages"],count)
        comm.write(db,bia,"chat_read",{"peer":"2","last":"1"})
        self.assertEqual(comm.read(db,3,{})["messages"],0)
        comm.write(db,bia,"chat_send",{"peer":"0","message":"Equipe"})
        self.assertEqual(comm.read(db,4,{"view":"chat"})["rows"][0]["body"],"Equipe")
        self.assertNotIn("Mensagem privada",str(comm.read(db,1,{"view":"notices"})))
        poll={"after_message":"0"}
        self.assertEqual(comm.read(db,3,poll)["incoming"],[])
        comm.save_settings(db,admin,{"uid":"3","cat_chat":"on"})
        incoming=comm.read(db,3,poll)
        self.assertEqual([(m["peer"],m["preview"]) for m in incoming["incoming"]],[(2,"Mensagem privada")])
        self.assertEqual(comm.read(db,3,{"after_message":incoming["message_cursor"]})["incoming"],[])
        self.assertEqual([m["preview"] for m in comm.read(db,1,poll)["incoming"]],["Equipe"])
        db.execute("INSERT INTO notice_mutes VALUES(3,'chat')")
        self.assertEqual(comm.read(db,3,poll)["incoming"],[])
