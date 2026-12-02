"""Vitrine pública e gestão editorial da loja NebulaVendas."""
from datetime import date
from itertools import groupby
from urllib.parse import urlencode
import hashlib
import json
import re
import secrets

import audit
import communication
import inventory
import sales
from finance import METHODS
from screens import box,e,field,fold,hidden,select,upload

DEFAULTS=dict(brand="NebulaVendas",headline="Explore a coleção",intro="",accent="#10b981",surface="Escuro",typeface="Editorial",cards="Suave",
              contact="",email="",cnpj="",address="",delivery="Retirada a combinar",policy="",methods=list(METHODS))
THEMES=("Claro","Escuro","Ametista","Vidro","Vidro Escuro","Salmão")
TEXT_FIELDS=(("brand","Nome da loja"),("headline","Título da vitrine"),("intro","Texto de apresentação"),
             ("contact","Contato / WhatsApp"),("email","E-mail de atendimento"),("cnpj","CNPJ"),
             ("address","Endereço da loja"),("delivery","Condições de entrega ou retirada"),("policy","Trocas e atendimento"))
def config(db):
    return DEFAULTS|json.loads(db.execute("SELECT settings FROM store_config WHERE id=1").fetchone()[0])

def control(key,label,value,required=False,kind="text"):
    return field(key,label,kind,not required,extra=f'value="{e(value)}" maxlength="500"')

def settings_page(s):
    cfg=config(s.c)
    identity=hidden("section","identity")+'<div class="site-fields">'
    identity+="".join(control(k,label,cfg[k],k in ("brand","headline")) for k,label in TEXT_FIELDS)
    identity+='</div><div class="site-fields">'+upload("banner","Foto de capa (PNG ou JPEG)","image/png,image/jpeg",True)+upload("logo","Logo da loja (PNG ou JPEG)","image/png,image/jpeg",True)+'</div>'
    identity+='<div class="site-checks"><label><input type="checkbox" name="clear_banner">Remover capa</label><label><input type="checkbox" name="clear_logo">Usar logo da NebulaVendas</label></div>'
    identity+='<fieldset><legend>Formas de pagamento aceitas</legend><div class="site-checks">'+''.join(f'<label><input type="checkbox" name="m{i}" {"checked" if m in cfg["methods"] else ""}>{e(m)}</label>' for i,m in enumerate(METHODS))+'</div></fieldset>'
    appearance=hidden("section","appearance")+'<div class="site-studio"><div class="studio-controls">'
    options=""
    for theme,description in zip(THEMES,("Superfícies claras","Contraste profundo","Tons de violeta","Vidro translúcido","Vidro fumê","Tons quentes")):
        checked="checked" if theme==cfg["surface"] else ""
        options+=f'<label class="theme-choice"><input type="radio" name="surface" value="{theme}" {checked}><i data-sample="{theme}"></i><span><b>{theme}</b><small>{description}</small></span></label>'
    appearance+='<fieldset><legend>Tema da vitrine</legend><div class="theme-options">'+options+'</div></fieldset>'
    colors=(("Esmeralda","#10b981"),("Violeta","#8b5cf6"),("Âmbar","#d97706"),("Azul","#2563eb"),("Ciano","#06b6d4"),("Salmão","#ee9985"))
    swatches="".join(f'<button type="button" class="site-swatch" style="--swatch:{color}" data-color="{color}" aria-label="{name}" title="{name}"></button>' for name,color in colors)
    appearance+='<fieldset><legend>Cor de destaque</legend><div class="site-swatches">'+swatches+'</div>'+control("accent","Cor personalizada",cfg["accent"],True,"color")+'<output class="site-hex">'+e(cfg["accent"].upper())+'</output></fieldset>'
    appearance+=select("typeface","Tipografia dos títulos",[(x,x) for x in ("Editorial","Contemporânea")],current=cfg["typeface"])
    appearance+=select("cards","Acabamento dos cartões",[(x,x) for x in ("Suave","Reto","Arredondado")],current=cfg["cards"])
    appearance+='</div><div class="site-preview"><h3>Prévia da vitrine</h3><iframe title="Prévia da aparência da loja" tabindex="-1" inert sandbox="allow-same-origin"></iframe></div></div>'
    identity_form=s.form("web_settings",identity,"Salvar identidade e atendimento") or e(cfg["brand"])
    studio_form=s.form("web_settings",appearance,"Aplicar aparência ao site") or e(cfg["surface"])
    return ('<div class="catalog-tools"><a class="button" href="/site" target="_blank" rel="noopener">Visitar Site</a><a class="button" href="/catalogo" target="_blank" rel="noopener">Catálogo de itens</a></div><div class="store-settings">'+
            fold("Identidade e atendimento",identity_form)+fold("Personalização do site",studio_form)+'</div>')

def panel(s):
    body=""
    def thumb(kind,key,exists,label):
        if exists:
            return f'<img class="catalog-thumb" src="/vitrine-foto?tipo={kind}&amp;id={key}" alt="{e(label)}" loading="lazy">'
        return '<span class="catalog-thumb missing">Sem foto</span>'
    variants={}
    for v in s.c.execute("SELECT id,ref,size,color,name,photo IS NOT NULL photo FROM variants ORDER BY ref,color,size,id"):
        picture=thumb("variants",v["id"],v["photo"],v["name"] or v["color"])
        variants.setdefault(v["ref"],[]).append(f'<li>{picture}<span><b>{e(v["name"] or v["color"])}</b><small>Cor: {e(v["color"])} · Tamanho: {e(v["size"] or "Único")}</small></span></li>')
    balances={row["ref"]:row for row in s.c.execute("SELECT r.id ref,count(*) qty,min(u.amount) low,max(u.amount) high"+sales.STOCK+
              " WHERE "+sales.AVAILABLE+" AND NOT EXISTS(SELECT 1 FROM cart_units cu WHERE cu.unit=u.id) GROUP BY r.id")}
    for r in s.c.execute("""SELECT r.id,r.code,r.description,r.photo IS NOT NULL cover,w.published,w.price,w.discount,w.category,w.copy
                            FROM refs r LEFT JOIN store_products w ON w.ref=r.id ORDER BY r.code"""):
        fields=hidden("ref",r["id"])+control("price","Preço no site (R$) · vazio para usar o estoque","" if r["price"] is None else f'{r["price"]/100:.2f}')
        fields+=control("discount","Desconto (%)",r["discount"] or 0,True,"number")+control("category","Categoria",r["category"] or "")+control("copy","Descrição na vitrine",r["copy"] or "")
        fields+=f'<label><input type="checkbox" name="published" {"checked" if r["published"] else ""}>Publicar produto</label>'
        picture=thumb("refs",r["id"],r["cover"],r["description"] or r["code"])
        state="Publicado" if r["published"] else "Fora da vitrine"
        title=f'{picture}<span><b>{e(r["description"] or r["code"])}</b><small>Ref. {e(r["code"])} · {state}</small></span>'
        balance=balances.get(r["id"])
        stock="Sem saldo para venda. Quando publicado, o produto aparece na vitrine como indisponível."
        if balance:
            price=s.br(balance["low"])
            if balance["low"]!=balance["high"]:price+=" a "+s.br(balance["high"])
            stock=f'{balance["qty"]} un. disponíveis · Preço do estoque: {price}'
        skus="".join(variants.get(r["id"],[]))
        details='<h3>Cores e tamanhos</h3>'+('<ul class="catalog-variants">'+skus+'</ul>' if skus else '<p>Nenhuma variação cadastrada.</p>')
        body+=f'<details class="catalog-item"><summary>{title}</summary>{details}<p>{stock}</p>'+s.form("web_product",fields,"Salvar produto")+'</details>' 
    campaigns=""
    for row in [dict(id="",title="",copy="",starts=date.today(),ends=date.today(),discount=0,category="",active=True),*s.c.execute("SELECT * FROM store_campaigns ORDER BY id DESC")]:
        fields=hidden("id",row["id"])+control("title","Nome da campanha",row["title"],True)+control("copy","Chamada",row["copy"])+control("category","Categoria · vazio para toda a loja",row["category"])
        fields+=control("starts","Começa em",row["starts"],True,"date")+control("ends","Termina em",row["ends"],True,"date")+control("discount","Desconto (%)",row["discount"],True,"number")
        fields+=f'<label><input type="checkbox" name="active" {"checked" if row["active"] else ""}>Ativa</label>'
        campaigns+=fold(e(row["title"] or "Nova campanha"),s.form("web_campaign",fields,"Salvar campanha") or (e(row["copy"]) if row["id"] else ""))
    notice=""
    saved=s.q.get("salvo")
    if saved:
        row=s.c.execute("SELECT r.code,w.published FROM store_products w JOIN refs r ON r.id=w.ref WHERE w.ref=?",(saved,)).fetchone()
        if row:
            state="publicada" if row["published"] else "fora da vitrine"
            notice=f'<p class="notice" role="status">Preferências salvas. Referência {e(row["code"])} {state}.</p>'
    tools='<div class="catalog-tools"><a class="button" href="/site">Visitar Site</a><a class="button" href="/catalogo">Catálogo de itens</a><button type="button" id="open-catalog" aria-haspopup="dialog" aria-controls="catalog-window">Produtos da vitrine</button></div>'
    window='<dialog id="catalog-window" aria-labelledby="catalog-title"><header><h2 id="catalog-title">Produtos da vitrine</h2><form method="dialog"><button autofocus>Fechar</button></form></header>'
    return notice+tools+window+(body or "<p>Cadastre uma referência no estoque para publicá-la.</p>")+"</dialog>"+box("Campanhas",campaigns)

def manage(db,action,p,allowed,money,pic):
    section="meusite" if action=="web_settings" else "vitrine"
    inventory.require(section in allowed and action in allowed,"Acesso não autorizado.")
    if action=="web_settings":
        cfg=config(db)
        part=p.get("section","legacy")
        inventory.require(part in ("identity","appearance","legacy"),"Seção de configuração inválida.")
        if part in ("appearance","legacy"):
            cfg.update(accent=p.get("accent",cfg["accent"]),surface=p.get("surface",cfg["surface"]),
                       typeface=p.get("typeface",cfg["typeface"]),cards=p.get("cards",cfg["cards"]))
            inventory.require(cfg["surface"] in THEMES and re.fullmatch(r"#[0-9a-fA-F]{6}",cfg["accent"] or "")
                              and cfg["typeface"] in ("Editorial","Contemporânea") and cfg["cards"] in ("Suave","Reto","Arredondado"),"Aparência inválida.")
        if part=="appearance":
            db.execute("UPDATE store_config SET settings=? WHERE id=1",(json.dumps(cfg),))
            return "/meusite"
        cfg.update({k:p.get(k,"").strip() for k,_ in TEXT_FIELDS})
        cfg["methods"]=[m for i,m in enumerate(METHODS) if f"m{i}" in p]
        inventory.require(cfg["brand"] and cfg["headline"] and cfg["methods"] and all(len(cfg[k])<=500 for k,_ in TEXT_FIELDS),"Confira o nome, a apresentação e os meios de pagamento.")
        if "clear_logo" in p:db.execute("DELETE FROM store_brand")
        elif p.get("logo"):
            db.execute("INSERT INTO store_brand VALUES(1,?) ON CONFLICT(id) DO UPDATE SET image=excluded.image",(pic(p["logo"]),))
        db.execute("UPDATE store_config SET settings=?,banner=CASE WHEN ? THEN NULL ELSE coalesce(?,banner) END WHERE id=1",(json.dumps(cfg),"clear_banner" in p,pic(p.get("banner"))))
    else:
        discount=int(p.get("discount","0"))
        category=p.get("category","").strip()
        copy=p.get("copy","").strip()
        inventory.require(0<=discount<=100 and len(category)<=100 and len(copy)<=500,"Confira o desconto e os textos.")
        if action=="web_product":
            price=p.get("price","").strip()
            db.execute("""INSERT INTO store_products VALUES(?,?,?,?,?,?) ON CONFLICT(ref) DO UPDATE SET published=excluded.published,price=excluded.price,
                          discount=excluded.discount,category=excluded.category,copy=excluded.copy""",(p.get("ref"),"published" in p,money(price) if price else None,discount,category,copy))
            return "/vitrine?"+urlencode({"salvo":p["ref"]})
        elif action=="web_campaign":
            title=p.get("title","").strip()
            start=date.fromisoformat(p.get("starts",""));end=date.fromisoformat(p.get("ends",""))
            inventory.require(0<len(title)<=180 and end>=start,"Confira o nome e as datas da campanha.")
            args=(title,copy,start.isoformat(),end.isoformat(),discount,category,"active" in p)
            if p.get("id"):db.execute("UPDATE store_campaigns SET title=?,copy=?,starts=?,ends=?,discount=?,category=?,active=? WHERE id=?",(*args,p["id"]))
            else:db.execute("INSERT INTO store_campaigns(title,copy,starts,ends,discount,category,active) VALUES(?,?,?,?,?,?,?)",args)
        else:raise ValueError("Ação inválida.")
    return "/"+section

def offers(db):
    return db.execute("SELECT * FROM store_campaigns WHERE active=1 AND ? BETWEEN starts AND ends ORDER BY id DESC",(date.today().isoformat(),)).fetchall()

def catalog(db):
    campaigns=offers(db)
    rows=db.execute("SELECT "+sales.FIELDS+",r.id ref,v.id variant,(v.photo IS NOT NULL OR r.photo IS NOT NULL) hasphoto,w.price,w.copy,w.category,w.discount"+sales.STOCK+
                    " JOIN store_products w ON w.ref=r.id WHERE w.published=1 AND "+sales.AVAILABLE+
                    " AND NOT EXISTS(SELECT 1 FROM cart_units cu WHERE cu.unit=u.id) ORDER BY r.code,v.id,u.amount,u.id")
    for row in rows:
        item=dict(row)
        base=row["amount"] if row["price"] is None else row["price"]
        discount=max([row["discount"],*[c["discount"] for c in campaigns if not c["category"] or c["category"]==row["category"]]])
        item.update(base=base,amount=(base*(100-discount)+50)//100,discount=discount)
        yield item

def image(db,q):
    if q.get("tipo")=="logo":
        logo=db.execute("SELECT image FROM store_brand WHERE id=1").fetchone()
        return logo[0] if logo else None
    if q.get("tipo")=="capa":return db.execute("SELECT banner FROM store_config WHERE id=1").fetchone()[0]
    if q.get("tipo")=="geral":
        ref=db.execute("SELECT r.photo FROM refs r JOIN store_products w ON w.ref=r.id AND w.published=1 WHERE r.id=?",(q.get("id"),)).fetchone()
        return ref[0] if ref else None
    row=db.execute("""SELECT coalesce(v.photo,r.photo) FROM variants v JOIN refs r ON r.id=v.ref
                      JOIN store_products w ON w.ref=r.id AND w.published=1 WHERE v.id=?""",(q.get("id"),)).fetchone()
    return row[0] if row else None

def checkout(db,p,token):
    request=p.get("request","")
    inventory.require(re.fullmatch("[0-9a-f]{32}",request),"Atualize a página da loja.")
    visitor=hashlib.sha256(token.encode()).hexdigest()
    prior=db.execute("SELECT sale FROM store_orders WHERE visitor=? AND request_id=?",(visitor,request)).fetchone()
    if prior:return prior[0]
    inventory.freeze(db,"order_finish",{})
    cfg=config(db)
    name=p.get("name","").strip();contact=p.get("contact","").strip();address=p.get("address","").strip()
    inventory.require(0<len(name)<=150 and 3<=len(contact)<=180 and len(address)<=500 and p.get("method") in cfg["methods"],"Confira os dados de contato e o pagamento.")
    cart=json.loads(p.get("items","[]"))
    inventory.require(isinstance(cart,list) and 0<len(cart)<=100,"Confira o carrinho.")
    available={}
    for item in catalog(db):available.setdefault((item["variant"],item["amount"]),[]).append(item)
    items=[]
    for line in cart:
        inventory.require(isinstance(line,list) and len(line)==3 and all(type(x) is int for x in line),"Item inválido.")
        sku,price,qty=line
        stock=available.get((sku,price),[])
        inventory.require(1<=qty<=len(stock),"O preço ou o saldo mudou. Volte à vitrine e confira o carrinho.")
        items.extend(stock[:qty]);del stock[:qty]
    cid=db.execute("INSERT INTO customers(name,contact) VALUES(?,?)",(name,contact)).lastrowid
    sid=sales.record_sale(db,{"customer":cid,"name":name},items,date.today(),"Loja online","Pedido online",p["method"],True)
    db.execute("INSERT INTO store_orders VALUES(?,?,?,?,?)",(sid,visitor,request,address,contact))
    audit.record(db,"Loja online","Pedido online confirmado",f"Pedido #{sid}")
    communication.event(db,{"name":"Loja online","id":0},"order_finish",{"id":sid})
    return sid
def store(db,q,token,br):
    cfg=config(db)
    def url(**filters):
        return "/site?"+e(urlencode(filters))
    cards=""
    all_items=list(catalog(db))
    published={r["ref"]:r for r in db.execute("""SELECT w.*,r.code,r.description,r.photo IS NOT NULL cover FROM store_products w JOIN refs r ON r.id=w.ref WHERE w.published=1 ORDER BY r.code""")}
    available_refs={r["ref"] for r in all_items}
    categories=sorted({r["category"] for r in published.values() if r["category"]})
    category=q.get("categoria","")
    search=q.get("busca","").strip().casefold()
    nav=""
    for category_name in ["",*categories]:
        current=' aria-current="page"' if category_name==category else ""
        target=url(categoria=category_name,busca=search)
        nav+=f'<a href="{target}#colecao"{current}>{e(category_name or "Todos")}</a>'
    for ref,group in groupby(all_items,key=lambda r:r["ref"]):
        items=list(group);first=items[0]
        if category and category!=first["category"]:continue
        if search and not any(search in " ".join(str(r[k] or "") for k in ("code","description","name","color","category")).casefold() for r in items):continue
        title=first["description"] or first["code"]
        variations={}
        for r in items:variations.setdefault((r["variant"],r["amount"]),[]).append(r)
        choices=""
        gallery=""
        for (sku,price),pieces in variations.items():
            r=pieces[0]
            text=" · ".join(str(x) for x in (r["name"] or r["color"],r["size"] or "Único",br(price)) if x)
            photo=f'<img src="/site-imagem?id={sku}" loading="lazy" alt="{e(r["name"] or r["color"])}">' if r["hasphoto"] else '<span class="missing-photo">Sem foto cadastrada</span>'
            gallery+=f'<figure>{photo}<figcaption><strong>{e(r["name"] or r["color"])}</strong><span>Tamanho {e(r["size"] or "Único")}</span><span>{br(price)} · {len(pieces)} un.</span></figcaption></figure>'
            choices+=f'<option value="{sku}" data-price="{price}" data-limit="{len(pieces)}" data-photo="{sku if r["hasphoto"] else 0}" data-base="{r["base"]}">{e(text)}</option>'
        first=next(iter(variations.values()))[0]
        black=next((r for r in items if r["hasphoto"] and (r["color"] or "").strip().casefold()=="1i"),None)
        picture=f'/site-imagem?id={black["variant"]}' if black else "/nebula.svg"
        if published[ref]["cover"]:picture=f"/site-imagem?tipo=geral&id={ref}"
        cards+=f'''<article class="product" data-title="{e(title)}"><div class="shot"><img src="{picture}" alt="{e(title)}" loading="lazy"></div>
        <div class="spec"><small>{e(first["category"] or first["code"])}</small><h3>{e(title)}</h3><p>{e(first["copy"])}</p>
        <strong class="price">{br(first["amount"])}</strong> <del>{br(first["base"]) if first["base"]>first["amount"] else ""}</del>
        <button type="button" data-view-product aria-haspopup="dialog">Ver detalhes</button>
        <dialog class="product-details" aria-labelledby="detail-{ref}"><div class="section-head"><h2 id="detail-{ref}">{e(title)}</h2><form method="dialog"><button>Fechar</button></form></div><div class="variant-gallery">{gallery}</div></dialog>
        <label>Cor e tamanho<select>{choices}</select></label><button type="button" data-add>Adicionar à sacola</button></div></article>'''
    for ref,r in published.items():
        if ref in available_refs or (category and category!=r["category"]):continue
        if search and search not in " ".join(str(r[k] or "") for k in ("code","description","category")).casefold():continue
        picture=f"/site-imagem?tipo=geral&id={ref}" if r["cover"] else "/nebula.svg"
        cards+=f'<article class="product sold-out"><div class="shot"><img src="{picture}" alt="{e(r["description"] or r["code"])}" loading="lazy"></div><div class="spec"><small>{e(r["category"] or r["code"])}</small><h3>{e(r["description"] or r["code"])}</h3><p>{e(r["copy"])}</p><strong class="stock-state">Indisponível</strong></div></article>'
    campaigns="".join(f'<a class="promo" href="{url(categoria=c["category"])}#colecao"><strong>{e(c["title"])}</strong><span>{e(c["copy"])}</span><b>{c["discount"]}% de desconto</b></a>' for c in offers(db))
    brand=e(cfg["brand"])
    logo_url="/site-imagem?tipo=logo" if db.execute("SELECT 1 FROM store_brand WHERE id=1").fetchone() else "/nebula.svg"
    banner=db.execute("SELECT banner IS NOT NULL FROM store_config WHERE id=1").fetchone()[0]
    hero='<img class="hero-photo" src="/site-imagem?tipo=capa" alt="">' if banner else f'<div class="orb" aria-hidden="true"><i></i><i></i><i></i><img src="{logo_url}" alt=""></div>' 
    confirmation=""
    if q.get("confirmado"):
        saved=db.execute("SELECT sale FROM store_orders WHERE sale=? AND visitor=?",(q["confirmado"],hashlib.sha256(token.encode()).hexdigest())).fetchone()
        if saved:confirmation=f'<section class="confirmed" role="status" data-confirmed>Pedido #{saved[0]} confirmado. A loja usará o contato informado para combinar o atendimento.</section>'
    def footer_group(title,fields):
        details="".join(f'<dt>{label}</dt><dd>{e(cfg[key])}</dd>' for key,label in fields if cfg[key])
        return f'<section><h3>{title}</h3><dl>{details}</dl></section>' if details else ""
    contact=footer_group("Atendimento",(("contact","Contato"),("email","E-mail"),("address","Endereço"),("cnpj","CNPJ")))
    policies=footer_group("Informações da loja",(("delivery","Entrega e retirada"),("policy","Trocas e atendimento")))
    bag_icon='<svg aria-hidden="true" viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 8h16l1 13H3L4 8Z M8 9V6a4 4 0 0 1 8 0v3"/></svg>'
    return f'''<!doctype html><html lang="pt-BR" data-surface="{e(cfg["surface"])}" style="--tint:{e(cfg["accent"])}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{brand} · Loja oficial</title><link rel="icon" href="/nebula.svg"><link rel="stylesheet" href="/store.css"><link rel="stylesheet" href="/photo-view.css"><script defer src="/photo-view.js"></script><link rel="stylesheet" href="/select.css"><script defer src="/store.js"></script></head>
    <body data-typeface="{e(cfg["typeface"])}" data-cards="{e(cfg["cards"])}" data-surface="{e(cfg["surface"])}"><header><a class="brand" href="/site"><img src="{logo_url}" alt="">{brand}</a><nav><a href="#colecao">Coleção</a><a href="#contato">Atendimento</a></nav><button data-bag aria-haspopup="dialog">{bag_icon} Sacola <span id="count">0</span></button></header>
    <main>{confirmation}<section class="hero">{hero}<div class="hero-text"><small>Loja oficial</small><h1>{e(cfg["headline"])}</h1><p>{e(cfg["intro"])}</p><a class="hero-link" href="#colecao">Ver coleção</a></div></section>
    <div class="promos">{campaigns}</div><section id="colecao"><div class="section-head"><h2>{e(category or "Coleção")}</h2><form action="/site#colecao">{hidden("categoria",category)}<input type="search" name="busca" value="{e(search)}" placeholder="Buscar produto" aria-label="Buscar produto"><button>Buscar</button></form></div><div class="categories">{nav}</div><div class="grid">{cards or "<p>Nenhum produto disponível nesta seleção.</p>"}</div></section></main>
    <footer id="contato"><a class="brand" href="/site"><img src="{logo_url}" alt="">{brand}</a>{contact}{policies}</footer>
    <dialog id="bag" aria-labelledby="bag-title"><div class="section-head"><h2 id="bag-title">Sua sacola</h2><button type="button" data-close>Fechar</button></div><div id="lines"></div><p id="total"></p><form id="checkout" method="post" action="/site-pedido">{hidden("token",token)}{hidden("request",secrets.token_hex(16))}{hidden("items","[]")}
    {field("name","Seu nome",extra='maxlength="150" autocomplete="name"')}{field("contact","Telefone ou e-mail",extra='maxlength="180" minlength="3"')}{field("address","Endereço ou orientação para retirada",optional=True,extra='maxlength="500"')}{select("method","Como deseja pagar",[(m,m) for m in cfg["methods"]],"Selecione",required=True)}
    <p>{e(cfg["delivery"])}</p><button>Confirmar pedido</button></form></dialog><div id="feedback" role="status" aria-live="polite"></div></body></html>'''


def catalog_photo(db,q):
    table={"referencia":"refs","cor":"variants"}.get(q.get("tipo"))
    if not table:return None
    row=db.execute(f"SELECT photo FROM {table} WHERE id=?",(q.get("id"),)).fetchone()
    return row[0] if row else None


def item_catalog(db):
    cfg=config(db)
    brand=e(cfg["brand"])
    logo="/site-imagem?tipo=logo" if db.execute("SELECT 1 FROM store_brand WHERE id=1").fetchone() else "/nebula.svg"
    rows=db.execute("""SELECT r.id,r.code,r.description,r.photo IS NOT NULL AS cover,
        v.id AS sku,v.color,v.name,v.size,v.photo IS NOT NULL AS swatch
        FROM refs r LEFT JOIN variants v ON v.ref=r.id
        ORDER BY r.code COLLATE NOCASE,r.id,v.color COLLATE NOCASE,v.name COLLATE NOCASE,v.size COLLATE NOCASE,v.id""")
    sections=[]
    def picture(kind,number,label):
        if not number:return '<span class="catalog-no-photo">Sem foto</span>'
        return f'<img loading="lazy" src="/catalogo-foto?tipo={kind}&amp;id={number}" alt="{e(label)}">'
    for rid,group in groupby(rows,key=lambda r:r["id"]):
        variants=list(group)
        ref=variants[0]
        cover=picture("referencia",rid,ref["description"]) if ref["cover"] else picture("cor",next((v["sku"] for v in variants if v["swatch"] and (v["color"] or "").strip().casefold()=="1i"),None),ref["description"])
        colors=[]
        for _,items in groupby((v for v in variants if v["sku"] is not None),key=lambda v:((v["color"] or "").casefold(),(v["name"] or "").casefold())):
            items=list(items)
            v=items[0]
            sizes=", ".join(dict.fromkeys(x["size"] or "Único" for x in items))
            image=picture("cor",next((x["sku"] for x in items if x["swatch"]),None),v["name"] or v["color"])
            colors.append(f'<figure>{image}<figcaption><strong>{e(v["name"])}</strong><span>Cód. da cor {e(v["color"])}</span><span>Tamanho: {e(sizes)}</span></figcaption></figure>')
        variants_html="".join(colors) or "<p>Nenhuma cor cadastrada.</p>"
        sections.append(f'<section class="reference-band"><div class="reference-summary">{cover}<div><small>Referência {e(ref["code"])}</small><h2>{e(ref["description"])}</h2></div></div><div class="catalog-colors">{variants_html}</div></section>')
    return f"""<!doctype html><html lang="pt-BR" class="catalog-page"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1"><title>Catálogo de itens · {brand}</title><script src="/appearance.js"></script><link rel="stylesheet" href="/store.css"><link rel="stylesheet" href="/photo-view.css"><script defer src="/photo-view.js"></script><link rel="stylesheet" href="/appearance.css"></head>
        <body><header><a class="brand" href="/site"><img src="{logo}" alt="">{brand}</a><a href="/site">Visitar site</a></header>
        <main class="item-catalog"><h1>Catálogo de itens</h1>{''.join(sections) or '<p>Nenhuma referência cadastrada.</p>'}</main></body></html>"""
