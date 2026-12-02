"""Comunicação interna e entrega de eventos a destinatários autorizados."""
from html import escape
from icons import icon
from access import GROUPS

CATEGORIES={page:title for page,(title,_) in GROUPS.items()}
CATEGORIES.update(acesso="Acessos e sessões",chat="Chat")
ACTIONS={key:(page,label) for page,(_,items) in GROUPS.items() for key,label in items.items()}
AVATARS={"initials":"Iniciais","orbit":"🪐","moon":"🌙","comet":"☄️","star":"🌟"}

PORTRAITS={f"portrait-{i}":name for i,name in enumerate(("Sálvia","Pêssego","Lavanda","Lilás","Areia","Turquesa"),1)}
AVATARS.update(PORTRAITS)

def permitted_notices(db,user):
    if user["role"]=="admin":return set(CATEGORIES)
    return {r[0] for r in db.execute("SELECT category FROM notice_rules WHERE uid=?",(user["id"],))}

ACTIONS.update(profile=("acesso","Atualizou o próprio perfil"),login=("acesso","Entrou no sistema"),logout=("acesso","Saiu do sistema"),setup=("acesso","Criou a conta inicial"),
               notice_settings=("usuarios","Atualizou notificações"),chat_send=("chat","Enviou mensagem"),modelo=("referencias","Baixou o modelo CSV"))

from inventory import LABELS as INVENTORY_LABELS
ACTIONS.update({k:("lotes" if k.startswith("count_") else "usuarios",v) for k,v in INVENTORY_LABELS.items()})

def event(db,user,action,data,peer=None):
    key="delete_"+data.get("table","") if action=="delete" else action
    category,label=ACTIONS.get(key,("usuarios","Atividade no sistema"))
    detail=next((str(data[k])[:100] for k in ("lot","name","code","id","uid") if data.get(k)),"")
    summary=f'{user["name"]} · {label}'+(f" · {detail}" if detail else "")
    if action in ("profile","chat_send","login","logout","setup","modelo","report_xlsx","report_pdf","notice_settings"):
        from audit import record
        record(db,user["name"],label,"Conversa "+str(peer or "geral") if action=="chat_send" else detail)
    event_id=db.execute("INSERT INTO notices(category,summary) VALUES(?,?)",(category,summary)).lastrowid
    db.execute("""INSERT INTO notice_inbox(uid,notice) SELECT u.id,? FROM users u WHERE u.id NOT IN (SELECT uid FROM removed_users) AND NOT EXISTS(SELECT 1 FROM notice_mutes m WHERE m.uid=u.id AND m.category=?) AND (u.role='admin' OR
        (EXISTS(SELECT 1 FROM notice_rules r WHERE r.uid=u.id AND r.category=?) AND
        (? IS NULL OR u.id IN (?,?))))""",(event_id,category,category,peer,peer,user["id"]))

def settings_form(db,account,csrf):
    active={r[0] for r in db.execute("SELECT category FROM notice_rules WHERE uid=?",(account["id"],))}
    checks="".join(f'<label><input type="checkbox" name="cat_{k}" {"checked" if k in active else ""}>{escape(v)}</label>' for k,v in CATEGORIES.items())
    return (f'<details class="box"><summary>Notificações de {escape(account["name"])}</summary><form method="post">'
            f'<input type="hidden" name="action" value="notice_settings"><input type="hidden" name="csrf" value="{escape(csrf)}">'
            f'<input type="hidden" name="uid" value="{account["id"]}"><fieldset class="notice-checks"><legend>Receber atividades de</legend>{checks}</fieldset>'
            '<button>Salvar notificações</button></form></details>')

def save_settings(db,user,p):
    if user["role"]!="admin":raise ValueError("Somente o super admin pode configurar notificações.")
    uid=int(p["uid"])
    row=db.execute("SELECT role FROM users WHERE id=? AND id NOT IN (SELECT uid FROM removed_users)",(uid,)).fetchone()
    if not row or row[0]=="admin":raise ValueError("Conta indisponível para configuração.")
    db.execute("DELETE FROM notice_rules WHERE uid=?",(uid,))
    db.executemany("INSERT INTO notice_rules VALUES(?,?)",[(uid,k) for k in CATEGORIES if "cat_"+k in p])

def read(db,uid,q):
    unread=db.execute("SELECT count(*) FROM notice_inbox WHERE uid=? AND seen=0",(uid,)).fetchone()[0]
    counts=dict(db.execute("""SELECT coalesce(m.recipient IS NOT NULL,0)*m.sender AS peer,count(*) FROM chat_messages m
        LEFT JOIN chat_cursor c ON c.uid=? AND c.peer=CASE WHEN m.recipient IS NULL THEN 0 ELSE m.sender END
        WHERE m.sender!=? AND (m.recipient IS NULL OR m.recipient=?) AND m.id>coalesce(c.last_id,0) GROUP BY peer""",(uid,uid,uid)))
    result={"alerts":unread,"messages":sum(counts.values())}
    if "after_message" in q:
        latest=db.execute("SELECT coalesce(max(id),0) FROM chat_messages").fetchone()[0]
        after=max(0,int(q["after_message"]))
        enabled=db.execute("""SELECT 1 FROM users u WHERE u.id=?
            AND (u.role='admin' OR EXISTS(SELECT 1 FROM notice_rules WHERE uid=u.id AND category='chat'))
            AND NOT EXISTS(SELECT 1 FROM notice_mutes WHERE uid=u.id AND category='chat')""",(uid,)).fetchone()
        incoming=[]
        if enabled:
            incoming=[dict(row) for row in db.execute("""SELECT m.id,u.name,
                CASE WHEN m.recipient IS NULL THEN 0 ELSE m.sender END AS peer, substr(m.body,1,160) AS preview
                FROM chat_messages m JOIN users u ON u.id=m.sender
                WHERE m.id>? AND m.id<=? AND m.sender!=? AND (m.recipient=? OR m.recipient IS NULL)
                ORDER BY m.id LIMIT 30""",(after,latest,uid,uid))]
        result["incoming"]=incoming
        result["message_cursor"]=incoming[-1]["id"] if incoming else latest
    before=int(q.get("before",0))
    if q.get("view")=="notices":
        result["rows"]=[dict(r) for r in db.execute("""SELECT n.id,n.summary,strftime('%d/%m %H:%M',n.created,'localtime') AS time,i.seen FROM notices n
            JOIN notice_inbox i ON i.notice=n.id WHERE i.uid=? AND (?=0 OR n.id<?) ORDER BY n.id DESC LIMIT 50""",(uid,before,before))]
    if q.get("view")=="chat":
        peer=int(q.get("peer",0))
        people=db.execute("""WITH peers AS (
            SELECT sender AS id FROM chat_messages WHERE recipient=?
            UNION SELECT recipient FROM chat_messages WHERE sender=? AND recipient IS NOT NULL
        ) SELECT u.id,u.name,r.uid IS NULL,p.id IS NOT NULL
          FROM users u LEFT JOIN removed_users r ON r.uid=u.id LEFT JOIN peers p ON p.id=u.id
          WHERE u.id!=? AND (r.uid IS NULL OR p.id IS NOT NULL) ORDER BY u.name COLLATE NOCASE""",(uid,uid,uid))
        result["people"]=[[0,"Conversa geral",counts.get(0,0),False,True]]
        for i,name,active,history in people:
            result["people"].append([i,name if active else name+" (excluído)",counts.get(i,0),bool(active),bool(history)])
        result["avatars"]={str(i):style for i,style in db.execute("SELECT uid,style FROM profile_avatars") if style=="photo" or style in AVATARS}
        result["symbols"]=AVATARS
        result["rows"]=[dict(r) for r in db.execute("""SELECT m.id,m.sender,u.name,m.body,strftime('%d/%m %H:%M',m.created,'localtime') AS time FROM chat_messages m
            JOIN users u ON u.id=m.sender WHERE ((?=0 AND m.recipient IS NULL) OR (m.sender=? AND m.recipient=?) OR (m.sender=? AND m.recipient=?))
            AND (?=0 OR m.id<?) ORDER BY m.id DESC LIMIT 50""",(peer,uid,peer,peer,uid,before,before))]
    return result

def write(db,user,a,p):
    uid=user["id"]
    if a=="notice_read":
        changed=db.execute("UPDATE notice_inbox SET seen=1 WHERE uid=? AND notice<=? AND seen=0",(uid,int(p["last"]))).rowcount
        if changed:
            from audit import record
            record(db,user["name"],"Marcou notificações como lidas",str(changed))
    elif a=="chat_read":
        previous=db.execute("SELECT last_id FROM chat_cursor WHERE uid=? AND peer=?",(uid,int(p["peer"]))).fetchone()
        if int(p["last"])>(previous[0] if previous else 0):
            from audit import record
            record(db,user["name"],"Leu conversa","Conversa "+str(int(p["peer"]) or "geral"))
        db.execute("""INSERT INTO chat_cursor VALUES(?,?,?) ON CONFLICT(uid,peer) DO UPDATE SET last_id=max(last_id,excluded.last_id)""",(uid,int(p["peer"]),int(p["last"])))
    elif a=="chat_send":
        peer=int(p.get("peer",0))
        body=p.get("message","").strip()
        if not 1<=len(body)<=3000:raise ValueError("Escreva uma mensagem de até 3.000 caracteres.")
        if peer and (peer==uid or not db.execute("SELECT 1 FROM users WHERE id=? AND id NOT IN (SELECT uid FROM removed_users)",(peer,)).fetchone()):raise ValueError("Destinatário inválido.")
        db.execute("INSERT INTO chat_messages(sender,recipient,body) VALUES(?,?,?)",(uid,peer or None,body))
        event(db,user,a,{},peer or None)

def toolbar(csrf,uid=0,message_cursor=0):
    return f'''<div class="comm-tools" data-uid="{int(uid)}" data-message-cursor="{int(message_cursor)}" data-csrf="{escape(csrf)}"><button type="button" data-open="notices">{icon("notices")} Notificações <b data-count="alerts"></b></button>
    <button type="button" data-open="chat">{icon("chat")} Chat <b data-count="messages"></b></button>
    <dialog class="comm-panel"><header><h2></h2><button type="button" data-desktop hidden>Ativar avisos na área de trabalho</button><button type="button" data-close>Fechar</button></header>
    <div class="chat-layout"><section data-people><div class="chat-list-modes" role="group" aria-label="Lista do chat"><button type="button" data-list="threads" aria-pressed="true">Conversas</button><button type="button" data-list="contacts" aria-pressed="false">Contatos</button></div><input type="search" data-contact-search aria-label="Buscar conversa" placeholder="Buscar conversa"><div class="chat-contacts"></div></section><section class="chat-thread"><h3 data-thread-name></h3><div class="comm-feed" aria-live="off"></div>
    <div class="comm-actions"><button type="button" data-older>Ver anteriores</button><button type="button" data-new>Mais recentes</button><button type="button" data-seen>Marcar como lidas</button></div>
    <form data-compose><label>Mensagem<textarea required maxlength="3000" rows="2"></textarea></label><button>Enviar</button></form><small role="status"></small></section></div></dialog></div>'''
