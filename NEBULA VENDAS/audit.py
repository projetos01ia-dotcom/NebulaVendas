"""Auditoria de operações e histórico independente do cadastro de origem."""
from html import escape
from urllib.parse import urlencode

from communication import ACTIONS
from access import selected_grants

def record(c,actor,action,detail=""):
    c.execute("INSERT INTO audit_log(actor,action,detail) VALUES(?,?,?)",(actor,action,detail))

def action_info(a,p):
    key="delete_"+p.get("table","") if a=="delete" else a
    label=ACTIONS.get(key,(None,key))[1]
    fields={"id":"Registro","lot":"Lote","supplier":"Fornecedor","grp":"Grupo","variant":"SKU","ref":"Referência","uid":"Usuário","name":"Nome","code":"Código","qty":"Quantidade","barcode":"Código de barras","reason":"Motivo"}
    if a.startswith(("payable_","receivable_","order_")):
        fields.update(creditor="Credor",method="Forma de pagamento",previous="Vencimento anterior",due="Vencimento",paid="Data de pagamento",parts="Parcelas",customer="Cliente",unit="Peça")
    if a in ("permissions","user"):
        p={**p,"permissions":", ".join(sorted(selected_grants(p)))}
        fields["permissions"]="Permissões"
    fields.update(amount="Valor",size="Tamanho",color="Cor",description="Descrição",assigned="Conferente")
    return label," · ".join(f"{v}: {str(p[k])[:250]}" for k,v in fields.items() if p.get(k))

BASE="""SELECT u.id,u.lot,s.name AS supplier,r.code,v.size,v.color,v.name,r.description,
    l.phase,d.name AS dest,p.code AS price,u.dest AS dest_id,u.amount,x.reason,u.created,coalesce(creator.name,direct.name,'—') AS origin
    FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
    LEFT JOIN lots l ON l.id=u.lot LEFT JOIN suppliers s ON s.id=l.supplier LEFT JOIN dests d ON d.id=u.dest
    LEFT JOIN prices p ON p.id=u.price LEFT JOIN stock_exits x ON x.unit=u.id
    LEFT JOIN users creator ON creator.id=l.creator LEFT JOIN users direct ON direct.id=u.direct_by"""

def snapshot(c,r,who,event,new=False):
    uid=r["id"]
    prior=None if new else c.execute("SELECT cycle FROM piece_trace WHERE unit=? ORDER BY id DESC LIMIT 1",(uid,)).fetchone()
    sku=" · ".join(str(r[k]) for k in ("code","description","size","color","name") if r[k])
    state=[r["phase"] or "Entrada direta",r["dest"] or "Destino a definir"]
    if r["dest_id"]==1 and (r["price"] or not r["lot"]):state.append(f'{r["price"] or "Valor"} · R$ {r["amount"]//100},{r["amount"]%100:02d}')
    if r["reason"]:state.append("Saída: "+r["reason"])
    if event=="Posição inicial":state.append(f'Entrada registrada em {r["created"]} UTC por {r["origin"]}')
    tid=c.execute("INSERT INTO piece_trace(cycle,unit,lot,supplier,sku,actor,event,state) VALUES(?,?,?,?,?,?,?,?)",(prior[0] if prior else None,uid,r["lot"],r["supplier"],sku,who,event," · ".join(state))).lastrowid
    if not prior:c.execute("UPDATE piece_trace SET cycle=id WHERE id=?",(tid,))

def initialize(c):
    if not c.execute("SELECT 1 FROM audit_log WHERE action='Ativação da auditoria'").fetchone():
        c.execute("""INSERT INTO audit_log(created,actor,action,detail)
            SELECT created,'Registro anterior','Notificação anterior',summary FROM notices ORDER BY id""")
        for r in c.execute(BASE):snapshot(c,r,"Sistema","Posição inicial",True)
        c.execute("INSERT INTO supplier_trace(supplier,actor,event,detail) SELECT name,'Sistema','Posição inicial','Fornecedor já cadastrado' FROM suppliers")
        record(c,"Sistema","Ativação da auditoria","Posição inicial das peças existentes")

def apply(c,u,a,p,operation):
    label,details=action_info(a,p)
    who=u["name"] if "name" in u.keys() else str(u["id"])
    if a=="delete" and p.get("table") in ("lots","units"):
        clause="u.lot=?" if p["table"]=="lots" else "u.id=?"
        removed=c.execute(BASE+" WHERE "+clause,(p.get("id"),)).fetchall()
    else:removed=[]
    additions=a in ("direct","item")
    floor=c.execute("SELECT coalesce(max(id),0) FROM units").fetchone()[0] if additions else None
    if a=="assign":
        old=dict(c.execute("SELECT id,dest FROM units WHERE lot=?",(p.get("lot"),)))
    supplier=None
    if a in ("lot","group"):
        supplier=c.execute("SELECT name FROM suppliers WHERE id=?",(p.get("supplier"),)).fetchone()
    if a=="price" or (a=="delete" and p.get("table")=="groups_"):
        supplier=c.execute("SELECT s.name FROM suppliers s JOIN groups_ g ON g.supplier=s.id WHERE g.id=?",(p.get("grp") or p.get("id"),)).fetchone()
    if a=="barcode_edit" or (a=="delete" and p.get("table")=="prices"):
        supplier=c.execute("SELECT s.name FROM suppliers s JOIN groups_ g ON g.supplier=s.id JOIN prices p ON p.grp=g.id WHERE p.id=?",(p.get("id"),)).fetchone()
    if a=="delete" and p.get("table")=="suppliers":
        supplier=c.execute("SELECT name FROM suppliers WHERE id=?",(p.get("id"),)).fetchone()
    result=operation(c,u,a,p)
    if a=="supplier":supplier=(p["name"].strip(),)
    if supplier:details+=" · Fornecedor: "+supplier[0]
    if a=="lot" and result:details+=" · Lote #"+result.split("=")[-1]
    record(c,who,label,details)
    if supplier:
        c.execute("INSERT INTO supplier_trace(supplier,actor,event,detail) VALUES(?,?,?,?)",(supplier[0],who,label,details))
    for r in removed:snapshot(c,r,who,label)
    if additions:rows=c.execute(BASE+" WHERE u.id>?",(floor,))
    elif a in ("advance","accept","finish","approve","assign"):rows=c.execute(BASE+" WHERE u.lot=?",(p["lot"],))
    elif a=="stock_exit":rows=c.execute(BASE+" WHERE u.id=?",(p["id"],))
    else:return result
    if a=="assign":
        changed={i for i,d in c.execute("SELECT id,dest FROM units WHERE lot=?",(p["lot"],)) if d!=old.get(i)}
    for r in rows:
        if a!="assign" or r["id"] in changed:snapshot(c,r,who,label,additions)
    return result

def page(screen):
    q=screen.q
    supplier_view=q.get("modo")=="fornecedores"
    trace=q.get("modo")=="rastreio"
    navigation='<div class="flow"><a class="button" href="/logs">Atividades</a>'
    if "trace" in screen.allowed:navigation+='<a class="button" href="/logs?modo=rastreio">Rastreio de peças</a> <a class="button" href="/logs?modo=fornecedores">Rastreio de fornecedores</a>'
    if (supplier_view or trace) and "trace" not in screen.allowed:raise ValueError("Sem permissão para consultar o rastreio.")
    keys=(("peca","Nº da peça","unit"),("lote","Nº do lote","lot"),("fornecedor","Fornecedor","supplier"),("produto","Referência, descrição ou cor","sku"),("ciclo","Identificador do percurso","cycle")) if trace else (("usuario","Usuário","actor"),("acao","Ação","action"),("busca","Detalhe","detail"))
    fields='<input type="hidden" name="modo" value="rastreio">' if trace else ""
    if supplier_view:
        keys=(("fornecedor","Fornecedor","supplier"),("usuario","Usuário","actor"))
        fields='<input type="hidden" name="modo" value="fornecedores">'
    clauses=[];args=[]
    for k,title,col in keys:
        val=q.get(k,"").strip()
        fields+=f'<label>{title}<input name="{k}" value="{escape(val,quote=True)}"></label>'
        if val:
            numeric=col in ("unit","lot","cycle")
            clauses.append(col+"=?" if numeric else f"instr(lower({col}),lower(?))>0")
            args.append(val)
    for key,label,cmp in (("de","De",">="),("ate","Até","<=")):
        val=q.get(key,"")
        fields+=f'<label>{label}<input type="date" name="{key}" value="{escape(val,quote=True)}"></label>'
        if val:clauses.append(f"date(created,'localtime'){cmp}?");args.append(val)
    if q.get("antes","").isdigit():clauses.append("id<?");args.append(q["antes"])
    table="piece_trace" if trace else "audit_log"
    if supplier_view:table="supplier_trace"
    sql="SELECT *,strftime('%d/%m/%Y %H:%M:%S',created,'localtime') AS momento FROM "+table
    if clauses:sql+=" WHERE "+" AND ".join(clauses)
    records=screen.c.execute(sql+" ORDER BY id DESC LIMIT 51",args).fetchall()
    headings=("Data e hora","Usuário","Peça / percurso","Fornecedor / lote","Produto","Movimentação","Situação") if trace else ("Data e hora","Usuário","Ação","Detalhes")
    if supplier_view:headings=("Data e hora","Usuário","Fornecedor","Movimentação","Detalhes")
    rows=""
    for r in records[:50]:
        cells=[escape(r["momento"]),escape(r["actor"])]
        if trace:
            cells += [f'<a class="tag" href="/logs?modo=rastreio&amp;ciclo={r["cycle"]}">#{r["unit"]} · {r["cycle"]}</a>',escape(r["supplier"] or "Entrada direta")+(f' · LT-{r["lot"]:04}' if r["lot"] else ""),escape(r["sku"]),escape(r["event"]),escape(r["state"])]
        elif supplier_view:
            link=escape(urlencode({"modo":"rastreio","fornecedor":r["supplier"]}),quote=True)
            cells += [f'<a href="/logs?{link}">{escape(r["supplier"])}</a>',escape(r["event"]),escape(r["detail"])]
        else:cells += [escape(r["action"]),escape(r["detail"])]
        rows+="<tr>"+"".join("<td>"+v+"</td>" for v in cells)+"</tr>"
    more=""
    if len(records)>50:more='<a class="button" href="/logs?'+escape(urlencode({**q,"antes":records[49]["id"]}),quote=True)+'">Ver anteriores</a>'
    results='<div class="table-scroll"><table><thead><tr>'+"".join("<th>"+h+"</th>" for h in headings)+'</tr></thead><tbody>'+rows+'</tbody></table></div>' if rows else "<p>Nenhum registro encontrado.</p>"
    return navigation+'</div><article><h2>'+("Histórico de fornecedores" if supplier_view else "Rastreio de peças" if trace else "Atividades do sistema")+'</h2><form class="flow">'+fields+'<button>Filtrar</button></form>'+results+more+'</article>'
