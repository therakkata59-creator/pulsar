// Escrito por Matías Hernán
// Gráficos de Pulsar (Plotly): tema claro u oscuro, filtro de período, la guía «Cómo sacarle
// provecho» y ajustes para pantallas chicas. Lo usan la app del PC, el archivo exportado y la
// versión para iPhone.
"use strict";
window.PulsarGraficos = (() => {
  // Sin "compartir en la nube": estos datos de salud no salen de tus manos.
  const CONFIG = {responsive: true, displaylogo: false, showSendToCloud: false, showEditInChartStudio: false,
    showLink: false, toImageButtonOptions: {filename: "pulsar", scale: 2},
    modeBarButtonsToRemove: ["sendChartToCloud", "select2d", "lasso2d", "autoScale2d", "toggleSpikelines"]};
  const GUIDE_KEY = "pulsar-guia-uso";
  const NARROW = 640;
  const dark = window.matchMedia("(prefers-color-scheme: dark)");
  const touch = window.matchMedia("(pointer: coarse)");
  let active = null;

  const shift = (iso, days) => {
    const d = new Date(iso + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + days);
    return d.toISOString().slice(0, 10);
  };

  function savedTheme() {
    try {
      const t = localStorage.getItem("pulsar-theme");
      if (t === "light" || t === "dark") return t;
    } catch (e) { /* sin almacenamiento: tema automático */ }
    return "auto";
  }

  const LEGEND_ROW = 19;  // alto de una fila de leyenda de Plotly (texto de 10 a 12 px)
  let ruler = null;

  function textWidth(text, size, family) {
    ruler = ruler || document.createElement("canvas").getContext("2d");
    ruler.font = `${size}px ${family || "sans-serif"}`;
    return ruler.measureText(String(text).replace(/<[^>]*>/g, "")).width;
  }

  // Filas que ocupa una leyenda horizontal en el ancho del panel. Sigue la regla de Plotly: si no
  // caben todas en una fila, cada entrada usa el ancho de la más larga.
  function legendRows(legend, names, plotWidth, family) {
    if (!names.length) return 1;
    const size = (legend.font && legend.font.size) || 12;
    const gap = 5;
    const widths = names.map(n => textWidth(n, size, family) + (legend.itemwidth || 30) + 2 * gap);
    if (widths.reduce((s, w) => s + w, 0) + gap * (widths.length - 1) < plotWidth) return 1;
    const perRow = Math.max(1, Math.floor(plotWidth / (Math.max(...widths) + gap)));
    return Math.ceil(names.length / perRow);
  }

  // Las leyendas de los paneles van en su propia línea sobre cada panel. Si en un teléfono una no
  // cabe en una fila, se agranda ese espacio: lo de más arriba sube y el gráfico crece hacia abajo,
  // así nada queda encima de otra cosa.
  function makeRoom(layout, data, plotWidth) {
    const family = (layout.font && layout.font.family) || "";
    const cuts = [];
    for (const [key, legend] of Object.entries(layout)) {
      if (!/^legend\d*$/.test(key) || !legend || legend.orientation !== "h") continue;
      if (!(legend.y > 0 && legend.y < 1) || legend.yanchor !== "bottom") continue;
      const names = data.filter(t => (t.legend || "legend") === key && t.showlegend !== false && t.name)
        .map(t => t.name);
      const extra = (legendRows(legend, names, plotWidth, family) - 1) * LEGEND_ROW;
      if (extra > 0) cuts.push({y: legend.y, extra});
    }
    if (!cuts.length || !layout.height) return;
    const m = layout.margin || {};
    const plotH = layout.height - (m.t ?? 100) - (m.b ?? 80);
    const added = cuts.reduce((s, c) => s + c.extra, 0);
    const at = y => typeof y !== "number" ? y :
      (y * plotH + cuts.reduce((s, c) => s + (c.y < y - 1e-9 ? c.extra : 0), 0)) / (plotH + added);
    for (const [key, value] of Object.entries(layout)) {
      if (/^yaxis\d*$/.test(key) && value && Array.isArray(value.domain)) {
        layout[key] = Object.assign({}, value, {domain: value.domain.map(at)});
      } else if (/^legend\d*$/.test(key) && value && typeof value.y === "number") {
        layout[key] = Object.assign({}, value, {y: at(value.y)});
      }
    }
    // El título de cada panel está en el mismo punto que su leyenda: sube lo que ella creció.
    layout.annotations = (layout.annotations || []).map(a => {
      if (a.yref !== "paper" || typeof a.y !== "number") return a;
      const cut = cuts.find(c => Math.abs(c.y - a.y) < 1e-9);
      return Object.assign({}, a, {y: at(a.y), yshift: (a.yshift || 0) + (cut ? cut.extra : 0)});
    });
    layout.shapes = (layout.shapes || []).map(s => s.yref !== "paper" ? s :
      Object.assign({}, s, {y0: at(s.y0), y1: at(s.y1)}));
    layout.height += added;
  }

  // En pantallas chicas los márgenes del PC se comen el gráfico: se angostan (sin cortar las
  // etiquetas del final de cada línea). Los títulos de cada panel quedan solo con su parte en
  // negrita: el subtítulo no cabe en un teléfono (y está explicado en «Cómo leer cada gráfico»).
  function fit(layout, width, data = []) {
    if (width >= NARROW) return layout;
    if (layout.margin) {
      const margin = Object.assign({}, layout.margin);
      margin.l = Math.min(margin.l ?? 56, 46);
      margin.r = Math.min(margin.r ?? 16, width < 420 ? 82 : 96);
      layout.margin = margin;
    }
    const m = layout.margin || {};
    makeRoom(layout, data, width - (m.l ?? 80) - (m.r ?? 80));
    if (Array.isArray(layout.annotations)) {
      layout.annotations = layout.annotations.map(a => {
        const end = typeof a.text === "string" ? a.text.indexOf("</b>") : -1;
        return end > 0 && a.text.startsWith("<b>") ? Object.assign({}, a, {text: a.text.slice(0, end + 4)}) : a;
      });
    }
    return layout;
  }

  function mount(FIGS, SPAN, root = document) {
    if (active) active.dispose();
    const html = document.documentElement;
    const listeners = [];
    const on = (target, type, handler) => {
      target.addEventListener(type, handler);
      listeners.push([target, type, handler]);
    };
    const find = id => root.querySelector("#" + id);
    let theme = savedTheme();
    let range = null;
    let narrow = window.innerWidth < NARROW;
    const current = () => theme === "auto" ? (dark.matches ? "dark" : "light") : theme;

    function applyTheme() {
      if (theme === "auto") delete html.dataset.theme; else html.dataset.theme = theme;
      try { localStorage.setItem("pulsar-theme", theme); } catch (e) { /* nada */ }
      const isDark = current() === "dark";
      root.querySelectorAll(".swatch[data-dark]").forEach(s => {
        if (!s.dataset.light) s.dataset.light = s.style.background;
        s.style.background = isDark ? s.dataset.dark : s.dataset.light;
      });
      root.querySelectorAll("[data-theme-choice]").forEach(
        b => b.setAttribute("aria-pressed", String(b.dataset.themeChoice === theme)));
    }

    function render() {
      if (!window.Plotly) return;
      const mode = current();
      const config = touch.matches ? Object.assign({}, CONFIG, {displayModeBar: false, scrollZoom: false}) : CONFIG;
      for (const [id, variants] of Object.entries(FIGS)) {
        const element = find(id);
        if (!element) continue;
        const fig = variants[mode];
        const layout = Object.assign({}, fig.layout);
        if (variants.time) {
          layout.xaxis = Object.assign({}, layout.xaxis,
            {range: range || [shift(SPAN.first, -1), shift(SPAN.last, 1)], autorange: false});
        }
        if (touch.matches) layout.dragmode = false;  // en el celular, deslizar el dedo mueve la página
        Plotly.react(element, fig.data, fit(layout, element.clientWidth || window.innerWidth, fig.data), config);
      }
    }

    root.querySelectorAll("[data-range]").forEach(button => on(button, "click", () => {
      const days = Number(button.dataset.range);
      range = days ? [shift(SPAN.last, -days), shift(SPAN.last, 1)] : null;
      root.querySelectorAll("[data-range]").forEach(b => b.setAttribute("aria-pressed", String(b === button)));
      render();
    }));
    root.querySelectorAll("[data-theme-choice]").forEach(button => on(button, "click", () => {
      theme = button.dataset.themeChoice;
      applyTheme();
      render();
    }));
    on(dark, "change", () => { if (theme === "auto") { applyTheme(); render(); } });
    on(window, "resize", () => {
      const now = window.innerWidth < NARROW;
      if (now !== narrow) { narrow = now; render(); }
    });

    // La guía se cierra con «Entendido» y se vuelve a abrir desde el resumen.
    const card = root.querySelector("#como-usar");
    if (card) {
      root.querySelectorAll("[data-howto-close]").forEach(b => on(b, "click", () => {
        try { localStorage.setItem(GUIDE_KEY, "vista"); } catch (e) { /* nada */ }
        html.classList.add("guia-vista");
      }));
      root.querySelectorAll("[data-howto-open]").forEach(b => on(b, "click", () => {
        try { localStorage.removeItem(GUIDE_KEY); } catch (e) { /* nada */ }
        html.classList.remove("guia-vista");
        card.scrollIntoView({behavior: "smooth", block: "start"});
      }));
    }

    applyTheme();
    render();
    const handle = {
      dispose() {
        listeners.forEach(([target, type, handler]) => target.removeEventListener(type, handler));
        if (window.Plotly) Object.keys(FIGS).forEach(id => { const el = find(id); if (el) Plotly.purge(el); });
        if (active === handle) active = null;
      },
    };
    active = handle;
    return handle;
  }

  return {mount};
})();
