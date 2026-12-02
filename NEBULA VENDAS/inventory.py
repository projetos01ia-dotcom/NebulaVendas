"""Inventário físico e exclusão administrativa, dentro da transação da requisição."""
import sqlite3
import secrets
import time
from html import escape
def record(*args):
    from audit import record as write_record
    write_record(*args)
from access import grants

CATEGORIES={"receivables":"Contas a receber e recebimentos","payables":"Contas a pagar e pagamentos","sales":"Vendas, promissórias e carrinhos","customers":"Clientes","products":"Produtos (todas as peças, inclusive nos lotes)","lots":"Lançamentos e peças dos lotes","suppliers":"Fornecedores, grupos e códigos de valor","refs":"Banco de referências e variações","aux":"Grades e destinos auxiliares","users":"Usuários e seus dados pessoais, exceto sua conta","reports":"Modelos e resultados de relatórios","counts":"Histórico de contagens","messages":"Chat e notificações","logs":"Logs e rastreio"}
ADMIN_ACTIONS={"count_start","count_finish","purge_unlock","purge_select","purge_execute"}
ACTIONS=ADMIN_ACTIONS|{"count_manual","count_scan"}
LABELS={"count_start":"Abriu contagem de estoque","count_finish":"Encerrou contagem de estoque","count_manual":"Registrou contagem manual","count_scan":"Registrou leitura de código de barras","purge_execute":"Excluiu dados selecionados","purge_unlock":"Acessou exclusão de dados","purge_select":"Selecionou dados para exclusão"}

def require(condition,message):
    if not condition:raise ValueError(message)

def active(c):
    return c.execute("SELECT * FROM inventories WHERE closed IS NULL").fetchone()

def freeze(c,a,p):
    moves={"order_finish","order_add","note_sell","direct","stock_exit","lot","item","advance","accept","assign","finish","approve","barcode_edit"}
    if (a in moves or a=="delete" and p.get("table") in ("units","lots","refs","variants","prices","groups_","suppliers","dests")) and active(c):
        raise ValueError("Estoque congelado para contagem. Aguarde o encerramento pelo super admin.")

def purge(c,u,selected):
    # Ordem dos dependentes antes dos cadastros. O SQLite bloqueia vínculos fora da seleção.
    if "receivables" in selected:c.execute("DELETE FROM receivable_bills")
    if "payables" in selected:c.execute("DELETE FROM payable_bills")
    if "sales" in selected:
        c.execute("DELETE FROM sales_carts")
        c.execute("DELETE FROM notes_sales")
    if "customers" in selected:c.execute("DELETE FROM customers")
    if "products" in selected:c.execute("DELETE FROM units")
    if "lots" in selected:c.execute("DELETE FROM lots")
    if "suppliers" in selected:c.execute("DELETE FROM suppliers")
    if "refs" in selected:c.execute("DELETE FROM refs")
    if "aux" in selected:
        require(not c.execute("SELECT 1 FROM variants WHERE size!='' LIMIT 1").fetchone(),"Há referências que utilizam as grades. Inclua o banco de referências na seleção.")
        c.execute("DELETE FROM dests WHERE id!=1")
        c.execute("DELETE FROM sizes")
    if "counts" in selected:c.execute("DELETE FROM inventories")
    if "reports" in selected:
        c.execute("DELETE FROM report_models")
        c.execute("DELETE FROM builder_presets")
        c.execute("DELETE FROM report_runs")
    if "messages" in selected:
        c.execute("DELETE FROM polaris_chats")
        c.execute("DELETE FROM polaris_proposals")
        for table in ("chat_cursor","chat_messages","notice_inbox","notices"):c.execute("DELETE FROM "+table)
    if "users" in selected:
        uid=u["id"]
        for table in ("removed_users","profile_avatars","notice_rules","notice_mutes","notice_inbox","chat_cursor"):
            c.execute("DELETE FROM "+table+" WHERE uid!=?",(uid,))
        c.execute("DELETE FROM chat_cursor WHERE peer NOT IN (0,?)",(uid,))
        c.execute("DELETE FROM chat_messages WHERE sender!=? OR recipient!=?",(uid,uid))
        c.execute("DELETE FROM users WHERE id!=?",(uid,))
    if "logs" in selected:
        for table in ("piece_trace","supplier_trace","audit_log"):c.execute("DELETE FROM "+table)
        from audit import BASE,snapshot
        for row in c.execute(BASE):snapshot(c,row,u["name"],"Posição inicial",True)
        record(c,u["name"],"Ativação da auditoria","Início de novo histórico")

def operate(c,u,a,p,verify):
    if a in ADMIN_ACTIONS:require(u["role"]=="admin","Esta função é exclusiva do super admin.")
    else:require("inventory_entry" in grants(u),"Sem permissão para registrar contagens.")
    if a.startswith("purge_"):
        require(not active(c),"Encerre a contagem antes de excluir dados.")
        now=int(time.time())
        nonce=secrets.token_urlsafe(24)
        if a=="purge_unlock":
            require(verify(p.get("pw",""),u["secret"]),"Senha incorreta.")
            c.execute("INSERT OR REPLACE INTO purge_steps VALUES(?,?,NULL,?)",(u["token"],now+600,nonce))
        else:
            step=c.execute("SELECT selection FROM purge_steps WHERE session=? AND expires>? AND nonce=?",(u["token"],now,p.get("nonce",""))).fetchone()
            require(step,"Confirmação expirada. Inicie novamente.")
            if a=="purge_select":
                selected=[k for k in CATEGORIES if k in p]
                require(selected,"Selecione ao menos uma categoria.")
                c.execute("UPDATE purge_steps SET selection=?,nonce=? WHERE session=?",(" ".join(selected),nonce,u["token"]))
            else:
                require(step[0] and p.get("username")==u["name"] and verify(p.get("pw",""),u["secret"]),"Confirme seu próprio usuário e senha.")
                try:
                    purge(c,u,set(step[0].split()))
                except sqlite3.IntegrityError as ex:
                    raise ValueError("Seleção vinculada a outros dados. Confira os produtos, lançamentos, fornecedores e registros de usuários relacionados. A exclusão foi cancelada.") from ex
                record(c,u["name"],LABELS[a],", ".join(CATEGORIES[k] for k in step[0].split()))
                c.execute("DELETE FROM purge_steps WHERE session=?",(u["token"],))
                return "/dados?excluido=1"
        record(c,u["name"],LABELS[a])
        return "/dados?excluir=etapas"
    inv=active(c)
    if a=="count_start":
        require(not inv,"Já existe uma contagem em andamento.")
        iid=c.execute("INSERT INTO inventories(opener) VALUES(?)",(u["name"],)).lastrowid
        c.execute("""INSERT INTO inventory_lines(inventory,reference,description,variation,pricecode,barcode,expected)
            SELECT ?,r.code,r.description,trim(v.color||' '||v.name||' '||v.size),p.code,p.barcode,count(*)
            FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
            LEFT JOIN prices p ON p.id=u.price LEFT JOIN lots l ON l.id=u.lot
            WHERE u.dest=1 AND (u.lot IS NULL OR l.phase='Conclusão') AND NOT EXISTS(SELECT 1 FROM stock_exits x WHERE x.unit=u.id)
            GROUP BY v.id,p.id ORDER BY r.code,v.size,v.color,p.code""",(iid,))
    else:
        require(inv and str(inv["id"])==p.get("inventory"),"Esta contagem já foi encerrada ou substituída.")
        iid=inv["id"]
        if a=="count_finish":
            require(not c.execute("SELECT 1 FROM inventory_lines WHERE inventory=? AND counted IS NULL LIMIT 1",(iid,)).fetchone(),"Conte todas as linhas. Registre zero para itens ausentes.")
            c.execute("UPDATE inventories SET closed=CURRENT_TIMESTAMP,closer=? WHERE id=?",(u["name"],iid))
        elif a=="count_manual":
            n=int(p.get("quantity",""))
            require(0<=n<=99999999,"Informe uma quantidade de 0 a 99.999.999.")
            require(c.execute("UPDATE inventory_lines SET counted=?,version=version+1 WHERE inventory=? AND id=? AND version=?",(n,iid,p.get("line"),p.get("version"))).rowcount,"Linha alterada. Atualize e confira a quantidade.")
        else:
            barcode=p.get("barcode","").strip()
            matches=c.execute("SELECT id FROM inventory_lines WHERE inventory=? AND barcode=?",(iid,barcode)).fetchall()
            require(matches,"Código de barras ausente deste inventário.")
            ids=[str(row[0]) for row in matches]
            line=p.get("line") or (ids[0] if len(ids)==1 else "")
            if not line:
                from urllib.parse import urlencode
                return "/lotes?"+urlencode({"modo":"contagem","codigo":barcode})
            require(line in ids,"A variação selecionada não corresponde ao código.")
            ticket=p.get("ticket","")
            require(12<=len(ticket)<=100,"Reabra a contagem para continuar.")
            if not c.execute("INSERT OR IGNORE INTO inventory_reads VALUES(?,?)",(ticket,iid)).rowcount:return "/lotes?modo=contagem"
            c.execute("UPDATE inventory_lines SET counted=coalesce(counted,0)+1,version=version+1 WHERE id=?",(line,))
    detail=f"Contagem #{iid}"
    if a=="count_manual":detail+=f" · Linha {p.get('line')} · Quantidade {n}"
    if a=="count_scan":detail+=f" · Linha {line} · +1"
    record(c,u["name"],LABELS[a],detail)
    if a=="count_finish":return f"/dados?resultado={iid}"
    return "/dados" if a in ADMIN_ACTIONS else "/lotes?modo=contagem"

def h(value):return escape(str(value),quote=True)

def hidden(name,value):return f'<input type="hidden" name="{name}" value="{h(value)}">'

def form(s,action,body,label):
    return '<form class="flow" method="post">'+hidden("action",action)+hidden("csrf",s.u["csrf"])+body+'<button>'+label+'</button></form>'

def exports(i):
    return f'<a class="button" href="/inventario-exportar?id={i}&amp;fmt=pdf">Baixar PDF</a> <a class="button" href="/inventario-exportar?id={i}&amp;fmt=xlsx">Baixar Excel</a>'

def purge_progress(current):
    stages=("Validar senha","Selecionar dados","Confirmar exclusão","Concluído")
    markers=[]
    for number,label in enumerate(stages,1):
        attrs=' class="reached"' if number<=current else ""
        if number==current:attrs+=' aria-current="step"'
        markers.append(f'<li{attrs}>{label}</li>')
    title=f"Etapa {current} de {len(stages)} · {stages[current-1]}"
    return (f'<div class="lot-progress"><strong>{title}</strong>'
            f'<progress aria-label="Progresso da exclusão" aria-valuetext="{title}" value="{current}" max="{len(stages)}"></progress>'
            '<ol>'+''.join(markers)+'</ol></div>')

def admin_page(s):
    require(s.u["role"]=="admin","Acesso exclusivo do super admin.")
    c=s.c
    if s.q.get("resultado"):
        iid=int(s.q["resultado"])
        data=report(c,iid)
        body=f'<article><h2>{h(data["title"])}</h2><p>{h(data["filters"]["Situação"])}</p>'+exports(iid)
        body+='<div class="table-scroll"><table><thead><tr>'+''.join('<th>'+h(x)+'</th>' for x in data["headers"])+'</tr></thead><tbody>'
        for row in data["rows"]:
            label,style=status(row[4],row[5])
            body+='<tr>'+''.join('<td>'+h(v if v is not None else "—")+'</td>' for v in row[:-1])+f'<td><b class="inventory-{style}">{label}</b></td></tr>'
        return body+'</tbody></table></div><a href="/dados">Voltar aos dados</a></article>'
    password='<label>Sua senha<input type="password" required autocomplete="current-password" name="pw"></label>'
    inv=active(c)
    if "excluir" in s.q:
        step=c.execute("SELECT selection,nonce FROM purge_steps WHERE session=? AND expires>?",(s.u["token"],int(time.time()))).fetchone()
        if s.q["excluir"] not in ("etapas","categorias") or not step:
            current=1
            body=form(s,"purge_unlock",password,"Acessar exclusão")
        elif not step[0] or s.q["excluir"]=="categorias":
            current=2
            selected=set((step[0] or "").split())
            choices='<label><input type="checkbox" data-purge-all> Selecionar todas as categorias</label>'+"".join(f'<label><input type="checkbox" name="{k}" {"checked" if k in selected else ""}> {h(v)}</label>' for k,v in CATEGORIES.items())
            body=form(s,"purge_select",hidden("nonce",step[1])+'<fieldset class="notice-checks"><legend>Dados para excluir</legend>'+choices+'</fieldset>',"Avançar")
        else:
            current=3
            names="".join("<li>"+h(CATEGORIES[k])+"</li>" for k in step[0].split())
            body='<div class="purge-warning" role="alert"><strong>Atenção! Exclusão definitiva</strong><p>Todos os registros das categorias abaixo serão apagados, incluindo seus vínculos. Esta operação é irreversível.</p><ul>'+names+'</ul></div><a href="/dados?excluir=categorias">Revisar categorias selecionadas</a>'
            body+=form(s,"purge_execute",hidden("nonce",step[1])+'<label>Seu usuário<input required name="username" autocomplete="username"></label>'+password,"Confirmar exclusão definitiva")
        return '<article><h2>Excluir dados</h2>'+purge_progress(current)+body+'<a href="/dados">Voltar</a></article>'
    body='<article><h2>Exclusão concluída</h2>'+purge_progress(4)+'</article>' if s.q.get("excluido")=="1" else ""
    body+='<article><h2>Contagem de estoque</h2>'
    if inv:
        body+=f'<p>Contagem #{inv["id"]} aberta. O estoque está congelado.</p><a href="/lotes?modo=contagem">Conferir peças</a> '+exports(inv["id"])
        body+=form(s,"count_finish",hidden("inventory",inv["id"]),"Encerrar contagem e liberar estoque")
    else:body+='<p>Ao iniciar, o saldo é registrado e as movimentações ficam bloqueadas até o encerramento.</p>'+form(s,"count_start","","Iniciar contagem e congelar estoque")
    body+='</article>'
    previous=c.execute("SELECT id,closed FROM inventories WHERE closed IS NOT NULL ORDER BY id DESC")
    for i,closed in previous:body+=f'<article><h3>Contagem #{i} · encerrada</h3><a class="button" href="/dados?resultado={i}">Ver confronto</a> '+exports(i)+'</article>'
    return body+'<article><h2>Excluir dados</h2><a class="button" href="/dados?excluir=1">Excluir dados</a></article>'

def status(expected,counted):
    if counted is None:return "Pendente","pending"
    if counted==expected:return "✓ Conferido","match"
    return ("Excesso","over") if counted>expected else ("Falta","under")

def count_page(s):
    require("inventory_entry" in s.allowed,"Sem permissão para contagem.")
    inv=active(s.c)
    if not inv:return "<article><h2>Contagem de estoque</h2><p>Nenhuma contagem em andamento.</p></article>"
    iid=inv["id"]
    key=hidden("inventory",iid)
    rows=s.c.execute("SELECT * FROM inventory_lines WHERE inventory=? ORDER BY id",(iid,)).fetchall()
    code=s.q.get("codigo","")
    scan=key+hidden("ticket",secrets.token_urlsafe(18))
    candidates=[r for r in rows if code and r["barcode"]==code]
    if candidates:
        scan+=hidden("barcode",code)+'<label>Escolha a peça para o código '+h(code)+'<select name="line" required><option value="">Selecione a variação</option>'+''.join(f'<option value="{r["id"]}">{h(r["reference"])} · {h(r["variation"])} · {h(r["pricecode"])}</option>' for r in candidates)+'</select></label>'
    else:scan+='<label>Código de barras<input name="barcode" required autofocus autocomplete="off"></label>'
    body=f'<article><h2>Contagem #{iid}</h2><p>Estoque congelado. Cada leitura soma uma peça. No lançamento manual, informe o total contado.</p>'+form(s,"count_scan",scan,"Registrar leitura")+'</article>'
    body+='<article><div class="table-scroll"><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ("Referência / variação","Código de valor","Saldo inicial","Contado","Diferença","Situação","Lançamento manual"))+'</tr></thead><tbody>'
    for r in rows:
        n=r["counted"];expected=r["expected"];label,style=status(expected,n)
        manual=key+hidden("line",r["id"])+hidden("version",r["version"])+'<input aria-label="Quantidade contada" type="number" name="quantity" min="0" max="99999999" required>'
        body+=f'<tr><td>{h(r["reference"])} · {h(r["description"])} · {h(r["variation"])}</td><td>{h(r["pricecode"] or "Sem código")}</td><td>{expected}</td><td>{n if n is not None else "—"}</td><td>{format(n-expected,"+d") if n is not None else "—"}</td><td><b class="inventory-{style}">{label}</b></td><td>'+form(s,"count_manual",manual,"Salvar")+'</td></tr>'
    return body+'</tbody></table></div></article>'

def report(c,i):
    inv=c.execute("SELECT * FROM inventories WHERE id=?",(i,)).fetchone()
    require(inv,"Contagem inexistente.")
    rows=[]
    for r in c.execute("SELECT * FROM inventory_lines WHERE inventory=? ORDER BY id",(i,)):
        n=r["counted"];q=r["expected"]
        rows.append([r["reference"],r["description"],r["variation"],r["pricecode"],q,n,None if n is None else n-q,status(q,n)[0].replace("✓ ","")])
    filters={"Abertura (UTC)":inv["opened"],"Aberta por":inv["opener"],"Situação":"Em andamento"}
    if inv["closed"]:filters.update({"Situação":"Encerrada","Encerramento (UTC)":inv["closed"],"Encerrada por":inv["closer"]})
    return dict(kind="inventory",title=f"Contagem de estoque #{inv['id']}",filters=filters,charts=False,headers=["Referência","Descrição","Variação","Código de valor","Saldo inicial","Contado","Diferença","Situação"],rows=rows)
