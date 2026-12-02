import re
import json
import communication
import polaris
import reports
from dashboard import WIDGETS
from access import can_manage_account, grants, selected_grants, reviewers, may_review
import base64
import csv
import hashlib
import hmac
import io
import os
import secrets
import sqlite3
import time

from contextlib import closing
from decimal import Decimal, InvalidOperation
from html import escape
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
DATABASE = os.environ.get("AURORA_DB", str(ROOT / "aurora.sqlite3"))
IDLE_SECONDS = 600
PHASES = ("Inclusão", "Conferência", "Separação", "Revisão", "Conclusão")
import audit
import inventory

NAV = {"siteconfig":("◇","Configurações"),"vitrine":("◇","Meu painel de controle"),"meusite":("◇","Meu Site"),"receber":("◇","Contas a receber"),"pedidos":("▤","Pedidos"),"pagar":("◇","Contas a pagar"),"loja":("◇","Loja"), "clientes":("◎","Clientes"),"dados":("▤","Dados"),"logs":("▤","Logs"),"inicio": ("◈", "Dashboard"), "fornecedores": ("◇", "Fornecedores"), "referencias": ("▦", "Banco de referências"), "lotes": ("▤", "Lançamentos"), "produtos": ("▧", "Produtos"), "auxiliares": ("◎", "Auxiliares"), "usuarios": ("◎", "Usuários"), "relatorios":("▤","Gerar relatórios"), "criar_relatorios":("▦","Criar relatórios"), "perfil":("◎","Meu perfil")}
METRICS = {"estoque": ("Peças em estoque", "SELECT count(*) FROM units u LEFT JOIN lots l ON l.id=u.lot WHERE dest=1 AND (lot IS NULL OR phase='Conclusão') AND u.id NOT IN (SELECT unit FROM stock_exits)"), "lotes": ("Lotes em andamento", "SELECT count(*) FROM lots WHERE phase!='Conclusão'"), "refs": ("Referências", "SELECT count(*) FROM refs"), "fornecedores": ("Fornecedores", "SELECT count(*) FROM suppliers")}
SECTIONS = {"suppliers":"fornecedores","groups_":"fornecedores","prices":"fornecedores","refs":"referencias","variants":"referencias","lots":"lotes","units":"produtos","dests":"auxiliares","sizes":"auxiliares"}

def db():
    c = sqlite3.connect(DATABASE, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def ensure(ok, msg):
    if not ok:
        raise ValueError(msg)

def money(raw):
    try:
        v = Decimal(raw.replace(",", "."))
        ensure(v.is_finite() and 0 <= v <= 999999999 and v == v.quantize(Decimal(".01")), "Informe um valor válido com até duas casas decimais.")
        return int(v * 100)
    except InvalidOperation:
        raise ValueError("Valor monetário inválido.")

def br(n):
    return "R$ " + f"{n/100:,.2f}".translate(str.maketrans(",.", ".,"))

def required(p,k):
    s = p.get(k,"").strip()
    ensure(s and len(s)<=250, "Preencha os campos obrigatórios (até 250 caracteres).")
    return s

def password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.scrypt(pw.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()

def matches(pw, stored):
    return hmac.compare_digest(password(pw,stored.split(":")[0]), stored)

def pic(raw):
    if not raw: return None
    data = base64.b64decode(raw,validate=True)
    ensure(len(data)<=2_000_000 and (data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n")), "Escolha uma imagem PNG ou JPEG de até 2 MB.")
    return data

def image_job(c,kind,target,imported):
    table="imagebank_"+kind+"_jobs"
    c.execute(f"INSERT INTO {table}(target,mode) VALUES(?,?)",(target,"manual" if imported else "new"))

def add_ref(c,p,imported=False):
    kind = required(p,"kind").upper()
    ensure(kind in ("UN","GRD"), "Tipo de referência inválido.")
    rid=c.execute("INSERT INTO refs(code,description,kind,amount,photo) VALUES(?,?,?,?,?)",(required(p,"code"),required(p,"description"),kind,money(required(p,"amount")),pic(p.get("image")))).lastrowid

    image_job(c,"ref",rid,imported)
    return rid

def add_variant(c,p,rid,imported=False):
    ref = c.execute("SELECT kind FROM refs WHERE id=?", (rid,)).fetchone()
    ensure(ref,"Referência inválida.")
    size = required(p,"size").upper() if ref[0]=="GRD" else ""
    if size:
        ensure(c.execute("SELECT 1 FROM sizes WHERE name=?", (size,)).fetchone(), "Tamanho não cadastrado em Estoque → Auxiliares.")
    vid=c.execute("INSERT INTO variants(ref,size,color,name,amount,photo) VALUES(?,?,?,?,?,?)",(rid,size,required(p,"color"),required(p,"name"),money(p["override"]) if p.get("override") else None,pic(p.get("image")))).lastrowid
    image_job(c,"variant",vid,imported)

def import_csv(c,raw):
    doc = base64.b64decode(raw, validate=True).decode("utf-8-sig")
    header = doc.splitlines()[0] if doc.strip() else ""
    rows = csv.DictReader(io.StringIO(doc),delimiter=";" if ";" in header else ",")
    ensure(rows.fieldnames and {"referencia","descricao","tipo","preco"}<=set(rows.fieldnames),"Confira o cabeçalho do CSV.")
    count = 0
    for count,r in enumerate(rows,1):
        try:
            p = dict(code=r["referencia"],description=r["descricao"],kind=r["tipo"],amount=r["preco"],size=r.get("tamanho"),color=r.get("codigo_cor"),name=r.get("cor"),override=r.get("preco_cor"))
            ref = c.execute("SELECT * FROM refs WHERE code=?",(required(p,"code"),)).fetchone()
            if ref:
                ensure(ref["kind"]==required(p,"kind").upper() and ref["description"]==required(p,"description") and ref["amount"]==money(required(p,"amount")), "Dados gerais divergentes.")
            rid = ref["id"] if ref else add_ref(c,p,imported=True)
            if p["color"] or p["name"] or p["size"] or p["override"]: add_variant(c,p,rid,imported=True)
        except (ValueError,sqlite3.IntegrityError,AttributeError) as ex:
            raise ValueError(f"Linha {count+1} inválida ou duplicada. {ex}")
    ensure(count,"A planilha está vazia.")

def mutate(c,u,a,p):
    if a in inventory.ACTIONS:return inventory.operate(c,u,a,p,matches)
    inventory.freeze(c,a,p)
    return audit.apply(c,u,a,p,_mutate)

def _mutate(c,u,a,p):
    allowed = grants(u)
    req = lambda k: required(p,k)
    uid = u["id"]
    operation = "delete_"+req("table") if a=="delete" else a
    ensure(operation in allowed or (a=="approve" and "lotes" in allowed),"Você não tem permissão para esta ação.")
    if a in ("imagebank_config","imagebank_sync"):
        import imagebank
        ensure("siteconfig" in allowed,"Sem acesso ao banco de imagens.")
        return imagebank.manage(c,a,p)
    if a.startswith("web_"):
        import ecommerce
        return ecommerce.manage(c,a,p,allowed,money,pic)
    if a.startswith(("payable_","receivable_")):
        from finance import operate
        ensure(("receber" if a.startswith("receivable_") else "pagar") in allowed,"Sem acesso a esta tela financeira.")
        return operate(c,u,a,p,money)
    if a.startswith("order_"):
        from sales import operate
        ensure("pedidos" in allowed,"Sem acesso a Pedidos.")
        return operate(c,u,a,p)
    if a in ("customer_create","cart_start","cart_add","cart_remove","cart_cancel","note_sell"):
        from sales import operate
        return operate(c,u,a,p)
    if a in ("report_save","report_run"): return reports.save(c,u,a,p,allowed)
    if a=="supplier": c.execute("INSERT INTO suppliers(name) VALUES(?)",(req("name"),))
    elif a=="group": c.execute("INSERT INTO groups_(supplier,name) VALUES(?,?)",(req("supplier"),req("name")))
    elif a=="price":
        manual=p.get("barcode","").strip()
        barcode=manual or "AV"+secrets.token_hex(8).upper()
        pid=c.execute("INSERT INTO prices(grp,code,amount,barcode) VALUES(?,?,?,?)",(req("grp"),req("code"),money(req("amount")),barcode)).lastrowid
        c.execute("INSERT INTO barcode_history(price,barcode,source,actor) VALUES(?,?,?,?)",(pid,barcode,"Informado no cadastro" if manual else "Gerado automaticamente",uid))
    elif a=="barcode_edit":
        pid=req("id")
        price=c.execute("SELECT p.barcode,p.grp,g.supplier FROM prices p JOIN groups_ g ON g.id=p.grp WHERE p.id=?",(pid,)).fetchone()
        ensure(price,"Código de valor não encontrado.")
        version=c.execute("SELECT max(id) FROM barcode_history WHERE price=?",(pid,)).fetchone()[0]
        ensure(str(version)==req("version"),"O código de barras mudou. Atualize a página para conferir a versão atual.")
        barcode=req("barcode")
        if barcode!=price["barcode"]:
            ensure(not c.execute("SELECT 1 FROM prices WHERE barcode=? AND id!=?",(barcode,pid)).fetchone(),"Este código de barras já está em uso em outro código de valor.")
            c.execute("UPDATE prices SET barcode=? WHERE id=?",(barcode,pid))
            c.execute("INSERT INTO barcode_history(price,barcode,source,actor) VALUES(?,?,?,?)",(pid,barcode,"Alterado",uid))
        return f'/fornecedores?id={price["supplier"]}&grupo={price["grp"]}#valor-{int(pid)}'

    elif a=="ref": add_ref(c,p)
    elif a in ("ref_photo","sku_photo"):
        table = "refs" if a=="ref_photo" else "variants"
        rid = int(req("id"))
        image = pic(p.get("image"))
        ensure(image,"Selecione uma foto PNG ou JPEG.")
        record = c.execute("SELECT id FROM refs WHERE id=?" if table=="refs" else "SELECT ref FROM variants WHERE id=?", (rid,)).fetchone()
        ensure(record,"Cadastro não encontrado.")
        c.execute(f"UPDATE {table} SET photo=? WHERE id=?", (image,rid))
        mapping="imagebank_refs" if table=="refs" else "imagebank_variants"
        c.execute(f"DELETE FROM {mapping} WHERE target=?",(rid,))
        target = f"/referencias?ref={record[0]}"
        return target + (f"&sku={rid}#sku-{rid}" if table=="variants" else f"#ref-{rid}")
    elif a=="variant": add_variant(c,p,req("ref"))
    elif a=="import": import_csv(c,req_file(p))
    elif a in ("user_password","user_remove"):
        account=c.execute("SELECT * FROM users WHERE id=? AND id NOT IN (SELECT uid FROM removed_users)",(req("uid"),)).fetchone()
        ensure(account and can_manage_account(u,account),"Você não pode gerenciar esta conta.")
        if a=="user_password":
            pw=p.get("new_pw","")
            ensure(8<=len(pw)<=200,"Use uma senha entre 8 e 200 caracteres.")
            ensure(pw==p.get("confirm_pw"),"As duas senhas devem ser iguais.")
            c.execute("UPDATE users SET secret=? WHERE id=?",(password(pw),account["id"]))
        else:
            ensure(account["id"]!=uid,"Entre por outra conta autorizada para excluir este usuário.")
            ensure(not c.execute("SELECT 1 FROM lots WHERE creator=? AND phase='Inclusão'",(account["id"],)).fetchone(),"Finalize ou exclua os lotes em inclusão deste usuário antes de excluir a conta.")
            if account["role"]=="admin":
                ensure(c.execute("SELECT 1 FROM users WHERE role='admin' AND id!=? AND id NOT IN (SELECT uid FROM removed_users)",(account["id"],)).fetchone(),"O sistema precisa manter um super admin ativo.")
            c.execute("DELETE FROM sales_carts WHERE operator=?",(account["id"],))
            c.execute("INSERT INTO removed_users(uid) VALUES(?)",(account["id"],))
            c.execute("UPDATE lots SET assigned=NULL WHERE assigned=? AND phase='Conferência'",(account["id"],))
        c.execute("DELETE FROM sessions WHERE uid=?",(account["id"],))
        return "/usuarios"
    elif a in ("user","permissions"):
        selected = selected_grants(p)
        ensure(selected <= allowed,"Você só pode atribuir permissões que possui.")
        if a=="user":
            target = create_user(c,{**p,"role":"operador"})
        else:
            account=c.execute("SELECT * FROM users WHERE id=? AND id NOT IN (SELECT uid FROM removed_users)",(req("uid"),)).fetchone()
            ensure(account and account["role"]!="admin" and grants(account)<=allowed,"Conta protegida.")
            target=account["id"]
        c.execute("UPDATE users SET grants=? WHERE id=?",(" ".join(sorted(selected)),target))
    elif a=="size": c.execute("INSERT INTO sizes(name) VALUES(?)",(req("name").upper(),))
    elif a in ("dest","dest_color"):
        color=p.get("color","#81949f")
        ensure(len(color)==7 and color[0]=="#" and all(c in "0123456789abcdefABCDEF" for c in color[1:]),"Escolha uma cor válida.")
        if a=="dest":
            c.execute("INSERT INTO dests(name,color) VALUES(?,?)",(req("name"),color))
        else:
            ensure(c.execute("UPDATE dests SET color=? WHERE id=?",(color,req("id"))).rowcount,"Destino não encontrado.")
    elif a=="panels": c.execute("UPDATE users SET panels=? WHERE id=?",(",".join(k for k in WIDGETS if k in p and "dash_"+k in allowed),uid))
    elif a=="delete":
        table=req("table")
        ensure(table in SECTIONS and (table!="dests" or int(req("id"))!=1),"Destino principal protegido.")
        if table=="sizes":
            ensure(not c.execute("SELECT 1 FROM variants WHERE size=(SELECT name FROM sizes WHERE id=?)",(req("id"),)).fetchone(), "Este tamanho está em uso por uma referência.")
        if table=="lots":
            ensure(not c.execute("SELECT 1 FROM units JOIN cart_units ON cart_units.unit=units.id WHERE lot=?",(req("id"),)).fetchone(),"O lote contém peças reservadas.")
        if table=="units":
            ensure(not c.execute("SELECT 1 FROM cart_units WHERE unit=?",(req("id"),)).fetchone(),"Peça reservada em um carrinho.")
            ensure(c.execute("SELECT 1 FROM units u LEFT JOIN lots l ON l.id=u.lot WHERE u.id=? AND dest=1 AND (lot IS NULL OR phase='Conclusão') AND u.id NOT IN (SELECT unit FROM stock_exits)",(req("id"),)).fetchone(),"Peça indisponível no estoque.")
        c.execute(f"DELETE FROM {table} WHERE id=?",(int(req("id")),))
    elif a=="stock_exit":
        ensure(not c.execute("SELECT 1 FROM cart_units WHERE unit=?",(req("id"),)).fetchone(),"Peça reservada em um carrinho.")
        available=c.execute("""SELECT u.id FROM units u LEFT JOIN lots l ON l.id=u.lot
            WHERE u.id=? AND u.dest=1 AND (u.lot IS NULL OR l.phase='Conclusão')
            AND u.id NOT IN (SELECT unit FROM stock_exits)""",(req("id"),)).fetchone()
        ensure(available,"Peça indisponível no estoque.")
        c.execute("INSERT INTO stock_exits(unit,reason) VALUES(?,?)",(available[0],req("reason")))
    elif a=="direct":
        v=c.execute("SELECT coalesce(v.amount,r.amount) FROM variants v JOIN refs r ON r.id=v.ref WHERE v.id=?",(req("variant"),)).fetchone()
        ensure(v,"Variação inválida.")
        c.executemany("INSERT INTO units(variant,amount,dest,direct_by) VALUES(?,?,1,?)",[(p["variant"],v[0],uid)]*quantity(p))
    elif a=="lot":
        lot=c.execute("INSERT INTO lots(supplier,creator) VALUES(?,?)",(req("supplier"),uid)).lastrowid
        return "/lotes?id="+str(lot)
    elif a in ("item","advance","accept","assign","finish","approve"):
        lot=c.execute("SELECT * FROM lots WHERE id=?",(req("lot"),)).fetchone()
        ensure(lot,"Lote inexistente.")
        stage=lot["phase"]
        if a=="assign":
            ensure(stage==PHASES[2] or (stage==PHASES[1] and may_review(lot,u)), "Este lote não está disponível para destinação.")
        if a in ("assign","accept") and any(k.startswith("unit_") for k in p):
            ensure("assign" in allowed,"Sem permissão para definir destinos.")
            ensure(stage==PHASES[2] or (stage==PHASES[1] and may_review(lot,u)), "Este lote não está disponível para destinação.")
            for key,value in p.items():
                if key.startswith("unit_"):
                    original = p.get("old_"+key[5:])
                    if original==value: continue
                    args = [value or None,int(key[5:]),lot["id"]]
                    sql = "UPDATE units SET dest=? WHERE id=? AND lot=?"
                    if original is not None:
                        sql += " AND dest IS ?"
                        args.append(int(original) if original else None)
                    ensure(c.execute(sql,args).rowcount==1, "O destino desta peça mudou. Atualize o lote e confira a seleção.")
        if a in ("item","advance"):
            ensure(stage==PHASES[0] and lot["creator"]==uid,"Somente o responsável pode alterar um lote em inclusão.")
            if a=="item":
                ensure("price" not in p,"O código de valor é escolhido no fechamento. Atualize a tela.")
                c.executemany("INSERT INTO units(lot,variant,amount) VALUES(?,?,0)",[(lot["id"],req("variant"))]*quantity(p))
            else:
                ensure(matches(p.get("pw",""),u["secret"]),"Senha incorreta.")
                ensure(c.execute("SELECT 1 FROM units WHERE lot=?",(lot["id"],)).fetchone(),"Inclua pelo menos uma peça.")
                assignee=p.get("assigned") or None
                if assignee: ensure(int(assignee) in dict(reviewers(c,uid)),"Conferente inválido.")
                c.execute("UPDATE lots SET phase=?,assigned=? WHERE id=?",(PHASES[1],assignee,lot["id"]))
        elif a=="accept":
            ensure(stage==PHASES[1] and may_review(lot,u),"Este usuário não pode conferir o lote.")
            c.execute("UPDATE lots SET phase=?,checker=? WHERE id=?",(PHASES[2],uid,lot["id"]))
        elif a=="finish":
            ensure(stage==PHASES[2],"O lote precisa estar em separação.")
            ensure(matches(p.get("pw",""),u["secret"]),"Senha incorreta.")
            ensure(not c.execute("SELECT 1 FROM units WHERE lot=? AND dest IS NULL",(lot["id"],)).fetchone(),"Salve um destino para cada peça.")
            prices=dict(c.execute("SELECT p.id,p.amount FROM prices p JOIN groups_ g ON g.id=p.grp WHERE g.supplier=?",(lot["supplier"],)))
            updates=[]
            for piece,dest in c.execute("SELECT id,dest FROM units WHERE lot=?",(lot["id"],)):
                ensure(p.get(f"dest_{piece}")==str(dest),"Atualize o fechamento para revisar os destinos.")
                if dest!=1:
                    ensure(not p.get(f"price_{piece}"),"Apenas peças destinadas ao estoque recebem código de valor.")
                    updates.append((None,0,piece))
                    continue
                price=int(req(f"price_{piece}"))
                ensure(price in prices,"Escolha um código de valor do fornecedor para cada peça.")
                updates.append((price,prices[price],piece))
            ensure(updates,"Lote sem peças.")
            c.executemany("UPDATE units SET price=?,amount=? WHERE id=?",updates)
            c.execute("UPDATE lots SET phase=?,finisher=? WHERE id=?",(PHASES[3],uid,lot["id"]))
        elif a=="approve":
            ensure(stage=="Revisão","Este lote não está aguardando revisão.")
            ensure(uid==lot["creator"] or "approve" in allowed,"Somente o autor do lote ou um aprovador autorizado pode liberar a entrada.")
            ensure(matches(p.get("pw",""),u["secret"]),"Senha incorreta.")
            c.execute("UPDATE lots SET phase='Conclusão',approver=?,approved_at=CURRENT_TIMESTAMP WHERE id=?",(uid,lot["id"]))
        return "/lotes?id="+str(lot["id"])
    else: raise ValueError("Operação inválida.")

def quantity(p):
    n=int(required(p,"qty"))
    ensure(1<=n<=1000,"Informe de 1 a 1.000 unidades por inclusão.")
    return n

def req_file(p):
    ensure(p.get("filedata"),"Selecione o arquivo CSV.")
    return p["filedata"]

def create_user(c,p):
    pw=p.get("pw","")
    ensure(8<=len(pw)<=200,"Use uma senha entre 8 e 200 caracteres.")
    return c.execute("INSERT INTO users(name,secret,role,catalog,panels) VALUES(?,?,?,?,?)",(required(p,"name"),password(pw),required(p,"role"),int("catalog" in p),",".join(WIDGETS))).lastrowid
from screens import BRAND, Screens, document, field, hidden

class Handler(BaseHTTPRequestHandler):
    def send(self,body,status=200,mime="text/html; charset=utf-8",headers=()):
        if isinstance(body,str):body=body.encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'self'; base-uri 'none'")
        for k,v in headers:self.send_header(k,v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self,path,headers=()):
        self.send(b"",303,headers=[("Location",path),*headers])

    def session(self,c):
        jar=cookies.SimpleCookie()
        jar.load(self.headers.get("Cookie",""))
        cookie=jar.get("aurora")
        if cookie:
            now=time.time()
            return c.execute("""SELECT u.*,s.csrf,s.token,s.expires,a.last_seen FROM sessions s
                JOIN session_activity a ON a.token=s.token JOIN users u ON s.uid=u.id
                WHERE s.token=? AND expires>? AND last_seen>? AND u.id NOT IN (SELECT uid FROM removed_users)""",
                (hashlib.sha256(cookie.value.encode()).hexdigest(),now,now-IDLE_SECONDS)).fetchone()

    def gate(self,c,idle=False):
        setup=not c.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        title="Criar primeiro super admin" if setup else "Acesse sua conta"
        fields=field("name","Nome de acesso",extra='autocomplete="username" autocapitalize="none" spellcheck="false"')
        fields+=field("pw","Senha (mínimo de 8 caracteres)" if setup else "Senha","password",
                      extra='autocomplete="new-password" minlength="8"' if setup else 'autocomplete="current-password"')
        action="setup" if setup else "login"
        button="Criar conta" if setup else "Entrar"
        sky='<div class="nebula-sky" aria-hidden="true"><div class="nebula-cloud"></div><div class="nebula-stars"></div></div>'
        emblem='<div class="login-emblem">'+(ROOT/"nebula.svg").read_text(encoding="utf-8-sig")+'<div aria-label="NebulaVendas">Nebula<strong>Vendas</strong></div></div>'
        loading='<div class="login-loading" hidden role="status"><div class="login-track" aria-hidden="true"><i></i></div><span>Abrindo sua área de trabalho…</span></div>'
        emblem='<div class="login-brand-stage">'+emblem+loading+'</div>'
        notice='<p class="notice" role="status">Sua sessão foi encerrada após 10 minutos de inatividade. Entre novamente para continuar.</p>' if idle else ''
        form=f'<article class="login-card"><h1>{title}</h1>{notice}<form method="post" action="/" data-login>'+hidden("action",action)+fields+f'<p data-login-error role="alert" hidden></p><button>{button}</button></form></article>'
        return document(title,'<main class="login-stage">'+sky+'<div class="login-shop-links"><a class="visit-store" href="/site">Visitar site</a><a class="visit-store" href="/catalogo">Catálogo de itens</a></div><div class="login-layout">'+emblem+form+'</div></main>')

    def do_GET(self):
        with closing(db()) as c:
            parts=urlsplit(self.path)
            path=parts.path.strip("/") or "inicio"
            q={k:v[-1] for k,v in parse_qs(parts.query).items()}
            if path in ("store.css","store.js","select.css","photo-view.css","photo-view.js"):
                return self.send((ROOT/path).read_bytes(),mime="text/css" if path.endswith("css") else "application/javascript")
            if path in ("site","site-imagem","catalogo","catalogo-foto"):
                import ecommerce
                if path=="catalogo":return self.send(ecommerce.item_catalog(c))
                if path in ("site-imagem","catalogo-foto"):
                    data=ecommerce.catalog_photo(c,q) if path=="catalogo-foto" else ecommerce.image(c,q)
                    if not data:return self.send("",404)
                    return self.send(data,mime="image/png" if data.startswith(b"\x89PNG") else "image/jpeg")
                jar=cookies.SimpleCookie()
                jar.load(self.headers.get("Cookie",""))
                token=jar["store"].value if "store" in jar else ""
                if not re.fullmatch("[a-f0-9]{48}",token):token=secrets.token_hex(24)
                return self.send(ecommerce.store(c,q,token,br),headers=[("Set-Cookie","store="+token+"; Path=/; HttpOnly; SameSite=Strict")])
            if path=="nebula.svg":return self.send((ROOT/path).read_bytes(),mime="image/svg+xml")
            if path in ("style.css","ui.js","appearance.css","appearance.js","polaris.js"):
                return self.send((ROOT/path).read_bytes(),mime="text/css" if path.endswith(".css") else "application/javascript")
            u=self.session(c)
            if not u:
                jar=cookies.SimpleCookie(self.headers.get("Cookie",""))
                cookie=jar.get("aurora")
                idle=cookie and c.execute("SELECT 1 FROM session_activity WHERE token=? AND last_seen<=?",
                    (hashlib.sha256(cookie.value.encode()).hexdigest(),time.time()-IDLE_SECONDS)).fetchone()
                return self.send(self.gate(c,idle or q.get("sessao")=="inativa"))
            if path=="banco-imagens-progresso":
                if "siteconfig" not in grants(u):return self.send("{}",403,mime="application/json")
                import imagebank
                return self.send(json.dumps(imagebank.progress(c)),mime="application/json")
            if path=="retrato" and q.get("tipo") in communication.PORTRAITS:
                return self.send((ROOT/"avatars"/(q["tipo"]+".jpg")).read_bytes(),mime="image/jpeg")
            if path=="avatar":
                row=c.execute("SELECT photo FROM profile_avatars WHERE uid=? AND (style='photo' OR uid=?)",(q.get("id"),u["id"])).fetchone()
                if not row or not row[0]:return self.send("",404)
                return self.send(row[0],mime="image/png" if row[0].startswith(b"\x89PNG") else "image/jpeg")
            if path=="comunicacao":
                try:
                    return self.send(json.dumps(communication.read(c,u["id"],q)),mime="application/json")
                except ValueError:return self.error_page("Consulta inválida.")
            allowed=grants(u)
            if path=="inicio" and path not in allowed:
                first=next((k for k in NAV if k in allowed),None)
                if first:return self.redirect("/"+first)
                return self.redirect("/perfil")
            if (path=="modelo.csv" and "import" not in allowed) or (path=="imagem" and "referencias" not in allowed):
                return self.error_page("Acesso não autorizado.",403)
            if path=="inventario-exportar":
                if u["role"]!="admin":return self.error_page("Exportação exclusiva do super admin.",403)
                fmt=q.get("fmt")
                if fmt not in ("pdf","xlsx"):return self.error_page("Formato inválido.")
                try:
                    from report_exports import excel,pdf
                    iid=int(q.get("id",""))
                    data=inventory.report(c,iid)
                    content=pdf(data) if fmt=="pdf" else excel(data)
                except ValueError as ex:return self.error_page(ex)
                audit.record(c,u["name"],"Exportou contagem",f"#{iid} · {fmt}")
                c.commit()
                mime="application/pdf" if fmt=="pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                return self.send(content,mime=mime,headers=[("Content-Disposition",f'attachment; filename="contagem-{iid}.{fmt}"')])
            if path=="loja-foto":
                if not {"loja","pedidos","produtos"}.intersection(allowed):return self.error_page("Acesso não autorizado.",403)
                kind=q.get("tipo")
                if kind not in ("refs","variants"):return self.send("",404)
                from sales import STOCK,AVAILABLE
                alias="r" if kind=="refs" else "v"
                row=c.execute("SELECT "+alias+".photo"+STOCK+" WHERE "+alias+".id=? AND "+AVAILABLE+" LIMIT 1",(q.get("id"),)).fetchone()
                if not row or not row[0]:return self.send("",404)
                return self.send(row[0],mime="image/png" if row[0].startswith(b"\x89PNG") else "image/jpeg")
            if path=="exportar":
                fmt=q.get("formato","")
                if fmt not in ("xlsx","pdf") or "report_"+fmt not in allowed:
                    return self.error_page("Exportação não autorizada.",403)
                try:
                    from report_exports import excel,pdf
                    snapshot=reports.load(c,u["id"],q.get("resultado",""),allowed)
                    data=excel(snapshot) if fmt=="xlsx" else pdf(snapshot)
                except ValueError as ex:return self.error_page(ex,403)
                except ImportError:return self.error_page("Instale as dependências de relatórios indicadas no README.",503)
                communication.event(c,u,"report_"+fmt,{})
                c.commit()
                mime="application/pdf" if fmt=="pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                return self.send(data,mime=mime,headers=[("Content-Disposition",f'attachment; filename="{snapshot.get('kind','lancamentos')}-{q['resultado']}.{fmt}"')])
            if path=="modelo.csv":
                communication.event(c,u,"modelo",{})
                c.commit()
                return self.send("\ufeffreferencia;descricao;tipo;preco;tamanho;codigo_cor;cor;preco_cor\r\n3759;Bolsa de ombro;UN;100,00;;16K1K;Canvas;\r\nCM149;Cinto;GRD;65,00;P;PT;Preto;\r\n",mime="text/csv; charset=utf-8",headers=[("Content-Disposition",'attachment; filename="referencias.csv"')])
            if path=="vitrine-foto" and "vitrine" not in allowed:return self.error_page("Acesso não autorizado.",403)
            if path in ("imagem","vitrine-foto") and q.get("tipo") in ("refs","variants"):
                row=c.execute(f"SELECT photo FROM {q['tipo']} WHERE id=?",(q.get("id"),)).fetchone()
                if row and row[0]:return self.send(row[0],mime="image/png" if row[0].startswith(b"\x89PNG") else "image/jpeg")
            if path=="equipe":return self.redirect("/auxiliares")
            if path not in NAV:return self.send("Página não encontrada",404)
            try:
                page=Screens(c,u,path,q,(NAV,METRICS,br)).render()
                detail=" · ".join(f"{k}={v[:100]}" for k,v in q.items() if k in ("id","ref","sku","produto","usuario","modo","peca","ciclo","fornecedor","lote"))
                audit.record(c,u["name"],"Consultar "+NAV[path][1],detail)
                c.commit()
                return self.send(page)
            except ValueError as ex:return self.error_page(ex,403)

    def error_page(self,ex,status=400):
        with closing(db()) as log,log:
            actor=self.session(log)
            audit.record(log,actor["name"] if actor else "Não autenticado","Operação recusada",f"{self.command} {urlsplit(self.path).path[:150]} · {getattr(self,'activity','')} · {ex}")
        self.send(document("Revise a operação",'<main class="gate"><article><h2>Revise a operação</h2><p>'+escape(str(ex))+'</p><button data-back>Voltar</button></article></main>'),status)

    def polaris_request(self,p):
        def authenticate(c):
            user=self.session(c)
            ensure(user and hmac.compare_digest(user["csrf"],p.get("csrf","")),"Sessão expirada. Entre novamente.")
            polaris.permissions(user)
            return user
        def reply(payload,status=200):
            self.send(json.dumps(payload,ensure_ascii=False),status,mime="application/json")
        try:
            action=p.get("mode")
            with closing(db()) as c,c:
                user=authenticate(c)
                cid=p.get("chat","")
                if action in ("current","archives","read","archive","delete"):
                    c.execute("BEGIN IMMEDIATE")
                    user=authenticate(c)
                    result=polaris.conversation(c,user,action,cid)
                    c.commit()
                    return reply(result)
                if action=="fill":
                    page=p.get("page","")
                    ensure(page in NAV and (page=="perfil" or page in polaris.permissions(user)),"Tela indisponível.")
                    fields=json.loads(p.get("fields","{}"))
                    ensure(isinstance(fields,dict) and 1<=len(fields)<=40,"Campos indisponíveis.")
                    fields={str(k)[:16]:str(v)[:100] for k,v in fields.items()}
                    instruction=p.get("message","").strip()
                    ensure(0<len(instruction)<=2000,"Descreva os valores a preencher.")
                    tool,values,answer=polaris.polaris_model.plan(instruction,[],{"preencher":"Preencher somente valores explícitos para estes campos: "+json.dumps(fields,ensure_ascii=False)})
                    fresh=authenticate(c)
                    ensure(page=="perfil" or page in polaris.permissions(fresh),"Tela indisponível.")
                    return reply({"values":{k:v for k,v in values.items() if k in fields} if tool=="preencher" else {},
                                  "text":"Confira os campos antes de continuar." if tool=="preencher" else answer})
                if action=="ask":
                    message=p.get("message","").strip()
                    ensure(0<len(message)<=2000,"Escreva uma mensagem de até 2.000 caracteres.")
                    polaris.chat_access(c,user["id"],cid,True)
                    last=c.execute("SELECT role,substr(content,1,300) FROM polaris_turns WHERE chat=? ORDER BY id DESC LIMIT 4",(cid,)).fetchall()
                    history=[{"role":r[0],"content":r[1]} for r in reversed(last)]
                    stock_flow=polaris.stock_flow(c,cid,message)
                    choice=None if stock_flow else polaris.interpret(user,NAV,message,history)
                c.execute("BEGIN IMMEDIATE")
                user=authenticate(c)
                polaris.chat_access(c,user["id"],cid,True)
                if action=="ask":
                    if stock_flow or (choice and choice[0]=="direct"):
                        choice=polaris.stock.step(c,cid,message,polaris.permissions(user))
                    else:
                        c.execute("DELETE FROM polaris_stock_drafts WHERE chat=?",(cid,))
                    answer=polaris.respond(c,user,NAV,choice)
                elif action=="confirm":answer=polaris.confirm(c,user,NAV,p.get("proposal",""),mutate)
                elif action=="cancel":
                    c.execute("DELETE FROM polaris_proposals WHERE session=? AND token=?",(user["token"],p.get("proposal","")))
                    answer={"text":"Proposta cancelada."}
                else:raise ValueError("Operação da Polaris inválida.")
                if action=="ask":
                    c.execute("INSERT INTO polaris_turns(chat,role,content) VALUES(?,'user',?)",(cid,message))
                c.execute("INSERT INTO polaris_turns(chat,role,content,url,link) VALUES(?,'assistant',?,?,?)",
                          (cid,answer["text"],answer.get("url"),answer.get("link")))
                c.commit()
            return reply(answer)
        except ValueError as ex:return reply({"error":str(ex)},400)
        except sqlite3.IntegrityError:return reply({"error":"O cadastro já existe ou os registros informados são incompatíveis."},409)

    def do_POST(self):
        try:
            host=self.headers.get("Host","")
            allowed={f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
            origin=self.headers.get("Origin","http://"+host)
            store_origin=os.environ.get("NEBULA_STORE_ORIGIN","").rstrip("/")
            public_checkout=(urlsplit(self.path).path=="/site-pedido" and store_origin.startswith("https://")
                             and origin==store_origin and host==urlsplit(store_origin).netloc)
            ensure(public_checkout or (host in allowed and origin=="http://"+host),"Origem inválida.")
            n=int(self.headers.get("Content-Length",0))
            ensure(0<n<=12_000_000,"Envie até 8 MB por operação.")
            p={k:v[-1] for k,v in parse_qs(self.rfile.read(n).decode(),keep_blank_values=True).items()}
            if urlsplit(self.path).path=="/polaris":
                return self.polaris_request(p)
            a=p.get("action","")
            self.activity=a if a in communication.ACTIONS or a=="delete" else ""
            path=urlsplit(self.path)
            with closing(db()) as c, c:
                c.execute("BEGIN IMMEDIATE")
                if path.path=="/site-pedido":
                    import ecommerce
                    jar=cookies.SimpleCookie()
                    jar.load(self.headers.get("Cookie",""))
                    ensure("store" in jar and re.fullmatch("[a-f0-9]{48}",jar["store"].value) and hmac.compare_digest(jar["store"].value,p.get("token","")),"Atualize a vitrine antes de confirmar.")
                    sid=ecommerce.checkout(c,p,jar["store"].value)
                    c.commit()
                    return self.redirect("/site?confirmado="+str(sid))
                if a in ("setup","login"):
                    if a=="setup":
                        ensure(not c.execute("SELECT 1 FROM users").fetchone(),"A conta inicial já foi criada.")
                        create_user(c,{**p,"role":"admin"})
                    u=c.execute("SELECT * FROM users WHERE name=? AND id NOT IN (SELECT uid FROM removed_users)",(required(p,"name"),)).fetchone()
                    ensure(u and matches(p.get("pw",""),u["secret"]),"Nome de acesso ou senha incorretos.")
                    token=secrets.token_urlsafe(32)
                    c.execute("DELETE FROM sessions WHERE expires<=?",(time.time(),))
                    c.execute("INSERT INTO sessions VALUES(?,?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),u["id"],secrets.token_hex(24),int(time.time())+43200))
                    c.execute("INSERT INTO session_activity VALUES(?,?)",(hashlib.sha256(token.encode()).hexdigest(),time.time()))
                    communication.event(c,u,a,{})
                    c.commit()
                    headers=[("Set-Cookie",f"aurora={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200")]
                    if self.headers.get("Accept")=="application/json":
                        return self.send('{"success":true}',mime="application/json",headers=headers)
                    return self.redirect("/inicio",headers)
                u=self.session(c)
                if path.path=="/sessao":
                    if not u:return self.send("{}",401,mime="application/json")
                    if not hmac.compare_digest(u["csrf"],p.get("csrf","")):
                        return self.send("{}",403,mime="application/json")
                    last=u["last_seen"]
                    if a=="atividade":
                        age=min(IDLE_SECONDS,max(0,int(p.get("age","0"))/1000))
                        last=max(last,time.time()-age)
                        c.execute("UPDATE session_activity SET last_seen=? WHERE token=?",(last,u["token"]))
                        c.commit()
                    remaining=min(u["expires"],last+IDLE_SECONDS)-time.time()
                    return self.send(json.dumps({"remaining":max(0,int(remaining*1000))}),mime="application/json")
                if not u:return self.redirect("/")
                ensure(u and hmac.compare_digest(u["csrf"],p.get("csrf","")),"Sessão inválida. Entre novamente.")
                if a in ("chat_send","chat_read","notice_read"):
                    communication.write(c,u,a,p)
                    c.commit()
                    return self.send("{}",mime="application/json")
                if a=="profile":
                    style=p.get("style","initials")
                    photo=pic(p.get("image"))
                    if photo:style="photo"
                    ensure(style in communication.AVATARS or style=="photo","Escolha um avatar válido.")
                    if style=="photo" and not photo:
                        ensure(c.execute("SELECT 1 FROM profile_avatars WHERE uid=? AND photo IS NOT NULL",(u["id"],)).fetchone(),"Escolha uma foto.")
                    c.execute("""INSERT INTO profile_avatars(uid,style,photo) VALUES(?,?,?)
                        ON CONFLICT(uid) DO UPDATE SET style=excluded.style,photo=coalesce(excluded.photo,profile_avatars.photo)""",(u["id"],style,photo))
                    for category in communication.permitted_notices(c,u):
                        if "cat_"+category in p:c.execute("DELETE FROM notice_mutes WHERE uid=? AND category=?",(u["id"],category))
                        else:c.execute("INSERT OR IGNORE INTO notice_mutes VALUES(?,?)",(u["id"],category))
                    communication.event(c,u,a,{})
                    c.commit()
                    return self.redirect("/perfil")
                if a=="notice_settings":
                    communication.save_settings(c,u,p)
                    communication.event(c,u,a,p)
                    c.commit()
                    return self.redirect("/usuarios")
                if a=="logout":
                    communication.event(c,u,a,{})
                    c.execute("DELETE FROM sessions WHERE token=?",(u["token"],))
                    c.commit()
                    return self.redirect("/",[("Set-Cookie","aurora=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")])
                target=mutate(c,u,a,p)
                communication.event(c,u,a,p)
                c.commit()
                fallback=self.path if path.path.strip("/") in NAV else "/inicio"
                return self.redirect(target or fallback)
        except sqlite3.IntegrityError as ex:
            self.error_page("O registro já existe ou possui vínculos. Para excluir um cadastro em uso, remova primeiro os registros vinculados.")
        except (ValueError,UnicodeError) as ex:self.error_page(ex)

def initialize():
    with closing(db()) as c,c:
        c.executescript((ROOT/"schema.sql").read_text(encoding="utf-8-sig"))
        lot_columns={r["name"] for r in c.execute("PRAGMA table_info(lots)")}
        if "approver" not in lot_columns:
            c.execute("ALTER TABLE lots ADD COLUMN approver INTEGER REFERENCES users(id)")
        if "approved_at" not in lot_columns:
            c.execute("ALTER TABLE lots ADD COLUMN approved_at TEXT")
        if "grants" not in {row["name"] for row in c.execute("PRAGMA table_info(users)")}:
            c.execute("ALTER TABLE users ADD COLUMN grants TEXT")
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("INSERT OR IGNORE INTO session_activity SELECT token,? FROM sessions WHERE expires>?",(time.time(),time.time()))
        if c.execute("PRAGMA user_version").fetchone()[0] < 1:
            c.executemany("INSERT OR IGNORE INTO sizes(name) VALUES(?)", [(n,) for n in ("P","M","G","GG")])
            c.execute("INSERT OR IGNORE INTO sizes(name) SELECT DISTINCT size FROM variants WHERE size != ''")
            c.execute("PRAGMA user_version=1")
        if c.execute("PRAGMA user_version").fetchone()[0] < 2:
            c.execute("UPDATE users SET panels=panels||',trend,phases,recent'")
            c.execute("PRAGMA user_version=2")
        if c.execute("PRAGMA user_version").fetchone()[0] < 3:
            c.execute("INSERT INTO barcode_history(price,barcode,source) SELECT id,barcode,'Existente na implantação do histórico' FROM prices")
            c.execute("PRAGMA user_version=3")
        if not c.execute("SELECT 1 FROM users").fetchone():
            c.executemany("INSERT OR IGNORE INTO dests(name) VALUES(?)",[("Descarte",),("Doação",)])

        if "color" not in {r["name"] for r in c.execute("PRAGMA table_info(dests)")}:
            c.execute("ALTER TABLE dests ADD COLUMN color TEXT NOT NULL DEFAULT '#81949f'")
            c.executemany("UPDATE dests SET color=? WHERE name=?", [("#ff6868","Descarte"),("#ffd454","Doação")])
            c.execute("UPDATE units SET price=NULL,amount=0 WHERE lot IS NOT NULL AND dest!=1 AND lot IN (SELECT id FROM lots WHERE phase!='Conclusão')")

        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='cart_exclusive_unit'").fetchone():
            c.execute("DELETE FROM cart_units WHERE rowid NOT IN (SELECT min(rowid) FROM cart_units GROUP BY unit)")
            c.execute("CREATE UNIQUE INDEX cart_exclusive_unit ON cart_units(unit)")
        audit.initialize(c)

def expire_reports():
    with closing(db()) as c,c:
        c.execute("DELETE FROM report_runs WHERE token IN (SELECT token FROM report_history WHERE config IS NOT NULL AND created<=datetime('now','-7 days'))")

class NebulaServer(ThreadingHTTPServer):
    next_cleanup=0
    def service_actions(self):
        super().service_actions()
        import imagebank
        imagebank.schedule(db)
        if time.monotonic()>=self.next_cleanup:
            self.next_cleanup=time.monotonic()+60
            try:expire_reports()
            except sqlite3.OperationalError:pass

if __name__=="__main__":
    initialize()
    port=int(os.environ.get("AURORA_PORT","8876"))
    server=NebulaServer(("127.0.0.1",port),Handler)
    print(f"NebulaVendas em http://127.0.0.1:{port}",flush=True)
    server.serve_forever()

