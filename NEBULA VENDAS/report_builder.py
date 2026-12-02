"""Fontes de dados e montagem de relatórios personalizados."""
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape

# Cada consulta declara a granularidade, os campos e as permissões de origem.
SOURCES = {}
def source(key, title, permissions, fields, sql):
    columns = [field.partition("|") for field in fields.split(";")]
    SOURCES[key] = (title, permissions.split(), [(name, kind or "text") for name, _, kind in columns], sql)

PIECES = """SELECT u.id,l.id,date(u.created,'localtime'),s.name,r.code,r.description,v.color,v.name,v.size,
 d.name,p.code,CASE WHEN u.dest=1 AND u.price IS NOT NULL THEN u.amount END,l.phase,a.name,x.reason,
 CASE WHEN x.unit IS NOT NULL THEN 'Saiu' WHEN cu.unit IS NOT NULL THEN 'Reservada'
 WHEN u.dest=1 AND (l.id IS NULL OR l.phase='Conclusão') THEN 'Em estoque' ELSE 'Fora do estoque' END
 FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
 LEFT JOIN lots l ON l.id=u.lot LEFT JOIN suppliers s ON s.id=l.supplier LEFT JOIN prices p ON p.id=u.price
 LEFT JOIN dests d ON d.id=u.dest LEFT JOIN users a ON a.id=coalesce(l.creator,u.direct_by)
 LEFT JOIN stock_exits x ON x.unit=u.id LEFT JOIN cart_units cu ON cu.unit=u.id"""
PIECE_FIELDS="Peça|number;Lote|number;Data de inclusão|date;Fornecedor;Referência;Descrição;Código da cor;Cor;Tamanho;Destino;Código de valor;Valor aplicado|money;Etapa;Responsável;Motivo da saída;Situação"
source("pieces","Lançamentos por peça","lotes",PIECE_FIELDS,PIECES)
source("stock","Saldo em estoque por peça","produtos report_stock",PIECE_FIELDS,PIECES+" WHERE u.dest=1 AND (l.id IS NULL OR l.phase='Conclusão') AND x.unit IS NULL")
source("lots","Lotes","lotes","Lote|number;Abertura|date;Fornecedor;Etapa;Responsável;Conferente;Peças|number",
       """SELECT l.id,date(l.created,'localtime'),s.name,l.phase,a.name,b.name,(SELECT count(*) FROM units WHERE lot=l.id)
       FROM lots l JOIN suppliers s ON s.id=l.supplier LEFT JOIN users a ON a.id=l.creator LEFT JOIN users b ON b.id=l.checker""")
source("sales","Vendas por promissória","report_sales","Venda|number;Data da venda|date;Vencimento|date;Operador;Peças|number;Faturamento|money",
       """SELECT n.id,date(n.created,'localtime'),n.due,n.operator_name,(SELECT count(*) FROM notes_items i WHERE i.sale=n.id),n.total FROM notes_sales n WHERE NOT EXISTS(SELECT 1 FROM order_sales o WHERE o.sale=n.id)""")
source("orders","Pedidos confirmados","pedidos report_sales","Pedido|number;Cliente;Data da venda|date;Vencimento|date;Forma de pagamento;Operador;Total|money",
       """SELECT n.id,c.name,date(n.created,'localtime'),n.due,o.method,n.operator_name,n.total FROM order_sales o JOIN notes_sales n ON n.id=o.sale JOIN customers c ON c.id=n.customer""")
source("bills","Contas a pagar por parcela","pagar","Credor;Descrição;Parcela|number;Vencimento|date;Forma prevista;Valor|money;Pago|money;Saldo a pagar|money;Cancelada",
       """SELECT b.creditor,b.description,p.seq,p.due,b.method,p.amount,coalesce(sum(t.amount),0),
       CASE WHEN p.canceled THEN 0 ELSE p.amount-coalesce(sum(t.amount),0) END,CASE WHEN p.canceled THEN 'Sim' ELSE 'Não' END
       FROM payable_parts p JOIN payable_bills b ON b.id=p.bill LEFT JOIN payable_payments t ON t.part=p.id GROUP BY p.id""")
source("receivables","Contas a receber por parcela","receber","Cliente;Origem ou descrição;Parcela|number;Vencimento|date;Forma prevista;Valor|money;Recebido|money;Saldo a receber|money;Cancelada",
       """SELECT b.debtor,b.description,p.seq,p.due,b.method,p.amount,coalesce(sum(t.amount),0),
       CASE WHEN p.canceled THEN 0 ELSE p.amount-coalesce(sum(t.amount),0) END,CASE WHEN p.canceled THEN 'Sim' ELSE 'Não' END
       FROM receivable_parts p JOIN receivable_bills b ON b.id=p.bill LEFT JOIN receivable_payments t ON t.part=p.id GROUP BY p.id""")
source("sold","Itens vendidos e origens","report_sales","Venda|number;Data da venda|date;Operador;Peça|number;Produto;Referência;Fornecedor;Grupo;Código de valor;Valor vendido|money",
       """SELECT n.id,date(n.created,'localtime'),n.operator_name,i.unit,i.product,o.reference,o.supplier,o.supplier_group,i.pricecode,i.amount
       FROM notes_items i JOIN notes_sales n ON n.id=i.sale LEFT JOIN sale_origins o ON o.sale=i.sale AND o.unit=i.unit""")
source("customers","Clientes","clientes","Cliente|number;Nome;Contato","SELECT id,name,contact FROM customers")
source("purchases","Compras por cliente","clientes customer_history","Cliente;Venda|number;Data da compra|date;Vencimento|date;Operador;Produto;Código de valor;Valor|money",
       """SELECT c.name,n.id,date(n.created,'localtime'),n.due,n.operator_name,i.product,i.pricecode,i.amount
       FROM customers c JOIN notes_sales n ON n.customer=c.id JOIN notes_items i ON i.sale=n.id""")
source("catalog","Referências e variações","referencias","Referência;Descrição;Tipo;Preço geral|money;Tamanho;Código da cor;Cor;Preço da variação|money",
       "SELECT r.code,r.description,r.kind,r.amount,v.size,v.color,v.name,v.amount FROM refs r LEFT JOIN variants v ON v.ref=r.id")
source("vendors","Fornecedores e preços","fornecedores","Fornecedor;Grupo;Código de valor;Preço|money;Código de barras",
       "SELECT s.name,g.name,p.code,p.amount,p.barcode FROM suppliers s LEFT JOIN groups_ g ON g.supplier=s.id LEFT JOIN prices p ON p.grp=g.id")
source("barcodes","Histórico de códigos de barras","fornecedores barcode_history","Data|date;Fornecedor;Grupo;Código de valor;Código de barras;Origem;Responsável",
       """SELECT date(h.recorded,'localtime'),s.name,g.name,p.code,h.barcode,h.source,u.name FROM barcode_history h
       JOIN prices p ON p.id=h.price JOIN groups_ g ON g.id=p.grp JOIN suppliers s ON s.id=g.supplier LEFT JOIN users u ON u.id=h.actor""")
source("destinations","Destinos","auxiliares","Destino;Identificador|number","SELECT name,id FROM dests")
source("sizes","Grades de tamanho","auxiliares","Tamanho","SELECT name FROM sizes")
source("trace","Rastreio de peças","logs trace","Data|date;Peça|number;Lote|number;Fornecedor;SKU;Responsável;Evento;Estado","SELECT date(created,'localtime'),unit,lot,supplier,sku,actor,event,state FROM piece_trace")
source("vendortrace","Rastreio de fornecedores","logs trace","Data|date;Fornecedor;Responsável;Evento;Detalhe","SELECT date(created,'localtime'),supplier,actor,event,detail FROM supplier_trace")
source("audit","Logs de atividades","logs","Data|date;Responsável;Ação;Detalhe","SELECT date(created,'localtime'),actor,action,detail FROM audit_log")
source("users","Usuários","usuarios","Usuário;Perfil;Situação","SELECT u.name,u.role,CASE WHEN r.uid IS NULL THEN 'Ativo' ELSE 'Excluído' END FROM users u LEFT JOIN removed_users r ON r.uid=u.id")
source("counts","Contagem física","dados","Contagem|number;Abertura|date;Encerramento|date;Responsável;Referência;Descrição;Variação;Código de valor;Código de barras;Esperado|number;Contado|number;Diferença|number",
       """SELECT h.id,date(h.opened,'localtime'),date(h.closed,'localtime'),h.opener,i.reference,i.description,i.variation,i.pricecode,i.barcode,i.expected,i.counted,i.counted-i.expected
       FROM inventories h LEFT JOIN inventory_lines i ON i.inventory=h.id""")

source("notices","Minhas notificações","","Data|date;Categoria;Resumo;Leitura",
       """SELECT date(n.created,'localtime'),n.category,n.summary,CASE WHEN i.seen=1 THEN 'Lida' ELSE 'Não lida' END
       FROM notice_inbox i JOIN notices n ON n.id=i.notice WHERE i.uid=?""")
source("messages","Minhas conversas e chat geral","","Data|date;Remetente;Destinatário;Mensagem",
       """SELECT date(m.created,'localtime'),a.name,coalesce(b.name,'Conversa geral'),m.body FROM chat_messages m
       JOIN users a ON a.id=m.sender LEFT JOIN users b ON b.id=m.recipient WHERE m.recipient IS NULL OR m.sender=? OR m.recipient=?""")
source("cart","Meu carrinho em andamento","loja","Peça|number;Cliente;Referência;Descrição;Tamanho;Cor;Código de valor;Valor|money",
       """SELECT u.id,c.name,r.code,r.description,v.size,v.name,p.code,u.amount FROM sales_carts sc
       JOIN customers c ON c.id=sc.customer JOIN cart_units cu ON cu.operator=sc.operator JOIN units u ON u.id=cu.unit
       JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref LEFT JOIN prices p ON p.id=u.price WHERE sc.operator=?""")

def permitted(key, allowed):
    return key in SOURCES and set(SOURCES[key][1]) <= allowed

OPS={"contains":"contém","eq":"igual a","ne":"diferente de","ge":"a partir de","le":"até","empty":"está vazio","filled":"está preenchido"}
def prepare(raw, allowed, uid):
    try:
        cfg=json.loads(raw)
    except (ValueError,TypeError):
        raise ValueError("Configuração inválida.")
    if not isinstance(cfg,dict) or not isinstance(cfg.get("source"),str) or not permitted(cfg["source"],allowed):
        raise ValueError("Fonte indisponível para esta conta.")
    title,_,fields,sql=SOURCES[cfg["source"]]
    ids=[f"c{i}" for i in range(len(fields))]
    info=dict(zip(ids,fields))
    def field(key):
        if not isinstance(key,str) or key not in info:raise ValueError("Campo inválido.")
        return key
    def keys(name):
        values=cfg.get(name,[])
        if not isinstance(values,list):raise ValueError("Seleção inválida.")
        return list(dict.fromkeys(field(k) for k in values))
    cols=keys("columns")
    charts=keys("charts")
    if not cols:raise ValueError("Selecione pelo menos uma coluna.")
    if charts and "report_charts" not in allowed:raise ValueError("Dashboard não autorizado.")
    def measure(metric,calc):
        if not isinstance(calc,str) or calc not in ("sum","avg","min","max","distinct"):raise ValueError("Cálculo inválido.")
        if metric=="count":return "count(*)","Quantidade de registros",False
        label,kind=info[field(metric)]
        if kind not in ("money","number") and calc!="distinct":raise ValueError("Escolha um campo numérico para calcular.")
        money=kind=="money" and calc!="distinct"
        function={"sum":"Soma","avg":"Média","min":"Mínimo","max":"Máximo","distinct":"Contagem distinta"}[calc]
        if calc=="distinct":expr=f"count(distinct {metric})"
        elif calc=="avg":expr=f"coalesce(round(avg({metric}),{0 if money else 2}),0)"
        else:expr=f"coalesce({calc}({metric}),0)"
        return expr,function+" de "+label,money
    metric=cfg.get("metric","count")
    summary=measure(metric,cfg.get("calc","sum"))
    overrides=cfg.get("chartMetrics",{})
    if not isinstance(overrides,dict):raise ValueError("Configuração de gráficos inválida.")
    measures={}
    for k in charts:
        item=overrides.get(k)
        if item is not None and not isinstance(item,dict):raise ValueError("Indicador inválido.")
        measures[k]=summary if not item else measure(item.get("metric","count"),item.get("calc","sum"))
    sort=field(cfg["sort"]) if cfg.get("sort") else cols[0]
    conditions,params,labels=[],[uid]*sql.count("?"),{}
    rules=cfg.get("rules",[])
    if not isinstance(rules,list) or len(rules)>100:raise ValueError("Use até 100 filtros.")
    for idx,rule in enumerate(rules,1):
        if not isinstance(rule,dict):raise ValueError("Filtro inválido.")
        k=field(rule.get("field"))
        op=rule.get("op")
        if not isinstance(op,str) or op not in OPS:raise ValueError("Comparação inválida.")
        label,kind=info[k]
        value=str(rule.get("value","")).strip()
        labels[f"{idx}. {label} {OPS[op]}"]=value if op not in ("empty","filled") else "✓"
        if op in ("empty","filled"):
            conditions.append(f"NULLIF({k},'') IS "+("NOT NULL" if op=="filled" else "NULL"))
            continue
        if not value or len(value)>300:raise ValueError("Preencha o valor de cada filtro.")
        if kind in ("number","money"):
            try:
                n=Decimal(value.replace(",","."))
                if kind=="money":n*=100
                if not n.is_finite() or abs(n)>2**63-1 or n!=n.to_integral_value():raise ValueError()
                value=int(n)
            except (InvalidOperation,ValueError):raise ValueError(f"Valor inválido em {label}.")
        if kind=="date":value=date.fromisoformat(value).isoformat()
        if op=="contains":
            if kind!="text":raise ValueError("Use uma comparação numérica ou de data.")
            conditions.append(f"instr(lower({k}),lower(?))>0")
        else:
            symbol={"eq":"=","ne":"!=","le":"<=","ge":">="}[op]
            conditions.append(f"{k} {symbol} ? COLLATE NOCASE")
        params.append(value)
    join=" OR " if cfg.get("match")=="any" else " AND "
    base=f"WITH src({','.join(ids)}) AS ({sql}), filtered AS (SELECT * FROM src"+(" WHERE "+join.join(conditions) if conditions else "")+") "
    name=str(cfg.get("name","")).strip()
    if not isinstance(cfg.get("name",""),str):raise ValueError("Título inválido.")
    if len(name)>100:raise ValueError("Use até 100 caracteres no título.")
    return cfg,dict(title=name or title,fields=info,cols=cols,charts=charts,metric=metric,base=base,params=params,
                    summary=summary,measures=measures,order=sort+(" DESC" if cfg.get("descending") else " ASC"),labels=labels)

def capture(db,cfg,options):
    f=options["fields"]
    cols=options["cols"]
    def query(statement):
        return db.execute(options["base"]+statement,options["params"])

    metric=options["metric"]
    agg,name,money=options["summary"]
    records=query("SELECT count(*) FROM filtered").fetchone()[0]
    grouped=bool(cfg.get("grouped"))
    grain=cfg.get("grain","day")
    def dimension(k):
        if f[k][1]=="date" and grain in ("month","year"):
            return f"substr({k},1,{7 if grain=='month' else 4})"
        return k
    money_cols=[i for i,k in enumerate(cols) if f[k][1]=="money"]
    headers=[f[k][0] for k in cols]
    if grouped:
        groups=",".join(dimension(k) for k in cols)
        order_key=options["order"].split()[0]
        order=dimension(order_key) if order_key in cols else agg
        order+=" DESC" if cfg.get("descending") else " ASC"
        rows=[list(r) for r in query(f"SELECT {groups},{agg} FROM filtered GROUP BY {groups} ORDER BY {order}")]
        headers.append(name)
        if money:money_cols.append(len(cols))
    else:
        rows=[list(r) for r in query(f"SELECT {','.join(cols)} FROM filtered ORDER BY "+options["order"])]
    rankings={}
    money_ranks=[]
    for k in options["charts"]:
        chart_agg,caption,chart_money=options["measures"][k]
        chart_name=caption+" por "+f[k][0]
        group=dimension(k)
        if f[k][1]=="money":
            group=f"printf('R$ %.2f',{k}/100.0)"
        rankings[chart_name]=dict(query(f"SELECT CASE WHEN {k} IS NULL THEN 'Sem informação' ELSE cast({group} AS text) END,{chart_agg} AS total FROM filtered GROUP BY 1 ORDER BY total DESC,1 LIMIT 10"))
        if chart_money:money_ranks.append(chart_name)
    metrics={"Registros":records}
    amounts={}
    if metric!="count":
        (amounts if money else metrics)[name]=query(f"SELECT {agg} FROM filtered").fetchone()[0]
    return dict(kind="custom",source=cfg["source"],title=options["title"],rows=rows,headers=headers,
                money_columns=money_cols,charts=bool(rankings),rankings=rankings,
                money_ranks=money_ranks,metrics=metrics,money_metrics=amounts,filters=options["labels"],
                note=SOURCES[cfg["source"]][0]+(" · Qualquer filtro" if cfg.get("match")=="any" else " · Todos os filtros")+
                (" · Gráficos com os dez maiores resultados por agrupamento." if rankings else ""))

def editor(screen):
    allowed=screen.allowed
    db=screen.c
    uid=screen.u["id"]
    def h(v):return escape(str(v),quote=True)
    sources={k:{"title":v[0],"fields":v[2]} for k,v in SOURCES.items() if permitted(k,allowed)}
    initial={}
    presets=[]
    for pid,name,raw in db.execute("SELECT id,name,config FROM builder_presets WHERE owner=? ORDER BY name",(uid,)):
        cfg=json.loads(raw)
        if cfg["source"] not in sources:continue
        presets.append(f'<a class="tag" href="?modelo_pessoal={pid}">{h(name)}</a>')
        if str(pid)==screen.q.get("modelo_pessoal"):initial=cfg
    history=[]
    for token,title,stamp,src,raw in db.execute("""SELECT h.token,h.title,strftime('%d/%m/%Y %H:%M',h.created,'localtime'),h.source,h.config
        FROM report_history h JOIN report_runs r ON r.token=h.token WHERE owner=? AND h.config IS NOT NULL AND h.created>datetime('now','-7 days')
        ORDER BY h.created DESC,h.rowid DESC""",(uid,)):
        if src not in sources:continue
        actions=f'<a href="/relatorios?resultado={h(token)}">Abrir resultado</a>' if {"report_run","relatorios"}<=allowed else ""
        if raw:
            actions+=f' <a href="?recuperar={h(token)}">Reutilizar filtros</a>'
            if token==screen.q.get("recuperar"):initial=json.loads(raw)
        history.append(f'<li><strong>{h(title)}</strong> · {stamp} {actions}</li>')
    help_window="""<dialog id="builder-help" aria-labelledby="builder-help-title"><header><h2 id="builder-help-title">Como montar um relatório</h2>
    <button type="button" data-help-close>Fechar</button></header><ol>
    <li><strong>Escolha a fonte.</strong> Em “Itens vendidos e origens”, cada linha representa uma peça. Em “Vendas por promissória”, cada linha representa uma venda.</li>
    <li><strong>Monte a tabela.</strong> Marque as colunas desejadas, escolha a ordenação e dê um nome ao relatório.</li>
    <li><strong>Combine filtros.</strong> Para consultar um mês, adicione duas condições à data: “a partir de” para o primeiro dia e “até” para o último. Use “Todos” para aplicar as duas.</li>
    <li><strong>Monte o dashboard.</strong> Para ver faturamento por fornecedor, escolha “Itens vendidos e origens”, some “Valor vendido” e marque “Fornecedor”. Marque também “Referência” para ganhar outro gráfico. Cada gráfico pode usar o indicador da tabela ou um cálculo próprio.</li>
    <li><strong>Gere ou salve.</strong> Abra o resultado para conferir os detalhes ou exportar. “Salvar filtros” guarda sua configuração para outras datas. No histórico, “Reutilizar filtros” recupera a montagem de um relatório personalizado por sete dias.</li></ol></dialog>"""
    body='<article><header class="recent-head"><h2>Montar relatório</h2><button type="button" id="builder-help-open">Ajuda</button></header>'+help_window
    if screen.q.get("salvo"):body+='<p role="status">Filtros salvos.</p>'
    if sources:
        options=''.join(f'<option value="{k}">{h(v["title"])}</option>' for k,v in sources.items())
        body+=f"""<form method="post" id="report-builder" data-sources="{h(json.dumps(sources))}" data-initial="{h(json.dumps(initial))}">
        <input type="hidden" name="csrf" value="{h(screen.u["csrf"])}"><input type="hidden" name="builder">
        <div class="report-fields"><label>Fonte dos dados<select id="rb-source">{options}</select></label>
        <label>Nome do relatório<input id="rb-name" maxlength="100" placeholder="Ex.: Vendas por fornecedor"></label></div>
        <div class="report-fields"><label>Formato da tabela<select id="rb-mode"><option value="detail">Uma linha por registro</option><option value="group">Agrupar pelas colunas e calcular o indicador</option></select></label>
        <label>Datas nos agrupamentos e gráficos<select id="rb-grain"><option value="day">Dia</option><option value="month">Mês</option><option value="year">Ano</option></select></label></div>
        <fieldset><legend>Colunas da tabela</legend><div class="rb-options" id="rb-cols"></div></fieldset>
        <fieldset><legend>Filtros</legend><label>Incluir linhas que atendam a<select id="rb-match"><option value="all">Todos os filtros</option><option value="any">Pelo menos um filtro</option></select></label>
        <div id="rb-rules"></div><button type="button" id="rb-add">Adicionar filtro</button></fieldset>
        <div class="report-fields"><label>Ordenar por<select id="rb-sort"></select></label><label>Ordem<select id="rb-dir"><option>Crescente</option><option>Decrescente</option></select></label>
        <label>Cálculo<select id="rb-calc"><option value="sum">Soma</option><option value="avg">Média</option><option value="min">Mínimo</option><option value="max">Máximo</option><option value="distinct">Contagem distinta</option></select></label><label>Campo do indicador<select id="rb-metric"></select></label></div>"""
        if "report_charts" in allowed:body+='<fieldset><legend>Dashboard · um gráfico por campo marcado</legend><div class="rb-options" id="rb-charts"></div></fieldset>'
        body+='<div class="rb-actions">'
        if {"relatorios","report_run"}<=allowed:body+='<button name="action" value="report_run">Gerar e visualizar</button>'
        if "report_save" in allowed:body+='<button name="action" value="report_save">Salvar filtros</button>'
        body+='</div></form>'
    else:body+='<p>Nenhuma fonte de dados liberada para esta conta.</p>'
    return (body+'</article><article><h2>Meus filtros salvos</h2>'+(' '.join(presets) or '<p>Nenhum filtro salvo.</p>')+
            '</article><article><h2>Histórico do Criador · últimos 7 dias</h2>'+('<ul class="rb-history">'+''.join(history)+'</ul>' if history else '<p>Nenhum relatório neste período.</p>')+'</article>')
