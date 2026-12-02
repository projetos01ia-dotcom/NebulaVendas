"use strict";
const bag=document.querySelector("#bag"), checkout=document.querySelector("#checkout");
const key="nebula.store.cart",format=value=>(value/100).toLocaleString("pt-BR",{style:"currency",currency:"BRL"});
let cart=[];
try {cart=JSON.parse(sessionStorage.getItem(key)||"[]");if(!Array.isArray(cart)||document.querySelector("[data-confirmed]"))cart=[];}catch{}
function render(){
  const lines=document.querySelector("#lines");lines.replaceChildren();
  let total=0,count=0;
  for(const entry of cart){
    const line=document.createElement("div"),text=document.createElement("span");
    line.className="line";
    const title=document.createElement("strong"),variant=document.createElement("small");
    title.textContent=entry.title;variant.textContent=entry.label+" × "+entry.qty;
    text.append(title,variant);line.append(text);
    for(const delta of [-1,1]){
      const button=document.createElement("button");button.type="button";button.textContent=delta<0?"−":"+";
      button.setAttribute("aria-label",(delta<0?"Retirar":"Adicionar")+" uma unidade de "+entry.title);
      button.disabled=delta>0&&entry.qty>=entry.limit;
      button.onclick=()=>{entry.qty+=delta;cart=cart.filter(x=>x.qty>0);render()};line.append(button);
    }
    lines.append(line);total+=entry.price*entry.qty;count+=entry.qty;
  }
  if(!count)lines.textContent="Sua sacola está vazia.";
  document.querySelector("#count").textContent=count;
  document.querySelector("#total").textContent=count?"Total · "+format(total):"";
  checkout.hidden=!count;checkout.elements.items.value=JSON.stringify(cart.map(x=>[x.sku,x.price,x.qty]));
  try {sessionStorage.setItem(key,JSON.stringify(cart))}catch{}
}
document.querySelector("[data-bag]").onclick=()=>bag.showModal();
document.querySelector("[data-close]").onclick=()=>bag.close();
let timer;
for(const card of document.querySelectorAll(".product[data-title]")){
  const details=card.querySelector(".product-details");
  const detailStatus=document.createElement("div");
  detailStatus.className="variant-feedback";
  detailStatus.setAttribute("role","status");
  details.append(detailStatus);
  card.querySelector("[data-view-product]").onclick=()=>{
    detailStatus.textContent="";
    details.showModal();
  };
  const select=card.querySelector("select");
  select.onchange=()=>{const o=select.selectedOptions[0];card.querySelector(".price").textContent=format(+o.dataset.price);
    card.querySelector("del").textContent=+o.dataset.base>+o.dataset.price?format(+o.dataset.base):"";
    card.querySelector("img").src=+o.dataset.photo?"/site-imagem?id="+o.dataset.photo:"/nebula.svg";};
  function addVariation(o){
    const sku=+o.value,price=+o.dataset.price,limit=+o.dataset.limit;
    let entry=cart.find(x=>x.sku===sku&&x.price===price);
    if(!entry){entry={sku,price,qty:0,limit,title:card.dataset.title,label:o.textContent};cart.push(entry)}
    const added=entry.qty<limit;if(added)entry.qty++;
    const feedback=added?"Adicionado à sacola":"Quantidade disponível já adicionada";
    if(details.open)detailStatus.textContent=o.textContent+" · "+feedback;
    else {
      const message=document.querySelector("#feedback");
      message.textContent=feedback;
      clearTimeout(timer);timer=setTimeout(()=>message.textContent="",2200);
    }
    render();
  }
  card.querySelector("[data-add]").onclick=()=>addVariation(select.selectedOptions[0]);
  // The gallery and the select are rendered from the same ordered SKU/price pairs.
  details.querySelectorAll("figcaption").forEach((caption,index)=>{
    const option=select.options[index];
    const button=document.createElement("button");
    button.type="button";
    button.textContent="Adicionar à sacola";
    button.setAttribute("aria-label","Adicionar à sacola: "+option.textContent);
    button.onclick=()=>addVariation(option);
    caption.append(button);
  });
}
render();
