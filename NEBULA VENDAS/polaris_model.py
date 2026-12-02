"""Inferência local da Polaris. O processo da aplicação controla o acesso ao modelo."""
import atexit
import json
import os
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent / ".polaris"
_guard = threading.Lock()
_process = None
_url = ""
_key = ""
_http = build_opener(ProxyHandler({}))

def stop():
    if _process and _process.poll() is None:
        _process.terminate()
        _process.wait(timeout=10)

atexit.register(stop)

def engine():
    global _process, _url, _key
    with _guard:
        if _process and _process.poll() is None:
            return _url, _key
        exe=ROOT/"runtime"/"llama-server.exe"
        model=ROOT/"qwen.gguf"
        if not exe.is_file() or not model.is_file():
            raise ValueError("O modelo local da Polaris precisa ser instalado no servidor.")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        _url=f"http://127.0.0.1:{port}"
        _key=secrets.token_urlsafe(32)
        env={**os.environ,"LLAMA_API_KEY":_key}
        _process=subprocess.Popen([str(exe),"-m",str(model),"--host","127.0.0.1","--port",str(port),
                                   "-c","4096","-np","1","-t","4","--reasoning","off","--no-webui","--api-key",_key],
                                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        for _ in range(150):
            if _process.poll() is not None:break
            try:
                with _http.open(Request(_url+"/health",headers={"Authorization":"Bearer "+_key}),timeout=1):return _url,_key
            except (URLError,OSError):time.sleep(.2)
        stop()
        raise ValueError("O modelo local não iniciou. Tente novamente.")

def plan(message,history,commands,context="",*,explain=False):
    url,key=engine()
    prompt=("Você é Polaris, assistente exclusivamente da NebulaVendas. Converse em português do Brasil. "
            "Para assuntos alheios ao sistema, explique seu escopo. "
            "Para um pedido operacional escolha UMA ferramenta autorizada abaixo. Use apenas dados informados pelo usuário. "
            "Use conversa para saudações, dúvidas e esclarecimentos. Nunca diga que executou algo nem invente dados do sistema. "
            "Responda em uma frase breve. Para ferramentas, use answer vazio e apenas os argumentos pedidos. Quando faltar acesso, explique isso. Nunca peça senha no chat. Ferramentas: "+
            json.dumps(commands,ensure_ascii=False))
    if explain:
        prompt=("Você é Polaris. Responda à dúvida em português do Brasil para alguém que está aprendendo. "
                "Use exclusivamente os fatos do manual fornecido abaixo. Explique primeiro o conceito, "
                "depois relacione as etapas ou diferenças que a pessoa perguntou, com um exemplo quando ajudar. "
                "Se faltar informação, diga precisamente qual detalhe falta. Não assuma dados da empresa, "
                "não peça senhas nem afirme ter executado operações. Escolha conversa e argumentos vazios.")
    if context:prompt+="\nManual da aplicação: "+context
    schema={"type":"object","properties":{"tool":{"enum":["conversa",*commands]},
            "answer":{"type":"string","maxLength":1600 if explain else 220},"arguments":{"type":"array","maxItems":12,"items":{"type":"object",
            "properties":{"key":{"type":"string","maxLength":30},"value":{"type":"string","maxLength":180}},"required":["key","value"],"additionalProperties":False}}},
            "required":["tool","answer","arguments"],"additionalProperties":False}
    payload={"messages":[{"role":"system","content":prompt},*history,{"role":"user","content":message}],
             "temperature":0.1,"max_tokens":650 if explain else 320,"response_format":{"type":"json_schema","json_schema":{"name":"proposta","schema":schema}},
             "chat_template_kwargs":{"enable_thinking":False}}
    try:
        parsed=completion(url,key,payload)
        return parsed["tool"],{a["key"]:a["value"] for a in parsed["arguments"]},str(parsed["answer"])[:1800]
    except (OSError,URLError,KeyError,TypeError,ValueError,IndexError) as exc:
        raise ValueError("A Polaris não conseguiu concluir a análise. Tente reformular a mensagem.") from exc

def completion(url,key,payload):
    req=Request(url+"/v1/chat/completions",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
    try:
        with _http.open(req,timeout=90) as result:
            return json.loads(json.load(result)["choices"][0]["message"]["content"])
    except (OSError,KeyError,TypeError,ValueError,IndexError) as exc:
        raise ValueError("Falha na resposta do modelo local. Tente novamente.") from exc


def report_config(message,history,source,fields,charts):
    url,key=engine()
    ids={f"c{i}":f"{name} ({kind})" for i,(name,kind) in enumerate(fields)}
    column={"type":"string","enum":list(ids)}
    columns={"type":"array","items":column,"maxItems":len(ids)}
    rule={"type":"object","properties":{"field":column,"op":{"enum":["eq","ne","contains","ge","le","empty","filled"]},
          "value":{"type":"string","maxLength":180}},"required":["field","op","value"],"additionalProperties":False}
    props={"name":{"type":"string","maxLength":100},"columns":dict(columns,minItems=1),
           "rules":{"type":"array","items":rule,"maxItems":12},"grouped":{"type":"boolean"},
           "metric":{"enum":["count",*ids]},"calc":{"enum":["sum","avg","min","max","distinct"]},
           "grain":{"enum":["day","month","year"]},"sort":column,"descending":{"type":"boolean"},"match":{"enum":["all","any"]}}
    if charts:props["charts"]=columns
    schema={"type":"object","properties":props,"required":["name","columns"],"additionalProperties":False}
    from datetime import date
    prompt=("Monte um relatório com os campos autorizados "+json.dumps(ids,ensure_ascii=False)+
            ". Hoje é "+date.today().isoformat()+". Use apenas filtros e agrupamentos solicitados. "
            "Para linhas detalhadas use grouped=false; para contar registros use metric=count. "
            "Use datas ISO. Omita rules se não houver condição explícita. Nomes de colunas não são valores de filtro. "
            "Omita gráficos, métricas e ordenação quando não solicitados. Em columns liste os campos de detalhe ou as dimensões agrupadas.")
    cfg=completion(url,key,{"messages":[{"role":"system","content":prompt},*history,{"role":"user","content":message}],
        "temperature":0.1,"max_tokens":750,"response_format":{"type":"json_schema","json_schema":{"name":"relatorio","schema":schema}},
        "chat_template_kwargs":{"enable_thinking":False}})
    cfg["source"]=source
    return cfg
