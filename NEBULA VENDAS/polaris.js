"use strict";
if (window.self !== window.top) document.documentElement.classList.add("polaris-embedded");
const polarisPanel=document.querySelector("#polaris");
if (polarisPanel && window.self===window.top) {
  const dialog=polarisPanel, launch=document.querySelector("#polaris-open");
  const feed=dialog.querySelector(".polaris-feed"), form=dialog.querySelector("form");
  const input=form.querySelector("textarea"), status=dialog.querySelector("[role=status]");
  const canvas=dialog.querySelector("canvas"), ctx=canvas.getContext("2d");
  const motion=matchMedia("(prefers-reduced-motion: reduce)");
  let chat=null, archived=false;
  const picker=dialog.querySelector(".polaris-picker");
  const skinKey="polaris.skin."+dialog.dataset.uid;
  try {dialog.dataset.skin=localStorage.getItem(skinKey)==="classic"?"classic":"globe";} catch {}
  // Distribuição em camadas: parte da trama fica dentro da superfície.
  const nodes=Array.from({length:174},(_,i)=>{
    const jitter=Math.sin(i*91.7)*.11;
    const y=Math.cos(Math.acos(1-2*(i+.5)/174)+jitter);
    const a=i*2.399963+.15*Math.sin(i*3.11), lat=Math.sqrt(1-y*y);
    const shell=i%5===0 ? .55+.18*Math.cos(i*.9) : .94+.06*Math.sin(5*a+y);
    return [shell*lat*Math.cos(a),shell*y,shell*lat*Math.sin(a)];
  });
  const edges=[];
  nodes.forEach(([x,y,z],i)=>{
    const near=nodes.map(([a,b,c],j)=>({j,d:(a-x)**2+(b-y)**2+(c-z)**2}))
      .filter(p=>p.j!==i).sort((a,b)=>a.d-b.d).slice(0,3+i%3);
    for(const {j} of near)if(i<j)edges.push([i,j]);
  });
  feed.addEventListener("scroll",()=>feed.classList.toggle("scrolled",feed.scrollTop>3));
  function globe(r,accent){
    const cos=Math.cos(phase),sin=Math.sin(phase);
    const pts=nodes.map(([x,y,z],i)=>{
      const breathe=1+.025*Math.sin(phase*2.2+y*3)+.018*Math.cos(phase*1.7+x*4);
      x*=breathe;y*=breathe;z*=breathe;
      y+=.022*Math.sin(i*.3+phase*2);
      const front=z*cos+x*sin, depth=y*.24+front*.97;
      const perspective=1.05/(1-.09*depth);
      return [(x*cos-z*sin)*r*perspective,(y*.97-front*.24)*r*perspective,depth];
    });
    const pulse=.5+.5*Math.sin(phase*4), activity=busy?1:.55;
    const halo=ctx.createRadialGradient(0,0,0,0,0,r*.85);
    halo.addColorStop(0,"white");halo.addColorStop(.07,accent);halo.addColorStop(1,"transparent");
    ctx.fillStyle=halo;ctx.globalAlpha=.72+pulse*.25;ctx.fillRect(-r,-r,2*r,2*r);
    ctx.strokeStyle=accent;
    for(const [i,j] of edges){
      const a=pts[i],b=pts[j],depth=(2+a[2]+b[2])/4;
      ctx.globalAlpha=.08+depth*depth*.67;ctx.lineWidth=.55+.85*depth;
      const bend=.16*Math.sin(i+j*.4+phase*.55);
      const mx=(a[0]+b[0])/2-(b[1]-a[1])*bend,my=(a[1]+b[1])/2+(b[0]-a[0])*bend;
      ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.quadraticCurveTo(mx,my,b[0],b[1]);ctx.stroke();
      if(i%(busy?5:13)===0){
        const t=(phase*.8+i*.17+j*.13)%1,u=1-t;
        ctx.fillStyle=accent;ctx.globalAlpha=.45+.45*Math.sin(Math.PI*t);
        ctx.beginPath();ctx.arc(u*u*a[0]+2*u*t*mx+t*t*b[0],u*u*a[1]+2*u*t*my+t*t*b[1],1.45,0,Math.PI*2);ctx.fill();
      }
    }
    for(const [x,y,z] of pts){
      const depth=(1+z)/2;ctx.globalAlpha=.22+.76*depth;ctx.fillStyle=z>.8?"white":accent;
      ctx.beginPath();ctx.arc(x,y,1+depth*1.2,0,Math.PI*2);ctx.fill();
    }
    ctx.fillStyle="white";ctx.globalAlpha=.88;ctx.shadowColor=accent;ctx.shadowBlur=10;
    ctx.beginPath();ctx.arc(0,0,r*(.036+.038*activity*pulse),0,Math.PI*2);ctx.fill();
    ctx.shadowBlur=0;ctx.globalAlpha=1;
  }
  let frame=0, last=0, phase=0, busy=false, pending=null, workspace=null;
  function state(mode,label) {
    dialog.dataset.state=mode;status.textContent=label;busy=["loading","thinking","executing"].includes(mode);
    form.querySelector("button").disabled=busy||archived||!chat;
    for(const button of dialog.querySelectorAll("[data-chat]"))button.disabled=busy;
    syncAnimation();
  }
  function stopAnimation() {
    cancelAnimationFrame(frame);
    frame=0;
    last=0;
  }
  function syncAnimation() {
    if (!ctx || !dialog.open || document.hidden || !canvas.clientWidth || !canvas.clientHeight) {
      stopAnimation();
      return;
    }
    if (!frame) frame=requestAnimationFrame(draw);
  }
  function draw(now) {
    frame=0;
    if (!dialog.open || !ctx) return;
    const width=canvas.clientWidth, height=canvas.clientHeight, ratio=Math.min(devicePixelRatio,2);
    if(!width || !height)return;
    if(canvas.width!==Math.round(width*ratio)||canvas.height!==Math.round(height*ratio)) {
      canvas.width=Math.round(width*ratio); canvas.height=Math.round(height*ratio);
    }
    ctx.setTransform(ratio,0,0,ratio,0,0);
    ctx.clearRect(0,0,width,height);
    const speed=({thinking:1.7,executing:2.4,composing:.9})[dialog.dataset.state] || .58;
    if(!motion.matches && last) phase+=Math.min(48,Math.max(0,now-last))*.00065*speed;
    last=now;
    const r=Math.min(74,height*.33,width*.22),accent=getComputedStyle(canvas).color;
    ctx.translate(width/2,height/2);
    if(dialog.dataset.skin==="globe"){
      globe(r*1.1,accent);
      if(!motion.matches)frame=requestAnimationFrame(draw);
      return;
    }
    ctx.rotate(-.34);
    const glow=ctx.createRadialGradient(0,0,1,0,0,r*1.75);
    glow.addColorStop(0,accent);glow.addColorStop(1,"transparent");
    ctx.globalAlpha=.24;ctx.fillStyle=glow;ctx.fillRect(-r*2,-r*2,r*4,r*4);
    function point(a,b) {
      const tube=.43+.09*Math.sin(3*a+phase);
      const x=(1+tube*Math.cos(b))*Math.cos(a),z=(1+tube*Math.cos(b))*Math.sin(a);
      const y=tube*Math.sin(b);
      const tilt=.48+.13*Math.sin(phase*.6);
      return [r*x,r*(y*Math.cos(tilt)+z*Math.sin(tilt)),z];
    }
    ctx.strokeStyle=accent;
    for(let i=0;i<32;i++) {
      ctx.beginPath();ctx.globalAlpha=.11+.15*(1+Math.cos(i*.21+phase))/2;
      ctx.lineWidth=i%6===0?1.6:.75;
      for(let j=0;j<=80;j++) {
        const a=j*Math.PI/40,p=point(a,i*Math.PI/16+a*2+phase);
        if(j)ctx.lineTo(p[0],p[1]);else ctx.moveTo(p[0],p[1]);
      }
      ctx.stroke();
    }
    for(let i=0;i<45;i++) {
      const a=i*2.399+phase*(.55+i%3*.2),p=point(a,i*.37+a*2+phase);
      ctx.globalAlpha=.45+.45*(1+Math.sin(i+phase*2))/2;
      ctx.fillStyle=i%4===0?"#fff":accent;
      ctx.beginPath();ctx.arc(p[0],p[1],i%6===0?1.9:1.05,0,Math.PI*2);ctx.fill();
    }
    ctx.globalAlpha=1;
    if(!motion.matches)frame=requestAnimationFrame(draw);
  }
  function add(text,person) {
    const bubble=document.createElement("div");bubble.className="polaris-bubble "+person;
    const name=document.createElement("strong"),body=document.createElement("p");
    name.textContent=person==="mine"?"Você":"Polaris";body.textContent=text;
    bubble.append(name,body);feed.append(bubble);feed.scrollTop=feed.scrollHeight;
    return bubble;
  }
  function openView(path) {
    if(workspace)workspace.remove();
    workspace=document.createElement("section");workspace.className="polaris-workspace";
    const back=document.createElement("button"), view=document.createElement("iframe");
    back.type="button";back.textContent="Voltar à conversa";view.title="Área de trabalho da Polaris";
    back.onclick=()=>{workspace.remove();workspace=null;dialog.classList.remove("working");input.focus();};
    workspace.append(back,view);dialog.append(workspace);dialog.classList.add("working");
    view.addEventListener("load",()=>{
      const doc=view.contentDocument;
      if(!doc || !doc.documentElement.classList.contains("polaris-embedded"))return;
      for(const native of doc.querySelectorAll("main form:not([method=dialog])")) {
        const fields=Array.from(native.elements).filter(field=>field.name &&
          !field.disabled && !field.readOnly && (field.matches('input[type=text],input:not([type]),input[type=number],input[type=date],input[type=email],input[type=search],textarea,select:not([multiple])')) &&
          !field.closest("dialog#polaris") && !field.name.match(/pass|pwd|secret|senha|csrf|token/i)).slice(0,40);
        if(!fields.length)continue;
        const assist=doc.createElement("details"),summary=doc.createElement("summary");
        summary.textContent="Preencher com Polaris";assist.className="polaris-fill";
        const instruction=doc.createElement("textarea"), analyze=doc.createElement("button"), feedback=doc.createElement("p");
        instruction.placeholder="Descreva os valores para este formulário";instruction.maxLength=2000;
        instruction.setAttribute("aria-label","Instrução para Polaris");analyze.type="button";analyze.textContent="Interpretar";
        feedback.setAttribute("role","status");assist.append(summary,instruction,analyze,feedback);
        native.prepend(assist);
        analyze.onclick=async()=>{
          if(!instruction.value.trim())return;
          analyze.disabled=true;feedback.textContent="Polaris está analisando…";
          const labels=Object.fromEntries(fields.map((f,i)=>{
            const label=f.labels?.[0]?.firstChild?.textContent.trim() || f.name;
            return ["campo"+i,f.matches("select") ? label+" (texto da opção)" : label];
          }));
          try {
            const response=await fetch("/polaris",{method:"POST",body:new URLSearchParams({
              csrf:dialog.dataset.csrf,mode:"fill",page:view.contentWindow.location.pathname.slice(1),
              fields:JSON.stringify(labels),message:instruction.value
            })});
            const payload=await response.json();
            if(!response.ok)throw Error(payload.error || "Falha ao preencher.");
            for (const [i,field] of fields.entries()) {
              const val=payload.values["campo"+i];
              if(typeof val!=="string" || !val)continue;
              if(field.matches("select")){
                const options=Array.from(field.options).filter(o=>o.value && !o.matches(":disabled") &&
                  o.textContent.trim().localeCompare(val.trim(),"pt-BR",{sensitivity:"base"})===0);
                if(options.length!==1)continue;
                field.selectedIndex=options[0].index;
              }else field.value=val;
              field.dispatchEvent(new Event("input",{bubbles:true}));
              field.dispatchEvent(new Event("change",{bubbles:true}));
            }
            feedback.textContent=payload.text;
          } catch(error){feedback.textContent=error.message;}
          finally {analyze.disabled=false;}
        };
      }
    });
    view.src=path;
  }
  async function api(mode,params={}){
    const response=await fetch("/polaris",{method:"POST",body:new URLSearchParams({csrf:dialog.dataset.csrf,chat:chat||"",mode,...params})});
    const result=await response.json();
    if(!response.ok)throw Error(result.error||"Não foi possível concluir.");
    return result;
  }
  function attachLink(bubble,result){
    if(!result.url?.startsWith("/")||result.url.startsWith("//"))return;
    const link=document.createElement("button");link.type="button";link.textContent=result.link||"Abrir";
    link.onclick=()=>openView(result.url);bubble.append(link);
  }
  function showConversation(result){
    chat=result.chat;archived=result.archived;
    workspace?.remove();workspace=null;dialog.classList.remove("working");
    picker.hidden=true;picker.replaceChildren();feed.replaceChildren();pending=null;input.value="";
    form.hidden=archived;
    dialog.querySelector('[data-chat="current"]').hidden=!archived;
    dialog.querySelector('[data-chat="archive"]').hidden=archived;
    for(const turn of result.turns)attachLink(add(turn.content,turn.role==="user"?"mine":"agent"),turn);
    if(!result.turns.length)add(archived?"Esta conversa está vazia.":"Como posso ajudar?","agent");
    requestAnimationFrame(()=>{feed.scrollTop=feed.scrollHeight;feed.classList.toggle("scrolled",feed.scrollTop>3);});
  }
  function confirmChatDeletion() {
    const prompt=document.createElement("dialog");
    prompt.className="polaris-delete-dialog";
    prompt.setAttribute("aria-labelledby","polaris-delete-title");
    prompt.setAttribute("aria-describedby","polaris-delete-description");
    prompt.innerHTML=`<h2 id="polaris-delete-title">Excluir conversa da Polaris?</h2>
      <p id="polaris-delete-description">Todas as mensagens desta conversa serão apagadas definitivamente.</p>
      <form method="dialog"><button value="cancel" class="light" autofocus>Cancelar</button>
      <button value="delete" class="danger">Excluir conversa</button></form>`;
    document.body.append(prompt);
    return new Promise(resolve=>{
      prompt.addEventListener("keydown",event=>{
        if(event.key!=="Escape")return;
        event.preventDefault();
        event.stopPropagation();
        prompt.close("cancel");
      });
      prompt.addEventListener("close",()=>{
        const confirmed=prompt.returnValue==="delete";
        prompt.addEventListener("transitionend",()=>prompt.remove(),{once:true});
        setTimeout(()=>prompt.remove(),250);
        resolve(confirmed);
      },{once:true});
      prompt.showModal();
    });
  }
  async function manage(mode,id){
    if(busy)return;
    if(mode==="delete" && !(await confirmChatDeletion()))return;
    if(mode==="skins"){
      if(!picker.hidden && picker.dataset.view===mode){picker.hidden=true;return;}
      picker.replaceChildren();picker.hidden=false;picker.dataset.view=mode;
      for(const [key,label] of [["globe","Globo · flutuante"],["classic","Quântica · janela clássica"]]){
        const button=document.createElement("button");button.textContent=label;
        button.setAttribute("aria-pressed",String(dialog.dataset.skin===key));
        button.onclick=()=>{dialog.dataset.skin=key;try{localStorage.setItem(skinKey,key);}catch{}
          picker.hidden=true;syncAnimation();};
        picker.append(button);
      }
      return;
    }
    if(mode==="archives" && !picker.hidden && picker.dataset.view===mode){picker.hidden=true;return;}
    state("loading","Carregando conversa…");
    try{
      const result=await api(mode,id?{chat:id}:{});
      if(mode==="archives"){
        picker.replaceChildren();picker.hidden=false;picker.dataset.view=mode;
        if(!result.archives.length)picker.textContent="Nenhuma conversa arquivada.";
        for(const item of result.archives){
          const button=document.createElement("button");button.textContent=(item.title||"Conversa sem mensagens")+" · "+item.moment;
          button.onclick=()=>manage("read",item.id);picker.append(button);
        }
      }else showConversation(result);
      state("ready",archived?"Conversa arquivada · leitura":"Pronta para conversar");
    }catch(error){state("ready",error.message);}
  }
  dialog.querySelectorAll("[data-chat]").forEach(b=>b.onclick=()=>manage(b.dataset.chat));
  async function request(mode,params) {
    state(mode==="confirm"?"executing":"thinking",mode==="confirm"?"Executando a operação…":"Analisando…");
    try {
      const result=await api(mode,params);
      const bubble=add(result.text,"agent");
      attachLink(bubble,result);
      if(result.proposal) {
        if(pending)pending.remove();
        pending=document.createElement("div");pending.className="polaris-controls";bubble.append(pending);
        for (const [action,label] of [["confirm","Autorizar execução"],["cancel","Cancelar"]]) {
          const button=document.createElement("button");button.textContent=label;
          button.onclick=()=>{if(busy)return;pending.remove();pending=null;request(action,{proposal:result.proposal});};
          pending.append(button);
        }
      }
      state(result.proposal?"waiting":"ready",result.proposal?"Aguardando sua autorização":"Pronta para conversar");
      feed.scrollTop=feed.scrollHeight;
    } catch(error) {
      add(error.message,"agent");state("ready","Pronta para conversar");
    }
    if(dialog.open)input.focus();
  }
  launch.onclick=()=>{
    dialog.showModal();
    if(!chat)manage("current");
    syncAnimation();input.focus();
  };
  dialog.querySelector("[data-close-polaris]").onclick=()=>dialog.close();
  dialog.addEventListener("close",stopAnimation);
  new ResizeObserver(syncAnimation).observe(canvas);
  document.addEventListener("visibilitychange",syncAnimation);
  motion.addEventListener("change",syncAnimation);
  input.addEventListener("input",()=>{if(!busy)state(input.value?"composing":"ready",input.value?"Ouvindo sua mensagem…":"Pronta para conversar");});
  input.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();if(!busy)form.requestSubmit();}};
  form.onsubmit=e=>{
    e.preventDefault();const message=input.value.trim();if(!message||busy||archived||!chat)return;
    if(pending){pending.remove();pending=null;}
    input.value="";
    add(message,"mine");request("ask",{message});
  };
}
