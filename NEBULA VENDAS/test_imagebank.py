import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from unittest.mock import patch

import app
import ecommerce
import imagebank


class ImageBankTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript((app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.executescript("""
            INSERT INTO refs(code,description) VALUES('3749','Bolsa');
            INSERT INTO variants(ref,color,size,name) VALUES(1,'16K1K','P','Canvas'),(1,'16K1K','M','Canvas');
            INSERT INTO store_products VALUES(1,1,NULL,0,'Bolsas','');
        """)
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        (self.root/"cores").mkdir()
        imagebank.manage(self.db,"imagebank_config",dict(folder=str(self.root),automatic="on"))
        self.db.commit()
        self.cfg=self.db.execute("SELECT * FROM imagebank_config").fetchone()
        self.photo=b"\xff\xd8\xff"+b"one"

    def test_matching_updates_and_manual_override(self):
        (self.root/"3749.jpg").write_bytes(self.photo)
        sku=self.root/"cores"/"3749 16k1k.JPG"
        sku.write_bytes(self.photo+b"sku")
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(ecommerce.image(self.db,dict(tipo="geral",id=1)),self.photo)
        for variant in (1,2):self.assertEqual(ecommerce.image(self.db,dict(id=variant)),self.photo+b"sku")
        sku.write_bytes(self.photo+b"new")
        manual=self.photo+b"manual"
        app.mutate(self.db,dict(id=1,role="admin",name="Ana"),"sku_photo",dict(id="1",image=base64.b64encode(manual).decode()))
        self.db.commit()
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(ecommerce.image(self.db,dict(id=1)),manual)
        self.assertEqual(ecommerce.image(self.db,dict(id=2)),self.photo+b"new")

    def test_unavailable_duplicates_and_unrelated_names(self):
        (self.root/"3749.jpg").write_bytes(self.photo)
        (self.root/"cores"/"3749.png").write_bytes(self.photo+b"diferente")
        (self.root/"37491 16k1k.jpg").write_bytes(self.photo)
        self.assertIn("1 ambíguo",imagebank.synchronize(self.db,self.cfg))
        self.assertIsNone(ecommerce.image(self.db,dict(id=1)))
        page=ecommerce.store(self.db,{},"visitor",app.br)
        self.assertIn("Bolsa",page)
        self.assertIn("Indisponível",page)
        self.assertNotIn("data-add",page)

    def test_identical_collection_copies_link_every_size(self):
        for season in ("Inverno","Verão"):
            folder=self.root/season/"CAPAS"
            folder.mkdir(parents=True)
            (folder/"3749-16K1K.jpg").write_bytes(self.photo)
        status=imagebank.synchronize(self.db,self.cfg)
        self.assertIn("2 vínculo(s) atualizado(s)",status)
        self.assertIn("Sem arquivo correspondente: 3749.",status)
        for sku in (1,2):
            self.assertEqual(ecommerce.image(self.db,dict(id=sku)),self.photo)

    def test_cover_uses_only_exact_black_code_until_general_photo_arrives(self):
        for name in ("3749-11I.jpg","3749-1I0.jpg","3749-16K1K.jpg"):
            (self.root/name).write_bytes(self.photo)
        imagebank.synchronize(self.db,self.cfg)
        def cover():
            return self.db.execute("SELECT photo FROM refs WHERE id=1").fetchone()[0]
        self.assertIsNone(cover())
        (self.root/"3749-1i.JPG").write_bytes(self.photo+b"black")
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(cover(),self.photo+b"black")
        (self.root/"3749.jpg").write_bytes(self.photo+b"cover")
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(cover(),self.photo+b"cover")

    def test_folder_identity_and_unreadable_sibling(self):
        folder=self.root/"Coleção"/"Inverno"/"3749"
        color=folder/"16K1K"
        color.mkdir(parents=True)
        (folder/"principal.jpg").write_bytes(self.photo)
        (color/"frente.jpg").write_bytes(self.photo+b"cor")
        blocked=self.root/"Restrito"
        blocked.mkdir()
        scan=imagebank.os.scandir
        def selective_scan(path):
            if Path(path)==blocked:raise PermissionError()
            return scan(path)
        with patch.object(imagebank.os,"scandir",side_effect=selective_scan):
            status=imagebank.synchronize(self.db,self.cfg)
        self.assertIn("1 caminho(s) sem leitura",status)
        self.assertEqual(ecommerce.image(self.db,dict(tipo="geral",id=1)),self.photo)
        self.assertEqual(ecommerce.image(self.db,dict(id=1)),self.photo+b"cor")
        (self.root/"3749–16K1K.jpeg").write_bytes(self.photo+b"exata")
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(ecommerce.image(self.db,dict(id=2)),self.photo+b"exata")
        (self.root/"3749–16K1K.jpeg").unlink()
        (color/"frente.jpg").unlink()
        (folder/"outras").mkdir()
        (folder/"outras"/"16K1K_B.jpg").write_bytes(self.photo+b"vista")
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(ecommerce.image(self.db,dict(id=2)),self.photo+b"vista")

    def test_new_entries_and_manual_csv_in_nested_collection(self):
        folder=self.root/"Coleção - banco de imagens"/"COLEÇÃO - 2021 INVERNO"
        folder.mkdir(parents=True)
        rid=app.add_ref(self.db,dict(code="20462",description="Bolsa",kind="UN",amount="20"))
        app.add_variant(self.db,dict(color="CB22",name="Preta"),rid)
        csv="referencia;descricao;tipo;preco;codigo_cor;cor\n2076;Bolsa;UN;20;CB42;Azul"
        app.import_csv(self.db,base64.b64encode(csv.encode()).decode())
        for name in ("20462.jpg","20462-CB22_B.jpg","20462-CB22_C.jpg","2076.jpg","2076-CB42.jpg"):
            (folder/name).write_bytes(self.photo+name.encode())
        self.db.commit()
        def sku(code):
            return self.db.execute("SELECT photo FROM variants WHERE color=?",(code,)).fetchone()[0]
        imagebank.synchronize(self.db,self.cfg,targeted=True)
        self.assertEqual(sku("CB22"),self.photo+b"20462-CB22_B.jpg")
        self.assertEqual(self.db.execute("SELECT photo FROM refs WHERE id=?",(rid,)).fetchone()[0],self.photo+b"20462.jpg")
        (folder/"20462-CB22.jpg").write_bytes(self.photo)
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(sku("CB22"),self.photo)
        self.assertIsNone(sku("CB42"))
        imagebank.manage(self.db,"imagebank_sync",{})
        self.db.commit()
        imagebank.synchronize(self.db,self.cfg)
        self.assertEqual(sku("CB42"),self.photo+b"2076-CB42.jpg")
        progress=imagebank.progress(self.db)
        self.assertEqual(progress["phase"],"done")
        self.assertEqual(progress["done"],progress["total"])
