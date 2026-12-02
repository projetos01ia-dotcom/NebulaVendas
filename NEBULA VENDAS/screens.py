from icons import icon as glyph
from urllib.parse import urlencode
import audit
import inventory
import appearance
import communication
import reports
import dashboard
import polaris
from access import can_manage_account, GROUPS, grants, reviewers, may_review
from html import escape
from itertools import groupby
from collections import Counter
from unicodedata import normalize
from pathlib import Path

def e(value): return escape(str(value),quote=True)

def field(k,title,typ="text",optional=False,extra=""):
    return f'<label>{title}<input name="{k}" type="{typ}" {"" if optional else "required"} {extra}></label>'

def hidden(k,v): return f'<input type="hidden" name="{e(k)}" value="{e(v)}">'

def select(k,title,rows,empty=None,current=None,required=False):
    options = f'<option value="">{e(empty)}</option>' if empty else ""
    for value,label in rows:
        options+=f'<option value="{e(value)}" {"selected" if value==current else ""}>{e(label)}</option>'
    return f'<label>{title}<select name="{e(k)}" {"required" if required or not empty else ""}>{options}</select></label>'

def upload(k,title,accept,optional=False):
    return (f'<label>{e(title)}<span class="file-picker">'
            f'<input type="file" aria-label="{e(title)}" data-upload="{e(k)}" accept="{e(accept)}" {"" if optional else "required"}>'
            '<span class="file-picker-action" aria-hidden="true">Escolher arquivo</span>'
            '<span class="file-picker-name" aria-hidden="true">Nenhum arquivo selecionado</span></span></label>')

def photo(table,r):
    return f'<img loading="lazy" width="78" height="78" style="object-fit:cover;border-radius:8px" alt="Foto do produto" src="/imagem?tipo={table}&amp;id={r["id"]}">' if r["hasphoto"] else ""

def box(title,body): return f'<article><h2>{title}</h2>{body}</article>'

def fold(title,body):
    if not body:return ""
    return f'<details class="box"><summary>{title}</summary>{body}</details>'

def empty(msg): return f'<p>{msg}</p>'

def document(title,body):
    return f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} · NebulaVendas</title><link rel="icon" href="/nebula.svg" type="image/svg+xml"><script src="/appearance.js"></script><link rel="stylesheet" href="/style.css"><link rel="stylesheet" href="/photo-view.css"><script defer src="/photo-view.js"></script><link rel="stylesheet" href="/appearance.css"><link rel="stylesheet" href="/select.css"><script defer src="/ui.js"></script><script defer src="/polaris.js"></script></head><body>{body}</body></html>'

BRAND='<div class="brand"><img class="brand-logo" src="/nebula.svg" alt=""><span>Nebula<strong>Vendas</strong></span></div>'
VALUE=field("amount","Preço (R$)",extra='inputmode="decimal" placeholder="0,00"')
QTY=field("qty","Quantidade","number",extra='min="1" max="1000" value="1"')
PW=field("pw","Confirme sua senha","password",extra='autocomplete="current-password"')

class Screens:
    def __init__(self,c,u,path,query,config):
        self.c,self.u,self.path,self.q=c,u,path,query
        self.nav,self.metrics,self.br=config
        self.allowed=grants(u)
        if u["role"]=="admin":self.allowed=self.allowed|{"dados"}

    def form(self,action,body,label):
        if action not in ("logout","profile") and action not in self.allowed:return ""
        return '<form class="flow" method="post">'+hidden("action",action)+hidden("csrf",self.u["csrf"])+body+f'<button>{label}</button></form>'

    def delete(self,table,rid):
        if "delete_"+table not in self.allowed:return ""
        return '<form method="post" class="del" data-confirm="Excluir este registro e seus dados dependentes?">'+hidden("action","delete")+hidden("csrf",self.u["csrf"])+hidden("table",table)+hidden("id",rid)+'<button class="danger">Excluir</button></form>'

    def render(self):
        if self.path!="perfil" and self.path not in self.allowed:raise ValueError("Sem permissão para acessar esta tela.")
        title=self.nav[self.path][1]
        def link(key):
            if key not in self.allowed:return ""
            _, label = self.nav[key]
            active = ' class="active" aria-current="page"' if self.path == key else ""
            return f'<a href="/{key}" title="{label}" aria-label="{label}"{active}><span aria-hidden="true">{glyph(key)}</span><b>{label}</b></a>'
        def module(key, title, pages):
            links = "".join(link(page) for page in pages)
            if not links:return ""
            return f'<details class="stock-menu" data-module="{key}"><summary aria-label="{title}" title="{title}"><i aria-hidden="true">{glyph(key)}</i><b>{title}</b></summary><nav aria-label="{title}">{links}</nav></details>'
        menu='<nav aria-label="Início">'+link("inicio")+'</nav>'
        for key,title_,pages in polaris.guide.MODULES:
            menu+=module(key,title_,pages)
        section=next((label for _,label,pages in polaris.guide.MODULES if self.path in pages),"")
        breadcrumb = "" if self.path in ("inicio","perfil") else " &nbsp; / &nbsp; "+section
        intro={"siteconfig":"Gerencie as fontes de imagens do catálogo.","vitrine":"Escolha os produtos da vitrine e programe as ofertas.","meusite":"Personalize a loja e as informações de atendimento.","receber":"Consulte os valores devidos por cliente e registre os recebimentos.","pedidos":"Monte o pedido em nome do cliente e acompanhe os pedidos confirmados.","pagar":"Consulte vencimentos, registre despesas e acompanhe os pagamentos.","loja":"Selecione as peças do estoque e registre a venda em nome do cliente." if self.q.get("modo")=="promissoria" else "Escolha a modalidade para iniciar a venda.","clientes":"Consulte os clientes e suas compras.","dados":"Administre o inventário físico e a exclusão de dados.","perfil":"Escolha sua imagem e as notificações que deseja receber.","logs":"Consulte as atividades dos usuários e acompanhe o percurso das peças.","relatorios":"Consulte os relatórios disponíveis e exporte os resultados filtrados.","criar_relatorios":"Selecione os dados, combine filtros e monte seu relatório.","inicio":"Acompanhe as movimentações e os indicadores do seu estoque.","fornecedores":"Organize os grupos e códigos de valor de cada fornecedor.","referencias":"Consulte o catálogo por referência, tamanho e cor.","lotes":"Acompanhe cada lote da inclusão à conclusão.","produtos":"Consulte o saldo e a origem de cada peça disponível.","usuarios":"Gerencie as contas e os perfis de acesso da equipe.","auxiliares":"Cadastre os tamanhos da grade e os destinos da separação."}[self.path]
        name=self.u["name"]
        initials="".join(part[0] for part in name.split()[:2]).upper()
        avatar=self.c.execute("SELECT style FROM profile_avatars WHERE uid=?",(self.u["id"],)).fetchone()
        style=avatar[0] if avatar else "initials"
        face=self.avatar_face(style,initials)
        identity=f'<span class="avatar">{face}</span><span class="identity"><strong>{e(name)}</strong><small>{"Super admin" if self.u["role"]=="admin" else "Equipe"}</small></span>'
        toggle='<button id="sidebar-toggle" type="button" aria-controls="side-menu" aria-expanded="true" aria-label="Minimizar menu" title="Minimizar menu">◧</button>'
        sidenav='<div class="side-head">'+BRAND+toggle+'</div><div id="side-menu">'+menu+'</div><div class="account"><details><summary title="'+e(name)+'">'+identity+'</summary><a href="/perfil">Meu perfil</a>'+self.form("logout","","Sair")+'</details></div>'
        content=getattr(self,self.path)()
        if self.path in ("produtos","lotes","loja","pedidos") and inventory.active(self.c):
            content='<p class="notice" role="status">Estoque congelado para contagem física. As movimentações serão liberadas no encerramento.</p>'+content
        heading="Início" if self.path=="inicio" else title
        search='<div class="page-finder"><input type="search" id="page-finder" placeholder="Buscar tela…" aria-label="Buscar tela"><kbd>Ctrl K</kbd><div id="page-results" hidden></div></div>'
        header=(f'<header class="top app-header"><div class="page-heading"><small>NebulaVendas{breadcrumb} &nbsp; › &nbsp; {title}</small><h1>{heading}</h1></div>'
                +'<div class="header-actions">'+search+appearance.studio()+communication.toolbar(self.u["csrf"],self.u["id"],self.c.execute("SELECT coalesce(max(id),0) FROM chat_messages").fetchone()[0])+(polaris.toolbar(self.u["csrf"],self.u["id"]) if "polaris" in self.allowed else "")+'</div></header>')
        description="" if self.path=="inicio" else f'<p class="intro">{intro}</p>'
        return document(title,f'<aside>{sidenav}</aside><main data-session-csrf="{e(self.u["csrf"])}">{header}{description}{content}</main>')


    def avatar_face(self,style,initials):
        if style in communication.PORTRAITS:return f'<img src="/retrato?tipo={style}" alt="">'
        if style=="photo":return f'<img src="/avatar?id={self.u["id"]}" alt="">'
        return e(initials if style=="initials" else communication.AVATARS.get(style,initials))

    def perfil(self):
        saved=self.c.execute("SELECT style,photo IS NOT NULL FROM profile_avatars WHERE uid=?",(self.u["id"],)).fetchone()
        style=saved[0] if saved else "initials"
        options={**communication.PORTRAITS,**communication.AVATARS}
        if saved and saved[1]:options["photo"]="Minha foto"
        initials="".join(part[0] for part in self.u["name"].split()[:2]).upper()
        labels={"orbit":"Planeta","moon":"Lua","comet":"Cometa","star":"Estrela"}
        choices=""
        for key,title in options.items():
            choices+=f'<label><input type="radio" name="style" value="{key}" {"checked" if key==style else ""}><span class="avatar">{self.avatar_face(key,initials)}</span><span>{e(labels.get(key,title))}</span></label>'
        fields='<fieldset class="avatar-picker"><legend>Escolha seu avatar</legend>'+choices+'</fieldset>'+upload("image","Usar foto própria (PNG ou JPEG, até 2 MB)","image/png,image/jpeg",True)
        allowed=communication.permitted_notices(self.c,self.u)
        muted={r[0] for r in self.c.execute("SELECT category FROM notice_mutes WHERE uid=?",(self.u["id"],))}
        checks="".join(f'<label><input type="checkbox" name="cat_{k}" {"checked" if k not in muted else ""}> {v}</label>' for k,v in communication.CATEGORIES.items() if k in allowed)
        fields+='<fieldset class="notice-checks"><legend>Receber notificações de</legend>'+(checks or "Nenhuma categoria liberada para sua conta.")+'</fieldset>'
        return box(e(self.u["name"]),self.form("profile",fields,"Salvar perfil"))

    def relatorios(self):return reports.page(self)

    def criar_relatorios(self):return reports.create_page(self)

    def recent(self):
        rows=self.c.execute("SELECT l.*,s.name FROM lots l JOIN suppliers s ON s.id=l.supplier ORDER BY l.id DESC")
        return "".join(f'<div class="row"><a href="/lotes?id={r["id"]}"><code>LT-{r["id"]:04}</code> &nbsp; {e(r["name"])} &nbsp; <span class="tag">{r["phase"]}</span></a></div>' for r in rows) or empty("Nenhum lote registrado.")

    def inicio(self):
        authorized={k for k in dashboard.WIDGETS if "dash_"+k in self.allowed}
        visible=set(self.u["panels"].split(",")) & authorized
        cards=""
        for k,(label,query) in self.metrics.items():
            if k in visible:
                icon=glyph({"estoque":"estoque","lotes":"lotes","refs":"referencias","fornecedores":"fornecedores"}[k])
                detail_query,detail_label={
                    "estoque":("SELECT count(DISTINCT v.ref) FROM units u JOIN variants v ON v.id=u.variant LEFT JOIN lots l ON l.id=u.lot WHERE dest=1 AND (lot IS NULL OR phase='Conclusão') AND u.id NOT IN (SELECT unit FROM stock_exits)","referências no saldo"),
                    "lotes":("SELECT count(*) FROM lots WHERE phase='Revisão'","aguardando revisão"),
                    "refs":("SELECT count(*) FROM variants","variações cadastradas"),
                    "fornecedores":("SELECT count(*) FROM groups_","grupos cadastrados"),
                }[k]
                detail=self.c.execute(detail_query).fetchone()[0]
                cards+=f'<div class="card"><header><small>{label}</small><i>{icon}</i></header><strong>{self.c.execute(query).fetchone()[0]}</strong><footer><b>{detail}</b> {detail_label}</footer></div>'
        if "valor_estoque" in visible:
            balance=dashboard.stock_value(self.c)
            quantity=balance["pieces"]
            pieces="1 peça com código de valor" if quantity==1 else f"{quantity} peças com código de valor"
            cards+=f"""<div class="card"><header><small>Valor em estoque</small><i>{glyph("produtos")}</i></header>
                <strong>{self.br(balance["applied"])}</strong>
                <footer>{pieces}<br>Ao preço de referência: <b>{self.br(balance["reference"])}</b></footer></div>"""
        charts=""
        if "trend" in visible:charts+=dashboard.trend(self.c,self.q)
        if "phases" in visible:charts+=dashboard.distribution(self.c)
        content='<div class="cards">'+cards+'</div><div class="dash-charts">'+charts+'</div>'
        if "sales" in visible:content+=dashboard.sales_activity(self.c,self.q,self.br)
        if "supplier_activity" in visible:content+=dashboard.supplier_activity(self.c,self.q)
        if "recent" in visible:content+=dashboard.recent(self.c,"lotes" in self.allowed,self.q)
        if not visible:
            logo = Path(__file__).with_name("nebula.svg").read_text(encoding="utf-8-sig")
            content = '<div class="dashboard-emblem" role="img" aria-label="NebulaVendas"><i class="nebula-stars" aria-hidden="true"></i>'+logo+'</div>'
        groups=[]
        for title,keys in (("Estoque",("estoque","valor_estoque","refs")),
                           ("Lançamentos",("lotes","trend","phases","recent")),
                           ("Fornecedores",("fornecedores","supplier_activity")),
                           ("Vendas",("sales",))):
            options="".join(f'<label><input type="checkbox" name="{k}" {"checked" if k in visible else ""}><span>{dashboard.WIDGETS[k]}</span></label>'
                            for k in keys if k in authorized)
            if options:groups.append(f'<fieldset><legend>{title}</legend>{options}</fieldset>')
        if groups:
            fields='<div class="dashboard-options">'+''.join(groups)+'</div>'
            content+=fold("Personalizar dashboard",self.form("panels",fields,"Salvar preferências"))
        return content

    def record_link(self,key,rid,label):
        query={"busca":self.q["busca"]} if self.q.get("busca") else {}
        if key=="produto":query.update({k:self.q[k] for k in ("valor","fornecedor") if self.q.get(k)})
        if key=="parcela":query.update({k:self.q[k] for k in ("situacao","de","ate") if self.q.get(k)})
        query[key]=rid
        return f'<a class="record-launch" aria-haspopup="dialog" href="/{self.path}?{e(urlencode(query))}"><span>{label}</span>{glyph("open")}</a>'

    def record_dialog(self,title,body):
        return (f'<dialog class="record-window" aria-labelledby="record-title"><header><h2 id="record-title">{e(title)}</h2>'
                '<button type="button" data-record-close>Fechar</button></header>'+body+'</dialog>')

    def fornecedores(self):
        suppliers = self.c.execute("SELECT id,name FROM suppliers ORDER BY name").fetchall()
        create = fold("Novo fornecedor", self.form("supplier",field("name","Nome do fornecedor"),"Cadastrar")) if "supplier" in self.allowed else ""
        if not suppliers:
            return create + empty("Nenhum fornecedor cadastrado.")
        entries = []
        for supplier in suppliers:
            sid = supplier["id"]
            expanded = str(sid) == self.q.get("id")
            entries.append(self.record_link("id",sid,e(supplier["name"])))
            if expanded:
                entries.append(self.record_dialog(supplier["name"],self.supplier_details(sid)))
        return box("Fornecedores cadastrados", '<div class="supplier-list">'+"".join(entries)+'</div>'+create)

    def supplier_details(self, sid):
        groups = ""
        for group in self.c.execute("SELECT * FROM groups_ WHERE supplier=? ORDER BY name",(sid,)):
            gid = group["id"]
            prices = self.c.execute("SELECT * FROM prices WHERE grp=? ORDER BY code",(gid,)).fetchall()
            rows=""
            for r in prices:
                pid=r["id"]
                barcode=e(r["barcode"])
                actions=self.delete("prices",pid)
                if self.allowed.intersection(("barcode_edit","barcode_history")):
                    history=self.c.execute("""SELECT h.id,h.barcode,h.source,u.name,
                        strftime('%d/%m/%Y %H:%M',h.recorded,'localtime') AS moment FROM barcode_history h
                        LEFT JOIN users u ON u.id=h.actor WHERE h.price=? ORDER BY h.id DESC""",(pid,)).fetchall()
                    if history and "barcode_edit" in self.allowed:
                        fields=hidden("id",pid)+hidden("version",history[0]["id"])+field("barcode","Novo código de barras",extra='maxlength="250"')
                        actions=fold("Alterar código",self.form("barcode_edit",fields,"Salvar alteração"))+actions
                    if "barcode_history" in self.allowed:
                        entries="".join(f'<li><code>{e(h["barcode"])}</code> {" · Atual" if i==0 else ""}<br><small>{e(h["moment"])} · {e(h["source"])}{(" · "+e(h["name"])) if h["name"] else ""}</small></li>' for i,h in enumerate(history))
                        barcode+=f'<details><summary>Histórico ({len(history)})</summary><ol>{entries}</ol></details>'
                action_cell=f'<td>{actions}</td>' if actions else ""
                rows+=f'<tr id="valor-{pid}"><td><code>{e(r["code"])}</code></td><td>{self.br(r["amount"])}</td><td>{barcode}</td>{action_cell}</tr>'
            headers = "<th>Ações</th>" if self.allowed.intersection(("barcode_edit","delete_prices")) else ""
            body = f'<div class="table-scroll"><table><thead><tr><th>Código</th><th>Preço</th><th>Código de barras</th>{headers}</tr></thead><tbody>{rows}</tbody></table></div>' if prices else empty("Nenhum código de valor neste grupo.")
            if self.allowed.intersection(("price","delete_groups_")):
                body += fold("Novo código de valor",self.form("price",hidden("grp",gid)+field("code","Código do subgrupo")+VALUE+field("barcode","Código de barras (vazio para gerar)",optional=True),"Cadastrar código"))
                body += self.delete("groups_",gid).replace(">Excluir<",">Excluir grupo<")
            expanded=" open" if self.q.get("grupo")==str(gid) else ""
            groups+=f'<details class="box"{expanded}><summary>{e(group["name"])} <small>· Códigos de valor: {len(prices)}</small></summary>{body}</details>'

        if not groups: groups = empty("Nenhum grupo cadastrado para este fornecedor.")
        if self.allowed.intersection(("group","delete_suppliers")):
            groups += fold("Novo grupo",self.form("group",hidden("supplier",sid)+field("name","Nome do grupo"),"Cadastrar grupo"))
            groups += self.delete("suppliers",sid).replace(">Excluir<",">Excluir fornecedor<")
        return '<div class="supplier-details"><h3>Grupos e códigos de valor</h3>'+groups+"</div>"

    def catalog_photo(self,table,row,caption):
        action = "ref_photo" if table=="refs" else "sku_photo"
        image = photo(table,row)
        preview = (f'<a href="/imagem?tipo={table}&amp;id={row["id"]}" target="_blank" aria-label="Ampliar {e(caption)}">{image}</a>'
                   if image else '<span class="photo-empty">Sem foto</span>')
        edit = self.form(action,hidden("id",row["id"])+upload("image","Imagem JPEG ou PNG","image/jpeg,image/png"),"Salvar foto")
        return '<div class="catalog-photo">'+preview+'<div><strong>'+e(caption)+'</strong>'+fold("Trocar foto" if image else "Adicionar foto",edit)+'</div></div>'

    def referencias(self):
        content=""
        sizes = self.c.execute("SELECT name,name FROM sizes ORDER BY id").fetchall() if "variant" in self.allowed else []
        if "referencias" in self.allowed:
            content+=fold("Cadastrar referência",self.form("ref",field("code","Referência")+field("description","Descrição")+select("kind","Tipo",[("UN","UN · Unidade"),("GRD","GRD · Grade")])+VALUE+upload("image","Foto geral (opcional)","image/jpeg,image/png",True),"Cadastrar"))
            if "import" in self.allowed:content+=fold("Importar planilha CSV",'<p>Salve a planilha como CSV UTF-8. Use uma linha por cor e tamanho e repita os dados gerais. <a class="tag" href="/modelo.csv">Baixar modelo</a></p>'+self.form("import",upload("filedata","Planilha",".csv"),"Importar"))
        term=self.q.get("busca","")
        content+=f'<form class="flow"><label>Buscar no catálogo<input name="busca" value="{e(term)}" placeholder="Código ou descrição"></label><button>Buscar</button></form>'
        for r in self.c.execute("SELECT id,code,description,kind,amount,photo IS NOT NULL AS hasphoto FROM refs WHERE instr(lower(code||' '||description),lower(?))>0 ORDER BY code",(term,)):
            title=photo("refs",r)+f' <code>{e(r["code"])}</code> · {e(r["description"])} · {r["kind"]} · {self.br(r["amount"])}'
            content+=self.record_link("ref",r["id"],title)
            if self.q.get("ref")!=str(r["id"]):continue
            body=self.catalog_photo("refs",r,"Foto geral · "+r["code"])+"<h3>SKUs por cor</h3>"
            variants=self.c.execute("SELECT id,size,color,name,amount,photo IS NOT NULL AS hasphoto FROM variants WHERE ref=? ORDER BY size,color",(r["id"],))
            for size,rows in groupby(variants,key=lambda v:v["size"]):
                colors=""
                show_size=False
                for v in rows:
                    sku=" ".join(filter(None,(r["code"],size,v["color"],v["name"])))
                    price=v["amount"] if v["amount"] is not None else r["amount"]
                    colors+=f'<section class="sku-photo" id="sku-{v["id"]}">'+self.catalog_photo("variants",v,sku)+f'<div>{self.br(price)} {self.delete("variants",v["id"])}</div></section>'
                    show_size |= str(v["id"])==self.q.get("sku")
                if size:
                    body+=f'<details class="box" {"open" if show_size else ""}><summary>Tamanho {e(size)}</summary>{colors}</details>'
                else:
                    body+=colors
            if "variant" in self.allowed:
                fields=hidden("ref",r["id"])+(select("size","Tamanho",sizes) if r["kind"]=="GRD" else "")+field("color","Código da cor")+field("name","Nome da cor")+field("override","Preço da cor (opcional)",optional=True)+upload("image","Foto da cor (opcional)","image/jpeg,image/png",True)
                if r["kind"]=="GRD" and not sizes:
                    body+=empty("Cadastre um tamanho em Estoque → Auxiliares para adicionar cores.")
                else:
                    body+=self.form("variant",fields,"Adicionar cor")
            content+=self.record_dialog(r["code"]+" · "+r["description"],body+self.delete("refs",r["id"]))

        return content

    def variant_picker(self):
        rows = self.c.execute("""SELECT v.id,r.id AS ref,r.code,r.description,v.size,v.color,v.name
            FROM variants v JOIN refs r ON r.id=v.ref ORDER BY r.code,v.size,v.color""")
        options = ""
        for ref, variants in groupby(rows,key=lambda r:(r["ref"],r["code"],r["description"])):
            options += f'<optgroup label="{e(ref[1])} · {e(ref[2])}">'
            for v in variants:
                label = " · ".join(e(v[k]) for k in ("size","color","name") if v[k])
                options += f'<option value="{v["id"]}">{label}</option>'
            options += "</optgroup>"
        return ('<div class="ref-picker"><label>Pesquisar referência<input type="search" data-ref-search '
                'autocomplete="off" placeholder="Digite o código ou a descrição"></label>'
                '<div class="matches" aria-live="polite"></div>'
                '<label>Cor e tamanho<select required name="variant"><option value="">Selecione a peça</option>'
                +options+'</select></label></div>')

    def lot_units(self,lid):
        return self.c.execute("SELECT u.*,v.size,v.color,v.name,r.code,r.description,p.code AS pricecode,d.name AS destination,d.color AS dest_color FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref LEFT JOIN prices p ON p.id=u.price LEFT JOIN dests d ON d.id=u.dest WHERE lot=? ORDER BY r.code,v.size,v.color,p.id,u.id",(lid,)).fetchall()

    def lot_detail(self,lid):
        l=self.c.execute("SELECT l.*,s.name FROM lots l JOIN suppliers s ON s.id=l.supplier WHERE l.id=?",(lid,)).fetchone()
        if not l:return empty("Lote não encontrado.")
        stage=l["phase"]
        items=self.lot_units(lid)
        ready=stage=="Separação" and bool(items) and all(v["dest"] is not None for v in items)
        closing=ready and self.q.get("fechar")=="1" and "finish" in self.allowed
        phases=["Inclusão","Conferência","Separação","Fechamento","Revisão","Conclusão"]
        step=phases.index("Fechamento" if closing else stage)
        markers="".join(f'<li class="{"reached" if i<=step else ""}"'+(' aria-current="step"' if i==step else '')+f'>{name}</li>' for i,name in enumerate(phases))
        progress=f'<div class="lot-progress"><progress aria-label="Etapa do lote" value="{step+1}" max="{len(phases)}"></progress><ol>{markers}</ol></div>'
        body=f'<p>{e(l["name"])} · <span class="tag">{stage}</span> · {len(items)} peça(s)</p>'
        def form(a,fields,label):return self.form(a,hidden("lot",lid)+fields,label)
        can_include = stage=="Inclusão" and l["creator"]==self.u["id"]
        if can_include and "item" in self.allowed:
            body+='<h3 class="lot-section">Incluir peças</h3>'+form("item",self.variant_picker()+QTY,"Incluir peças")
            if "ref" in self.allowed:body+='<a class="tag" href="/referencias">Cadastrar referência no banco</a>'
        lot_header=box(f'Lote LT-{l["id"]:04}', progress+body)
        body=""

        if stage=="Inclusão":
            references=[(code,list(rows)) for code,rows in groupby(items,key=lambda r:r["code"])]
            references.sort(key=lambda group:max(piece["id"] for piece in group[1]),reverse=True)
            for code,pieces in references:
                rows=""
                for piece in pieces:
                    rows+=f'<tr><th scope="row">#{piece["id"]}</th><td>{e(piece["size"] or "Único")}</td><td><code>{e(piece["color"])}</code></td><td>{e(piece["name"])}</td></tr>'
                table=('<div class="table-scroll"><table><thead><tr><th>Peça</th><th>Tamanho</th>'
                       '<th>Código da cor</th><th>Cor</th></tr></thead><tbody>'+rows+'</tbody></table></div>')
                body+=(f'<details class="piece-group"><summary><strong>{e(code)}</strong>'
                       f'<span>{len(pieces)} {"unidade" if len(pieces)==1 else "unidades"}</span></summary>'+table+'</details>')
        elif stage=="Conclusão":
            for _,records in groupby(items,key=lambda r:(r["variant"],r["price"],r["dest"]==1)):
                rows=list(records)
                v=rows[0]
                valuation=f'{e(v["pricecode"])} · {self.br(v["amount"])}' if v["dest"]==1 else "Sem precificação"
                body+=f'<div class="row"><code>{e(v["code"])}</code> · {e(v["size"])} {e(v["color"])} {e(v["name"])} · {valuation} × {len(rows)}</div>'
        if not items:
            body+=empty("Nenhuma peça incluída neste lote.")
        if can_include and items and "advance" in self.allowed:
            users=reviewers(self.c,self.u["id"])
            forward=form("advance",select("assigned","Encaminhar para",users,"Todos os conferentes")+PW,"Enviar para conferência")
            body+='<details class="lot-forward"><summary class="button">Avançar</summary><h3>Encaminhar lote</h3>'+forward+'</details>'
        if stage in ("Conferência","Separação") and not closing:
            reviewing = stage=="Conferência"
            eligible = not reviewing or may_review(l,self.u)
            edit = eligible and "assign" in self.allowed
            dests=self.c.execute("SELECT id,name FROM dests ORDER BY id").fetchall() if edit else []
            groups=""
            for code,records in groupby(items,key=lambda v:v["code"]):
                pieces=list(records)
                rows=""
                for v in pieces:
                    label=f'Peça #{v["id"]} · {e(v["size"])} {e(v["color"])} {e(v["name"])}'
                    if edit:
                        rows+=select("unit_"+str(v["id"]),label,dests,"Escolha o destino",v["dest"])+hidden("old_"+str(v["id"]),v["dest"] or "")
                    else:
                        rows+=f'<div class="row">{label} · {e(v["destination"] or "A definir")}</div>'
                groups+=fold(f'{e(code)} · {len(pieces)} un.', '<div class="stack">'+rows+'</div>')
            controls=""
            if edit:controls+='<button name="action" value="assign" formnovalidate>Salvar destinos</button>'
            if reviewing and eligible and "accept" in self.allowed:
                controls+='<button name="action" value="accept">Aceitar quantidades e iniciar separação</button>'
            body+=('<form method="post">'+hidden("lot",lid)+hidden("csrf",self.u["csrf"])+groups+'<div class="flow">'+controls+'</div></form>') if controls else groups
            if ready and "finish" in self.allowed:
                body+=f'<a class="button" href="/lotes?id={l["id"]}&amp;fechar=1">Avançar para códigos de valor</a>'
        if closing:
            prices=[(pid,f"{group} · {code} · {self.br(amount)}") for pid,group,code,amount in self.c.execute(
                "SELECT p.id,g.name,p.code,p.amount FROM prices p JOIN groups_ g ON g.id=p.grp WHERE g.supplier=? ORDER BY g.name,p.code",(l["supplier"],))]
            groups=""
            for (code,description),records in groupby(items,key=lambda v:(v["code"],v["description"])):
                pieces=list(records)
                rows=""
                for v in pieces:
                    pid=v["id"]
                    choice=select(f"price_{pid}",f"Código de valor da peça #{pid}",prices,"Escolha o código e o preço",v["price"],required=True) if v["dest"]==1 else "<small>Sem precificação</small>"
                    rows+=(f'<div class="pricing-row"><strong>Peça #{pid}</strong>'
                           f'<div><small>Tamanho</small>{e(v["size"] or "Único")}</div>'
                           f'<div><small>Cor</small>{e(v["name"])} <code>{e(v["color"])}</code></div>'
                           f'<div><small>Destino</small><b>{e(v["destination"])}</b></div>'
                           +hidden(f"dest_{pid}",v["dest"])+choice+'</div>')
                count="peça" if len(pieces)==1 else "peças"
                groups+=(f'<section class="pricing-group"><header><h3>Referência {e(code)} · {e(description)}</h3>'
                         f'<span>{len(pieces)} {count}</span></header>{rows}</section>')
            body+=empty("Confira o tamanho, a cor e o destino de cada peça. Escolha o código de valor apenas para as peças destinadas ao estoque.")
            confirm_dialog=('<dialog class="lot-dialog" aria-labelledby="finish-title"><h2 id="finish-title">Confirmar conferência</h2>'
                            '<p>Confira os destinos de todas as peças e os valores das destinadas ao estoque. Ao confirmar, o lote segue para revisão. A entrada no estoque depende da aprovação final.</p>'
                            +field("pw","Sua senha","password",extra='disabled autocomplete="current-password"')+
                            '<div class="flow"><button type="button" class="light" data-cancel-finish>Voltar à precificação</button><button>Confirmar e enviar para revisão</button></div></dialog>')
            body+=('<form class="flow" method="post" data-finish>'+hidden("action","finish")+hidden("lot",lid)+hidden("csrf",self.u["csrf"])+groups+
                   '<button>Concluir</button>'+confirm_dialog+'</form>') if prices or not any(v["dest"]==1 for v in items) else empty("Cadastre um código de valor para este fornecedor antes de concluir.")
            body+=f'<a class="tag" href="/lotes?id={l["id"]}">Voltar aos destinos</a>'
        if stage=="Revisão":
            rows=""
            for v in items:
                values=(f'#{v["id"]}',v["code"],v["description"],v["size"] or "Único",v["color"],v["name"],v["destination"],v["pricecode"] if v["dest"]==1 else "—",self.br(v["amount"]) if v["dest"]==1 else "—")
                tint=f' class="destination-row" style="--destination-color:{e(v["dest_color"])}"' if v["dest"]!=1 or v["dest_color"]!="#81949f" else ""
                rows+=f"<tr{tint}>"+"".join("<td>"+e(value)+"</td>" for value in values)+"</tr>"
            headings=("Peça","Referência","Descrição","Tamanho","Código da cor","Cor","Destino","Código de valor","Valor")
            body+=empty("Compare as peças abaixo com o relatório usado na inclusão. Verifique as quantidades, os destinos e os valores antes de autorizar a entrada.")
            body+='<div class="table-scroll"><table><thead><tr>'+"".join("<th>"+h+"</th>" for h in headings)+'</tr></thead><tbody>'+rows+'</tbody></table></div>'
            in_stock=sum(v["dest"]==1 for v in items)
            body+=f'<p><strong>{len(items)} peças · Valor das peças para estoque {self.br(sum(v["amount"] for v in items if v["dest"]==1))}</strong><br>Destino estoque: {in_stock} · Outros destinos: {len(items)-in_stock}</p>'
            if self.u["id"]==l["creator"] or "approve" in self.allowed:
                body+='<form method="post" class="flow">'+hidden("action","approve")+hidden("lot",lid)+hidden("csrf",self.u["csrf"])+PW+'<button>Aprovar lançamento</button></form>'
            else:body+=empty("Aguardando aprovação de quem abriu o lote ou de um usuário autorizado.")
        if stage=="Conclusão":
            body+=fold("Destinos por unidade","".join(f'<div class="row">Peça #{v["id"]} · {e(v["code"])} {e(v["color"])} · {e(v["destination"])}</div>' for v in items))
        return lot_header+box("Revisão final do lote" if stage=="Revisão" else "Precificação das peças" if closing else "Peças incluídas",body)+self.delete("lots",lid).replace(">Excluir<",">Excluir lote<")

    def pedidos(self):
        from sales import shop
        return shop(self,order=True)

    def siteconfig(self):
        import imagebank
        return imagebank.page(self)

    def meusite(self):
        import ecommerce
        return ecommerce.settings_page(self)

    def vitrine(self):
        import ecommerce
        return ecommerce.panel(self)

    def receber(self):
        from finance import page
        return page(self)

    def pagar(self):
        from finance import page
        return page(self)

    def loja(self):
        from sales import shop
        return shop(self)

    def clientes(self):
        from sales import clients
        return clients(self)

    def dados(self):
        return inventory.admin_page(self)

    def lotes(self):
        if self.q.get("modo")=="contagem":return inventory.count_page(self)
        if not self.q.get("id") and self.q.get("modo")!="lancamentos":
            menu='<a class="record-launch" href="/lotes?modo=lancamentos">Lançamentos</a>'
            if "inventory_entry" in self.allowed:menu+='<a class="record-launch" href="/lotes?modo=contagem">Contagem de estoque</a>'
            return box("Escolha a operação",menu)
        if self.q.get("id"):return '<a class="tag" href="/lotes?modo=lancamentos">Todos os lançamentos</a>'+self.lot_detail(self.q["id"])
        return box("Abrir lote",self.form("lot",select("supplier","Fornecedor",self.c.execute("SELECT id,name FROM suppliers ORDER BY name")),"Criar lote"))+box("Lotes registrados",self.recent())

    def logs(self):
        return audit.page(self)

    def produtos(self):
        term=self.q.get("busca","").strip()
        selected=self.q.get("valor","")
        supplier=self.q.get("fornecedor","")
        rows=self.c.execute("""SELECT u.*,r.id AS ref_id,r.code,r.description,v.size,v.color,v.name,
                r.photo IS NOT NULL AS ref_photo,v.photo IS NOT NULL AS sku_photo,
                s.id AS supplier_id,s.name AS supplier,usr.name AS author,p.code AS price_code
            FROM units u JOIN variants v ON v.id=u.variant JOIN refs r ON r.id=v.ref
            LEFT JOIN lots l ON l.id=u.lot LEFT JOIN suppliers s ON s.id=l.supplier
            LEFT JOIN users usr ON usr.id=u.direct_by LEFT JOIN prices p ON p.id=u.price
            WHERE u.dest=1 AND (u.lot IS NULL OR l.phase='Conclusão')
            AND NOT EXISTS(SELECT 1 FROM cart_units cu WHERE cu.unit=u.id)
            AND NOT EXISTS(SELECT 1 FROM stock_exits x WHERE x.unit=u.id)
            ORDER BY r.id,v.size,v.id,u.id""").fetchall()
        codes=sorted({r["price_code"] for r in rows if r["price_code"]},key=str.casefold)
        options=[("code:"+code,code) for code in codes]+[("none","Sem código de valor")]
        picker=select("valor","Código de valor",options,empty="Todos os códigos",current=selected)
        suppliers=self.c.execute("SELECT id,name FROM suppliers ORDER BY name COLLATE NOCASE")
        origins=[(str(i),name) for i,name in suppliers]+[("direct","Entrada direta (sem fornecedor)")]
        supplier_picker=select("fornecedor","Fornecedor",origins,empty="Todos os fornecedores",current=supplier)
        clear='<a href="/produtos">Limpar filtros</a>' if term or selected or supplier else ""
        body=f'<form class="flow stock-search" method="get" action="/produtos" role="search"><label>Buscar no estoque<input type="search" name="busca" value="{e(term)}" placeholder="Referência, descrição, cor ou código de valor"></label>{supplier_picker}{picker}<button>Buscar</button>{clear}</form>'
        if "direct" in self.allowed:body+=fold("Entrada direta",self.form("direct",self.variant_picker()+QTY,"Adicionar ao estoque"))
        def searchable(value):
            return "".join(c for c in normalize("NFD",value.casefold()) if not 0x300<=ord(c)<=0x36f)
        terms=searchable(term).split()
        def matches(row):
            if supplier and supplier!=(str(row["supplier_id"]) if row["lot"] is not None else "direct"):return False
            code=row["price_code"]
            if selected and selected!=("code:"+code if code else "none"):return False
            if not terms:return True
            text=searchable(" ".join(str(row[k] or "") for k in ("code","description","size","color","name","supplier"))+" "+(code or "Sem código de valor"))
            return all(word in text for word in terms)
        rows=filter(matches,rows)
        found=False
        for (code,desc),units in groupby(rows,key=lambda r:(r["code"],r["description"])):
            found=True
            units=list(units)
            rid=units[0]["ref_id"]
            title=f"{code} · {desc} · {len(units)} un."
            counts=Counter(r["price_code"] for r in units)
            badges="".join(f'<small class="tag">{e(code or "Sem código")} × {n}</small>' for code,n in counts.items())
            def thumb(kind, item):
                return f'<img class="stock-thumb" src="/loja-foto?tipo={kind}&amp;id={item}" alt="" loading="lazy" width="56" height="56">'
            pictured=next((row for row in units if row["sku_photo"] and (row["color"] or "").strip().casefold()=="1i"),None)
            cover=thumb("refs",rid) if units[0]["ref_photo"] else thumb("variants",pictured["variant"]) if pictured else ""
            body+=self.record_link("produto",rid,cover+e(title)+'<span class="stock-codes">Código de valor '+badges+'</span>')
            if self.q.get("produto")!=str(rid):continue
            sizes=""
            for size, group in groupby(units,key=lambda r:r["size"]):
                colors=""
                sized=list(group)
                for _,vs in groupby(sized,key=lambda r:r["variant"]):
                    vs=list(vs)
                    origins=""
                    for v in vs:
                        origin=f'<a class="tag" href="/lotes?id={v["lot"]}">LT-{v["lot"]:04} · {e(v["supplier"])}</a>' if v["lot"] else "Entrada direta · "+e(v["author"])
                        exit_form=fold("Registrar saída",self.form("stock_exit",hidden("id",v["id"])+field("reason","Motivo ou destino da saída"),"Confirmar saída"))
                        origins+=f'<div class="row">Peça #{v["id"]} · {origin} · <strong>Código de valor: {e(v["price_code"] or "Sem código")}</strong> · {self.br(v["amount"])} {self.delete("units",v["id"])}{exit_form}</div>'
                    image=thumb("variants",vs[0]["variant"]) if vs[0]["sku_photo"] else thumb("refs",rid) if units[0]["ref_photo"] else ""
                    colors+=fold(image+e(vs[0]["color"])+" · "+e(vs[0]["name"])+f" · {len(vs)} un.",origins)
                sizes+=fold(e(size)+f" · {len(sized)} un.",colors) if size else colors
            body+=self.record_dialog(title,sizes)
        return body+("" if found else empty("Nenhuma peça encontrada com esses filtros." if term or selected or supplier else "O estoque está vazio. As peças destinadas ao estoque aparecem aqui ao concluir o lote."))

    def usuarios(self):
        def checkboxes(current):
            sections=""
            for page,(title,actions) in GROUPS.items():
                checks=""
                for key,label in [(page,"Visualizar tela"),*actions.items()]:
                    if key in self.allowed:
                        checked=" checked" if key in current else ""
                        checks+=f'<label><input type="checkbox" name="perm_{key}"{checked}>{e(label)}</label>'
                if checks:sections+=f'<fieldset><legend>{title}</legend>{checks}</fieldset>'
            return '<div class="perm-grid">'+sections+'</div>'
        accounts=""
        for account in self.c.execute("SELECT id,name,role,catalog,grants FROM users WHERE id NOT IN (SELECT uid FROM removed_users) ORDER BY name"):
            name=e(account["name"])
            admin=account["role"]=="admin"
            accounts+=self.record_link("usuario",account["id"],name+(" · Super admin" if admin else ""))
            if str(account["id"])!=self.q.get("usuario"):continue
            uid_field=hidden("uid",account["id"])
            details=empty("Super admin · Acesso integral." if admin else "Conta da equipe")
            if can_manage_account(self.u,account):
                if not admin:
                    details+=fold("Permissões",self.form("permissions",uid_field+checkboxes(grants(account)),"Salvar permissões"))
                    if self.u["role"]=="admin":
                        details+=communication.settings_form(self.c,account,self.u["csrf"])
                fields=uid_field+field("new_pw","Nova senha","password",extra='minlength="8" maxlength="200" autocomplete="new-password"')+field("confirm_pw","Repita a nova senha","password",extra='autocomplete="new-password"')
                details+=fold("Trocar senha",self.form("user_password",fields,"Salvar nova senha"))
                if account["id"]!=self.u["id"] and "user_remove" in self.allowed:
                    details+=f'<form method="post" class="del" data-confirm="Excluir a conta de {name}? O acesso será encerrado. Os registros anteriores serão preservados.">'+uid_field+hidden("csrf",self.u["csrf"])+hidden("action","user_remove")+'<button class="danger">Excluir usuário</button></form>'
            accounts+=self.record_dialog(account["name"],details)
        create=""
        if "user" in self.allowed:
            create=self.record_link("usuario","novo","Novo usuário")
            if self.q.get("usuario")=="novo":
                create+=self.record_dialog("Novo usuário",self.form("user",field("name","Nome de acesso")+field("pw","Senha inicial","password",extra='minlength="8" autocomplete="new-password"')+checkboxes(set()),"Criar usuário"))
        return box("Contas de acesso",accounts)+create

    def auxiliares(self):
        sizes = "".join(f'<div class="row">{e(name)} {self.delete("sizes",sid)}</div>' for sid,name in self.c.execute("SELECT id,name FROM sizes ORDER BY id"))
        grades = box("Tamanhos da grade",sizes+self.form("size",field("name","Novo tamanho"),"Cadastrar tamanho"))
        destinations=""
        for i,name,color in self.c.execute("SELECT id,name,color FROM dests ORDER BY id"):
            picker=field("color","Cor do destino","color",extra=f'value="{e(color)}"')
            edit=self.form("dest_color",hidden("id",i)+picker,"Salvar cor")
            destinations+=f'<div class="row"><span class="dest-swatch" style="background:{e(color)}"></span> {e(name)}'+fold("Alterar cor",edit)+(self.delete("dests",i) if i!=1 else "")+"</div>"
        create=self.form("dest",field("name","Novo destino")+field("color","Cor do destino","color",extra='value="#81949f"'),"Cadastrar destino")
        return grades+box("Destinos",destinations+create)

