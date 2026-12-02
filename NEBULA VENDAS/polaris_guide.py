"""Mapa compartilhado com a navegação e instruções dos fluxos da NebulaVendas."""
import re
import unicodedata

from access import GROUPS

MODULES=(
    ("estoque","Estoque",("fornecedores","referencias","lotes","produtos","auxiliares")),
    ("vendas","Vendas",("loja","pedidos","clientes")),
    ("ecommerce","Ecommerce",("vitrine","meusite")),
    ("financeiro","Financeiro",("pagar","receber")),
    ("relatorios","Relatórios",("relatorios","criar_relatorios")),
    ("administracao","Administração",("usuarios","logs","dados","siteconfig")),
)

# Uma lição por tela. As etapas operacionais seguem a permissão da ação.
LESSONS={
    "inicio":("Dashboard|indicadores|tela inicial|inicio", "A tela Início é o dashboard. Os cartões mostram os indicadores liberados para sua conta. Nos gráficos que têm períodos, escolha 7D, 30D, Trimestre ou Ano.", [
        ("panels","Abra Personalizar dashboard, marque os indicadores desejados e salve as preferências.")]),
    "auxiliares":("auxiliares|grades|tamanhos|destinos", "Em Estoque → Auxiliares ficam os tamanhos e os destinos usados na separação.",[
        ("size","Cadastre cada tamanho da grade. Ele passa a ser uma opção ao cadastrar as variações."),
        ("dest","Cadastre o nome e a cor de cada destino. Na revisão, a cor ajuda a distinguir as peças destinadas ao estoque, à doação ou ao descarte.")]),
    "fornecedores":("fornecedor|fornecedores|grupos de valor|codigo de barras", "Abra Estoque → Fornecedores e clique no nome para consultar os grupos e códigos de valor.",[
        ("supplier","Em Novo fornecedor, digite o nome e cadastre."),
        ("group","Abra o fornecedor e crie um grupo para organizar os códigos."),
        ("price","Dentro do grupo, adicione o código de valor e o preço. Esse código será aplicado à peça na precificação."),
        ("barcode_edit","Na linha do código de valor, abra Alterar código para informar o novo código de barras."),
        ("barcode_history","Consulte Histórico na mesma linha para ver os códigos anteriores.")]),
    "referencias":("banco de referencias|referencia|referencias|sku|variacoes", "Em Estoque → Banco de referências, abra uma referência para consultar suas cores, tamanhos e fotos.",[
        ("ref","Cadastre o código, a descrição, o tipo de tamanho e o preço geral."),
        ("variant","Dentro da referência, adicione a cor e, para referências de grade, selecione um tamanho cadastrado. O SKU pode ter preço e foto próprios. Fotos adicionadas manualmente têm prioridade sobre o banco de imagens."),
        ("import","Para cadastrar em lote, use o modelo CSV da tela. As fotos dos novos itens importados aguardam uma sincronização manual em Administração → Configurações → Banco de imagens.")]),
    "lotes":("lote|lotes|lancamento|lancamentos|conferencia|separacao|precificacao|revisao", "Entre em Estoque → Lançamentos → Lançamentos para abrir ou acompanhar um lote. A barra de progresso indica em qual etapa ele está.",[
        ("lot","Selecione o fornecedor e crie o lote."),
        ("item","Pesquise a referência, selecione a variação e informe a quantidade. Expanda Peças incluídas para conferir cada unidade."),
        ("advance","Clique em Avançar, escolha para quem encaminhar e confirme sua senha."),
        ("accept","Na conferência, compare as quantidades com as peças físicas."),
        ("assign","Expanda cada referência e indique o destino individual de cada peça."),
        ("finish","Na precificação, aplique o código de valor às peças destinadas ao estoque. Conclua a conferência com sua senha para enviar à revisão."),
        ("lotes","Na revisão, compare a lista com o documento de origem. Quem abriu o lote, o super admin ou quem tem a permissão de aprovação pode autorizar a entrada com senha."),
        ("inventory_entry","Para contagem física, escolha Contagem de estoque na entrada de Lançamentos; registre manualmente ou leia o código de barras.")]),
    "produtos":("produto|produtos|saldo|pecas em estoque", "Em Estoque → Produtos, use a busca por referência, descrição ou cor. Combine fornecedor e código de valor para localizar peças. A miniatura mostra a foto cadastrada. Abra o produto para consultar a foto da variação, a origem, o saldo e os códigos de valor.",[
        ("direct","Em Entrada direta, selecione a variação e a quantidade para registrar as peças."),
        ("stock_exit","Para retirar uma unidade disponível, abra seus detalhes, escolha a peça e informe o motivo da saída.")]),
    "clientes":("cliente|clientes|historico de compras", "Abra Vendas → Clientes. Use a busca para encontrar o cadastro e clique no nome para ver os detalhes.",[
        ("customer_create","Em Novo cliente, informe o nome e, se disponível, telefone ou e-mail. Salve o cadastro antes de iniciar a venda."),
        ("customer_history","Abra o histórico do cliente para consultar as promissórias e as peças de cada compra.")]),
    "pedidos":("pedido|pedidos","Em Vendas → Pedidos, escolha o cliente que solicitou a compra.",[
        ("order_add","Escolha as variações na vitrine e adicione as peças ao pedido para reservá-las."),
        ("order_finish","Confira o carrinho, a forma de pagamento e o vencimento. Confirme o pedido para registrar a saída.")]),
    "vitrine":("vitrine|ecommerce|campanhas","Em Ecommerce → Meu painel de controle, publique referências, defina descontos e programe campanhas.",[("web_product","Abra Produtos da vitrine, escolha a referência e confira as cores, os tamanhos e os preços antes de publicar."),("web_campaign","Configure o período da campanha, o desconto e a categoria de produtos.") ]),
    "siteconfig":("banco de imagens|pasta de fotos|sincronizacao de fotos|fotos dos produtos|subpastas|configuracoes administrativas","Entre em Administração → Configurações → Banco de imagens. A foto geral usa o código da referência e a foto da cor usa referência e código da cor.",[("imagebank_config","Informe a pasta no servidor ou um caminho de rede. O caminho pode ser local ou de rede. Informe a credencial no próprio formulário. A busca percorre subpastas e reconhece referência e cor no nome (3749-CB42.jpg) ou nas pastas (3749/CB42/frente.jpg). A foto geral pode ser 3749/principal.jpg. Um cadastro individual entra na fila automaticamente."),("imagebank_sync","Clique em Sincronizar agora para incluir também os itens importados por planilha. A barra mostra a leitura e a conferência. Nomes ambíguos ficam pendentes; o resultado também informa arquivos sem correspondência e caminhos sem leitura.")]),
    "meusite":("meu site|site oficial","Em Ecommerce → Meu Site, configure a identidade, o atendimento e as condições da loja. Visitar Site abre a vitrine. No produto, Ver detalhes mostra as variações. O botão Adicionar à sacola usa a cor, o tamanho e o preço daquela opção.",[("web_settings","Em Personalização do site, escolha o tema, a cor, a tipografia e os cartões. Confira a prévia e clique em Aplicar aparência ao site.") ]),
    "receber":("contas a receber|recebimentos|receber de cliente","Em Financeiro → Contas a receber, procure o cliente, a descrição ou a origem da cobrança. Abra a parcela para conferir o saldo e o histórico.",[
        ("receivable_create","Pedidos e promissórias novos geram uma cobrança no vencimento combinado. Para outros valores, use Nova conta e escolha o cliente, valor e número de parcelas."),
        ("receivable_receive","Informe o valor efetivamente recebido, a data e a forma de recebimento. Uma baixa parcial mantém a diferença em aberto."),
        ("receivable_defer","Use Renegociar vencimento na parcela em aberto e informe o motivo."),
        ("receivable_cancel","É possível cancelar uma parcela que ainda não recebeu nenhuma baixa.")]),
    "pagar":("contas a pagar|financeiro|pagamento de despesa","Em Financeiro → Contas a pagar, consulte os vencimentos e filtre as contas por credor ou situação.",[
        ("payable_create","Em Nova conta, informe o credor, a descrição, o valor total, a forma prevista e o primeiro vencimento. Escolha o número de parcelas mensais."),
        ("payable_pay","Abra a parcela e registre o valor pago, a data e a forma de pagamento. Um pagamento parcial mantém o saldo em aberto.")]),
    "loja":("loja|promissoria|carrinho|vender|venda", "Em Vendas → Loja, escolha Venda por promissória. Clique em Ver opções para comparar fotos, tamanhos, cores e preços.",[
        ("cart_start","Selecione o cliente em cujo nome vai montar o carrinho."),
        ("cart_add","Adicione a peça na variação desejada. A unidade fica reservada para o seu carrinho."),
        ("cart_remove","Para liberar uma peça reservada, remova-a do carrinho."),
        ("note_sell","Confira cliente, peças e total. Informe o vencimento e finalize a venda para registrar a promissória e a saída do estoque.")]),
    "relatorios":("gerar relatorios|relatorio|relatorios|exportar|pdf|excel", "Em Relatórios → Gerar relatórios, expanda a categoria desejada e clique no tipo de relatório para abrir seus filtros.",[
        ("report_run","Defina o período e os demais filtros e clique em Gerar e visualizar. Na prévia, use as abas para consultar a capa e os detalhes."),
        ("report_charts","Marque Incluir dashboard para obter os gráficos do conjunto filtrado."),
        ("report_pdf","Clique em Baixar PDF para a versão de apresentação."),
        ("report_xlsx","Clique em Baixar XLSX para analisar os dados no Excel.")]),
    "criar_relatorios":("criar relatorios|criador|personalizado|montar um relatorio|montar relatorio", "Em Relatórios → Criar relatórios, escolha a fonte dos dados. Por exemplo, Vendas por promissória representa uma linha por venda; Itens vendidos e origens representa uma linha por peça.",[
        ("criar_relatorios","Marque as colunas, adicione filtros e escolha Todos ou Pelo menos um. Para um intervalo de datas, combine a partir de e até."),
        ("criar_relatorios","Escolha linhas individuais ou agrupadas e configure a ordenação e o cálculo do indicador."),
        ("report_charts","Marque um campo para cada gráfico. Você pode atribuir um cálculo próprio a cada um."),
        ("report_save","Dê um nome e clique em Salvar filtros para reutilizar a configuração. O histórico pessoal do Criador permite recuperar resultados por sete dias.")]),
    "usuarios":("usuario|usuarios|permissoes|acessos|trocar senha", "Entre em Administração → Usuários e abra o cadastro da pessoa.",[
        ("user","Para criar uma conta, informe nome de acesso e senha inicial e marque as permissões por tela e ação."),
        ("permissions","Marque somente as ações necessárias e salve as permissões. Para liberar a assistente, marque Polaris → Visualizar tela."),
        ("user_password","Para trocar a senha, use a opção dentro do cadastro do usuário."),
        ("user_remove","Para excluir a conta, selecione a opção de exclusão e confira o usuário antes de confirmar.")]),
    "logs":("log|logs|auditoria|rastreio", "Em Administração → Logs, filtre as atividades por usuário, ação, detalhe ou período.",[
        ("trace","Abra Rastreio de peças ou Rastreio de fornecedores. Busque a referência, peça, fornecedor ou lote e acompanhe a sequência de eventos.")]),
    "dados":("dados|inventario|contagem fisica|contagem de estoque|excluir dados", "Administração → Dados reúne duas operações exclusivas do super admin.",[
        ("dados","Ao iniciar a contagem física, o sistema registra o saldo e congela entradas e saídas. Registre também as quantidades zero. Ao encerrar, compare as divergências e exporte o resultado."),
        ("dados","Em Excluir dados, valide a senha, selecione as categorias, avance e revise o aviso. Use Revisar categorias selecionadas para corrigir a seleção. A confirmação final exige seu usuário e senha. A limpeza preserva a conta do super admin que confirma; encerre qualquer contagem ativa antes.")]),
    "perfil":("perfil|avatar|notificacoes|chat|tema|aparencia", "No rodapé do menu lateral, clique no seu usuário e abra Meu perfil para escolher o avatar e ajustar as notificações permitidas. Na barra superior, Personalizar tema muda a aparência, Notificações abre os avisos e Chat permite escolher um contato e conversar.",[]),
    "polaris":("polaris|skins|arquivar chat","No topo da Polaris, use Skins para trocar a aparência. Arquivar chat inicia uma nova conversa e guarda a anterior em Arquivados. Excluir abre uma confirmação. Cancelar ou Esc preserva a conversa; Excluir conversa apaga suas mensagens. Quando eu apresentar uma proposta, confira os dados antes de clicar em Autorizar execução.",[]),
}

def norm(text):
    return "".join(c for c in unicodedata.normalize("NFKD",text.lower()) if not unicodedata.combining(c))

def menu(allowed,nav):
    lines=[]
    for _,title,pages in MODULES:
        visible=[nav[k][1] for k in pages if k in allowed]
        if visible:lines.append(title+" — "+", ".join(visible))
    return lines

def topic(msg):
    if storefront_subject(msg):
        if re.search(r"\b(publicar|publicacao|campanha\w*|desconto\w*|promoc\w*)\b",msg):
            return "vitrine"
        return "meusite"
    matches=[(len(alias),k) for k,(aliases,_,_) in LESSONS.items() for alias in aliases.split("|")
             if re.search(r"\b"+re.escape(norm(alias))+r"\b",msg)]
    return max(matches)[1] if matches else None

def storefront_subject(msg):
    return re.search(r"\b(site|e-?commerce|loja (?:virtual|online|publica)|vitrine (?:publica|online)|pedido online|compras? online)\b",msg)

CHECKOUT_RULE="Colocar uma peça na sacola do site não fixa seu preço nem reserva a unidade. No fechamento do pedido, a loja confere o preço e a quantidade disponível. Se algum deles mudou, o cliente precisa revisar a sacola."

def storefront_help(msg,allowed):
    overview=("O site de vendas é a loja online da NebulaVendas. O cliente vê os produtos publicados, "
              "escolhe a cor e o tamanho e adiciona a peça à sacola. Ao finalizar o pedido, "
              "o sistema confere o preço e o saldo da variação, registra a venda e dá saída nas peças.")
    if re.search(r"\b(pedido\w*|finaliz\w*|receb\w*|integr\w*|financeiro|pagamento)\b",msg) and "receber" in allowed:
        overview+=" Se o total for maior que zero, a venda também gera um lançamento em Financeiro → Contas a receber."
    if "web_product" in allowed and "vitrine" in allowed:
        overview+="\n\nPara escolher os produtos e preços que aparecem no site, abra Ecommerce → Meu painel de controle."
    if "meusite" in allowed:
        overview+=" Em Ecommerce → Meu Site, Visitar Site abre a loja como o cliente a vê."
    return overview.strip()

def lesson(k,allowed,nav):
    label=nav[k][1] if k in nav else "Polaris"
    _,intro,steps=LESSONS[k]
    lines=[intro,*[text for perm,text in steps if perm in allowed]]
    text=label+"\n"+"\n".join(f"{i}. {line}" for i,line in enumerate(lines,1))
    actions=[label for action,label in GROUPS.get(k,("",{}))[1].items() if action in allowed]
    if actions:text+="\n\nOpções liberadas: "+", ".join(actions)+"."
    return text

def item_entry_help(msg,allowed):
    item=re.search(r"\b(itens|item|pecas?|produtos?|mercadorias?)\b",msg)
    posting=re.search(r"\b(lanc(?:ar|o|a|amento)|inclu(?:ir|o|sao)|adicion(?:ar|o)|inser(?:ir|cao)|registr(?:ar|o)|dar entrada)\b",msg)
    if not item or not posting:return None
    if re.search(r"carrinho|venda|promissoria|referencia nova|relatorio|contagem|inventario|entrada direta|diretamente|sem lote",msg):
        return None
    if "lotes" not in allowed:return "O lançamento de peças fica em Estoque → Lançamentos. Sua conta precisa de acesso a essa tela e da permissão Incluir peças."
    if "item" not in allowed:return "Você pode consultar os lotes em Estoque → Lançamentos. Para adicionar peças, peça ao administrador a permissão Incluir peças."
    start=("Escolha o fornecedor e clique em Criar lote. Se já abriu o lote, selecione-o na lista."
           if "lot" in allowed else "Selecione na lista um lote aberto por você que ainda esteja em Inclusão.")
    steps=["Entre em Estoque → Lançamentos e escolha Lançamentos.", start,
           "No seu lote em Inclusão, use Pesquisar referência para localizar a peça pelo código ou pela descrição.",
           "Selecione a cor e o tamanho, informe a quantidade e clique em Incluir peças. Repita para as outras variações.",
           "Em Peças incluídas, expanda a referência para conferir as unidades."]
    if "advance" in allowed:steps.append("Quando terminar, clique em Avançar, escolha quem fará a conferência e confirme sua senha.")
    return "\n".join(f"{i}. {step}" for i,step in enumerate(steps,1))

def question(msg):
    return bool(re.search(r"\b(como|onde|por que|porque|por qual motivo|quem pode|quando|consigo|serve para|significa|ensine|ensina|ensinar|explique|explica|tutorial|aprend\w*|passo a passo|do zero|por onde|iniciante|o que|para que|nao consigo|nao aparece)\b",msg))

def focused_help(msg,k,allowed,nav):
    # Termos que distinguem uma etapa dentro de uma tela. O nome da tela sozinho
    # oferece pouco contexto para explicar, por exemplo, uma falha de operação.
    stop=set("como onde posso faco fazer quero consigo devo para essa esse pelo pela sobre qual quando porque sistema acessar usar minha meus uma nao que tem".split())
    def stems(text):
        return {w[:5] for w in re.findall(r"[a-z0-9]+",norm(text)) if len(w)>2 and w not in stop}
    words=stems(msg)
    candidates=[]
    for page,(_,intro,steps) in LESSONS.items():
        if k and page!=k:continue
        if page not in allowed:continue
        aliases=stems(LESSONS[page][0])
        for perm,text in steps:
            label=GROUPS.get(page,("",{}))[1].get(perm,"")
            terms=stems(text+" "+label)
            hits=(words-aliases)&terms
            if hits:candidates.append((len(hits),page,perm,text))
    if not candidates:return None
    best=max(item[0] for item in candidates)
    ranked=[item for item in candidates if item[0]==best]
    if len(ranked)>2 or (not k and best<2) or len({r[1] for r in ranked})>1:return None
    page=ranked[0][1]
    selected=[r[3] for r in ranked if r[2] in allowed]
    if not selected:return "Esta operação exige uma permissão que não está liberada para sua conta."
    return LESSONS[page][1]+"\n\n"+" ".join(selected)

def permission_advice(msg,history,allowed):
    previous=next((m["content"] for m in reversed(history) if m["role"]=="assistant"),"")
    follow=re.match(r"^e (?:para |se |tambem |pra )?",msg) and previous.startswith("No grupo ")
    if not follow and not (re.search(r"permiss(?:ao|oes)|marcacoes|quais acessos",msg)
                           and (question(msg) or re.search(r"\b(quais?|devo|precis\w*|basta)\b",msg))):
        return None
    targets=[page for page,(label,_) in GROUPS.items() if re.search(r"\b"+re.escape(norm(label))+r"\b",msg)]
    action_matches={}
    requested=re.split(r"\b(?:sem|exceto|mas nao|nao pode)\b",msg,maxsplit=1)[0]
    for page,(_,actions) in GROUPS.items():
        for key,label in actions.items():
            words=[re.escape(w.rstrip("s"))+r"s?" for w in norm(label).split() if len(w)>2]
            if words and re.search(r"\b"+r"\s+(?:(?:um|uma|o|a|os|as)\s+)?".join(words)+r"\b",requested):
                action_matches.setdefault(page,[]).append(key)
    pages=[p for p in targets if p!="usuarios"] or targets or list(action_matches)
    if not pages and follow:
        pages=[p for p,(label,_) in GROUPS.items() if previous.startswith("No grupo "+label+",")]
    if len(pages)!=1:return "Qual tela a pessoa vai usar e o que precisa fazer nela? Por exemplo, apenas consultar Lançamentos ou também abrir lotes."
    page=pages[0]
    title,actions=GROUPS[page]
    keys=action_matches.get(page,[])
    if page not in allowed or any(key not in allowed for key in keys):
        return "Essa permissão está fora dos acessos da sua conta. Peça ao super admin para revisar as marcações."
    if keys:
        advice="marque Visualizar tela e "+", ".join(actions[key] for key in keys)+"."
    elif re.search(r"\b(ver|visualizar|acessar|consultar|olhar|leitura|consulta)\b",msg):
        advice="para consulta, marque somente Visualizar tela. Deixe as ações desse grupo desmarcadas."
    else:
        return f"No grupo {title}, Visualizar tela permite a consulta. Qual tarefa a pessoa precisa executar nessa tela?"
    if {"usuarios","permissions"}<=allowed:
        return f"No grupo {title}, {advice}\n\nPara uma conta existente, entre em Administração → Usuários, clique no nome da pessoa e abra Permissões. Confira as marcações e clique em Salvar permissões."
    return f"No grupo {title}, {advice} Peça a quem administra os acessos para ajustar a conta."

def introduction(msg,allowed):
    subject=r"(?:(?:esse|este|essa|esta|o|a) )?(?:sistema|aplicacao|programa|nebulavendas)"
    purpose=r"(?:(?:para|pra) (?:o )?que serve|qual (?:e )?a (?:finalidade|funcao)|o que (?:e|faz))"
    use=r"como (?:eu )?(?:(?:faco (?:para|pra) )?(?:uso|utilizo|usar|utilizar)|funciona)"
    if not re.fullmatch(r"(?:"+purpose+"|"+use+r") (?:d[oa] )?"+subject+r"|(?:para|pra) (?:o )?que "+subject+r" serve",msg.strip(" .!?")):
        return None
    response="A NebulaVendas acompanha cada peça desde a chegada do fornecedor até a venda. Ela ajuda a saber o que entrou, o que está disponível e o que foi vendido."
    if not re.match(use,msg):return response
    starts=[("produtos","Para ver as peças disponíveis, abra Estoque → Produtos e pesquise pela referência ou pelo fornecedor."),
            ("lotes","Para acompanhar uma entrega, abra Estoque → Lançamentos e selecione o lote."),
            ("loja","Para atender um cliente, entre em Vendas → Loja e escolha Venda por promissória."),
            ("relatorios","Para consultar resultados, abra Relatórios → Gerar relatórios e escolha o que deseja analisar.")]
    paths=[line for page,line in starts if page in allowed]
    if not paths:
        paths=["Abra "+GROUPS[p][0]+" no menu para começar." for p in GROUPS if p in allowed and p!="polaris"][:1]
    return "\n\n".join([response,*paths[:2]])

def answer(msg,history,allowed,nav):
    # Divide perguntas independentes sem separar listas de campos ou ações.
    parts=re.split(r"\s+e\s+(?=(?:como|onde|para que|pra que|quais|quem pode|por que)\b)|[?]\s+(?=(?:como|onde|para que|pra que|quais|quem pode|por que)\b)",msg)
    if len(parts)>1 and question(parts[0]):
        replies=[]
        for part in parts:
            if re.search(r"\b(?:sistema|aplicacao|nebulavendas)\b",parts[0]):
                part=re.sub(r"^((?:para|pra) que) (?:ele|ela) serve[?.! ]*$",r"\1 serve o sistema",part)
                part=re.sub(r"^(como (?:eu )?(?:uso|utilizo|comeco a usar))(?: (?:ele|ela))?[?.! ]*$",r"\1 o sistema",part)
            reply=single_answer(part,history,allowed,nav)
            if reply:
                for paragraph in reply.split("\n\n"):
                    if paragraph not in replies:replies.append(paragraph)
            else:
                detail=part.strip(" ?.!")
                replies.append(f'Pode explicar um pouco mais a parte “{detail}”?')
        return "\n\n".join(replies)
    return single_answer(msg,history,allowed,nav)

def single_answer(msg,history,allowed,nav):
    intro=introduction(msg,allowed)
    if intro:return intro
    available=allowed|{"perfil"}
    overview=menu(allowed,nav)
    teaching=question(msg)
    advice=permission_advice(msg,history,allowed)
    if advice:return advice
    if teaching and re.search(r"\b(?:cri(?:ar|o|a)|cadastr(?:ar|o|a))\s+(?:(?:um|uma|novo|nova|outro|outra)\s+)*(?:usuario|conta)\b",msg):
        if not {"usuarios","user"}<=allowed:return "Para criar uma conta, você precisa de Usuários → Visualizar tela e Criar usuário. Peça a quem administra os acessos."
        return ("1. Entre em Administração → Usuários e clique em Novo usuário.\n"
                "2. Preencha Nome de acesso e Senha inicial com uma senha de pelo menos 8 caracteres.\n"
                "3. Em cada tela que a pessoa vai usar, marque Visualizar tela. Marque também as ações que ela precisa executar.\n"
                "4. Clique em Criar usuário para concluir.")
    if teaching:
        procedure=item_entry_help(msg,allowed)
        if procedure:return procedure
    if "modulo" in msg and (re.search(r"quant|lista|liste|quais|disponive|existem|temos|sistema",msg) or not topic(msg)):
        return (f"A NebulaVendas tem {len(MODULES)} módulos. "+f"Sua conta tem acesso a {len(overview)}.\n"+
                "\n".join(overview)+"\n\nO Dashboard é a tela inicial. A Polaris fica na barra superior.")
    k=topic(msg)
    # Uma pergunta curta pode continuar o assunto da última mensagem do operador.
    previous=next((norm(turn["content"]) for turn in reversed(history) if turn["role"]=="user"),"")
    online=storefront_subject(msg) or (storefront_subject(previous) and re.match(r"^e (?:esse |essa |o |a |quando |onde |depois |se )",msg) and not re.search(r"promissoria|loja interna",msg))
    if (online or "sacola" in msg) and (teaching or msg.endswith("?")) and re.search(r"\b(preco|saldo|estoque|reserva\w*|quantidade)\b",msg) and re.search(r"garant|reserv|mud[ao]|fix[ao]|segur[ao]|atualiz|confer",msg):
        return CHECKOUT_RULE
    if online and re.search(r"\b(pedido\w*|compra\w*)\b",msg) and re.search(r"onde|vai para|aparece|entra|registrad|cai|depois de finalizar",msg):
        detail="Quando o cliente finaliza a compra no site, a NebulaVendas registra o pedido com a origem Loja online e dá saída nas peças."
        if "pedidos" in allowed:detail+=" Consulte a venda em Vendas → Pedidos, na lista Pedidos confirmados."
        if "receber" in allowed:detail+=" Se houver valor a receber, ele aparece em Financeiro → Contas a receber."
        return detail
    if teaching and re.search(r"entrada direta|diretamente (?:no|ao) estoque|sem lote",msg):k="produtos"
    if teaching and re.search(r"\bcarrinho\b",msg) and not storefront_subject(msg):k="loja"
    if storefront_subject(msg) and re.search(r"o que (?:voce )?(?:pode me dizer|e )|fale sobre|me (?:fale|conte)|visao geral|como funciona (?:a |o )?(?:loja|site|ecommerce)|como .*integr|para que serve (?:a |o )?(?:loja|site|ecommerce)",msg) and not re.search(r"\b(?:publicar|desconto|campanha|configur|erro|tema|frete|sincroniz)",msg):
        return storefront_help(msg,allowed)
    if teaching and k and k not in available:return "Sua conta não tem acesso a essa tela."
    if teaching and not re.search(r"do zero|tutorial completo|passo a passo completo|como (?:eu )?(?:fac[oa] para )?vender",msg):
        specific=focused_help(msg,k,available,nav)
        if specific:return specific
    module=next(((title,pages) for _,title,pages in MODULES if re.search(r"\bmodulo (?:de |do |da )?"+norm(title)+r"\b",msg)),None)
    if teaching and module and (not k or msg.endswith("modulo de "+norm(module[0]))):
        visible=[p for p in module[1] if p in allowed]
        return (module[0]+"\n"+"\n\n".join(lesson(p,allowed,nav) for p in visible)) if visible else "Sua conta não tem acesso a esse módulo."
    route=[k for k in ("inicio","auxiliares","fornecedores","referencias","lotes","produtos","clientes","loja","pedidos","vitrine","meusite","pagar","receber","relatorios","criar_relatorios","usuarios","logs","dados","siteconfig","perfil","polaris") if k in available]
    next_step=re.fullmatch(r"(proxim[oa]( passo| licao| etapa)?|continuar?|prossiga|avance)[!. ]*",msg)
    if next_step and history:
        match=next((re.match(r"Lição (\d+) de",m["content"]) for m in reversed(history) if m["role"]=="assistant"),None)
        if match:
            n=int(match[1])
            if n>=len(route):return "Você concluiu o percurso das telas disponíveis. Pode pedir ajuda sobre uma operação específica."
            return f"Lição {n+1} de {len(route)} · "+lesson(route[n],available,nav)+"\n\nDiga “próxima” para continuar."
    if teaching and k:
        if k not in available:return "Sua conta não tem acesso a essa tela."
        if re.search(r"por que|porque|nao consigo|nao aparece|falhou|erro",msg):
            return f"Em {nav[k][1] if k in nav else 'Polaris'}, qual ação você tentou e qual mensagem apareceu? Com esses dois detalhes consigo verificar a etapa certa."
        if re.search(r"tutorial|passo a passo|do zero|ensine|como (?:eu )?(?:fac[oa] para )?vender",msg):
            return lesson(k,available,nav)
        return None
    general=re.search(r"\b(?:usar|utilizar|funciona|aprender|conhecer|ensine|explica|explique|apresente) (?:a usar )?(?:o |a )?(?:sistema|aplicacao|nebulavendas)\b|\b(?:tutorial|visao geral|primeiros passos) (?:do|no) sistema\b",msg)
    if teaching and (general or re.fullmatch(r"(?:sou iniciante|por onde (?:eu )?comeco|do zero|tutorial)[?.! ]*",msg)):
        return f"Lição 1 de {len(route)} · "+lesson(route[0],available,nav)+"\n\nDiga “próxima” para continuar."
    if teaching and re.search(r"\b(no sistema|na aplicacao|na nebulavendas|isso|isto)\b",msg):
        return "Qual operação você quer realizar? Por exemplo: incluir peças em um lote, dar entrada direta no estoque ou adicionar uma peça ao carrinho."
    return None
