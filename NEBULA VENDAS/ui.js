function showSelectedFile(input) {
  const name = input.closest(".file-picker")?.querySelector(".file-picker-name");
  if (name) name.textContent = input.files[0]?.name || "Nenhum arquivo selecionado";
}
document.addEventListener("change", event => {
  if (event.target.matches("input[data-upload]")) showSelectedFile(event.target);
});
document.addEventListener("reset", event => {
  requestAnimationFrame(() => event.target.querySelectorAll("input[data-upload]").forEach(showSelectedFile));
});
window.addEventListener("pageshow", () => document.querySelectorAll("input[data-upload]").forEach(showSelectedFile));

document.addEventListener("click", event => {
  if (event.target.closest("[data-back]")) history.back();
});
const normalize = text => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase().trim();
for (const picker of document.querySelectorAll(".ref-picker")) {
  const search = picker.querySelector("[data-ref-search]");
  const list = picker.querySelector(".matches");
  const select = picker.querySelector("select");
  const groups = Array.from(select.querySelectorAll("optgroup"));
  const placeholder = select.options[0];
  search.required = true;

  function resetVariant() {
    select.replaceChildren(placeholder);
    placeholder.textContent = "Escolha a referência primeiro";
    select.value = "";
  }

  function choose(group) {
    search.value = group.label;
    list.replaceChildren();
    placeholder.textContent = "Selecione a cor e o tamanho";
    select.replaceChildren(placeholder, group);
    select.selectedIndex = group.children.length === 1 ? 1 : 0;
    select.focus();
  }

  function showResults() {
    resetVariant();
    list.replaceChildren();
    const term = normalize(search.value);
    const matches = groups.filter(group => normalize(group.label).includes(term));
    if (!matches.length) {
      list.textContent = "Nenhuma referência com variações encontrada.";
      return;
    }
    for (const group of matches.slice(0, 12)) {
      const result = document.createElement("button");
      result.type = "button";
      result.textContent = group.label;
      result.addEventListener("click", () => choose(group));
      list.append(result);
    }
    if (matches.length > 12) list.append("Digite mais caracteres para refinar a busca.");
  }

  resetVariant();
  search.addEventListener("focus", showResults);
  search.addEventListener("input", showResults);
  search.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === "ArrowDown") {
      event.preventDefault();
      const first = list.querySelector("button");
      if (event.key === "Enter") first?.click();
      else first?.focus();
    }
    if (event.key === "Escape") list.replaceChildren();
  });
  picker.addEventListener("focusout", event => {
    if (!picker.contains(event.relatedTarget)) list.replaceChildren();
  });
}
document.addEventListener("submit", async event => {
  const form = event.target;
  if (form.dataset.confirm && !confirm(form.dataset.confirm)) {
    event.preventDefault();
    return;
  }
  const uploads=Array.from(form.querySelectorAll("[data-upload]")).filter(input=>input.files.length);
  if (!uploads.length) return;
  event.preventDefault();
  if(form.dataset.reading)return;
  form.dataset.reading="true";
  try {
    const inputs=[];
    for(const input of uploads){
      const file=input.files[0];
      const limit=["image","banner","logo"].includes(input.dataset.upload)?2000000:8000000;
      if(file.size>limit)throw new Error("O limite para "+file.name+" é "+(limit/1000000)+" MB.");
      const value=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(",")[1]);
        reader.onerror=()=>reject(new Error("Falha ao ler o arquivo."));
        reader.readAsDataURL(file);
      });
      const encoded=document.createElement("input");
      encoded.type="hidden";encoded.name=input.dataset.upload;encoded.value=value;inputs.push(encoded);
    }
    form.append(...inputs);
    HTMLFormElement.prototype.submit.call(form);
  } catch(error){alert(error.message)} finally {delete form.dataset.reading}

});

for (const stockMenu of document.querySelectorAll("[data-module]")) {
  const key = `aurora.${stockMenu.dataset.module}.aberto`;
  try {
    stockMenu.open = sessionStorage.getItem(key) === "1";
    stockMenu.addEventListener("toggle", () => {
      sessionStorage.setItem(key, stockMenu.open ? "1" : "0");
    });
  } catch {
    // O controle nativo continua disponível com o armazenamento desativado.
  }
}


const railToggle = document.getElementById("sidebar-toggle");
if (railToggle) {
  const flyout=document.createElement("section");
  flyout.className="rail-flyout";
  flyout.id="rail-flyout";
  flyout.hidden=true;
  document.body.append(flyout);
  const reducedMotion=matchMedia("(prefers-reduced-motion: reduce)");
  let anchor=null, closeTimer, motion;
  function releaseAnchor() {
    if (!anchor) return;
    anchor.removeAttribute("data-flyout-open");
    anchor.removeAttribute("aria-controls");
    if(anchor.matches("summary"))anchor.removeAttribute("aria-expanded");
    anchor=null;
  }
  function closeFlyout() {
    clearTimeout(closeTimer);
    if(!anchor)return;
    releaseAnchor();
    const startOpacity=getComputedStyle(flyout).opacity;
    motion?.cancel();
    flyout.inert=true;
    const hide=()=>{
      flyout.hidden=true;
      flyout.replaceChildren();
    };
    if(reducedMotion.matches){hide();return;}
    motion=flyout.animate([
      {opacity:startOpacity,transform:"none"},
      {opacity:0,transform:"translateX(-4px) scale(.985)"}
    ],{duration:130,easing:"ease-out",fill:"forwards"});
    const closing=motion;
    closing.onfinish=()=>{if(motion===closing && !anchor)hide();};
  }
  function positionFlyout() {
    if(!anchor)return;
    const rect=anchor.getBoundingClientRect();
    flyout.style.left=rect.right-1+"px";
    flyout.style.maxWidth=Math.max(0,innerWidth-rect.right-8)+"px";
    flyout.style.top=Math.max(8,Math.min(rect.top,innerHeight-flyout.offsetHeight-8))+"px";
  }
  function showFlyout(trigger) {
    if(!document.body.classList.contains("rail-small"))return;
    clearTimeout(closeTimer);
    if(anchor===trigger)return;
    const previousTop=flyout.hidden ? null : flyout.getBoundingClientRect().top;
    motion?.cancel();
    motion=null;
    releaseAnchor();
    flyout.replaceChildren();
    flyout.inert=false;
    anchor=trigger;
    const heading=document.createElement("strong");
    heading.textContent=trigger.getAttribute("aria-label") || trigger.title;
    flyout.setAttribute("aria-label",heading.textContent);
    if(trigger.matches("a")) {
      const link=trigger.cloneNode(true);
      link.removeAttribute("title");
      flyout.append(link);
    } else {
      trigger.setAttribute("aria-expanded","true");
      flyout.append(heading);
      for(const child of trigger.parentElement.children) {
        if(child!==trigger)flyout.append(child.cloneNode(true));
      }
    }
    trigger.setAttribute("aria-controls",flyout.id);
    trigger.dataset.flyoutOpen="";
    flyout.hidden=false;
    positionFlyout();
    if(!reducedMotion.matches){
      const dy=previousTop===null ? 0 : Math.max(-14,Math.min(14,previousTop-flyout.offsetTop));
      motion=flyout.animate([
        {opacity:previousTop===null ? 0 : .78,transform:`translate(-4px,${dy}px) scale(.975)`},
        {opacity:1,transform:"none"}
      ],{duration:210,easing:"cubic-bezier(.2,.75,.25,1)"});
    }
  }
  function leaveFlyout() {
    clearTimeout(closeTimer);
    closeTimer=setTimeout(()=>{
      if(!flyout.matches(":hover") && !anchor?.matches(":hover") && !flyout.contains(document.activeElement))closeFlyout();
    },180);
  }
  const triggers=document.querySelectorAll("#side-menu > nav > a, [data-module] > summary, .account summary");
  for(const trigger of triggers) {
    trigger.addEventListener("pointerenter",event=>{if(event.pointerType!=="touch")showFlyout(trigger);});
    trigger.addEventListener("pointerleave",leaveFlyout);
    trigger.addEventListener("click",event=>{
      if(!trigger.matches("summary") || !document.body.classList.contains("rail-small"))return;
      event.preventDefault();showFlyout(trigger);
      if(event.detail===0)flyout.querySelector("a,button")?.focus();
    });
    trigger.addEventListener("keydown",event=>{
      if(event.key==="ArrowRight" && document.body.classList.contains("rail-small")){
        event.preventDefault();showFlyout(trigger);flyout.querySelector("a,button")?.focus();
      }
    });
  }
  flyout.addEventListener("pointerenter",()=>clearTimeout(closeTimer));
  flyout.addEventListener("pointerleave",leaveFlyout);
  for(const type of ["pointerdown","focusin"])document.addEventListener(type,event=>{
    if(anchor && !anchor.contains(event.target) && !flyout.contains(event.target))closeFlyout();
  });
  document.addEventListener("keydown",event=>{
    if(anchor && event.key==="Escape"){const previous=anchor;closeFlyout();previous.focus();}
  });
  window.addEventListener("resize",positionFlyout);
  document.getElementById("side-menu").addEventListener("scroll",closeFlyout);
  function setRail(compact, save) {
    closeFlyout();
    document.body.classList.toggle("rail-small", compact);
    railToggle.setAttribute("aria-expanded", String(!compact));
    const label = compact ? "Expandir menu" : "Minimizar menu";
    railToggle.setAttribute("aria-label", label);
    railToggle.title = label;
    if (save) {
      try { localStorage.setItem("aurora.menu.compacto", String(compact)); } catch {}
    }
  }
  let compact = matchMedia("(max-width: 800px)").matches;
  try {
    const stored = localStorage.getItem("aurora.menu.compacto");
    if (stored !== null) compact = stored === "true";
  } catch {}
  setRail(compact, false);
  railToggle.addEventListener("click", () => setRail(!document.body.classList.contains("rail-small"), true));

}

for (const form of document.querySelectorAll("form[data-finish]")) {
  const dialog = form.querySelector("dialog");
  const password = dialog.querySelector('input[name="pw"]');
  form.addEventListener("submit", event => {
    if (dialog.open) return;
    event.preventDefault();
    password.disabled = false;
    dialog.showModal();
    password.focus();
  });
  dialog.querySelector("[data-cancel-finish]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    password.value = "";
    password.disabled = true;
  });
}

const comm = document.querySelector(".comm-tools");
if (comm) {
  const panel = comm.querySelector("dialog");
  const feed = panel.querySelector(".comm-feed");
  const people = panel.querySelector(".chat-contacts");
  const search = panel.querySelector("[data-contact-search]");
  const heading = panel.querySelector("[data-thread-name]");
  let listMode="threads";
  let contacts = [], avatars = {}, symbols = {}, renderedContacts = "";
  function renderContacts() {
    const signature=JSON.stringify([contacts,avatars,peer,search.value,listMode]);
    if(signature===renderedContacts)return;
    renderedContacts=signature;
    const buttons=contacts.filter(([id,name,,active,history])=>
      (listMode==="contacts" ? active : history || String(id)===peer) && normalize(name).includes(normalize(search.value))).map(([id,name,count])=>{
      const button=document.createElement("button");
      button.type="button"; button.dataset.peer=id;
      button.setAttribute("aria-pressed",String(String(id)===peer));
      const avatar=document.createElement("i");
      avatar.textContent=name.trim().slice(0,2).toLocaleUpperCase();
      const style=avatars[id];
      if(style==="photo" || style?.startsWith("portrait-")){const photo=document.createElement("img");photo.src=style==="photo" ? "/avatar?id="+id : "/retrato?tipo="+encodeURIComponent(style);photo.alt="";avatar.replaceChildren(photo);}
      else if(style && style!=="initials")avatar.textContent=symbols[style];
      const label=document.createElement("span");
      label.textContent=name;
      button.append(avatar,label);
      if(count){const badge=document.createElement("b");badge.textContent=count;button.append(badge);}
      return button;
    });
    people.replaceChildren(...buttons);
    if (!buttons.length) people.textContent=listMode==="contacts" ? "Nenhum contato encontrado." : "Nenhuma conversa encontrada.";
    heading.textContent=contacts.find(([id])=>String(id)===peer)?.[1] || "Conversa geral";
  }
  function setListMode(mode) {
    listMode=mode;
    search.value="";
    search.placeholder=mode==="contacts" ? "Buscar contato" : "Buscar conversa";
    search.setAttribute("aria-label",search.placeholder);
    for(const button of panel.querySelectorAll("[data-list]"))
      button.setAttribute("aria-pressed",String(button.dataset.list===mode));
    renderContacts();
  }
  for(const button of panel.querySelectorAll("[data-list]"))button.onclick=()=>{
    setListMode(button.dataset.list);
    search.focus();
  };
  search.oninput=renderContacts;
  const compose = panel.querySelector("[data-compose]");
  const status = panel.querySelector('[role="status"]');
  const drafts = new Map();
  let view = "", peer = "0", before = 0, latest = 0, oldest = 0, request = 0;
  const cursorKey="nebula-chat-cursor-"+comm.dataset.csrf;
  let cursor=Number(comm.dataset.messageCursor);
  try {
    const saved=sessionStorage.getItem(cursorKey);
    if(saved!==null) cursor=Math.min(cursor,Number(saved)||0);
  } catch {}
  const desktop=panel.querySelector("[data-desktop]");
  const supportsDesktop=window.isSecureContext && "Notification" in window;
  const queue=[];
  const balloon=document.createElement("button");
  balloon.type="button";
  balloon.className="chat-balloon";
  balloon.hidden=true;
  balloon.setAttribute("aria-live","polite");
  document.body.append(balloon);
  let timer;
  function openMessage(message) {
    window.focus();
    drafts.set(peer,compose.querySelector("textarea").value);
    peer=String(message.peer);
    setListMode("threads");
    compose.querySelector("textarea").value=drafts.get(peer)||"";
    comm.querySelector('[data-open="chat"]').click();
    compose.querySelector("textarea").focus();
  }
  function displayNext() {
    if(!balloon.hidden || document.hidden || !queue.length)return;
    const message=queue.shift();
    const title=document.createElement("strong"), preview=document.createElement("span");
    title.textContent=message.peer ? message.name : message.name+" · Conversa geral";
    preview.textContent=message.preview;
    balloon.replaceChildren(title,preview);
    (document.querySelector("dialog:modal:last-of-type") || document.body).append(balloon);
    balloon.hidden=false;
    function dismiss() {
      clearTimeout(timer);
      balloon.hidden=true;
      displayNext();
    }
    balloon.onclick=()=>{openMessage(message);dismiss();};
    timer=setTimeout(dismiss,6500);
  }
  function notify(message) {
    if(document.hidden && supportsDesktop && Notification.permission==="granted"){
      try {
        const notice=new Notification(message.peer ? message.name : message.name+" · Conversa geral",
          {body:message.preview,tag:"nebula-chat-"+comm.dataset.uid+"-"+message.id});
        notice.onclick=()=>{notice.close();openMessage(message);};
        return;
      } catch {}
    }
    queue.push(message);
    displayNext();
  }
  desktop.onclick=async()=>{
    try {
      const permission=await Notification.requestPermission();
      desktop.hidden=permission!=="default";
      status.textContent=permission==="granted" ? "Avisos na área de trabalho ativados." : "Os avisos continuam disponíveis dentro do sistema.";
    } catch {status.textContent="O navegador permite avisos apenas dentro do sistema.";}
  };
  async function post(action, fields) {
    const response = await fetch("/comunicacao", {method:"POST", body:new URLSearchParams({action, csrf:comm.dataset.csrf, ...fields})});
    if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) throw Error();
  }
  async function refresh() {
    const current = ++request;
    try {
      const response = await fetch("/comunicacao?" + new URLSearchParams({view, peer, before, after_message:cursor}));
      const data = await response.json();
      if (current !== request) return;
      for(const message of data.incoming) notify(message);
      cursor=data.message_cursor;
      try {sessionStorage.setItem(cursorKey,String(cursor));} catch {}
      for (const badge of comm.querySelectorAll("[data-count]")) badge.textContent = data[badge.dataset.count] || "";
      if (!view) return;
      if (view === "chat") {
        contacts=data.people; avatars=data.avatars; symbols=data.symbols; renderContacts();
      }
      const rows = data.rows;
      const stick = !feed.childElementCount || feed.scrollHeight-feed.scrollTop-feed.clientHeight < 20;
      const previousScroll = feed.scrollTop;
      latest = rows[0]?.id || 0;
      oldest = rows.at(-1)?.id || 0;
      const chat = view === "chat";
      const items = (chat ? [...rows].reverse() : rows).map(row => {
        const item = document.createElement("article");
        const meta = document.createElement("small");
        meta.textContent = chat ? row.name+" · "+row.time : row.time + (row.seen ? "" : " · Nova");
        const message = document.createElement("p");
        message.textContent = chat ? row.body : row.summary;
        if(chat) item.className=String(row.sender)===comm.dataset.uid ? "bubble mine" : "bubble";
        item.append(meta,message);
        return item;
      });
      feed.replaceChildren(...items);
      if (!items.length) feed.textContent = chat ? "Nenhuma mensagem nesta conversa." : "Nenhuma notificação.";
      feed.scrollTop = chat && stick ? feed.scrollHeight : previousScroll;
      comm.querySelector("[data-older]").hidden = rows.length < 50;
      comm.querySelector("[data-new]").hidden = !before;
      comm.querySelector("[data-seen]").hidden = chat || !data.alerts || !latest;
      if (!document.hidden && chat && !before && latest && data.people.some(([id,,count]) => String(id)===peer && count)) await post("chat_read",{peer,last:latest});
    } catch { if (current===request && panel.open) status.textContent = "Não foi possível atualizar. Confira sua sessão."; }
  }
  for (const button of comm.querySelectorAll("[data-open]")) button.addEventListener("click", () => {
    view=button.dataset.open; before=0; status.textContent=""; feed.replaceChildren();
    const chat=view==="chat";
    desktop.hidden=!chat || !supportsDesktop || Notification.permission!=="default";
    panel.classList.toggle("chat-open",chat); heading.hidden=!chat;
    compose.hidden=!chat; comm.querySelector("[data-people]").hidden=!chat;
    panel.querySelector("h2").textContent=chat ? "Chat da equipe" : "Notificações";
    comm.querySelectorAll(".comm-actions button").forEach(b=>b.hidden=true);
    if(!panel.open) panel.showModal();
    refresh();
  });
  comm.querySelector("[data-close]").onclick=()=>panel.close();
  panel.addEventListener("close",()=>{ view=""; refresh(); });
  people.onclick=event=>{const target=event.target.closest("[data-peer]"); if(!target || compose.querySelector("button").disabled)return;
    drafts.set(peer,compose.querySelector("textarea").value); peer=target.dataset.peer; setListMode("threads"); compose.querySelector("textarea").value=drafts.get(peer)||""; before=0; feed.replaceChildren(); compose.querySelector("textarea").focus(); refresh(); };
  comm.querySelector("[data-older]").onclick=()=>{ before=oldest; feed.replaceChildren(); refresh(); };
  comm.querySelector("[data-new]").onclick=()=>{ before=0; feed.replaceChildren(); refresh(); };
  comm.querySelector("[data-seen]").onclick=async()=>{ try { await post("notice_read",{last:latest}); refresh(); } catch {status.textContent="Falha ao marcar notificações."; } };
  compose.onsubmit=async event=>{
    event.preventDefault();
    const input=compose.querySelector("textarea"), send=compose.querySelector("button");
    if (!input.value.trim() || send.disabled) return;
    send.disabled=true; input.readOnly=true;
    try { await post("chat_send",{peer,message:input.value}); input.value=""; drafts.delete(peer); before=0; feed.replaceChildren(); status.textContent="Mensagem enviada."; await refresh(); }
    catch {status.textContent="Falha no envio. Confira a conexão antes de tentar novamente."; }
    finally { send.disabled=false; input.readOnly=false; }
  };
  refresh();
  setInterval(()=>{if (!document.hidden || (supportsDesktop && Notification.permission==="granted")) refresh();},5000);
  document.addEventListener("visibilitychange",()=>{if (!document.hidden){displayNext();refresh();}});
}

const reportWindow = document.getElementById("report-window");
if (reportWindow) {
  const form = reportWindow.querySelector("form");
  const openReport = button => {
    reportWindow.querySelector("h2").textContent = button.querySelector("strong").textContent;
    if (form) {
      form.reset();
      form.elements.model.value = button.dataset.report;
      form.elements.author.required = button.dataset.report === "author";
      form.elements.author.options[0].textContent = form.elements.author.required ? "Selecione um usuário" : "Todos";
      const defaults = JSON.parse(button.dataset.defaults);
      for (const input of form.querySelectorAll(".report-fields [name]")) {
        const sales=["sales_revenue","sales_products"].includes(button.dataset.report);
        const stock=["stock","movements","valuation"].includes(button.dataset.report);
        input.disabled=stock && !["supplier","ref","color","size","price","chart"].includes(input.name);
        if(sales)input.disabled=!["start","end","ref","chart"].includes(input.name);
        if(["start","end"].includes(input.name)){
          const valuation=button.dataset.report==="valuation";
          if(valuation)input.disabled=false;
          input.closest("label").firstChild.textContent=(sales ? "Venda" : valuation ? "Entrada" : "Abertura")+(input.name==="start" ? " a partir de" : " até");
        }
        input.closest("label").hidden=input.disabled;
        if (input.type === "checkbox") input.checked = defaults[input.name] ?? true;
        else input.value = defaults[input.name] ?? "";
      }
    }
    reportWindow.showModal();
  };
  for (const button of document.querySelectorAll("button.report-launch[data-report]")) {
    button.addEventListener("click", () => openReport(button));
    if (button.dataset.report === reportWindow.dataset.initial) openReport(button);
  }
  reportWindow.querySelector("[data-close-report]").onclick = () => reportWindow.close();
}

const recordWindow = document.querySelector(".record-window");
if (recordWindow) {
  const launcher = recordWindow.previousElementSibling;
  recordWindow.showModal();
  const anchor = document.getElementById(location.hash.slice(1));
  if (anchor && recordWindow.contains(anchor)) anchor.scrollIntoView({block:"nearest"});
  recordWindow.querySelector("[data-record-close]").onclick = () => recordWindow.close();
  recordWindow.addEventListener("close", () => {
    const url = new URL(location.href);
    for (const key of ["id","grupo","ref","sku","produto","usuario","cliente","pedido","parcela"]) url.searchParams.delete(key);
    url.hash = "";
    history.replaceState(null,"",url);
    launcher?.focus();
  });
}

const loginForm = document.querySelector("[data-login]");
if (loginForm) {
  loginForm.addEventListener("submit", async event => {
    event.preventDefault();
    const button = loginForm.querySelector("button");
    if (button.disabled) return;
    const error = loginForm.querySelector("[data-login-error]");
    error.hidden = true;
    button.disabled = true;
    try {
      const response = await fetch(loginForm.action, {
        method:"POST", headers:{Accept:"application/json"},
        body:new URLSearchParams(new FormData(loginForm))
      });
      if (!response.ok) {
        const page = new DOMParser().parseFromString(await response.text(),"text/html");
        throw new Error(page.querySelector("main p")?.textContent || "Confira os dados e tente novamente.");
      }
      if (!(await response.json()).success) throw new Error("Confira os dados e tente novamente.");
    } catch (failure) {
      error.textContent = failure instanceof TypeError ? "Falha de conexão. Tente novamente." : failure.message;
      error.hidden = false;
      button.disabled = false;
      loginForm.elements.pw.focus();
      return;
    }

    const layout = loginForm.closest(".login-layout");
    const brand = layout.querySelector(".login-brand-stage");
    const loading = layout.querySelector(".login-loading");
    const reduced = matchMedia("(prefers-reduced-motion:reduce)").matches;
    const shift = (layout.offsetHeight-brand.offsetHeight)/2 - 20;
    layout.style.setProperty("--login-shift",shift+"px");
    loginForm.closest(".login-card").inert = true;
    loading.hidden = false;
    layout.classList.add("entering");
    try {
      await loading.querySelector("i").animate(
        [{transform:"scaleX(0)"},{transform:"scaleX(1)"}],
        {duration:reduced ? 200 : 1250,delay:reduced ? 0 : 430,easing:"ease-in-out",fill:"both"}
      ).finished;
    } finally {
      location.replace("/inicio");
    }
  });
}

const purgeAll = document.querySelector("[data-purge-all]");
if (purgeAll) {
  const choices = Array.from(purgeAll.form.querySelectorAll('input[type="checkbox"][name]'));
  purgeAll.onchange = () => choices.forEach(input => { input.checked = purgeAll.checked; });
  choices.forEach(input => input.addEventListener("change", () => {
    purgeAll.checked = choices.every(choice => choice.checked);
    purgeAll.indeterminate = !purgeAll.checked && choices.some(choice => choice.checked);
  }));
}

const shopGallery=document.getElementById("shop-gallery");
if(shopGallery){
  document.addEventListener("click",event=>{
    const launcher=event.target.closest(".shop-gallery-open");
    if(launcher){
      const product=launcher.closest(".shop-tile").querySelector("details");
      shopGallery.querySelector("h2").textContent=product.querySelector("h3").textContent;
      const options=Array.from(product.querySelectorAll(".shop-option"),option=>option.cloneNode(true));
      shopGallery.querySelector(".shop-gallery-grid").replaceChildren(...options);
      shopGallery.showModal();
    }
    const first=event.target.closest("[data-first-unit]");
    if(first){
      const dialog=document.getElementById("shop-customer");
      const unit=dialog.querySelector('[name="unit"]');
      if(unit)unit.value=first.dataset.firstUnit;
      dialog.showModal();
    }
    event.target.closest("[data-shop-close]")?.closest("dialog").close();
  });
}

{
  const help = document.querySelector("#builder-help");
  if (help) {
    document.querySelector("#builder-help-open").onclick = () => help.showModal();
    help.querySelector("[data-help-close]").onclick = () => help.close();
  }
  const form = document.querySelector("#report-builder");
  if (form) {
    const el = id => form.querySelector("#rb-" + id);
    const sources = JSON.parse(form.dataset.sources);
    const initial = JSON.parse(form.dataset.initial);
    const option = (select, value, text) => select.add(new Option(text, value));
    const pairs = () => sources[el("source").value].fields.map(([name,kind],i) => ({id:"c"+i,name,kind}));
    function checkbox(parent, item, checked) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = item.id;
      input.checked = checked;
      label.append(input, item.name);
      parent.append(label);
      return input;
    }
    function chartChoice(item,cfg) {
      const container=document.createElement("div");
      el("charts").append(container);
      const enabled=checkbox(container,item,!!cfg.charts?.includes(item.id));
      const measure=document.createElement("select");
      measure.setAttribute("aria-label","Indicador por "+item.name);
      option(measure,"","Usar indicador da tabela");
      option(measure,"count","Quantidade de registros");
      for (const f of pairs()) {
        for(const [key,text] of [["distinct","Contagem distinta"],["sum","Soma"],["avg","Média"],["min","Mínimo"],["max","Máximo"]]){
          if(key==="distinct" || ["number","money"].includes(f.kind)) option(measure,key+":"+f.id,text+" · "+f.name);
        }
      }
      container.append(measure);
      const stored=cfg.chartMetrics?.[item.id];
      if(stored) measure.value=stored.metric==="count" ? "count" : stored.calc+":"+stored.metric;
      measure.hidden=!enabled.checked;
      enabled.onchange=()=>{measure.hidden=!enabled.checked;};
    }
    const operators = {contains:"contém",eq:"igual a",ne:"diferente de",ge:"a partir de",le:"até",empty:"está vazio",filled:"está preenchido"};
    function addRule(rule={}) {
      const row = document.createElement("div");
      row.className = "rb-rule";
      const field = document.createElement("select"), op = document.createElement("select"), value = document.createElement("input");
      const remove = document.createElement("button");
      for (const item of pairs()) option(field,item.id,item.name);
      if (rule.field) field.value = rule.field;
      function configure() {
        const kind = pairs()[field.selectedIndex].kind;
        value.type = kind==="date" ? "date" : ["number","money"].includes(kind) ? "number" : "text";
        value.step = kind==="money" ? "0.01" : "1";
        op.replaceChildren();
        for (const [k,v] of Object.entries(operators)) if (k!=="contains" || kind==="text") option(op,k,v);
      }
      function visibility() {value.disabled=["empty","filled"].includes(op.value); value.required=!value.disabled;}
      configure();
      if (rule.op) op.value=rule.op;
      value.value=rule.value || "";
      visibility();
      field.onchange=()=>{configure();visibility();}; op.onchange=visibility;
      remove.type="button"; remove.textContent="Remover"; remove.onclick=()=>row.remove();
      for (const [control,label] of [[field,"Campo"],[op,"Comparação"],[value,"Valor"]]) control.setAttribute("aria-label",label);
      row.append(field,op,value,remove);
      el("rules").append(row);
    }
    function metrics(selected) {
      el("metric").replaceChildren();
      option(el("metric"),"count","Contar registros");
      for (const item of pairs()) {
        if (el("calc").value==="distinct" || ["money","number"].includes(item.kind)) option(el("metric"),item.id,item.name);
      }
      if(Array.from(el("metric").options).some(o=>o.value===selected)) el("metric").value=selected;
    }
    el("calc").onchange=()=>metrics(el("metric").value);
    function render(cfg={}) {
      el("cols").replaceChildren(); el("charts")?.replaceChildren(); el("rules").replaceChildren();
      el("sort").replaceChildren(); el("metric").replaceChildren();
      el("calc").value=cfg.calc || "sum"; metrics(cfg.metric);
      for (const [i,item] of pairs().entries()) {
        checkbox(el("cols"),item,cfg.columns ? cfg.columns.includes(item.id) : i<5);
        if (el("charts")) chartChoice(item,cfg);
        option(el("sort"),item.id,item.name);

      }
      el("name").value=cfg.name || ""; el("match").value=cfg.match || "all";
      el("dir").selectedIndex=cfg.descending ? 1 : 0;
      el("mode").value=cfg.grouped ? "group" : "detail"; el("grain").value=cfg.grain || "day";
      if(cfg.sort) el("sort").value=cfg.sort;
      if(cfg.metric) el("metric").value=cfg.metric;
      (cfg.rules || []).forEach(addRule);
    }
    if (sources[initial.source]) el("source").value=initial.source;
    render(initial); el("source").onchange=()=>render(); el("add").onclick=()=>addRule();
    form.addEventListener("submit",event=>{
      const selected=id=>Array.from(el(id)?.querySelectorAll("input:checked") || [],x=>x.value);
      const columns=selected("cols");
      if (!columns.length) {event.preventDefault(); alert("Marque pelo menos uma coluna.");return;}
      if(event.submitter?.value==="report_save" && !el("name").value.trim()) {
        event.preventDefault();el("name").focus();el("name").setCustomValidity("Informe um nome para salvar.");el("name").reportValidity();el("name").setCustomValidity("");return;
      }
      const rules=Array.from(el("rules").children,row=>{
        const [field,op,value]=row.children;
        return {field:field.value,op:op.value,value:value.value};
      });
      const chartMetrics={};
      for(const container of el("charts")?.children || []) {
        const input=container.querySelector("input"), value=container.querySelector("select").value;
        if(!input.checked || !value) continue;
        const [calc,metric]=value.split(":");
        chartMetrics[input.value]=value==="count" ? {metric:"count",calc:"sum"} : {metric,calc};
      }
      form.elements.builder.value=JSON.stringify({source:el("source").value,name:el("name").value,columns,rules,
        calc:el("calc").value,grouped:el("mode").value==="group",grain:el("grain").value,sort:el("sort").value,descending:!!el("dir").selectedIndex,metric:el("metric").value,chartMetrics,charts:selected("charts"),match:el("match").value});
    });
  }
}
const storeStudio=document.querySelector(".site-studio");
if(storeStudio){
  const form=storeStudio.closest("form"),panel=form.closest("details"),frame=storeStudio.querySelector("iframe");
  function previewStore(){
    const accent=form.elements.accent.value;
    storeStudio.querySelector(".site-hex").textContent=accent.toUpperCase();
    for(const swatch of storeStudio.querySelectorAll("[data-color]"))
      swatch.setAttribute("aria-pressed",String(swatch.dataset.color===accent.toLowerCase()));
    const body=frame.contentDocument?.body;
    if(!body)return;
    const root=body.ownerDocument.documentElement;
    root.dataset.surface=body.dataset.surface=form.elements.surface.value;
    body.dataset.cards=form.elements.cards.value;
    body.dataset.typeface=form.elements.typeface.value;
    root.style.setProperty("--tint",accent);
  }
  panel.addEventListener("toggle",()=>{if(panel.open&&!frame.hasAttribute("src"))frame.src="/site"});
  frame.addEventListener("load",previewStore);
  form.addEventListener("input",previewStore);
  storeStudio.querySelectorAll("[data-color]").forEach(button=>button.onclick=()=>{
    form.elements.accent.value=button.dataset.color;previewStore();
  });
  previewStore();
}
const openCatalog=document.getElementById("open-catalog");
if(openCatalog)openCatalog.onclick=()=>document.getElementById("catalog-window").showModal();

function monitorIdleSession(csrf) {
  let lastInput = 0;
  let lastSent = 0;
  let nextCheck;
  let pending;
  let leaving = false;
  let deadline = Date.now() + 600000;

  async function sync(activity = false) {
    if (leaving) return;
    const sent = Date.now();
    if (activity) lastSent = sent;
    const body = new URLSearchParams({
      csrf, action: activity ? "atividade" : "consulta",
      age: String(Math.max(0, sent - lastInput))
    });
    try {
      const response = await fetch("/sessao", {
        method: "POST", body, keepalive: true, signal: AbortSignal.timeout(5000)
      });
      if (response.status === 401 || response.status === 403) {
        leaving = true;
        location.replace(response.status === 401 ? "/?sessao=inativa" : "/");
        return;
      }
      if (!response.ok) throw Error();
      const {remaining} = await response.json();
      deadline = sent + remaining;
      clearTimeout(nextCheck);
      nextCheck = setTimeout(sync, Math.max(50, deadline - Date.now() + 50));
    } catch {
      clearTimeout(nextCheck);
      if (Date.now() >= deadline) location.replace("/");
      else nextCheck = setTimeout(sync, Math.min(5000, deadline - Date.now()));
    }
  }

  function record(event) {
    if (!event.isTrusted || document.hidden) return;
    lastInput = Date.now();
    clearTimeout(pending);
    const wait = lastSent + 10000 - lastInput;
    if (wait <= 0) sync(true);
    else pending = setTimeout(() => sync(true), wait);
  }
  for (const type of ["pointermove", "pointerdown", "keydown", "input", "wheel", "touchmove", "click"]) {
    document.addEventListener(type, record, {capture: true, passive: true});
  }
  function flush() {
    clearTimeout(pending);
    if (lastInput > lastSent) sync(true);
  }
  window.addEventListener("pagehide", flush);
  document.addEventListener("visibilitychange", () => document.hidden ? flush() : sync());
  window.addEventListener("pageshow", () => sync());
}

const sessionHost = document.querySelector("[data-session-csrf]");
if (sessionHost) monitorIdleSession(sessionHost.dataset.sessionCsrf);

const imageProgress=document.querySelector(".imagebank-progress");
if(imageProgress){
  const panel=imageProgress.closest("details");
  const bar=imageProgress.querySelector("progress"), label=imageProgress.querySelector("[role=status]");
  let checking=false;
  async function refreshImages(){
    if(checking || document.hidden || !panel.open)return;
    checking=true;
    try{
      const response=await fetch("/banco-imagens-progresso");
      if(!response.ok || !response.headers.get("Content-Type")?.includes("application/json"))return;
      const info=await response.json();
      const matching=info.phase==="match" && !info.queued;
      bar.hidden=!info.queued && ["idle","error"].includes(info.phase);
      if(info.queued || info.phase==="scan")bar.removeAttribute("value");
      else bar.value=matching && info.total ? 100*info.done/info.total : 100;
      label.textContent=matching ? "Conferindo fotos: "+info.done+" de "+info.total+" nomes." : info.status;
      imageProgress.querySelector("small span").textContent=info.checked || "aguardando";
    }catch{/* A próxima consulta atualiza o progresso. */}
    finally{checking=false;}
  }
  panel.addEventListener("toggle",refreshImages);
  setInterval(refreshImages,2000);
  refreshImages();
}
