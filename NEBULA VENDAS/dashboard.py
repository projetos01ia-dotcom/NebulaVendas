from datetime import date, timedelta
from html import escape
from urllib.parse import urlencode

WIDGETS = {"estoque":"Peças em estoque","valor_estoque":"Valor em estoque","lotes":"Lotes em andamento","refs":"Referências","fornecedores":"Fornecedores","supplier_activity":"Fornecedores mais ativos","sales":"Vendas e faturamento","trend":"Evolução de lotes abertos","phases":"Distribuição por etapa","recent":"Lotes recentes"}
PHASES = ("Inclusão","Conferência","Separação","Revisão","Conclusão")

def stock_value(db):
    return db.execute("""SELECT coalesce(sum(u.amount),0) AS applied,
                                coalesce(sum(coalesce(v.amount,r.amount)),0) AS reference,
                                count(*) AS pieces
        FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
        LEFT JOIN lots l ON l.id=u.lot
        WHERE u.dest=1 AND u.price IS NOT NULL AND (u.lot IS NULL OR l.phase='Conclusão')
          AND NOT EXISTS (SELECT 1 FROM stock_exits x WHERE x.unit=u.id)""").fetchone()

def dashboard_period(db, query):
    periods={"7":"7D","30":"30D","90":"Trimestre","365":"Ano"}
    days=int(query["dias"]) if query.get("dias") in periods else 30
    today=date.fromisoformat(db.execute("SELECT date('now','localtime')").fetchone()[0])
    start=today-timedelta(days=days-1)
    links=[]
    for n,label in periods.items():
        params={"dias":n}
        if query.get("etapa") in PHASES:params["etapa"]=query["etapa"]
        href=escape(urlencode(params))
        links.append(f'<a aria-current="{str(n==str(days)).lower()}" href="/inicio?{href}">{label}</a>')
    return start,today,days,"".join(links)

def supplier_activity(db,query):
    start,end,_,tabs=dashboard_period(db,query)
    ranking=db.execute("""SELECT s.name,count(u.id) AS pieces,count(DISTINCT l.id) AS lots
        FROM lots l JOIN suppliers s ON s.id=l.supplier LEFT JOIN units u ON u.lot=l.id
        WHERE date(l.created,'localtime') BETWEEN ? AND ?
        GROUP BY s.id ORDER BY pieces DESC,lots DESC,s.name COLLATE NOCASE,s.id LIMIT 10""",
        (start.isoformat(),end.isoformat())).fetchall()
    header=f'<header class="recent-head"><h2>Fornecedores mais ativos</h2><div class="period">{tabs}</div></header>'
    if not ranking:return '<article>'+header+'<p>Nenhum lote aberto neste período.</p></article>'
    rows=[]
    for name,pieces,lots in ranking:
        quantities=f'{pieces} {"peça" if pieces==1 else "peças"} · {lots} {"lote" if lots==1 else "lotes"}'
        rows.append(f'<div class="phase-row"><span>{escape(name)}</span><strong>{quantities}</strong>'
                    f'<progress aria-label="Peças de {escape(name)}" value="{pieces}" max="{ranking[0][1] or 1}"></progress></div>')
    return ('<article>'+header+f'<p>Até 10 fornecedores por quantidade de peças nos lotes abertos de {start:%d/%m/%Y} a {end:%d/%m/%Y}.</p>'
            +"".join(rows)+'</article>')

def trend(db, query):
    start,today,days,tabs=dashboard_period(db,query)
    counts = dict(db.execute("SELECT date(created,'localtime'),count(*) FROM lots WHERE date(created,'localtime') BETWEEN ? AND ? GROUP BY 1",(start.isoformat(),today.isoformat())))
    values = [counts.get((start+timedelta(days=i)).isoformat(),0) for i in range(days)]
    chart=daily_chart(start,today,values,[f"{n} lote(s)" for n in values],"lots-area",
                      f"Lotes abertos nos últimos {days} dias, total {sum(values)}, máximo diário {max(values)}")
    return (f'<article class="trend"><header><h2>Lotes abertos por dia</h2><div class="period">{tabs}</div></header>'
            f'<p>{sum(values)} lote(s) no período</p>{chart}</article>')

def daily_chart(start,today,values,labels,area_id,description):
    days=len(values)
    peak=max(1,max(values))
    points=[(14+i*572/(days-1),135-v*110/peak) for i,v in enumerate(values)]
    line=" ".join(f"{x:.1f},{y:.1f}" for x,y in points)
    marks="".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3"><title>{(start+timedelta(days=i)):%d/%m} · {labels[i]}</title></circle>' for i,(x,y) in enumerate(points) if i % max(1,days//7)==0 or i==days-1)
    return f'''<svg role="img" aria-label="{description}" viewBox="0 0 600 148">
    <defs><linearGradient id="{area_id}" x2="0" y2="1"><stop stop-color="#10bf8c" stop-opacity=".42"/><stop offset="1" stop-color="#10bf8c" stop-opacity=".02"/></linearGradient></defs>
    <path d="M14 25H586 M14 80H586 M14 135H586" stroke="#263330" stroke-dasharray="3 5"/>
    <polygon points="14,135 {line} 586,135" fill="url(#{area_id})"/><polyline points="{line}" fill="none" stroke="#20d69b" stroke-width="3"/>{marks}</svg>
    <div class="axis"><span>{start:%d/%m}</span><span>{today:%d/%m}</span></div>'''

def sales_activity(db,query,money):
    start,end,days,tabs=dashboard_period(db,query)
    daily=db.execute("""SELECT date(n.created,'localtime'),sum(n.total),count(*),
                        sum((SELECT count(*) FROM notes_items i WHERE i.sale=n.id))
                        FROM notes_sales n WHERE date(n.created,'localtime') BETWEEN ? AND ?
                        GROUP BY 1""",(start.isoformat(),end.isoformat())).fetchall()
    by_day={day:(amount,orders,pieces) for day,amount,orders,pieces in daily}
    points=[by_day.get((start+timedelta(days=i)).isoformat(),(0,0,0)) for i in range(days)]
    revenue,orders,pieces=map(sum,zip(*points))
    lifetime=db.execute("SELECT coalesce(sum(total),0) FROM notes_sales").fetchone()[0]
    def quantities(n,p):
        return f'{n} {"venda" if n==1 else "vendas"} · {p} {"peça" if p==1 else "peças"}'
    chart=daily_chart(start,end,[v for v,_,_ in points],
                      [f"{money(v)} · {quantities(n,p)}" for v,n,p in points],
                      "sales-area",f"Faturamento diário nos últimos {days} dias. Total de {money(revenue)} no período.")
    return (f'<article class="trend"><header><h2>Vendas e faturamento</h2><div class="period">{tabs}</div></header>'
            f'<dl class="sales-metrics"><div><dt>Faturamento no período</dt><dd>{money(revenue)}</dd></div>'
            f'<div><dt>Vendido no período</dt><dd>{quantities(orders,pieces)}</dd></div>'
            f'<div><dt>Faturamento acumulado</dt><dd>{money(lifetime)}</dd></div></dl>'
            f'<p>Faturamento por dia</p>{chart}</article>')

def distribution(db):
    counts=dict(db.execute("SELECT phase,count(*) FROM lots GROUP BY phase"))
    total=sum(counts.values())
    rows=""
    for phase in PHASES:
        n=counts.get(phase,0)
        pct=round(100*n/total) if total else 0
        rows+=f'<div class="phase-row"><span>{phase}</span><strong>{n} · {pct}%</strong><progress value="{n}" max="{total or 1}" aria-label="{phase}"></progress></div>'
    return '<article><h2>Lotes por etapa</h2>'+rows+'</article>'

def recent(db,can_open,query=None):
    query=query or {}
    phase=query.get("etapa","")
    if phase not in PHASES:phase=""
    tabs=""
    for name in ("",*PHASES):
        href=urlencode({"dias":query.get("dias","30"),"etapa":name})
        tabs+=f'<a aria-current="{str(name==phase).lower()}" href="/inicio?{escape(href)}">{name or "Todos"}</a>'
    rows=""
    for lid,name,created,phase,qty in db.execute("""SELECT l.id,s.name,strftime('%d/%m/%Y',l.created,'localtime'),l.phase,count(u.id)
            FROM lots l JOIN suppliers s ON s.id=l.supplier LEFT JOIN units u ON u.lot=l.id WHERE (?='' OR l.phase=?) GROUP BY l.id ORDER BY l.id DESC LIMIT 8""",(phase,phase)):
        label=f'LT-{lid:04}'
        if can_open:label=f'<a href="/lotes?id={lid}">{label}</a>'
        rows+=f'<tr><td>{label}</td><td>{escape(name)}</td><td>{created}</td><td>{qty}</td><td><span class="tag">{escape(phase)}</span></td></tr>'
    table='<div class="table-scroll"><table><thead><tr><th>Lote</th><th>Fornecedor</th><th>Abertura</th><th>Peças</th><th>Etapa</th></tr></thead><tbody>'+rows+'</tbody></table></div>'
    return '<article><header class="recent-head"><h2>Lotes recentes</h2><div class="period">'+tabs+'</div></header>'+(table if rows else '<p>Nenhum lote registrado.</p>')+'</article>'
