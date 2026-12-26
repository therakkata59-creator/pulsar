// Escrito por Matías Hernán
// El paper de «Qué hay detrás de Pulsar» (papel_vista.py). Se lee aquí mismo, página por página: en el teléfono, un toque acerca la columna que tocas y otro
// la aleja. El PDF se guarda con «Compartir» en el teléfono y se descarga en el computador.
(() => {
  "use strict";
  const NEAR = 2.12;  // con esto una columna del paper ocupa el ancho del teléfono
  const touch = () => window.matchMedia("(pointer: coarse)").matches;
  const make = (tag, props = {}, ...inside) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...inside);
    return node;
  };

  const got = new Map();  // el PDF ya bajado: «Compartir» tiene que abrirse apenas se toca
  function pdf(url) {
    if (!got.has(url)) got.set(url, fetch(url).then(a => a.ok ? a.blob() : Promise.reject(new Error(String(a.status)))).catch(e => { got.delete(url); throw e; }));
    return got.get(url);
  }

  function download(url, name) {
    const link = make("a", {href: url, download: name});
    document.body.append(link);
    link.click();
    link.remove();
  }

  async function save(url, name) {
    if (!touch() || !navigator.canShare) return download(url, name);
    try {
      const file = new File([await pdf(url)], name, {type: "application/pdf"});
      if (!navigator.canShare({files: [file]})) return download(url, name);
      await navigator.share({files: [file]});
    } catch (e) {
      if (e?.name !== "AbortError") download(url, name);
    }
  }

  function read(pages, url, name) {
    const small = document.documentElement.clientWidth < 760;
    const close = make("button", {type: "button", className: "pill", textContent: "Cerrar"});
    const keep = make("button", {type: "button", className: "pill", textContent: "Descargar PDF"});
    const inner = make("div", {className: "paper-pages"});
    const view = make("div", {className: "paper-view", tabIndex: 0}, inner);
    const dialog = make("dialog", {className: "paper-read"}, make("header", {}, close, make("span", {textContent: small ? "Toca para acercar" : ""}), keep), view);
    dialog.setAttribute("aria-label", "Cómo Pulsar arma un entrenamiento para ganar músculo");
    pages.forEach((src, i) => {
      const image = make("img", {alt: `Página ${i + 1} de ${pages.length}`, width: 1700, height: 2200, decoding: "async", loading: i < 2 ? "eager" : "lazy"});
      image.addEventListener("error", () => image.replaceWith(make("p", {className: "paper-miss", textContent: `La página ${i + 1} no se pudo cargar. Revisa tu conexión y vuelve a abrirlo.`})));
      image.src = src;
      inner.append(image);
    });
    if (small) inner.addEventListener("click", event => {
      const page = event.target.closest("img");
      if (!page) return;
      const box = page.getBoundingClientRect(), x = (event.clientX - box.left) / box.width, y = (event.clientY - box.top) / box.height;
      const near = inner.classList.toggle("is-near");
      inner.style.width = near ? `${NEAR * 100}%` : "";
      view.scrollLeft = near ? page.offsetWidth * (x < 0.5 ? 0.062 : 0.502) : 0;
      view.scrollTop = page.offsetTop + y * page.offsetHeight - (event.clientY - view.getBoundingClientRect().top);  // lo que tocaste queda bajo el dedo
    });
    close.addEventListener("click", () => dialog.close());
    keep.addEventListener("click", () => save(url, name));
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
    view.focus({preventScroll: true});
    if (touch() && navigator.canShare) pdf(url).catch(() => {});
  }

  document.addEventListener("click", event => {
    const open = event.target.closest?.("[data-paper]"), link = event.target.closest?.("[data-paper-save]");
    if (open) read(JSON.parse(open.dataset.paper), open.dataset.paperPdf, open.dataset.paperName);
    else if (link && touch() && navigator.canShare) {
      event.preventDefault();
      save(link.getAttribute("href"), link.download);
    }
  });
})();
