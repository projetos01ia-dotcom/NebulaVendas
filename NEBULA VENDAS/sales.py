"""Loja de estoque físico com venda por promissória."""
from datetime import date
from itertools import groupby
from icons import icon
import secrets
import audit
from access import grants
from inventory import require
from screens import box,fold,field,hidden,select,e

from finance import METHODS, method_field

ORDER_ACTIONS={"cart_start":"order_start","cart_add":"order_add","cart_remove":"order_remove","cart_cancel":"order_cancel","note_sell":"order_finish"}
SHOP="/loja?modo=promissoria"
STOCK=""" FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
 LEFT JOIN prices p ON p.id=u.price LEFT JOIN lots l ON l.id=u.lot
 LEFT JOIN stock_exits x ON x.unit=u.id """
AVAILABLE="u.dest=1 AND (u.lot IS NULL OR l.phase='Conclusão') AND x.unit IS NULL"
FIELDS="u.id,u.amount,r.code,r.description,v.size,v.color,v.name,p.code AS pricecode"

def label(r):
    return " · ".join(str(r[k]) for k in ("code","description","size","color","name") if r[k])

def get_cart(db,uid):
    return db.execute("SELECT c.*,t.name, EXISTS(SELECT 1 FROM order_carts oc WHERE oc.operator=c.operator) AS is_order FROM sales_carts c JOIN customers t ON t.id=c.customer WHERE operator=?",(uid,)).fetchone()

def cart_items(db,uid):
    return db.execute("SELECT "+FIELDS+",("+AVAILABLE+") AS available"+STOCK+
        " JOIN cart_units cu ON cu.unit=u.id WHERE cu.operator=? ORDER BY u.id",(uid,)).fetchall()

def record_sale(db,cart,items,due,actor,kind,method,order):
    total=sum(r["amount"] for r in items)
    sid=db.execute("INSERT INTO notes_sales(customer,operator_name,due,total) VALUES(?,?,?,?)",(cart["customer"],actor,due.isoformat(),total)).lastrowid
    if order:db.execute("INSERT INTO order_sales VALUES(?,?)",(sid,method))
    if total>0:
        from finance import sale_receivable
        sale_receivable(db,sid,cart,total,due,actor,kind,method if order else "A combinar")
    for r in items:
        db.execute("INSERT INTO notes_items VALUES(?,?,?,?,?)",(sid,r["id"],label(r),r["pricecode"],r["amount"]))
        db.execute("INSERT INTO stock_exits VALUES(?,?)",(r["id"],f"{kind} #{sid}"))
        trace=db.execute(audit.BASE+" WHERE u.id=?",(r["id"],)).fetchone()
        audit.snapshot(db,trace,actor,kind)
    return sid

def operate(db,u,action,p):
    uid=u["id"]
    if action=="customer_create":
        name=p.get("name","").strip()
        contact=p.get("contact","").strip()
        require(0<len(name)<=150 and len(contact)<=180,"Confira o nome e o contato do cliente.")
        cid=db.execute("INSERT INTO customers(name,contact) VALUES(?,?)",(name,contact)).lastrowid
        return f"/clientes?cliente={cid}"
    cart=get_cart(db,uid)
    order=action in ORDER_ACTIONS.values()
    if cart:
        require(bool(cart["is_order"])==order,"Há um carrinho em outra modalidade. Finalize ou descarte o carrinho na tela de origem.")
    if order:action=next(k for k,v in ORDER_ACTIONS.items() if v==action)
    url="/pedidos" if order else SHOP
    rev=secrets.token_hex(16)
    first_piece=action=="cart_add" and bool(p.get("customer"))
    if action=="cart_start" or first_piece:
        require(("order_start" if order else "cart_start") in grants(u),"Sem permissão para abrir carrinho.")
        require(not cart,"Já existe um carrinho aberto.")
        require(db.execute("SELECT 1 FROM customers WHERE id=?",(p.get("customer"),)).fetchone(),"Escolha um cliente cadastrado.")
        db.execute("INSERT INTO sales_carts VALUES(?,?,?)",(uid,p["customer"],rev))
        if order:db.execute("INSERT INTO order_carts VALUES(?)",(uid,))
        if not first_piece:return url
    if not first_piece:require(cart and cart["revision"]==p.get("revision"),"O carrinho mudou. Atualize a loja para conferir os itens.")
    if action=="cart_add":
        unit=p.get("unit")
        require(db.execute("SELECT u.id"+STOCK+" WHERE u.id=? AND "+AVAILABLE+" AND NOT EXISTS(SELECT 1 FROM cart_units WHERE unit=u.id)",(unit,)).fetchone(),"Esta peça já foi reservada ou saiu do estoque. Atualize a vitrine.")
        require(db.execute("INSERT OR IGNORE INTO cart_units VALUES(?,?)",(uid,unit)).rowcount,"Esta peça já está no carrinho.")
    elif action=="cart_remove":
        require(db.execute("DELETE FROM cart_units WHERE operator=? AND unit=?",(uid,p.get("unit"))).rowcount,"Peça ausente do carrinho.")
    elif action=="cart_cancel":
        db.execute("DELETE FROM sales_carts WHERE operator=?",(uid,))
        return url
    elif action=="note_sell":
        if order:require(p.get("method") in METHODS,"Selecione a forma de pagamento.")
        due=date.fromisoformat(p.get("due",""))
        require(due>=date.today(),"O vencimento deve ser hoje ou uma data futura.")
        items=cart_items(db,uid)
        require(items and str(len(items))==p.get("pieces"),"Confira novamente as peças do carrinho.")
        require(all(r["available"] for r in items),"Uma peça saiu do estoque. Remova-a antes de finalizar.")
        sid=record_sale(db,cart,items,due,u["name"],"Pedido" if order else "Venda por promissória",p.get("method"),order)
        db.execute("DELETE FROM sales_carts WHERE operator=?",(uid,))
        audit.record(db,u["name"],"Pedido confirmado" if order else "Promissória registrada",f"Venda #{sid} · Cliente #{cart['customer']} · {len(items)} peça(s)")
        return f"/pedidos?pedido={sid}" if order else SHOP+f"&venda={sid}"
    else:raise ValueError("Operação de venda inválida.")
    db.execute("UPDATE sales_carts SET revision=? WHERE operator=?",(rev,uid))
    return url

def clients(s):
    form=s.form("customer_create",field("name","Nome do cliente",extra='maxlength="150"')+field("contact","Telefone ou e-mail",optional=True,extra='maxlength="180"'),"Cadastrar cliente")
    body=fold("Novo cliente",form)
    term=s.q.get("busca","").strip()
    body+='<form class="flow" method="get"><label>Buscar cliente<input name="busca" value="'+e(term)+'"></label><button>Buscar</button></form>'
    rows=s.c.execute("SELECT * FROM customers WHERE instr(lower(name),lower(?))>0 ORDER BY name,id",(term,)).fetchall()
    for row in rows:
        cid=row["id"];title=f'{row["name"]} · #{cid}'
        body+=s.record_link("cliente",cid,e(title))
        if s.q.get("cliente")!=str(cid):continue
        detail='<p>Contato: '+e(row["contact"] or "Não informado")+'</p>'
        if "customer_history" in s.allowed:
            history=s.c.execute("SELECT n.*,o.method FROM notes_sales n LEFT JOIN order_sales o ON o.sale=n.id WHERE customer=? ORDER BY id DESC",(cid,)).fetchall()
            detail+='<h3>Histórico de compras</h3>'
            for sale in history:
                items=s.c.execute("SELECT * FROM notes_items WHERE sale=? ORDER BY unit",(sale["id"],))
                lines="".join(f'<div class="row">Peça #{r["unit"]} · {e(r["product"])} · {e(r["pricecode"] or "Sem código")} · {s.br(r["amount"])}</div>' for r in items)
                kind="Pedido · "+sale["method"] if sale["method"] else "Promissória"
                if "receber" in s.allowed:
                    installment=s.c.execute("""SELECT p.id FROM receivable_bills b JOIN receivable_parts p ON p.bill=b.id
                                               WHERE b.sale=? ORDER BY p.seq LIMIT 1""",(sale["id"],)).fetchone()
                    if installment:lines+=f'<a href="/receber?parcela={installment[0]}">Consultar cobrança</a>'
                detail+=fold(f'{kind} #{sale["id"]} · {s.br(sale["total"])}',f'<p>Venda em {e(sale["created"])} UTC · Operador: {e(sale["operator_name"])} · Vencimento: {date.fromisoformat(sale["due"]):%d/%m/%Y}</p>'+lines)
            if not history:detail+="<p>Nenhuma compra registrada.</p>"
        body+=s.record_dialog(title,detail)
    return body if rows else body+"<p>Nenhum cliente encontrado.</p>"

def shop(s,order=False):
    if not order and s.q.get("modo")!="promissoria":
        intro='<div class="shop-intro" aria-hidden="true"><img alt="" src="/nebula.svg"><strong>NebulaVendas</strong></div>'
        link=f'<a class="record-launch" href="{SHOP}"><strong>Venda por promissória</strong>{icon("open")}</a>'
        return intro+'<section class="shop-modes">'+box("Modalidades de venda",link)+'</section>'
    cart=get_cart(s.c,s.u["id"])
    def action(key):
        return ORDER_ACTIONS[key] if order else key
    def cart_form(key,fields,label):
        return s.form(action(key),fields,label)
    history=""
    if order:
        entries=""
        for sale in s.c.execute("""SELECT n.*,o.method,c.name FROM order_sales o JOIN notes_sales n ON n.id=o.sale
                                   JOIN customers c ON c.id=n.customer ORDER BY n.id DESC"""):
            sid=sale["id"]
            title=f'Pedido #{sid} · {e(sale["name"])} · {s.br(sale["total"])}'
            entries+=s.record_link("pedido",sid,title)
            if str(sid)==s.q.get("pedido"):
                detail=f'<p>{e(sale["operator_name"])} · {e(sale["created"])} UTC · {e(sale["method"])} · Vencimento {date.fromisoformat(sale["due"]):%d/%m/%Y}</p>'
                online=s.c.execute("SELECT contact,address FROM store_orders WHERE sale=?",(sid,)).fetchone()
                if online:
                    detail+=f'<p>Contato: {e(online["contact"])}<br>Entrega ou retirada: {e(online["address"] or "A combinar")}</p>'
                for row in s.c.execute("SELECT * FROM notes_items WHERE sale=? ORDER BY unit",(sid,)):
                    detail+=f'<div class="row">Peça #{row["unit"]} · {e(row["product"])} · {e(row["pricecode"] or "Sem código")} · {s.br(row["amount"])}</div>'
                entries+=s.record_dialog(f"Pedido #{sid}",detail)
        history=box("Pedidos confirmados",entries or "<p>Nenhum pedido confirmado.</p>")
    if cart and bool(cart["is_order"])!=order:
        return box("Carrinho em andamento","<p>Conclua ou descarte o carrinho em "+("Pedidos" if cart["is_order"] else "Loja → Venda por promissória")+" para iniciar outro.</p>")+history
    body=""
    if not order and s.q.get("venda"):
        receipt=s.c.execute("SELECT n.id,n.total,n.due,c.name FROM notes_sales n JOIN customers c ON c.id=n.customer WHERE NOT EXISTS(SELECT 1 FROM order_sales o WHERE o.sale=n.id) AND n.id=? AND n.operator_name=?",(s.q["venda"],s.u["name"])).fetchone()
        if receipt:body+=box(f'Promissória #{receipt["id"]} registrada',f'<p>{e(receipt["name"])} · {s.br(receipt["total"])} · Vencimento {date.fromisoformat(receipt["due"]):%d/%m/%Y}</p>')
    customer_dialog=""
    receipt_html=body
    body=""
    if cart:
        revision=hidden("revision",cart["revision"])
        items=cart_items(s.c,s.u["id"])
        lines=""
        for r in items:
            lines+=f'<div class="row">#{r["id"]} · {e(label(r))} · {s.br(r["amount"])}'+('' if r["available"] else ' · Indisponível')+cart_form("cart_remove",revision+hidden("unit",r["id"]),"Remover")+'</div>'
        summary=f'<p>{len(items)} peça(s) · Total <strong>{s.br(sum(r["amount"] for r in items))}</strong></p>'
        finish=""
        if items and all(r["available"] for r in items):
            terms=field("due","Vencimento da promissória","date",extra=f'min="{date.today()}"')
            if order:
                terms=method_field()+field("due","Vencimento do pedido","date",extra=f'min="{date.today()}" value="{date.today()}"')
            finish=cart_form("note_sell",revision+hidden("pieces",len(items))+terms,"Confirmar pedido" if order else "Finalizar venda por promissória")
        body+=box("Carrinho · "+e(cart["name"]),lines+summary+finish+cart_form("cart_cancel",revision,"Descartar carrinho"))
    elif action("cart_start") in s.allowed:
        customers=s.c.execute("SELECT id,name||' · #'||id FROM customers ORDER BY name,id").fetchall()
        start=cart_form("cart_start",select("customer","Cliente",customers,empty="Escolha o cliente",required=True),"Abrir carrinho") if customers else "<p>Cadastre um cliente para iniciar uma venda.</p>"
        if "clientes" in s.allowed:start+='<a href="/clientes">Clientes</a>'
        body+=box("Carrinho",start)
        if action("cart_add") in s.allowed:
            first=cart_form("cart_add",hidden("unit","")+select("customer","Cliente",customers,empty="Escolha o cliente",required=True),"Adicionar ao carrinho") if customers else start
            customer_dialog='<dialog class="shop-window" id="shop-customer" aria-labelledby="first-piece-title"><header><h2 id="first-piece-title">Cliente da venda</h2><button type="button" data-shop-close>Fechar</button></header>'+first+'</dialog>'

    search=s.q.get("busca","").strip()
    catalog='<form class="flow" method="get">'+('' if order else hidden("modo","promissoria"))+'<label>Referência, descrição ou cor<input name="busca" value="'+e(search)+'"></label><button>Buscar</button></form>'
    rows=s.c.execute("SELECT "+FIELDS+",r.id AS ref_id,v.id AS variant,r.photo IS NOT NULL AS cover,v.photo IS NOT NULL AS color_photo"+STOCK+
        " WHERE "+AVAILABLE+" AND NOT EXISTS(SELECT 1 FROM cart_units WHERE unit=u.id) AND instr(lower(r.code||' '||coalesce(r.description,'')||' '||v.color||' '||v.name),lower(?))>0 ORDER BY r.code,r.id,v.id,p.id,u.amount,u.id",(search,)).fetchall()
    cards=""
    for rid,group in groupby(rows,key=lambda r:r["ref_id"]):
        pieces=list(group)
        first=pieces[0]
        title=e(first["description"] or first["code"])
        def photo(row,sku=False):
            if sku and row["color_photo"]:kind,key="variants",row["variant"]
            elif first["cover"]:kind,key="refs",rid
            else:
                return '<span class="shop-placeholder">'+icon("produtos")+'</span>'
            return f'<img loading="lazy" alt="{title}" src="/loja-foto?tipo={kind}&amp;id={key}">'
        minimum=min(r["amount"] for r in pieces)
        price=("A partir de " if any(r["amount"]!=minimum for r in pieces) else "")+s.br(minimum)
        variants=""
        for _,options in groupby(pieces,key=lambda r:(r["variant"],r["pricecode"],r["amount"])):
            options=list(options)
            r=options[0]
            add=cart_form("cart_add",revision+hidden("unit",r["id"]),"Adicionar ao carrinho") if cart else (f'<button type="button" data-first-unit="{r["id"]}">Adicionar ao carrinho</button>' if customer_dialog else "")
            variants+=f'<div class="shop-option">{photo(r,True)}<div><b>{e(r["name"])} · {e(r["size"] or "Único")}</b><small>{e(r["color"])} · {e(r["pricecode"] or "Sem código")} · {len(options)} un.</small><strong>{s.br(r["amount"])}</strong></div>{add}</div>'
        cards+=f'<div class="shop-tile"><details class="shop-product"><summary><span class="shop-photo">{photo(first)}</span><small>Ref. {e(first["code"])}</small><h3>{title}</h3><strong>{price}</strong><span class="shop-link">Cores e tamanhos ▾</span></summary>{variants}</details><button type="button" class="shop-gallery-open" aria-haspopup="dialog">Ver opções</button></div>'
    if not body:body=box("Carrinho","<p>Seu acesso permite consultar a vitrine.</p>")
    gallery='<dialog class="shop-window" id="shop-gallery" aria-labelledby="shop-gallery-title"><header><h2 id="shop-gallery-title"></h2><button type="button" data-shop-close>Fechar</button></header><div class="shop-gallery-grid"></div></dialog>'
    return gallery+customer_dialog+receipt_html+'<div class="shop-layout"><section class="shop-catalog"><h2>'+("Novo pedido" if order else "Venda por promissória")+'</h2>'+catalog+'<div class="shop-grid">'+(cards or "<p>Nenhuma peça disponível.</p>")+'</div></section><section class="shop-cart">'+body+'</section></div>'+history
