"""Permissões das telas e operações da Aurora."""
from dashboard import WIDGETS

GROUPS = {
    "polaris":("Polaris",{}),
    "pedidos":("Pedidos",{"order_start":"Abrir pedido para cliente","order_add":"Reservar peça no pedido","order_remove":"Remover peça do pedido","order_cancel":"Descartar pedido em aberto","order_finish":"Confirmar pedido e registrar saída"}),
    "vitrine":("Meu painel de controle",{"web_product":"Publicar produtos e definir preços","web_campaign":"Gerenciar campanhas"}),
    "meusite":("Meu Site",{"web_settings":"Alterar configurações da loja"}),
    "receber":("Contas a receber",{"receivable_create":"Lançar conta a receber","receivable_receive":"Registrar recebimento","receivable_cancel":"Cancelar parcela sem recebimentos","receivable_defer":"Renegociar vencimento"}),
    "pagar":("Contas a pagar",{"payable_create":"Lançar conta a pagar","payable_pay":"Registrar pagamento","payable_cancel":"Cancelar parcela sem pagamentos","payable_defer":"Renegociar vencimento"}),
    "loja":("Loja",{"cart_start":"Abrir carrinho para cliente","cart_add":"Adicionar peça ao carrinho","cart_remove":"Remover peça do carrinho","cart_cancel":"Descartar carrinho","note_sell":"Finalizar venda por promissória"}),
    "clientes":("Clientes",{"customer_create":"Cadastrar cliente","customer_history":"Consultar histórico de compras"}),
    "relatorios":("Gerar relatórios",{"report_run":"Gerar e visualizar relatórios","report_sales":"Consultar relatórios de vendas","report_stock":"Consultar relatórios de estoque","report_charts":"Incluir dashboard nos relatórios","report_xlsx":"Exportar Excel","report_pdf":"Exportar PDF"}),
    "criar_relatorios":("Criar relatórios",{"report_save":"Salvar filtros e modelos de relatório"}),
    "inicio": ("Dashboard", {"panels":"Personalizar indicadores", **{"dash_"+key:"Ver "+title for key,title in WIDGETS.items()}}),
    "fornecedores": ("Fornecedores", {"supplier":"Cadastrar fornecedor","group":"Cadastrar grupo","price":"Cadastrar código de valor","barcode_edit":"Alterar código de barras","barcode_history":"Consultar histórico de códigos de barras","delete_suppliers":"Excluir fornecedor e seus grupos","delete_groups_":"Excluir grupo e seus códigos","delete_prices":"Excluir código de valor"}),
    "referencias": ("Banco de referências", {"ref":"Cadastrar referência","variant":"Cadastrar cor e tamanho","ref_photo":"Alterar foto geral","sku_photo":"Alterar foto do SKU","import":"Importar planilha","delete_refs":"Excluir referência e suas variações","delete_variants":"Excluir variação"}),
    "lotes": ("Lançamentos", {"inventory_entry":"Registrar contagem física","lot":"Abrir lote","item":"Incluir peças","advance":"Encaminhar para conferência","accept":"Conferir quantidades","assign":"Definir destino por peça","finish":"Confirmar precificação e enviar à revisão","approve":"Aprovar entrada de lotes de outros usuários","delete_lots":"Excluir lote e suas peças"}),
    "produtos": ("Produtos", {"stock_exit":"Registrar saída de peça","direct":"Adicionar diretamente ao estoque","delete_units":"Excluir peça do estoque"}),
    "auxiliares": ("Auxiliares", {"dest":"Cadastrar destino","dest_color":"Alterar cor de destino","size":"Cadastrar tamanho","delete_dests":"Excluir destino","delete_sizes":"Excluir tamanho"}),
    "logs": ("Logs", {"trace":"Consultar rastreio de peças e fornecedores"}),
    "siteconfig":("Configurações · Banco de imagens",{"imagebank_config":"Configurar pasta e credenciais","imagebank_sync":"Sincronizar banco de imagens"}),
    "usuarios": ("Usuários", {"user":"Criar usuário","permissions":"Alterar permissões","user_password":"Trocar senha de usuário","user_remove":"Excluir usuário"}),
}
ALL = {key for page, (_,actions) in GROUPS.items() for key in (page,*actions)}

def grants(user):
    if user["role"]=="admin": return ALL
    if user["grants"] is not None: return set(user["grants"].split())
    # Contas anteriores às marcações mantêm o acesso original.
    old = set("inicio panels fornecedores referencias lotes lot item advance assign finish produtos".split())
    if user["role"]=="conferente": old.add("accept")
    if user["catalog"]: old.update(("ref","variant","import"))
    return old

def selected_grants(fields):
    selected = {k for k in ALL if "perm_"+k in fields}
    for page,(_,actions) in GROUPS.items():
        if selected.intersection(actions): selected.add(page)
    return selected

def can_manage_account(actor,target):
    if target["role"]=="admin":return actor["role"]=="admin"
    return grants(target)<=grants(actor)

def reviewers(db,creator):
    return [(u["id"],u["name"]) for u in db.execute("SELECT id,name,role,catalog,grants FROM users WHERE id!=? AND id NOT IN (SELECT uid FROM removed_users) ORDER BY name",(creator,)) if "accept" in grants(u)]

def may_review(lot,user):
    return lot["creator"]!=user["id"] and lot["assigned"] in (None,user["id"])
