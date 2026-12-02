"""Indicadores de vendas concluídas, calculados sobre os itens da promissória."""
from collections import defaultdict

MODELS = {"sales_revenue": "Vendas e faturamento", "sales_products": "Produtos e fornecedores mais vendidos"}

def snapshot(db, model, query, charts, labels):
    sql = """SELECT n.id,datetime(n.created,'localtime'),n.operator_name,
                    coalesce(o.reference,CASE WHEN instr(i.product,' · ')>0 THEN substr(i.product,1,instr(i.product,' · ')-1) ELSE i.product END),
                    i.product,coalesce(o.supplier,'Origem não registrada'),coalesce(o.supplier_group,'Grupo não registrado'),
                    coalesce(i.pricecode,'Sem código'),i.amount
             FROM notes_sales n JOIN notes_items i ON i.sale=n.id
             LEFT JOIN sale_origins o ON o.sale=i.sale AND o.unit=i.unit"""
    params = []
    conditions = []
    for key, operator in (("start",">="),("end","<=")):
        if query.get(key):
            conditions.append(f"date(n.created,'localtime'){operator}?")
            params.append(query[key])
    if query.get("ref"):
        conditions.append("instr(lower(coalesce(o.reference,i.product)),lower(?))>0")
        params.append(query["ref"])
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    rows = [list(row) for row in db.execute(sql+" ORDER BY n.created DESC,n.id DESC,i.unit",params)]
    count = len({r[0] for r in rows})
    total = sum(r[-1] for r in rows)
    panels = []
    def indicator(name, dimension, metric, heading, explanation):
        groups = defaultdict(list)
        for row in rows:
            groups[dimension(row)].append(row)
        values = [[key,len({r[0] for r in items}),len(items),sum(r[-1] for r in items)] for key,items in groups.items()]
        values.sort(key=lambda r:(-r[metric],r[0]))
        panels.append(dict(title=name, heading=heading, metric=metric, values=values[:10], description=explanation))
    if model=="sales_revenue":
        monthly=lambda r:r[1][5:7]+"/"+r[1][:4]
        indicator("Faturamento mensal",monthly,3,"Mês","Os dez meses com maior valor vendido, pela data da venda.")
        indicator("Meses mais movimentados",monthly,1,"Mês","Os dez meses com mais vendas concluídas. Cada pedido ou promissória confirmada conta como uma venda.")
    else:
        indicator("Fornecedores recorrentes",lambda r:r[5],1,"Fornecedor","Fornecedores presentes no maior número de vendas distintas.")
        indicator("Grupos de fornecedor",lambda r:r[6],1,"Grupo","Recorrência por grupo do código de valor aplicado à peça. Uma venda pode incluir vários grupos.")
        indicator("Itens mais vendidos",lambda r:r[3],2,"Referência","Referências com maior quantidade vendida, somando suas cores e tamanhos.")
    return dict(kind=model,title=MODELS[model],filters=labels,charts=charts,indicators=panels,rows=rows,
                headers=["Venda","Data da venda","Operador","Referência","Produto vendido","Fornecedor","Grupo","Código de valor","Valor vendido"],
                money_columns=[8],metrics={"Vendas":count,"Peças vendidas":len(rows)},money_metrics={"Faturamento":total},
                note="Faturamento corresponde ao valor das peças nos pedidos e nas promissórias confirmadas. O recebimento das parcelas é uma informação distinta.")
