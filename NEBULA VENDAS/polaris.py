"""Ferramentas da Polaris, limitadas às permissões da sessão atual."""
import json
import re
import secrets
import time
import unicodedata
from datetime import date, timedelta
from html import escape

import audit
import communication
import polaris_model
import polaris_stock as stock
import polaris_guide as guide
import report_builder
import reports
from access import GROUPS, grants

# Campos aceitos pelas operações nativas, sem credenciais nem controles de privilégios.
FIELDS={
    "imagebank_sync":"",
    "order_start":"customer","order_add":"unit","order_remove":"unit","order_cancel":"","order_finish":"due method",
    "payable_create":"creditor description amount parts? due method",
    "receivable_create":"customer description amount parts? due method",
    "payable_pay":"id amount paid method","receivable_receive":"id amount paid method",
    "payable_defer":"id due reason","receivable_defer":"id due reason",
    "payable_cancel":"id","receivable_cancel":"id",
    "cart_start":"customer","cart_add":"unit","cart_remove":"unit","cart_cancel":"","note_sell":"due",
    "supplier":"name", "size":"name", "dest":"name color?", "dest_color":"id color",
    "group":"supplier name","price":"grp code amount barcode?", "customer_create":"name contact?",
    "ref":"code description kind amount","variant":"ref size? color name override?",
    "lot":"supplier","item":"lot variant qty","direct":"variant qty","stock_exit":"id reason",
}
FIELD_LABELS={"creditor":"Credor","parts":"Parcelas","paid":"Data da baixa","method":"Forma de pagamento","customer":"ID do cliente","unit":"ID da peça","due":"Vencimento (AAAA-MM-DD)","name":"Nome","size":"Tamanho","color":"Cor","supplier":"ID do fornecedor","id":"ID do registro",
              "grp":"ID do grupo","code":"Código","amount":"Valor (R$)","barcode":"Código de barras",
              "contact":"Contato","description":"Descrição","kind":"Tipo (UN ou GRD)","ref":"ID da referência",
              "override":"Preço da variação","lot":"ID do lote","variant":"ID do SKU","qty":"Quantidade","reason":"Motivo",
              "start":"Data inicial","end":"Data final","author":"ID do responsável"}
REPORTS={"base":"Lançamento geral","author":"Lançamentos por usuários",**reports.STOCK_MODELS,**reports.sales_reports.MODELS}

def normalized(value):
    return "".join(c for c in unicodedata.normalize("NFKD",value.casefold()) if not unicodedata.combining(c))

def permissions(user):
    allowed=grants(user)
    if "polaris" not in allowed:raise ValueError("Sua conta não tem acesso à Polaris.")
    return allowed|({"dados"} if user["role"]=="admin" else set())

COUNTS={
    "clientes":("clientes","clientes","SELECT count(*) FROM customers"),
    "fornecedores":("fornecedores","fornecedores","SELECT count(*) FROM suppliers"),
    "referencias":("referencias","referências","SELECT count(*) FROM refs"),
    "lotes":("lotes","lotes","SELECT count(*) FROM lots"),
    "usuarios":("usuarios","usuários ativos","SELECT count(*) FROM users u WHERE NOT EXISTS (SELECT 1 FROM removed_users r WHERE r.uid=u.id)"),
    "vendas":("report_sales","vendas concluídas","SELECT count(*) FROM notes_sales"),
    "produtos":("produtos","peças em estoque","SELECT count(*) FROM units u LEFT JOIN lots l ON u.lot=l.id WHERE u.dest=1 AND (l.id IS NULL OR l.phase='Conclusão') AND NOT EXISTS (SELECT 1 FROM stock_exits x WHERE x.unit=u.id)"),
}

def catalog(user,nav):
    allowed=permissions(user)
    tools={"abrir_catalogo":("Abrir catálogo de itens","public","catalogo","")}
    if "siteconfig" in allowed:tools["status_fotos"]=("Consultar andamento da sincronização de fotos","status","siteconfig","")
    for page,(_,label) in nav.items():
        if page in allowed or page=="perfil":tools["abrir_"+page]=(label,"page",page,"")
    for page,(section,actions) in GROUPS.items():
        if page not in allowed:continue
        for action,label in actions.items():
            if action not in allowed:continue
            if action in FIELDS:tools[action]=(label,"action",page,FIELDS[action])
            elif action!="report_run" and not action.startswith("dash_"):
                tools["guiar_"+action]=(label,"page",page,"")
    if "dados" in allowed:
        tools["guiar_exclusao"]=("Excluir dados com confirmação de identidade","page","dados","")
        tools["guiar_contagem"]=("Iniciar contagem de estoque","page","dados","")
    if {"relatorios","report_run"}<=allowed:
        for k,label in REPORTS.items():
            if k in reports.STOCK_MODELS and "report_stock" not in allowed:continue
            if k in reports.sales_reports.MODELS and "report_sales" not in allowed:continue
            tools["relatorio_"+k]=(label,"report","relatorios","start? end?"+(" author" if k=="author" else ""))
    for k,(label,_,_,_) in report_builder.SOURCES.items():
        if report_builder.permitted(k,allowed) and (k not in ("sales","sold","stock") or "relatorios" in allowed):
            tools["consultar_"+k]=("Consultar "+label,"read",k,"busca?")
    for noun,(perm,label,_) in COUNTS.items():
        if perm in allowed and (noun!="vendas" or "relatorios" in allowed):
            tools["contar_"+noun]=("Contar "+label,"count",noun,"")
    if {"usuarios","permissions"}<=allowed:
        tools["ajustar_acesso"]=("Conceder ou retirar permissão de um usuário","access","usuarios","usuario tela permissao mudanca")
    if {"relatorios","report_run","criar_relatorios"}<=allowed:
        for source,(title,_,_,_) in report_builder.SOURCES.items():
            if report_builder.permitted(source,allowed):
                tools["montar_"+source]=(title,"builder",source,"")
    return tools

def lookup(db,user,source,term):
    _,_,fields,sql=report_builder.SOURCES[source]
    keys=[f"c{i}" for i in range(len(fields))]
    args=[user["id"]]*sql.count("?")
    query=f"WITH dados({','.join(keys)}) AS ({sql}) SELECT * FROM dados"
    if term:
        query+=" WHERE "+" OR ".join(f"instr(lower(cast({k} AS text)),lower(?))>0" for k in keys)
        args += [term]*len(keys)
    rows=db.execute(query+" LIMIT 11",args).fetchall()
    from app import br
    lines=[" · ".join(f"{label}: {br(v) if kind=='money' else v}" for (label,kind),v in zip(fields,row) if v is not None) for row in rows[:10]]
    return "\n\n".join(lines)+("\n\nHá mais registros. Refine a busca." if len(rows)>10 else "") if lines else "Nenhum registro encontrado."

def stock_flow(db,chat,message):
    if stock.wants_entry(message):return True
    if not stock.waiting(db,chat):return False
    text=normalized(message).strip()
    return not re.search(stock.QUESTION+r"|\b(abra|gere|cadastre|liste|consulte|mostre|quantos|quais|exclua|venda|lote|carrinho|relatorio)\b",text)

def grounded_help(message,history,allowed):
    """Seleciona uma instrução verificada; a consulta ao manual não oferece ferramentas de escrita."""
    msg=normalized(message)
    topic=guide.topic(msg)
    if not topic and history:
        topic=next((guide.topic(normalized(turn["content"])) for turn in reversed(history)
                    if guide.topic(normalized(turn["content"]))),None)
    stop=set("como onde sobre poderia saber dizer explique funciona sistema nebulavendas qual quais para pelo pela isso essa esse pode quero gostaria tenho fazer voce".split())
    terms={w[:5] for w in re.findall(r"[a-z0-9]+",msg) if len(w)>3 and w not in stop}
    passages=[]
    for page,(_,intro,steps) in guide.LESSONS.items():
        if page not in allowed and page!="perfil":continue
        if topic and page!=topic:continue
        for perm,text in [(page,intro),*steps]:
            if perm not in allowed and perm!="perfil":continue
            words={w[:5] for w in re.findall(r"[a-z0-9]+",normalized(text))}
            weight=len(terms&words)+(2 if page==topic else 0)
            if weight:passages.append((weight,text))
    if topic in ("meusite","vitrine") or guide.storefront_subject(msg):
        passages.append((5,guide.storefront_help(msg,allowed)))
        passages.append((5,guide.CHECKOUT_RULE))
    passages.sort(key=lambda pair:-pair[0])
    if passages:
        excerpts={f"trecho{i}":text for i,(_,text) in enumerate(passages[:7])}
        if msg.endswith("?") and not guide.question(msg):
            key,_,_=polaris_model.plan(message,history,excerpts,context="Escolha o trecho que responde diretamente à pergunta. Se nenhum resolver, escolha conversa.")
            return excerpts.get(key,"Não encontrei essa regra no manual. Sobre qual etapa você precisa de orientação?")
        manual="\n".join(excerpts.values())
        _,_,answer=polaris_model.plan(message,history,{},context=manual,explain=True)
        if answer.strip():return answer.strip()
    return "Posso ajudar com a NebulaVendas. Sobre qual tela ou operação do sistema você quer saber?"

def interpret(user,nav,message,history):
    message=re.sub(r"^(?:(?:oi|ola|olá|bom dia|boa tarde|boa noite)[, !]+)?polaris\b[,!: ]*", "",message.strip(),flags=re.I) or message
    msg=normalized(message).strip()
    allowed=permissions(user)
    access_request=re.match(r"^(conceda|libere|retire|remova|revogue)\s+(?:para |d[eoa] |[aà]o? )?(?:[oa] usuári[oa] )?(.+?)\s+(?:a permissão (?:de )?|(?:o )?acesso [àa] (?:tela de )?)(.+?)[.! ]*$",message,re.I)
    if access_request:
        if not {"usuarios","permissions"}<=allowed:
            return "conversa",{},"Sua conta precisa da permissão Alterar permissões na tela Usuários."
        verb,name,requested=access_request.groups()
        change="conceder" if verb.lower() in ("conceda","libere") else "retirar"
        for screen,(title,actions) in GROUPS.items():
            choices={normalized(v):v for v in actions.values()}
            choices.update({normalized(title):"Visualizar tela",screen:"Visualizar tela"})
            if normalized(requested) in choices:
                return "ajustar_acesso",{"usuario":name.strip(),"tela":screen,"permissao":choices[normalized(requested)],"mudanca":change},""
    if re.search(r"\b(novidades|o que (?:temos|tem|ha) de novo|o que (?:mudou|foi atualizado)|ultimas atualizacoes)\b",msg) and not re.search(r"\b(vendas|pedidos|clientes|registros) de hoje\b",msg):
        updates=["O catálogo de itens reúne fotos, cores e tamanhos por referência e acompanha o tema do sistema. Você pode abri-lo pelo login."]
        for page,text in [
            ("siteconfig","O banco de imagens busca em subpastas e reconhece códigos no nome da foto ou da pasta. Você pode me perguntar como está a sincronização."),
            ("produtos","Em Produtos, você pode ver a foto da peça e filtrar por fornecedor e código de valor."),
            ("dados","Em Excluir dados, você pode revisar as categorias antes da confirmação final."),
            ("meusite","Na vitrine, Ver detalhes permite escolher uma variação e adicioná-la à sacola."),
            ("criar_relatorios","No Criador de relatórios, você escolhe fontes, colunas e filtros. O histórico pessoal guarda os resultados por sete dias.")]:
            if page in allowed:updates.append(text)
        return "conversa",{},"Entre as novidades da NebulaVendas:\n"+"\n".join("• "+text for text in updates)
    custom=re.search(r"\b(relatorio|relatorios)\b",msg) and re.search(r"personalizad|do zero|sob medida|com (?:as )?colunas|agrupad[oa] por",msg)
    if custom and not guide.question(msg.replace("do zero","")):
        available={k:v[0] for k,v in catalog(user,nav).items() if v[1]=="builder"}
        if not available:return "conversa",{},"Para gerar um relatório personalizado, sua conta precisa do Criador, de Gerar relatórios e de acesso à fonte."
        source_text=re.split(r"\bcom (?:as )?colunas\b",msg,maxsplit=1)[0]
        source_name=re.split(r"\bagrupad[oa] por\b",source_text,maxsplit=1)[0].strip(" .,")
        exact_sources={normalized(v):k for k,v in available.items()}
        exact_sources.update({normalized(v).split(" e ")[0]:k for k,v in available.items() if " e " in v})
        key=next((k for title,k in exact_sources.items() if source_name.endswith(" de "+title)),None)
        reply=""
        if not key:
            key,_,reply=polaris_model.plan(message,history,available,context="Escolha a fonte do relatório solicitado. Se não houver assunto ou fonte compatível, pergunte qual conjunto de dados a pessoa quer analisar.")
        if key not in available:return "conversa",{},reply or "Que dados você quer analisar nesse relatório?"
        source=key.removeprefix("montar_")
        fields=report_builder.SOURCES[source][2]
        columns=re.search(r"\bcom (?:as )?colunas\s+(.+?)[.!? ]*$",msg)
        known={normalized(name):f"c{i}" for i,(name,_) in enumerate(fields)}
        names=re.split(r"\s*,\s*|\s+e\s+",columns[1]) if columns else []
        aggregate=re.search(r"\bagrupad[oa] por (.+?)\s+com (?:a |o )?(media|soma|minimo|maximo) (?:d[aeo] )?(.+?)[.!? ]*$",msg)
        if aggregate and aggregate[1] in known and aggregate[3] in known and not re.search(r"filtr|somente|apenas|grafico|dashboard|\b(onde|entre|mes|ano|hoje|ordenad[oa])\b",msg[:aggregate.start()]):
            calc={"media":"avg","soma":"sum","minimo":"min","maximo":"max"}[aggregate[2]]
            cfg={"source":source,"columns":[known[aggregate[1]]],"name":available[key],
                 "grouped":True,"metric":known[aggregate[3]],"calc":calc}
        elif names and all(name in known for name in names) and not re.search(r"\b(filtr\w*|somente|apenas|grafico\w*|dashboard|agrupar|agrupado|ordenar|onde|maior|menor|mes|ano|hoje|entre|total|soma|media)\b",source_text):
            cfg={"source":source,"columns":[known[name] for name in names],"name":available[key]}
        else:
            cfg=polaris_model.report_config(message,history,source,fields,"report_charts" in allowed)
        return key,{"builder":json.dumps(cfg,ensure_ascii=False)},""

    photos=re.search(r"\b(fotos?|imagens|imagem|sincronizacao)\b",msg)
    if photos and re.search(r"\b(andamento|status|progresso|quantos faltam|ja terminou|resultado da sincronizacao)\b",msg):
        if "siteconfig" not in allowed:return "conversa",{},"Sua conta precisa de acesso ao Banco de imagens para consultar a sincronização."
        return "status_fotos",{},""
    if photos and re.match(r"^(?:por favor[, ]+)?(?:sincronize|sincronizar|inicie a sincronizacao|atualize as fotos)(?:\s|$)",msg):
        if not {"siteconfig","imagebank_sync"}<=allowed:return "conversa",{},"Sua conta precisa da permissão Sincronizar banco de imagens."
        return "imagebank_sync",{},""
    if re.search(r"\bcatalogo(?: de (?:itens|produtos))?\b",msg) and not re.search(r"publicar|cadast|exclu|alterar|importar|relatorio",msg):
        if "tema" in msg or "cor de destaque" in msg:
            return "conversa",{},"O catálogo acompanha o tema do sistema neste navegador. Use Personalizar tema na barra superior. Um catálogo aberto em outra aba acompanha a mudança."
        if guide.question(msg) or re.search(r"\b(abri?r?|abra|acesse|mostre|ver|link|visualizar)\b",msg):
            return "abrir_catalogo",{},""
    if re.search(r"inatividade|timeout|timing out|sessao (?:expirou|encerrada)",msg):
        return "conversa",{},"Após dez minutos sem interação, o sistema encerra a sessão. Entre novamente pela tela de login. Atualizações automáticas do chat não renovam esse prazo."
    if re.search(r"\b(diferenca|diferencas|relacao entre|se relaciona|compare|comparacao entre)\b",msg):
        topics=[page for page,(aliases,_,_) in guide.LESSONS.items()
                if any(re.search(r"\b"+re.escape(guide.norm(alias))+r"\b",msg) for alias in aliases.split("|"))]
        if topics:
            if any(page not in allowed and page!="perfil" for page in topics):
                return "conversa",{},"Uma das telas mencionadas está fora dos acessos da sua conta. Sobre qual das suas telas você quer orientação?"
            manual="\n\n".join(guide.lesson(page,allowed,nav) for page in topics)
            try:
                _,_,explanation=polaris_model.plan(message,history,{},context=manual,explain=True)
            except ValueError:
                explanation=""
            fallback="\n\n".join(guide.LESSONS[page][1] for page in topics)
            return "conversa",{},explanation.strip() or fallback
    instruction=guide.answer(msg,history,allowed,nav)
    if instruction:
        if guide.topic(msg)=="relatorios" and "relatorios" in allowed and re.search(r"quais|disponiveis|tipos",msg):
            models=[v[0] for v in catalog(user,nav).values() if v[1]=="report"]
            if models:instruction+="\n\nRelatórios disponíveis: "+", ".join(models)+"."
        return "conversa",{},instruction
    tools=catalog(user,nav)
    if re.fullmatch(r"(?:(?:por favor[, ]+)?(?:crie|cadastre|criar|cadastrar)|quero (?:criar|cadastrar)) (?:um |uma )?(?:novo |nova )?(?:usuario|conta)[.! ]*",msg):
        if "guiar_user" in tools:return "guiar_user",{},""
        return "conversa",{},"Para criar uma conta, peça a quem administra os acessos a permissão Criar usuário."
    count=re.fullmatch(r"quant[oa]s (clientes|fornecedores|referencias|lotes|usuarios|vendas|produtos|pecas)(?: (?:temos|tenho|existem|ha|cadastrad[oa]s|disponiveis|ativos|no sistema|em estoque|hoje|ao todo|no total|registrad[oa]s))*[?.! ]*",msg)
    if count:
        key="contar_"+("produtos" if count[1]=="pecas" else count[1])
        if key in tools:return key,{},""
        return "conversa",{},"Sua conta não tem acesso a essa consulta."
    for key,(label,kind,page,_) in tools.items():
        if kind in ("page","action") and msg.strip(" .!?")==normalized(label):
            return key,{},""
    for page,(_,label) in nav.items():
        if msg.strip(" .!?") in ("abra "+normalized(label),"abrir "+normalized(label)):
            if "abrir_"+page in tools:return "abrir_"+page,{},""
            return "conversa",{},"Essa tela não está liberada para sua conta."
    if msg.strip(" ?!.") in ("ajuda","o que voce pode fazer","o que posso pedir"):
        return "conversa",{},"Posso consultar seus dados, preparar operações e abrir as telas liberadas para você. Exemplos disponíveis: "+", ".join(v[0] for k,v in tools.items() if v[1] in ("action","report","read"))[:550]+"."
    if "relatorio" in msg and "relatorios" not in permissions(user) and "criar_relatorios" not in permissions(user):
        return "conversa",{},"Sua conta não tem acesso ao módulo de relatórios."
    # Pedidos explícitos dispensam inferência e conservam a grafia dos nomes.
    match=re.fullmatch(r"(?:cadastre|cadastrar|crie|criar|adicione)\s+(?:(?:um|uma|o|a)\s+)?(fornecedor|cliente|tamanho|destino)\s+(.+)",message.strip(),re.I)
    if match and not re.search(r"\b(com|contato|telefone|email|depois|também)\b",match[2],re.I):
        action={"fornecedor":"supplier","cliente":"customer_create","tamanho":"size","destino":"dest"}[match[1].lower()]
        if action not in tools:return "conversa",{},"Sua conta não tem permissão para esse cadastro."
        return action,{"name":match[2].strip(' ."“”')}, ""
    listing=re.fullmatch(r"(?:mostre|liste|listar|ver|consulte|quais sao)\s+(?:(?:todos|todas|os|as|meus|minhas)\s+)*(clientes|fornecedores|produtos|lotes|referencias|usuarios|destinos|tamanhos)(?:\s+cadastrad[oa]s)?[.!?]?",msg.strip())
    if listing:
        source={"clientes":"customers","fornecedores":"vendors","produtos":"stock","lotes":"lots",
                "referencias":"catalog","usuarios":"users","destinos":"destinations","tamanhos":"sizes"}[listing[1]]
        if source=="stock" and "produtos" in permissions(user) and "consultar_stock" not in tools:
            return "abrir_produtos",{},""
        key="consultar_"+source
        if key in tools:return key,{},""
        return "conversa",{},"Sua conta não tem acesso a essa consulta."
    if re.search(r"\b(quem (e voce|voce e)|seu nome|se chama)\b",msg):
        return "conversa",{},"Sou a Polaris, assistente da NebulaVendas. Posso consultar informações e preparar operações usando as permissões da sua conta."
    ignore={"como","qual","quais","para","pelos","pelo","essa","esse","voce","favor","pode","tenho","preciso","quero","uma","umas","meus","meu","minha","minhas","todos","todas","saber"}
    words={w.rstrip("s") for w in re.findall(r"\w+",msg) if len(w)>2 and w not in ignore}
    if not words and history:
        words.update(re.findall(r"\w+",normalized(history[-1]["content"])))
    if "relatorio" in words:
        if any(w.startswith("vend") or w=="faturamento" for w in words):
            mid="sales_products" if words & {"produto","item","iten","fornecedor","fornecedore","recorrencia"} else "sales_revenue"
        elif "estoque" in words:
            mid="valuation" if words & {"valor","valore","financeiro"} else "movements" if "movimentada" in words else "stock"
        elif "lancamento" in words:mid="author" if "usuario" in words else "base"
        else:mid=None
        if mid:
            key="relatorio_"+mid
            if key not in tools:return "conversa",{},"Esse relatório não está liberado para sua conta."
            # Um pedido com filtros segue para o modelo extrair os campos.
            if mid!="author" and not re.search(r"\d|hoje|ontem|mes|semana|periodo|desde|entre|por cliente|fornecedor chamado",msg):
                return key,{},""
            if mid in ("base","sales_revenue","sales_products","valuation") and not re.search(r"fornecedor|referencia|codigo|cliente|usuario",msg):
                today=date.today()
                start=None
                day=re.search(r"(?:do|desde o|a partir do) dia (\d{1,2}) (?:ate|a) hoje",msg)
                if day:
                    if not 1<=int(day[1])<=today.day:return "conversa",{},"Qual é a data inicial completa desse período?"
                    start=today.replace(day=int(day[1]))
                elif re.search(r"(?:deste|desse|este|esse|neste) mes",msg) and not re.search(r"\d",msg):
                    start=today.replace(day=1)
                elif re.search(r"(?:de|para) hoje[.!? ]*$",msg):start=today
                elif re.search(r"ultimos (\d{1,3}) dias",msg):
                    days=int(re.search(r"ultimos (\d{1,3}) dias",msg)[1])
                    if days:start=today-timedelta(days=days-1)
                if start:return key,{"start":start.isoformat(),"end":today.isoformat()},""
            label,_,_,fields=tools[key]
            return polaris_model.plan(message,history,{key:label+" ["+fields+"]"})
    def score(pair):
        key,(label,kind,page,_) = pair
        tokens=set(re.findall(r"\w+",normalized(label+" "+page)))
        relevance=sum(len(w) for w in words if len(w)>2 and any(t.startswith(w) for t in tokens))
        if not relevance:return 0
        if kind=="read" and re.search(r"\b(mostre|liste|listar|consulte|consultar|buscar|busque|quais)\b",msg):relevance+=8
        if kind=="page" and re.search(r"\b(abra|abrir|acesse|navegar)\b",msg):relevance+=8
        if kind=="action" and re.search(r"\b(cadastre|cadastrar|crie|registre|adicione)\b",msg):relevance+=8
        return relevance
    ranked=sorted(((k,v) for k,v in tools.items() if v[1]!="builder"),key=score,reverse=True)
    shortlist=[pair for pair in ranked if score(pair)>0][:10]
    commands={k:label+(" ["+fields+"]" if fields else "") for k,(label,_,_,fields) in shortlist}
    context="Módulos existentes: "+", ".join(label for _,label,_ in guide.MODULES)+". Menu autorizado: "+"; ".join(guide.menu(allowed,nav))
    relevant=guide.topic(msg)
    if relevant in allowed or relevant=="perfil":context+=". "+guide.lesson(relevant,allowed,nav)
    if guide.question(msg) or msg.endswith("?") or re.match(r"^e (depois|agora|se|nesse caso|nessa etapa)\b",msg):
        return "conversa",{},grounded_help(message,history,allowed)
    return polaris_model.plan(message,history,commands,context=context)

def respond(db,user,nav,choice):
    tools=catalog(user,nav)
    key,args,answer=choice
    db.execute("DELETE FROM polaris_proposals WHERE session=? OR expires<=?",(user["token"],int(time.time())))
    if key=="conversa":return {"text":answer or "Como posso ajudar?"}
    if key not in tools:raise ValueError("Essa operação não está disponível para sua conta.")
    label,kind,page,fields=tools[key]
    if kind=="public":
        return {"text":"O Catálogo de itens fica ao lado de Visitar Site no Ecommerce e no login. Cada referência reúne fotos, códigos de cor e tamanhos, inclusive quando está fora da vitrine.","url":"/catalogo","link":"Ver catálogo de itens"}
    if kind=="status":
        import imagebank
        info=imagebank.progress(db)
        text=info["status"] or "Nenhuma sincronização registrada."
        if info["phase"]=="match":text+=f" Conferidos {info['done']} de {info['total']} nomes."
        return {"text":text,"url":"/siteconfig?banco=aberto","link":"Banco de imagens"}
    if kind=="builder":
        cfg,opts=report_builder.prepare(args.get("builder",""),permissions(user),user["id"])
        if cfg["source"]!=page:raise ValueError("A fonte mudou. Solicite novamente o relatório.")
        columns=", ".join(opts["fields"][col][0] for col in opts["cols"])
        rules="; ".join(f"{k}: {v}" for k,v in opts["labels"].items()) or "Sem filtros"
        charts=", ".join(opts["fields"][k][0] for k in opts["charts"]) or "Nenhum"
        dimension="Agrupar por" if cfg.get("grouped") else "Colunas"
        text=f"Gerar {opts['title']}?\nFonte: {label}\n{dimension}: {columns}\n{rules}\nGráficos: {charts}\nIndicador: {opts['summary'][1]}"
        token=secrets.token_urlsafe(24)
        db.execute("INSERT INTO polaris_proposals VALUES(?,?,?,?,?)",(token,user["token"],key,json.dumps(args),int(time.time())+600))
        return {"text":text,"proposal":token}
    if kind=="page":
        if key=="guiar_exclusao":
            return {"text":"Vou abrir a exclusão de dados. Confirme sua identidade no formulário, revise as categorias e confira o aviso antes da confirmação final.","url":"/dados?excluir=etapas","link":"Revisar exclusão de dados"}
        if key=="guiar_imagebank_config":
            return {"text":"Informe o caminho da pasta no Banco de imagens. Se precisar de credenciais de rede, digite-as nos campos próprios.","url":"/siteconfig?banco=aberto","link":"Configurar banco de imagens"}
        if key=="guiar_user":
            return {"text":"Abra Novo usuário abaixo. Preencha o nome de acesso e a senha inicial no formulário, escolha as permissões e clique em Criar usuário.","url":"/usuarios?usuario=novo","link":"Novo usuário"}
        return {"text":f"Abra {nav[page][1]} para continuar com {label.lower()}.","url":"/"+page,"link":nav[page][1]}
    if kind=="count":
        _,noun,sql=COUNTS[page]
        audit.record(db,user["name"],"Consulta pela Polaris",label)
        return {"text":f"Total de {noun}: {db.execute(sql).fetchone()[0]}."}
    if kind=="read":
        audit.record(db,user["name"],"Consulta pela Polaris",label)
        return {"text":lookup(db,user,page,str(args.get("busca",""))[:250])}
    clean={}
    for spec in fields.split():
        name=spec.rstrip("?")
        value=str(args.get(name,"")).strip()
        if not value and not spec.endswith("?"):
            return {"text":f"Para {label.lower()}, informe {FIELD_LABELS.get(name,name).lower()}."}
        if len(value)>250:raise ValueError("Um dos valores informados é muito longo.")
        if value:clean[name]=value
    if key=="direct":
        row=db.execute("SELECT v.id,r.code,r.description,v.color,v.name,v.size FROM variants v JOIN refs r ON r.id=v.ref WHERE v.id=?",(clean["variant"],)).fetchone()
        if not row:return {"text":"Essa variação não está cadastrada. Qual é a referência da peça?"}
    context_summary=""
    if kind=="access":
        allowed=permissions(user)
        target=db.execute("SELECT * FROM users WHERE name=? AND id NOT IN (SELECT uid FROM removed_users)",(clean["usuario"],)).fetchone()
        if not target or target["role"]=="admin" or not grants(target)<=allowed:
            return {"text":"Conta indisponível para alteração com suas permissões."}
        pages=[k for k,(title,_) in GROUPS.items() if normalized(clean["tela"]) in (k,normalized(title))]
        if len(pages)!=1 or pages[0] not in allowed:return {"text":"Qual é o nome da tela que você quer alterar?"}
        screen=pages[0]
        choices={"Visualizar tela":screen,**{v:k for k,v in GROUPS[screen][1].items() if k in allowed}}
        perm=next((k for text,k in choices.items() if normalized(clean["permissao"]) in (normalized(text),k)),None)
        change=normalized(clean["mudanca"])
        if not perm or change not in ("conceder","retirar"):
            return {"text":"Informe se quer conceder ou retirar e escolha uma marcação: "+", ".join(choices)}
        before=grants(target)
        after=set(before)
        if change=="conceder":after.update((perm,screen))
        else:
            after.discard(perm)
            if perm==screen:after.difference_update(GROUPS[screen][1])
        if before==after:return {"text":"A conta já tem essa configuração."}
        names={screen:"Visualizar tela",**GROUPS[screen][1]}
        context_summary=f"Usuário: {target['name']} · Tela: {GROUPS[screen][0]}\n{change.capitalize()}: "+", ".join(names[k] for k in sorted(before^after))
        clean={"uid":target["id"],"before":sorted(before),"after":sorted(after)}

    if key.endswith("_create") and key in ("receivable_create","payable_create"):
        clean["token"]=secrets.token_hex(16)
    elif key.startswith(("receivable_","payable_")):
        ledger=key.split("_")[0]
        party="debtor" if ledger=="receivable" else "creditor"
        part=db.execute(f"""SELECT p.due,b.{party},b.description,p.amount-coalesce(
            (SELECT sum(amount) FROM {ledger}_payments WHERE part=p.id),0) AS balance
            FROM {ledger}_parts p JOIN {ledger}_bills b ON b.id=p.bill WHERE p.id=? AND NOT p.canceled""",(clean["id"],)).fetchone()
        if not part:return {"text":"Essa parcela não está disponível. Confira o número na tela financeira."}
        clean.update(balance=str(part["balance"]),previous=part["due"])
        if key.endswith("_cancel"):clean["confirm"]="sim"
        context_summary=f"{part[party]} · {part['description']} · Saldo {reports.currency(part['balance'])}"
    if key=="imagebank_sync":
        if not db.execute("SELECT folder FROM imagebank_config WHERE id=1").fetchone()[0]:
            return {"text":"Configure a pasta no Banco de imagens antes de sincronizar.","url":"/siteconfig?banco=aberto","link":"Banco de imagens"}
        context_summary="Buscar fotos na pasta configurada e incluir os itens importados por planilha."
    cart_summary=""
    if key in ("cart_add","cart_remove","cart_cancel","note_sell","order_add","order_remove","order_cancel","order_finish"):
        from sales import get_cart,cart_items
        cart=get_cart(db,user["id"])
        if not cart:return {"text":"Selecione primeiro o cliente para abrir o carrinho.","url":"/pedidos" if page=="pedidos" else "/loja?modo=promissoria","link":"Escolher cliente"}
        clean["revision"]=cart["revision"]
        items=cart_items(db,user["id"])
        from reports import currency
        cart_summary=f"Cliente: {cart['name']} · {len(items)} peça(s) · {currency(sum(r['amount'] for r in items))}"
        if key in ("note_sell","order_finish"):clean["pieces"]=str(len(items))
    token=secrets.token_urlsafe(24)
    db.execute("INSERT INTO polaris_proposals VALUES(?,?,?,?,?)",(token,user["token"],key,json.dumps(clean),int(time.time())+600))
    summary="\n".join(f"{FIELD_LABELS.get(k,k)}: {v}" for k,v in clean.items() if k not in ("revision","pieces","token","previous","balance","confirm"))
    if key=="direct":summary=f"{stock.line(row)}\nQuantidade: {clean['qty']} unidade(s)"
    if kind=="access":summary=context_summary
    elif context_summary:summary=context_summary+"\n"+summary
    if cart_summary:summary=cart_summary+"\n"+summary
    return {"text":f"Confirmar {label.lower()}?"+("\n"+summary if summary else ""),"proposal":token}

def confirm(db,user,nav,token,execute):
    tools=catalog(user,nav)
    row=db.execute("SELECT tool,args FROM polaris_proposals WHERE session=? AND token=? AND expires>?",(user["token"],token,int(time.time()))).fetchone()
    if not row or row[0] not in tools:raise ValueError("A proposta expirou ou a permissão mudou. Faça o pedido novamente.")
    key,raw=row
    label,kind,page,_=tools[key]
    args=json.loads(raw)
    if kind=="report":
        args["model"]=key.removeprefix("relatorio_")
        if "report_charts" in permissions(user):args["chart"]="on"
        action="report_run"
    elif kind=="builder":
        cfg,_=report_builder.prepare(args["builder"],permissions(user),user["id"])
        if cfg["source"]!=page:raise ValueError("Fonte indisponível.")
        action="report_run"
    elif kind=="access":
        target=db.execute("SELECT * FROM users WHERE id=? AND id NOT IN (SELECT uid FROM removed_users)",(args["uid"],)).fetchone()
        if not target or sorted(grants(target))!=args["before"]:raise ValueError("Os acessos dessa conta mudaram. Revise o pedido novamente.")
        action="permissions"
        args={"uid":str(target["id"]),**{"perm_"+k:"on" for k in args["after"]}}
    else:action=key
    url=execute(db,user,action,args)
    db.execute("DELETE FROM polaris_proposals WHERE token=?",(token,))
    audit.record(db,user["name"],"Confirmou operação pela Polaris",label)
    communication.event(db,user,action,args)
    return {"text":f"Concluído: {label}.","url":url or "/"+page,"link":"Ver resultado"}

def chat_access(db,uid,cid,active=False):
    row=db.execute("SELECT archived FROM polaris_chats WHERE id=? AND owner=?",(cid,uid)).fetchone()
    if row is None or active and row[0] is not None:raise ValueError("Conversa indisponível. Abra o chat atual novamente.")
    return row[0]

def conversation(db,user,mode,cid):
    uid=user["id"]
    if mode=="archives":
        rows=db.execute("""SELECT c.id,strftime('%d/%m/%Y %H:%M',c.archived,'localtime') AS moment,
              (SELECT substr(content,1,70) FROM polaris_turns WHERE chat=c.id AND role='user' ORDER BY id LIMIT 1) AS title
              FROM polaris_chats c WHERE owner=? AND archived IS NOT NULL ORDER BY archived DESC,c.id DESC""",(uid,))
        return {"archives":[dict(r) for r in rows]}
    if mode!="current":
        archived=chat_access(db,uid,cid,mode=="archive")
        if mode=="read" and archived is None:raise ValueError("Escolha uma conversa arquivada.")
        if mode in ("archive","delete"):
            if archived is None:
                db.execute("DELETE FROM polaris_proposals WHERE session IN (SELECT token FROM sessions WHERE uid=?)",(uid,))
            if mode=="delete":
                db.execute("DELETE FROM polaris_chats WHERE id=?",(cid,))
            else:
                db.execute("UPDATE polaris_chats SET archived=CURRENT_TIMESTAMP WHERE id=?",(cid,))
    if mode!="read":
        db.execute("INSERT OR IGNORE INTO polaris_chats(owner) VALUES(?)",(uid,))
        cid=db.execute("SELECT id FROM polaris_chats WHERE owner=? AND archived IS NULL",(uid,)).fetchone()[0]
    turns=db.execute("SELECT role,content,url,link FROM polaris_turns WHERE chat=? ORDER BY id",(cid,))
    return {"chat":int(cid),"archived":mode=="read","turns":[dict(r) for r in turns]}

def toolbar(csrf,uid=0):
    return f"""<button type="button" id="polaris-open" aria-haspopup="dialog"><span aria-hidden="true">✧</span> Polaris</button>
    <dialog id="polaris" data-uid="{int(uid)}" data-skin="globe" data-csrf="{escape(csrf,quote=True)}" aria-labelledby="polaris-heading">
    <header><h2 id="polaris-heading">Polaris</h2><nav aria-label="Opções da conversa">
    <button type="button" data-chat="archive">Arquivar chat</button><button type="button" data-chat="archives">Arquivados</button>
    <button type="button" data-chat="delete">Excluir</button><button type="button" data-chat="skins">Skins</button>
    <button type="button" data-chat="current" hidden>Chat atual</button></nav><button type="button" data-close-polaris>Fechar</button></header>
    <section class="polaris-picker" hidden></section>
    <div class="polaris-space" aria-hidden="true"><canvas></canvas></div><p class="polaris-status" role="status">Pronta para conversar</p>
    <div class="polaris-feed" role="log" aria-label="Conversa com a Polaris"></div>
    <form class="polaris-compose"><label for="polaris-message">Mensagem para Polaris</label>
    <textarea id="polaris-message" lang="pt-BR" spellcheck="false" rows="2" maxlength="2000" required placeholder="O que você quer fazer na NebulaVendas?"></textarea>
    <button>Enviar</button></form></dialog>"""
