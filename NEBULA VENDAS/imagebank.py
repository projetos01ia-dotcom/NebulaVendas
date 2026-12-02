"""Banco de imagens do catálogo, executado no servidor da NebulaVendas."""
import ctypes
from ctypes import wintypes
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat
import threading
import time
import unicodedata

from inventory import require
from screens import e, field, fold

INTERVAL=300
_worker_lock=threading.Lock()
_next_poll=0
_next_auto=0


class Blob(ctypes.Structure):
    _fields_=[("size",wintypes.DWORD),("data",ctypes.c_void_p)]


def protect(data,encrypt):
    """DPAPI com escopo do usuário do processo, sem UI."""
    source=ctypes.create_string_buffer(data)
    raw=Blob(len(data),ctypes.cast(source,ctypes.c_void_p))
    out=Blob()
    api=ctypes.windll.crypt32
    fn=api.CryptProtectData if encrypt else api.CryptUnprotectData
    if not fn(ctypes.byref(raw),None,None,None,None,1,ctypes.byref(out)):
        raise ValueError("O Windows não conseguiu acessar a credencial. Informe a senha novamente.")
    try:return ctypes.string_at(out.data,out.size)
    finally:ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))


@contextmanager
def network_identity(account,secret):
    if not account:
        yield
        return
    api=ctypes.windll.advapi32
    handle=wintypes.HANDLE()
    domain,sep,user=account.partition("\\")
    if not sep:user,domain=account,None
    password=protect(secret,False).decode("utf-8")
    # NEW_CREDENTIALS usa a identidade alternativa somente para acessos de rede.
    if not api.LogonUserW(user,domain,password,9,3,ctypes.byref(handle)):
        raise ValueError("O Windows não aceitou a credencial informada.")
    try:
        if not api.ImpersonateLoggedOnUser(handle):raise ValueError("Falha ao usar a conta de rede.")
        try:yield
        finally:api.RevertToSelf()
    finally:ctypes.windll.kernel32.CloseHandle(handle)


def manage(db,action,p):
    cfg=db.execute("SELECT * FROM imagebank_config WHERE id=1").fetchone()
    if action=="imagebank_sync":
        require(cfg["folder"],"Configure a pasta antes de sincronizar.")
        for kind in ("ref","variant"):
            db.execute(f"UPDATE imagebank_{kind}_jobs SET mode='new' WHERE mode='manual'")
        db.execute("UPDATE imagebank_config SET queued=1,status='Sincronização solicitada.' WHERE id=1")
        return "/siteconfig?banco=aberto"
    folder=p.get("folder","").strip()
    path=Path(folder)
    require(path.is_absolute() and not folder.startswith(("\\\\?\\","\\\\.\\")),"Informe o caminho absoluto de uma pasta local ou de rede.")
    account=p.get("account","").strip()
    secret=None
    if account:
        require(os.name=="nt" and folder.startswith("\\\\"),"Use um caminho de rede UNC para informar credenciais.")
        password=p.get("network_password","")
        if password:secret=protect(password.encode("utf-8"),True)
        elif folder==cfg["folder"] and account==cfg["account"]:secret=cfg["secret"]
        require(secret,"Informe a senha para esta pasta e conta.")
    db.execute("""UPDATE imagebank_config SET folder=?,account=?,secret=?,automatic=?,revision=revision+1,
                  queued=1,status='Pasta salva. Sincronização solicitada.' WHERE id=1""",
               (folder,account,secret,"automatic" in p))
    return "/siteconfig?banco=aberto"


def page(s):
    cfg=s.c.execute("SELECT * FROM imagebank_config WHERE id=1").fetchone()
    fields=field("folder","Caminho da pasta no servidor",extra=f'value="{e(cfg["folder"])}" placeholder="D:\\Fotos ou \\\\servidor\\fotos"')
    fields+=field("account","Conta de rede (opcional)",optional=True,extra=f'value="{e(cfg["account"])}" placeholder="DOMÍNIO\\usuário" autocomplete="off"')
    fields+=field("network_password","Senha da rede", "password",True,extra='autocomplete="new-password" placeholder="Deixe vazia para manter a credencial atual"')
    fields+=f'<label><input type="checkbox" name="automatic" {"checked" if cfg["automatic"] else ""}> Verificar automaticamente a cada 5 minutos</label>'
    body='<p>Use 3749.jpg para a referência e 2076-CB42.jpg para a cor. A busca inclui todas as subpastas. Uma pasta com o código da referência também pode conter a foto principal (principal.jpg) e arquivos nomeados pela cor (CB42.jpg). Na falta da foto principal da cor, o sistema procura versões como 20462-CB22_B.jpg. Cadastros individuais entram na busca automaticamente. Para itens da planilha, clique em Sincronizar agora.</p>'
    body+=s.form("imagebank_config",fields,"Salvar pasta")
    if cfg["folder"]:
        body+=s.form("imagebank_sync","","Sincronizar agora")
        info=progress(s.c)
        body+=f'<div class="imagebank-progress"><progress aria-label="Sincronização das fotos" max="100"></progress><p role="status">{e(info["status"])}</p><small>Última verificação: <span>{e(cfg["checked"] or "aguardando")}</span></small></div>'
    result=fold("Banco de imagens",body)
    return result.replace("<details ","<details open ",1) if s.q.get("banco")=="aberto" else result

def progress(db):
    row=db.execute("""SELECT phase,done,total,status,checked,queued FROM imagebank_progress
        JOIN imagebank_config USING(id) WHERE id=1""").fetchone()
    return dict(row)


def key(name):
    normalized=unicodedata.normalize("NFKC",name).casefold().strip()
    return re.sub(r"[\s_.\-‐‑‒–—]+"," ",normalized).strip()


def file_index(folder,refs,colors,inaccessible):
    found={}
    root=Path(folder)
    # Preserve the UNC root separator and carry the nearest catalog folder context.
    pending=[(root,None,None)]
    while pending:
        directory,ref,color=pending.pop()
        dirname=key(directory.name)
        if ref and dirname in colors.get(ref,()):
            color=dirname
        elif dirname in refs:
            ref,color=dirname,None
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    path=directory/entry.name
                    try:
                        is_dir=entry.is_dir(follow_symlinks=False)
                        if not is_dir and path.suffix.casefold() not in (".jpg",".jpeg",".png"):continue
                        meta=entry.stat(follow_symlinks=False)
                    except OSError:
                        inaccessible.append(path)
                        continue
                    if stat.S_ISLNK(meta.st_mode) or getattr(meta,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT:continue
                    if is_dir:
                        pending.append((path,ref,color))
                    elif stat.S_ISREG(meta.st_mode):
                        stem=key(path.stem)
                        alias=stem
                        contextual=False
                        if ref:
                            # A short color code is meaningful only inside its reference folder.
                            base=re.sub(r"_[a-z]$","",path.stem,flags=re.I)
                            if key(base) in colors.get(ref,()):
                                alias=ref+" "+stem
                                contextual=True
                            elif dirname==(color or ref) and stem in ("principal","capa","geral","frente"):
                                alias=ref+" "+color if color else ref
                                contextual=True
                        found.setdefault((alias,contextual),[]).append(path)
        except OSError:
            if directory==root:raise
            inaccessible.append(directory)
    return found


def synchronize(db,cfg,targeted=False):
    jobs=[]
    identities={}
    targets={}
    refs=set()
    colors={}
    inaccessible=[]
    for table,sql in (("refs","SELECT id,code,NULL FROM refs"),("variants","SELECT v.id,r.code,v.color FROM variants v JOIN refs r ON r.id=v.ref WHERE trim(v.color)!=''")):
        kind="ref" if table=="refs" else "variant"
        modes=dict(db.execute(f"SELECT target,mode FROM imagebank_{kind}_jobs"))
        for target,reference,color in db.execute(sql):
            if table=="refs":
                refs.add(key(reference))
                colors.setdefault(key(reference),set()).add("1i")
                name=reference
            else:
                colors.setdefault(key(reference),set()).add(key(color))
                name=reference+" "+color
            identities.setdefault(key(name),set()).add((table,name.casefold()))
            mode=modes.get(target)
            if mode=="manual" or (targeted and mode!="new"):continue
            if mode=="new":jobs.append((kind,target))
            targets.setdefault(key(name),[]).append((table,target,name.casefold()))
    updated=missing=duplicates=invalid=0
    missing_names=[]
    conflicting_names=[]
    with network_identity(cfg["account"],cfg["secret"]):
        found=file_index(cfg["folder"],refs,colors,inaccessible) if targets else {}
    total=len(targets)
    last_update=0
    for done,(name,entries) in enumerate(targets.items()):
        if time.monotonic()-last_update>=0.4:
            with db:db.execute("UPDATE imagebank_progress SET phase='match',done=?,total=? WHERE id=1",(done,total))
            last_update=time.monotonic()
        paths=found.get((name,False)) or found.get((name,True),[])
        photo_name=name
        if not paths and entries[0][0]=="refs":
            photo_name=name+" 1i"
            if any(table=="refs" for table,_ in identities.get(photo_name,())):
                photo_name=None
            if photo_name:
                paths=found.get((photo_name,False)) or found.get((photo_name,True),[])
        if not paths and photo_name:
            # Prefer the primary photo, then named alternate views in letter order.
            for letter in "abcdefghijklmnopqrstuvwxyz":
                alternate=photo_name+" "+letter
                if alternate in identities:continue
                paths=[p for p in (found.get((alternate,False)) or found.get((alternate,True),())) if p.stem.casefold().endswith("_"+letter)]
                if paths:break
        if not paths:
            missing+=1
            if len(missing_names)<12:missing_names.append(entries[0][2].upper())
            continue
        if len(identities[name])!=1:
            duplicates+=1
            if len(conflicting_names)<12:conflicting_names.append(entries[0][2].upper())
            continue
        try:
            with network_identity(cfg["account"],cfg["secret"]):
                path=paths[0]
                with path.open("rb") as source:data=source.read(2_000_001)
                conflict=False
                for path in paths[1:]:
                    with path.open("rb") as source:copy=source.read(2_000_001)
                    if data!=copy:
                        conflict=True
                        break
                if conflict:
                    duplicates+=1
                    if len(conflicting_names)<12:conflicting_names.append(entries[0][2].upper())
                    continue
        except OSError:
            inaccessible.append(path)
            continue
        if len(data)>2_000_000 or not data.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8\xff")):
            invalid+=1
            continue
        digest=hashlib.sha256(data).hexdigest()
        # A conexão SQLite deve operar com a identidade do serviço.
        # A gravação curta não mantém uma transação durante a leitura das fotos.
        for table,target,raw in entries:
            mapping="imagebank_"+table
            with db:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("SELECT revision FROM imagebank_config").fetchone()[0]!=cfg["revision"]:return
                identity="code" if table=="refs" else "(SELECT code FROM refs WHERE id=variants.ref)||' '||color"
                current=db.execute(f"SELECT photo IS NOT NULL,({identity}) idname FROM {table} WHERE id=?",(target,)).fetchone()
                if not current or current[1].casefold()!=raw:continue
                managed=db.execute(f"SELECT digest FROM {mapping} WHERE target=?",(target,)).fetchone()
                if current[0] and (not managed or managed[0]==digest):continue
                db.execute(f"UPDATE {table} SET photo=? WHERE id=?",(data,target))
                db.execute(f"INSERT OR REPLACE INTO {mapping} VALUES(?,?)",(target,digest))
                updated+=1
    with db:
        if db.execute("SELECT revision FROM imagebank_config").fetchone()[0]!=cfg["revision"]:return
        for kind in ("ref","variant"):
            db.executemany(f"DELETE FROM imagebank_{kind}_jobs WHERE target=? AND mode='new'",((target,) for k,target in jobs if k==kind))
        db.execute("UPDATE imagebank_progress SET phase='done',done=?,total=? WHERE id=1",(total,total))
    warning=f" · {len(inaccessible)} caminho(s) sem leitura (primeiro: {inaccessible[0]})" if inaccessible else ""
    details=""
    if missing_names:details+=" Sem arquivo correspondente: "+", ".join(missing_names)+"."
    if conflicting_names:details+=" Confira as correspondências ambíguas: "+", ".join(conflicting_names)+"."
    return f"{updated} vínculo(s) atualizado(s) · {missing} nome(s) sem arquivo · {duplicates} ambíguo(s) · {invalid} arquivo(s) inválido(s) ou acima de 2 MB.{details}{warning}"


def run(connect,automatic_due):
    try:
        with closing(connect()) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                cfg=db.execute("SELECT * FROM imagebank_config WHERE id=1").fetchone()
                if not cfg["folder"]:return
                full=cfg["queued"] or automatic_due and cfg["automatic"]
                if not full and not any(db.execute(f"SELECT 1 FROM imagebank_{kind}_jobs WHERE mode='new' LIMIT 1").fetchone() for kind in ("ref","variant")):return
                db.execute("UPDATE imagebank_progress SET phase='scan',done=0,total=0 WHERE id=1")
                db.execute("UPDATE imagebank_config SET queued=0,status='Verificando a pasta…' WHERE revision=?",(cfg["revision"],))
            try:status=synchronize(db,cfg,targeted=not full)
            except (OSError,ValueError) as error:
                global _next_poll
                _next_poll=time.monotonic()+30
                with db:db.execute("UPDATE imagebank_progress SET phase='error' WHERE id=1")
                if isinstance(error,OSError):
                    status=f"Falha ao ler {error.filename or cfg['folder']}: {error.strerror or 'erro de leitura'}"
                    if getattr(error,"winerror",None):status+=f" (Windows {error.winerror})"
                else:status=str(error)
            if status:
                with db:db.execute("UPDATE imagebank_config SET status=?,checked=datetime('now','localtime') WHERE revision=?",(status,cfg["revision"]))
    finally:_worker_lock.release()


def schedule(connect):
    global _next_poll,_next_auto
    now=time.monotonic()
    if now<_next_poll or not _worker_lock.acquire(False):return
    _next_poll=now+3
    due=now>=_next_auto
    if due:_next_auto=now+INTERVAL
    threading.Thread(target=run,args=(connect,due),daemon=True,name="banco-imagens").start()
