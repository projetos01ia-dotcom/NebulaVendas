(() => {
  const root = document.documentElement;
  const key = "nebulavendas.aparencia.v1";
  const surfaces = ["obsidian","crystal","amethyst","liquid","smoked","salmon"];
  const valid = /^#[0-9a-f]{6}$/i;
  let surface = "obsidian", accent = "#10B981";
  let classicAccent=accent, salmonAccent="#EE9985";
  function readTheme() {
    surface="obsidian"; accent="#10B981";
    try {
    const stored = JSON.parse(localStorage.getItem(key));
    if (stored && surfaces.includes(stored.surface) && valid.test(stored.accent)) ({surface,accent}=stored);
    if(valid.test(stored?.classicAccent))classicAccent=stored.classicAccent;
    if(valid.test(stored?.salmonAccent))salmonAccent=stored.salmonAccent;
    } catch {}
  }
  readTheme();
  function apply(save) {
    root.dataset.surface = surface;
    root.style.setProperty("--pigment",accent);
    const rgb = accent.slice(1).match(/../g).map(v=>parseInt(v,16)/255).map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4);
    const luminance = rgb[0]*0.2126+rgb[1]*0.7152+rgb[2]*0.0722;
    root.style.setProperty("--on-pigment",luminance>0.179?"#05080c":"#fff");
    if (save) try {localStorage.setItem(key,JSON.stringify({surface,accent,classicAccent,salmonAccent}));} catch {}
  }
  apply(false);
  if(root.classList.contains("catalog-page")){
    const refresh=()=>{readTheme();apply(false);};
    window.addEventListener("storage",event=>{if(event.key===key || event.key===null)refresh();});
    window.addEventListener("pageshow",refresh);
  }
  document.addEventListener("DOMContentLoaded",()=>{
    const panel=document.querySelector("#appearance");
    if (panel) {
      const picker=panel.querySelector("#custom-accent"), hex=panel.querySelector("#hex-accent");
      function sync() {
        for(const b of panel.querySelectorAll("[data-surface]")) b.setAttribute("aria-pressed",String(b.dataset.surface===surface));
        for(const b of panel.querySelectorAll("[data-swatch]")) b.setAttribute("aria-pressed",String(b.dataset.swatch===accent));
        picker.value=accent;hex.value=accent;
      }
      function setColor(value) {if(valid.test(value)){accent=value.toUpperCase();apply(true);}sync();}
      panel.addEventListener("click",e=>{
        const s=e.target.closest("[data-surface]"),c=e.target.closest("[data-swatch]");
        if(s){
          if(surface==="salmon")salmonAccent=accent;else classicAccent=accent;
          surface=s.dataset.surface;
          accent=surface==="salmon" ? salmonAccent : classicAccent;
          apply(true);sync();
        }
        if(c)setColor(c.dataset.swatch);
      });
      picker.addEventListener("input",()=>setColor(picker.value));
      hex.addEventListener("change",()=>setColor(hex.value.startsWith("#")?hex.value:"#"+hex.value));
      hex.addEventListener("keydown",e=>{if(e.key==="Enter")hex.blur();});
      const trigger=document.querySelector(".studio-trigger");
      function position(){
        const box=trigger.getBoundingClientRect();
        panel.style.top=Math.max(8,Math.min(box.bottom+8,innerHeight-panel.offsetHeight-8))+"px";
        panel.style.left=Math.max(8,Math.min(box.left,innerWidth-panel.offsetWidth-8))+"px";
      }
      panel.addEventListener("toggle",()=>{if(panel.matches(":popover-open"))position();});
      window.addEventListener("resize",()=>{if(panel.matches(":popover-open"))position();});
      sync();
    }
    const search=document.querySelector("#page-finder");
    if(search){
      const results=document.querySelector("#page-results");
      const links=[...document.querySelectorAll("#side-menu nav a")];
      function find(){
        const term=search.value.trim().toLocaleLowerCase();
        results.replaceChildren(...links.filter(a=>a.textContent.toLocaleLowerCase().includes(term)).map(a=>{
          const result=document.createElement("a");result.href=a.href;result.textContent=a.getAttribute("aria-label");return result;
        }));
        if(!results.children.length)results.textContent="Nenhuma tela encontrada.";
        results.hidden=false;
      }
      search.oninput=find;search.onfocus=find;
      search.parentElement.addEventListener("focusout",e=>{if(!search.parentElement.contains(e.relatedTarget))results.hidden=true;});
      document.addEventListener("keydown",e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();search.focus();}if(e.key==="Escape")results.hidden=true;});
      search.onkeydown=e=>{if(e.key==="Enter")results.querySelector("a")?.click();};
    }
    if(matchMedia("(hover:hover) and (pointer:fine) and (prefers-reduced-motion:no-preference)").matches){
      const glow=document.createElement("div");glow.className="pointer-glow";document.body.append(glow);
      let frame,x,y;
      document.addEventListener("pointermove",e=>{x=e.clientX;y=e.clientY;if(!frame)frame=requestAnimationFrame(()=>{glow.style.transform=`translate3d(${x-88}px,${y-88}px,0)`;glow.style.opacity="1";frame=0;});},{passive:true});
      document.documentElement.addEventListener("pointerleave",()=>{glow.style.opacity="0";});
    }
  });
})();
