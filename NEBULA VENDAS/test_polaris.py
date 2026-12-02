import sqlite3
import unittest
from unittest.mock import patch

import app
import polaris


class PolarisTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.executescript((app.ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        self.db.executescript("""
        INSERT INTO users(id,name,secret,role) VALUES(1,'Maria','x','operador'),(2,'Ana','x','admin');
        INSERT INTO sessions VALUES('one',1,'a',2000000000),('two',2,'b',2000000000);
        """)
        self.actor=dict(id=1,name="Maria",role="operador",token="one",grants="polaris fornecedores supplier")
        self.admin=dict(id=2,name="Ana",role="admin",token="two")

    def ask(self,user,choice):
        return polaris.respond(self.db,user,app.NAV,choice)

    def confirm(self,user,token):
        return polaris.confirm(self.db,user,app.NAV,token,app.mutate)

    def test_news_addresses_subject_and_respects_access(self):
        for question in ("Polaris, o que temos de novo no sistema?", "O que mudou?", "O que há de novo?"):
            reply=polaris.interpret(self.admin,app.NAV,question,[])[2]
            self.assertIn("catálogo de itens",reply)
            self.assertIn("sincronização",reply)
            self.assertNotIn("Skins",reply)
        reply=polaris.interpret(self.actor,app.NAV,"Quais as novidades?",[])[2]
        self.assertNotIn("sincronização",reply)

    def test_public_site_is_distinct_from_internal_sales(self):
        question="O que pode me dizer do site de vendas integrado ao sistema?"
        with patch("polaris_model.plan",side_effect=AssertionError):
            for q in (question,"Como funciona a loja virtual?","Me fale sobre o ecommerce"):
                answer=polaris.interpret(self.admin,app.NAV,q,[])[2]
                self.assertIn("sacola",answer)
                self.assertNotIn("promissória",answer)
            history=[{"role":"user","content":question}]
            answer=polaris.interpret(self.admin,app.NAV,"E onde esse pedido aparece?",history)[2]
            self.assertIn("Pedidos confirmados",answer)
            self.assertNotIn("Financeiro",polaris.interpret(self.actor,app.NAV,question,[])[2])

    def test_site_questions_grounded_in_checkout_rules(self):
        def pick_rule(message,history,choices,context):
            return next(key for key,text in choices.items() if "não fixa seu preço" in text),{},""
        with patch("polaris_model.plan",side_effect=pick_rule):
            choice=polaris.interpret(self.admin,app.NAV,"O preço da sacola fica garantido até o fim da compra no site?",[])
            self.assertIn("não fixa seu preço",choice[2])

    def test_custom_report_from_chat(self):
        msg="Crie um relatório do zero de fornecedores com as colunas Fornecedor e Grupo"
        choice=polaris.interpret(self.admin,app.NAV,msg,[])
        self.assertEqual(choice[0],"montar_vendors")
        result=self.ask(self.admin,choice)
        self.assertIn("Colunas: Fornecedor, Grupo\nSem filtros",result["text"])
        self.assertIn("Gráficos: Nenhum",result["text"])
        self.confirm(self.admin,result["proposal"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM report_history WHERE config IS NOT NULL").fetchone()[0],1)
        with self.assertRaises(ValueError):self.ask(self.actor,choice)
        msg="Crie um relatório personalizado de fornecedores agrupado por Fornecedor com a média do Preço."
        choice=polaris.interpret(self.admin,app.NAV,msg,[])
        result=self.ask(self.admin,choice)
        self.assertIn("Agrupar por: Fornecedor",result["text"])
        self.assertIn("Indicador: Média de Preço",result["text"])
        self.confirm(self.admin,result["proposal"])

    def test_change_access_from_chat(self):
        self.db.execute("ALTER TABLE users ADD COLUMN grants TEXT")
        self.db.execute("UPDATE users SET grants='inicio' WHERE id=1")
        msg="Conceda à Maria a permissão de Cadastrar fornecedor"
        choice=polaris.interpret(self.admin,app.NAV,msg,[])
        result=self.ask(self.admin,choice)
        self.assertIn("Conceder:",result["text"])
        self.assertIn("Cadastrar fornecedor",result["text"])
        self.confirm(self.admin,result["proposal"])
        self.assertEqual(set(self.db.execute("SELECT grants FROM users WHERE id=1").fetchone()[0].split()),{"inicio","fornecedores","supplier"})
        with self.assertRaises(ValueError):self.ask(self.actor,choice)

    def test_permission_boundaries(self):
        choice=("supplier",{"name":"Aurora"},"")
        with self.assertRaises(ValueError):
            self.ask(dict(self.actor,grants="fornecedores supplier"),choice)
        with self.assertRaises(ValueError):
            self.ask(self.actor,("relatorio_sales_revenue",{},""))
        with patch("polaris_model.plan",side_effect=AssertionError):
            choice=polaris.interpret(self.actor,app.NAV,"Gere o relatório de vendas",[])
            self.assertIn("acesso",self.ask(self.actor,choice)["text"])
        self.assertIn("relatorio_sales_revenue",polaris.catalog(self.admin,app.NAV))
        self.assertNotIn("guiar_exclusao",polaris.catalog(self.actor,app.NAV))

    def test_proposal_execution(self):
        choice=polaris.interpret(self.actor,app.NAV,"Cadastre fornecedor Aurora",[])
        token=self.ask(self.actor,choice)["proposal"]
        self.assertIsNone(self.db.execute("SELECT name FROM suppliers").fetchone())
        for other in [self.admin,dict(self.actor,grants="polaris fornecedores")]:
            with self.assertRaises(ValueError):self.confirm(other,token)
        self.confirm(self.actor,token)
        self.assertEqual(self.db.execute("SELECT name FROM suppliers").fetchone()[0],"Aurora")
        with self.assertRaises(ValueError):self.confirm(self.actor,token)
        self.assertTrue(self.db.execute("SELECT 1 FROM audit_log WHERE actor='Maria' AND action LIKE '%Polaris%'").fetchone())

    def test_catalog_and_photo_sync(self):
        def ask(user,message):
            return self.ask(user,polaris.interpret(user,app.NAV,message,[]))
        self.assertEqual(ask(self.actor,"Onde vejo o catálogo de itens?")["url"],"/catalogo")
        self.assertNotIn("proposal",ask(self.actor,"Sincronize as fotos"))
        self.db.execute("UPDATE imagebank_config SET folder='Fotos'")
        self.assertIn("sincronização",ask(self.admin,"Qual o status da sincronização de fotos?")["text"])
        proposal=ask(self.admin,"Sincronize as fotos")["proposal"]
        self.assertEqual(self.db.execute("SELECT queued FROM imagebank_config").fetchone()[0],0)
        self.confirm(self.admin,proposal)
        self.assertEqual(self.db.execute("SELECT queued FROM imagebank_config").fetchone()[0],1)

    def test_finance_proposals_recheck_permission_and_balance(self):
        user=dict(self.actor,grants="polaris pagar payable_create payable_pay")
        args=dict(creditor="Fornecedor",description="Entrega",amount="50",due="2030-01-15",method="Pix")
        token=self.ask(user,("payable_create",args,""))["proposal"]
        with self.assertRaises(ValueError):self.confirm(self.actor,token)
        self.confirm(user,token)
        token=self.ask(user,("payable_pay",dict(id="1",amount="10",method="Pix",paid="2020-01-01"),""))["proposal"]
        self.db.execute("INSERT INTO payable_payments(part,amount,method,paid,actor) VALUES(1,100,'Pix','2020-01-01','Ana')")
        with self.assertRaisesRegex(ValueError,"saldo mudou"):self.confirm(user,token)

    def test_archive_read_delete_isolation(self):
        db=self.db
        original=polaris.conversation(db,self.actor,"current",None)["chat"]
        db.execute("INSERT INTO polaris_turns(chat,role,content) VALUES(?,'user','Minha pergunta')",(original,))
        active=polaris.conversation(db,self.actor,"archive",original)
        self.assertNotEqual(active["chat"],original)
        self.assertEqual(active["turns"],[])
        self.assertEqual(polaris.conversation(db,self.actor,"archives",None)["archives"][0]["title"],"Minha pergunta")
        self.assertEqual(polaris.conversation(db,self.actor,"read",original)["turns"][0]["content"],"Minha pergunta")
        for mode in ("delete","read","archive"):
            with self.assertRaises(ValueError):polaris.conversation(db,self.admin,mode,original)
        with self.assertRaises(ValueError):polaris.chat_access(db,1,original,True)
        self.assertEqual(polaris.conversation(db,self.actor,"delete",original)["chat"],active["chat"])
        self.assertFalse(db.execute("SELECT 1 FROM polaris_turns WHERE chat=?",(original,)).fetchone())
        self.assertEqual(polaris.conversation(db,self.actor,"archives",None)["archives"],[])
        self.assertNotEqual(polaris.conversation(db,self.actor,"delete",active["chat"])["chat"],active["chat"])

    def test_navigation_and_training_without_inference(self):
        with patch("polaris_model.plan",side_effect=AssertionError("Consulta local não deve invocar IA")):
            for msg in ("Quantos módulos no sistema temos hoje?", "Liste todos os módulos disponíveis no sistema hoje"):
                answer=polaris.interpret(self.admin,app.NAV,msg,[])[2]
                self.assertIn("6 módulos",answer)
                for _,name,_ in polaris.guide.MODULES:self.assertIn(name,answer)
            scoped=polaris.interpret(self.actor,app.NAV,"Quais módulos eu posso acessar?",[])[2]
            self.assertIn("acesso a 1",scoped)
            self.assertNotIn("Administração",scoped)
            first=polaris.interpret(self.admin,app.NAV,"Me ensine do zero a usar o sistema",[])[2]
            self.assertIn("Lição 1 de",first)
            self.assertIn("Lição 2 de",polaris.interpret(self.admin,app.NAV,"Próxima",[{"role":"assistant","content":first}])[2])
            sale=polaris.interpret(self.admin,app.NAV,"Como vender por promissória?",[])[2]
            self.assertIn("carrinho",sale)
            self.assertEqual(polaris.interpret(self.admin,app.NAV,"Gere um relatório de lançamentos deste mês",[])[0],"relatorio_base")
        self.assertTrue(set(app.NAV)<=set(polaris.guide.LESSONS))

    def test_account_guidance_and_permission_followup(self):
        def ask(message,history=(),user=None):
            choice=polaris.interpret(user or self.admin,app.NAV,message,history)
            return self.ask(user or self.admin,choice)
        with patch("polaris_model.plan",side_effect=AssertionError):
            reply=ask("Quais permissões devo dar para uma pessoa que vai apenas acessar a tela de lançamentos?")
            self.assertIn("somente Visualizar tela",reply["text"])
            self.assertNotIn("url",reply)
            history=[{"role":"assistant","content":reply["text"]}]
            self.assertIn("Visualizar tela e Incluir peças",ask("E para incluir peças também?",history)["text"])
            self.assertIn("Novo usuário",ask("Como eu faço pra criar um usuário?")["text"])
            self.assertEqual(ask("Crie um usuário")["url"],"/usuarios?usuario=novo")
            self.assertNotIn("url",ask("Crie um usuário",user=self.actor))

    def test_system_overview_and_compound_questions(self):
        with patch("polaris_model.plan",side_effect=AssertionError):
            for msg in ("Como eu uso o sistema e para que ele serve?",
                        "Para que serve o sistema e como eu uso?"):
                text=polaris.interpret(self.admin,app.NAV,msg,[])[2]
                self.assertEqual(text.count("desde a chegada do fornecedor"),1)
                self.assertIn("Estoque → Produtos",text)
                self.assertNotIn("Dashboard",text)
            restricted=polaris.interpret(self.actor,app.NAV,msg,[])[2]
            self.assertIn("Fornecedores",restricted)
            self.assertNotIn("Estoque → Produtos",restricted)
            text=polaris.interpret(self.admin,app.NAV,"Como cadastrar um usuário e como incluir peças no lote?",[])[2]
            self.assertIn("Novo usuário",text)
            self.assertIn("Pesquisar referência",text)
        with patch("polaris_model.plan",return_value=("conversa",{},"Explicação")) as model:
            msg="Qual a diferença entre o banco de referências e produtos?"
            self.assertEqual(polaris.interpret(self.admin,app.NAV,msg,[])[2],"Explicação")
            self.assertTrue(model.call_args.kwargs["explain"])
            self.assertEqual(model.call_args.args[2],{})
            self.assertIn("fora dos acessos",polaris.interpret(self.actor,app.NAV,msg,[])[2])
            model.assert_called_once()

    def test_how_to_post_items(self):
        with patch("polaris_model.plan",side_effect=AssertionError):
            for question in ("Como eu faço para lançar itens no sistema?", "Como incluir peças no lote?", "Como registrar produtos no estoque?"):
                text=polaris.interpret(self.admin,app.NAV,question,[])[2]
                self.assertIn("Pesquisar referência",text)
                self.assertIn("Incluir peças",text)
                self.assertNotIn("Dashboard",text)
            restricted=polaris.interpret(self.actor,app.NAV,"Como lançar itens?",[])[2]
            self.assertIn("permissão",restricted)
            for question,expected in (("Como adicionar um item ao carrinho?","Vendas → Loja"),
                                      ("Como dar entrada direta de peças?","Estoque → Produtos"),
                                      ("Como faço isso no sistema?","Qual operação")):
                self.assertIn(expected,polaris.interpret(self.admin,app.NAV,question,[])[2])

    def test_stock_assistance_conversation(self):
        db=self.db
        db.executescript("""
            INSERT INTO refs(code,description,kind,amount) VALUES ('CM150','Cinto','GRD',2500);
            INSERT INTO variants(ref,size,color,name) VALUES (1,'P','13N','Bordo'),(1,'M','13N','Bordo');
        """)
        chat=polaris.conversation(db,self.admin,"current",None)["chat"]
        self.assertFalse(polaris.stock_flow(db,chat,"Como faço para incluir uma peça no estoque?"))
        def turn(message):
            self.assertTrue(polaris.stock_flow(db,chat,message))
            choice=polaris.stock.step(db,chat,message,polaris.permissions(self.admin))
            return self.ask(self.admin,choice)
        self.assertIn("referência",turn("Inclua tal item no estoque")["text"])
        self.assertIn("Qual destas",turn("CM150")["text"])
        self.assertIn("Quantas unidades",turn("tamanho P")["text"])
        result=turn("3 unidades")
        self.assertIn("CM150 · Cinto · 13N · Bordo · P",result["text"])
        self.assertFalse(db.execute("SELECT id FROM units").fetchone())
        self.confirm(self.admin,result["proposal"])
        self.assertEqual(db.execute("SELECT count(*) FROM units WHERE variant=1").fetchone()[0],3)
        self.assertIn("Não encontrei",turn("Inclua XYZ999 no estoque")["text"])
        self.assertIn("Cancelei",turn("cancelar")["text"])
        self.assertFalse(polaris.stock.waiting(db,chat))
        restricted=polaris.stock.step(db,chat,"Inclua CM150 no estoque",polaris.permissions(self.actor))
        self.assertEqual(restricted[0],"conversa")
        self.assertIn("permissão",restricted[2])

    def test_reports_and_expiry(self):
        choice=("relatorio_sales_revenue",{},"")
        token=self.ask(self.admin,choice)["proposal"]
        self.db.execute("UPDATE polaris_proposals SET expires=0")
        with self.assertRaises(ValueError):self.confirm(self.admin,token)
        token=self.ask(self.admin,choice)["proposal"]
        result=self.confirm(self.admin,token)
        self.assertTrue(result["url"].startswith("/relatorios?resultado="))
        self.assertEqual(self.db.execute("SELECT owner FROM report_runs").fetchone()[0],2)
