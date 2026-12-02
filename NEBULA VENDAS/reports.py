"""Relatórios de lançamentos, com uma captura por geração para os dois formatos."""
import sales_reports
import report_builder
import json
import zlib
from collections import Counter
from datetime import date
from html import escape
from secrets import token_urlsafe

PHASES = ("Inclusão","Conferência","Separação","Revisão","Conclusão")
LABELS = {"start":"Abertura a partir de","end":"Abertura até","supplier":"Fornecedor","dest":"Destino","phase":"Etapa","lot":"Número do lote","ref":"Referência","color":"Cor","size":"Tamanho","price":"Código de valor","author":"Responsável pela inclusão"}
HEADERS = ("Lote","Abertura","Fornecedor","Etapa","Responsável","Conferente","Peça","Referência","Descrição","Cor","Tamanho","Código de valor","Destino","Valor (R$)")
SOURCES = {"supplier":"SELECT id,name FROM suppliers ORDER BY name","dest":"SELECT id,name FROM dests ORDER BY name","author":"SELECT id,name FROM users ORDER BY name"}

def esc(value): return escape(str(value),quote=True)

def currency(cents): return "R$ "+f"{cents/100:,.2f}".translate(str.maketrans(",.",".,"))

def filters(db,data):
    clean={k:str(data[k]).strip() for k in LABELS if data.get(k)}
    labels={}
    for key,value in clean.items():
        if len(value)>250:raise ValueError("Filtro muito longo.")
        if key in ("start","end"):
            labels[LABELS[key]]=date.fromisoformat(value).strftime("%d/%m/%Y")
        elif key in SOURCES:
            opts={str(k):v for k,v in db.execute(SOURCES[key])}
            if key=="dest":opts["pending"]="A definir"
            if value not in opts:raise ValueError("Opção de filtro indisponível.")
            labels[LABELS[key]]=opts[value]
        else:
            if key=="phase" and value not in PHASES:raise ValueError("Etapa inválida.")
            if key=="lot" and not value.isdecimal():raise ValueError("Use o número do lote.")
            labels[LABELS[key]]=value
    if clean.get("start","")>clean.get("end","9999-12-31"):raise ValueError("A data final deve ser igual ou posterior à inicial.")
    return clean,labels

def capture(db,query,title,charts):
    clean,labels=filters(db,query)
    clauses=[]
    params=[]
    columns={"start":"date(l.created,'localtime')>=?","end":"date(l.created,'localtime')<=?","supplier":"l.supplier=?","dest":"u.dest=?","phase":"l.phase=?","lot":"l.id=?","author":"l.creator=?"}
    search={"ref":"r.code","color":"v.color||' '||v.name","size":"v.size","price":"p.code"}
    for key,value in clean.items():
        if key=="dest" and value=="pending":
            clauses.append("u.id IS NOT NULL AND u.dest IS NULL")
            continue
        clauses.append(columns[key] if key in columns else f"instr(lower({search[key]}),lower(?))>0")
        params.append(value)
    sql="""SELECT l.id,strftime('%d/%m/%Y %H:%M',l.created,'localtime'),s.name,l.phase,a.name,coalesce(c.name,''),u.id,r.code,r.description,
           trim(v.color||' '||v.name),v.size,p.code,CASE WHEN u.id IS NULL THEN '' ELSE coalesce(d.name,'A definir') END,CASE WHEN u.dest!=1 OR (u.price IS NULL AND u.amount=0) THEN NULL ELSE u.amount END
           FROM lots l JOIN suppliers s ON s.id=l.supplier LEFT JOIN users a ON a.id=l.creator LEFT JOIN users c ON c.id=l.checker
           LEFT JOIN units u ON u.lot=l.id LEFT JOIN variants v ON v.id=u.variant LEFT JOIN refs r ON r.id=v.ref
           LEFT JOIN prices p ON p.id=u.price AND (u.dest=1 OR u.dest IS NULL) LEFT JOIN dests d ON d.id=u.dest"""
    if clauses:sql+=" WHERE "+" AND ".join(clauses)
    rows=[list(row) for row in db.execute(sql+" ORDER BY l.id DESC,u.id",params)]
    lots={row[0]:row[3] for row in rows}
    pieces=[r for r in rows if r[6] is not None]
    return dict(title=title,filters=labels,charts=charts,rows=rows,lots=len(lots),pieces=len(pieces),total=sum(r[-1] for r in pieces if r[-1] is not None),
                phases=dict(Counter(lots.values())),destinations=dict(Counter(r[-2] for r in pieces)))

STOCK_MODELS={"stock":"Estoque geral","movements":"Peças mais movimentadas","valuation":"Valores do estoque"}
STOCK_FIELDS=("supplier","ref","color","size","price")

def stock_snapshot(db,mid,query,charts):
    valuation=mid=="valuation"
    fields=(*STOCK_FIELDS,"start","end") if valuation else STOCK_FIELDS
    clean,labels=filters(db,{k:query[k] for k in fields if k in query})
    moving=mid=="movements"
    clauses=["u.dest=1","(u.lot IS NULL OR l.phase='Conclusão')"]
    if not moving and not valuation:clauses.append("x.unit IS NULL")
    columns={"supplier":"l.supplier","ref":"r.code","color":"v.color||' '||v.name","size":"v.size","price":"p.code"}
    for k in clean:
        if k in ("start","end"):
            comparison=">=" if k=="start" else "<="
            clauses.append(f"date(coalesce(l.approved_at,u.created),'localtime'){comparison}?")
            labels["Entrada a partir de" if k=="start" else "Entrada até"]=labels.pop(LABELS[k])
        else:clauses.append("l.supplier=?" if k=="supplier" else f"instr(lower({columns[k]}),lower(?))>0")
    sql="""SELECT r.code,r.description,trim(v.color||' '||v.name),v.size,
           coalesce(s.name,'Entrada direta'),coalesce(p.code,'Sem código'),count(*),count(x.unit),
           sum(CASE WHEN u.price IS NOT NULL THEN u.amount ELSE 0 END),
           sum(CASE WHEN x.unit IS NOT NULL AND u.price IS NOT NULL THEN u.amount ELSE 0 END),s.id
           FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
           LEFT JOIN lots l ON l.id=u.lot LEFT JOIN suppliers s ON s.id=l.supplier
           LEFT JOIN prices p ON p.id=u.price LEFT JOIN stock_exits x ON x.unit=u.id WHERE """
    groups=db.execute(sql+" AND ".join(clauses)+" GROUP BY r.id,v.id,s.id,p.id ORDER BY r.code,v.size,v.color,s.name,p.code",tuple(clean.values()))
    rows=[]
    references=Counter()
    suppliers=Counter()
    entries=exits=0
    original_value=departed_value=uncoded=0
    supplier_values=Counter()
    for *identity,quantity,out,entry_value,exit_value,supplier_id in groups:
        if valuation:
            entries+=quantity
            exits+=out
            original_value+=entry_value
            departed_value+=exit_value
            if supplier_id is not None:
                suppliers[identity[4]]+=quantity
                supplier_values[identity[4]]+=entry_value
            if identity[5]=="Sem código":uncoded+=quantity
            rows.append(identity+[quantity,out,quantity-out,entry_value,exit_value,entry_value-exit_value])
            continue
        volume=quantity+out if moving else quantity
        references[identity[0]]+=volume
        suppliers[identity[4]]+=volume
        entries+=quantity
        exits+=out
        rows.append(identity+([quantity,out,volume] if moving else [quantity]))
    if valuation:
        rows.sort(key=lambda row:(-row[-1],-row[-3],row[0],row[4]))
        money={"Valor em estoque":original_value-departed_value,"Valor das entradas":original_value,"Valor das baixas":departed_value}
        value_rank="Fornecedores por valor de entrada"
        return dict(kind=mid,title=STOCK_MODELS[mid],filters=labels,charts=charts,rows=rows,
                    note="Os valores usam o código aplicado na entrada. Peças sem código entram apenas nas quantidades. O período seleciona a data de entrada das peças; o saldo reflete as que continuam em estoque.",
                    headers=["Referência","Descrição","Cor","Tamanho","Fornecedor","Código de valor","Entradas","Baixas","Saldo (un.)","Entrada (R$)","Baixa (R$)","Saldo (R$)"],
                    money_columns=[9,10,11],money_metrics=money,money_rank=value_rank,
                    metrics={"Peças em estoque":entries-exits,"Peças recebidas sem código":uncoded},
                    rankings={"Fornecedores por peças recebidas":dict(suppliers.most_common(8)),value_rank:dict(supplier_values.most_common(8))})
    rows.sort(key=lambda row:(-references[row[0]],row[0],-row[-1]))
    unit="movimentações" if moving else "peças em estoque"
    metrics={"Entradas":entries,"Saídas registradas":exits,"Movimentações":entries+exits} if moving else {"Peças em estoque":entries,"Referências":len(references)}
    return dict(kind=mid,title=STOCK_MODELS[mid],filters=labels,charts=charts,rows=rows,
                headers=["Referência","Descrição","Cor","Tamanho","Fornecedor","Código de valor"]+(["Entradas","Saídas","Movimentações"] if moving else ["Quantidade"]),
                metrics=metrics,rankings={f"Referências com mais {unit}":dict(references.most_common(8)),f"Origens com mais {unit}":dict(suppliers.most_common(8))})

def metric_values(data):
    if "metrics" in data:return {**{k:currency(v) for k,v in data.get("money_metrics",{}).items()},**data["metrics"]}.items()
    return (("Lotes",data["lots"]),("Peças",data["pieces"]),("Valor das peças",currency(data["total"])))

def model(db,mid):
    if mid in sales_reports.MODELS:return sales_reports.MODELS[mid],{}
    if mid in STOCK_MODELS:return STOCK_MODELS[mid],{}
    if mid=="base":return "Lançamento Geral",{}
    if mid=="author":return "Lançamentos por usuários",{}
    row=db.execute("SELECT name,settings FROM report_models WHERE id=?",(mid,)).fetchone()
    if not row:raise ValueError("Relatório não encontrado.")
    return row[0],json.loads(row[1])

def save(db,user,action,data,allowed):
    if "builder" in data:
        if "criar_relatorios" not in allowed:raise ValueError("Acesso ao editor não autorizado.")
        if "role" in user.keys() and user["role"]=="admin":allowed=allowed|{"dados"}
        cfg,opts=report_builder.prepare(data["builder"],allowed,user["id"])
        if action=="report_save":
            if not cfg.get("name","").strip():raise ValueError("Informe um nome para salvar os filtros.")
            db.execute("""INSERT INTO builder_presets(owner,name,config) VALUES(?,?,?)
                ON CONFLICT(owner,name) DO UPDATE SET config=excluded.config""",(user["id"],opts["title"],json.dumps(cfg)))
            return "/criar_relatorios?salvo=1"
        if "relatorios" not in allowed:raise ValueError("Geração de relatório não autorizada.")
        return store_run(db,user["id"],report_builder.capture(db,cfg,opts),cfg["source"],cfg)
    clean,_=filters(db,data)
    charts="chart" in data
    if action=="report_save":
        name=data.get("name","").strip()
        if not 1<=len(name)<=100:raise ValueError("Informe um nome de até 100 caracteres.")
        db.execute("INSERT INTO report_models(name,settings) VALUES(?,?)",(name,json.dumps({**clean,"chart":charts})))
        return "/relatorios" if "relatorios" in allowed else "/criar_relatorios?salvo=1"
    if data.get("model")=="author" and not clean.get("author"):raise ValueError("Selecione o responsável pela inclusão.")
    title,_=model(db,data.get("model",""))
    if charts and "report_charts" not in allowed:raise ValueError("Dashboard de relatórios não autorizado.")
    mid=data.get("model")
    if mid in sales_reports.MODELS:
        if "report_sales" not in allowed:raise ValueError("Relatórios de vendas não autorizados.")
        clean,labels=filters(db,{k:v for k,v in clean.items() if k in ("ref","start","end")})
        for k,name in (("start","Venda a partir de"),("end","Venda até")):
            if k in clean:labels[name]=labels.pop(LABELS[k])
        snapshot=sales_reports.snapshot(db,mid,clean,charts,labels)
    elif mid in STOCK_MODELS:
        if "report_stock" not in allowed:raise ValueError("Relatórios de estoque não autorizados.")
        snapshot=stock_snapshot(db,mid,clean,charts)
    else:snapshot=capture(db,clean,title,charts)
    return store_run(db,user["id"],snapshot)

def store_run(db,uid,snapshot,source=None,config=None):
    token=token_urlsafe(20)
    db.execute("INSERT INTO report_runs(token,owner,data) VALUES(?,?,?)",(token,uid,zlib.compress(json.dumps(snapshot,ensure_ascii=False).encode())))
    if config is not None:
        db.execute("INSERT INTO report_history(token,title,source,config) VALUES(?,?,?,?)",(token,snapshot["title"],source,json.dumps(config)))
    return "/relatorios?resultado="+token

def load(db,uid,token,allowed):
    if "report_run" not in allowed:raise ValueError("Acesso ao relatório não autorizado.")
    row=db.execute("SELECT data FROM report_runs LEFT JOIN report_history USING(token) WHERE owner=? AND token=? AND (config IS NULL OR created>datetime('now','-7 days'))",(uid,token)).fetchone()
    if not row:raise ValueError("Resultado indisponível para esta conta.")
    data=json.loads(zlib.decompress(row[0]))
    if data.get("kind") in sales_reports.MODELS and "report_sales" not in allowed:raise ValueError("Relatórios de vendas não autorizados.")
    if data.get("kind") in STOCK_MODELS and "report_stock" not in allowed:raise ValueError("Relatórios de estoque não autorizados.")
    if data.get("kind")=="custom":
        if data["source"]=="counts" and db.execute("SELECT 1 FROM users WHERE id=? AND role='admin'",(uid,)).fetchone():allowed=allowed|{"dados"}
        if "criar_relatorios" not in allowed or not report_builder.permitted(data["source"],allowed):raise ValueError("Acesso à fonte não autorizado.")
    data["charts"]=data["charts"] and "report_charts" in allowed
    return data

def inputs(db,settings,charts):
    fields=""
    for k,label in LABELS.items():
        val=settings.get(k,"")
        if k in SOURCES or k=="phase":
            options=list(db.execute(SOURCES[k])) if k in SOURCES else [(s,s) for s in PHASES]
            if k=="dest":options.append(("pending","A definir"))
            options_html="".join(f'<option value="{esc(i)}" {"selected" if str(i)==val else ""}>{esc(n)}</option>' for i,n in options)
            control=f'<select name="{k}"><option value="">Todos</option>{options_html}</select>'
        else:
            typ="date" if k in ("start","end") else "number" if k=="lot" else "text"
            control=f'<input type="{typ}" name="{k}" value="{esc(val)}">'
        fields+=f'<label>{label}{control}</label>'
    if charts:
        fields+='<label><span><input style="width:auto" type="checkbox" name="chart" '+('checked' if settings.get("chart",True) else '')+'> Incluir dashboard</span></label>'
    return '<div class="report-fields">'+fields+'</div>'

def create_page(screen):
    fields='<label>Nome da configuração<input name="name" required maxlength="100"></label>'+inputs(screen.c,{},True)
    return report_builder.editor(screen)+'<details class="box"><summary>Modelo compartilhado de lançamentos</summary>'+screen.form("report_save",fields,"Salvar configuração compartilhada")+'</details>'

def page(screen):
    db,q=screen.c,screen.q
    if q.get("resultado"):
        token=q["resultado"]
        return preview(load(db,screen.u["id"],token,screen.allowed),token,screen.allowed,q.get("pagina","1"),q.get("secao","capa"))
    models=[("base","Lançamento Geral","{}"),("author","Lançamentos por usuários","{}"),*db.execute("SELECT id,name,settings FROM report_models ORDER BY name")]
    if "report_stock" in screen.allowed:models.extend((k,v,"{}") for k,v in STOCK_MODELS.items())
    if "report_sales" in screen.allowed:models.extend((k,v,"{}") for k,v in sales_reports.MODELS.items())
    selected=q.get("modelo")
    if selected is not None and not any(str(i)==selected for i,_,_ in models):
        raise ValueError("Relatório não encontrado.")
    buttons={"launch":"","stock":"","sales":""}
    for mid,name,settings in models:
        buttons["sales" if mid in sales_reports.MODELS else "stock" if mid in STOCK_MODELS else "launch"]+=(f'<button type="button" class="report-launch" data-report="{esc(mid)}" '
                  f'data-defaults="{esc(settings)}" aria-haspopup="dialog" aria-controls="report-window">'
                  f'<strong>{esc(name)}</strong><span>Abrir filtros</span></button>')
    fields='<input type="hidden" name="model">'+inputs(db,{},"report_charts" in screen.allowed)
    form=screen.form("report_run",fields,"Gerar e visualizar") or '<p>Você precisa da permissão de gerar relatórios para usar estes filtros.</p>'
    dialog=(f'<dialog id="report-window" data-initial="{esc(selected or "")}" aria-labelledby="report-title">'
            '<header><h2 id="report-title">Filtros do relatório</h2><button type="button" data-close-report aria-label="Fechar janela">Fechar</button></header>'
            +form+'</dialog>')
    groups="".join(f'<details class="box"><summary>{label}</summary><div class="report-directory">{buttons[k]}</div></details>' for k,label in (("launch","Relatório de lançamentos"),("stock","Relatório de estoque"),("sales","Relatório de vendas")) if buttons[k])
    if "criar_relatorios" in screen.allowed:
        links=[]
        for pid,name,raw in db.execute("SELECT id,name,config FROM builder_presets WHERE owner=? ORDER BY name",(screen.u["id"],)):
            if report_builder.permitted(json.loads(raw)["source"],screen.allowed):
                links.append(f'<a class="report-launch" href="/criar_relatorios?modelo_pessoal={pid}"><strong>{esc(name)}</strong><span>Abrir no editor</span></a>')
        if links:groups+='<details class="box"><summary>Meus relatórios personalizados</summary><div class="report-directory">'+''.join(links)+'</div></details>'
    return '<article><h2>Relatórios configurados</h2>'+groups+'</article>'+dialog

def preview(data,token,allowed,page,section="capa"):
    page=max(1,min(int(page),max(1,(len(data["rows"])+99)//100)))
    body='<article class="report-toolbar"><h2>'+('Visualização do relatório' if section=='capa' else esc(data["title"]))+'</h2>'
    downloads=""
    for ext in ("xlsx","pdf"):
        if "report_"+ext in allowed:downloads+=f'<a class="button" href="/exportar?resultado={esc(token)}&amp;formato={ext}">Baixar {ext.upper()}</a> '
    if data.get("kind")=="custom" and "criar_relatorios" in allowed:
        downloads+=f'<a class="tag" href="/criar_relatorios?recuperar={esc(token)}">Editar filtros ou salvar modelo</a>'
    if downloads:body+='<div class="report-downloads">'+downloads+'</div>'
    sections={"capa":"Capa"}
    panels={}
    if data["charts"]:
        if "indicators" in data:
            panels={f"indicador-{i}":item for i,item in enumerate(data["indicators"],1)}
            sections.update({key:item["title"] for key,item in panels.items()})
        else:sections["dashboard"]="Dashboard"
    sections["detalhes"]="Detalhes"
    section=section if section in sections else "capa"
    body+='<nav class="period" aria-label="Páginas do relatório">'+''.join(f'<a aria-current="{str(k==section).lower()}" href="/relatorios?resultado={esc(token)}&amp;secao={k}">{v}</a>' for k,v in sections.items())+'</nav></article>'
    if data.get("note"):body+="<p>"+esc(data["note"])+"</p>"
    if section=="capa" and ("indicators" in data or data.get("kind")=="custom"):
        body+='<div class="cards">'+''.join(f'<div class="card">{esc(k)}<strong>{esc(v)}</strong></div>' for k,v in metric_values(data))+'</div>'
    if section in panels:
        item=panels[section]
        body+='<article><h2>'+esc(item["title"])+'</h2><p>'+esc(item["description"])+'</p>'
        peak=max((r[item["metric"]] for r in item["values"]),default=0) or 1
        for row in item["values"]:
            value=row[item["metric"]]
            body+=f'<div class="phase-row"><span>{esc(row[0])}</span><strong>{currency(value) if item["metric"]==3 else value}</strong><progress max="{peak}" value="{value}"></progress></div>'
        if not item["values"]:return body+'<p>Nenhuma venda encontrada.</p></article>'
        body+='<div class="table-scroll"><table><thead><tr>'+''.join('<th>'+esc(k)+'</th>' for k in (item["heading"],"Vendas","Peças","Faturamento"))+'</tr></thead><tbody>'
        for key,orders,units,revenue in item["values"]:
            body+=f'<tr><td>{esc(key)}</td><td>{orders}</td><td>{units}</td><td>{currency(revenue)}</td></tr>'
        return body+'</tbody></table></div></article>'
    if section=="capa":return body+'<article class="report-cover"><small>NebulaVendas</small><h2>'+esc(data["title"])+'</h2><p>'+esc(filter_text(data))+'</p></article>'

    if section=="dashboard":
        body+='<div class="cards">'+''.join(f'<div class="card">{esc(label)}<strong>{esc(value)}</strong></div>' for label,value in metric_values(data))+'</div><div class="cols">' 
        for title,counts in series(data):
            body+='<article><h2>'+title+'</h2>'+''.join(f'<div class="phase-row"><span>{esc(k)}</span><strong>{currency(v) if (title==data.get("money_rank") or title in data.get("money_ranks",())) else v}</strong><progress max="{max((abs(n) for n in counts.values()),default=1) or 1}" value="{abs(v)}"></progress></div>' for k,v in counts.items())+'</article>'
        return body+'</div>'
    detail_title="Detalhes do relatório" if data.get("kind")=="custom" else "Detalhamento por produto" if "kind" in data else "Detalhamento por unidade"
    body+=f'<article><h2>{detail_title}</h2><div class="table-scroll"><table><thead><tr>'+''.join('<th>'+s+'</th>' for s in data.get("headers",HEADERS))+'</tr></thead><tbody>'
    for row in data["rows"][(page-1)*100:page*100]:
        values=[currency(v) if v is not None and i in data.get("money_columns",()) else v for i,v in enumerate(row)] if "kind" in data else [*row[:-1],currency(row[-1]) if row[-1]!=None else None]
        body+='<tr>'+''.join('<td>'+esc(v if v is not None else '—')+'</td>' for v in values)+'</tr>'
    body+='</tbody></table></div>'
    if not data["rows"]:body+='<p>Nenhum registro encontrado com esses filtros.</p>'
    for n,label in ((page-1,"Anterior"),(page+1,"Próxima")):
        if n>=1 and (n-1)*100<len(data["rows"]):body+=f'<a class="tag" href="/relatorios?resultado={esc(token)}&amp;secao=detalhes&amp;pagina={n}">{label}</a> '
    return body+'</article><a href="/relatorios">Voltar aos relatórios</a>'

def filter_text(data):
    return " · ".join(f"{k}: {v}" for k,v in data["filters"].items()) or ("Sem filtros" if data.get("kind")=="custom" else "Todas as vendas concluídas" if "indicators" in data else "Todas as peças em estoque" if data.get("kind")=="stock" else "Entradas e saídas registradas" if data.get("kind") in ("movements","valuation") else "Todos os lançamentos")

def series(data):
    if "rankings" in data:return data["rankings"].items()
    return (("Lotes por etapa",data["phases"]),("Peças por destino",data["destinations"]))
