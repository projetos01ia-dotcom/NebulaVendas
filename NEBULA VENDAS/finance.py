"""Parcelas e baixas manuais de contas a pagar. Valores em centavos."""
from calendar import monthrange
from datetime import date
from secrets import token_hex

from inventory import require
from screens import box, e, field, fold, hidden, select

METHODS=("Pix","Cartão de crédito","Cartão de débito","Dinheiro","Boleto","Transferência","Outro")

def method_field(current=None):
    return select("method","Forma de pagamento",[(m,m) for m in METHODS],empty="Escolha a forma",current=current,required=True)

def sale_receivable(db,sale,cart,total,due,actor,kind,method):
    bill=db.execute("""INSERT INTO receivable_bills(token,customer,sale,debtor,description,method,creator)
                       VALUES(?,?,?,?,?,?,?)""",(f"venda:{sale}",cart["customer"],sale,cart["name"],f"{kind} #{sale}",method,actor)).lastrowid
    db.execute("INSERT INTO receivable_parts(bill,seq,due,amount) VALUES(?,1,?,?)",(bill,due.isoformat(),total))

def operate(db,user,action,p,money):
    incoming=action.startswith("receivable_")
    ledger="receivable" if incoming else "payable"
    path="/receber" if incoming else "/pagar"
    operation=action.partition("_")[2]
    if operation=="create":
        creditor=p.get("creditor","").strip()
        description=p.get("description","").strip()
        require(0<len(description)<=240,"Preencha a descrição.")
        if incoming:
            customer=db.execute("SELECT id,name FROM customers WHERE id=?",(p.get("customer"),)).fetchone()
            require(customer,"Escolha um cliente cadastrado.")
        else:
            require(0<len(creditor)<=150,"Preencha o credor.")
        amount=money(p.get("amount",""))
        count=int(p.get("parts","1"))
        require(1<=count<=120 and amount>=count,"Confira o valor total e a quantidade de parcelas.")
        first=date.fromisoformat(p.get("due",""))
        method=p.get("method")
        require(method in METHODS,"Selecione a forma de pagamento.")
        token=p.get("token","")
        require(len(token)==32,"Reabra o formulário da conta.")
        existing=db.execute(f"SELECT id FROM {ledger}_bills WHERE token=?",(token,)).fetchone()
        if existing:return path
        if incoming:
            bill=db.execute("INSERT INTO receivable_bills(token,customer,debtor,description,method,creator) VALUES(?,?,?,?,?,?)",
                            (token,customer["id"],customer["name"],description,method,user["name"])).lastrowid
        else:
            bill=db.execute("INSERT INTO payable_bills(token,creditor,description,method,creator) VALUES(?,?,?,?,?)",
                        (token,creditor,description,method,user["name"])).lastrowid
        base,extra=divmod(amount,count)
        for offset in range(count):
            year,month=divmod(first.year*12+first.month-1+offset,12)
            due=date(year,month+1,min(first.day,monthrange(year,month+1)[1]))
            db.execute(f"INSERT INTO {ledger}_parts(bill,seq,due,amount) VALUES(?,?,?,?)",
                       (bill,offset+1,due.isoformat(),base+int(offset<extra)))
        return path
    part=db.execute(f"""SELECT p.*,coalesce((SELECT sum(amount) FROM {ledger}_payments WHERE part=p.id),0) paid
                       FROM {ledger}_parts p WHERE p.id=?""",(p.get("id"),)).fetchone()
    require(part and not part["canceled"],"Parcela indisponível.")
    balance=part["amount"]-part["paid"]
    require(balance>0 and str(balance)==p.get("balance"),"O saldo mudou. Confira a parcela novamente.")
    if operation==("receive" if incoming else "pay"):
        amount=money(p.get("amount",""))
        paid=date.fromisoformat(p.get("paid",""))
        require(0<amount<=balance and paid<=date.today(),"Confira o valor da baixa e a data do pagamento.")
        require(p.get("method") in METHODS,"Selecione a forma de pagamento.")
        db.execute(f"INSERT INTO {ledger}_payments(part,amount,method,paid,actor) VALUES(?,?,?,?,?)",
                   (part["id"],amount,p["method"],paid.isoformat(),user["name"]))
    elif operation=="defer":
        due=date.fromisoformat(p.get("due","")).isoformat()
        require(due!=part["due"] and p.get("previous")==part["due"],"Confira o vencimento atual.")
        reason=p.get("reason","").strip()
        require(0<len(reason)<=240,"Informe o motivo da alteração.")
        db.execute(f"UPDATE {ledger}_parts SET due=? WHERE id=?",(due,part["id"]))
    elif operation=="cancel":
        require(not part["paid"],"Só é possível cancelar uma parcela sem pagamentos.")
        require(p.get("confirm")=="sim","Confirme o cancelamento da parcela.")
        db.execute(f"UPDATE {ledger}_parts SET canceled=1 WHERE id=?",(part["id"],))
    else:raise ValueError("Operação financeira inválida.")
    return f'{path}?parcela={part["id"]}'

def page(s):
    incoming=s.path=="receber"
    ledger="receivable" if incoming else "payable"
    party="debtor" if incoming else "creditor"
    settled="Recebida" if incoming else "Paga"
    past="Recebido" if incoming else "Pago"
    remaining="A receber" if incoming else "A pagar"
    event="recebimento" if incoming else "pagamento"
    today=date.today().isoformat()
    amount_field=field("amount","Valor total (R$)",extra='inputmode="decimal" placeholder="0,00"')
    payer=field("creditor","Credor ou fornecedor",extra='maxlength="150"')
    if incoming and "receivable_create" in s.allowed:
        customers=s.c.execute("SELECT id,name||' · #'||id FROM customers ORDER BY name,id")
        payer=select("customer","Cliente",customers,"Escolha o cliente",required=True)
    create=hidden("token",token_hex(16))+payer+field("description","Descrição da cobrança" if incoming else "Descrição da despesa",extra='maxlength="240"')
    create+=amount_field+method_field()+field("due","Primeiro vencimento","date")+field("parts","Parcelas mensais","number",extra='min="1" max="120" value="1"')
    body=fold("Nova conta",s.form(ledger+"_create",create,"Lançar conta"))
    statuses=("Em aberto","Parcial","Vencida",settled,"Cancelada")
    term=s.q.get("busca","").strip()
    status=s.q.get("situacao","")
    filters=field("busca","Cliente, origem ou descrição" if incoming else "Credor ou descrição",optional=True,extra=f'value="{e(term)}"')+select("situacao","Situação",[(x,x) for x in statuses],"Todas",status)
    filters+=field("de","Vencimento de","date",True,extra=f'value="{e(s.q.get("de",""))}"')+field("ate","Até","date",True,extra=f'value="{e(s.q.get("ate",""))}"')
    body+='<form method="get" class="flow">'+filters+'<button>Filtrar</button></form>'
    query=f"""SELECT p.*,b.{party} AS party,b.description,b.method,b.creator,
             coalesce((SELECT sum(amount) FROM {ledger}_payments WHERE part=p.id),0) paid
             FROM {ledger}_parts p JOIN {ledger}_bills b ON b.id=p.bill
             WHERE instr(lower(b.{party}||' '||b.description),lower(?))>0 AND p.due BETWEEN ? AND ? ORDER BY p.due,p.id"""
    open_sum=late_sum=paid_sum=0
    entries=""
    for row in s.c.execute(query,(term,s.q.get("de") or "0001",s.q.get("ate") or "9999-12-31")):
        key=row["id"]
        balance=row["amount"]-row["paid"]
        late=balance>0 and row["due"]<today and not row["canceled"]
        state=("Cancelada" if row["canceled"] else settled if not balance else "Vencida" if late else "Parcial" if row["paid"] else "Em aberto")
        if status and status!=state:continue
        if not row["canceled"]:open_sum+=balance
        if late:late_sum+=balance
        paid_sum+=row["paid"]
        due=date.fromisoformat(row["due"]).strftime("%d/%m/%Y")
        title=f'{e(row["party"])} · {e(row["description"])} · Parcela {row["seq"]} · {due} · {state} · {s.br(row["amount"])}'
        entries+=s.record_link("parcela",key,title)
        if str(key)!=s.q.get("parcela"):continue
        detail=f'<p>{e(row["description"])} · Conta #{row["bill"]} · Vencimento {due}</p><p>{e(row["party"])} · {e(row["method"])} · Lançada por {e(row["creator"])}</p><p>{state} · Valor {s.br(row["amount"])} · {past} {s.br(row["paid"])} · {remaining} {s.br(0 if row["canceled"] else balance)}</p>'
        for pay in s.c.execute(f"SELECT * FROM {ledger}_payments WHERE part=? ORDER BY paid,id",(key,)):
            detail+=f'<div class="row">{date.fromisoformat(pay["paid"]):%d/%m/%Y} · {s.br(pay["amount"])} · {e(pay["method"])} · {e(pay["actor"])}</div>'
        if balance and not row["canceled"]:
            version=hidden("id",key)+hidden("balance",balance)
            fields=field("amount","Valor recebido (R$)" if incoming else "Valor pago (R$)",extra=f'inputmode="decimal" value="{balance//100},{balance%100:02d}"')
            fields+=field("paid","Data do "+event,"date",extra=f'value="{today}" max="{today}"')+method_field(row["method"])
            detail+=s.form(ledger+("_receive" if incoming else "_pay"),version+fields,"Registrar "+event)
            change=version+hidden("previous",row["due"])+field("due","Novo vencimento","date")+field("reason","Motivo",extra='maxlength="240"')
            detail+=fold("Renegociar vencimento",s.form(ledger+"_defer",change,"Salvar vencimento"))
            if not row["paid"]:
                detail+=fold("Cancelar parcela",s.form(ledger+"_cancel",version+'<label><input name="confirm" value="sim" type="checkbox" required> Confirmo o cancelamento desta parcela</label>',"Cancelar parcela"))
        entries+=s.record_dialog("Parcela "+str(row["seq"]),detail)
    totals=f'<dl class="sales-metrics"><div><dt>Saldo {remaining.lower()}</dt><dd>{s.br(open_sum)}</dd></div><div><dt>Saldo vencido</dt><dd>{s.br(late_sum)}</dd></div><div><dt>Valor {past.lower()}</dt><dd>{s.br(paid_sum)}</dd></div></dl>'
    return body+box("Resumo das parcelas filtradas",totals)+box("Parcelas",entries or "<p>Nenhuma parcela encontrada.</p>")
