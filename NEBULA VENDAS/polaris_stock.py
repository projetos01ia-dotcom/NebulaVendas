"""Entrada direta orientada por conversa. Os identificadores vêm do catálogo."""
import json
import re

import inventory
from polaris_guide import norm

COMMAND=r"\b(inclua|inclui|incluir|adicione|adiciona|adicionar|insira|inserir|coloque|colocar|dar entrada|de entrada|registre|registrar)\b"
QUESTION=r"\b(como|onde|ensine|explica|explique|por que|porque|tutorial|passo a passo|duvida|nao (?:inclua|adicione|quero))\b"

def wants_entry(message):
    text=norm(message)
    return bool(re.search(COMMAND,text) and re.search(r"\bestoque\b",text) and not
                re.search(QUESTION+r"|\b(lote|carrinho|fornecedor|destino|relatorio|contagem|saida|referencia nova)\b",text))

def waiting(db,chat):
    return db.execute("SELECT 1 FROM polaris_stock_drafts WHERE chat=?",(chat,)).fetchone() is not None

def line(row):
    return " · ".join(str(v) for v in row[1:] if v)

def step(db,chat,message,allowed):
    def clear():
        db.execute("DELETE FROM polaris_stock_drafts WHERE chat=?",(chat,))
    if not {"produtos","direct"}<=allowed:
        clear()
        return "conversa",{},"Para registrar uma entrada direta, sua conta precisa da permissão Adicionar diretamente ao estoque, em Produtos."
    if inventory.active(db):
        clear()
        return "conversa",{},"A contagem física está em andamento. A entrada poderá ser registrada quando o estoque for liberado."
    text=norm(message).strip(" .!?")
    if text in ("cancelar","cancele","desistir","pare","esquece","deixa pra la"):
        clear()
        return "conversa",{},"Cancelei a preparação da entrada."
    saved=db.execute("SELECT state FROM polaris_stock_drafts WHERE chat=?",(chat,)).fetchone()
    state=json.loads(saved[0]) if saved and not wants_entry(message) else {}
    def ask(stage,prompt):
        state["stage"]=stage
        db.execute("INSERT INTO polaris_stock_drafts VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET state=excluded.state",(chat,json.dumps(state)))
        return "conversa",{},prompt
    stage=state.get("stage")
    qty=re.search(r"(?<![\w.,])(-?\d+(?:[.,]\d+)?)\s*(?:unidades?|un\b|pecas?|itens\b|x\b)",text)
    if qty:
        state["qty"]=qty[1]
        text=text[:qty.start()]+" "+text[qty.end():]
    elif stage=="qty" and re.fullmatch(r"-?\d+",text):
        state["qty"]=text
    if "qty" in state and (not state["qty"].isdigit() or not 1<=int(state["qty"])<=1000):
        del state["qty"]
        return ask("qty" if state.get("variant") else "search","A quantidade precisa ser um número inteiro entre 1 e 1.000. Informe a referência e a quantidade, por exemplo “CM150, 2 unidades”.")
    query="""SELECT v.id,r.code,r.description,v.color,v.name,v.size FROM variants v JOIN refs r ON r.id=v.ref"""
    variant=state.get("variant")
    if not variant:
        words=re.findall(r"[\w-]+",text)
        stop=set("por favor inclua inclui incluir adicione adiciona adicionar insira inserir coloque colocar de dar entrada registre registrar quero que voce pra para mim o os a as um uma no na ao do da dos das e em estoque diretamente direta produto produtos peca pecas item itens tal essa esse desta deste referencia ref codigo cor tamanho sku unidades unidade".split())
        tokens=[w for w in words if w not in stop]
        if not tokens:return ask("search","Qual é a referência ou o nome da peça que você quer incluir? Se já souber, informe também a cor, o tamanho e a quantidade.")
        from_choices=stage=="choose" and bool(state.get("choices"))
        rows=db.execute(query+" ORDER BY r.code,v.name,v.size")
        matches=[]
        selection=re.fullmatch(r"(?:opcao\s*)?(\d+)",text) if from_choices else None
        for row in rows:
            if from_choices and row[0] not in state["choices"]:continue
            if selection:
                n=int(selection[1])
                if 1<=n<=len(state["choices"]) and row[0]==state["choices"][n-1]:matches.append(row)
            else:
                terms=set(re.findall(r"[\w-]+",norm(line(row))))
                if all(w in terms for w in tokens):matches.append(row)
            if len(matches)>8:break
        if len(matches)!=1:
            if not matches:
                if from_choices:return ask("choose","Não identifiquei essa opção. Responda com o número da variação na lista ou diga “cancelar”.")
                return ask("search","Não encontrei essa combinação no banco de referências. Qual código ou nome aparece no cadastro da peça?")
            if len(matches)>8:return ask("search","Encontrei várias peças. Informe a referência, a cor ou o tamanho para restringir a busca.")
            state["choices"]=[r[0] for r in matches]
            return ask("choose","Qual destas variações você quer incluir?\n"+"\n".join(f"{i}. {line(r)}" for i,r in enumerate(matches,1)))
        variant=state["variant"]=matches[0][0]
    row=db.execute(query+" WHERE v.id=?",(variant,)).fetchone()
    if not row:
        clear()
        return "conversa",{},"A variação saiu do catálogo. Informe novamente o item que deseja incluir no estoque."
    if not state.get("qty"):
        return ask("qty",f"Encontrei {line(row)}. Quantas unidades devo incluir?")
    clear()
    return "direct",{"variant":str(variant),"qty":state["qty"]},""
