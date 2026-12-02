(() => {
  const photos = 'img:is([src^="/catalogo-foto?"],[src^="/loja-foto?"],[src^="/vitrine-foto?"],[src^="/imagem?"],[src^="/site-imagem?id="],[src^="/site-imagem?tipo=geral"])';
  const viewer = document.createElement("dialog");
  viewer.className = "photo-viewer";
  viewer.setAttribute("aria-label", "Foto ampliada");
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = "Fechar";
  const image = document.createElement("img");
  viewer.append(close, image);
  document.body.append(viewer);
  close.onclick = () => viewer.close();
  viewer.onclick = event => { if (event.target === viewer) viewer.close(); };
  viewer.addEventListener("close", () => image.removeAttribute("src"));

  for (const photo of document.querySelectorAll(photos)) {
    if (!photo.closest("a,button,summary")) {
      photo.tabIndex = 0;
      photo.setAttribute("role", "button");
      photo.setAttribute("aria-label", "Ampliar foto: " + (photo.alt || "produto"));
    }
  }
  function open(event) {
    if (!(event.target instanceof Element) || viewer.open) return;
    const photo = event.target.matches(photos) ? event.target : event.target.closest('a[href^="/imagem?"]')?.querySelector(photos);
    if (!photo) return;
    event.preventDefault();
    event.stopPropagation();
    image.alt = photo.alt || "Foto do produto";
    image.src = photo.currentSrc || photo.src;
    viewer.showModal();
    close.focus();
  }
  document.addEventListener("click", open, true);
  document.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") open(event);
  }, true);
})();
