// Escrito por Matías Hernán
// Gráficos de Pulsar (Plotly). Cada gráfico va en su tarjeta y todos los que tienen fechas comparten
// el eje de días: al tocar, deslizar el dedo o pasar el mouse se elige un día, que se marca en todos a
// la vez; sus leyendas muestran los valores de ese día y «Tu día» muestra todo lo de esa fecha. La
// barra del día (‹ fecha ›) permite ir a cualquier fecha. Con ⤢ un gráfico se abre en grande, con zoom
// de dos dedos (o con la rueda del mouse). También mueve las pestañas (Hoy, Gimnasio...). Lo usan la app del PC, el archivo exportado y el iPhone.
"use strict";
window.PulsarGraficos = (() => {
  const DAY = 86400000;
  const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const MONTHS_LONG = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre"];
  const WEEKDAYS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
  const WEEKDAYS_SHORT = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
  const MINUS = "−";
  const KEYS = {guide: "pulsar-guia-uso", theme: "pulsar-theme", period: "pulsar-periodo", routine: "pulsar-rutina", gym: "pulsar-gimnasio", part: "pulsar-gimnasio-parte", open: "pulsar-rutina-abierta",
    tab: "pulsar-pestana"};
  const dark = window.matchMedia("(prefers-color-scheme: dark)");
  const BASE_CONFIG = {displaylogo: false, displayModeBar: false, responsive: true, locale: "es"};
  const SPIKES = {"pequeño": 3, "moderado": 3, "grande": 4};
  // Safari en el iPhone ignora user-scalable=no: el zoom de la página con dos dedos se detiene aquí.
  document.addEventListener("gesturestart", e => e.preventDefault(), {passive: false});
  let localeReady = false;
  let active = null;

  // ------------------------------------------------------------------ utilidades
  const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);

  function ms(text) {
    const m = /^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d))?)?/.exec(String(text));
    return m ? Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)) : NaN;
  }
  const stamp = t => new Date(t).toISOString().slice(0, 19).replace("T", " ");

  // Números a la chilena, igual que en Python: coma decimal, punto de miles y el signo menos «−».
  function fmt(v, d = 1, signed = false) {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    const r = Math.round(v * 10 ** d) / 10 ** d;
    const [int, dec] = Math.abs(r).toFixed(d).split(".");
    const text = int.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + (dec ? "," + dec : "");
    return (r < 0 ? MINUS : signed && r > 0 ? "+" : "") + text;
  }
  function hours(h) {
    if (h === null || h === undefined) return "—";
    const total = Math.round(h * 60);
    return `${Math.floor(total / 60)} h ${String(total % 60).padStart(2, "0")}`;
  }
  function clock(seconds) {
    const total = Math.round(seconds || 0), h = Math.floor(total / 3600), m = Math.floor(total % 3600 / 60);
    const s = String(total % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
  }
  function dateParts(iso) {
    const d = new Date(ms(iso));
    return {day: d.getUTCDate(), month: d.getUTCMonth(), year: d.getUTCFullYear(), weekday: d.getUTCDay()};
  }
  const shortDate = iso => { const p = dateParts(iso); return `${p.day} ${MONTHS[p.month]} ${p.year}`; };
  const longDate = iso => { const p = dateParts(iso); return `${p.day} de ${MONTHS_LONG[p.month]} de ${p.year}`; };

  function registerLocale() {
    if (localeReady || !window.Plotly || typeof Plotly.register !== "function") return;
    try {
      Plotly.register({moduleType: "locale", name: "es", dictionary: {}, format: {
        days: ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"],
        shortDays: WEEKDAYS_SHORT, months: MONTHS_LONG, shortMonths: MONTHS,
        date: "%d/%m/%Y", decimal: ",", thousands: ".",
      }});
      localeReady = true;
    } catch (e) { /* sin traducción, las fechas del eje quedan en inglés */ }
  }

  function saved(key, fallback) {
    try { const v = localStorage.getItem(key); return v === null ? fallback : v; } catch (e) { return fallback; }
  }
  function store(key, value) {
    try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch (e) { /* nada */ }
  }

  // Las figuras traen fichas de color («@ctl», «@ctl@0.14»): se cambian por los colores del tema.
  function resolver(palette) {
    const memo = new Map();
    const one = s => {
      if (typeof s !== "string" || s[0] !== "@") return s;
      if (memo.has(s)) return memo.get(s);
      const [key, alpha] = s.slice(1).split("@");
      const hex = palette[key] || "#888888";
      let out = hex;
      if (alpha !== undefined) {
        const n = parseInt(hex.slice(1), 16);
        out = `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${alpha})`;
      }
      memo.set(s, out);
      return out;
    };
    const walk = v => {
      if (Array.isArray(v)) {
        const first = v.find(x => x !== null && x !== undefined);
        if (first === undefined || typeof first === "number") return v;
        if (typeof first === "string" && !v.some(x => typeof x === "string" && x[0] === "@")) return v;
        return v.map(walk);
      }
      if (v && typeof v === "object") {
        const o = {};
        for (const k of Object.keys(v)) o[k] = walk(v[k]);
        return o;
      }
      return one(v);
    };
    return walk;
  }

  const msCache = new WeakMap();
  function msOf(xs) {
    let out = msCache.get(xs);
    if (!out) { out = Float64Array.from(xs, ms); msCache.set(xs, out); }
    return out;
  }

  // Rango vertical para lo que se ve: así al acercarse a un mes no queda todo aplastado.
  function fitY(data, layout, range) {
    let lo = Infinity, hi = -Infinity;
    let zero = layout.yaxis && layout.yaxis.rangemode === "tozero";
    const stacks = new Map();
    for (const t of data) {
      if (t.visible === false || (t.yaxis && t.yaxis !== "y") || !Array.isArray(t.x) || !Array.isArray(t.y)) continue;
      const xs = msOf(t.x), ys = t.y, bar = t.type === "bar";
      if (bar || t.fill === "tozeroy") zero = true;
      for (let i = 0; i < xs.length; i++) {
        const y = ys[i];
        if (y === null || y === undefined || xs[i] < range[0] || xs[i] > range[1]) continue;
        if (bar) {
          const s = (stacks.get(xs[i]) || 0) + y;
          stacks.set(xs[i], s);
          lo = Math.min(lo, s); hi = Math.max(hi, s);
        } else { lo = Math.min(lo, y); hi = Math.max(hi, y); }
      }
    }
    if (!Number.isFinite(lo)) return null;
    for (const s of layout.shapes || []) {
      if (s.yref === "y") { lo = Math.min(lo, s.y0); hi = Math.max(hi, s.y1); }
    }
    if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    const pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.1 || 1;
    return [zero && lo >= 0 ? 0 : lo - pad, zero && hi <= 0 ? 0 : hi + pad];
  }

  function plotBox(gd) {
    const s = gd && gd._fullLayout && gd._fullLayout._size;
    return s && s.w > 0 ? s : null;
  }

  // ------------------------------------------------------------------ montaje
  // Un PDF sencillo y sin dependencias: el texto del informe en hojas A4, con Helvetica (las letras con tilde caben en su codificación).
  // Tu año en una imagen alta, del porte de una historia. ``body``: la figura chica, de donde salen los músculos y sus colores.
  function yearImage(y, body) {
    const W = 1080, H = 1920, X = 84, canvas = Object.assign(document.createElement("canvas"), {width: W, height: H}), c = canvas.getContext("2d");
    const color = y.cardio ? "#1fb598" : "#e3a21a", INK = "#f4f4f5", SOFT = "#a6a7ad", BOX = "#1b1b1d";
    const text = (said, x, at, size, {weight = 500, fill = INK, align = "left", wide = 0} = {}) => {
      c.textAlign = align;
      c.fillStyle = fill;
      do { c.font = `${weight} ${size}px -apple-system, "SF Pro Display", "Segoe UI", system-ui, sans-serif`; } while (wide && c.measureText(said).width > wide && (size -= 2) > 20);
      c.fillText(said, x, at);
    };
    const box = (x, at, w, h, fill = BOX, r = 40) => { c.fillStyle = fill; c.beginPath(); c.roundRect(x, at, w, h, r); c.fill(); };
    c.fillStyle = "#0b0b0c";
    c.fillRect(0, 0, W, H);
    text(`Mi ${y.year}`, X, 170, 76, {weight: 800});
    text("Pulsar", W - X, 166, 38, {fill: SOFT, align: "right"});
    text(y.value, X - 12, 470, 330, {weight: 800, fill: color, wide: W - 2 * X});
    text(y.label, X, 545, 48, {weight: 600});
    let at = 600;
    const top = Math.max(...y.bars, 0);
    if (top && y.bars.length > 1) {
      const step = (W - 2 * X) / y.bars.length;
      y.bars.forEach((v, n) => {
        const h = v / top * 170, best = v === top, x = X + n * step;
        c.globalAlpha = best ? 1 : .4;
        if (h > 0) box(x + 6, at + 230 - h, step - 12, h, color, Math.min(14, h / 2));
        c.globalAlpha = 1;
        if (v) text(String(v), x + step / 2, at + 214 - h, 28, {weight: 600, fill: best ? color : SOFT, align: "center"});
        text(MONTHS[n][0].toUpperCase(), x + step / 2, at + 272, 28, {fill: SOFT, align: "center"});
      });
      at += 330;
    }
    const w = (W - 2 * X - 24 * (y.tiles.length - 1)) / y.tiles.length;
    y.tiles.forEach(([value, label], n) => {
      const x = X + n * (w + 24);
      box(x, at, w, 176);
      text(value, x + w / 2, at + 86, 64, {weight: 750, align: "center", wide: w - 30});
      text(label, x + w / 2, at + 138, 31, {fill: SOFT, align: "center", wide: w - 30});
    });
    at += 200;
    const row = y.rows.length ? Math.min(124, (H - at - 24 - (y.muscle ? 330 : 0) - 150) / y.rows.length) : 0;
    if (y.muscle && body) {
      box(X, at, W - 2 * X, 306);
      const look = getComputedStyle(body), scale = .63;
      ["bm-f", "bm-b"].forEach((id, side) => {
        const drawn = document.querySelector(`#${id} > g`);  // la mitad del cuerpo, que se repite en espejo
        for (const flip of [1, -1]) {
          c.save();
          c.translate(X + 100 + side * 125, at + 24);
          c.scale(flip * scale, scale);
          c.fillStyle = "#2d2e32";
          c.beginPath(); c.ellipse(0, 27, 15, 20, 0, 0, 7); c.fill();
          drawn?.querySelectorAll("path").forEach(p => {
            const key = /--g-([a-z]+)/.exec(p.getAttribute("style") || "")?.[1];
            c.fillStyle = !key ? "#2d2e32" : look.getPropertyValue(`--g-${key}`).trim() || "#46484d";
            c.fill(new Path2D(p.getAttribute("d")));
          });
          c.restore();
        }
      });
      text("Mi músculo del año", X + 350, at + 112, 36, {fill: SOFT});
      text(y.muscle[0], X + 348, at + 186, 74, {weight: 800, wide: 500});
      text(y.muscle[1], X + 350, at + 238, 36, {fill: SOFT});
      at += 330;
    }
    if (y.rows.length) {
      box(X, at, W - 2 * X, row * y.rows.length + 24);
      y.rows.forEach(([name, before, after], n) => {
        const base = at + 12 + row * n;
        if (n) { c.fillStyle = "#2c2c30"; c.fillRect(X + 40, base, W - 2 * X - 80, 2); }
        text(name, X + 40, base + row / 2 + 13, 38, {weight: 600, wide: 560});
        if (before) text(before, W - X - 40, base + row / 2 - 14, 30, {fill: SOFT, align: "right"});
        text(after, W - X - 40, base + row / 2 + (before ? 30 : 15), 44, {weight: 750, align: "right"});
      });
    }
    return new Promise(done => canvas.toBlob(done, "image/png"));
  }

  function reportPdf(sheet) {
    const W = 595, H = 842, M = 42, pages = [];
    let ops = [], y = H - M;
    const odd = {"–": "\x96", "—": "\x97", "…": "\x85", "‘": "\x91", "’": "\x92", "“": "\x93", "”": "\x94", "•": "\x95", "€": "\x80", "▲": "+", "▼": "-", "−": "-"};
    const enc = s => [...String(s)].map(c => odd[c] ?? (c.charCodeAt(0) < 256 ? c : "?")).join("").replace(/[\\()]/g, m => `\\${m}`);
    const width = (s, size, bold) => s.length * size * (bold ? 0.57 : 0.51);
    const turn = () => { pages.push(ops); ops = []; y = H - M; };
    const need = h => { if (y - h < M) turn(); };
    const text = (s, x, size, bold = false, gray = 0) => ops.push(`${gray} g BT /${bold ? "F2" : "F1"} ${size} Tf ${x.toFixed(1)} ${y.toFixed(1)} Td (${enc(s)}) Tj ET`);
    const rule = gray => ops.push(`${gray} G 0.5 w ${M} ${(y - 3).toFixed(1)} m ${W - M} ${(y - 3).toFixed(1)} l S`);
    const wrap = (s, size, bold, room) => {
      const lines = [];
      let now = "";
      for (const word of s.split(/\s+/).filter(Boolean)) {
        const next = now ? `${now} ${word}` : word;
        if (now && width(next, size, bold) > room) { lines.push(now); now = word; } else now = next;
      }
      return now ? [...lines, now] : lines;
    };
    const para = (s, size, bold = false, gray = 0, after = 4) => {
      for (const line of wrap(s, size, bold, W - 2 * M)) { need(size * 1.4); y -= size * 1.4; text(line, M, size, bold, gray); }
      y -= after;
    };
    const table = el => {
      const rows = [...el.querySelectorAll("tr")].map(tr => [...tr.children].map(td => td.textContent.replace(/\s+/g, " ").trim()));
      const cols = Math.max(...rows.map(r => r.length)), wide = cols > 5;
      const first = wide ? 150 : (W - 2 * M) * 0.45, rest = (W - 2 * M - first) / Math.max(cols - 1, 1), size = wide ? 7.5 : 9.5;
      rows.forEach((row, i) => {
        need(size * 2);
        y -= size * 1.7;
        row.forEach((cell, j) => {
          const room = j ? rest - 3 : first - 4;
          let shown = cell;
          while (shown.length > 1 && width(shown, size, false) > room) shown = shown.slice(0, -1);
          text(shown, j ? M + first + rest * (j - 1) : M, size, i === 0 || (wide && j === 0), i === 0 ? 0.35 : 0);
        });
        rule(0.85);
      });
      y -= 8;
    };
    for (const el of sheet.querySelectorAll("h1, header p, h2, table, :scope > p, li, footer p")) {
      const said = el.textContent.replace(/\s+/g, " ").trim();
      if (el.tagName === "H1") para(said, 18, true, 0, 2);
      else if (el.tagName === "H2") { y -= 8; para(said, 12.5, true, 0, 0); rule(0.6); y -= 6; }
      else if (el.tagName === "TABLE") table(el);
      else if (el.tagName === "LI") para(`• ${said}`, 10);
      else if (el.closest("footer")) para(said, 8.5, false, 0.35, 2);
      else if (el.closest("header")) para(said, 10, false, 0.35, 8);
      else para(said, 10);
    }
    pages.push(ops);
    const objects = [];
    const add = body => { objects.push(body); return objects.length; };
    add("<< /Type /Catalog /Pages 2 0 R >>");
    add("");  // las páginas: se completa abajo
    const font = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>");
    const bold = add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>");
    const kids = pages.map((page, i) => {
      const stream = `${page.join("\n")}\n0 g BT /F1 8 Tf ${M} 24 Td (${enc(`Pulsar · página ${i + 1} de ${pages.length}`)}) Tj ET`;
      const body = add(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
      return add(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 ${font} 0 R /F2 ${bold} 0 R >> >> /Contents ${body} 0 R >>`);
    });
    objects[1] = `<< /Type /Pages /Kids [${kids.map(k => `${k} 0 R`).join(" ")}] /Count ${kids.length} >>`;
    let out = "%PDF-1.4\n";
    const at = [];
    objects.forEach((body, i) => { at.push(out.length); out += `${i + 1} 0 obj\n${body}\nendobj\n`; });
    const xref = out.length;
    out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${at.map(n => `${String(n).padStart(10, "0")} 00000 n \n`).join("")}`;
    out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
    return Uint8Array.from(out, c => c.charCodeAt(0) & 255);
  }

  function mount(P, root = document) {
    if (active) active.dispose();
    registerLocale();
    const html = document.documentElement;
    const host = root === document ? (document.querySelector(".viz-root") || document.body) : root;
    const $ = sel => root.querySelector(sel);
    const $$ = sel => Array.from(root.querySelectorAll(sel));
    const listeners = [], observers = [], timers = new Set();
    const on = (target, type, handler, options) => {
      target.addEventListener(type, handler, options);
      listeners.push([target, type, handler, options]);
    };

    const CHARTS = P.charts || {}, D = P.days, THEMES = P.themes, SPAN = P.span;
    const N = D.dates.length, LAST = N - 1, T0 = ms(D.dates[0]);
    const FULL = [ms(SPAN.first) - DAY, ms(SPAN.last) + DAY];
    const WEEK0 = D.w && D.w.start.length ? ms(D.w.start[0]) : T0;
    const S = {theme: saved(KEYS.theme, "auto"), sel: LAST, peek: null, range: FULL.slice(), frame: 0,
      anchor: null, anchorTop: null};  // anchor: el gráfico que estás tocando, que no debe moverse
    if (!["auto", "light", "dark"].includes(S.theme)) S.theme = "auto";
    const views = new Map();  // gráficos dibujados en la página: id -> vista
    const hidden = {};  // trazos apagados desde la leyenda: id -> Set
    const figures = {};
    let viewer = null, sheet = null, sheetCard = null;

    // el informe para tu médico: se abre en su diálogo y al imprimir sale solo él
    $$("[data-health-report]").forEach(b => on(b, "click", () => {
      const doc = document.querySelector("[data-health-doc]");
      if (doc && !doc.open) doc.showModal();
    }));
    $$("[data-doc-close]").forEach(b => on(b, "click", () => b.closest("dialog")?.close()));
    // guardar o compartir el informe: el PDF se arma aquí mismo, sin imprimir (en el iPhone, desde el ícono de inicio, no se puede imprimir)
    $$("[data-doc-pdf]").forEach(b => on(b, "click", async () => {
      const sheet = b.closest("dialog")?.querySelector(".doc-sheet");
      if (!sheet) return;
      const name = `informe-salud-${new Date().toISOString().slice(0, 10)}.pdf`;
      const file = new File([reportPdf(sheet)], name, {type: "application/pdf"});
      if (navigator.canShare?.({files: [file]})) {
        try { await navigator.share({files: [file], title: "Informe de salud"}); return; } catch (e) { if (e?.name === "AbortError") return; }
      }
      const url = URL.createObjectURL(file), link = Object.assign(document.createElement("a"), {href: url, download: name});
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }));
    // tu año como imagen: se dibuja aquí mismo, sin nada de afuera, y sale por «Compartir» o se descarga
    $$("[data-year-share]").forEach(b => on(b, "click", async () => {
      const y = JSON.parse(b.dataset.yearShare), blob = await yearImage(y, b.closest(".yr")?.querySelector(".bm-mini"));
      if (!blob) return;
      const file = new File([blob], `mi-${y.year}.png`, {type: "image/png"});
      if (navigator.canShare?.({files: [file]})) {
        try { await navigator.share({files: [file]}); return; } catch (e) { if (e?.name === "AbortError") return; }
      }
      const url = URL.createObjectURL(file), link = Object.assign(document.createElement("a"), {href: url, download: file.name});
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    }));
    $$("[data-doc-print]").forEach(b => on(b, "click", () => {
      document.documentElement.classList.add("printing-doc");
      const done = () => { document.documentElement.classList.remove("printing-doc"); window.removeEventListener("afterprint", done); };
      window.addEventListener("afterprint", done);
      window.print();
      setTimeout(done, 60000);  // por si el navegador no avisa que terminó
    }));

    // tu ciclo (ciclo_vista.py): se marca aquí y lo calcula el servidor
    const cycle = $("[data-cycle]");
    if (cycle) {
      const all = s => Array.from(cycle.querySelectorAll(s)), one = s => cycle.querySelector(s);
      const note = (datos, label, extra = {}) => window.PulsarEntreno?.later({accion: "diario", datos: {ciclo: datos}, label, ...extra});
      const done = (b, text) => { (b.querySelector(".label") || b).textContent = text; b.disabled = true; };
      const local = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
      const phone = day => (local() > day ? local() : day);  // la página puede ser de ayer: «hoy» es el día del teléfono
      const KEY = `pulsar-ciclo-${window.PulsarPerfil?.() || ""}`;
      const mine = {get() { try { return localStorage.getItem(KEY) === "1"; } catch (e) { return false; } },
        set(on) { try { if (on) localStorage.setItem(KEY, "1"); else localStorage.removeItem(KEY); } catch (e) { /* nada */ } }};
      // oculto: se ve solo donde lo pediste
      cycle.classList.toggle("is-open", mine.get());
      all("[data-cycle-show]").forEach(b => on(b, "click", () => { mine.set(true); cycle.classList.add("is-open"); }));
      all("[data-cycle-private]").forEach(b => on(b, "click", () => {
        const hide = b.dataset.cyclePrivate === "1";
        if (hide) mine.set(true);
        cycle.classList.add("is-open");
        note({privado: hide}, "Guardando…");
        b.setAttribute("aria-checked", String(hide));
        b.dataset.cyclePrivate = hide ? "0" : "1";
      }));
      all("[data-cycle-start]").forEach(b => on(b, "click", () => {
        const {cycleInstead: old, cycleWas: was} = b.dataset, label = b.querySelector(".label"), idle = label.textContent;
        if (old && b.dataset.armed !== "1") {  // anotaste una hace pocos días: el segundo toque la reemplaza
          b.dataset.armed = "1";
          label.textContent = `¿En vez del ${was}? Toca de nuevo`;
          setTimeout(() => { b.dataset.armed = "0"; if (!b.disabled) label.textContent = idle; }, 5000);
          return;
        }
        note({inicio: phone(b.dataset.cycleStart), ...(old ? {en_vez: old} : {})}, "Anotando…");
        done(b, "Anotado ✓");
      }));
      all("[data-cycle-other]").forEach(b => on(b, "click", () => {  // «Me llegó otro día»: a tus fechas, con el día por elegir
        const add = one(".cy-chips .is-add"), fold = add?.closest("details");
        if (!add) return;
        if (fold) fold.open = true;
        if (add.getAttribute("aria-expanded") !== "true") add.click();
        add.scrollIntoView({behavior: "smooth", block: "center"});
      }));
      // tus fechas: tocar una abre su día debajo; tocarla de nuevo lo cierra
      const box = one("#cy-date"), chips = all("[data-cycle-date]"), day = one("[data-cycle-day]");
      let picked = null;
      const empty = () => day.closest(".date-pick").classList.toggle("is-empty", !day.value);
      chips.forEach(b => on(b, "click", () => {
        picked = picked === b ? null : b;
        chips.forEach(x => x.setAttribute("aria-expanded", String(x === picked)));
        box.hidden = !picked;
        if (!picked) return;
        const noted = b.hasAttribute("data-cycle-noted");
        one("[data-cycle-drop]").hidden = !noted;
        one("[data-cycle-save]").hidden = noted;
        day.closest("label").hidden = noted;
        one("[data-cycle-ask]").textContent = b.dataset.cycleDate ? "Corrígela si fue otro día" : "¿Qué día te llegó?";
        day.value = b.dataset.cycleDate;
        empty();
      }));
      if (day) on(day, "input", empty);
      all("[data-cycle-save]").forEach(b => on(b, "click", () => {
        if (!day.value) { day.focus(); return; }
        note({fechas: [day.value]}, "Anotando…");
        picked.classList.add("is-on");
        picked.innerHTML = `<b>${+day.value.slice(8)} ${MONTHS[+day.value.slice(5, 7) - 1]}</b><small>anotada</small>`;
        picked.disabled = true;
        picked.setAttribute("aria-expanded", "false");
        box.hidden = true;
        picked = null;
      }));
      all("[data-cycle-drop]").forEach(b => on(b, "click", () => {
        note({borrar: picked.dataset.cycleDate}, "Borrando…");
        picked.remove();
        box.hidden = true;
        picked = null;
      }));
      all("[data-cycle-pills]").forEach(b => on(b, "click", () => {
        all("[data-cycle-pills]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
        note({anticonceptivo: b.dataset.cyclePills}, "Guardando…", {unico: "ciclo-anticonceptivo"});
      }));
      // «Prepararme» abre y cierra lo de tu carrera
      all("[data-cycle-open]").forEach(b => on(b, "click", () => {
        const panel = document.getElementById(b.getAttribute("aria-controls"));
        if (!panel) return;
        panel.hidden = !panel.hidden;
        b.setAttribute("aria-expanded", String(!panel.hidden));
        if (!panel.hidden) panel.scrollIntoView({behavior: "smooth", block: "nearest"});
      }));
      // una sesión: dejarla, o cambiarla por la suave
      all("[data-cycle-keep]").forEach(b => on(b, "click", () => {
        note({dejar: b.dataset.cycleKeep}, "Guardando…", {callado: true});
        const swap = b.closest("[data-cycle-swap]");
        if (swap) swap.remove(); else b.closest(".cy-two").remove();
      }));
      all("[data-cycle-ease]").forEach(b => on(b, "click", () => {
        window.PulsarEntreno?.later({accion: "plan-carrera", datos: {hacer: "suavizar", sesion: b.dataset.cycleEase}, label: "Cambiando tu sesión…"});
        b.parentElement.querySelectorAll("button").forEach(x => { x.disabled = true; });
        done(b, "Cambiándola…");
      }));
      // el aviso del día antes va solo a este teléfono (nube.js)
      all("[data-cycle-notify]").forEach(b => {
        if (!window.PulsarEquipo) { b.parentElement.remove(); return; }
        const other = () => {  // el aviso va a otro teléfono: aquí se puede pedir para este
          const here = window.PulsarEquipo();
          if (!b.dataset.cyclePhone || !here || here === b.dataset.cyclePhone || b.disabled) return;
          b.dataset.cycleNotify = "1";
          (b.querySelector(".label") || b).textContent = "Avísame en este teléfono";
        };
        other();
        setTimeout(other, 3000);
        on(b, "click", () => {
          const wants = b.dataset.cycleNotify === "1", here = wants ? window.PulsarEquipo() : "";
          if (wants && !here) return window.PulsarAvisos();  // primero hay que activar los avisos en este teléfono
          note({avisar: here}, "Guardando…");
          done(b, wants ? "Te aviso ✓" : "Sin aviso ✓");
        });
      });
      // cómo te sientes: se ve al tiro y se guarda solo
      const feel = one("[data-cycle-today]");
      if (feel) {
        const six = all("[data-cycle-feel]"), levels = all("[data-cycle-level]"), swap = one("[data-cycle-swap]"), made = feel.dataset.cycleToday, now = phone(made);
        const pressed = list => list.filter(x => x.getAttribute("aria-pressed") === "true");
        if (now !== made) [...six, ...levels].forEach(x => x.setAttribute("aria-pressed", "false"));  // lo marcado era de ayer
        const paint = () => {
          const what = pressed(six).map(x => x.dataset.cycleFeel), much = Number(pressed(levels)[0]?.dataset.cycleLevel || 0);
          one("[data-cycle-levels]").hidden = !what.length;
          one("[data-cycle-tips]").hidden = !what.length;
          all("[data-cycle-tip]").forEach(x => { x.hidden = !what.includes(x.dataset.cycleTip); });
          one("[data-cycle-strong]").hidden = much !== 3;
          if (swap) swap.hidden = !(what.length && much >= 2 && now === made);
          return {fecha: now, que: what, cuanto: what.length ? much : 0};
        };
        const save = () => note({sentir: paint()}, "Guardando cómo te sientes…", {callado: true, unico: `ciclo-sentir-${now}`, wait: 2500});
        six.forEach(b => on(b, "click", () => {
          b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
          if (!pressed(six).length) levels.forEach(x => x.setAttribute("aria-pressed", "false"));
          save();
        }));
        levels.forEach(b => on(b, "click", () => {
          const was = b.getAttribute("aria-pressed") === "true";
          levels.forEach(x => x.setAttribute("aria-pressed", String(x === b && !was)));
          save();
        }));
        paint();
      }
    }

    // tu diario de hábitos: marcar se ve al tiro y se guarda solo, sin mensajes; nada pide respuesta
    $$("[data-diary]").forEach(box => {
      const marks = Array.from(box.querySelectorAll("[data-diary-mark]")), said = $("[data-diary-said]");
      const name = b => (b.lastChild?.textContent || b.textContent).trim().toLowerCase();
      let wait = 0;
      const paint = () => {
        const picked = marks.filter(b => b.getAttribute("aria-pressed") === "true").map(name);
        if (said) said.textContent = picked.length > 1 ? `${picked.slice(0, -1).join(", ")} y ${picked.at(-1)}` : picked[0] || said.dataset.idle || "";
      };
      const send = () => {
        const picked = marks.filter(b => b.getAttribute("aria-pressed") === "true").map(b => b.dataset.diaryMark);
        window.PulsarEntreno?.later({accion: "diario", datos: {habitos: {fecha: box.dataset.diaryDay, marcas: picked}}, label: "Guardando tu diario…",
          callado: true, unico: `diario-${box.dataset.diaryDay}`});
      };
      marks.forEach(b => on(b, "click", () => {
        const now = b.getAttribute("aria-pressed") !== "true", none = b.dataset.diaryMark === "nada";
        b.setAttribute("aria-pressed", String(now));
        if (now) marks.forEach(x => { if (x !== b && (none || x.dataset.diaryMark === "nada")) x.setAttribute("aria-pressed", "false"); });
        paint();
        clearTimeout(wait);
        wait = setTimeout(send, 1200);  // varios toques seguidos se guardan juntos
      }));
    });

    const mode = () => S.theme === "auto" ? (dark.matches ? "dark" : "light") : S.theme;
    const shown = () => S.peek === null ? S.sel : S.peek;
    const dayMs = i => T0 + i * DAY;
    const value = (field, i) => {
      if (field.startsWith("w.")) {
        const w = Math.floor((dayMs(i) - WEEK0) / (7 * DAY));
        const col = D.w[field.slice(2)];
        return col && w >= 0 && w < col.length ? col[w] : null;
      }
      const col = D.v[field];
      return col ? col[i] : null;
    };
    const stateColors = key => {
      const k = D.scale[key];
      return k === undefined ? "" : `--c-l:${THEMES.light["div" + k]};--c-d:${THEMES.dark["div" + k]}`;
    };
    const swatch = key => `<span class="swatch" style="${stateColors(key)}" aria-hidden="true"></span>`;
    const scaleSwatch = k => `<span class="swatch" style="--c-l:${THEMES.light["div" + k]};--c-d:${THEMES.dark["div" + k]}" aria-hidden="true"></span>`;

    function figure(id) {
      const key = id + "|" + mode();
      if (!figures[key]) {
        const walk = resolver(THEMES[mode()]);
        figures[key] = {data: walk(CHARTS[id].data), layout: walk(CHARTS[id].layout)};
      }
      return figures[key];
    }

    // Un gráfico de otra pestaña no tiene ancho: se anota que cambió y se dibuja al volver a verlo.
    const isShown = gd => gd.getClientRects().length > 0;

    function render(view) {
      if (view.page && !isShown(view.gd)) { view.dirty = true; return Promise.resolve(); }
      view.dirty = false;
      const chart = CHARTS[view.id];
      const base = figure(view.id);
      const off = hidden[view.id] || new Set();
      const data = base.data.map((t, i) => off.has(i) ? Object.assign({}, t, {visible: false}) : t);
      const layout = Object.assign({}, base.layout, {xaxis: Object.assign({}, base.layout.xaxis),
        yaxis: Object.assign({}, base.layout.yaxis)});
      if (chart.time) {
        const range = view.range();
        layout.xaxis.range = [stamp(range[0]), stamp(range[1])];
        layout.xaxis.autorange = false;
        if (!chart.fixed) {
          const y = fitY(data, layout, range);
          if (y) { layout.yaxis.range = y; layout.yaxis.autorange = false; }
        }
      } else if (window.matchMedia("(pointer: coarse)").matches) {
        layout.dragmode = false;
      }
      if (view.decorate) view.decorate(layout);
      const config = Object.assign({}, BASE_CONFIG, {staticPlot: !!chart.time});
      view.lastRange = chart.time ? view.range() : null;
      return Plotly.react(view.gd, data, layout, config).then(() => {
        if (!view.bound) {
          view.bound = true;
          view.gd.on("plotly_afterplot", () => place(view));
        }
        place(view);
      });
    }

    // ---- la marca del día elegido en cada gráfico
    function place(view) {
      if (!CHARTS[view.id].time) return;
      const box = plotBox(view.gd);
      if (!box) return;
      if (!view.marker || !view.marker.isConnected) {
        view.marker = document.createElement("div");
        view.marker.className = "marker";
        view.tip = document.createElement("div");
        view.tip.className = "tip";
        view.tip.hidden = true;
        view.gd.append(view.marker, view.tip);
      }
      const i = shown();
      const [r0, r1] = view.range();
      const x = box.l + (dayMs(i) - r0) / (r1 - r0) * box.w;
      const inside = x >= box.l - 0.5 && x <= box.l + box.w + 0.5;
      view.marker.hidden = !inside;
      view.marker.classList.toggle("pinned", S.peek === null);
      view.marker.style.left = `${x}px`;
      view.marker.style.top = `${box.t}px`;
      view.marker.style.height = `${box.h}px`;
      if (!view.tip.hidden) {
        view.tip.textContent = shortLabel(i);
        const half = view.tip.offsetWidth / 2 + 2, width = view.gd.clientWidth || box.l + box.w;
        view.tip.style.left = `${clamp(x, Math.max(box.l + 34, half), Math.min(box.l + box.w - 34, width - half))}px`;
        // justo encima del gráfico, pero nunca más arriba del recuadro: ahí está la leyenda con los valores del día
        view.tip.style.top = `${Math.max(box.t, view.tip.offsetHeight + 4)}px`;
      }
    }

    function indexAt(view, clientX) {
      const box = plotBox(view.gd);
      if (!box) return null;
      const rect = view.gd.getBoundingClientRect();
      const [r0, r1] = view.range();
      const t = r0 + clamp((clientX - rect.left - box.l) / box.w, 0, 1) * (r1 - r0);
      return clamp(Math.round((t - T0) / DAY), 0, LAST);
    }

    function shortLabel(i) {
      const p = dateParts(D.dates[i]);
      return `${WEEKDAYS_SHORT[p.weekday]} ${p.day} ${MONTHS[p.month]}${p.year !== dateParts(D.dates[LAST]).year ? " " + p.year : ""}`;
    }

    // ---- leyendas con los valores del día
    function legendText(entry, i) {
      const unit = entry.u || "";
      if (entry.k === "state") {
        const key = (D[entry.f] || [])[i];
        return key ? D.labels[key] : "—";
      }
      if (entry.k === "range") {
        const [a, b] = entry.f.map(f => value(f, i));
        return a === null || b === null || a === undefined || b === undefined ? "—" : `${fmt(a, entry.d)}–${fmt(b, entry.d)}${unit}`;
      }
      const v = value(entry.f, i);
      if (entry.k === "hours") return hours(v);
      return v === null || v === undefined ? "—" : fmt(v, entry.d, !!entry.s) + unit;
    }

    function fillLegend(box, id, i) {
      if (!box) return;
      const entries = CHARTS[id].legend || [];
      box.querySelectorAll("[data-lg]").forEach(el => {
        const entry = entries[+el.dataset.lg];
        if (!entry) return;
        const v = el.querySelector("[data-v]");
        if (v) v.textContent = legendText(entry, i);
        if (entry.k === "state") {
          const mk = el.querySelector(".mk");
          const key = (D[entry.f] || [])[i];
          if (mk) { mk.className = "mk mk-state"; mk.setAttribute("style", stateColors(key) || "--c-l:transparent;--c-d:transparent"); }
        }
        if (el.tagName === "BUTTON") el.setAttribute("aria-pressed", String(!(entry.i || []).some(t => (hidden[id] || new Set()).has(t))));
      });
    }

    function legendHtml(id) {
      return (CHARTS[id].legend || []).map((e, n) => {
        const tag = e.i ? "button" : "span";
        const style = e.k === "state" ? "" : ` style="--c-l:${resolveToken(e.c, "light")};--c-d:${resolveToken(e.c, "dark")}"`;
        const mark = e.m === "none" ? "" : `<i class="mk mk-${e.m}"${style} aria-hidden="true"></i>`;
        return `<${tag} ${tag === "button" ? 'type="button" ' : ""}class="lg" data-lg="${n}">${mark}` +
          `<span class="lg-t">${esc(e.t)}</span> <b class="lg-v" data-v>—</b></${tag}>`;
      }).join("");
    }
    function resolveToken(token, theme) { return resolver(THEMES[theme])(token); }

    // Cada valor de la leyenda ocupa siempre lo mismo que el más ancho que puede mostrar en todo el historial:
    // así la leyenda no pasa de una línea a dos al cambiar de día y el gráfico de abajo no salta.
    const legendEm = {};  // id -> ancho (en em) reservado para cada valor
    function legendForms(entry) {
      const forms = new Set(["—"]);
      for (let i = 0; i <= LAST; i++) forms.add(legendText(entry, i).replace(/[0-9]/g, "0"));  // números de igual ancho
      return forms;
    }
    function sizeLegends() {
      const boxes = $$("[data-chart]").map(c => [c.querySelector("[data-legend]"), c.dataset.chart])
        .filter(([box, id]) => box && CHARTS[id] && (CHARTS[id].legend || []).length);
      const todo = boxes.filter(([, id]) => !legendEm[id]);
      if (todo.length) {
        const probe = document.createElement("div");  // se mide todo de una vez, sin que se vea
        probe.className = "legend lg-probe";
        probe.setAttribute("aria-hidden", "true");
        const jobs = [];
        for (const [, id] of todo) {
          legendEm[id] = [];
          CHARTS[id].legend.forEach((entry, n) => {
            for (const text of legendForms(entry)) {
              const item = document.createElement("span");
              const v = document.createElement("b");
              item.className = "lg";
              v.className = "lg-v";
              v.textContent = text;
              item.append(v);
              probe.append(item);
              jobs.push([id, n, v]);
            }
          });
        }
        host.append(probe);  // fuera de las pestañas, para que se pueda medir; con las mismas letras que una leyenda
        for (const [id, n, v] of jobs) {
          const em = v.getBoundingClientRect().width / (parseFloat(getComputedStyle(v).fontSize) || 13);
          legendEm[id][n] = Math.max(legendEm[id][n] || 0, em);
        }
        probe.remove();
      }
      for (const [box, id] of boxes) applyLegendWidths(box, id);
    }
    function applyLegendWidths(box, id) {
      const widths = legendEm[id];
      if (!box || !widths) return;
      box.querySelectorAll("[data-lg]").forEach(el => {
        const v = el.querySelector("[data-v]"), em = widths[+el.dataset.lg];
        if (v && em) v.style.minWidth = `${(em + 0.05).toFixed(3)}em`;
      });
    }

    function toggleTrace(id, n) {
      const entry = (CHARTS[id].legend || [])[n];
      if (!entry || !entry.i) return;
      const set = hidden[id] || (hidden[id] = new Set());
      const off = entry.i.every(t => set.has(t));
      entry.i.forEach(t => off ? set.delete(t) : set.add(t));
      const view = views.get(id);
      if (view && view.drawn) render(view);
      if (viewer && viewer.view && viewer.view.id === id) render(viewer.view);
      paint();
    }

    // ---- «Tu día»
    // Todos los días tienen la misma forma: las mismas filas y un renglón por dato, con «—» si falta. En el teléfono y
    // la tableta la tarjeta va arriba de los gráficos y así mide siempre lo mismo: los gráficos no se mueven al recorrer
    // los días. Ahí cada entrenamiento es una etiqueta corta (tipo y km, o el tiempo) que abre el día completo; en la hoja del
    // día y en pantallas anchas, donde la tarjeta va al lado de los gráficos, cada entrenamiento trae todo su detalle.
    const HAS_RECOVERY = ["hrv", "hrvw", "rhr", "sleep"].some(f => (D.v[f] || []).some(x => x !== null && x !== undefined));
    function dayHtml(i, {page = false} = {}) {
      const iso = D.dates[i], p = dateParts(iso);
      const v = f => { const x = value(f, i); return x === undefined ? null : x; };
      const cell = (label, main, sub) => `<div><dt>${label}</dt><dd>${main}<small>${sub || "&nbsp;"}</small></dd></div>`;
      const head = `<header class="dc-head"><div class="dc-when"><p class="eyebrow">${WEEKDAYS[p.weekday]}</p>` +
        `<h3>${longDate(iso)}</h3></div>${i === LAST ? '<span class="badge">Hoy</span>' : ""}</header>`;
      const chips = [];
      if (D.races[iso]) chips.push(`<span class="chip">🏁 ${esc(D.races[iso])}</span>`);
      for (const [f, label] of [["fatigue", "fatiga"], ["phase", "fase"]]) {
        const key = D[f][i];
        if (key) chips.push(`<span class="chip">${swatch(key)}${esc(D.labels[key])} <small>· ${label}</small></span>`);
      }
      if (!chips.length) chips.push('<span class="chip chip-none">Sin estado ese día</span>');
      const ctl7 = i >= 7 && v("ctl") !== null && D.v.ctl[i - 7] !== null && D.v.ctl[i - 7] !== undefined
        ? v("ctl") - D.v.ctl[i - 7] : null;
      const arrow = x => x > 0.05 ? "▲" : x < -0.05 ? "▼" : "■";
      const load = v("load");
      let out = head + `<div class="dc-states">${chips.join("")}</div><dl class="dc-grid">` + [
        cell("Frescura", fmt(v("tsb"), 1, true), v("form") !== null ? `${fmt(v("form"), 0, true)}% de tu Fitness` : ""),
        cell("Fitness", fmt(v("ctl")), ctl7 !== null ? `${arrow(ctl7)} ${fmt(Math.abs(ctl7))} en 7 días` : ""),
        cell("Fatiga", fmt(v("atl")), ""),
        cell("Carga del día", fmt(load, 0), load ? `aeróbica ${fmt(v("la"), 0)} · fuerza ${fmt(v("ls"), 0)}` : "descanso"),
        ...(D.runner === false ? [] : [  // a quien casi no corre no se le llena el día de guiones
          cell("Tendencia al correr", fmt(v("trend"), 2, true), ""),
          cell("Nivel de corredor", fmt(v("level"), 3), v("level") !== null ? "m/latido" : ""),
        ]),
      ].join("") + "</dl>";
      if (HAS_RECOVERY) {  // si tu reloj mide la recuperación, la sección está todos los días
        const hrv = v("hrv"), hrvw = v("hrvw"), low = v("hrvl"), high = v("hrvh"), rhr = v("rhr");
        const need = D.v.need ? v("need") : null;  // los datos publicados antes de esta versión no lo traen
        const band = low !== null && high !== null;
        const where = !band || hrvw === null ? "" : hrvw < low ? '<span class="down-bad">promedio bajo tu rango</span>'
          : hrvw > high ? "promedio sobre tu rango" : "promedio en tu rango";
        const odd = f => !D.v[f] || !v(f) ? "" : v(f) > 0 ? "más alta que lo normal en ti" : "más baja que lo normal en ti";
        // respiración y temperatura: solo si tu reloj las mide
        const nightly = (f, label, unit, signed) => !D.v[f] ? [] : [cell(label, v(f) !== null ? `${fmt(v(f), 1, signed)} ${unit}` : "—",
          v(f) === null ? "" : odd(`${f}x`) || "normal en ti")];
        out += '<h4>Recuperación</h4><dl class="dc-grid">' + [
          cell("VFC anoche", hrv !== null ? `${fmt(hrv, 0)} ms` : "—",
            odd("hrvx") || (hrvw !== null ? `promedio 7 días: ${fmt(hrvw, 0)}` : "")),
          cell("Tu rango de VFC", band ? `${fmt(low, 0)}–${fmt(high, 0)} ms` : "—", where),
          cell("Pulso en reposo", rhr !== null ? `${fmt(rhr, 0)} lpm` : "—", ""),
          cell("Sueño", hours(v("sleep")), [need !== null ? `necesitabas ${hours(need)}` : "",
            v("sleeps") !== null ? `puntaje ${fmt(v("sleeps"), 0)}` : ""].filter(Boolean).join(" · ")),
          ...nightly("resp", "Respiración de noche", "por min", false),
          ...nightly("temp", "Temperatura de la piel", "°C", true),
        ].join("") + "</dl>";
      }
      const acts = D.acts[iso] || [];
      out += `<h4>Actividades${acts.length > 1 ? ` · ${acts.length}` : ""}</h4>`;
      if (page) out += '<div class="dc-chips">' + (acts.map(a => {
        const what = a.km !== null ? `${fmt(a.km, 2)} km` : a.g && a.g.s ? `${a.g.s} ${a.g.s === 1 ? "serie" : "series"}` : clock(a.t);
        const flag = a.spike ? scaleSwatch(SPIKES[a.spike[1]] || 3) : "";
        return `<button type="button" class="chip act-chip" data-act-open aria-label="${esc(`${a.n}: ${what}. Ver el día completo`)}">` +
          `${flag}<b>${esc(a.k)}</b><span>${what}</span></button>`;
      }).join("") || '<span class="chip chip-none">Descanso</span>') + "</div>";
      if (!acts.length) return out + '<p class="muted dc-rest">Sin actividades: día de descanso.</p>';
      return out + '<ul class="dc-acts">' + acts.map(a => {
        const g = a.g;  // lo anotado en Hevy
        const stats = [a.km !== null ? `${fmt(a.km, 2)} km` : "", clock(a.t), a.p || "", a.hr ? `${a.hr} lpm` : "",
          g ? `${g.s} ${g.s === 1 ? "serie dura" : "series duras"}` : "", g && g.e !== null ? `RPE ${fmt(g.e, 1)}` : "",
          g && g.f ? `${g.f} al fallo` : "",
          a.trimp !== null ? `carga ${a.trimp}` : ""].filter(Boolean).map(s => `<span>${s}</span>`).join("");
        const spike = a.spike ? `<p class="act-warn">${scaleSwatch(SPIKES[a.spike[1]] || 3)}${fmt(a.spike[0], 0, true)}% sobre ` +
          `tu salida más larga del mes anterior (${fmt(a.spike[2])} km): pico ${esc(a.spike[1])}</p>` : "";
        const drift = a.drift !== null ? `<p class="act-note">Desacople del pulso: ${fmt(a.drift, 1)}%` +
          `${a.drift >= 5 ? " · tu pulso se despegó en la segunda mitad" : ""}</p>` : "";
        const note = g && g.m ? '<p class="act-note">Carga según tu esfuerzo anotado en Hevy</p>'
          : a.est ? '<p class="act-note">Sin Hevy: carga estimada con tu esfuerzo típico en Hevy</p>' : "";
        const lifts = g && g.x.length ? '<ul class="act-gym">' + g.x.map(([name, sets, best, detail]) =>
          `<li><div class="gym-row"><span>${esc(name)}</span><small>${sets} ${sets === 1 ? "serie" : "series"}` +
          `${best ? ` · ${esc(best)}` : ""}</small></div>${detail ? `<p class="gym-sets">${esc(detail)}</p>` : ""}</li>`
        ).join("") + "</ul>" : "";
        return `<li><div class="act-top"><b>${esc(a.n)}</b><span>${esc(a.k)}</span></div>` +
          `<div class="act-stats">${stats}</div>${spike}${drift}${note}${lifts}</li>`;
      }).join("") + "</ul>";
    }

    // ---- la barra del día
    const bar = $("[data-daybar]");
    const card = $("[data-day-card]");
    // tocar un entrenamiento abre el día completo, con todo su detalle
    if (card) on(card, "click", e => { if (e.target.closest("[data-act-open]")) openSheet(); });
    function paintBar(i) {
      if (!bar) return;
      const label = i === LAST ? "Hoy" : i === LAST - 1 ? "Ayer" : shortLabel(i);
      bar.querySelector("[data-day-label]").textContent = label;
      bar.querySelector("[data-day-sub]").textContent = i >= LAST - 1 ? shortDate(D.dates[i]) :
        (D.labels[D.fatigue[i]] || "");
      const dot = bar.querySelector("[data-day-dot]");
      if (dot) dot.setAttribute("style", stateColors(D.fatigue[i]));
      const input = bar.querySelector("[data-day-input]");
      if (input && document.activeElement !== input) input.value = D.dates[S.sel];
      bar.querySelectorAll("[data-step]").forEach(b => {
        b.disabled = +b.dataset.step < 0 ? i <= 0 : i >= LAST;
      });
      const today = bar.querySelector("[data-day-today]");
      if (today) today.hidden = S.sel === LAST;
    }

    // Red de seguridad: lo que estás mirando no se mueve. La tarjeta del día ya mide lo mismo todos los días; si
    // algo de más arriba igual cambiara de alto, la página se corre lo mismo y el gráfico que tocas (o el primero
    // que se ve) queda quieto. Chrome lo hace solo; Safari, no.
    function anchorNow() {
      if (S.anchor && S.anchor.isConnected) return S.anchor;
      const h = window.innerHeight || html.clientHeight;
      if (card) {
        const r = card.getBoundingClientRect();
        if (r.height && r.top >= 0 && r.top < h) return card;  // estás leyendo la tarjeta: su comienzo no se corre
      }
      for (const el of $$("[data-chart] .chart-plot")) {
        const r = el.getBoundingClientRect();
        if (r.height && r.bottom > 0 && r.top < h) return el;
      }
      return null;
    }

    function paint() {
      S.frame = 0;
      const i = shown();
      const anchor = anchorNow();
      // mientras arrastras, el gráfico vuelve siempre a donde empezaste: los redondeos no se acumulan
      const before = !anchor ? 0 : anchor === S.anchor && S.anchorTop !== null ? S.anchorTop
        : anchor.getBoundingClientRect().top;
      for (const view of views.values()) if (view.drawn) place(view);
      $$("[data-chart]").forEach(c => fillLegend(c.querySelector("[data-legend]"), c.dataset.chart, i));
      paintBar(i);
      if (card) card.innerHTML = dayHtml(i, {page: true});
      if (sheetCard && sheet && sheet.open) {
        sheetCard.innerHTML = dayHtml(i);
        sheet.querySelectorAll("[data-sstep]").forEach(b => { b.disabled = +b.dataset.sstep < 0 ? S.sel <= 0 : S.sel >= LAST; });
      }
      if (viewer && viewer.view && viewer.el.open) {
        place(viewer.view);
        fillLegend(viewer.legend, viewer.view.id, i);
        viewer.date.textContent = shortLabel(i);
        viewer.el.querySelectorAll("[data-vstep]").forEach(b => {
          b.disabled = +b.dataset.vstep < 0 ? S.sel <= 0 : S.sel >= LAST;
        });
      }
      if (anchor && anchor.isConnected) {
        const shift = anchor.getBoundingClientRect().top - before;
        if (Math.abs(shift) >= 0.5) (document.scrollingElement || html).scrollTop += shift;
      }
    }
    const schedule = () => { if (!S.frame) S.frame = requestAnimationFrame(paint); };

    function select(i, {reveal = false} = {}) {
      if (i === null || i === undefined || Number.isNaN(i)) return;
      S.sel = clamp(i, 0, LAST);
      S.peek = null;
      if (reveal) revealDay(S.sel);
      schedule();
    }
    function preview(i) {
      S.peek = i;
      schedule();
    }

    // Si el día elegido quedó fuera del período que se ve, el período se corre hasta él.
    function revealDay(i) {
      const t = dayMs(i);
      const [r0, r1] = S.range;
      if (t >= r0 + DAY / 2 && t <= r1 - DAY / 2) return;
      const span = r1 - r0;
      let start = t - span / 2;
      start = clamp(start, FULL[0], FULL[1] - span);
      S.range = [start, start + span];
      redraw();
    }

    // ---- período
    function setPeriod(days, {persist = true} = {}) {
      const span = days ? days * DAY : FULL[1] - FULL[0];
      const end = FULL[1];
      S.range = days ? [Math.max(FULL[0], end - span), end] : FULL.slice();
      if (S.sel < LAST && dayMs(S.sel) < S.range[0]) revealDay(S.sel);
      $$("[data-range]").forEach(b => b.setAttribute("aria-pressed", String(+b.dataset.range === days)));
      if (persist) store(KEYS.period, String(days));
      redraw();
    }
    function redraw() {
      for (const view of views.values()) if (view.drawn && CHARTS[view.id].time) render(view);
      schedule();
    }

    // ---- dibujar cada gráfico cuando se acerca a la pantalla
    function draw(id) {
      const gd = root.querySelector("#" + CSS.escape(id));
      if (!gd || !window.Plotly) return;
      let view = views.get(id);
      if (!view) {
        view = {id, gd, page: true, range: () => CHARTS[id].time ? S.range : null};
        views.set(id, view);
        if (CHARTS[id].time) bindScrub(view);
      }
      render(view).then(() => {
        view.drawn = true;
        if (CHARTS[id].time && view.lastRange !== S.range) render(view);  // el período cambió mientras dibujaba
        schedule();
      });
    }

    const lazy = "IntersectionObserver" in window ? new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (entry.isIntersecting) { lazy.unobserve(entry.target); draw(entry.target.id); }
      }
    }, {rootMargin: "400px 0px"}) : null;
    if (lazy) observers.push(lazy);

    function bindScrub(view) {
      const gd = view.gd;
      gd.tabIndex = 0;
      let touch = null;
      const tip = show => { if (view.tip) { view.tip.hidden = !show; } };
      // El gráfico que tocas queda quieto; mientras arrastras, en el mismo lugar donde empezó el arrastre.
      const hold = (fixed = false) => { S.anchor = gd; S.anchorTop = fixed ? gd.getBoundingClientRect().top : null; };
      const release = () => requestAnimationFrame(() => {  // después del último dibujo
        if (S.anchor === gd) { S.anchor = null; S.anchorTop = null; }
      });
      on(gd, "pointerdown", e => {
        hold();
        if (e.pointerType === "mouse") {
          if (e.button === 0) select(indexAt(view, e.clientX));
          return;
        }
        touch = {id: e.pointerId, x: e.clientX, y: e.clientY, live: false};
      });
      on(gd, "pointermove", e => {
        if (e.pointerType === "mouse") {
          if (!view.tip) return;
          hold();
          tip(true);
          if (e.buttons & 1) select(indexAt(view, e.clientX));  // arrastrar con el botón apretado también elige
          else preview(indexAt(view, e.clientX));
          return;
        }
        if (!touch || e.pointerId !== touch.id) return;
        const dx = e.clientX - touch.x, dy = e.clientY - touch.y;
        if (!touch.live) {
          if (Math.abs(dx) < 6 || Math.abs(dx) < Math.abs(dy)) return;
          touch.live = true;
          hold(true);
          try { gd.setPointerCapture(e.pointerId); } catch (err) { /* nada */ }
          tip(true);
        }
        select(indexAt(view, e.clientX));
      });
      const end = e => {
        if (!touch || e.pointerId !== touch.id) return;
        if (e.type === "pointerup" && !touch.live && Math.hypot(e.clientX - touch.x, e.clientY - touch.y) < 10) {
          select(indexAt(view, e.clientX));
          tip(true);
          const timer = setTimeout(() => { timers.delete(timer); tip(false); schedule(); }, 1300);
          timers.add(timer);
        } else {
          tip(false);
        }
        touch = null;
        schedule();
        release();
      };
      on(gd, "pointerup", end);
      on(gd, "pointercancel", end);
      on(gd, "pointerleave", e => {
        if (e.pointerType !== "mouse") return;
        tip(false);
        preview(null);
        release();
      });
      on(gd, "keydown", e => {
        const step = {ArrowLeft: -1, ArrowRight: 1}[e.key];
        if (step) { e.preventDefault(); select(S.sel + step, {reveal: true}); }
      });
    }

    // ---- vista ampliada
    function openViewer(id) {
      if (!CHARTS[id] || !window.Plotly) return;
      if (!viewer) viewer = buildViewer();
      const v = viewer;
      v.title.textContent = CHARTS[id].title;
      v.legend.innerHTML = legendHtml(id);
      applyLegendWidths(v.legend, id);
      v.legend.querySelectorAll("button[data-lg]").forEach(b => b.addEventListener("click", () => toggleTrace(id, +b.dataset.lg)));
      v.range = S.range.slice();
      v.view = {
        id, gd: v.plot, range: () => v.range, bound: false,
        decorate(layout) {
          layout.height = Math.max(v.plot.clientHeight, 200);
          layout.xaxis.nticks = 8;
          layout.margin = Object.assign({}, layout.margin, {t: 34});  // espacio para la fecha, bajo la leyenda
          const notes = Object.entries(D.races).filter(([d]) => d >= SPAN.first && d <= SPAN.last).map(([d, name]) => ({
            x: d, y: 1, xref: "x", yref: "paper", text: "🏁 " + esc(name), textangle: -90, xanchor: "right",
            yanchor: "top", xshift: -3, showarrow: false, font: {size: 11, color: THEMES[mode()].ink2},
          }));
          layout.annotations = (layout.annotations || []).filter(a => a.text !== "🏁").concat(notes);
        },
      };
      markChips(v);  // el período con el que se abrió: el mismo de la página
      html.classList.add("pulsar-lock");
      v.el.showModal();
      requestAnimationFrame(() => render(v.view).then(() => {
        v.view.drawn = true;
        v.view.tip && (v.view.tip.hidden = false);
        schedule();
      }));
    }

    function buildViewer() {
      const el = document.createElement("dialog");
      el.className = "viewer";
      el.setAttribute("aria-label", "Gráfico ampliado");
      const periods = [[30, "1 mes"], [91, "3 meses"], [182, "6 meses"], [365, "1 año"], [0, "Todo"]]
        .filter(([days]) => !days || days < N);
      el.innerHTML = `<div class="viewer-head">
        <button type="button" class="icon-btn" data-vclose aria-label="Cerrar"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
        <div class="viewer-title"></div>
        <div class="viewer-nav"><button type="button" class="db-btn" data-vstep="-1" aria-label="Día anterior"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></button>
        <div class="viewer-date" aria-live="polite"></div>
        <button type="button" class="db-btn" data-vstep="1" aria-label="Día siguiente"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></button></div></div>
        <div class="legend"></div><div class="viewer-plot"></div>
        <div class="viewer-foot"><div class="seg" role="group" aria-label="Período">${periods.map(([d, l]) =>
          `<button type="button" data-vrange="${d}" aria-pressed="false">${l}</button>`).join("")}</div>
        <p class="viewer-hint">Desliza para elegir un día · pellizca con dos dedos para acercar · doble toque para alternar</p></div>`;
      host.appendChild(el);
      const v = {el, title: el.querySelector(".viewer-title"), legend: el.querySelector(".legend"),
        plot: el.querySelector(".viewer-plot"), date: el.querySelector(".viewer-date"),
        chips: Array.from(el.querySelectorAll("[data-vrange]")), range: null, view: null};
      const close = () => { if (el.open) el.close(); };
      el.querySelector("[data-vclose]").addEventListener("click", close);
      el.addEventListener("close", () => {
        html.classList.toggle("pulsar-lock", Boolean(document.querySelector("dialog[data-vt][open]")));  // debajo puede quedar una hoja abierta
        if (window.Plotly) Plotly.purge(v.plot);
        v.view = null;
        v.plot.innerHTML = "";
      });
      el.querySelectorAll("[data-vstep]").forEach(b => bindRepeat(b, () => {
        select(S.sel + +b.dataset.vstep);
        keepInView(v, S.sel);
      }));
      v.chips.forEach(b => b.addEventListener("click", () => {
        const days = +b.dataset.vrange;
        const span = days ? days * DAY : FULL[1] - FULL[0];
        const center = dayMs(S.sel);
        let start = days ? center - span / 2 : FULL[0];
        start = clamp(start, FULL[0], FULL[1] - span);
        setViewerRange(v, [start, start + span]);
      }));
      bindViewerGestures(v);
      if ("ResizeObserver" in window) {
        const ro = new ResizeObserver(() => {
          if (v.view && v.view.drawn && el.open) Plotly.relayout(v.plot, {height: Math.max(v.plot.clientHeight, 200)});
        });
        ro.observe(v.plot);
        observers.push(ro);
      }
      return v;
    }

    function keepInView(v, i) {
      const t = dayMs(i), [r0, r1] = v.range;
      if (t >= r0 && t <= r1) return;
      const span = r1 - r0;
      const start = clamp(t - span / 2, FULL[0], FULL[1] - span);
      setViewerRange(v, [start, start + span]);
    }

    let pending = null;
    // Ilumina el botón de período que coincide con lo que se ve (ninguno si se acercó a mano).
    function markChips(v) {
      const spanDays = Math.round((v.range[1] - v.range[0]) / DAY);
      const fullDays = Math.round((FULL[1] - FULL[0]) / DAY);
      v.chips.forEach(b => {
        const d = +b.dataset.vrange;
        b.setAttribute("aria-pressed", String(d ? d === spanDays : spanDays >= fullDays));
      });
    }

    function setViewerRange(v, range) {
      const minSpan = 7 * DAY, full = FULL[1] - FULL[0];
      let [a, b] = range;
      let span = clamp(b - a, Math.min(minSpan, full), full);
      a = clamp(a, FULL[0], FULL[1] - span);
      v.range = [a, a + span];
      markChips(v);
      if (pending) return;
      pending = requestAnimationFrame(() => {
        pending = null;
        if (v.view && v.view.drawn) render(v.view);
      });
    }

    function bindViewerGestures(v) {
      const pts = new Map();
      let pinch = null, drag = null, lastTap = 0, touched = false;
      const plotX = clientX => {
        const box = plotBox(v.plot), rect = v.plot.getBoundingClientRect();
        return box ? {px: clientX - rect.left - box.l, w: box.w} : null;
      };
      const scrub = clientX => { if (v.view) select(indexAt(v.view, clientX)); };
      const startPinch = () => {
        const [p1, p2] = Array.from(pts.values());
        const a = plotX(p1.x), b = plotX(p2.x);
        if (!a || !b) return;
        const c = (a.px + b.px) / 2, d = Math.max(Math.abs(a.px - b.px), 24);
        const [r0, r1] = v.range;
        pinch = {c, d, r0, r1, w: a.w, anchor: r0 + c / a.w * (r1 - r0)};
      };
      v.plot.addEventListener("pointerdown", e => {
        try { v.plot.setPointerCapture(e.pointerId); } catch (err) { /* el dedo ya se levantó */ }
        touched = e.pointerType !== "mouse";
        pts.set(e.pointerId, {x: e.clientX, y: e.clientY});
        if (pts.size === 2) { startPinch(); drag = null; return; }
        if (e.pointerType === "mouse") {
          drag = {x: e.clientX, range: v.range.slice(), moved: false};
          return;
        }
        const now = Date.now();
        if (now - lastTap < 320) { toggleZoom(v); lastTap = 0; return; }
        lastTap = now;
        scrub(e.clientX);
      });
      v.plot.addEventListener("pointermove", e => {
        if (!pts.has(e.pointerId)) {
          if (e.pointerType === "mouse") scrub(e.clientX);
          return;
        }
        pts.set(e.pointerId, {x: e.clientX, y: e.clientY});
        if (pts.size >= 2 && pinch) {
          const [p1, p2] = Array.from(pts.values());
          const a = plotX(p1.x), b = plotX(p2.x);
          if (!a || !b) return;
          const c = (a.px + b.px) / 2, d = Math.max(Math.abs(a.px - b.px), 24);
          const span = (pinch.r1 - pinch.r0) * pinch.d / d;
          const start = pinch.anchor - c / pinch.w * span;
          setViewerRange(v, [start, start + span]);
          return;
        }
        if (drag) {
          const dx = e.clientX - drag.x;
          if (Math.abs(dx) > 3) drag.moved = true;
          if (drag.moved) {
            const box = plotBox(v.plot);
            if (!box) return;
            const shift = -dx / box.w * (drag.range[1] - drag.range[0]);
            setViewerRange(v, [drag.range[0] + shift, drag.range[1] + shift]);
          }
          return;
        }
        scrub(e.clientX);
      });
      const up = e => {
        if (drag && !drag.moved && e.type === "pointerup") scrub(e.clientX);
        pts.delete(e.pointerId);
        if (pts.size < 2) pinch = null;
        if (!pts.size) drag = null;
      };
      v.plot.addEventListener("pointerup", up);
      v.plot.addEventListener("pointercancel", up);
      // con el dedo ya se alternó en pointerdown: algunos navegadores mandan además un doble clic
      v.plot.addEventListener("dblclick", () => { if (!touched) toggleZoom(v); });
      v.plot.addEventListener("wheel", e => {
        e.preventDefault();
        const at = plotX(e.clientX);
        if (!at) return;
        const [r0, r1] = v.range;
        const anchor = r0 + clamp(at.px / at.w, 0, 1) * (r1 - r0);
        const factor = Math.exp(clamp(e.deltaY, -120, 120) * 0.004);
        setViewerRange(v, [anchor - (anchor - r0) * factor, anchor + (r1 - anchor) * factor]);
      }, {passive: false});
    }

    function toggleZoom(v) {
      const full = FULL[1] - FULL[0];
      const zoomed = v.range[1] - v.range[0] < full * 0.9;
      if (zoomed) setViewerRange(v, FULL.slice());
      else {
        const t = dayMs(S.sel), span = Math.min(30 * DAY, full);
        setViewerRange(v, [t - span / 2, t + span / 2]);
      }
    }

    // Mantener apretado ‹ o › recorre los días seguidos.
    function bindRepeat(button, action) {
      let timer = null;
      const stop = () => { if (timer) { clearTimeout(timer); timers.delete(timer); timer = null; } };
      const loop = delay => {
        timer = setTimeout(() => { timers.delete(timer); action(); loop(70); }, delay);
        timers.add(timer);
      };
      button.addEventListener("pointerdown", e => {
        if (e.button !== 0 || button.disabled) return;
        e.preventDefault();
        action();
        loop(420);
      });
      ["pointerup", "pointerleave", "pointercancel"].forEach(t => button.addEventListener(t, stop));
      button.addEventListener("click", e => { if (e.detail === 0) action(); });  // teclado
    }

    // ---- la hoja del día (teléfono)
    function openSheet() {
      if (!sheet) {
        sheet = document.createElement("dialog");
        sheet.className = "day-sheet";
        sheet.setAttribute("aria-label", "Tu día");
        sheet.innerHTML = `<div class="grab" aria-hidden="true"></div><div class="sheet-close">
          <button type="button" class="db-btn" data-sstep="-1" aria-label="Día anterior"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></button>
          <button type="button" class="db-btn" data-sstep="1" aria-label="Día siguiente"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg></button>
          <span class="grow"></span>
          <button type="button" class="icon-btn" data-sclose aria-label="Cerrar"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div>
          <article class="card day-card"></article>`;
        host.appendChild(sheet);
        sheetCard = sheet.querySelector(".day-card");
        sheet.querySelector("[data-sclose]").addEventListener("click", () => sheet.close());
        sheet.querySelectorAll("[data-sstep]").forEach(b => bindRepeat(b, () => select(S.sel + +b.dataset.sstep, {reveal: true})));
        sheet.addEventListener("click", e => { if (e.target === sheet) sheet.close(); });
        sheet.addEventListener("close", () => html.classList.remove("pulsar-lock"));
      }
      sheetCard.innerHTML = dayHtml(shown());
      html.classList.add("pulsar-lock");
      sheet.showModal();
    }

    // ------------------------------------------------------------------ eventos
    if (bar) {
      bar.querySelectorAll("[data-step]").forEach(b => bindRepeat(b, () => select(S.sel + +b.dataset.step, {reveal: true})));
      const input = bar.querySelector("[data-day-input]");
      if (input) on(input, "change", () => {
        const i = D.dates.indexOf(input.value);
        if (i >= 0) select(i, {reveal: true});
        else if (input.value) select(input.value < D.dates[0] ? 0 : LAST, {reveal: true});
      });
      const today = bar.querySelector("[data-day-today]");
      if (today) on(today, "click", () => select(LAST, {reveal: true}));
      const open = bar.querySelector("[data-day-open]");
      if (open) on(open, "click", openSheet);
      // en el teléfono aparece solo cuando hay un gráfico con fechas a la vista (o «Tu día»)
      const dated = $$("[data-chart]").filter(c => CHARTS[c.dataset.chart] && CHARTS[c.dataset.chart].time && !c.closest("dialog"));
      if (card) dated.push(card);
      if (dated.length && "IntersectionObserver" in window) {
        const seen = new Set();
        const io = new IntersectionObserver(entries => {
          for (const entry of entries) {
            if (entry.isIntersecting) seen.add(entry.target); else seen.delete(entry.target);
          }
          bar.classList.toggle("show", seen.size > 0);
        }, {rootMargin: "0px 0px -35% 0px"});
        dated.forEach(el => io.observe(el));
        observers.push(io);
      } else bar.classList.add("show");
    }
    $$("[data-range]").forEach(b => on(b, "click", () => setPeriod(+b.dataset.range)));
    $$("[data-zoom]").forEach(b => on(b, "click", () => openViewer(b.dataset.zoom)));
    $$("[data-info]").forEach(b => on(b, "click", () => {
      const target = root.querySelector("#" + CSS.escape(b.dataset.info));
      if (!target) return;
      target.hidden = !target.hidden;
      b.setAttribute("aria-expanded", String(!target.hidden));
    }));
    $$("[data-chart]").forEach(c => c.querySelectorAll("button[data-lg]").forEach(b =>
      on(b, "click", () => toggleTrace(c.dataset.chart, +b.dataset.lg))));

    function applyTheme() {
      if (S.theme === "auto") delete html.dataset.theme; else html.dataset.theme = S.theme;
      store(KEYS.theme, S.theme);
      $$("[data-theme-choice]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.themeChoice === S.theme)));
    }
    function rerenderAll() {
      for (const view of views.values()) if (view.drawn) render(view);
      if (viewer && viewer.view && viewer.view.drawn) render(viewer.view);
      schedule();
    }
    $$("[data-theme-choice]").forEach(b => on(b, "click", () => {
      S.theme = b.dataset.themeChoice;
      applyTheme();
      rerenderAll();
    }));
    on(dark, "change", () => { if (S.theme === "auto") rerenderAll(); });

    // La guía «Cómo sacarle provecho» se cierra con «Entendido» y se vuelve a abrir desde el resumen.
    const guide = $("#como-usar");
    if (guide) {
      $$("[data-howto-close]").forEach(b => on(b, "click", () => { store(KEYS.guide, "vista"); html.classList.add("guia-vista"); }));
      $$("[data-howto-open]").forEach(b => on(b, "click", () => {
        store(KEYS.guide, null);
        html.classList.remove("guia-vista");
        guide.scrollIntoView({behavior: "smooth", block: "start"});
      }));
    }

    // Una imagen de Hevy que no carga (sin internet, o ya no existe) no deja un hueco roto.
    $$("img.ex-pic").forEach(img => {
      const gone = () => { img.hidden = true; };
      if (img.complete && img.currentSrc && !img.naturalWidth) gone();
      on(img, "error", gone);
    });

    // «¿Es el mismo en tus gimnasios?»: las respuestas se juntan en data-eq-answers y guardar es de cada app.
    const sameForm = $("[data-eq-form]");
    if (sameForm) {
      const answers = {}, bar = sameForm.querySelector(".eq-save"), count = sameForm.querySelector("[data-eq-count]");
      sameForm.querySelectorAll("[data-eq]").forEach(row => {
        const gyms = JSON.parse(row.dataset.eqGyms), some = row.querySelector("[data-eq-some]");
        const buttons = Array.from(row.querySelectorAll("[data-eq-to]"));
        const set = same => {
          if (same && same.length !== 1) answers[row.dataset.eq] = {gyms, same};
          else delete answers[row.dataset.eq];  // marcó uno solo: falta decir con cuál es igual
          const n = Object.keys(answers).length;
          sameForm.dataset.eqAnswers = JSON.stringify(answers);
          count.textContent = `${n} respuesta${n === 1 ? "" : "s"} sin guardar`;
          bar.hidden = !n;
        };
        const picked = () => Array.from(some.querySelectorAll("input:checked"), x => x.value);
        buttons.forEach(b => on(b, "click", () => {
          const to = b.dataset.eqTo;
          buttons.forEach(x => x.setAttribute("aria-pressed", String(x === b)));
          if (some) some.hidden = to !== "algunos";
          set(to === "todos" ? gyms : to === "ninguno" ? [] : picked().length ? picked() : null);
        }));
        if (some) some.querySelectorAll("input").forEach(x => on(x, "change", () => set(picked().length ? picked() : null)));
      });
    }

    // Gimnasio en partes (Entrenar, Progreso, Ajustes): se ve una a la vez. Se recuerda mientras la app siga abierta.
    const dataBox = $("[data-gym-data]"), gymData = dataBox ? JSON.parse(dataBox.dataset.gymData) : null;  // entrenar.py: ejercicios, gimnasios y rutinas
    window.PulsarGimnasio = gymData;
    const gymGroup = $("[data-gy-group]"), remember = {
      get(key) { try { return sessionStorage.getItem(key); } catch (e) { return null; } },
      set(key, value) { try { if (value) sessionStorage.setItem(key, value); else sessionStorage.removeItem(key); } catch (e) { /* nada */ } },
    };
    const gymParts = gymGroup ? Array.from(gymGroup.querySelectorAll("[data-gy-to]")) : [];
    const showPart = key => {
      if (!gymParts.length) return;
      if (!gymParts.some(b => b.dataset.gyTo === key)) key = gymParts[0].dataset.gyTo;
      gymGroup.dataset.gyNow = key;
      remember.set(KEYS.part, key);
      gymParts.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.gyTo === key)));
    };
    if (gymGroup) {
      gymGroup.querySelector("[data-gy-nav]").hidden = gymParts.length < 2;
      gymParts.forEach(b => on(b, "click", () => {
        showPart(b.dataset.gyTo);
        showTab(html.dataset.tab, {move: false});  // los gráficos que estaban escondidos se dibujan al aparecer
      }));
      showPart(remember.get(KEYS.part));
    }
    // Correr (Semana, Avance, Datos, Ajustes) y Recuperación (Cuerpo, Ciclo) en ventanas: igual que Gimnasio, una a la vez
    let shutKm = () => {};  // cierra la salida abierta en la primera ventana de Correr
    const showRun = (group, key) => {
      const parts = Array.from(group.querySelectorAll("[data-rn-to]"));
      if (!parts.length) return;
      if (!parts.some(b => b.dataset.rnTo === key)) key = parts[0].dataset.rnTo;
      if (key === "km") shutKm();  // ahí se ve entera
      group.dataset.rnNow = key;
      remember.set(`pulsar-ventana-${group.dataset.rnGroup}`, key);
      // el renglón de tu última salida también abre una ventana, pero no es un botón de la barra
      parts.filter(b => b.closest("[data-rn-nav]")).forEach(b => b.setAttribute("aria-pressed", String(b.dataset.rnTo === key)));
    };
    $$("[data-rn-group]").forEach(group => {
      const parts = Array.from(group.querySelectorAll("[data-rn-to]"));
      group.querySelector("[data-rn-nav]").hidden = parts.length < 2;
      parts.forEach(b => on(b, "click", () => {
        showRun(group, b.dataset.rnTo);
        showTab(html.dataset.tab, {move: false});  // los gráficos que estaban escondidos se dibujan al aparecer
      }));
      showRun(group, remember.get(`pulsar-ventana-${group.dataset.rnGroup}`));
    });
    let openPlan = () => false;  // abre la rutina elegida en su propia vista

    // «¿Quién arma tus rutinas?»: las preguntas aparecen al pedir que las sugiera Pulsar. Guardar es de cada app.
    const who = $("[data-pg-form]");
    if (who) {
      const card = who.closest("[data-pg-now-mode]"), now = card.dataset.pgNowMode;
      const has = now === "pulsar" || card.hasAttribute("data-pg-has");  // hay un plan: en uso o guardado
      const drop = who.querySelector("[data-pg-drop]");
      const more = who.querySelector("[data-pg-more]"), save = who.querySelector("[data-pg-save]");
      const edit = who.querySelector("[data-pg-edit]"), status = who.querySelector("[data-pg-now]"), add = who.querySelector("[data-pg-add]");
      const days = who.querySelector("[data-pg=dias]"), split = who.querySelector("[data-pg=division]");
      const allowed = JSON.parse(split.dataset.pgSplits);
      let editing = false, chosen = false;  // chosen: la división la elegiste tú; si no, sigue a los días
      const mode = () => who.querySelector("[name=modo]:checked").value;
      const fitSplit = () => {
        const can = allowed[days.value] || [];
        Array.from(split.options).forEach(o => { o.hidden = o.disabled = !can.includes(o.value); });
        if (!can.includes(split.value)) split.value = can[0];
      };
      const paint = () => {
        const asks = mode() === "pulsar" && (!has || editing);
        more.hidden = !asks;
        save.hidden = !asks && mode() === now;
        save.querySelector(".label").textContent = asks || mode() === now ? "Guardar" : mode() === "mio" ? "Usar mis rutinas" : "Volver a mi plan";
        [edit, drop, status].forEach(x => { if (x) x.hidden = mode() !== "pulsar" || editing; });
      };
      who.querySelectorAll("[name=modo]").forEach(x => on(x, "change", () => { editing = false; paint(); }));
      if (edit) on(edit, "click", () => { editing = true; paint(); });
      if (drop) on(drop, "click", () => {  // borrar el plan pide un segundo toque
        if (!drop.classList.contains("armed")) {
          drop.classList.add("armed");
          drop.textContent = "Toca de nuevo para borrarlo";
          setTimeout(() => { drop.classList.remove("armed"); drop.textContent = "Borrar mi plan"; }, 4000);
          return;
        }
        who.dataset.pgDelete = "1";
        save.hidden = false;
        who.requestSubmit(save);
      });
      who.querySelectorAll("[data-pick]").forEach(b => on(b, "click", () => {  // las respuestas a la vista: el valor va en el select escondido
        const box = b.closest(".pg-pick"), kept = box.querySelector("select");
        box.querySelectorAll("[data-pick]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
        kept.value = b.dataset.pick;
        kept.dispatchEvent(new Event("change"));
      }));
      on(split, "change", () => { chosen = true; });
      on(days, "change", () => {
        if (!chosen) split.value = (allowed[days.value] || [])[0];
        fitSplit();
      });
      who.querySelectorAll("[data-pg-here]").forEach(x => on(x, "change", () => {
        x.closest("[data-pg-gym]").querySelector("[data-pg-gear]").hidden = !x.checked;
      }));
      if (add) on(add, "click", () => {
        const fresh = who.querySelector("[data-pg-new]");
        fresh.hidden = false;
        add.hidden = true;
        fresh.querySelector("[data-pg-name]").focus();
      });
      fitSplit();
      paint();
    }

    // «Tu próxima sesión»: dices dónde entrenas y eliges la rutina; las dos cosas se recuerdan durante el día.
    const plan = $("[data-plan]");
    const now = new Date();
    const day = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const recall = key => {
      try {
        const found = JSON.parse(saved(key, "null"));
        return found && found.day === day ? found.key : null;
      } catch (e) { return null; }
    };
    if (plan) {
      const pick = plan.querySelector("[data-plan-pick]");
      const panels = Array.from(plan.querySelectorAll("[data-plan-id]")), cards = Array.from(plan.querySelectorAll("[data-rt]"));
      const gyms = Array.from(plan.querySelectorAll("[data-gym-to]"));
      // los ejercicios sugeridos que marcaste en la rutina a la vista: van con ella al mandarla a Hevy
      const added = () => Array.from(plan.querySelectorAll("[data-plan-id]:not([hidden]) [data-plan-add]:checked"), x => x.dataset.planAdd);
      const indexed = cards.filter(c => c.dataset.rtI !== undefined), names = gymData?.p?.n || [];
      const turn = {order: gymData?.p?.orden || [], first: gymData?.p?.sigue ?? null};
      const label = plan.querySelector("[data-hevy-send] [data-action=hevy-send] .label");
      const name = () => {
        const n = added().length;
        if (label && !label.closest("button").disabled) label.textContent = n ? `Mandar a Hevy con ${n} más` : "Mandar a Hevy";
      };
      plan.querySelectorAll("[data-plan-add]").forEach(x => on(x, "change", name));
      const show = key => {
        panels.forEach(p => { p.hidden = p.dataset.planId !== key; });
        const now = cards.find(c => c.dataset.rt === key), pin = plan.querySelector("[data-rt-pin]"), all = plan.querySelector("[data-action=hevy-send-all]");
        if (pin) pin.hidden = now?.dataset.rtI === undefined || +now.dataset.rtI === turn.first;
        if (all) all.hidden = now?.dataset.rtI === undefined;
        plan.toggleAttribute("data-plan-none", !panels.some(p => p.dataset.planId === key));
        name();
      };
      const choose = key => {
        if (!key && !pick.querySelector("option[value='']")) pick.prepend(new Option("Elige tu rutina…", ""));
        pick.value = key;
        pick.dispatchEvent(new Event("change"));
      };
      const inside = (x, gym) => !x.dataset.gym || x.dataset.gym === gym;
      const place = () => gyms.find(b => b.getAttribute("aria-pressed") === "true")?.dataset.gymTo;
      const shownIn = (c, gym) => (gym === undefined || inside(c, gym)) && (c.dataset.rtI === undefined || c.classList.contains("rt-lead") === (+c.dataset.rtI === turn.first));
      const nextIn = gym => cards.find(c => inside(c, gym) && (c.dataset.rtI === undefined ? c.hasAttribute("data-next") : c.classList.contains("rt-lead") && +c.dataset.rtI === turn.first));
      const paintTurn = () => {
        const n = turn.order.length, at = i => (turn.order.indexOf(i) - turn.order.indexOf(turn.first) + n) % n;
        indexed.forEach(c => { c.hidden = !shownIn(c, place()); c.style.order = n ? at(+c.dataset.rtI) : ""; });
        showToday();
      };
      // la tarjeta de Hoy (hoy.py) sigue a la rutina que viene: otra al omitirla, y otros ejercicios al cambiar de gimnasio
      const showToday = () => {
        const next = nextIn(place()), t = next && Array.from(plan.querySelectorAll("template[data-td-of]")).find(x => x.dataset.tdOf === next.dataset.rt);
        if (!t || $("[data-td-plan]")) return;  // la que planificaste para hoy no cambia
        $$("[data-td-n]").forEach(x => { x.textContent = t.dataset.n; });
        $$("[data-td-s]").forEach(x => { x.textContent = t.dataset.s; });
        const [pictures, care] = t.content.cloneNode(true).children;
        $$("[data-td-p]").forEach(x => { x.replaceChildren(...pictures.childNodes); });
        $$("[data-td-calm]").forEach(x => { x.hidden = !!care.firstChild; });  // si hoy bajas pesos, se dice eso
        $$("[data-td-c]").forEach(x => { x.replaceChildren(...care.childNodes); });
        $$(".today [data-plan-go]").forEach(b => { b.dataset.planGo = t.dataset.tdOf; });
      };
      window.PulsarPlan = {
        added, state: () => ({...turn, names}), current: () => { const c = cards.find(x => x.dataset.rt === pick.value); return c?.dataset.rtI === undefined ? null : +c.dataset.rtI; },
        // omitir, elegir otro o reordenar: se ve al momento (entreno.js lo guarda)
        arrange: ({order, first}) => {
          if (order && order.length === turn.order.length) turn.order = order;
          if (first !== undefined && first !== null && turn.order.includes(first)) {
            if (first !== turn.first) indexed.forEach(c => { const why = c.querySelector("[data-rt-why]"); if (why) why.textContent = ""; });
            turn.first = first;
          }
          paintTurn();
          if (!plan.hasAttribute("data-open")) choose((nextIn(place()) || {dataset: {rt: ""}}).dataset.rt);
          else show(pick.value);
        },
      };
      // cambiar de gimnasio: sus rutinas, sus pesos y, si va con el programa, la misma sesión en ese lugar
      const move = gym => {
        gyms.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.gymTo === gym)));
        cards.forEach(c => { c.hidden = !shownIn(c, gym); });
        plan.querySelectorAll("[data-note]").forEach(c => { c.hidden = !inside(c, gym); });
        paintTurn();
        plan.querySelectorAll(".rt-list").forEach(list => {
          list.classList.toggle("is-empty", !Array.from(list.children).some(c => !c.hidden));
        });
        root.querySelectorAll("[data-gym-only]").forEach(x => { x.hidden = x.dataset.gymOnly !== gym; });
      };
      const current = () => cards.find(c => c.dataset.rt === pick.value);
      paintTurn();
      gyms.forEach(b => on(b, "click", () => {
        const before = current(), gym = b.dataset.gymTo;
        move(gym);
        store(KEYS.gym, JSON.stringify({day, key: gym}));
        if (before && inside(before, gym)) return;
        choose((nextIn(gym) || {dataset: {rt: ""}}).dataset.rt);
      }));
      on(pick, "change", () => {
        show(pick.value);
        store(KEYS.routine, JSON.stringify({day, key: pick.value}));
      });
      // una rutina se abre en su propia vista: la lista, y todo lo demás de Gimnasio, se esconde hasta que vuelvas
      let listAt = 0;
      const view = key => {
        gymGroup?.toggleAttribute("data-gy-open", Boolean(key));
        plan.toggleAttribute("data-open", Boolean(key));
        remember.set(KEYS.open, key);
      };
      openPlan = key => {  // desde Hoy: la que dice esa tarjeta, aunque estuvieras mirando otra
        if (key && key !== pick.value && panels.some(p => p.dataset.planId === key)) choose(key);
        if (!panels.some(p => p.dataset.planId === pick.value)) return false;
        listAt = scroller().scrollTop;
        showPart("entrenar");
        view(pick.value);
        scroller().scrollTop = tabTop();
        return true;
      };
      cards.forEach(c => on(c.querySelector("[data-rt-open]") || c, "click", () => {
        choose(c.dataset.rt);
        openPlan();
      }));
      const back = plan.querySelector("[data-plan-back]");  // una página guardada de antes no lo trae
      if (back) on(back, "click", () => {
        view("");
        scroller().scrollTop = listAt;
      });
      // un ejercicio abierto a la vez
      plan.querySelectorAll(".ex-d").forEach(d => on(d, "toggle", () => {
        if (d.open) d.closest(".plan-list").querySelectorAll(".ex-d[open]").forEach(x => { if (x !== d) x.open = false; });
      }));
      const gym = recall(KEYS.gym), routine = recall(KEYS.routine);
      if (gym && gyms.some(b => b.dataset.gymTo === gym)) move(gym);
      const here = gyms.find(b => b.getAttribute("aria-pressed") === "true");
      const remembered = cards.find(c => c.dataset.rt === routine && (!here || inside(c, here.dataset.gymTo)));
      if (remembered) pick.value = routine;
      else if (here && current() && !inside(current(), here.dataset.gymTo)) {
        const next = nextIn(here.dataset.gymTo);
        if (next) pick.value = next.dataset.rt;
      }
      if (here) move(here.dataset.gymTo);
      const open = remember.get(KEYS.open);  // la que mirabas, también después de guardar un cambio
      if (open && panels.some(p => p.dataset.planId === open)) {
        pick.value = open;
        view(open);
      }
      show(pick.value);
    }

    // Buscar un ejercicio en la lista completa. ``take`` recibe el que eliges; ``create`` deja crear uno que no está.
    const finder = $("[data-finder]");
    window.PulsarBuscar = window.PulsarHallar = null;
    if (finder && gymData) {
      const part = name => finder.querySelector(`[data-find-${name}]`);
      const text = part("text"), muscle = part("muscle"), gear = part("gear"), list = part("list"), more = part("more"), title = finder.querySelector("h3");
      const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
      // los nombres de Hevy vienen en inglés: estas palabras también se entienden en español
      const WORDS = {sentadilla: "squat", banca: "bench", remo: "row", jalon: "pulldown", dominada: "pull up", prensa: "leg press", zancada: "lunge",
        estocada: "lunge", fondo: "dip", aperturas: "fly", elevacion: "raise", lateral: "lateral", rumano: "romanian", extension: "extension", plancha: "plank",
        inclinado: "incline", declinado: "decline", sentado: "seated", acostado: "lying", hombro: "shoulder", encogimiento: "shrug", frances: "skullcrusher",
        "peso muerto": "deadlift", flexiones: "push up", gemelos: "calf", polea: "cable", bicicleta: "bike", cinta: "treadmill", trotar: "running", correr: "running",
        eliptica: "elliptical", caminar: "walking", cuerda: "rope", martillo: "hammer", predicador: "preacher", bulgara: "bulgarian", patada: "kickback"};
      const TIRED = ["", "cansa poco", "cansa medio", "cansa mucho"];
      const rows = gymData.x.map(row => ({row, key: row[0], name: row[1], group: row[2], tool: row[3], image: row[4], text: plain(`${row[1]} ${gymData.m[row[2]]} ${row[3]}`),
        part: row[10] || "", parts: row[11] || []}));
      const PARTS = gymData.pt || {}, low = s => s ? s[0].toLowerCase() + s.slice(1) : "";
      const groups = Object.entries(gymData.m).filter(([k]) => rows.some(r => r.group === k));
      // el desplegable de las partes: sale solo si el músculo elegido tiene
      const zoneSelect = (muscle, change) => {
        const select = document.createElement("select");
        select.setAttribute("aria-label", "Parte del músculo");
        select.addEventListener("change", change);
        const fill = () => {
          const found = (PARTS[muscle.value] || []).filter(([id]) => rows.some(r => r.group === muscle.value && r.parts.includes(id)));
          select.replaceChildren(new Option("Todas sus partes", ""), ...found.map(([id, name]) => new Option(name[0].toUpperCase() + name.slice(1), id)));
          select.hidden = !found.length;
          select.parentElement?.classList.toggle("has-zone", !select.hidden);
        };
        muscle.addEventListener("change", fill);  // antes que quien pinta la lista
        // «biceps» es el músculo entero; «biceps:larga», solo una de sus partes
        return {select, fill, where: () => muscle.value + (select.value ? `:${select.value}` : "")};
      };
      const rank = r => !r.part ? 99 : r.parts.length > 1 ? 1 / r.parts.length : 1 + (PARTS[r.group] || []).findIndex(([id]) => id === r.parts[0]);
      const split = value => PARTS[value] && rows.some(r => r.group === value && r.part);  // con un músculo entero, la lista va separada por partes
      const hunt = (words, where, tool) => {
        const asked = plain(words).trim(), [group, zone] = where.split(":");
        const spanish = Object.entries(WORDS).filter(([es]) => asked.includes(es) || asked.length > 3 && es.startsWith(asked));
        const translated = spanish.reduce((t, [es, en]) => t.includes(es) ? t.replace(new RegExp(`${es}(e?s)?`), en) : en, asked);
        const hits = (r, all) => all.split(/\s+/).every(w => r.text.includes(w));
        return rows.filter(r => (!group || r.group === group) && (!zone || r.parts.includes(zone)) && (!tool || r.tool === tool) && (!asked || hits(r, asked) || hits(r, translated)
          || asked.length > 4 && asked !== "lateral" && plain(r.part).includes(asked)));  // «cabeza larga», «sóleo»
      };
      window.PulsarHallar = (words, group) => hunt(words, group, "").sort((a, b) => (split(group) ? rank(a) - rank(b) : 0) || a.name.localeCompare(b.name)).map(r => r.row);
      window.PulsarPartes = {zoneSelect, split};
      muscle.append(...groups.map(([k, label]) => new Option(label, k)));
      const zone = zoneSelect(muscle, () => again());
      muscle.after(zone.select);
      gear.append(...[...new Set(rows.map(r => r.tool))].map(g => new Option(g)));
      let ask = {}, limit = 40;
      const line = (image, name, said, go, off) => {
        const li = document.createElement("li"), b = document.createElement("button"), face = document.createElement("span"), words = document.createElement("span");
        const strong = document.createElement("b"), small = document.createElement("small");
        b.type = "button";
        b.disabled = off;
        face.className = "ex-face";
        face.innerHTML = "<svg class='ex-none' viewBox='0 0 24 24' aria-hidden='true'><path d='M3 9.5v5M6 7v10M18 7v10M21 9.5v5M6 12h12'/></svg>";
        if (image) {
          const img = new Image(60, 60);
          Object.assign(img, {className: "ex-pic", alt: "", loading: "lazy", referrerPolicy: "no-referrer"});
          img.addEventListener("error", () => { img.hidden = true; });
          img.src = image;
          face.append(img);
        }
        strong.textContent = name;
        small.textContent = said;
        words.append(strong, small);
        b.append(face, words);
        b.addEventListener("click", go);
        li.append(b);
        return li;
      };
      const taken = row => { finder.close(); ask.take(row); };
      const draw = () => {
        const gym = gymData.g[ask.gym] || Object.values(gymData.g)[0] || {s: {}, v: [], e: []}, here = new Set(ask.here || []);
        const found = hunt(text.value, zone.where(), gear.value).filter(r => (!ask.only || ask.only.includes(r.key)) && (ask.cardio || r.row[6] !== "distance_duration" && r.group !== "cardio"));
        const parted = split(zone.where()), like = rows.find(r => r.key === ask.like)?.part || "";  // al cambiar uno, primero los de su misma parte
        found.sort((a, b) => (parted ? (b.part === like && like !== "") - (a.part === like && like !== "") || rank(a) - rank(b) : 0) || (gym.s[b.key] || 0) - (gym.s[a.key] || 0) || a.name.localeCompare(b.name));
        let last = null;
        list.replaceChildren(...found.slice(0, limit).flatMap(r => {
          const title = parted && r.part !== last ? document.createElement("li") : null;
          last = r.part;
          if (title) {
            title.className = "finder-part";
            title.textContent = r.part || "Otros";
            if (like && r.part === like) title.append(Object.assign(document.createElement("small"), {textContent: "la misma de ahora"}));
          }
          const n = gym.s[r.key];
          const warn = here.has(r.key) ? "ya está en esta rutina" : gym.v.includes(r.key) ? "lo vetaste aquí" : !gym.e.includes(r.tool) ? "no marcaste ese equipo aquí" : "";
          const item = line(r.image, r.name, [parted ? "" : gymData.m[r.group] + (r.part ? `: ${low(r.part)}` : ""), r.tool, TIRED[r.row[8]], n ? `${n} ${n === 1 ? "sesión" : "sesiones"}` : "", warn].filter(Boolean).join(" · "), () => taken(r.row), here.has(r.key));
          return title ? [title, item] : [item];
        }));
        const name = text.value.trim().slice(0, 80);
        if (ask.create && name.length > 2 && !found.some(r => plain(r.name) === plain(name))) {
          const group = muscle.value, kind = group === "cardio" ? "distance_duration" : "weight_reps";
          const inside = {pecho: "chest", espalda: "lats", trapecios: "traps", hombros: "shoulders", biceps: "biceps", triceps: "triceps", antebrazos: "forearms", cuadriceps: "quadriceps", isquios: "hamstrings",
            gluteos: "glutes", abductores: "abductors", aductores: "adductors", pantorrillas: "calves", abdomen: "abdominals", cardio: "cardio"}[group] || "";
          list.append(line("", `Crear «${name}»`, group ? `${gymData.m[group]}${gear.value ? ` · ${gear.value}` : ""}` : "Elige antes el músculo, arriba", () => {
            const row = [plain(name).replace(/[^a-z0-9]+/g, " ").trim(), name, group, gear.value || "Otro", "", "", kind, inside, 0, "", "", []];
            gymData.x.push(row);
            rows.push({row, key: row[0], name, group, tool: row[3], image: "", part: "", parts: [], text: plain(`${name} ${gymData.m[group]} ${row[3]}`)});
            taken(row);
          }, !group));
        } else if (!found.length) {
          const li = document.createElement("li");
          li.className = "finder-none";
          li.textContent = muscle.value || gear.value ? "Nada con eso. Prueba con todos los músculos y todo el equipo." : "Nada con ese nombre.";
          list.append(li);
        }
        more.hidden = found.length <= limit;
      };
      const again = () => { limit = 40; draw(); finder.scrollTop = 0; };
      window.PulsarBuscar = options => {
        ask = options;
        title.textContent = options.title || "Buscar ejercicio";
        text.value = gear.value = "";
        muscle.value = options.group || "";
        zone.fill();
        again();
        finder.showModal();
        finder.scrollTop = 0;
      };
      on(text, "input", () => { if (text.value.trim() && ask.group && muscle.value === ask.group && !zone.select.value) { muscle.value = ""; ask.group = ""; zone.fill(); } again(); });  // al escribir se busca en todos
      on(muscle, "change", again);
      on(gear, "change", again);
      on(more, "click", () => { limit += 60; draw(); });
      on(part("close"), "click", () => finder.close());
    }

    // Cambiar, vetar o volver a permitir ejercicios: se junta todo y se guarda de una vez.
    const editBar = $("[data-pg-bar]");
    let edits = {cambios: {}, libres: {}, vetar: [], permitir: []};
    if (editBar) {
      const swaps = Array.from(root.querySelectorAll("[data-swap-twins]"), box => {  // una página guardada de antes no los trae
        const radios = Array.from(box.querySelectorAll("input")), first = box.querySelector("input:checked");
        return {box, radios, first, gym: box.dataset.gym, slot: box.dataset.swap, twins: JSON.parse(box.dataset.swapTwins), all: box.dataset.swapAll === "1", free: new Map(),
          where: box.querySelector("[data-swap-where]"), get value() { return radios.find(r => r.checked).value; },
          get name() { return radios.find(r => r.checked).closest("label").querySelector("b").textContent; }};
      });
      const listed = names => names.length > 1 ? `${names.slice(0, -1).join(", ")} y ${names.at(-1)}` : names[0] || "";
      const bans = Array.from(root.querySelectorAll("[data-ban]"));
      const allows = Array.from(root.querySelectorAll("[data-allow]"));
      // dónde vale el cambio: aquí siempre; en los otros, si allá se puede hacer y todavía no lo tienen
      const mark = x => x.radios.forEach(r => r.closest("label").classList.toggle("is-on", r.checked));
      swaps.forEach(mark);
      const ask = x => {
        mark(x);
        const part = r => r.closest("label").dataset, now = x.radios.find(r => r.checked), other = x.value !== x.first.value;
        const lost = other && part(now).part ? JSON.parse(x.box.dataset.swapAlone || "[]").filter(([id]) => !(part(now).parts || "").split(" ").includes(id)).map(([, name]) => name) : [];
        const found = other && [part(now).part ? `Trabaja más: ${part(now).part.toLowerCase()}${part(x.first).part && part(x.first).part !== part(now).part ? ` (el de ahora: ${part(x.first).part.toLowerCase()})` : ""}.` : "",
          lost.length ? `Ojo: no te queda otro ejercicio en la semana para ${listed(lost)}.` : "", x.free.get(x.value) || ""].filter(Boolean).join(" "), note = x.box.querySelector("[data-swap-note]");
        if (note) {
          note.textContent = found || "";
          note.hidden = !found;
        }
        if (!x.where) return;
        const changed = x.value !== x.first.value, names = ok => listed(x.twins.filter(ok).map(t => t.l));
        const can = t => t.n !== x.value && (t.c.includes(x.value) || x.free.has(x.value));
        const free = names(can), has = names(t => t.n === x.value), no = names(t => t.n !== x.value && !can(t));
        const to = x.where.querySelectorAll("[data-swap-to]");
        x.where.hidden = !changed;
        x.where.querySelector(".seg").hidden = !free;
        to[0].setAttribute("aria-pressed", String(!x.all));
        to[1].setAttribute("aria-pressed", String(x.all));
        to[1].textContent = `También en ${free}`;
        x.where.querySelector("[data-swap-said]").textContent = [free ? `¿Dónde pongo ${x.name}? Cada gimnasio sigue con sus pesos.` : "",
          has ? `En ${has} ya lo tienes.` : "", no ? `En ${no} no se puede: no calza con su equipo o lo vetaste ahí.` : ""].filter(Boolean).join(" ");
      };
      const paint = () => {
        edits.cambios = {};
        edits.libres = {};
        let n = edits.vetar.length + edits.permitir.length;
        const put = (gym, slot, key, free) => {
          delete edits.cambios[gym]?.[slot];
          delete edits.libres[gym]?.[slot];
          (edits[free ? "libres" : "cambios"][gym] ||= {})[slot] = key;
        };
        const changed = swaps.filter(x => x.value !== x.first.value);
        changed.filter(x => x.all).forEach(x => x.twins.forEach(t => {
          if (t.n !== x.value && (t.c.includes(x.value) || x.free.has(x.value))) put(t.g, t.s, x.value, x.free.has(x.value));
        }));
        changed.forEach(x => put(x.gym, x.slot, x.value, x.free.has(x.value)));  // lo que elegiste directo en un gimnasio manda sobre lo copiado de otro
        n += changed.length;
        swaps.forEach(ask);
        const said = (x, list, key) => list.some(e => e.k === key && e.donde === x.dataset.where);
        bans.forEach(b => b.setAttribute("aria-pressed", String(said(b, edits.vetar, b.dataset.ban))));
        allows.forEach(b => {
          const yes = said(b, edits.permitir, b.dataset.allow);
          b.textContent = yes ? "Se permitirá" : "Permitir";
          b.closest("[data-allow-item]").style.opacity = yes ? .5 : "";
        });
        root.querySelectorAll("[data-ban-item]").forEach(x => {
          const gym = (x.closest("[data-gym]") || x.closest("[data-gym-only]"))?.dataset || {};
          x.classList.toggle("is-banned", edits.vetar.some(e => e.k === x.dataset.banItem && (e.donde === "*" || e.donde === (gym.gym ?? gym.gymOnly))));
        });
        editBar.hidden = !n;
        editBar.querySelector("[data-pg-count]").textContent = `${n} cambio${n === 1 ? "" : "s"} sin guardar`;
      };
      const toggle = (list, k, donde) => {
        const at = edits[list].findIndex(e => e.k === k && e.donde === donde);
        if (at >= 0) edits[list].splice(at, 1);
        else edits[list] = [...edits[list].filter(e => list !== "vetar" || e.k !== k || (donde !== "*" && e.donde !== "*")), {k, donde}];
        paint();
      };
      swaps.forEach(x => {
        x.radios.forEach(r => on(r, "change", paint));
        x.box.querySelectorAll("[data-swap-to]").forEach(b => on(b, "click", () => { x.all = b.dataset.swapTo === "todos"; paint(); }));
      });
      // «Buscar otro ejercicio»: la lista completa, en su propia vista
      const faceOf = image => {
        const span = document.createElement("span");
        span.className = "ex-face";
        span.append(document.querySelector(".ex-face .ex-none").cloneNode(true));
        if (image) {
          const img = new Image(60, 60);
          Object.assign(img, {className: "ex-pic", alt: "", referrerPolicy: "no-referrer"});
          img.addEventListener("error", () => { img.hidden = true; });
          img.src = image;
          span.append(img);
        }
        return span;
      };
      const put = (x, row) => {
        const [key, name, group, tool, image, , , , , , zone, zones] = row, gym = gymData.g[x.gym], labels = gymData.m;
        let radio = x.radios.find(o => o.value === key);
        if (!radio) {
          const card = x.first.closest("label").cloneNode(true);
          radio = card.querySelector("input");
          radio.value = key;
          radio.defaultChecked = radio.checked = false;  // la copia viene marcada: al sumarla desmarcaría la otra sin repintarla
          card.querySelector("b").textContent = name;
          Object.assign(card.dataset, {part: zone || "", parts: (zones || []).join(" ")});
          card.querySelector("small").textContent = [zone, gym.s[key] ? `${gym.s[key]} ${gym.s[key] === 1 ? "sesión" : "sesiones"}` : "nuevo para ti"].filter(Boolean).join(" · ");
          if (!x.free.size && x.box.querySelector(".sw-part")) x.box.querySelector(".sw-list").append(Object.assign(document.createElement("p"), {className: "sw-part", textContent: "Los que buscaste"}));
          card.querySelector(".ex-face").replaceWith(faceOf(image));
          x.box.querySelector(".sw-list").append(card);
          x.radios.push(radio);
          on(radio, "change", paint);
          const was = x.box.dataset.swapGroup, sets = x.box.dataset.swapSets;
          x.free.set(key, [group !== was ? `Es de ${labels[group].toLowerCase()}: ${labels[was].toLowerCase()} pierde unas ${sets} series por semana en este plan.` : "",
            gym.v.includes(key) ? "Lo habías vetado aquí: al guardarlo se permite de nuevo en este gimnasio." : "",
            gym.e.includes(tool) ? "" : "No marcaste ese equipo en este gimnasio, pero lo pongo igual."].filter(Boolean).join(" "));
        }
        radio.checked = true;
        paint();
        radio.closest("label").scrollIntoView({block: "center"});
      };
      root.querySelectorAll("[data-find-open]").forEach(b => on(b, "click", () => {
        const x = swaps.find(s => s.box.contains(b)), list = x.box.closest(".plan-list");
        window.PulsarBuscar?.({gym: x.gym, group: x.box.dataset.swapGroup, like: x.first.value, title: "Buscar otro ejercicio", take: row => put(x, row),
          here: Array.from(list?.querySelectorAll("[data-ban-item]") || [], r => r.dataset.banItem)});
      }));
      bans.forEach(b => on(b, "click", () => toggle("vetar", b.dataset.ban, b.dataset.where)));
      allows.forEach(b => on(b, "click", () => toggle("permitir", b.dataset.allow, b.dataset.where)));
      on(editBar.querySelector("[data-pg-undo]"), "click", () => {
        edits = {cambios: {}, libres: {}, vetar: [], permitir: []};
        swaps.forEach(x => { x.first.checked = true; x.all = x.box.dataset.swapAll === "1"; });
        paint();
      });
    }
    window.PulsarPrograma = {
      answer: form => {
        if (form.matches("[data-pg-edits]")) return {editar: edits};
        if (form.dataset.pgDelete) {
          delete form.dataset.pgDelete;
          return {borrar: true};
        }
        const modo = form.querySelector("[name=modo]:checked").value;
        remember.set(KEYS.part, "entrenar");  // al terminar de guardar, lo que sigue es ver las rutinas
        remember.set(KEYS.open, "");
        if (modo === "mio" || form.querySelector("[data-pg-more]").hidden) return {modo};  // sin preguntas a la vista: se retoma el plan
        const ajustes = Object.fromEntries(Array.from(form.querySelectorAll("[data-pg]"), x => [x.dataset.pg, x.value]));
        const many = (box, name) => Array.from(box.querySelectorAll(`[data-pg-many=${name}]:checked`), x => x.value);
        ajustes.cuidar = many(form, "cuidar");
        ajustes.gimnasios = Array.from(form.querySelectorAll("[data-pg-gym]")).filter(box => {
          const here = box.querySelector("[data-pg-here]"), fresh = box.querySelector("[data-pg-name]");
          return here ? here.checked : fresh ? !box.hidden && fresh.value.trim() : true;
        }).map(box => ({nombre: box.querySelector("[data-pg-name]")?.value || box.dataset.pgGym, equipo: many(box, "equipo")}));
        return {modo, ajustes};
      },
    };
    if (window.PulsarEntreno) window.PulsarEntreno.mount(root);  // entrenar, el orden y la tabla de ejercicios (entreno.js)
    if (window.PulsarCarrera) window.PulsarCarrera.mount(root);  // tu plan de carrera (carrera.js)
    if (window.PulsarFuturo) window.PulsarFuturo.mount(root);  // si paras unos días y el día de la carrera (futuro.js)
    // «Tu semana de gimnasio»: eliges la rutina de cada día y las series por músculo se suman al momento. Guardar es
    // de cada app (app.js en el PC, nube.js en el iPhone).
    const weekPlan = $("[data-wp]");
    const weekForm = weekPlan && weekPlan.querySelector("[data-wp-form]");
    if (weekForm) {
      const part = name => weekPlan.querySelector(`[data-wp-${name}]`);
      const edit = part("edit"), view = part("view"), more = part("more"), said = part("said"), copy = part("copy");
      const picks = Array.from(weekForm.querySelectorAll("[data-wp-day]"));
      const rows = Array.from(weekPlan.querySelectorAll("[data-wp-m]"));
      const sets = JSON.parse(weekPlan.dataset.wpSets || "{}");
      const atStart = {open: more.open, hidden: more.hidden, said: said.textContent, rows: rows.map(r => [r.hidden, r.innerHTML])};
      const SCALE = 24;  // plan_semanal.SCALE
      const add = () => {  // una semana completa con lo elegido
        const total = {};
        picks.forEach(p => Object.entries(sets[p.value] || {}).forEach(([m, n]) => { total[m] = (total[m] || 0) + n; }));
        rows.forEach((row, i) => {
          const n = total[row.dataset.wpM] || 0;
          row.hidden = atStart.rows[i][0] && !n;
          row.querySelector(".wp-done").style.width = "0";
          row.querySelector(".wp-left").style.width = `${Math.min(n, SCALE) / SCALE * 100}%`;
          row.querySelector("b").textContent = fmt(n, n % 1 ? 1 : 0);
          row.querySelector(".vh").textContent = "series en la semana";
        });
      };
      const editing = open => {
        weekForm.hidden = !open;
        edit.hidden = open;
        if (view) view.hidden = open;
        weekPlan.classList.toggle("is-editing", open);
        more.hidden = open ? false : atStart.hidden;
        more.open = open || atStart.open;
        said.textContent = open ? said.dataset.wpFull : atStart.said;
        if (open) add();
        else rows.forEach((row, i) => { [row.hidden, row.innerHTML] = atStart.rows[i]; });
      };
      const fill = days => { picks.forEach(p => { p.value = days[p.dataset.wpDay] || ""; }); add(); };
      edit.hidden = false;
      on(edit, "click", () => { editing(true); weekPlan.scrollIntoView({behavior: "smooth", block: "start"}); });
      on(part("cancel"), "click", () => { weekForm.reset(); editing(false); });
      on(part("clear"), "click", () => fill({}));
      if (copy) on(copy, "click", () => fill(JSON.parse(copy.dataset.wpCopy)));
      picks.forEach(p => on(p, "change", add));
    }
    // El mapa del cuerpo: una semana (de lunes a domingo), todas en una tabla o el promedio; al tocar un músculo se ve de dónde vienen sus series.
    const map = $(".map-card");
    if (map) {
      const detail = map.querySelector("[data-map-detail]");
      const marked = Array.from(map.querySelectorAll("[data-m]"));
      const nav = map.querySelector("[data-mw]"), all = map.querySelector("[data-mw-all]"), {w: weeks, e: moves, g: goals} = JSON.parse(nav.dataset.mw);
      const total = by => (by || []).reduce((t, x) => t + x[1] + x[2] / 2, 0), num = v => String(v).replace(".", ","), many = (n, one, more) => `${num(n)} ${n === 1 ? one : more}`;
      const levelOf = v => [15, 10, 5, .01].findIndex(x => v >= x), level = v => levelOf(v) < 0 ? 0 : 4 - levelOf(v);
      const nameOf = m => map.querySelector(`.bm-list [data-m="${m}"] span`)?.textContent || "Otros";
      const make = (tag, text, cls) => Object.assign(document.createElement(tag), {textContent: text ?? "", className: cls || ""});
      const last = weeks.length - 1;
      let muscle = null, at = last;
      const called = i => i === last ? "Esta semana" : i === last - 1 ? "La semana pasada" : `Hace ${last - i} semanas`;
      const tell = () => {  // de dónde salen: las directas valen 1 y las de ayuda, ½
        const by = weeks[at].m[muscle] || [], own = by.reduce((t, x) => t + x[1], 0), help = by.reduce((t, x) => t + x[2], 0);
        const goal = at === last && goals[muscle] ? ` Tu meta: ${goals[muscle]}.` : "";
        const lead = make("p");
        lead.append(make("b", `${nameOf(muscle)}: ${many(total(by), "serie", "series")}.`),
          help ? ` ${many(own, "directa", "directas")}, más ${num(help)} en que ayudó (cuentan la mitad).` : "", goal);
        const list = make("ul", "", "mw-from");
        by.forEach(([i, a, b]) => {
          const face = make("span", "", "ex-face"), item = make("li");
          if (moves[i][1]) face.append(Object.assign(make("img", "", "ex-pic"), {src: moves[i][1], alt: "", width: 30, height: 30, loading: "lazy", referrerPolicy: "no-referrer"}));
          else face.innerHTML = "<svg class='ex-none' viewBox='0 0 24 24' aria-hidden='true'><path d='M3 9.5v5M6 7v10M18 7v10M21 9.5v5M6 12h12'/></svg>";
          item.append(face, make("span", moves[i][0]), make("small", b ? `ayudó en ${a + b}` : ""), make("b", num(a + b / 2)));
          list.append(item);
        });
        detail.replaceChildren(lead, ...(by.length ? [list] : []));
      };
      const toWeek = i => {
        at = Math.min(Math.max(i, 0), last);
        const {n, t, s, m} = weeks[at];
        nav.querySelector("[data-mw-name]").textContent = called(at);
        nav.querySelector("[data-mw-said]").textContent = `${n} · ${many(t, "serie", "series")} en ${many(s, "sesión", "sesiones")}`;
        nav.querySelectorAll("[data-mw-go]").forEach(b => { b.hidden = false; b.disabled = !weeks[at + Number(b.dataset.mwGo)]; });
        marked.forEach(x => {
          const v = total(m[x.dataset.m]), b = x.querySelector("b[data-p='7']"), title = x.querySelector("title");
          x.dataset.l7 = level(v);
          if (b) b.textContent = num(v);
          if (title) title.textContent = `${nameOf(x.dataset.m)}: ${many(v, "serie", "series")}`;
        });
        paint();
      };
      const table = () => {  // todas las semanas, con la de ahora a la derecha
        const box = make("div", "", "mw-scroll"), grid = make("table"), head = make("tr"), body = make("tbody");
        const shown = Array.from(map.querySelectorAll(".bm-list [data-m]")).map(x => x.dataset.m);
        if (!shown.includes("otros") && weeks.some(w => w.m.otros)) shown.push("otros");
        head.append(make("th", "Desde el lunes"));
        weeks.forEach((w, i) => {
          const th = make("th"), go = make("button", i === last ? "Esta" : w.d);
          go.type = "button";
          go.setAttribute("aria-label", `Ver la semana del ${w.n}`);
          on(go, "click", () => { show("7"); toWeek(i); });
          th.append(go);
          head.append(th);
        });
        shown.forEach(m => {
          const row = make("tr"), th = make("th", nameOf(m));
          th.scope = "row";
          row.append(th, ...weeks.map(w => { const v = total(w.m[m]), td = make("td"), b = make("span", v ? num(v) : "–"); b.dataset.l = level(v); td.append(b); return td; }));
          body.append(row);
        });
        const sum = make("tr", "", "mw-sum");
        sum.append(make("th", "Series hechas"), ...weeks.map(w => make("td", w.t || "–")));
        body.append(sum);
        const top = make("thead");
        top.append(head);
        grid.append(top, body);
        box.append(grid);
        all.replaceChildren(box, map.querySelector(".bm-legend").cloneNode(true), make("p", "Toca una fecha para ver esa semana. «Series hechas» cuenta cada serie una sola vez.", "fine"));
      };
      const show = to => {
        map.dataset.map = to;
        picker.querySelectorAll("[data-map-to]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.mapTo === to)));
        if (to === "todas") {
          if (!all.firstChild) table();
          all.firstChild.scrollLeft = all.firstChild.scrollWidth;
        }
        paint();
      };
      const paint = () => {
        const row = muscle && map.querySelector(`.bm-list [data-m="${muscle}"]`);
        map.classList.toggle("has-sel", !!row);
        marked.forEach(m => m.classList.toggle("on", !!row && m.dataset.m === muscle));
        if (row && map.dataset.map !== "28") tell();
        else detail.textContent = row ? row.dataset.t28 : detail.dataset.idle;
      };
      marked.forEach(m => on(m, "click", () => { muscle = muscle === m.dataset.m ? null : m.dataset.m; paint(); }));
      const picker = map.querySelector("[data-map-picker]");
      picker.hidden = false;
      picker.querySelectorAll("[data-map-to]").forEach(b => on(b, "click", () => show(b.dataset.mapTo)));
      nav.querySelectorAll("[data-mw-go]").forEach(b => on(b, "click", () => toWeek(at + Number(b.dataset.mwGo))));
      detail.hidden = false;
      toWeek(last);
    }
    const bottomTabs = window.matchMedia("(max-width: 860px)");
    const scroller = () => document.scrollingElement || html;
    // Cómo estás: al tocar una tarjeta se abre justo donde está. Ocupa su fila entera; las que estaban a su izquierda pasan abajo.
    const glances = $("[data-glances]");
    if (glances) {
      const cards = Array.from(glances.querySelectorAll("[data-glance]"));
      const twoColumns = window.matchMedia("(max-width: 720px)");  // igual que en pulsar.css
      const place = () => {  // la que sobra en la última fila la ocupa entera, también cuando hay una abierta
        cards.forEach(c => c.classList.remove("gl-alone"));
        const inOrder = cards.slice().sort((x, y) => Number(x.style.order || 0) - Number(y.style.order || 0));
        let left = 0;  // las que van de a dos después de la última que ocupa la fila entera
        inOrder.forEach(c => { left = c.open || c.classList.contains("gl-wide") ? 0 : left + 1; });
        if (left % 2 && twoColumns.matches) inOrder[inOrder.length - 1].classList.add("gl-alone");
      };
      const arrange = open => {
        cards.forEach((c, i) => { c.open = false; c.style.order = String(i * 2 + 1); });
        place();
        if (!open) return;
        const top = open.getBoundingClientRect().top;
        const first = cards.find(c => Math.abs(c.getBoundingClientRect().top - top) < 2);  // la primera de su fila
        open.style.order = String(Number(first.style.order) - 1);
        open.open = true;
        place();
      };
      // Con el dedo (o el ratón encima, o las flechas del teclado) sobre un dibujo chico, el número grande es el de ese día; al soltar vuelve el de hoy.
      const day = n => (p => `${p.day} ${MONTHS[p.month]}`)(dateParts(new Date(ms(D.dates[LAST]) - n * DAY).toISOString().slice(0, 10)));
      const reader = card => {
        const line = card.querySelector(".gl-read"), rest = {rest: () => {}, held: () => false};
        if (!line) return rest;
        const plot = line.parentElement, number = card.querySelector(".gl-said b").firstChild, help = card.querySelector(".gl-help"), dot = plot.querySelector(".gl-dot");
        const said = line.dataset.said.split("|"), at = (line.dataset.at || "").split(" ").filter(Boolean), step = Number(line.dataset.days), last = said.length - 1;
        const columns = Array.from(plot.querySelectorAll(".gl-cols i")), was = {number: number.nodeValue, help: help.textContent, dot: dot && [dot.className, dot.style.cssText]};
        const known = said.map((_, i) => i).filter(i => at[i] !== "-"), tail = was.number.match(/\s*$/)[0];
        let shown = null, from = null, wait = 0, until = 0;
        const place = i => {
          number.nodeValue = said[i] + tail;
          const n = (last - i) * step;
          help.textContent = !n ? line.dataset.last : step > 1 ? `hace ${last - i} semana${last - i > 1 ? "s" : ""}` : `${day(n)} · ${n > 1 ? `hace ${n} días` : "ayer"}`;
          columns.forEach((c, j) => c.classList.toggle("gl-last", j === i));
          if (!dot) return;
          const [, top, tone] = at[i].match(/^([-\d.]+)(\w?)$/);
          dot.style.cssText = `left:${i / last * 100}%;top:${top}%`;
          dot.className = `gl-dot${{g: " gl-good", b: " gl-bad", c: " gl-calm"}[tone] || ""}`;
          line.style.left = dot.style.left;
        };
        const back = () => {
          clearTimeout(wait);
          from = null;
          if (shown === null) return;
          shown = null;
          card.classList.remove("is-read");
          help.style.minHeight = "";
          place(last);
          number.nodeValue = was.number;
          help.textContent = was.help;
          if (dot) [dot.className, dot.style.cssText] = was.dot;
        };
        const show = i => {
          if (shown === null) { help.style.minHeight = `${help.offsetHeight}px`; card.classList.add("is-read"); }
          if (i !== shown) place(shown = i);
        };
        const under = x => {
          const box = plot.getBoundingClientRect(), share = clamp((x - box.left) / box.width, 0, 1);
          return columns.length ? Math.min(Math.floor(share * said.length), last) : known.reduce((a, b) => Math.abs(b - share * last) < Math.abs(a - share * last) ? b : a);
        };
        const start = e => { from.on = true; clearTimeout(wait); try { plot.setPointerCapture(e.pointerId); } catch (err) { /* el dedo ya se levantó */ } show(under(from.now)); };
        on(plot, "pointerdown", e => {
          if (e.pointerType === "mouse" || !e.isPrimary) return;
          from = {x: e.clientX, now: e.clientX, on: false};
          clearTimeout(wait);
          wait = setTimeout(() => { if (from) start(e); }, 350);  // el dedo quieto también lee; un toque corto abre la tarjeta
        });
        on(plot, "pointermove", e => {
          if (e.pointerType === "mouse") { show(under(e.clientX)); return; }
          if (!from || !e.isPrimary) return;
          from.now = e.clientX;
          if (from.on) show(under(e.clientX)); else if (Math.abs(e.clientX - from.x) > 7) start(e);
        });
        on(plot, "pointerup", e => { if (from && from.on) until = Date.now() + 400; if (e.pointerType !== "mouse") back(); });
        on(plot, "pointercancel", back);  // el dedo iba a desplazar la página
        on(plot, "pointerleave", e => { if (e.pointerType === "mouse") back(); });
        on(plot, "contextmenu", e => { if (from) e.preventDefault(); });
        const summary = card.querySelector("summary");
        on(summary, "keydown", e => {
          const move = {ArrowLeft: -1, ArrowRight: 1}[e.key];
          if (!move || !plot.offsetWidth) return;
          e.preventDefault();
          show(known[clamp(known.indexOf(shown === null ? last : shown) + move, 0, known.length - 1)]);
        });
        on(summary, "blur", back);
        return {rest: back, held: () => Date.now() < until};
      };
      glances.classList.add("is-live");
      arrange(null);
      const readers = new Map(cards.map(card => [card, reader(card)]));
      cards.forEach(card => on(card.querySelector("summary"), "click", event => {
        event.preventDefault();
        if (readers.get(card).held()) return;  // estaba leyendo un día, no abriendo la tarjeta
        readers.get(card).rest();
        const before = card.getBoundingClientRect().top;
        arrange(card.open ? null : card);
        catchUp();  // su gráfico pudo quedar con el período o el tema anterior
        scroller().scrollTop += card.getBoundingClientRect().top - before;  // queda a la misma altura en que la tocaste
        const asked = card.open && event.target.closest(".gl-note") && card.querySelector(".fu-stop");
        if (asked) asked.scrollIntoView({behavior: "smooth", block: "center"});  // tocaste «¿Y si paras?»: eso está bajo el gráfico
      }));
      on(twoColumns, "change", () => arrange(null));
    }
    // Tu semana y cómo te fue en cada entrenamiento: las flechas pasan por los anteriores.
    // Las medidas de cada kilómetro, una a la vez: ritmo (barras, viene hecho) y las demás como puntos unidos. Tocar una columna abre su kilómetro.
    const KM_MEASURES = {
      ritmo: ["Ritmo"],
      pulso: ["Pulso", 0, "Pulsaciones por minuto en cada kilómetro."],
      latido: ["Por latido", 2, "Metros que avanzas con cada latido, en plano. Si baja, el mismo ritmo te está costando más."],
      cadencia: ["Cadencia", 0, "Pasos por minuto mientras corrías. No hay un número ideal: importa que no se caiga al final."],
      zancada: ["Zancada", 0, "Centímetros de cada paso. Se acorta en subida y también al cansarte."],
      contacto: ["Contacto", 0, "Milésimas de segundo de cada pie en el suelo. Sube al ir más lento y al cansarte."],
      rebote: ["Rebote", 1, "Centímetros que subes y bajas en cada paso."],
      desnivel: ["Desnivel", 0, "Metros que subiste o bajaste entre el inicio y el final de cada kilómetro."],
    };
    const kmCharts = card => {
      const choose = (panel, n) => {
        const item = panel.querySelector(`[data-km-item="${n}"]`), pick = panel.querySelector(".km-pick");
        if (!item || !pick) return;
        panel.querySelectorAll("[data-km-row]").forEach(b => b.classList.toggle("is-on", b.dataset.kmRow === String(n)));
        const row = document.createElement("div");
        row.className = item.className;
        row.append(...Array.from(item.cloneNode(true).childNodes));
        pick.replaceChildren(row);
        pick.hidden = false;
      };
      const draw = (graph, bars, key) => {
        const [name, digits, says] = KM_MEASURES[key];
        const said = v => v.toFixed(digits).replace(".", ",").replace("-", "−");
        const values = JSON.parse(graph.dataset.kmVals)[key], known = values.filter(v => v !== null);
        const limit = key === "pulso" && graph.dataset.kmTop ? Number(graph.dataset.kmTop) : null;
        const all = limit === null ? known : known.concat(limit);
        const low = Math.min(...all), high = Math.max(...all), span = high - low || 1;
        const at = v => 14 + (v - low) / span * 68;  // en % del alto: deja lugar arriba para las cifras
        const plot = document.createElement("div");
        plot.className = "km-chart km-dots";
        const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg"), line = document.createElementNS(NS, "polyline");
        svg.setAttribute("viewBox", "0 0 100 100");
        svg.setAttribute("preserveAspectRatio", "none");
        svg.setAttribute("aria-hidden", "true");
        line.setAttribute("points", values.map((v, i) => v === null ? "" : `${((i + .5) / values.length * 100).toFixed(2)},${(100 - at(v)).toFixed(2)}`).join(" ").trim());
        const spots = values.map((v, i) => v === null ? null : [((i + .5) / values.length * 100).toFixed(2), (100 - at(v)).toFixed(2)]).filter(Boolean);
        const area = document.createElementNS(NS, "polygon");
        area.setAttribute("points", [...spots.map(p => p.join(",")), `${spots[spots.length - 1][0]},100`, `${spots[0][0]},100`].join(" "));
        svg.append(area, line);
        plot.append(svg);
        if (limit !== null) {
          const top = document.createElement("span");
          top.className = "km-limit";
          top.style.bottom = `${at(limit)}%`;
          top.textContent = `tu pulso suave: ${limit}`;
          plot.append(top);
        }
        const most = values.indexOf(Math.max(...known)), least = values.indexOf(Math.min(...known));
        Array.from(bars.children).forEach((bar, i) => {
          const b = document.createElement("button"), v = values[i];
          b.type = "button";
          b.className = "km-col" + (bar.classList.contains("is-on") ? " is-on" : "");
          b.dataset.kmRow = bar.dataset.kmRow;
          b.setAttribute("aria-label", `Kilómetro ${bar.dataset.kmRow}: ${v === null ? "sin dato" : said(v)}`);
          b.append(...(v === null ? [] : [document.createElement("i")]), bar.querySelector("small").cloneNode(true));
          if (v !== null) b.style.setProperty("--y", at(v).toFixed(1));
          if (v !== null && (i === most || i === least || (i === values.length - 1 && Math.min(Math.abs(i - most), Math.abs(i - least)) > 2))) {
            const label = document.createElement("b");
            label.textContent = said(v);
            b.append(label);
          }
          plot.append(b);
        });
        graph.querySelector(".km-dots")?.remove();
        bars.after(plot);
        const text = graph.querySelector(".km-said") || graph.appendChild(Object.assign(document.createElement("p"), {className: "km-caption km-said"}));
        text.textContent = says;
        return name;
      };
      card.querySelectorAll(".km-graph").forEach(graph => {
        const panel = graph.closest("[data-km]"), bars = graph.querySelector(".km-chart");
        const own = JSON.parse(graph.dataset.kmVals);
        const nav = document.createElement("div");
        nav.className = "km-metrics";
        nav.setAttribute("role", "group");
        nav.setAttribute("aria-label", "Qué medida ver");
        Object.keys(KM_MEASURES).filter(k => k === "ritmo" || own[k]).forEach(key => {
          const b = document.createElement("button");
          b.type = "button";
          b.textContent = KM_MEASURES[key][0];
          b.setAttribute("aria-pressed", String(key === "ritmo"));
          on(b, "click", () => {
            nav.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
            const pace = key === "ritmo";
            graph.classList.toggle("is-dots", !pace);
            if (!pace) draw(graph, bars, key);
          });
          nav.append(b);
        });
        if (nav.children.length > 1) graph.prepend(nav);
        on(graph, "click", e => { const b = e.target.closest("[data-km-row]"); if (b) choose(panel, b.dataset.kmRow); });
        choose(panel, graph.dataset.kmFirst);
      });
    };
    const pages = (card, name) => {
      const nav = card && card.querySelector(`[data-${name}-nav]`);
      if (!nav) return null;
      const panels = Array.from(card.querySelectorAll(`[data-${name}]`));
      const steps = Array.from(nav.querySelectorAll(`[data-${name}-step]`));
      let shown = 0;
      const show = i => {
        shown = Math.max(0, Math.min(panels.length - 1, i));
        panels.forEach((p, k) => { p.hidden = k !== shown; });
        card.querySelector(`[data-${name}-title]`).textContent = panels[shown].dataset[`${name}Label`];
        steps.forEach(x => { x.disabled = Number(x.dataset[`${name}Step`]) > 0 ? shown === panels.length - 1 : shown === 0; });
      };
      nav.hidden = false;
      steps.forEach(b => on(b, "click", () => show(shown + Number(b.dataset[`${name}Step`]))));
      return show;
    };
    pages($(".week-card"), "week");
    // La curva de una salida: con el dedo o el ratón encima se lee ese punto; al tocar otra vez ahí mismo, vuelve lo escrito.
    $$("[data-cv]").forEach(box => {
      const spots = JSON.parse(box.dataset.cv), plots = Array.from(box.querySelectorAll(".cv-plot"));
      const read = Object.assign(document.createElement("p"), {className: "cv-read"}), lines = [];
      read.setAttribute("aria-hidden", "true");
      box.append(read);
      let shown = null, from = null;
      const hide = () => { shown = null; box.classList.remove("is-live"); lines.splice(0).forEach(x => x.remove()); };
      const show = e => {
        const area = plots[0].getBoundingClientRect(), x = (e.clientX - area.left) / area.width * 100;
        const spot = spots.reduce((a, b) => Math.abs(b[0] - x) < Math.abs(a[0] - x) ? b : a);
        if (spot === shown) return;
        hide();
        shown = spot;
        const [, km, pace, beat, steps, height] = spot, more = document.createElement("small");
        more.textContent = [beat && `${beat} pulsaciones`, steps && `${steps} pasos`, height !== null && `a ${height} m de altura`].filter(Boolean).join(" · ");
        read.replaceChildren([km, pace && `${pace} por km`].filter(Boolean).join(" · "), more);
        plots.forEach(p => {
          const line = Object.assign(document.createElement("i"), {className: "cv-line"});
          line.style.left = `${spot[0]}%`;
          p.append(line);
          lines.push(line);
        });
        box.classList.add("is-live");
      };
      on(box, "pointerdown", e => {
        const before = shown;
        show(e);
        from = {x: e.clientX, same: before !== null && before === shown, touch: e.pointerType !== "mouse"};
      });
      on(box, "pointermove", e => { if (e.pointerType === "mouse" || from) show(e); });
      on(box, "pointerup", e => { if (from && from.touch && from.same && Math.abs(e.clientX - from.x) < 8) hide(); from = null; });
      on(box, "pointercancel", () => { from = null; });  // el dedo iba a desplazar la página
      on(box, "pointerleave", e => { if (e.pointerType === "mouse") hide(); });
      on(box, "click", e => e.stopPropagation());  // la tarjeta se cierra al tocar el círculo, no al leer la curva
    });
    // La huella de una sesión: al tocar un bloque se leen sus números; el mismo toque los quita.
    $$("[data-hu]").forEach(box => {
      const bars = box.querySelector(".hu-bars"), blocks = Array.from(bars.querySelectorAll("[data-t]"));
      if (!blocks.length) return;
      const read = Object.assign(document.createElement("p"), {className: "hu-read"});
      read.setAttribute("aria-live", "polite");
      box.querySelector(".hu-names").append(read);
      on(bars, "click", e => {
        e.stopPropagation();
        const gap = b => { const r = b.getBoundingClientRect(); return Math.max(r.left - e.clientX, e.clientX - r.right, 0); };
        const block = blocks.reduce((a, b) => gap(b) < gap(a) ? b : a), same = block.classList.contains("is-on");
        blocks.forEach(b => b.classList.toggle("is-on", b === block && !same));
        box.classList.toggle("is-live", !same);
        read.textContent = same ? "" : block.dataset.t;
      });
    });
    // El calor y tu ritmo: al tocar cerca de un punto se lee qué salida es; el mismo toque lo quita.
    $$("[data-ca]").forEach(box => {
      const title = box.querySelector(".ca-title"), dots = Array.from(box.querySelectorAll("[data-t]")), usual = title.textContent;
      on(box.querySelector(".ca-plot"), "click", e => {
        const far = d => { const r = d.getBoundingClientRect(); return Math.hypot(r.left + r.width / 2 - e.clientX, r.top + r.height / 2 - e.clientY); };
        const dot = dots.reduce((a, b) => far(b) < far(a) ? b : a), same = dot.classList.contains("is-on") || far(dot) > 40;
        dots.forEach(d => d.classList.toggle("is-on", d === dot && !same));
        title.textContent = same ? usual : dot.dataset.t;
        title.classList.toggle("is-live", !same);
      });
    });
    // A qué hora salir: lo que corresponde a este momento del día, aunque la página se haya armado antes (mejor_hora.py).
    const outings = $$("[data-mh]").map(box => ({box, plan: JSON.parse(box.dataset.mh), bars: Array.from(box.querySelectorAll("[data-h]")), read: box.querySelector("[data-mh-read]")}));
    const timely = () => {
      const now = new Date(), day = x => [x.getFullYear(), x.getMonth() + 1, x.getDate()].map(n => String(n).padStart(2, "0")).join("-");
      const today = day(now), hour = now.getHours() + (now.getMinutes() > 30 ? 1 : 0), tomorrow = day(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1));
      const shown = new Map();
      outings.forEach(({box, plan, bars}) => {
        const here = box.closest("[data-mh-in]"), head = box.closest("details")?.querySelector(":scope > summary [data-mh-short]");
        const same = plan.dia === today, listed = here?.dataset.mhIn === "correr";
        box.hidden = plan.dia < today || (same && hour > Number(bars[bars.length - 1].dataset.h)) || (here !== null && shown.has(here));
        if (box.hidden) {
          if (head && !shown.has(here)) head.textContent = "";
          return;
        }
        const [, title, text, good, name, what, short] = (same && plan.dice.filter(x => x[0] <= hour).pop()) || plan.dice[0];
        box.querySelector("[data-mh-title]").textContent = title;
        box.querySelector("[data-mh-text]").textContent = text;
        bars.forEach(b => {
          const h = Number(b.dataset.h);
          b.classList.toggle("is-best", good.includes(h));
          b.classList.toggle("is-past", same && h < hour);
        });
        box.querySelector("[data-mh-key]").hidden = !good.length;
        const more = box.querySelector("[data-mh-box]");
        more.hidden = !name;
        more.firstElementChild.textContent = name;
        more.lastElementChild.textContent = what;
        const word = same ? "Hoy" : plan.dia === tomorrow ? "Mañana" : new Date(`${plan.dia}T12:00`).toLocaleDateString("es", {weekday: "long"});
        const dated = box.querySelector("[data-mh-day]");
        if (dated) dated.textContent = word;
        if (head) head.textContent = listed ? `${word}, ${title.replace(/^Sal /, "").replace(/^./, c => c.toLowerCase())}` : short;
        if (here) shown.set(here, listed || Boolean(short));
      });
      $$("[data-mh-in]").forEach(x => { x.hidden = !shown.get(x); });
    };
    outings.forEach(({box, bars, read}) => {
      const usual = read.textContent;
      on(box.querySelector(".mh-bars"), "click", e => {
        const far = b => { const r = b.getBoundingClientRect(); return Math.abs(r.left + r.width / 2 - e.clientX); };
        const bar = bars.reduce((a, b) => far(b) < far(a) ? b : a), same = bar.classList.contains("is-on");
        bars.forEach(b => b.classList.toggle("is-on", b === bar && !same));
        read.textContent = same ? usual : bar.dataset.t;
        read.classList.toggle("is-live", !same);
      });
    });
    if (outings.length) {
      timely();
      on(document, "visibilitychange", () => { if (!document.hidden) timely(); });
    }
    $$("[data-clima-on]").forEach(b => on(b, "click", () => {
      if (b.getAttribute("aria-pressed") === "true") return;
      const yes = b.dataset.climaOn === "1";
      $$("[data-clima-on]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
      window.PulsarEntreno?.later({accion: "plan-carrera", datos: {hacer: "clima", activo: yes}, label: "Guardando…"});
      window.PulsarEntreno?.say(yes ? "Anotado: la temperatura aparece en la próxima actualización." : "Anotado: ya no se pregunta la temperatura.", 5000);
    }));
    // Tus salidas a fondo: se elige una arriba (o con las flechas) y se ve entera.
    const kms = $(".km-card");
    const showKm = pages(kms, "km");
    if (kms) kmCharts(kms);
    if (showKm) {
      const chips = kms.querySelector("[data-km-chips]");
      const marks = Array.from(chips.querySelectorAll("[data-km-go]"));
      const mark = (behavior = "smooth") => {  // la salida que se ve, marcada también en la fila de arriba
        const now = kms.querySelector("[data-km]:not([hidden])").dataset.km;
        marks.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.kmGo === now)));
        const chosen = marks.find(b => b.dataset.kmGo === now);
        chips.scrollTo({left: chosen.offsetLeft - chips.clientWidth / 2 + chosen.offsetWidth / 2, behavior});
      };
      chips.hidden = false;
      // lo nuevo está a la derecha: al abrirse la ventana, la fila parte en la salida que se ve
      let wide = 0;
      new ResizeObserver(() => { if (!wide && chips.clientWidth) mark("instant"); wide = chips.clientWidth; }).observe(chips);
      $$("[data-km-go]").forEach(b => on(b, "click", () => { showKm(Number(b.dataset.kmGo)); mark(); }));
      kms.querySelectorAll("[data-km-step]").forEach(b => on(b, "click", () => mark()));
    }
    // La tarjeta del círculo se abre y se cierra al tocarla. En la primera ventana de Correr el renglón de tu última salida se
    // despliega ahí mismo (su detalle viene prestado de «Por km») y, al tocar otra vez el círculo, vuelve a ser un renglón.
    if (kms) {
      let opened = null;
      const at = x => x.getBoundingClientRect().top;
      const stay = (x, y) => { scroller().scrollTop += at(x) - y; };  // lo que tocaste no se mueve de su lugar en la pantalla
      const roof = () => { const bar = bottomTabs.matches ? document.querySelector(".sidebar") : $("[data-tabs]"); return (bar ? bar.offsetHeight : 0) + 10; };  // la barra fija de arriba
      const fold = (panel, shut) => {
        panel.classList.toggle("is-shut", shut);
        panel.querySelector("[data-km-fold]")?.setAttribute("aria-expanded", String(!shut));
      };
      shutKm = () => {
        if (!opened) return;
        const {line, panel, box, place, hid} = opened;
        opened = null;
        line.hidden = false;
        place.replaceWith(panel);
        panel.hidden = hid;
        box.remove();
      };
      $$("[data-km-open]").forEach(line => on(line, "click", e => {
        const y = at(line);
        shutKm();
        const panel = kms.querySelector(`[data-km="${line.dataset.kmOpen}"]`);
        if (!panel) return;
        const box = Object.assign(document.createElement("div"), {className: "km-card km-here"}), place = document.createComment("");
        opened = {line, panel, box, place, hid: panel.hidden};
        panel.before(place);
        box.append(panel);
        line.before(box);
        line.hidden = true;
        panel.hidden = false;
        fold(panel, false);
        stay(box, y);
        if (!e.detail) panel.querySelector("[data-km-fold]")?.focus({preventScroll: true});  // con el teclado, se puede cerrar con la misma tecla
      }));
      kms.querySelectorAll("[data-km]").forEach(panel => {
        const hero = panel.querySelector(".km-hero"), mark = hero && hero.querySelector("[data-km-fold]");
        if (!mark) return;  // una página guardada de antes no lo trae
        mark.hidden = false;
        hero.classList.add("is-live");
        on(hero, "click", e => {
          if (!opened || opened.panel !== panel) return fold(panel, !panel.classList.contains("is-shut"));
          const {line, box} = opened, y = Math.max(at(box), roof());
          shutKm();
          stay(line, y);
          if (!e.detail) line.focus({preventScroll: true});
        });
      });
    }
    const training = $(".training-card");
    const showTraining = pages(training, "training");
    if (showTraining) {
      training.querySelectorAll("[data-training-same]").forEach(p => { p.hidden = false; });
      training.querySelectorAll("[data-training-to]").forEach(b => on(b, "click", () => {
        showTraining(Number(b.dataset.trainingTo));
        // el botón que tocaste quedó en la sesión que se fue: el foco pasa al mismo botón de la que llegó
        training.querySelector(".tr-panel:not([hidden]) [data-training-to][aria-pressed='true']")?.focus({preventScroll: true});
      }));
    }
    // Los ejercicios de la sesión: al tocar uno se abre bajo su fila; al volver a tocarlo se cierra.
    if (training) {
      const tiles = Array.from(training.querySelectorAll("[data-ex-open]"));
      const open = (b, yes) => { b.setAttribute("aria-expanded", String(yes)); $("#" + b.getAttribute("aria-controls")).hidden = !yes; };
      tiles.forEach(b => on(b, "click", () => {
        const yes = b.getAttribute("aria-expanded") !== "true", y = b.getBoundingClientRect().top;
        tiles.forEach(x => { if (x !== b && x.getAttribute("aria-expanded") === "true") open(x, false); });
        open(b, yes);
        const moved = b.getBoundingClientRect().top - y;  // si se cerró otro más arriba, el que tocaste no se mueve de su lugar
        if (moved) (document.scrollingElement || document.documentElement).scrollTop += moved;
      }));
    }
    // Tus noches: al tocar una barra se leen sus horas.
    const nights = $(".nights");
    const nightDetail = $("[data-night-detail]");
    if (nights && nightDetail) {
      const bars = Array.from(nights.querySelectorAll("[data-night]"));
      nightDetail.hidden = false;
      nightDetail.textContent = nightDetail.dataset.idle;
      bars.forEach(b => on(b, "click", () => {
        const same = b.classList.contains("on");
        bars.forEach(x => x.classList.toggle("on", x === b && !same));
        nights.classList.toggle("has-sel", !same);
        nightDetail.textContent = same ? nightDetail.dataset.idle : b.dataset.night;
      }));
    }
    // ---- las pestañas: <html data-tab> dice cuál se ve (pulsar.css esconde el resto)
    const tabButtons = $$("[data-tab-to]");
    const tabKeys = tabButtons.map(b => b.dataset.tabTo);
    const tabbed = $("[data-tabbed]");
    const places = {};  // dónde ibas en cada pestaña
    function tabTop() {  // en el teléfono cada pestaña parte arriba de todo; en el PC, justo bajo el nombre del perfil
      if (bottomTabs.matches || !tabbed) return 0;
      return Math.max(0, tabbed.getBoundingClientRect().top + scroller().scrollTop);
    }
    function showTab(key, {move = true} = {}) {
      if (!tabKeys.length) { html.dataset.tab = "hoy"; return; }
      if (!tabKeys.includes(key)) key = "hoy";
      const before = html.dataset.tab, y = scroller().scrollTop;
      html.dataset.tab = key;
      try { sessionStorage.setItem(KEYS.tab, key); } catch (e) { /* nada */ }
      tabButtons.forEach(b => {
        if (b.dataset.tabTo === key) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
      });
      if (before !== key) {
        $$("dialog[data-vt][open]").forEach(shutDetail);  // una hoja abierta no puede quedar atrás, escondida
        places[before] = y;
        if (move) scroller().scrollTop = key in places ? places[key] : Math.min(y, tabTop());
      }
      catchUp();
    }
    function catchUp() {  // lo que cambió mientras no se veía: período, tema o el ancho de la pantalla
      for (const view of views.values()) {
        if (!view.drawn || !isShown(view.gd)) continue;
        if (view.dirty) render(view);
        else if (view.gd._fullLayout && Math.abs(view.gd._fullLayout.width - view.gd.clientWidth) > 1) Plotly.Plots.resize(view.gd);
      }
      schedule();
    }
    const tabBar = $("[data-tabs]");
    if (tabBar) tabBar.hidden = false;
    tabButtons.forEach(b => on(b, "click", () => {
      if (b.dataset.tabTo !== html.dataset.tab) showTab(b.dataset.tabTo);
      else window.scrollTo({top: tabTop(), behavior: "smooth"});  // la que ya miras: vuelve arriba
    }));
    $$("[data-go]").forEach(b => on(b, "click", () => showTab(b.dataset.go)));
    // ---- Recuperación, de un vistazo: el detalle de cada dato sube en una hoja
    const shutDetail = box => { box.close(); html.classList.remove("pulsar-lock"); };
    const openDetail = box => {
      if (!box || box.open) return;
      html.classList.add("pulsar-lock");
      box.showModal();
      box.querySelector(".vt-in").scrollTop = 0;
      catchUp();
    };
    $$("[data-sheet]").forEach(b => on(b, "click", () => openDetail(root.querySelector("#" + CSS.escape(b.dataset.sheet)))));
    $$("dialog[data-vt]").forEach(box => {
      const top = box.querySelector("[data-grab]");
      let from = null, far = 0;
      on(box.querySelector("[data-vt-close]"), "click", () => shutDetail(box));
      on(box, "click", e => { if (e.target === box) shutDetail(box); });  // un toque afuera
      on(box, "close", () => html.classList.remove("pulsar-lock"));  // con el teclado
      on(top, "pointerdown", e => {  // o arrastrarla hacia abajo desde su título
        if (e.target.closest("button")) return;
        from = e.clientY;
        far = 0;
        top.setPointerCapture(e.pointerId);
      });
      on(top, "pointermove", e => {
        if (from === null) return;
        far = Math.max(0, e.clientY - from);
        box.style.transform = `translateY(${far}px)`;
      });
      ["pointerup", "pointercancel"].forEach(type => on(top, type, () => {
        if (from === null) return;
        from = null;
        box.style.transform = "";
        if (far > 80 && type === "pointerup") shutDetail(box);
      }));
    });
    const goTo = target => {
      if (!target) return false;
      const holder = target.closest("[data-in]");
      const same = !holder || holder.dataset.in === html.dataset.tab;
      const part = target.closest("[data-gy]"), run = target.closest("[data-rn]");
      if (part) showPart(part.dataset.gy);
      if (run) showRun(run.closest("[data-rn-group]"), run.dataset.rn);
      if (!same || part || run) showTab(holder.dataset.in, {move: false});
      const fold = target.closest("details");
      if (fold) fold.open = true;  // una tarjeta cerrada se abre al llegar a ella
      openDetail(target.closest("dialog[data-vt]"));
      target.scrollIntoView({behavior: same ? "smooth" : "auto", block: "start"});
      return true;
    };
    // «Hoy», solo si la página es de hoy: abierta sin conexión puede ser la de ayer
    $$("[data-td-day]").forEach(x => {
      const at = new Date(`${x.dataset.tdDay}T12:00`);
      if (at.toDateString() !== new Date().toDateString()) x.textContent = `El ${at.toLocaleDateString("es", {weekday: "long"})} ${at.getDate()}`;
    });
    $$("[data-goto]").forEach(b => on(b, "click", () => {
      goTo(root.querySelector("#" + CSS.escape(b.dataset.goto)));
      if (b.hasAttribute("data-plan-go")) openPlan(b.dataset.planGo);
    }));

    // ------------------------------------------------------------------ arranque
    applyTheme();
    sizeLegends();
    showTab(html.dataset.tab, {move: false});  // la que estabas mirando, también después de actualizar
    // Al abrir se ven a lo más 6 meses. El historial de una fuente puede partir mucho antes que el de otra (Hevy antes
    // que el reloj, por ejemplo) y con todo el historial esos gráficos partirían vacíos. «1 año» y «Todo» muestran
    // todo, vacío incluido, hasta que vuelvas a abrir; un período más corto que elijas se recuerda.
    const OPEN_MAX = 182;
    const options = $$("[data-range]").map(b => +b.dataset.range);
    const daysOf = d => d || Math.round((FULL[1] - FULL[0]) / DAY);  // «Todo» = todo tu historial
    let start = +saved(KEYS.period, String(OPEN_MAX));
    if (!options.includes(start) || daysOf(start) > OPEN_MAX) start = options.includes(OPEN_MAX) ? OPEN_MAX : 0;
    setPeriod(start, {persist: false});
    for (const id of Object.keys(CHARTS)) {
      const gd = root.querySelector("#" + CSS.escape(id));
      if (!gd) continue;
      if (lazy) lazy.observe(gd); else draw(id);
    }
    schedule();

    const handle = {
      select: i => select(i, {reveal: true}),
      goTo: selector => goTo(root.querySelector(selector)),  // nube.js: al tocar un aviso
      selected: () => D.dates[S.sel],
      dispose() {
        listeners.forEach(([t, type, h, o]) => t.removeEventListener(type, h, o));
        observers.forEach(o => o.disconnect());
        timers.forEach(t => clearTimeout(t));
        if (S.frame) cancelAnimationFrame(S.frame);
        if (window.Plotly) for (const view of views.values()) Plotly.purge(view.gd);
        if (viewer) { if (viewer.el.open) viewer.el.close(); viewer.el.remove(); }
        if (sheet) { if (sheet.open) sheet.close(); sheet.remove(); }
        html.classList.remove("pulsar-lock");
        if (active === handle) active = null;
      },
    };
    active = handle;
    return handle;
  }

  return {mount, fmt};
})();

// Escrito por Matías Hernán
// Tu plan de carrera: el formulario que opina de tu meta mientras la escribes, las semanas y los botones para mandar al reloj.
// Va pegado a graficos.js (dashboard.CHARTS_JS) y sirve igual en el PC y en el iPhone. Guardar y mandar es de cada app: las dos
// ofrecen window.PulsarPlanCarrera(datos, texto) → {ok, message} (app.js en el PC, nube.js en el iPhone).
window.PulsarCarrera = (() => {
  "use strict";

  const clock = seconds => {
    const t = Math.round(seconds), h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = String(t % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
  };
  const number = (v, d = 1) => v.toFixed(d).replace(/\.0$/, "").replace(".", ",");
  const esc = text => String(text).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const DAY = 86400000;
  const LONG = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];

  // Entre dos distancias de la tabla se interpola en escala logarítmica, que es como cambia el tiempo con la distancia.
  function between(kms, values, km, log) {
    const f = log ? Math.log : x => x, back = log ? Math.exp : x => x;
    if (km <= kms[0]) return log ? values[0] * Math.pow(km / kms[0], 1.07) : values[0];
    for (let i = 1; i < kms.length; i++) {
      if (km > kms[i] && i < kms.length - 1) continue;
      const t = (Math.log(km) - Math.log(kms[i - 1])) / (Math.log(kms[i]) - Math.log(kms[i - 1]));
      return back(f(values[i - 1]) + (f(values[i]) - f(values[i - 1])) * t);
    }
    return values[values.length - 1];
  }

  // Lo mismo que carrera.outlook, desde la tabla que manda el servidor.
  function outlook(data, km, weeks, days) {
    const now = between(data.km, data.ahora, km, true), grid = data.semanas, rows = data.tabla[days];
    const at = Math.min(Math.max(weeks, 0), grid[grid.length - 1]);
    const i = grid.findIndex(w => w >= at), before = i ? grid[i - 1] : 0, part = (at - before) / (grid[i] - before);
    const read = k => {
      const a = i ? between(data.km, rows[i - 1][k], km, true) : now, b = between(data.km, rows[i][k], km, true);
      return a + (b - a) * part;
    };
    return {now, likely: read(0), best: read(1), longest: between(data.km, rows[i][2], km, false), need: between(data.km, data.falta, km, false)};
  }

  function nice(seconds, km) {  // carrera.nice
    const step = km <= 5 ? 10 : km <= 12 ? 30 : km <= 25 ? 60 : 300;
    return Math.ceil(seconds / step - 1e-9) * step;
  }

  function verdict(target, o) {  // carrera.verdict
    if (target > o.now * 1.005) return "facil";
    if (target >= o.likely * 0.995) return "alcance";
    return target >= o.best * 0.995 ? "ambiciosa" : "irreal";
  }

  // Sin elegir, el iPhone muestra la fecha de hoy en gris y parece que ya hay una puesta: mejor «Elige el día» (app.css).
  const emptyDate = input => input.closest(".date-pick")?.classList.toggle("is-empty", !input.value);

  function mount(root) {
    const host = root === document ? (document.querySelector(".viz-root") || document.body) : (root.closest?.(".viz-root") || document.body);
    const $ = (s, r = root) => r.querySelector(s), $$ = (s, r = root) => Array.from(r.querySelectorAll(s));

    // ---- las semanas del plan
    const card = $("[data-race]");
    const weeks = card ? $$("[data-rc-week]", card) : [];
    if (weeks.length) {
      const nav = $("[data-rc-nav]", card), steps = $$("[data-rc-step]", nav), cols = $$("[data-rc-to]", card);
      let shown = Number(card.dataset.rcHere || 1);
      const show = n => {
        shown = Math.min(Math.max(n, 1), weeks.length);
        weeks.forEach(w => { w.hidden = Number(w.dataset.rcWeek) !== shown; });
        cols.forEach(c => c.classList.toggle("is-on", Number(c.dataset.rcTo) === shown));
        steps.forEach(b => { b.disabled = Number(b.dataset.rcStep) < 0 ? shown === 1 : shown === weeks.length; });
      };
      nav.hidden = false;
      steps.forEach(b => b.addEventListener("click", () => show(shown + Number(b.dataset.rcStep))));
      cols.forEach(c => c.addEventListener("click", () => show(Number(c.dataset.rcTo))));
      show(shown);
    }

    // ---- el cuadro «Carreras»: con un plan en marcha, lleva directo a él
    const box = document.querySelector("#dlg-races .race-plan");
    if (box) {
      const [title, text, button] = [box.querySelector("b"), box.querySelector("p"), box.querySelector("button")];
      box.dataset.idle = box.dataset.idle || JSON.stringify([title.textContent, text.textContent, button.textContent]);
      const idle = JSON.parse(box.dataset.idle), going = card && card.querySelector(".rc-left");
      title.textContent = going ? `Tu plan: ${card.querySelector("h3").textContent}` : idle[0];
      text.textContent = going ? `Faltan ${going.textContent}.` : idle[1];
      button.textContent = going ? "Ver mi plan" : idle[2];
      button.toggleAttribute("data-race-open", !going);
      button.toggleAttribute("data-race-see", Boolean(going));
      let use = box.parentNode.querySelector(".race-bring");  // y si ya tienes un plan en Garmin, también se ofrece aquí
      if (!use) {
        use = document.createElement("button");
        use.type = "button";
        use.className = "race-bring";
        use.textContent = "Usar entrenamientos que ya tengo en Garmin";
        use.setAttribute("data-bring-open", "");
        box.after(use);
      }
      use.hidden = Boolean(going) || !$("[data-bring-dialog]");
    }

    // ---- pedirle algo al servidor
    async function ask(button, datos, text, note, run = window.PulsarPlanCarrera) {
      if (!run) return null;
      const label = button.querySelector(".label") || button, idle = label.textContent;
      label.textContent = text;
      button.disabled = true;
      const result = await run(datos, text, note);
      if (button.isConnected) {
        label.textContent = idle;
        button.disabled = false;
      }
      return result;
    }
    $$("[data-race-send]").forEach(b => b.addEventListener("click", event => {
      event.preventDefault();
      const id = b.dataset.raceSend;
      ask(b, {hacer: "enviar", sesiones: id === "todas" ? null : [id]}, "Mandando a tu Garmin…");
    }));
    $$("[data-race-answer]").forEach(b => b.addEventListener("click", () => {
      const how = b.dataset.raceAccept, yes = how === "1" || how === "suave";
      ask(b, {hacer: "responder", cambio: b.dataset.raceAnswer, acepta: how === "suave" ? "suave" : yes}, yes ? "Ajustando tu plan…" : "Guardando…");
    }));
    $$("[data-race-move]").forEach(b => b.addEventListener("click", () => {
      ask(b, {hacer: "mover", sesion: b.dataset.raceMove, dia: b.dataset.raceDay}, "Cambiando…");
    }));
    $$("[data-td-days]").forEach(b => b.addEventListener("click", () => {  // en Hoy: los días se abren y se cierran con el mismo toque
      const box = document.getElementById(b.getAttribute("aria-controls"));
      if (!box) return;
      box.hidden = !box.hidden;
      b.setAttribute("aria-expanded", String(!box.hidden));
    }));
    $$("[data-race-skip]").forEach(b => b.addEventListener("click", () => {
      if (b.dataset.armed !== "1") {  // pide un segundo toque, como quitar el plan
        const label = b.querySelector(".label"), idle = label.textContent;
        b.dataset.armed = "1";
        label.textContent = "Toca de nuevo para confirmar";
        setTimeout(() => { b.dataset.armed = "0"; if (!b.disabled) label.textContent = idle; }, 4000);
        return;
      }
      ask(b, {hacer: "saltar", sesion: b.dataset.raceSkip}, "Ajustando tu plan…");
    }));
    // «No me siento bien»: el motivo sugiere cuánto bajar y cómo volver; lo puedes cambiar
    const unwell = $("[data-race-unwell]");
    if (unwell) {
      unwell.addEventListener("change", event => {
        const it = event.target;
        if (it.name !== "motivo") return;
        for (const field of ["nivel", "vuelta"]) {
          const pick = unwell.querySelector(`input[name="${field}"][value="${it.dataset[field]}"]`);
          if (pick) pick.checked = true;
        }
      });
      unwell.addEventListener("submit", event => {
        event.preventDefault();
        const form = new FormData(unwell);
        ask(unwell.querySelector("button[type=submit]"), {hacer: "malestar", motivo: form.get("motivo"), dias: Number(form.get("dias")),
          nivel: form.get("nivel"), vuelta: form.get("vuelta")}, "Ajustando tu plan…");
      });
    }
    $$("[data-race-pace]").forEach(b => b.addEventListener("click", () => ask(b, {hacer: "ritmo", segundos: Number(b.dataset.racePace)}, "Cambiando tus ritmos…")));
    $$("[data-race-pace-undo]").forEach(b => b.addEventListener("click", () => ask(b, {hacer: "ritmo-deshacer"}, "Deshaciendo…")));
    $$("[data-race-auto]").forEach(b => b.addEventListener("click", () => {
      const on = b.dataset.raceAuto === "1";
      ask(b, {hacer: "auto", activo: on}, on ? "Mandando a tu Garmin…" : "Apagando…");
    }));
    $$("[data-race-well]").forEach(b => b.addEventListener("click", () => ask(b, {hacer: "recuperado"}, "Ajustando tu plan…")));
    const remove = $("[data-race-remove]");
    if (remove) remove.addEventListener("click", () => {
      if (remove.dataset.armed !== "1") {  // quitar pide un segundo toque
        const label = remove.querySelector(".label"), idle = label.textContent;
        remove.dataset.armed = "1";
        label.textContent = "Toca de nuevo para quitarlo";
        setTimeout(() => { remove.dataset.armed = "0"; if (!remove.disabled) label.textContent = idle; }, 4000);
        return;
      }
      ask(remove, {hacer: "quitar"}, "Quitando el plan…");
    });

    $$("[data-race-drop]").forEach(b => b.addEventListener("click", () => {
      if (b.dataset.armed !== "1") {  // quitar la carrera también pide un segundo toque
        const label = b.querySelector(".label"), idle = label.textContent;
        b.dataset.armed = "1";
        label.textContent = "Toca de nuevo para quitarla";
        setTimeout(() => { b.dataset.armed = "0"; if (!b.disabled) label.textContent = idle; }, 4000);
        return;
      }
      ask(b, b.dataset.raceDrop, "Quitando la carrera…", undefined, window.PulsarQuitarCarrera);
    }));

    // ---- el formulario. Vive fuera de las pestañas: si los datos se refrescan mientras lo llenas, no se cierra
    for (const [mark, wire] of [["[data-race-dialog]", form], ["[data-bring-dialog]", bring]]) {
      const fresh = $(mark);
      const before = Array.from(document.querySelectorAll(mark)).filter(d => d !== fresh);
      if (before.some(d => d.open)) { if (fresh) fresh.remove(); }
      else {
        before.forEach(d => d.remove());
        if (fresh) { host.appendChild(fresh); wire(fresh, ask); }
      }
    }
    document.querySelectorAll("[data-bring-search]").forEach(b => {
      if (b.dataset.wired) return;
      b.dataset.wired = "1";
      b.addEventListener("click", async () => {
        const result = await ask(b, {hacer: "buscar"}, "Buscando en tu Garmin…");
        if (result?.ok) b.closest("dialog")?.close();
      });
    });
  }

  // ---- elegir entrenamientos de tu Garmin: por semana o uno por uno
  function bring(dialog) {
    const {lista, hoy, elegidos} = JSON.parse(dialog.dataset.bring), $ = s => dialog.querySelector(s);
    const day = iso => new Date(`${iso}T12:00:00`), iso = d => new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const monday = text => { const d = day(text); d.setDate(d.getDate() - (d.getDay() + 6) % 7); return iso(d); };
    const short = text => day(text).toLocaleDateString("es", {day: "numeric", month: "short"}).replace(".", "");
    // de qué plan es cada uno, según su descripción en Garmin; el que más tiene por delante parte marcado
    const groups = [...new Set(lista.map(x => x.grupo))].map(g => ({g, items: lista.filter(x => x.grupo === g), ahead: lista.filter(x => x.grupo === g && x.fecha >= hoy).length}))
      .sort((a, b) => b.ahead - a.ahead);
    const main = groups.find(x => x.g && x.ahead) || null;
    const chosen = new Set(elegidos.length ? elegidos : (main ? main.items : lista.filter(x => x.fecha >= hoy)).map(x => x.clave));
    const weeks = [...new Set(lista.map(x => monday(x.fecha)))].map(w => ({w, items: lista.filter(x => monday(x.fecha) === w)}));
    const list = $("[data-bring-list]"), now = monday(hoy);

    list.innerHTML = weeks.map(({w, items}, n) => {
      const end = day(w); end.setDate(end.getDate() + 6);
      const km = items.reduce((t, x) => t + x.km, 0), other = main ? items.filter(x => x.grupo !== main.g).length : 0;
      const about = [`${items.length} entrenamiento${items.length === 1 ? "" : "s"}`, km ? `${Math.round(km)} km` : "", w < now ? "ya pasó" : w === now ? "esta semana" : ""].filter(Boolean).join(" · ");
      return `<div class="br-week" data-week="${n}"><div class="br-head"><label class="br-check"><input type="checkbox" data-week-all aria-label="Toda la semana del ${short(w)}"></label>` +
        `<button type="button" class="br-open" aria-expanded="false"><span><b>${short(w)} al ${short(iso(end))}</b><small>${about}</small>` +
        `${other ? `<small class="br-other">${other === 1 ? "1 no es" : `${other} no son`} del mismo plan</small>` : ""}</span><i aria-hidden="true"></i></button></div><div class="br-items" hidden>` +
        items.map(x => `<label class="br-item"><input type="checkbox" value="${esc(x.clave)}"><span class="br-day">${day(x.fecha).toLocaleDateString("es", {weekday: "short"}).replace(".", "")} ${day(x.fecha).getDate()}</span>` +
          `<span class="br-name">${esc(x.nombre)}<small>${[x.km ? `${number(x.km)} km` : "", x.s >= 60 ? `${Math.round(x.s / 60)} min` : "", x.hecho ? "hecho" : "", main && x.grupo !== main.g ? "de otro plan" : ""].filter(Boolean).join(" · ")}</small></span></label>`).join("") + "</div></div>";
    }).join("");

    const boxes = Array.from(list.querySelectorAll(".br-item input"));
    function paint() {
      boxes.forEach(b => { b.checked = chosen.has(b.value); });
      list.querySelectorAll(".br-week").forEach(w => {
        const inside = Array.from(w.querySelectorAll(".br-item input")), on = inside.filter(b => b.checked).length, all = w.querySelector("[data-week-all]");
        all.checked = on === inside.length;
        all.indeterminate = on > 0 && on < inside.length;
      });
      const picked = lista.filter(x => chosen.has(x.clave)), left = picked.filter(x => x.fecha >= hoy).length;
      $("[data-bring-count]").textContent = picked.length ? `${picked.length} elegidos, ${left} por hacer` : "Ninguno elegido";
      dialog.querySelectorAll("[data-group]").forEach(b => {
        const keys = b.dataset.group === "todos" ? lista : b.dataset.group === "nada" ? [] : groups[Number(b.dataset.group)].items;
        b.setAttribute("aria-pressed", String(picked.length === keys.length && keys.every(x => chosen.has(x.clave))));
      });
      $("[data-bring-error]").hidden = true;
    }
    const named = groups.map((x, i) => [i, x]).filter(([, x]) => x.g).slice(0, 3);
    $("[data-bring-groups]").innerHTML = named.map(([i, x]) => `<button type="button" data-group="${i}">${esc(x.g.split(" · ")[0])} (${x.items.length})</button>`).join("") +
      `<button type="button" data-group="todos">Todos (${lista.length})</button><button type="button" data-group="nada">Ninguno</button>`;
    dialog.querySelectorAll("[data-group]").forEach(b => b.addEventListener("click", () => {
      chosen.clear();
      (b.dataset.group === "todos" ? lista : b.dataset.group === "nada" ? [] : groups[Number(b.dataset.group)].items).forEach(x => chosen.add(x.clave));
      paint();
    }));
    list.addEventListener("change", event => {
      const all = event.target.matches("[data-week-all]");
      const keys = all ? Array.from(event.target.closest(".br-week").querySelectorAll(".br-item input"), b => b.value) : [event.target.value];
      keys.forEach(k => event.target.checked ? chosen.add(k) : chosen.delete(k));
      paint();
    });
    list.querySelectorAll(".br-open").forEach(b => b.addEventListener("click", () => {
      const open = b.getAttribute("aria-expanded") !== "true";
      b.setAttribute("aria-expanded", String(open));
      b.closest(".br-week").querySelector(".br-items").hidden = !open;
    }));
    $("[data-bring-close]").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
    $("[data-bring-next]").addEventListener("click", () => {
      const picked = lista.filter(x => chosen.has(x.clave)), ahead = picked.filter(x => x.fecha >= hoy);
      if (!ahead.length) {
        const e = $("[data-bring-error]");
        e.textContent = "Elige al menos un entrenamiento desde hoy en adelante.";
        e.hidden = false;
        return;
      }
      const race = [...ahead].reverse().find(x => x.carrera);
      dialog.close();
      document.querySelector("[data-race-dialog]")?.bring?.({keys: picked.map(x => x.clave), days: ahead.map(x => (day(x.fecha).getDay() + 6) % 7),
        weeks: new Set(ahead.map(x => monday(x.fecha))).size, longest: Math.max(...picked.map(x => x.km)), last: ahead[ahead.length - 1].fecha,
        race: race ? {...race.carrera, fecha: race.fecha} : null, again: elegidos.length > 0});
    });
    dialog.start = () => {
      paint();
      dialog.showModal();
      const here = list.querySelectorAll(".br-week")[weeks.findIndex(x => x.w >= now)];
      if (here) list.scrollTop = here.offsetTop - list.offsetTop;
    };
  }

  function form(dialog, ask) {
    const f = dialog.querySelector("form"), {datos: data, meta, semanas: modeWeeks = {}} = JSON.parse(f.dataset.raceForm);
    const $ = s => dialog.querySelector(s), $$ = s => Array.from(dialog.querySelectorAll(s));
    const state = {step: 1, km: null, other: false, days: new Set(data ? data.dias : [1, 3, 6]), long: data ? data.largo : 6, mode: "carrera", weeks: 8};
    const raceLike = () => state.mode === "carrera" || state.mode === "rapido";
    // sin carrera, la fecha sale de las semanas que elegiste: así el resto del formulario funciona igual
    function paintMode() {
      $$("[data-mode]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mode === state.mode)));
      const own = state.mode === "carrera", list = modeWeeks[state.mode] || [];
      $$("[data-race-only]").forEach(x => { x.hidden = !own; });
      $("[data-race-weeks]").hidden = own;
      $$("[data-km]").forEach(b => { b.hidden = !own && (state.mode === "volver" || ![5, 10].includes(Number(b.dataset.km))); });
      $("[data-race-km]").closest("fieldset").hidden = state.mode === "volver";
      if (state.mode === "volver") state.km = 5;
      if (!own && ![5, 10].includes(state.km)) { state.km = 10; state.other = false; }
      if (!own) {
        if (!list.includes(state.weeks)) state.weeks = list[Math.min(1, list.length - 1)] || 8;
        $("[data-race-weeks-list]").innerHTML = list.map(w => `<button type="button" data-weeks="${w}" aria-pressed="${w === state.weeks}">${w} semanas</button>`).join("");
        $$("[data-weeks]").forEach(b => b.addEventListener("click", () => { state.weeks = Number(b.dataset.weeks); paintMode(); }));
        const end = new Date(Date.parse(`${data.hoy}T12:00:00`) + state.weeks * 7 * DAY);
        f.fecha.value = end.toISOString().slice(0, 10);
      }
      paintKm();
    }
    const error = text => { const e = $("[data-race-error]"); e.textContent = text || ""; e.hidden = !text; };
    const press = (buttons, test) => buttons.forEach(b => b.setAttribute("aria-pressed", String(test(b))));
    const typed = value => Number(String(value).trim().replace(",", "."));

    const past = () => f.fecha.value && weeks() <= 0;
    function paintDate() {  // lo que elegiste, en palabras: así no hay duda de qué fecha es
      const box = $("[data-race-when]"), day = f.fecha.value;
      emptyDate(f.fecha);
      $$("[data-known]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.known === day)));
      box.classList.toggle("bad", Boolean(past()));
      if (!day) { box.textContent = "Toca el recuadro y elige el día en que vas a correr."; return; }
      const left = Math.round(weeks() * 7);
      const text = new Date(`${day}T12:00:00`).toLocaleDateString("es", {weekday: "long", day: "numeric", month: "long", year: "numeric"});
      box.textContent = past() ? "Esa fecha ya pasó. Para anotar una carrera que ya corriste, usa «Carreras»."
        : `${text[0].toUpperCase()}${text.slice(1)}: ${left === 1 ? "falta 1 día" : `faltan ${left} días`}.${state.from ? "" : ` Tu plan parte ${data?.parte || "hoy"}.`}`;
    }
    function paintKm() {
      press($$("[data-km]"), b => b.dataset.km ? !state.other && Number(b.dataset.km) === state.km : state.other);
      $("[data-race-other]").hidden = !state.other;
    }
    function paintDays() {
      press($$("[data-day]"), b => state.days.has(Number(b.dataset.day)));
      const days = [...state.days].sort();
      if (!state.days.has(state.long)) state.long = days[days.length - 1] ?? 6;
      $("[data-race-long]").innerHTML = days.map(d =>
        `<button type="button" data-long="${d}" aria-pressed="${d === state.long}">${LONG[d][0].toUpperCase()}${LONG[d].slice(1)}</button>`).join("");
      $$("[data-long]").forEach(b => b.addEventListener("click", () => { state.long = Number(b.dataset.long); paintDays(); }));
    }
    const weeks = () => (Date.parse(`${f.fecha.value}T12:00:00`) - Date.parse(`${data.hoy}T12:00:00`)) / DAY / 7;
    const look = () => {
      const o = outlook(data, state.km, weeks(), Math.min(Math.max(state.days.size, 2), 6));
      return state.from ? {...o, longest: Math.max(state.from.longest, 0)} : o;  // con un plan traído manda su propia salida larga
    };
    const time = () => {
      const [h, m, s] = [f.h, f.m, f.s].map(x => Number(x.value.replace(/\D/g, "") || 0));
      return h * 3600 + m * 60 + s;
    };
    const fill = seconds => {
      f.h.value = Math.floor(seconds / 3600) || "";
      f.m.value = String(Math.floor(seconds % 3600 / 60)).padStart(2, "0");
      f.s.value = String(Math.round(seconds % 60)).padStart(2, "0");
    };

    function opinion() {  // qué tan razonable es, al momento
      if (!raceLike()) {  // mantenerte o volver: sin tiempo meta, un solo botón
        $("[data-race-now]").innerHTML = state.mode === "volver"
          ? `Partes con trote y caminata y subes de a poco, todo suave, durante <b>${state.weeks} semanas</b>.`
          : `Los mismos kilómetros cada semana, con una más suave cada cuatro, durante <b>${state.weeks} semanas</b>.`;
        $("[data-race-verdict]").innerHTML = "";
        $(".rc-time")?.closest("fieldset")?.setAttribute("hidden", "");
        const b = document.createElement("button"), span = document.createElement("span");
        b.type = "button"; b.className = "cta"; span.className = "label"; span.textContent = "Armar mi plan"; b.append(span);
        b.addEventListener("click", () => make(b, null));
        $("[data-race-go]").replaceChildren(b);
        return;
      }
      $(".rc-time")?.closest("fieldset")?.removeAttribute("hidden");
      const o = look(), best = nice(o.likely, state.km), target = time(), w = weeks(), box = $("[data-race-verdict]"), go = $("[data-race-go]");
      const left = w < 2 ? `${Math.round(w * 7)} días` : `${Math.floor(w)} semanas`;
      $("[data-race-now]").innerHTML = `Hoy la correrías en cerca de <b>${clock(Math.round(o.now / 30) * 30)}</b>. Con ${left} de plan, lo razonable es llegar a ` +
        `<b>${clock(best)}</b>.${data.seguro ? "" : " Es una estimación con pocas salidas: se irá afinando a medida que corras."}`;
      const word = target ? verdict(target, o) : "";
      const more = (1 - target / o.now) * 100, usual = [(1 - o.likely / o.now) * 100, (1 - o.best / o.now) * 100];
      const said = {
        facil: ["Hoy ya la correrías más rápido", "Puedes apuntar más alto, o elegir esta para ir con calma."],
        alcance: ["Está a tu alcance", "Siguiendo el plan con constancia, llegas."],
        ambiciosa: ["Ambiciosa, pero posible", "Necesitas que casi todo salga bien: constancia, buen sueño y ninguna lesión."],
        irreal: ["Con el tiempo que queda, no es realista", `Tendrías que mejorar un ${number(more, 0)}% en ${left}, y con un buen plan lo normal es entre ${number(usual[0], 0)} y ` +
          `${number(usual[1], 0)}%. Apurar los ritmos y los kilómetros te arriesga a una lesión: te propongo ${clock(best)}.`],
      }[word];
      let text = said ? `<div class="rc-v rc-v-${word}"><b>${said[0]}</b><p>${said[1]}</p></div>` : "";
      const short = o.longest < o.need * 0.9;  // carrera.NEAR_NEED
      if (short) {
        const ready = data.semanas.find(x => { const y = outlook(data, state.km, x, state.days.size); return y.longest >= y.need * 0.9; });
        if (state.from) text += `<div class="rc-v rc-v-ambiciosa"><b>Ese plan se queda corto de distancia</b><p>Su salida más larga es de ${number(o.longest, 0)} km, y conviene ` +
          `haber pasado de los ${number(o.need, 0)}.</p></div>`;
        else text += `<div class="rc-v rc-v-ambiciosa"><b>Para esta distancia falta tiempo</b><p>Subiendo sin arriesgarte, tu salida más larga llegaría a ${number(o.longest, 0)} km, y ` +
          `conviene haber pasado de los ${number(o.need, 0)}. ${ready ? `Con unas ${ready} semanas llegarías bien preparado. ` : ""}Puedes hacerla igual, caminando algunos tramos.</p></div>`;
      }
      box.innerHTML = text;
      const buttons = [], calm = short && !target, go_ = state.from ? "Seguir este plan" : "Armar mi plan";  // sin llegar a la distancia, primero está terminarla bien
      if (calm) buttons.push([`${go_} para llegar bien`, null, true]);
      const own = target && word !== "facil" && target !== best;
      if (!target || word === "irreal" || word === "facil" || target === best) buttons.push([calm ? `Apuntar a ${clock(best)}` : `${go_} para ${clock(best)}`, best, !calm]);
      else buttons.push([`${go_} para ${clock(target)}`, target, true]);
      if (word === "irreal") buttons.push([`Seguir con mi meta de ${clock(target)}`, target, false]);
      else if (word === "facil") buttons.push([`Usar ${clock(target)}`, target, false]);
      else if (own) buttons.push([`Usar ${clock(best)}, lo razonable`, best, false]);
      if (!calm) buttons.push(["Solo quiero llegar bien, sin tiempo", null, false]);
      go.replaceChildren(...buttons.map(([label, seconds, main]) => {
        const b = document.createElement("button"), span = document.createElement("span");
        b.type = "button";
        b.className = main ? "cta" : "pill";
        span.className = "label";
        span.textContent = label;
        b.append(span);
        b.addEventListener("click", () => make(b, seconds));
        return b;
      }));
    }

    async function make(button, seconds) {
      error("");
      const result = await ask(button, {hacer: state.from ? "traer" : "crear", ...(state.from ? {entrenos: state.from.keys} : {}), fecha: f.fecha.value, nombre: f.nombre.value, km: state.km, tiempo: seconds,
        dias: [...state.days].sort(), largo: state.long, modo: state.mode,
        ...(state.mode === "carrera" && f.prep_fecha?.value ? {preparacion: {fecha: f.prep_fecha.value, km: typed(f.prep_km.value)}} : {})},
        state.from ? "Trayendo tus entrenamientos…" : "Armando tu plan…", true);
      if (!result) return;
      if (result.ok) dialog.close();
      else error(result.message || "No se pudo. Vuelve a intentar.");
    }

    function check() {
      if (state.step === 1) {
        if (state.other) state.km = typed(f.km.value);
        if (state.mode === "carrera" && f.prep_fecha?.value && !(typed(f.prep_km.value) >= 3)) return "Escribe cuántos km tiene tu carrera de preparación.";
        if (!f.fecha.value) return "Falta elegir qué día es la carrera.";
        if (weeks() <= 0) return "Esa fecha ya pasó: elige el día en que vas a correr.";
        if (weeks() > 52) return "Esa carrera está a más de un año: arma el plan cuando falte menos.";
        if (!(state.km >= 3 && state.km <= 50)) return state.other ? "Escribe una distancia entre 3 y 50 km." : "Elige la distancia.";
      }
      if (state.step === 2 && (state.days.size < 2 || state.days.size > 6)) return "Elige entre 2 y 6 días: al menos uno tiene que ser de descanso.";
      return "";
    }
    function show(step) {
      state.step = step;
      $$("[data-race-step]").forEach(x => { x.hidden = Number(x.dataset.raceStep) !== step; });
      $("[data-race-n]").textContent = `Paso ${state.from && step === 1 ? 2 : step} de 3`;
      $("[data-race-back]").hidden = step === 1 && !state.from;
      $("[data-race-next]").hidden = step === 3;
      $("[data-race-go]").hidden = step !== 3;
      error("");
      if (step === 2) paintDays();
      if (step === 3) opinion();
      dialog.scrollTop = 0;
    }
    f.fecha.addEventListener("input", () => { error(""); paintDate(); });
    f.fecha.addEventListener("change", paintDate);
    $$("[data-known]").forEach(b => b.addEventListener("click", () => {
      f.fecha.value = b.dataset.known;
      f.nombre.value = b.dataset.knownName;
      error("");
      paintDate();
    }));
    $$("[data-mode]").forEach(b => b.addEventListener("click", () => { state.mode = b.dataset.mode; if (state.mode === "carrera") f.fecha.value = ""; error(""); paintMode(); paintDate(); }));
    $$("[data-km]").forEach(b => b.addEventListener("click", () => {
      state.other = !b.dataset.km;
      state.km = state.other ? typed(f.km.value) || null : Number(b.dataset.km);
      paintKm();
      if (state.other) f.km.focus();
    }));
    $$("[data-day]").forEach(b => b.addEventListener("click", () => {
      const d = Number(b.dataset.day);
      if (state.days.has(d)) state.days.delete(d); else state.days.add(d);
      error("");
      paintDays();
    }));
    [f.h, f.m, f.s].forEach(x => x.addEventListener("input", opinion));
    const next = () => { const problem = check(); if (problem) error(problem); else show(state.from ? 3 : state.step + 1); };
    $("[data-race-next]").addEventListener("click", next);
    f.addEventListener("submit", event => { event.preventDefault(); if (state.step < 3) next(); });
    $("[data-race-back]").addEventListener("click", () => {
      if (state.from && state.step === 1) { dialog.close(); document.querySelector("[data-bring-dialog]")?.start?.(); }
      else show(state.from ? 1 : state.step - 1);
    });
    $("[data-race-close]").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });

    dialog.bring = from => {  // con los entrenamientos que elegiste: la carrera se adivina de ellos y se puede corregir
      dialog.start(from.race?.fecha || "", from.race?.nombre || "", from);
    };
    dialog.start = (day, name, from = null) => {
      state.from = from;
      if (!data) {  // sin ninguna salida a correr no hay con qué armar nada: se explica y listo
        $$("[data-race-step]").forEach(x => { x.hidden = true; });
        ["[data-race-next]", "[data-race-back]", "[data-race-go]", "[data-race-modes]"].forEach(s => { $(s).hidden = true; });
        $("[data-race-n]").textContent = "";
        error("Todavía no hay ninguna salida a correr en tus datos. Sal a trotar 20 minutos con el reloj, actualiza Pulsar y arma el plan.");
        dialog.showModal();
        return;
      }
      state.mode = from ? "carrera" : meta?.modo || "carrera";  // un plan traído de Garmin es siempre para una carrera
      $("[data-race-modes]").hidden = Boolean(from);  // un plan traído de Garmin es siempre para una carrera
      if (meta) {
        f.fecha.value = meta.fecha;
        if (meta.preparacion && f.prep_fecha) { f.prep_fecha.value = meta.preparacion.fecha; f.prep_km.value = number(meta.preparacion.km); }
        f.nombre.value = meta.nombre;
        state.days = new Set(meta.dias);
        state.long = meta.largo;
        state.km = meta.km;
        state.other = !$$("[data-km]").some(b => Number(b.dataset.km) === meta.km);
        if (state.other) f.km.value = number(meta.km);
        if (meta.tiempo) fill(meta.tiempo);
      } else {
        const only = $$("[data-known]");
        if (!day && only.length === 1) [day, name] = [only[0].dataset.known, only[0].dataset.knownName];
        if (day) f.fecha.value = day;
        if (name) f.nombre.value = name;
      }
      if (from) {
        const count = {};
        from.days.forEach(d => { count[d] = (count[d] || 0) + 1; });
        state.days = new Set(Object.keys(count).map(Number).filter(d => count[d] >= from.weeks * 0.4).slice(0, 6));
        for (const d of [6, 1]) if (state.days.size < 2) state.days.add(d);
        if (from.race && !from.again) {
          f.fecha.value = from.race.fecha;
          f.nombre.value = $$("[data-known]").find(b => b.dataset.known === from.race.fecha)?.dataset.knownName || from.race.nombre;
          state.km = from.race.km;
          state.other = !$$("[data-km]").some(b => Number(b.dataset.km) === state.km);
          if (state.other) f.km.value = number(state.km);
          if (from.race.tiempo) fill(from.race.tiempo);
        } else if (!f.fecha.value) f.fecha.value = from.last;
      }
      paintDate();
      paintKm();
      paintMode();
      show(1);
      dialog.showModal();
    };
  }

  for (const type of ["input", "change"]) document.addEventListener(type, event => { if (event.target.matches?.(".date-pick input")) emptyDate(event.target); });
  document.addEventListener("reset", event => setTimeout(() => event.target.querySelectorAll?.(".date-pick input").forEach(emptyDate)));

  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-race-see]");
    if (!b) return;
    b.closest("dialog")?.close();
    document.querySelector("[data-tab-to=correr]")?.click();
    document.querySelector("#plan-carrera")?.scrollIntoView({block: "start"});
  });

  // Se puede abrir desde la tarjeta del plan, desde Hoy o desde «Carreras».
  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-race-open]");
    if (!b) return;
    const dialog = document.querySelector("[data-race-dialog]");
    b.closest("dialog")?.close();
    if (dialog?.start) dialog.start(b.dataset.raceDate || "", b.dataset.raceName || "");
  });
  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-bring-open]");
    if (!b) return;
    b.closest("dialog")?.close();
    document.querySelector("[data-bring-dialog]")?.start?.();
  });

  return {mount, outlook, nice, verdict};
})();

// Escrito por Matías Hernán
// Lo que viene (futuro.py): «¿Y si paro unos días?», con los días que quieras, y «El día de la carrera», con el tiempo y los geles que elijas.
// Va pegado a graficos.js (dashboard.CHARTS_JS) y sirve igual en el PC y en el iPhone. No guarda nada en el servidor: todo se calcula aquí.
window.PulsarFuturo = (() => {
  "use strict";

  const MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
  const KEY = "pulsar-dia-carrera", DAY = 86400000;
  const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
  const two = n => String(n).padStart(2, "0");
  const clock = seconds => {
    const t = Math.round(seconds), h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60);
    return h ? `${h}:${two(m)}:${two(t % 60)}` : `${m}:${two(t % 60)}`;
  };
  const number = (v, d = 1) => v.toFixed(d).replace(/\.0$/, "").replace(".", ",");
  const lasts = minutes => minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${two(minutes % 60)}` : ""}`;

  // ------------------------------------------------------------------ ¿y si paro?

  const after = (ctl, daily, days, tau) => daily + (ctl - daily) * Math.pow(1 - 1 / tau, days);  // futuro.after

  // Los tres finales pueden quedar muy juntos: se separan para que ninguno tape a otro.
  function spread(ys, gap, low, high) {
    const order = ys.map((y, i) => [y, i]).sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < order.length; i++) order[i][0] = Math.max(order[i][0], order[i - 1][0] + gap);
    const over = order[order.length - 1][0] - high;
    if (over > 0) {
      order[order.length - 1][0] = high;
      for (let i = order.length - 2; i >= 0; i--) order[i][0] = Math.min(order[i][0], order[i + 1][0] - gap);
    }
    const out = [];
    order.forEach(([y, i]) => { out[i] = Math.max(y, low); });
    return out;
  }

  const WAYS = [["igual", "Sigues igual", 1], ["mitad", "La mitad", .5], ["paras", "Paras", 0]];

  function mountStop(box) {
    const d = JSON.parse(box.dataset.fuStop), $ = s => box.querySelector(s);
    const field = $("[data-fu-n]"), slide = $("[data-fu-slide]"), most = Number(field.max);
    const now = d.antes[d.antes.length - 1];

    const draw = days => {
      const back = clamp(days * 3, 14, d.antes.length - 1), past = d.antes.slice(-back - 1), span = back + days;
      const lines = WAYS.map(([, , share]) => Array.from({length: days + 1}, (_, i) => after(now, d.carga * share, i, d.tau)));
      const all = [...past, ...lines.flat()], high = Math.max(...all), low = Math.min(...all), room = Math.max(high - low, 6);
      const x = i => (i / span * 100).toFixed(2), y = v => 8 + (high - v) / room * 84;
      const join = points => points.map(([a, b]) => `${a},${b.toFixed(1)}`).join(" ");
      const seen = past.map((v, i) => [x(i), y(v)]), here = x(back), ends = lines.map(v => v[days]);
      const at = spread(ends.map(y), 10, 4, 96);
      $("[data-fu-plot]").innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polygon class="fu-area" points="${join(seen)} ${here},100 0,100"/>`
        + `<polyline class="fu-past" points="${join(seen)}"/><line class="fu-now" x1="${here}" x2="${here}" y1="0" y2="100"/>`
        + lines.map((v, n) => `<polyline class="fu-${WAYS[n][0]}" points="${join(v.map((c, i) => [x(back + i), y(c)]))}"/>`).join("") + "</svg>"
        + `<i class="fu-dot" style="left:${here}%;top:${y(now).toFixed(1)}%"></i>`
        + ends.map((v, n) => `<i class="fu-dot fu-${WAYS[n][0]}" style="left:100%;top:${y(v).toFixed(1)}%"></i><u style="top:${at[n].toFixed(1)}%">${Math.round(v)}</u>`).join("")
        + (here > 34 ? `<small style="left:0">${back === d.antes.length - 1 ? "hace 6 semanas" : `hace ${back} días`}</small>` : "") + `<small class="fu-mid" style="left:${here}%">hoy</small>`;
      $("[data-fu-ends]").innerHTML = WAYS.map(([key, word], n) => `<div class="fu-${key}"><dt>${word}</dt><dd>${Math.round(ends[n])}</dd></div>`).join("");
      const until = new Date(Date.parse(d.hoy) + days * DAY), said = d.dice.find(s => days <= s.hasta) || d.dice[d.dice.length - 1];
      $("[data-fu-back]").textContent = `Vuelves el ${until.getUTCDate()} de ${MONTHS[until.getUTCMonth()]}${days > 180 ? ` de ${until.getUTCFullYear()}` : ""}`;
      const missed = d.salidas.filter(k => k < days).length;
      $("[data-fu-said]").innerHTML = `<b>${said.t}</b>${said.x}${missed ? ` En esos días tienes ${missed} ${missed === 1 ? "salida" : "salidas"} de tu plan.` : ""}`;
      $("[data-fu-word]").textContent = days === 1 ? "día" : "días";
      box.querySelector("[data-fu-step='-1']").disabled = days <= 1;
      box.querySelector("[data-fu-step='1']").disabled = days >= most;
      slide.style.setProperty("--at", `${(clamp(days, 1, slide.max) - 1) / (slide.max - 1) * 100}%`);
    };
    let days = Number(field.value);
    const set = (value, from) => {
      days = clamp(Math.round(value), 1, most);
      if (from !== field) field.value = days;
      if (from !== slide) slide.value = days;
      draw(days);
    };
    field.addEventListener("input", () => { if (field.value && Number.isFinite(field.valueAsNumber)) set(field.valueAsNumber, field); });
    field.addEventListener("change", () => set(field.valueAsNumber || days));
    field.addEventListener("focus", () => field.select());
    field.addEventListener("keydown", e => { if (e.key === "Enter") field.blur(); });
    slide.addEventListener("input", () => set(slide.valueAsNumber, slide));
    box.querySelectorAll("[data-fu-step]").forEach(b => b.addEventListener("click", () => set(days + Number(b.dataset.fuStep))));
    set(days);
  }

  // ------------------------------------------------------------------ el día de la carrera

  // El tiempo repartido en tres: parte con calma, lo parejo y lo que quede. En maratón el final no es más rápido.
  function pacing(km, total) {
    const first = Math.max(Math.round(km * .14), 1), last = Math.max(Math.round(km * .71), first + 1), end = km > 30 ? 1 : .992;
    const slow = total / km * 1.025, even = (total - first * slow) / (last - first + (km - last) * end);
    return [{from: 0, to: first, pace: slow, word: "Con calma"}, {from: first, to: last, pace: even, word: "Tu ritmo"},
      {from: last, to: km, pace: even * end, word: km > 30 ? "Aguanta" : "Lo que quede"}];
  }
  const passing = (parts, km) => parts.reduce((t, p) => t + clamp(km - p.from, 0, p.to - p.from) * p.pace, 0);
  function reached(parts, seconds) {  // en qué kilómetro vas a esa altura
    let left = seconds;
    for (const p of parts) {
      const takes = (p.to - p.from) * p.pace;
      if (left <= takes) return p.from + left / p.pace;
      left -= takes;
    }
    return parts[parts.length - 1].to;
  }
  function gels(parts, total, every, gel) {
    const out = [];
    if (total < gel.desde) return out;
    for (let m = every; m * 60 <= total - gel.ultimo * 60; m += every) out.push({minute: m, km: reached(parts, m * 60)});
    return out;
  }
  function marks(km, close = false) {  // ``close``: en la imagen cabe uno cada 5 también en maratón
    const gap = km <= 6 ? 1 : km <= 12 ? 2 : km <= 30 || close ? 5 : 10, out = [];
    for (let k = gap; k < km - .5; k += gap) out.push(k);
    return out;
  }

  // El camino: tres rectas y dos curvas, de la salida a la meta. ``share``: de 0 a 1.
  const R = 42, X0 = 26, X1 = 266, X2 = 54, X3 = 294, TOP = 46, ARC = Math.PI * R;
  const LEGS = [X1 - X0, ARC, X1 - X2, ARC, X3 - X2], LONG = LEGS.reduce((a, b) => a + b);
  function spot(share) {
    let s = clamp(share, 0, 1) * LONG;
    if (s <= LEGS[0]) return {x: X0 + s, y: TOP, side: "abajo"};
    s -= LEGS[0];
    if (s <= ARC) return {x: X1 + R * Math.sin(s / R), y: TOP + R - R * Math.cos(s / R), side: "izquierda"};
    s -= ARC;
    if (s <= LEGS[2]) return {x: X1 - s, y: TOP + 2 * R, side: "abajo"};
    s -= LEGS[2];
    if (s <= ARC) return {x: X2 - R * Math.sin(s / R), y: TOP + 3 * R - R * Math.cos(s / R), side: "derecha"};
    return {x: X2 + s - ARC, y: TOP + 4 * R, side: "abajo"};
  }
  function trace(a, b) {
    const n = Math.max(Math.ceil((b - a) * LONG / 5), 1);
    return "M" + Array.from({length: n + 1}, (_, i) => { const p = spot(a + (b - a) * i / n); return `${p.x.toFixed(1)},${p.y.toFixed(1)}`; }).join("L");
  }
  // Un sobre de gel: cierre dentado arriba, cuerpo y su número.
  const packet = (n, id = "") => `<svg class="fd-gel" viewBox="0 0 40 58" aria-hidden="true"><path class="fd-gel-top" d="M5 3l3 2.4L11 3l3 2.4L17 3l3 2.4L23 3l3 2.4L29 3l3 2.4L35 3v9H5z"/>`
    + `<path class="fd-gel-body" d="M5 12h30l1.6 12c.7 5 .7 12 0 17L35 52a3.5 3.5 0 0 1-3.5 3H8.500A3.5 3.5 0 0 1 5 52L3.4 41c-.7-5-.7-12 0-17z"/>`
    + `<path class="fd-gel-shine" d="M9.5 16h4l-1.2 9c-.5 4-.5 10 0 14l1 9h-4l-1-8.500c-.5-4-.5-10 0-14z"/><text x="21" y="40" text-anchor="middle">${n}</text></svg>`;

  function road(km, parts, list) {
    const at = k => spot(k / km), box = TOP + 4 * R + 46;
    const line = parts.map((p, n) => `<path class="fd-part fd-p${n + 1}" d="${trace(p.from / km, p.to / km)}"/>`).join("");
    const stops = marks(km).map(k => {
      const p = at(k), near = list.some(g => Math.abs(g.km - k) / km * LONG < 20);
      // en una curva el nombre va por dentro, sin tocar las rectas de arriba y de abajo ni un gel que esté en ellas
      const above = p.side === "izquierda" ? TOP : TOP + 2 * R, inside = clamp(p.y - 1, above + 27, above + 50);
      const [x, y, anchor] = p.side === "abajo" ? [p.x, p.y + 27, "middle"] : p.side === "derecha" ? [p.x + 19, inside, "start"] : [p.x - 19, inside, "end"];
      return (near ? "" : `<circle class="fd-stop" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4.5"/>`)
        + `<text class="fd-km" x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="${anchor}">${k} km</text><text class="fd-at" x="${x.toFixed(1)}" y="${(y + 14).toFixed(1)}" text-anchor="${anchor}">${clock(passing(parts, k))}</text>`;
    }).join("");
    const pins = list.map((g, n) => {
      const p = at(g.km);
      return `<g class="fd-pin" transform="translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})"><circle r="13.5"/><path d="M-5-8.500h10v3h-10zM-5-4.500H5L6 0c.3 2.5.3 4 0 5.500L5.2 9H-5.200L-6 5.500C-6.3 4-6.3 2.5-6 0z"/><text y="5.5" text-anchor="middle">${n + 1}</text></g>`;
    }).join("");
    const said = `El camino de tu carrera: ${parts.map(p => `del kilómetro ${number(p.from, 0)} al ${number(p.to, p.to % 1 ? 1 : 0)} a ${clock(p.pace)} por kilómetro`).join("; ")}`;
    return `<svg viewBox="0 0 320 ${box}" role="img" aria-label="${said}"><path class="fd-edge" d="${trace(0, 1)}"/>${line}<circle class="fd-end" cx="${X3}" cy="${TOP + 4 * R}" r="8"/><path class="fd-lane" d="${trace(0, 1)}"/>`
      + `<circle class="fd-start" cx="${X0}" cy="${TOP}" r="7"/><text class="fd-km" x="${X0 - 9}" y="${TOP - 19}">Salida</text>`
      + `<g class="fd-flag" transform="translate(${X3 - 2} ${TOP + 4 * R - 12})"><path d="M0 0v-26"/><path class="fd-cloth" d="M1-26h19v13H1z"/><path class="fd-check" d="M1-26h4.75v3.25H1zM10.5-26h4.75v3.25H10.500zM5.750-22.750h4.75v3.25H5.750zM15.250-22.750H20v3.25h-4.75zM1-19.500h4.75v3.25H1zM10.5-19.500h4.75v3.25H10.500zM5.750-16.250h4.75V-13H5.750zM15.250-16.250H20V-13h-4.75z"/></g>`
      + `${stops}${pins}</svg>`;
  }

  // La imagen para llevar: el mismo plan, de arriba hacia abajo, con letras que se leen corriendo.
  function picture(d, total, parts, list) {
    const W = 1080, H = 1920, HEAD = 440, canvas = Object.assign(document.createElement("canvas"), {width: W, height: H}), c = canvas.getContext("2d");
    const COLORS = ["#7db8ff", "#338ced", "#e76624"], INK = "#f4f4f5", SOFT = "#a6a7ad", GEL = "#f59e0b";
    const text = (said, x, y, size, {weight = 600, fill = INK, align = "left", wide = 0} = {}) => {
      c.textAlign = align;
      c.fillStyle = fill;
      do { c.font = `${weight} ${size}px -apple-system, "SF Pro Display", "Segoe UI", system-ui, sans-serif`; } while (wide && c.measureText(said).width > wide && (size -= 2) > 20);
      c.fillText(said, x, y);
    };
    c.fillStyle = "#0b0b0c";
    c.fillRect(0, 0, W, H);
    const shade = c.createLinearGradient(0, 0, W, HEAD);
    shade.addColorStop(0, "#2563eb");
    shade.addColorStop(1, "#4338ca");
    c.fillStyle = shade;
    c.fillRect(0, 0, W, HEAD);
    text(d.nombre, 72, 120, 50, {weight: 700, wide: 700});
    text("Pulsar", W - 72, 118, 36, {fill: "#ffffffb8", align: "right"});
    text(clock(total), 66, 300, 180, {weight: 800});
    text(`${number(d.km, d.km % 1 ? 1 : 0)} km · ${clock(total / d.km)} por km en promedio`, 72, 372, 42, {fill: "#ffffffd9", wide: W - 144});
    const rows = [{km: 0, title: "Salida", time: ""}, ...marks(d.km, true).map(k => ({km: k, title: `${k} km`, time: clock(passing(parts, k))})),
      ...list.map((g, n) => ({km: g.km, title: `Gel ${n + 1}`, time: lasts(g.minute), gel: true})), {km: d.km, title: "Meta", time: clock(total), end: true}].sort((a, b) => a.km - b.km);
    const from = HEAD + 100, step = Math.min((H - from - 90) / (rows.length - 1), 160), X = 390, size = Math.min(step * .42, 56);
    const y = km => {
      const i = clamp(rows.findIndex(r => r.km >= km), 1, rows.length - 1), a = rows[i - 1], b = rows[i];
      return from + step * (i - 1 + (km - a.km) / (b.km - a.km || 1));
    };
    c.lineCap = "round";
    c.lineWidth = 40;
    parts.forEach((p, n) => {
      c.strokeStyle = COLORS[n];
      c.beginPath(); c.moveTo(X, y(p.from) + (n ? 26 : 0)); c.lineTo(X, y(p.to) - (n < 2 ? 26 : 0)); c.stroke();
      const middle = (y(p.from) + y(p.to)) / 2;
      text(clock(p.pace), X - 60, middle + 8, 68, {weight: 800, align: "right"});
      text(p.word, X - 60, middle + 52, 34, {fill: SOFT, align: "right", wide: 270});
    });
    rows.forEach(r => {
      const at = y(r.km);
      c.fillStyle = r.gel ? GEL : "#fff";
      c.beginPath(); c.arc(X, at, r.gel ? 27 : 13, 0, 7); c.fill();
      if (r.gel) text(r.title.split(" ")[1], X, at + 13, 36, {weight: 800, fill: "#111", align: "center"});
      text(r.title, X + 62, at + size * .35, size, {weight: r.end || r.gel ? 800 : 650, fill: r.gel ? GEL : INK});
      text(r.time, W - 72, at + size * .35, size, {weight: 750, fill: r.gel ? GEL : INK, align: "right"});
    });
    return new Promise(done => canvas.toBlob(done, "image/png"));
  }

  async function share(blob, name) {
    const file = new File([blob], name, {type: "image/png"});
    if (navigator.canShare?.({files: [file]})) {
      try { await navigator.share({files: [file]}); return; } catch (e) { if (e?.name === "AbortError") return; }
    }
    const url = URL.createObjectURL(file), link = Object.assign(document.createElement("a"), {href: url, download: name});
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }

  function mountDay(card) {
    const d = JSON.parse(card.dataset.fd), $ = s => card.querySelector(s), id = `${d.fecha} ${d.km}`;
    let kept = {};
    try { kept = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { /* sin memoria: lo de siempre */ }
    if (kept.id !== id) kept = {id};
    const keep = change => { kept = {...kept, ...change}; try { localStorage.setItem(KEY, JSON.stringify(kept)); } catch (e) { /* nada */ } };
    const [slowest, fastest] = [d.hoy * 1.6, d.razonable * .7];
    let total = d.opciones.find(([word]) => word === kept.word)?.[1] || clamp(Number(kept.time) || d.parte, fastest, slowest);
    let chosen = Number(kept.every) || 0, every;  // el que elegiste; si no, el que va con lo que vas a tardar
    const usual = () => clamp(chosen || (total >= d.gel.largo ? d.gel.seguido : d.gel.cada), ...d.gel.entre);

    const draw = () => {
      every = usual();
      const parts = pacing(d.km, total), list = gels(parts, total, every, d.gel), grams = Math.round(d.gel.gramos * 60 / every);
      $("[data-fd-goal]").textContent = clock(total);
      $("[data-fd-pace]").textContent = `${clock(total / d.km)} por km en promedio`;
      card.querySelectorAll("[data-fd-pick]").forEach(b => b.setAttribute("aria-pressed", String(Number(b.dataset.fdPick) === total)));
      $("[data-fd-road]").innerHTML = road(d.km, parts, list);
      $("[data-fd-paces]").innerHTML = parts.map((p, n) => `<div class="fd-p${n + 1}"><small>Km ${p.from + 1}${p.to - p.from > 1 ? ` a ${Math.floor(p.to)}` : ""}</small><b>${clock(p.pace)}</b><span>${p.word}</span></div>`).join("");
      $("[data-fd-word]").textContent = total < d.razonable * .995 ? `Es exigente para el tiempo que queda: lo razonable es ${clock(d.razonable)}. Parte con calma de verdad.`
        : total > d.hoy ? "Es más lento de lo que ya harías hoy: vas con margen." : "Está a tu alcance si sigues el plan.";
      $("[data-fd-gels]").innerHTML = list.length
        ? `<div class="fd-gels-head"><h4>Tus geles</h4><div class="fd-every"><button type="button" data-fd-every="-5" aria-label="Más seguido"${every <= d.gel.entre[0] ? " disabled" : ""}>−</button><span>cada ${every} min</span>`
          + `<button type="button" data-fd-every="5" aria-label="Más espaciados"${every >= d.gel.entre[1] ? " disabled" : ""}>+</button></div></div>`
          + `<ol class="fd-list${list.length > 4 ? " is-many" : ""}">${list.map((g, n) => `<li>${packet(n + 1)}<b>${lasts(g.minute)}</b><small>km ${number(g.km)}</small></li>`).join("")}</ol>`
          + `<p class="fine">Son unos ${grams} g de carbohidratos por hora, si cada gel trae ${d.gel.gramos}. ${grams <= 60 ? "Tómalos con agua." : total < d.gel.largo ? "Es más de lo recomendado, que son 60: te puede caer mal." : "Sobre 60 busca geles con glucosa y fructosa: con una sola no se absorbe más."} ${d.practica}</p>`
        : `<h4>Sin geles</h4><p class="fine">Tu carrera dura menos de ${d.gel.desde / 60} minutos: con lo que comas antes te alcanza.</p>`;
    };
    card.addEventListener("click", async event => {
      const b = event.target.closest("button");
      if (!b) return;
      if (b.dataset.fdStep) {
        total = clamp((b.dataset.fdStep > 0 ? Math.floor(total / d.paso) + 1 : Math.ceil(total / d.paso) - 1) * d.paso, fastest, slowest);
        keep({time: total, word: null});
      } else if (b.dataset.fdPick) {
        total = Number(b.dataset.fdPick);
        keep({time: null, word: d.opciones.find(o => o[1] === total)?.[0]});
      } else if (b.dataset.fdEvery) {
        chosen = every = clamp(every + Number(b.dataset.fdEvery), ...d.gel.entre);
        keep({every});
      } else if ("fdSave" in b.dataset) {
        const parts = pacing(d.km, total), blob = await picture(d, total, parts, gels(parts, total, every, d.gel));
        if (blob) await share(blob, "el-dia-de-la-carrera.png");
        return;
      } else return;
      const pressed = b.dataset.fdEvery;
      draw();
      if (pressed) card.querySelector(`[data-fd-every="${pressed}"]`)?.focus({preventScroll: true});  // los botones se dibujaron de nuevo
    });
    draw();
  }

  function mount(root) {
    root.querySelectorAll("[data-fu-stop], [data-fd]").forEach(box => {
      if (box.dataset.ready) return;
      box.dataset.ready = "1";
      (box.dataset.fd ? mountDay : mountStop)(box);
    });
  }

  return {mount, after, spread, pacing, passing, reached, gels, marks, spot, picture};
})();

// Escrito por Matías Hernán
// Entrenar dentro de Pulsar: anotar cada serie (peso, repeticiones, RPE, tipo), descansar con aviso, temporizador y cronómetro.
// Todo vive en este aparato mientras entrenas: funciona sin internet y sigue ahí si se cierra la app. Al terminar queda en una fila y se
// sube solo cuando se puede (registro.py lo guarda junto a lo de Hevy). Por la misma fila pasa el orden de tus entrenamientos.
// También dibuja la tabla con todos los ejercicios y una columna por gimnasio. Los datos los pone entrenar.py (window.PulsarGimnasio).
(() => {
  "use strict";
  const KEY = {now: "pulsar-entreno", out: "pulsar-por-subir", set: "pulsar-entreno-ajustes", order: "pulsar-orden-entrenos", rest: "pulsar-descanso"};
  const read = (key, other) => { try { return JSON.parse(localStorage.getItem(key)) ?? other; } catch (e) { return other; } };
  const write = (key, value) => {
    try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; }
  };
  const G = () => window.PulsarGimnasio || null;
  const html = document.documentElement;

  // ------------------------------------------------------------------ utilidades
  function el(tag, props = {}, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else if (k === "class") node.className = v;
      else if (k === "value" || k === "checked" || k === "disabled" || k === "hidden") node[k] = v;
      else node.setAttribute(k, v === true ? "" : v);
    }
    node.append(...kids.flat().filter(x => x !== null && x !== undefined && x !== false && x !== ""));
    return node;
  }
  const button = (text, on, cls = "", more = {}) => el("button", {type: "button", class: cls, onclick: on, ...more}, text);
  const svg = path => {
    const box = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS(box.namespaceURI, "path");
    box.setAttribute("viewBox", "0 0 24 24");
    box.setAttribute("aria-hidden", "true");
    p.setAttribute("d", path);
    box.append(p);
    return box;
  };
  const ICON = {check: "M5 12.5l4.5 4.5L19 7.5", more: "M5 12h.01M12 12h.01M19 12h.01", down: "M6 9l6 6 6-6", clock: "M12 7.5V12l3 2M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z",
    gear: "M4 7h10M18 7h2M4 17h2M10 17h10M14 4.5v5M8 14.5v5", less: "M6 12h12", plus: "M12 6v12M6 12h12", back: "M14.5 6l-6 6 6 6", next: "M9.5 6l6 6-6 6", star: "M12 4.5l2.3 4.8 5.2.7-3.8 3.6.9 5.2-4.6-2.5-4.6 2.5.9-5.2L4.5 10l5.2-.7z", up: "M6 15l6-6 6 6", none: "M3 9.5v5M6 7v10M18 7v10M21 9.5v5M6 12h12", play: "M8 5.5v13l10-6.5z", stop: "M7 7h10v10H7z"};
  const number = v => {  // acepta coma o punto; vacío es «no lo anoté»
    const n = parseFloat(String(v ?? "").replace(",", ".").replace(/[^\d.]/g, ""));
    return Number.isFinite(n) ? n : null;
  };
  const show = v => v === null || v === undefined ? "" : String(Math.round(v * 100) / 100).replace(".", ",");
  const clock = s => {
    s = Math.max(Math.round(s), 0);
    const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, two = n => String(n).padStart(2, "0");
    return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
  };
  const seconds = text => {  // «1:30» o «90»
    const parts = String(text || "").trim().split(/[:.]/).map(x => parseInt(x, 10));
    if (!parts.length || parts.some(x => !Number.isFinite(x))) return null;
    return parts.reduce((t, x) => t * 60 + x, 0);
  };
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const uid = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), b => (b % 36).toString(36)).join("");
  const face = image => {
    const box = el("span", {class: "ex-face"});
    const none = svg(ICON.none);
    none.setAttribute("class", "ex-none");
    box.append(none);
    if (image) {
      const img = new Image(60, 60);
      Object.assign(img, {className: "ex-pic", alt: "", referrerPolicy: "no-referrer", loading: "lazy"});
      img.addEventListener("error", () => { img.hidden = true; });
      img.src = image;
      box.append(img);
    }
    return box;
  };

  let layer = null;  // todo lo de aquí cuelga de una capa propia: la página se vuelve a dibujar y esto sigue
  const host = () => {
    if (!layer || !layer.isConnected) {
      layer = el("div", {class: "viz-root tr-layer"});
      document.body.append(layer);
    }
    return layer;
  };
  let toastTimer = 0;
  function say(text, ms = 3500) {
    const box = host().querySelector(".tr-toast") || document.querySelector(".tr-toast") || el("div", {class: "tr-toast", role: "status"});
    const above = Array.from(document.querySelectorAll("dialog[open]")).at(-1) || host();  // una hoja abierta tapa todo lo demás
    if (box.parentNode !== above) above.append(box);
    box.textContent = text;
    box.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => box.classList.remove("is-on"), ms);
  }

  // Una hoja que sube desde abajo: para elegir algo sin salir de donde estás.
  function sheet(title, build, {onclose = null, cls = ""} = {}) {
    const dialog = el("dialog", {class: `tr-sheet ${cls}`, "aria-label": title}), body = el("div", {class: "tr-sheet-in"});
    const gone = () => {  // fuera en el acto: un segundo toque no puede repetir lo que hizo el primero
      if (!dialog.isConnected) return;
      const told = dialog.querySelector(".tr-toast");
      if (told) host().append(told);
      dialog.remove();
      if (onclose) onclose();
    };
    const close = () => { dialog.close(); gone(); };
    dialog.append(el("header", {}, el("h3", {}, title), button("Cerrar", close, "tr-x")), body);
    body.append(...[build(close, dialog)].flat(Infinity).filter(x => x));
    dialog.addEventListener("click", event => { if (event.target === dialog) close(); });
    dialog.addEventListener("close", gone);
    host().append(dialog);
    dialog.showModal();
    return dialog;
  }
  const choices = (list, pick) => el("div", {class: "tr-choices"}, list.map(x => el("button", {type: "button", class: `${x.on ? "is-on" : ""} ${x.bad ? "is-bad" : ""}`,
    "aria-pressed": x.on ? "true" : null, onclick: () => pick(x)}, el("b", {}, x.text), x.said ? el("small", {}, x.said) : null)));

  // Ordenar con flechas: se puede con una mano, sin arrastrar.
  function sorter(title, names, done) {
    const list = names.map((x, i) => ({x, i}));
    const box = el("ol", {class: "tr-sort"});
    const paint = () => box.replaceChildren(...list.map((item, at) => el("li", {}, el("span", {}, item.x),
      el("button", {type: "button", "aria-label": `Subir ${item.x}`, disabled: !at, onclick: () => move(at, -1)}, svg(ICON.up)),
      el("button", {type: "button", "aria-label": `Bajar ${item.x}`, disabled: at === list.length - 1, onclick: () => move(at, 1)}, svg(ICON.down)))));
    const move = (at, by) => {
      const [item] = list.splice(at, 1);
      list.splice(at + by, 0, item);
      paint();
    };
    paint();
    sheet(title, close => [box, button("Listo", () => { close(); if (list.some((x, i) => x.i !== i)) done(list.map(x => x.i)); }, "tr-main")]);
  }

  // ------------------------------------------------------------------ lo que eliges para entrenar
  const SOUNDS = {campana: "Campana", digital: "Digital", gong: "Gong", silbato: "Silbato", suave: "Suave", nada: "Sin sonido"};
  const S = {sonido: "campana", volumen: 80, vibrar: true, pantalla: true, auto: true, rpe: true, vista: "enfoque", discos: {barra: 20}, barras: {}, descansos: {}, hevy: false, ...read(KEY.set, {})};
  const keepSettings = () => write(KEY.set, S);

  // ------------------------------------------------------------------ sonido
  // Los sonidos se calculan aquí: no hay archivos que bajar. El aviso se mezcla con lo que estés escuchando (Spotify, un pódcast) y nunca lo
  // pausa. Por eso no se usa ningún <audio>: en el iPhone, hasta uno callado le quita el sonido a las demás apps.
  function tone(name, t) {
    const wave = (f, fade, from = 0) => t < from ? 0 : Math.sin(2 * Math.PI * f * (t - from)) * Math.exp(-(t - from) * fade);
    if (name === "campana") return [0, .45, .9].reduce((v, at) => v + .5 * wave(1320, 6, at) + .25 * wave(2640, 9, at), 0);
    if (name === "digital") return [0, .18, .36, .75, .93, 1.11].some(at => t >= at && t < at + .1) ? Math.sign(Math.sin(2 * Math.PI * 990 * t)) * .5 : 0;
    if (name === "gong") return .5 * wave(196, 1.6) + .3 * wave(293, 2) + .2 * wave(415, 2.6);
    if (name === "silbato") return t < .9 ? .55 * Math.sin(2 * Math.PI * (2300 + 120 * Math.sin(2 * Math.PI * 28 * t)) * t) * (t > .38 && t < .5 ? 0 : 1) : 0;
    if (name === "suave") return .5 * wave(523, 3) + .45 * wave(659, 3, .3) + .4 * wave(784, 2.5, .6);
    return 0;
  }
  const RING_S = 1.8;
  try { if (navigator.audioSession) navigator.audioSession.type = "ambient"; } catch (e) { /* no lo trae: ya se mezcla solo */ }
  let speaker = null;
  function unlock() {  // el iPhone solo deja sonar después de un toque; si otra app lo cortó, se retoma
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return null;
    try {
      speaker ||= new Context();
      if (speaker.state !== "running") speaker.resume().catch(() => {});
    } catch (e) { speaker = null; }
    return speaker;
  }
  async function ring(name = S.sonido) {
    if (S.vibrar && navigator.vibrate) navigator.vibrate([250, 120, 250]);
    const out_ = name === "nada" ? null : unlock();
    if (!out_) return;
    try {
      if (out_.state !== "running") await out_.resume();
      const rate = out_.sampleRate, sound = out_.createBuffer(1, Math.floor(RING_S * rate), rate), data = sound.getChannelData(0), loud = S.volumen / 100 * 1.5;  // fuerte: tiene que oírse sobre la música
      for (let i = 0; i < data.length; i++) data[i] = Math.max(-1, Math.min(1, tone(name, i / rate) * loud));
      const source = out_.createBufferSource();
      source.buffer = sound;
      source.connect(out_.destination);
      source.start();
    } catch (e) { /* sin sonido en este aparato: queda el aviso en pantalla */ }
  }

  // ------------------------------------------------------------------ descanso y reloj
  // Un solo conteo a la vez, por hora de término: si el teléfono se duerme, al volver marca bien.
  const T = {end: 0, total: 0, what: "", rang: true}, kept = read(KEY.rest, null);
  if (kept && kept.end > Date.now()) Object.assign(T, kept, {rang: false});  // se cerró la app en pleno descanso
  const left = () => (T.end - Date.now()) / 1000;
  const resting = () => T.end > 0 && !T.rang;
  function startRest(total, what = "") {
    if (!total) return;
    Object.assign(T, {end: Date.now() + total * 1000, total, what, rang: false});
    write(KEY.rest, {end: T.end, total, what});
    unlock();
    tick();
  }
  function moreRest(by) {
    if (!resting()) return;
    T.end = Math.max(T.end + by * 1000, Date.now());
    T.total = Math.max(T.total + by, 1);
    write(KEY.rest, {end: T.end, total: T.total, what: T.what});
    tick();
  }
  function stopRest() {
    write(KEY.rest, null);
    T.rang = true;
    T.end = 0;
    tick();
  }
  async function restOver() {
    const late = -left();
    write(KEY.rest, null);
    T.rang = true;
    if (late < 4) {
      ring();
      if (document.hidden) {
        try {
          const worker = await navigator.serviceWorker?.getRegistration();
          const note = {body: T.what || "Vamos por la siguiente serie.", tag: "pulsar-descanso", icon: "icono-192.png", lang: "es"};
          if (window.Notification?.permission === "granted") { if (worker) await worker.showNotification("Se acabó el descanso", note); else new Notification("Se acabó el descanso", note); }
        } catch (e) { /* sin avisos en este aparato */ }
      }
    }
    T.end = 0;
    say("Se acabó el descanso. Vamos.", 5000);
    tick();
  }
  const W = {since: 0, kept: 0};  // el cronómetro
  const watch = () => (W.kept + (W.since ? Date.now() - W.since : 0)) / 1000;

  function openClock() {
    let tab = "temporizador", chosen = 60, timer = 0;
    const box = el("div", {class: "tr-clock"});
    const paint = () => {
      const tabs = el("div", {class: "seg"}, ["temporizador", "cronómetro"].map(k => button(k[0].toUpperCase() + k.slice(1), () => { tab = k; paint(); }, "", {"aria-pressed": String(tab === k)})));
      if (tab === "temporizador") {
        const run = resting();
        box.replaceChildren(...[tabs, el("p", {class: "tr-big", "data-face": ""}, clock(run ? left() : chosen)),
          el("div", {class: "tr-row"}, button("−15 s", () => { if (run) moreRest(-15); else chosen = Math.max(chosen - 15, 5); paint(); }), button("+15 s", () => { if (run) moreRest(15); else chosen += 15; paint(); })),
          run ? null : el("div", {class: "tr-row tr-chips"}, [30, 60, 90, 120, 180, 300].map(s => button(clock(s), () => { chosen = s; paint(); }, s === chosen ? "is-on" : ""))),
          button(run ? "Detener" : "Partir", () => { if (run) stopRest(); else startRest(chosen, "Temporizador"); paint(); }, "tr-main")].filter(Boolean));
      } else {
        const going = W.since > 0;
        box.replaceChildren(tabs, el("p", {class: "tr-big", "data-face": ""}, clock(watch())),
          el("div", {class: "tr-row"}, button("Reiniciar", () => { W.kept = 0; W.since = going ? Date.now() : 0; paint(); })),
          button(going ? "Pausar" : "Partir", () => { if (going) { W.kept += Date.now() - W.since; W.since = 0; } else W.since = Date.now(); paint(); }, "tr-main"));
      }
    };
    paint();
    let was = resting();
    timer = setInterval(() => {
      if (tab === "temporizador" && was !== resting()) { was = resting(); paint(); }
      const face_ = box.querySelector("[data-face]");
      if (tab === "cronómetro") face_.textContent = clock(watch());
      else if (resting()) face_.textContent = clock(left());
    }, 250);
    sheet("Reloj", () => box, {onclose: () => clearInterval(timer)});
  }

  function openSettings() {
    const flip = (key, title, said, after) => el("label", {class: "tr-flip"}, el("span", {}, el("b", {}, title), el("small", {}, said)),
      el("input", {type: "checkbox", checked: Boolean(S[key]), onchange: event => { S[key] = event.target.checked; keepSettings(); if (after) after(S[key]); }}));
    sheet("Sonido, descansos y pantalla", () => {
      const list = el("div", {class: "tr-chips tr-row"});
      const paint = () => list.replaceChildren(...Object.entries(SOUNDS).map(([k, name]) => button(name, () => { S.sonido = k; keepSettings(); paint(); ring(k); }, k === S.sonido ? "is-on" : "", {"aria-pressed": String(k === S.sonido)})));
      paint();
      return [el("h4", {}, "Sonido al terminar el descanso"), list,
        el("label", {class: "tr-range"}, el("span", {}, "Volumen"), el("input", {type: "range", min: 10, max: 100, step: 10, value: S.volumen, "aria-label": "Volumen", onchange: e => { S.volumen = +e.target.value; keepSettings(); ring(); }})),
        navigator.vibrate ? flip("vibrar", "Vibrar", "Al terminar el descanso.") : null,
        flip("auto", "Partir el descanso solo", "Al marcar una serie."),
        flip("pantalla", "Pantalla encendida", "Mientras entrenas con Pulsar a la vista. Así el aviso siempre suena.", () => awake()),
        flip("rpe", "Anotar el RPE", "Cuánto te costó cada serie. Con eso los pesos se ajustan mejor.", () => { if (now) render(); }),
        el("p", {class: "tr-fine"}, "Suena encima de tu música, sin pausarla, mientras Pulsar está a la vista. Con el iPhone en silencio o bloqueado no suena.")];
    });
  }

  let lock = null;
  async function awake() {
    const want = now && S.pantalla && isOpen() && !document.hidden;
    try {
      if (want && !lock && navigator.wakeLock) {
        lock = await navigator.wakeLock.request("screen");
        lock.addEventListener("release", () => { lock = null; });
      } else if (!want && lock) await lock.release();
    } catch (e) { lock = null; }
  }

  // ------------------------------------------------------------------ la fila: lo que falta subir
  let out = read(KEY.out, []), sending = false, waitTimer = 0;
  const pendingOf = kind => out.find(x => x.unico === kind);
  const LOCAL = ["programa", "iguales", "plan-semana", "entreno"];
  const localJob = x => LOCAL.includes(x.accion) && !x.datos.enviar;  // lo que el teléfono puede calcular solo (movil.py)
  const pasosOf = id => out.filter(x => localJob(x) && !x.error && (!x.perfil || x.perfil === id)).map(x => ({accion: x.accion, datos: x.datos}));
  function queue(job) {
    if (job.unico) out = out.filter(x => x.unico !== job.unico || x.sending);  // solo importa lo último que pediste
    const fresh = {id: uid(), perfil: window.PulsarPerfil?.() || "", at: Date.now(), tries: 0, ...job}, here = window.PulsarMotor?.on() && localJob(fresh);
    if (here) fresh.wait = Math.max(fresh.wait || 0, 5000);  // un rato, para subir varios cambios juntos
    out.push(fresh);
    const kept = write(KEY.out, out);
    if (here && !fresh.hecho) window.PulsarMotor.apply(fresh);  // se ve al momento; la fila es la copia
    paintPending();
    later(fresh.wait || 300);
    return kept;
  }
  const later = ms => { clearTimeout(waitTimer); waitTimer = setTimeout(flush, ms); };
  async function flush() {
    if (sending || !out.length) return;
    // Siempre en el orden en que los hiciste: cada cambio parte de cómo quedó el anterior. Los que van juntos esperan a que dejes de cambiar cosas.
    const ready = x => !x.wait || Date.now() - x.at >= x.wait - 50, alive = out.filter(x => !x.error);
    const job = alive.find((x, i) => LOCAL.includes(x.accion) ? alive.slice(i).every(y => !LOCAL.includes(y.accion) || y.perfil !== x.perfil || ready(y)) : ready(x));
    if (!job) { if (out.some(x => !x.error)) later(1500); return; }
    if (!window.PulsarTarea || navigator.onLine === false) return later(15000);
    // los cambios que el teléfono ya aplicó suben juntos: una sola vuelta del servidor para todos
    const group = [job];
    if (window.PulsarLote && LOCAL.includes(job.accion) && !job.solo) {
      let size = JSON.stringify(job.datos).length;
      for (const x of alive.slice(alive.indexOf(job) + 1).filter(y => LOCAL.includes(y.accion) && y.perfil === job.perfil)) {
        if ((size += JSON.stringify(x.datos).length) > 24000 || group.length >= 60) break;
        group.push(x);
      }
    }
    group.forEach(x => { x.sending = true; });
    sending = true;
    let result = null;
    try {
      result = group.length > 1 ? await window.PulsarTarea("lote", {pasos: group.map(x => ({accion: x.accion, datos: x.datos}))}, "Guardando tus cambios…", job.perfil)
        : await window.PulsarTarea(job.accion, job.datos, job.label, job.perfil);
    } catch (e) { result = null; }
    sending = false;
    group.forEach(x => { x.sending = false; });
    if (!result) { later(7000); return paintPending(); }  // hay otra cosa en curso, o se cortó: se vuelve a intentar
    if (result.ok) {
      out = out.filter(x => !group.includes(x));
      const seen = localJob(job) && window.PulsarMotor?.on() && !/^Se guardaron/.test(result.message);  // si ya lo viste aplicado, no se repite
      if (!job.callado && !seen) say(result.message || "Listo.", 5000);
    } else if (group.length > 1) {
      group.forEach(x => { x.solo = true; });  // juntos no se pudo: de a uno, para saber cuál es
    } else if (++job.tries >= 3 || job.accion !== "entreno") {
      job.error = result.message || "No se pudo.";
      say(job.error, 7000);
      if (job.unico === "orden") { out = out.filter(x => x.id !== job.id); write(KEY.order, null); }
      if (job.accion === "plan-carrera") { out = out.filter(x => x.id !== job.id); window.PulsarMolestia?.failed(); }  // ya no se podía
    }
    write(KEY.out, out);
    paintPending();
    if (out.some(x => !x.error)) later(result.ok ? 500 : 12000);
    else if (result.ok && !isOpen()) window.PulsarRecargar?.();
  }

  function paintPending() {
    const box = document.querySelector("[data-train-pending]");
    if (!box) return;
    const jobs = out.filter(x => x.accion === "entreno" && x.datos.guardar || x.error);
    box.replaceChildren(...jobs.map(x => el("div", {class: "gy-note"}, el("p", {}, el("b", {}, x.datos.guardar ? `${x.datos.guardar.titulo}. ` : `${x.label} `),
        x.error || (navigator.onLine === false ? "Guardado en este teléfono: se sube solo cuando vuelva internet." : "Guardado en este teléfono: se está subiendo.")),
        x.error ? button("Reintentar", () => { x.error = ""; x.tries = 0; write(KEY.out, out); paintPending(); later(100); }) : null,
        x.error && !x.datos.guardar ? button("Olvidar", () => { out = out.filter(y => y !== x); write(KEY.out, out); paintPending(); }) : null)));
  }

  // ------------------------------------------------------------------ el entrenamiento
  let now = read(KEY.now, null), box = null, saveTimer = 0;
  // La figura de cada ejercicio se crea una vez y pasa de una tarjeta a la siguiente: si se creara de nuevo al marcar una serie, se vería
  // en blanco mientras carga.
  const faces = new Map();
  const faceOf = x => {
    const key = `${x.id} ${x.im}`;
    if (!faces.has(key)) faces.set(key, face(x.im));
    return faces.get(key);
  };
  const isOpen = () => Boolean(box && !box.hidden);
  const keep = () => { clearTimeout(saveTimer); saveTimer = setTimeout(keepNow, 150); };
  const keepNow = () => { clearTimeout(saveTimer); if (!write(KEY.now, now) && now) say("Este teléfono no tiene espacio: no cierres Pulsar hasta terminar.", 8000); };
  const elapsed = () => now ? ((now.pausa || Date.now()) - now.inicio - now.quieto) / 1000 : 0;
  const TYPE = {n: ["Serie normal", "La que hace crecer el músculo y la fuerza."], w: ["Calentamiento", "Con poco peso, para preparar el cuerpo. No cuenta en tus series."],
    d: ["Drop set", "Bajas el peso y sigues sin descansar."], f: ["Al fallo", "No pudiste completar una repetición más."]};
  const FULL_TYPE = {n: "normal", w: "warmup", d: "dropset", f: "failure"};
  const LETTER = {w: "C", d: "D", f: "F"};
  const RPE = [[6, "Suave: quedaban 4 o más"], [7, "Quedaban 3"], [7.5, "Quedaban 2 o 3"], [8, "Quedaban 2"], [8.5, "Quedaban 1 o 2"], [9, "Quedaba 1"], [9.5, "Quizás quedaba 1"], [10, "No quedaba ninguna"]];
  const FIELDS = {weight_reps: ["kg", "r"], bodyweight_reps: ["kg", "r"], reps_only: ["r"], bodyweight_assisted_reps: ["kg", "r"], duration: ["s"], weight_duration: ["kg", "s"],
    distance_duration: ["km", "s"], short_distance_weight: ["kg", "m"]};
  const fieldsOf = x => FIELDS[x.kind] || FIELDS.weight_reps;
  const HEAD = {kg: x => x.kind === "bodyweight_reps" ? "+Kg" : x.kind === "bodyweight_assisted_reps" ? "Ayuda" : "Kg", r: () => "Reps", s: () => "Tiempo", km: () => "Km", m: () => "Metros"};

  const past = (key, gym) => {  // la última vez: en este gimnasio y, si nunca, en otro
    const per = G()?.u[key] || {};
    return per[gym] || Object.values(per)[0] || [];
  };
  const prevOf = (x, i) => {
    const type = x.s[i].t === "w" ? "w" : "n", same = t => (t === "w" ? "w" : "n") === type;
    const at = x.s.slice(0, i).filter(s => same(s.t)).length;
    return (x.prev || []).filter(p => same(p[0]))[at] || null;
  };
  const said = (x, p) => {
    if (!p) return "—";
    const [, kg, r, s, m] = p, parts = fieldsOf(x);
    if (parts.includes("km")) return [m ? `${show(m / 1000)} km` : "", s ? clock(s) : ""].filter(Boolean).join(" · ") || "—";
    if (parts.includes("s")) return [kg ? `${show(kg)} kg` : "", s ? clock(s) : ""].filter(Boolean).join(" · ") || "—";
    if (parts.includes("m")) return [kg ? `${show(kg)} kg` : "", m ? `${show(m)} m` : ""].filter(Boolean).join(" · ") || "—";
    return kg ? `${show(kg)} × ${r || 0}` : r ? `${r} reps` : "—";
  };
  const blank = (t = "n", more = {}) => ({t, kg: null, r: null, s: null, m: null, rpe: null, ok: false, ...more});

  function exercise(from, gym) {  // de una rutina (entrenar.py) a lo que se anota
    const prev = past(from.k, gym);
    const sets = from.s.map(([t, kg, lo, hi, s, m]) => blank(t, {pk: kg ?? null, lo: lo ?? null, hi: hi ?? null, ps: s ?? null, pm: m ?? null}));
    return {id: uid(), k: from.k, n: from.n, t: from.t || "", kind: from.kind, m: from.m || "", im: from.im || "", nota: "", why: from.why || "", goal: from.rpe || "",
      st: from.st ?? null, ld: from.ld ?? sidesOf(from.k), r: S.descansos[from.k] ?? from.r ?? 120, ss: null, prev, best: G()?.b[from.k]?.[gym] || null, s: sets.length ? sets : [blank()]};
  }
  function fromList(row, gym) {  // uno de la lista completa: con tantas series como la última vez
    const [key, name, , , image, template, kind, muscle] = row, prev = past(key, gym);
    const sets = prev.length ? prev.map(([t, kg, r, s, m]) => [t === "f" ? "n" : t, kg, r, r, s, m]) : [["n"], ["n"], ["n"]];
    return exercise({k: key, n: name, t: template, kind, m: muscle, im: image, r: muscle === "cardio" ? 0 : 120, s: sets}, gym);
  }

  // ------------------------------------------------------------------ unilaterales y saltos de peso (pesos.py)
  const rowOf = key => G()?.x.find(r => r[0] === key) || [];
  const isHand = key => rowOf(key)[3] === "Mancuernas";
  const familyOf = key => isHand(key) ? "d" : G()?.w?.p?.[key] ? "c" : "";  // comparte los pesos con todas las mancuernas (d) o todas las poleas (c)
  const FAMILY = {d: "mancuernas", c: "poleas"};
  const sidesOf = key => {
    const w = G()?.w || {}, f = familyOf(key);
    return w.e?.[key]?.lados || (f && (f === "d" || w.p[key] === 2) && w[f]?.lados) || 1;
  };
  const stepOf = (key, gym) => {  // lo que dijiste, tal como se anota: con los dos lados juntos si es de dos
    const w = G()?.w || {}, own = w.e?.[key]?.saltos?.[gym] ?? null, all = own === null ? w[familyOf(key)] : null, said = own ?? all?.saltos?.[gym] ?? null, n = sidesOf(key);
    if (!Array.isArray(said)) return said && said * n;
    const plus = w.e?.[key]?.extras?.[gym] ?? all?.extras?.[gym] ?? w.k?.[key]?.[gym]?.[2] ?? [];  // cada disco, solo y con cada peso intermedio
    const most = Math.max(0, ...(G().u[key]?.[gym] || []).filter(p => p[0] !== "w").map(p => p[1] || 0));
    if (all && most > (said.at(-1) + Math.max(0, ...plus)) * n + .35) return null;  // levantas más que lo que hay en la torre: es otra máquina (progresion.given)
    return [...new Set(said.flatMap(v => [v, ...plus.map(e => v + e)]).map(v => Math.round(v * n * 100) / 100))].sort((a, b) => a - b);
  };
  const gridOf = x => Array.isArray(x.st) ? x.st : stepOf(x.k, now.gym) || x.st;  // los pesos que ya se conocen mandan sobre el salto que dijiste
  const toStep = (v, anchor, step) => {  // al peso que existe más cerca
    if (Array.isArray(step)) return step.reduce((a, b) => Math.abs(b - v) < Math.abs(a - v) ? b : a);
    return step ? tidy(anchor + Math.round((v - anchor) / step) * step, anchor, step) : v;
  };
  const tidy = (v, anchor, step) => {  // un salto aprendido en libras (2,27 kg) da pesos que no hay: al medio kilo (progresion._tidy)
    const even = [.5, 1.25].some(part => Math.abs(step / part - Math.round(step / part)) < .01);
    return Math.abs(v - anchor) < .01 ? anchor : even ? Math.round(v * 100) / 100 : Math.round(v * 2) / 2;
  };
  const each = x => {  // «16 kg por lado»
    const top = x.ld === 2 ? workWeight(x) : 0;
    return top ? `${show(top / 2)} kg ${isHand(x.k) ? "en cada mano" : "por lado"}` : "";
  };

  // La hoja de los pesos. Una clave que empieza con «*» es la de todas las mancuernas («*») o todas las poleas («*p»).
  function openLoad(key) {
    const data = G();
    if (!data) return;
    const every = key[0] === "*", w = data.w || (data.w = {d: {}, e: {}}), fam = every ? (key === "*p" ? "c" : "d") : familyOf(key), hand = fam === "d";
    const all = fam ? w[fam] || {} : {}, was = every ? all : w.e[key] || {}, kin = FAMILY[fam];
    const live = now?.ej.find(x => x.k === key), name = every ? `Todas las ${kin}` : live?.n || rowOf(key)[1] || key;
    const gyms = Object.keys(data.g), label = g => data.g[g]?.l || "", where = g => label(g) ? ` de ${label(g)}` : "";
    let gym = live && isOpen() ? now.gym : document.querySelector("[data-gym-to][aria-pressed=true]")?.dataset.gymTo ?? gyms[0] ?? "";
    if (!gyms.includes(gym)) gym = gyms[0] ?? "";
    let two = every ? was.lados === 2 : sidesOf(key) === 2, before = null;
    const first = two;
    const seen = every ? {} : w.a?.[key] || {}, fixed = {}, open = new Set();  // lo de antes en cada gimnasio, tal como lo anotaste; lo que corriges; dónde se pregunta
    const wrote = every ? null : (past(key, gym) || []).filter(p => p[0] !== "w" && p[1] && p[2])[0]?.slice(1, 3), asks = gym;
    // En otro gimnasio se corrige igual solo si se había convertido igual y con repeticiones parecidas. Lo que se cuenta tal cual lo anotaste puede estar bien ahí.
    const alike = (a, b) => a[2] !== "peso" && a[2] === b[2] && a[1] / b[1] > .6 && a[1] / b[1] < 1.5;
    const follow = g => Object.keys(fixed).find(c => c !== g && !(g in fixed) && fixed[c] !== seen[c][2] && alike(seen[c], seen[g]));
    const sidesBox = el("div"), beforeBox = el("div"), stepBox = el("div");
    const paintSides = () => {
      sidesBox.replaceChildren(el("h4", {}, key === "*p" ? "En los de un brazo, ¿qué peso anotas?" : hand ? "¿Qué peso anotas?" : "¿Cómo lo haces?"), choices(key === "*p"
        ? [{v: false, text: "El de un lado", on: !two}, {v: true, text: "La suma de los dos lados", said: "10 kg por lado se anotan como 20", on: two}]
        : hand
        ? [{v: false, text: "El de una mancuerna", on: !two}, {v: true, text: "El de las dos, sumadas", said: "16 kg en cada mano se anotan como 32", on: two}]
        : [{v: false, text: "Los dos lados juntos", on: !two}, {v: true, text: "Un lado a la vez", said: "Anotas la suma de los dos lados: 16 kg por lado son 32", on: two}], c => {
        two = c.v;
        if (two && !first && !every && before === null) before = wrote && wrote[1] >= 16 ? "reps" : "peso";
        paintSides();
        paintStep();
      }));
      paintBefore();
    };
    const paintBefore = () => {
      if (!two || every || !(first ? seen[gym] : wrote)) return beforeBox.replaceChildren();
      const [kg, reps, how] = first ? seen[gym] : wrote, now_ = first ? fixed[gym] || fixed[follow(gym)] || how : before, half = Math.max(Math.round(reps / 2), 1);
      const title = `${first && was.hasta ? "Antes" : "La última vez"} anotaste ${show(kg)} kg × ${show(reps)}${first && label(gym) && Object.keys(seen).filter(label).length > 1 ? ` en ${label(gym)}` : ""}`;
      const too = first && fixed[gym] ? Object.keys(seen).filter(g => label(g) && follow(g) === gym) : [];
      const did = {reps: [half, kg], uno: [reps, kg], peso: [reps, kg / 2], todo: [half, kg / 2]};  // lo que hiciste con cada lado, según cómo lo anotaste
      const each_ = v => `${show(did[v][0])} repeticiones con ${show(Math.round(did[v][1] * 100) / 100)} kg`;
      if (first && !open.has(gym)) return beforeBox.replaceChildren(el("div", {class: "ld-before"}, el("span", {}, el("b", {}, title), el("small", {}, `Se cuenta como ${each_(now_)} ${hand ? "en cada mano" : "por lado"}`)),
        button("Corregir", () => { open.add(gym); paintBefore(); }, "", {"aria-label": "Corregir cómo se cuenta lo de antes"})));
      beforeBox.replaceChildren(el("h4", {}, `${title}. Con cada ${hand ? "mano" : "lado"} hiciste…`), choices([
        {v: "reps", said: "Anotaste el peso de un lado y las repeticiones de los dos"}, {v: "uno", said: "Anotaste un solo lado"},
        {v: "peso", said: "Anotaste el peso de los dos lados, sumado"}, {v: "todo", said: "Anotaste el peso y las repeticiones de los dos lados, sumados"},
      ].map(x => ({...x, text: each_(x.v), on: now_ === x.v})), c => { if (first) fixed[gym] = c.v; else before = c.v; paintBefore(); }),
        too.length ? el("p", {class: "muted ld-too"}, `También se corrige en ${too.map(label).join(" y ")}: estaba contado igual.`) : "");
    };
    const quick = [1, 2, 2.5, 5, 7, 10];
    const stacked = key === "*p" || ["Máquina", "Polea"].includes(rowOf(key)[3]) || !!w.k?.[key];
    // Dos borradores: los pesos propios de este ejercicio y los de todas las mancuernas o poleas. ``joint``: cuál vale en cada gimnasio.
    const draft = from => ({from, steps: {...(from.saltos || {})}, tops: {...(from.tope || {})}, edited: {}, plus: {}});
    const mine = draft(every ? {} : was), ours = draft(all), joint = {}, copies = {};
    const isJoint = (g = gym) => every || !!fam && (joint[g] ?? was.saltos?.[g] == null);
    const at = (g = gym) => isJoint(g) ? ours : mine;
    const perSide = v => Math.round(v * (first ? 2 : 1) / (two ? 2 : 1) * 100) / 100;
    const known = (i, g = gym) => (w.k?.[key]?.[g]?.[i] || []).map(perSide);
    const alone = g => was.saltos?.[g] != null;  // hoy tiene pesos propios ahí
    const listAt = (g = gym) => {
      const d = at(g), seen = known(0, g), said = d.steps[g] ?? (fam && d === mine ? all.saltos?.[g] : null), list = Array.isArray(said) ? said : [];
      if (d.edited[g]) return d.edited[g].filter(v => v);
      if (every) return list;
      if (fam && Array.isArray(said) && (two !== first || alone(g) !== (d === mine))) return list;  // lo que se vio al levantar es de la otra lista
      return (seen.length ? seen : list).filter(v => v);
    };
    const plusAt = (g = gym) => {
      const d = at(g);
      return d.plus[g] ?? d.from.extras?.[g] ?? (fam && !alone(g) ? all.extras?.[g] : null) ?? (every || alone(g) !== (d === mine) && fam ? [] : known(2, g));
    };
    const topAt = (g = gym) => at(g).tops[g] ?? (fam && at(g) === mine && !alone(g) ? all.tope?.[g] : false) ?? false;
    const setList = v => { at().edited[gym] = at().steps[gym] = v; };
    const hasList = () => Array.isArray(at().steps[gym]) || listAt().length > 0;
    let asList = hasList(), panel = "";
    const move = to => {  // de propios a los de todas, o al revés: si donde llegas no hay nada, parte con los que se veían
      if (isJoint() === to) return;
      const list = listAt(), plus = plusAt(), top = topAt(), step = at().steps[gym] ?? null;
      joint[gym] = to;
      if (at().steps[gym] == null && (list.length > 1 || step !== null)) {
        if (list.length > 1) setList([...list]);
        else at().steps[gym] = step;
        at().plus[gym] = [...plus];
        at().tops[gym] = top;
      }
      asList = hasList();
      paintStep();
    };
    const next = way => {  // el peso más probable hacia arriba o hacia abajo de los que hay
      const list = listAt(), end = way > 0 ? Math.max(...list) : Math.min(...list), guess = known(1).filter(v => (v - end) * way > .3);
      if (!list.length) return hand ? 2 : 5;
      const jump = typeof at().from.saltos?.[gym] === "number" ? at().from.saltos[gym] : list.length > 1 ? (way > 0 ? list.at(-1) - list.at(-2) : list[1] - list[0]) : hand ? 2 : 5;
      const v = guess.length ? (way > 0 ? Math.min(...guess) : Math.max(...guess)) : Math.round((end + way * jump) * 100) / 100;
      return v > 0 ? v : null;
    };
    const numbersOf = box => [...new Set([...box.querySelectorAll("input")].map(x => number(x.value)).filter(v => v))].sort((a, b) => a - b);
    const range = (list, plus) => `${list.length} pesos, de ${show(list[0])} a ${show(list.at(-1))} kg${plus?.length ? ` · intermedios: ${plus.map(show).join(" y ")}` : ""}`;

    // --- copiar: traer los pesos de otro, o dejar estos en varios de una vez
    const sources = () => {
      const found = [], fits = f => hand ? f === "d" : !stacked || f !== "d";  // una mancuerna no pesa lo que un disco de máquina
      for (const [f, plural_] of Object.entries(FAMILY)) for (const [g, list] of Object.entries(w[f]?.saltos || {}))
        if (Array.isArray(list) && fits(f) && !(isJoint() && f === fam && g === gym)) found.push({name: `Todas las ${plural_}`, g, list, plus: w[f].extras?.[g], top: w[f].tope?.[g]});
      for (const [k, e] of Object.entries(w.e || {})) for (const [g, list] of Object.entries(e.saltos || {}))
        if (Array.isArray(list) && fits(familyOf(k)) && !(k === key && g === gym)) found.push({name: rowOf(k)[1] || k, im: rowOf(k)[4], g, list, plus: e.extras?.[g], top: e.tope?.[g]});
      const near = x => (x.g === gym) * 2 + (!fam && x.name.startsWith("Todas las ") ? 0 : 1);  // primero los de este gimnasio y los de su tipo
      return found.sort((a, b) => near(b) - near(a));
    };
    const targets = () => {
      const most = Math.max(...listAt()) + Math.max(0, ...plusAt());
      return Object.keys(w.k || {}).filter(k => k !== key && w.k[k][gym] && !familyOf(k)).map(k => {
        const top = Math.max(...w.k[k][gym][0]);
        return {k, name: rowOf(k)[1] || k, im: rowOf(k)[4], own: Array.isArray(w.e[k]?.saltos?.[gym]), heavy: top > most + .5 ? top : 0};
      }).sort((a, b) => !!a.heavy - !!b.heavy || a.own - b.own || a.name.localeCompare(b.name, "es"));
    };
    const copyBox = () => {
      const from = sources(), to = stacked && !isJoint() && asList && listAt().length > 1 ? targets() : [], picked = copies[gym] ||= new Set();
      if (!from.length && !to.length) return null;
      const tab = (id, text) => button(text, () => { panel = panel === id ? "" : id; paintStep(); }, panel === id ? "is-on" : "", {"aria-expanded": String(panel === id)});
      const list = panel === "de" && from.length ? el("ul", {class: "ld-copy"}, from.map(s => el("li", {}, button([face(s.im), el("span", {}, el("b", {}, s.name), el("small", {}, [label(s.g), range(s.list, s.plus)].filter(Boolean).join(" · ")))], () => {
        setList([...s.list]);
        at().plus[gym] = [...(s.plus || [])];
        at().tops[gym] = !!s.top;
        asList = true;
        panel = "";
        paintStep();
        say("Copiados. Revísalos y toca Guardar.");
      }))))
        : panel === "a" && to.length ? el("ul", {class: "ld-copy"}, to.map(x => el("li", {}, el("label", {}, el("input", {type: "checkbox", checked: picked.has(x.k), disabled: !!x.heavy, onchange: e => {
          picked[e.target.checked ? "add" : "delete"](x.k);
          count();
        }}), face(x.im), el("span", {}, el("b", {}, x.name), x.heavy ? el("small", {}, `Ahí levantas ${show(x.heavy)} kg: no cabe en estos pesos`) : x.own ? el("small", {}, "Ya tiene pesos: se reemplazan") : null))))) : null;
      return el("div", {class: "ld-copies"}, el("div", {class: "tr-row tr-chips"}, from.length ? tab("de", "Copiar de otro") : null, to.length ? tab("a", picked.size ? `Copiar a otros (${picked.size})` : "Copiar a otros") : null), list);
    };
    const save = button("Guardar", () => store(), "tr-main");
    const count = () => { const n = Object.values(copies).reduce((t, x) => t + x.size, 0); save.textContent = n ? `Guardar aquí y en ${plural(n, "ejercicio", "ejercicios")} más` : "Guardar"; };

    const paintStep = () => {
      const value = at().steps[gym] ?? null, unit = hand ? "cada mancuerna" : key === "*p" ? "la polea" : two ? "cada lado" : "el peso", side = two || hand || key === "*p" ? ", por lado" : "";
      const set = v => { at().steps[gym] = v; delete at().edited[gym]; paintStep(); };
      const plain = Array.isArray(value) ? null : value;
      const quickOnes = el("div", {class: "tr-row tr-chips"}, button("Automático", () => set(null), value === null ? "is-on" : ""),
        quick.map(v => button(`${show(v)} kg`, () => set(v), value === v ? "is-on" : "")));
      const other = el("input", {type: "text", inputmode: "decimal", value: plain !== null && !quick.includes(plain) ? show(plain) : "", placeholder: "Por ejemplo, 3,5", oninput: e => {
        at().steps[gym] = number(e.target.value) || null;
        quickOnes.querySelectorAll("button").forEach(b => b.classList.remove("is-on"));
      }});
      const cells = el("div", {class: "ld-cells"}), readCells = () => { setList(numbersOf(cells)); };  // lo que dicen las casillas; una vacía se quita
      const add = way => { const v = next(way); if (v) { setList([...listAt(), v].sort((a, b) => a - b)); paintStep(); } };
      const cell = (v, name, on) => el("input", {type: "text", inputmode: "decimal", value: show(v), "aria-label": `${name} de ${show(v)} kg${side}`, onfocus: e => e.target.select(), oninput: on});
      const small = el("div", {class: "ld-cells"}), readSmall = () => { at().plus[gym] = numbersOf(small); };
      small.append(...plusAt().map(v => cell(v, "Peso intermedio", readSmall)));
      const extras = !stacked ? [] : [el("h4", {}, "Pesos intermedios"),
        el("p", {class: "muted"}, `Los que se ponen aparte, arriba de los discos${side}. Pulsar los suma a cualquiera.`), small,
        plusAt().length < 8 ? button("+ Agregar intermedio", () => {
          const list = plusAt(), v = [2.3, 5].find(x => !list.some(y => Math.abs(x - y) < .6)) ?? Math.round((Math.max(...list) + 2.3) * 10) / 10;
          at().plus[gym] = [...list, v].sort((a, b) => a - b);
          paintStep();
        }, "ld-plus") : null];
      const seg = (text, on) => button(text, () => { asList = on; paintStep(); }, "", {"aria-pressed": String(asList === on)});
      let body;
      if (asList) {
        const list = listAt(), low = next(-1);
        cells.append(...list.map(v => cell(v, hand ? "Mancuerna" : "Disco", readCells)));
        body = [stacked ? el("h4", {}, "Discos") : null, el("p", {class: "muted"}, list.length ? `Los que hay${side}. Toca uno para corregirlo; vacío se quita.` : `Todavía no hay pesos aquí. Agrégalos${side}, o cópialos.`),
          list.length && low && low < list[0] ? button("+ Más liviano", () => add(-1), "ld-plus") : null, cells, button(list.length ? "+ Más pesado" : "+ Agregar peso", () => { at().tops[gym] = false; add(1); }, "ld-plus"),
          list.length > 1 ? el("label", {class: "ld-top"}, el("input", {type: "checkbox", checked: topAt() ? true : null, onchange: e => { at().tops[gym] = e.target.checked; if (!Array.isArray(at().steps[gym])) readCells(); }}),
            hand ? "La última es la más pesada que hay" : "El último es lo máximo de la máquina") : null, ...extras];
      } else body = [el("h4", {}, `¿De a cuánto sube ${unit}?`), quickOnes, el("label", {class: "tr-field"}, "Otro salto, en kg", other),
        el("p", {class: "muted"}, "Pon el más parecido. Si después anotas otro peso, Pulsar lo aprende."), ...extras];
      const others = fam ? Object.keys(w.e || {}).filter(k => k !== key && familyOf(k) === fam && w.e[k].saltos?.[gym] != null).length : 0;
      const rest = others ? ` ${others === 1 ? "Uno tiene pesos propios y no cambia." : `${others} tienen pesos propios y no cambian.`}` : "";
      stepBox.replaceChildren(...[el("h4", {}, "Pesos"),
        gyms.length > 1 ? el("div", {class: "tr-row tr-chips"}, gyms.map(g => button(label(g) || "Sin nombre", () => { gym = g; panel = ""; asList = hasList(); paintStep(); if (first) paintBefore(); }, g === gym ? "is-on" : ""))) : null,
        fam && !every ? el("div", {class: "seg ld-how", role: "group", "aria-label": "Para quién valen estos pesos"},
          button(`Todas las ${kin}`, () => move(true), "", {"aria-pressed": String(isJoint())}), button("Solo este", () => move(false), "", {"aria-pressed": String(!isJoint())})) : null,
        fam ? el("p", {class: "muted ld-who"}, isJoint() ? `Lo que cambies aquí vale para todas las ${kin}${where(gym)}.${rest}` : `Lo que cambies aquí es solo de este ejercicio${label(gym) ? ` en ${label(gym)}` : ""}.`) : null,
        el("div", {class: "seg ld-how", role: "group", "aria-label": "Cómo decir los pesos"}, seg("Los pesos", true), seg("El salto", false)), copyBox(), ...body].filter(Boolean));
      count();
    };

    // --- guardar
    const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
    const merge = (old, add) => {  // lo mismo que pesos._joined, para verlo en el acto
      const out = {...old, ...add};
      for (const part of ["saltos", "extras", "tope", "antes_en"]) out[part] = Object.fromEntries(Object.entries({...(old[part] || {}), ...(add[part] || {})}).filter(([, v]) => v !== null && v !== false));
      return out;
    };
    const store = () => {
      const entry = {lados: two ? 2 : 1, saltos: {}, extras: {}, tope: {}}, general = {saltos: {}, extras: {}, tope: {}}, touched = new Set();
      const now_ = {};  // cómo se cuenta lo de antes, en cada gimnasio que cambia
      if (two && !every && !first) {
        entry.antes = before || "peso";
        if (wrote && G().u[key]?.[asks]) { entry.antes_en = {[asks]: entry.antes}; now_[asks] = [...wrote, entry.antes]; }
      } else if (two && !every) for (const g of Object.keys(seen)) {
        const how = fixed[g] || fixed[follow(g)];
        if (how && how !== seen[g][2]) { (entry.antes_en ||= {})[g] = how; now_[g] = [seen[g][0], seen[g][1], how]; }
      }
      for (const g of gyms) {
        const d = at(g), out = d === ours ? general : entry, list = listAt(g), fresh = d === mine && fam && joint[g] === false && !alone(g);
        let v = d.steps[g] ?? null;
        if (fresh && v === null && list.length > 1) v = list;
        if (Array.isArray(v) && v.length < 2) v = null;  // con uno solo no se sabe nada
        if (!same(v, d.from.saltos?.[g])) out.saltos[g] = v;
        if (stacked && (d.plus[g] || d.edited[g] || fresh)) out.extras[g] = plusAt(g);
        if (topAt(g) !== !!d.from.tope?.[g]) out.tope[g] = topAt(g);
        if (g in out.saltos || g in out.extras) touched.add(g);
        if (d === ours && !every && alone(g)) { entry.saltos[g] = entry.extras[g] = null; touched.add(g); }
        for (const k of copies[g] || []) if (list.length > 1 && d === mine) {
          const to = extra[k] ||= {saltos: {}, extras: {}, tope: {}};
          [to.saltos[g], to.extras[g], to.tope[g]] = [list, plusAt(g), topAt(g)];
        }
      }
      if (every) general.lados = entry.lados;
      const lists = Object.fromEntries(gyms.map(g => [g, [listAt(g), plusAt(g)]]));
      if (fam) w[fam] = merge(w[fam] || {}, general);
      if (!every) w.e[key] = merge(w.e[key] || {}, entry);
      const recount = first && now_[now?.gym] ? [seen[now.gym], now_[now.gym]] : null;
      if (Object.keys(now_).length) (w.a ??= {})[key] = {...seen, ...now_};
      for (const [k, e] of Object.entries(extra)) {
        w.e[k] = merge(w.e[k] || {}, e);
        for (const g of Object.keys(e.saltos)) w.k[k][g] = [e.saltos[g], [], e.extras[g]];
      }
      for (const g of touched) for (const k of every ? Object.keys(w.k || {}) : [key, ...(isJoint(g) ? Object.keys(w.k || {}) : [])])
        if (k === key ? stacked : familyOf(k) === fam && w.e[k]?.saltos?.[g] == null && w.k[k][g]) {
          const old = w.k?.[k]?.[g] || [[], [], []], [list, plus] = lists[g];
          ((w.k ??= {})[k] ??= {})[g] = list.length > 1 ? [list, [], plus] : [old[0], old[1], plus];
        }
      const general_ = ["saltos", "extras", "tope"].some(p => Object.keys(general[p]).length) || every;
      (now?.ej || []).filter(x => x.k === key || extra[x.k] || general_ && familyOf(x.k) === fam).forEach(x => reload(x, x.k === key && !first ? entry.antes : undefined, x.k === key ? recount : null));
      close_();
      if (isOpen()) { keepNow(); render(); }
      queue({accion: "iguales", datos: {pesos: {...(general_ && fam ? {[kin]: general} : {}), ...(every ? {} : {ejercicios: {[key]: entry, ...extra}})}}, label: "Guardando tus pesos…"});
      say(general_ && !every ? `Guardado para todas las ${kin}.` : "Guardado. Tus próximos pesos ya lo tienen en cuenta.");
    };
    const extra = {};
    let close_ = () => {};
    paintSides();
    paintStep();
    sheet(name, close => { close_ = close; return [sidesBox, beforeBox, stepBox, save]; }, {cls: "ld-sheet"});
  }
  function reload(x, how, recount) {  // el entrenamiento en curso: las series que faltan pasan a los pesos que existen
    if (x.kind !== "weight_reps") return;
    const double = how === "reps" || how === "uno", fewer = how === "reps" || how === "todo", half = v => v ? Math.max(Math.round(v / 2), 1) : v;
    if (double || fewer) {
      x.prev = (x.prev || []).map(p => [p[0], double && p[1] ? p[1] * 2 : p[1], fewer ? half(p[2]) : p[2], ...p.slice(3)]);
      x.best = null;  // la marca se vuelve a calcular al guardar
    }
    if (recount) {  // se corrigió cómo se contaba «la última vez», si era esa
      const [[kg, reps, was], [, , is]] = recount, twice = h => (h === "reps" || h === "uno" ? 2 : 1), fewer_ = h => (h === "reps" || h === "todo" ? 2 : 1);
      if ((x.prev || []).some(p => p[0] !== "w" && Math.abs(p[1] - kg * twice(was)) < .02 && Math.abs(p[2] - reps / fewer_(was)) <= 1)) {
        x.prev = x.prev.map(p => [p[0], p[1] ? p[1] / twice(was) * twice(is) : p[1], p[2] ? Math.max(Math.round(p[2] * fewer_(was) / fewer_(is)), 1) : p[2], ...p.slice(3)]);
        x.best = null;
      }
    }
    x.ld = sidesOf(x.k);
    x.st = stepOf(x.k, now.gym) || x.st;
    const anchor = (x.prev || []).find(p => p[0] !== "w" && p[1])?.[1] || 0;
    x.s.filter(s => !s.ok && s.pk).forEach(s => {
      s.pk = toStep(double ? s.pk * 2 : s.pk, anchor, stepOf(x.k, now.gym));
      if (fewer) [s.lo, s.hi] = [half(s.lo), half(s.hi)];
    });
  }

  function start(key) {
    const data = G();
    if (!data) return;
    if (key === ".") key = document.querySelector("[data-plan-pick]")?.value || "";
    const begin = () => {
      const plan = data.r[key], gyms = Object.keys(data.g);
      const gym = plan?.g ?? (document.querySelector("[data-gym-to][aria-pressed=true]")?.dataset.gymTo || gyms[0] || "");
      const label = data.g[gym]?.l, hour = new Date().getHours();
      now = {id: `pulsar-${Date.now().toString(36)}-${uid()}`, gym, perfil: window.PulsarPerfil?.() || "", dia: plan?.i ?? null, inicio: Date.now(), quieto: 0, pausa: 0, nota: "",
        titulo: plan?.t || `Entrenamiento de ${hour < 12 ? "la mañana" : hour < 20 ? "la tarde" : "la noche"}${label ? ` (${label})` : ""}`, ej: (plan?.ex || []).map(x => exercise(x, gym))};
      keepNow();
      unlock();
      open();
      if (!now.ej.length) addExercise();
    };
    if (!now) return begin();
    sheet("Ya tienes un entrenamiento en curso", close => [el("p", {}, `«${now.titulo}», con ${plural(doneSets().length, "serie hecha", "series hechas")}.`),
      button("Continuar con ese", () => { close(); open(); }, "tr-main"), button("Descartarlo y empezar el nuevo", () => { close(); begin(); }, "tr-second is-bad")]);
  }

  const doneSets = () => now ? now.ej.flatMap(x => x.s.filter(s => s.ok)) : [];
  const working = () => doneSets().filter(s => s.t !== "w").length;  // las de calentamiento no se cuentan
  const volume = () => now.ej.reduce((t, x) => x.kind === "bodyweight_assisted_reps" ? t : t + x.s.reduce((v, s) => v + (s.ok && s.t !== "w" ? (s.kg || 0) * (s.r || 0) : 0), 0), 0);

  function open() {
    if (!now) return;
    if (!box || !box.isConnected) {
      box = el("section", {class: "tr", role: "dialog", "aria-label": "Entrenamiento", hidden: true});
      host().append(box);
    }
    box.hidden = false;
    html.classList.add("tr-open");
    render();
    awake();
    tick();
  }
  function minimize() {
    if (box) box.hidden = true;
    html.classList.remove("tr-open");
    keepNow();
    awake();
    paintPending();
    tick();
  }

  function render() {
    const at = box.querySelector(".tr-body")?.scrollTop || 0, one = focused(), same = box.classList.contains("is-focus") === one;
    const view = (k, text) => button(text, () => { if (S.vista !== k) { S.vista = k; keepSettings(); render(); } }, "", {"aria-pressed": String(one === (k === "enfoque")), disabled: !now.ej.length});
    box.classList.toggle("is-focus", one);
    box.replaceChildren(
      el("header", {class: "tr-top"}, el("button", {type: "button", class: "tr-icon", "aria-label": "Minimizar", onclick: minimize}, svg(ICON.down)),
        el("div", {class: "seg tr-view", role: "group", "aria-label": "Cómo ver tu entrenamiento"}, view("lista", "Lista"), view("enfoque", "Enfoque")),
        button("Terminar", finish, "tr-end")),
      el("div", {class: "tr-under"}, el("button", {type: "button", class: "tr-time", "aria-label": "Duración", onclick: editTime}, el("b", {"data-elapsed": ""}, clock(elapsed())), el("small", {"data-totals": ""})),
        el("button", {type: "button", class: "tr-icon", "aria-label": "Reloj", onclick: openClock}, svg(ICON.clock)),
        el("button", {type: "button", class: "tr-icon", "aria-label": "Sonido, descansos y pantalla", onclick: openSettings}, svg(ICON.gear))),
      one ? el("div", {class: "tr-body", "data-focus": ""}) : el("div", {class: "tr-body"}, el("input", {class: "tr-title", value: now.titulo, "aria-label": "Nombre del entrenamiento", maxlength: 100, oninput: e => { now.titulo = e.target.value; keep(); }}),
        el("div", {"data-list": ""}, now.ej.map(card)),
        button("Agregar ejercicio", addExercise, "tr-main tr-add"), button("Descartar entrenamiento", discard, "tr-second is-bad")),
      el("footer", {class: "tr-foot"}, el("div", {class: "tr-rest", hidden: true, "data-rest": ""}, el("i", {"data-bar": ""}), button("−15", () => moreRest(-15)), el("b", {"data-left": ""}), button("+15", () => moreRest(15)),
        button("Omitir", stopRest, "tr-skip")), one ? el("div", {class: "en-go", "data-go": ""}) : null));
    if (one) paintFocus();
    if (same) box.querySelector(".tr-body").scrollTop = at;
    totals();
    tick();
  }
  const redraw = x => {
    const old = box?.querySelector(`[data-ex="${x.id}"]`);
    if (focused() && box) paintFocus();
    else if (old) old.replaceWith(card(x));
    totals();
    keep();
  };
  function totals() {
    const face_ = box?.querySelector("[data-totals]");
    if (!face_) return;
    const n = working(), v = Math.round(volume());
    face_.textContent = `${focused() ? `Ejercicio ${now.ej.indexOf(where()[0]) + 1} de ${now.ej.length} · ` : ""}${plural(n, "serie", "series")}${v ? ` · ${v.toLocaleString("es-CL")} kg` : ""}`;
  }

  function card(x) {
    const fields = fieldsOf(x), pair = x.ss !== null ? "ABCDEFGH"[x.ss % 8] : "";
    let n = 0;
    const rows = x.s.map((s, i) => setRow(x, s, i, s.t === "n" ? ++n : (s.t === "f" ? (++n, LETTER.f) : LETTER[s.t])));
    return el("article", {class: "tr-card", "data-ex": x.id, "data-pair": pair || null},
      el("header", {}, faceOf(x), el("div", {}, el("b", {}, x.n), el("small", {}, [pair ? `Superserie ${pair}` : "", each(x), x.goal].filter(Boolean).join(" · "))),
        el("button", {type: "button", class: "tr-icon", "aria-label": `Opciones de ${x.n}`, onclick: () => menu(x)}, svg(ICON.more))),
      el("input", {class: "tr-note", value: x.nota, placeholder: "Agregar una nota", "aria-label": `Nota de ${x.n}`, maxlength: 500, oninput: e => { x.nota = e.target.value; keep(); }}),
      el("div", {class: "tr-line"}, button(`Descanso: ${x.r ? clock(x.r) : "apagado"}`, () => editRest(x), "tr-link"),
        x.why ? button("Por qué estos pesos", () => sheet(x.n, () => el("p", {}, x.why)), "tr-link") : null),
      el("div", {class: `tr-sets f${fields.length}${S.rpe ? " has-rpe" : ""}`, role: "table", "aria-label": `Series de ${x.n}`},
        el("div", {class: "tr-head", role: "row"}, el("span", {}, "Serie"), el("span", {}, "Anterior"), fields.map(f => el("span", {}, HEAD[f](x))), S.rpe ? el("span", {}, "RPE") : null, el("span", {"aria-label": "Hecha"}, "✓")), rows),
      button("+ Agregar serie", () => oneMore(x), "tr-more"));
  }
  function oneMore(x) {  // las que quieras: no hay tope
    const last = x.s.at(-1);
    x.s.push(blank("n", last ? {pk: last.kg ?? last.pk, lo: last.lo, hi: last.hi, ps: last.s ?? last.ps, pm: last.m ?? last.pm} : {}));
    redraw(x);
  }

  // Enfoque: un ejercicio y una serie a la vez, en grande. Es lo mismo que la lista (los mismos datos, en ``now``), visto de cerca.
  const focused = () => S.vista !== "lista" && Boolean(now?.ej.length);
  const openSet = x => x.s.findIndex(s => !s.ok);
  const where = () => {  // [el ejercicio, el número de la serie] que se ven: lo que tocaste o, si no, lo primero que falta
    let x = now.ej.find(y => y.id === now.en?.[0]), i = x ? now.en[1] : null;
    x ||= now.ej.find(y => openSet(y) >= 0) || now.ej.at(-1);
    if (i === null || !x.s[i]) i = openSet(x) >= 0 ? openSet(x) : x.s.length - 1;
    return [x, i];
  };
  const look = (x, i = null) => { now.en = [x.id, i]; keep(); paintFocus(); totals(); box.querySelector(".tr-body").scrollTop = 0; };
  const pictures = new Map();
  const pictureOf = x => {  // como las figuras de la lista: se crea una vez, para que no parpadee
    const key = `${x.id} ${x.im}`;
    if (!pictures.has(key)) {
      const img = x.im ? el("img", {src: x.im, alt: "", referrerpolicy: "no-referrer"}) : svg(ICON.none);
      if (x.im) img.addEventListener("error", () => img.replaceWith(svg(ICON.none)));
      pictures.set(key, el("div", {class: "en-pic"}, img));
    }
    return pictures.get(key);
  };
  const barOf = x => S.barras[x.k] ?? (/\bEZ\b/i.test(x.n) ? 10 : S.discos.barra);
  const UNIT = {kg: x => x.kind === "bodyweight_reps" ? "Kilos extra" : x.kind === "bodyweight_assisted_reps" ? "Kilos de ayuda" : "Kilos", r: () => "Repeticiones", s: () => "Tiempo", km: () => "Kilómetros", m: () => "Metros"};
  const valueOf = (x, s, i, f) => s.ok ? s[f === "km" ? "m" : f] : fill(x, s, i)[f === "km" ? "m" : f];
  const written = (v, f) => v === null || v === undefined ? "" : f === "s" ? clock(v) : f === "km" ? show(v / 1000) : show(v);
  function bump(x, s, i, f, by) {
    const was = valueOf(x, s, i, f), step = gridOf(x) || (isHand(x.k) ? 2 : 2.5);
    if (f === "kg" && Array.isArray(step)) s.kg = by > 0 ? step.find(v => v > (was ?? 0) + .01) ?? was : step.findLast(v => v < (was ?? 0) - .01) ?? was;
    else if (f === "kg") s.kg = Math.max(was === null ? (by > 0 ? step : 0) : tidy(was + by * step, was, step), 0);
    else if (f === "r") s.r = was === null ? s.lo || 1 : Math.max(was + by, 1);
    else if (f === "s") s.s = Math.max((was || 0) + by * 5, 5);
    else s.m = Math.max((was || 0) + by * (f === "km" ? 100 : 5), 0);
  }
  function under(x, s, i, f) {  // la línea chica bajo cada número
    const p = prevOf(x, i) || [], v = valueOf(x, s, i, f);
    if (f === "kg") {
      if (v && x.ld === 2) return `${show(v / 2)} kg ${isHand(x.k) ? "en cada mano" : "por lado"}`;
      if (v && x.kind === "weight_reps" && G()?.x.find(r => r[0] === x.k)?.[3] === "Barra") {
        const {used, rest} = discs(v, barOf(x));
        if (rest >= 0) return used.length ? `Por lado: ${used.map(show).join(" + ")}` : "Solo la barra";
      }
      return p[1] ? `La última vez: ${show(p[1])}` : v || x.kind !== "weight_reps" ? "" : s.t === "w" ? "Uno liviano" : "Elige con cuánto partir";
    }
    if (f === "r") return [s.lo && s.lo !== s.hi ? `Meta ${s.lo}–${s.hi}` : "", p[2] ? `${s.lo && s.lo !== s.hi ? "antes" : "La última vez:"} ${p[2]}` : ""].filter(Boolean).join(" · ");
    const was = f === "s" ? p[3] : p[4];
    return was ? `La última vez: ${written(was, f)}` : "";
  }
  function cheer(x, s, i) {  // cuánto falta para superar la última vez, con lo que está puesto ahora
    const p = prevOf(x, i);
    if (!p || s.t === "w" || s.t === "d") return "";
    const kg = valueOf(x, s, i, "kg") || 0, r = valueOf(x, s, i, "r") || 0, time = valueOf(x, s, i, "s") || 0;
    if (x.kind === "duration" || x.kind === "weight_duration") return p[3] && kg >= (p[1] || 0) ? s.ok ? time > p[3] ? `Superaste tu última vez por ${clock(time - p[3])}` : "" : `Con más de ${clock(p[3])} superas tu última vez` : "";
    if (!p[2] || !["weight_reps", "bodyweight_reps", "reps_only"].includes(x.kind)) return "";
    const more = kg - (p[1] || 0);
    if (more > .01) return `${show(more)} kg más que la última vez`;
    if (more < -.01) return "";
    return s.ok ? r > p[2] ? `Superaste tu última vez por ${plural(r - p[2], "repetición", "repeticiones")}` : "" : `Con ${Math.max(r, p[2] + 1)} superas tu última vez`;
  }
  function paintFocus() {
    const body = box.querySelector("[data-focus]"), go = box.querySelector("[data-go]");
    if (!body || !go) return;
    const [x, i] = where(), s = x.s[i], at = now.ej.indexOf(x), pair = x.ss !== null ? `Superserie ${"ABCDEFGH"[x.ss % 8]}` : "", name = `serie ${i + 1} de ${x.n}`;
    const part = G()?.x.find(r => r[0] === x.k)?.[10] || "", left_ = now.ej.some(y => openSet(y) >= 0);
    const near = by => now.ej[at + by] ? el("button", {type: "button", class: `en-side ${by < 0 ? "is-back" : "is-next"}`, "aria-label": `${by < 0 ? "Anterior" : "Siguiente"}: ${now.ej[at + by].n}`, onclick: () => look(now.ej[at + by])}, svg(by < 0 ? ICON.back : ICON.next)) : null;
    let n = 0, warm_ = 0;
    const boxes = x.s.map((y, k) => {
      const label = {w: "Calent.", d: "Drop", f: "Fallo", n: "Serie"}[y.t], count = y.t === "w" ? ++warm_ : ++n, main = fieldsOf(x).at(-1);
      return el("button", {type: "button", class: `en-set t-${y.t}${y.ok ? " is-ok" : ""}${k === i ? " is-on" : ""}`, "aria-pressed": String(k === i), onclick: () => k === i ? editType(x, i) : look(x, k),
        "aria-label": `${TYPE[y.t][0]} ${count}${y.ok ? `, hecha: ${said(x, [y.t, y.kg, y.r, y.s, y.m])}` : ""}`}, y.ok ? svg(ICON.check) : el("small", {}, label), el("b", {}, y.ok ? written(y[main === "km" ? "m" : main], main) : String(count)));
    });
    const notes = {}, win = el("p", {class: "en-win"});
    const refresh = () => {
      for (const f of fieldsOf(x)) notes[f].textContent = under(x, s, i, f);
      const text = cheer(x, s, i);
      win.replaceChildren(...(text ? [svg(ICON.star), text] : []));
    };
    const cell = f => {
      const input = el("input", {type: "text", inputmode: f === "r" ? "numeric" : f === "s" ? "text" : "decimal", value: written(valueOf(x, s, i, f), f), placeholder: hint(x, s, f, i) || "–", autocomplete: "off", "aria-label": `${UNIT[f](x)}, ${name}`, "data-f": f,
        onfocus: e => e.target.select(), onkeydown: e => { if (e.key === "Enter") e.target.blur(); }, oninput: e => {
          const v = f === "s" ? seconds(e.target.value) : number(e.target.value);
          if (f === "km") s.m = v === null ? null : v * 1000; else s[f] = f === "r" && v !== null ? Math.round(v) : v;
          fit(input);
          refresh();
          keep();
          if (s.ok) totals();
        }});
      const fit = node => node.classList.toggle("is-long", node.value.length > 4 || !node.value && node.placeholder.length > 3);
      const turn = (by, icon, text) => el("button", {type: "button", "aria-label": `${text} ${UNIT[f](x).toLowerCase()}`, onclick: () => {
        bump(x, s, i, f, by);
        input.value = written(valueOf(x, s, i, f), f);
        fit(input);
        refresh();
        keep();
        if (s.ok) totals();
      }}, svg(icon));
      fit(input);
      notes[f] = f === "kg" ? button("", () => (x.kind === "weight_reps" ? x.ld === 2 ? openLoad(x.k) : plates(x) : null), "en-note") : el("span", {class: "en-note"});
      return el("div", {class: "en-cell"}, el("small", {}, UNIT[f](x)), el("p", {}, turn(-1, ICON.less, "Menos"), input, turn(1, ICON.plus, "Más")), notes[f],
        f === "s" && x.kind !== "distance_duration" ? el("button", {type: "button", class: "en-hold", onclick: () => hold(x, s)}, svg(ICON.play), "Cronometrar") : null);
    };
    const cost = () => {  // el RPE de siempre, hasta 10, a un toque
      const text = el("small", {}), row = el("div", {class: "en-rpe"});
      const paint = () => {
        const on = RPE.find(([v]) => v === s.rpe);
        text.textContent = on ? on[1] : "opcional";
        row.replaceChildren(...RPE.map(([v, said_]) => button(show(v), () => { s.rpe = s.rpe === v ? null : v; keep(); paint(); }, s.rpe === v ? "is-on" : "", {"aria-pressed": String(s.rpe === v), "aria-label": `RPE ${show(v)}: ${said_}`})));
      };
      paint();
      return el("section", {class: "en-card en-cost"}, el("p", {}, el("b", {}, "RPE"), text), row);
    };
    body.replaceChildren(
      el("div", {class: "en-bar"}, now.ej.map((y, k) => el("button", {type: "button", "aria-label": `Ejercicio ${k + 1}: ${y.n}, ${y.s.filter(z => z.ok).length} de ${y.s.length} series`, "aria-current": k === at ? "step" : null, onclick: () => look(y)},
        el("i", {}, el("u", {style: `width:${y.s.filter(z => z.ok).length / y.s.length * 100}%`}))))),
      el("div", {class: "en-top"}, pictureOf(x), near(-1), near(1), el("button", {type: "button", class: "en-menu", "aria-label": `Opciones de ${x.n}`, onclick: () => menu(x)}, svg(ICON.more))),
      el("h2", {class: "en-name"}, x.n), el("p", {class: "en-part"}, [part, pair, x.goal].filter(Boolean).join(" · ")),
      ...[x.nota ? el("p", {class: "en-nota"}, x.nota) : null].filter(Boolean),
      el("div", {class: "en-sets"}, boxes, el("button", {type: "button", class: "en-set en-add", "aria-label": "Agregar una serie", onclick: () => oneMore(x)}, svg(ICON.plus))),
      el("section", {class: `en-card en-num f${fieldsOf(x).length}`}, fieldsOf(x).map(cell)),
      ...[S.rpe && s.t !== "w" ? cost() : null].filter(Boolean), win,
      el("div", {class: "en-links"}, button(TYPE[s.t][0], () => editType(x, i), "tr-link"), button(`Descanso: ${x.r ? clock(x.r) : "apagado"}`, () => editRest(x), "tr-link"),
        x.why ? button("Por qué este peso", () => sheet(x.n, () => el("p", {}, x.why)), "tr-link") : null));
    refresh();
    go.replaceChildren(...(s.ok ? [button(left_ ? "Seguir" : "Terminar entrenamiento", () => {
      if (!left_) return finish();
      const next = nextSet(x);
      if (next) look(next.x);
    }, "tr-main"), button("Desmarcar esta serie", () => tickSet(x, s, i), "tr-link")] : [button(s.t === "w" ? "Calentamiento listo" : "Serie lista", () => tickSet(x, s, i), "tr-main")]));
    if (!body.dataset.swipe) {  // deslizar sobre la figura pasa al ejercicio de al lado
      body.dataset.swipe = "1";
      let from = null;
      body.addEventListener("touchstart", e => { from = e.target.closest(".en-top") && e.touches.length === 1 ? [e.touches[0].clientX, e.touches[0].clientY] : null; }, {passive: true});
      body.addEventListener("touchend", e => {
        if (!from) return;
        const dx = e.changedTouches[0].clientX - from[0], dy = e.changedTouches[0].clientY - from[1], to = now?.ej[now.ej.indexOf(where()[0]) + (dx < 0 ? 1 : -1)];
        from = null;
        if (to && Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) look(to);
      }, {passive: true});
    }
  }

  // un ejercicio nuevo o una serie de más no tienen con qué compararse: se propone lo de la serie que acabas de hacer
  const carried = (x, i, f = "kg") => x.s.slice(0, i).findLast(y => y.ok && y[f] && (y.t === "w") === (x.s[i].t === "w"))?.[f] ?? null;
  const hint = (x, s, f, i) => {  // lo que te toca, en gris; si no hay meta, lo de la última vez
    const p = prevOf(x, i) || [];
    if (f === "kg") return show(s.pk ?? p[1] ?? carried(x, i));
    if (f === "r") return s.lo ? (s.lo === s.hi ? show(s.lo) : `${s.lo}–${s.hi}`) : show(p[2] ?? null);
    if (f === "s") return s.ps || p[3] ? clock(s.ps || p[3]) : "";
    if (f === "km") return s.pm || p[4] ? show((s.pm || p[4]) / 1000) : "";
    return show(s.pm ?? p[4] ?? null);
  };
  const shown = (s, f) => f === "s" ? (s.s ? clock(s.s) : "") : f === "km" ? (s.m ? show(s.m / 1000) : "") : show(s[f]);

  function setRow(x, s, i, mark) {
    const fields = fieldsOf(x), p = prevOf(x, i), name = `serie ${i + 1} de ${x.n}`;
    const inputs = fields.map(f => el("input", {type: "text", inputmode: f === "r" ? "numeric" : f === "s" ? "text" : "decimal", value: shown(s, f), placeholder: hint(x, s, f, i) || "–", autocomplete: "off",
      "aria-label": `${HEAD[f](x)}, ${name}`, "data-f": f, onfocus: e => e.target.select(), oninput: e => {
        const v = f === "s" ? seconds(e.target.value) : number(e.target.value);
        if (f === "km") s.m = v === null ? null : v * 1000; else s[f] = f === "r" && v !== null ? Math.round(v) : v;
        keep();
        if (s.ok) totals();
      }, onkeydown: e => { if (e.key === "Enter") e.target.blur(); }}));
    const timed = fields.includes("s") && x.kind !== "distance_duration";
    return el("div", {class: `tr-set${s.ok ? " is-ok" : ""} t-${s.t}`, role: "row"},
      el("button", {type: "button", class: "tr-mark", "aria-label": `Tipo de la ${name}: ${TYPE[s.t][0]}`, onclick: () => editType(x, i)}, String(mark)),
      el("button", {type: "button", class: "tr-prev", "aria-label": `Copiar lo anterior en la ${name}: ${said(x, p)}`, disabled: !p, onclick: () => {
        [s.kg, s.r, s.s, s.m] = [p[1], p[2], p[3], p[4]];
        redraw(x);
      }}, said(x, p)),
      timed ? [...inputs.slice(0, -1), el("span", {class: "tr-hold"}, inputs.at(-1), el("button", {type: "button", "aria-label": `Cronometrar la ${name}`, onclick: () => hold(x, s)}, svg(ICON.play)))] : inputs,
      S.rpe ? el("button", {type: "button", class: "tr-rpe", "aria-label": `RPE de la ${name}`, disabled: s.t === "w", onclick: () => editRpe(x, s)}, s.t === "w" ? "" : s.rpe ? show(s.rpe) : "–") : null,
      el("button", {type: "button", class: "tr-ok", "aria-pressed": String(s.ok), "aria-label": `${s.ok ? "Desmarcar" : "Marcar"} la ${name}`, onclick: () => tickSet(x, s, i)}, svg(ICON.check)));
  }

  const estimate = (kg, r) => r === 1 ? kg : kg * (1 + r / 30);
  function fill(x, s, i) {  // lo que dejaste en blanco: la meta o lo de la última vez. Si la meta es un rango y nunca lo hiciste, la primera vez las repeticiones las dices tú.
    const p = prevOf(x, i) || [], has = f => fieldsOf(x).includes(f), was = p[2] ?? carried(x, i, "r");
    return {kg: s.kg ?? (has("kg") ? s.pk ?? p[1] ?? carried(x, i) : null), s: s.s ?? (has("s") ? s.ps ?? p[3] ?? null : null),
      r: s.r ?? (!has("r") ? null : s.lo && s.lo === s.hi ? s.lo : was ? Math.min(Math.max(was, s.lo || 0), s.hi || was) : null),
      m: s.m ?? (has("km") || has("m") ? s.pm ?? p[4] ?? null : null)};
  }
  function tickSet(x, s, i) {
    if (s.ok) {
      s.ok = false;
      s.pr = "";
      if (focused()) now.en = [x.id, i];
      redraw(x);
      return;
    }
    const fields = fieldsOf(x), {kg, r: reps, s: time, m: meters} = fill(x, s, i);
    const field = f => (focused() ? box.querySelector("[data-focus]") : box.querySelector(`[data-ex="${x.id}"] .tr-sets`)?.children[i + 1])?.querySelector(`[data-f=${f}]`);
    if (!(reps || time || meters)) {
      say(fields.includes("r") ? "Anota cuántas repeticiones hiciste." : "Anota cuánto hiciste.");
      return field(fields.at(-1))?.focus();
    }
    if (x.kind === "weight_reps" && kg === null) {
      say("Anota con cuánto peso.");
      return field("kg")?.focus();
    }
    Object.assign(s, {kg, r: reps, s: time, m: meters, ok: true});
    if (s.t !== "w" && s.kg && s.r && x.best && x.kind === "weight_reps") {  // ¿récord? contra tu historial en este gimnasio y lo de hoy
      const before = x.s.filter(y => y.ok && y !== s && y.t !== "w" && y.kg && y.r);
      const topKg = Math.max(x.best[0], ...before.map(y => y.kg)), topE = Math.max(x.best[1], ...before.map(y => estimate(y.kg, y.r)));
      s.pr = s.kg > topKg ? "Récord de peso" : s.r <= 12 && estimate(s.kg, s.r) > topE * 1.001 ? "Récord de fuerza" : "";
      if (s.pr) say(`${s.pr} en ${x.n}: ${show(s.kg)} kg × ${s.r}`, 5000);
    }
    const next = nextSet(x);
    if (focused()) now.en = next ? [next.x.id, null] : [x.id, i];
    redraw(x);
    keepNow();
    if (!S.auto || !x.r) return;
    if (x.ss !== null && next && next.x !== x && next.x.ss === x.ss) {  // superserie: se pasa al otro sin descansar
      box.querySelector(`[data-ex="${next.x.id}"]`)?.scrollIntoView({block: "center", behavior: "smooth"});
      return;
    }
    if (next) startRest(s.t === "w" ? Math.min(x.r, 60) : x.r, `Sigue: ${next.x.n}${next.text ? `, ${next.text}` : ""}`);
  }
  function nextSet(x) {  // la que viene: en una superserie, la del compañero que va más atrás; si no, la siguiente de este ejercicio o del próximo
    const open_ = y => y.s.findIndex(s => !s.ok), done = y => y.s.filter(s => s.ok).length;
    const mates = x.ss !== null ? now.ej.filter(y => y.ss === x.ss && open_(y) >= 0) : [];
    const mate = mates.filter(y => y !== x).sort((a, b) => done(a) - done(b))[0];
    const at = now.ej.indexOf(x);
    const target = mate && done(mate) < done(x) ? mate : mates.length ? mates[0] : open_(x) >= 0 ? x : [...now.ej.slice(at + 1), ...now.ej.slice(0, at)].find(y => open_(y) >= 0);
    if (!target) return null;
    const s = target.s[open_(target)], i = open_(target), kg = s.kg ?? s.pk;
    return {x: target, text: [kg ? `${show(kg)} kg` : "", hint(target, s, "r", i)].filter(Boolean).join(" × ")};
  }

  function editType(x, i) {
    const s = x.s[i];
    sheet("Tipo de serie", close => [choices(Object.entries(TYPE).map(([k, [text, said_]]) => ({k, text, said: said_, on: s.t === k})), c => {
      s.t = c.k;
      if (c.k === "w") s.rpe = null;
      if (c.k === "f") s.rpe = 10;
      close();
      redraw(x);
    }), button("Eliminar serie", () => { x.s.splice(i, 1); close(); if (x.s.length) redraw(x); else removeExercise(x); }, "tr-second is-bad")]);
  }
  function editRpe(x, s) {
    sheet("¿Cuánto te costó?", close => [el("p", {class: "tr-fine"}, "El RPE dice cuántas repeticiones más podrías haber hecho."),
      choices(RPE.map(([v, text]) => ({v, text: show(v), said: text, on: s.rpe === v})), c => { s.rpe = s.rpe === c.v ? null : c.v; close(); redraw(x); }),
      s.rpe ? button("Quitar el RPE", () => { s.rpe = null; close(); redraw(x); }, "tr-second") : null], {cls: "is-grid"});
  }
  function editRest(x) {
    const times = [0, 30, 45, 60, 75, 90, 105, 120, 150, 180, 210, 240, 270, 300, 360];
    sheet(`Descanso en ${x.n}`, close => [choices(times.map(v => ({v, text: v ? clock(v) : "Apagado", on: x.r === v})), c => {
      x.r = c.v;
      S.descansos[x.k] = c.v;  // se recuerda para la próxima vez
      keepSettings();
      close();
      redraw(x);
    })], {cls: "is-grid"});
  }
  function hold(x, s) {  // un ejercicio que se aguanta: cuenta hasta que lo detienes
    const began = Date.now() + 3000, goal = s.ps || 0;
    let rang = false;
    unlock();
    const face_ = el("p", {class: "tr-big"}, "3");
    const run = setInterval(() => {
      const t = (Date.now() - began) / 1000;
      face_.textContent = t < 0 ? String(Math.ceil(-t)) : clock(t);
      if (goal && t >= goal && !rang) { rang = true; ring(); }
    }, 200);
    sheet(x.n, close => [face_, goal ? el("p", {class: "tr-fine"}, `Meta: ${clock(goal)}`) : null, button("Detener y anotar", () => {
      s.s = Math.max(Math.round((Date.now() - began) / 1000), 1);
      s.ok = false;
      close();
      tickSet(x, s, x.s.indexOf(s));
    }, "tr-main")], {onclose: () => clearInterval(run)});
  }

  function menu(x) {
    const weighted = fieldsOf(x).includes("kg") && x.kind === "weight_reps";
    const go = (text, run, said_ = "", bad = false) => ({text, said: said_, run, bad});
    sheet(x.n, close => choices([
      now.ej.length > 1 && go("Reordenar ejercicios", () => sorter("Reordenar ejercicios", now.ej.map(y => y.n), order => { now.ej = order.map(i => now.ej[i]); keep(); render(); })),
      go("Sustituir por otro", () => replace(x)),
      now.ej.length > 1 && (x.ss === null ? go("Hacer superserie", () => pairUp(x), "Alternar con otro ejercicio, sin descanso entre medio") : go("Quitar de la superserie", () => unpair(x))),
      focused() && go(x.nota ? "Cambiar la nota" : "Agregar una nota", () => noteOf(x), x.nota),
      weighted && go("Unilateral y salto de peso", () => openLoad(x.k), [x.ld === 2 ? "Anotas los dos lados sumados" : "", x.st && !Array.isArray(x.st) ? `De a ${show(x.st)} kg` : ""].filter(Boolean).join(" · ")),
      weighted && go("Agregar calentamiento", () => warm(x), "40% y 60% del peso de trabajo"),
      weighted && go("Calculadora de discos", () => plates(x), "Qué poner a cada lado de la barra"),
      focused() && go("Agregar otro ejercicio", addExercise, "Queda al final"),
      go("Quitar ejercicio", () => removeExercise(x), "", true),
      focused() && go("Descartar entrenamiento", discard, "", true)].filter(Boolean), c => { close(); c.run(); }));
  }
  function noteOf(x) {
    const text = el("textarea", {rows: 3, maxlength: 500, placeholder: "Agregar una nota", "aria-label": `Nota de ${x.n}`}, x.nota);
    sheet(`Nota de ${x.n}`, close => [text, button("Guardar", () => { x.nota = text.value.trim(); close(); redraw(x); }, "tr-main")]);
  }
  function removeExercise(x) {
    const at = now.ej.indexOf(x);
    unpair(x, false);
    now.ej.splice(at, 1);
    if (now.ej.length) now.en = [now.ej[Math.min(at, now.ej.length - 1)].id, null];
    keep();
    render();
  }
  function pairUp(x) {
    sheet(`Superserie con ${x.n}`, close => choices(now.ej.filter(y => y !== x).map(y => ({y, text: y.n, said: y.ss !== null ? `Superserie ${"ABCDEFGH"[y.ss % 8]}` : ""})), ({y}) => {
      const used = now.ej.map(z => z.ss).filter(v => v !== null);
      x.ss = y.ss ?? [0, 1, 2, 3, 4, 5, 6, 7].find(v => !used.includes(v)) ?? 0;
      y.ss = x.ss;
      const rest = now.ej.filter(z => z !== x);  // quedan uno al lado del otro
      rest.splice(rest.indexOf(y) + (now.ej.indexOf(x) < now.ej.indexOf(y) ? 0 : 1), 0, x);
      now.ej = rest;
      close();
      keep();
      render();
    }));
  }
  function unpair(x, draw = true) {
    const pair = x.ss, others = now.ej.filter(y => y !== x && y.ss === pair);
    x.ss = null;
    if (pair !== null && others.length === 1) others[0].ss = null;
    keep();
    if (draw) render();
  }
  const workWeight = x => Math.max(0, ...x.s.filter(s => s.t !== "w").map(s => s.kg ?? s.pk ?? 0));
  function warm(x) {
    const top = workWeight(x);
    if (!top) return say("Primero anota con cuánto peso vas a trabajar.");
    const step = gridOf(x), round = v => step ? toStep(v, top, step) : Math.round(v / 2.5) * 2.5;
    x.s = [...[[.4, 8], [.6, 5]].map(([part, r]) => blank("w", {pk: round(top * part), lo: r, hi: r})).filter(s => s.pk > 0 && s.pk < top), ...x.s.filter(s => s.t !== "w" || s.ok)];
    redraw(x);
  }
  function discs(total, bar) {  // qué poner a cada lado; ``rest``: lo que no se alcanza a completar (negativo: pesa menos que la barra)
    let side = (total - bar) / 2;
    const used = [];
    for (const p of [25, 20, 15, 10, 5, 2.5, 1.25]) while (side >= p - .001) { used.push(p); side -= p; }
    return {used, rest: side};
  }
  function plates(x) {
    const target = el("input", {type: "text", inputmode: "decimal", value: show(workWeight(x)) || "", "aria-label": "Peso total", oninput: () => paint()});
    const result = el("div", {class: "tr-plates"}), bars = el("div", {class: "tr-row tr-chips"});
    const paint = () => {
      bars.replaceChildren(...[20, 15, 10, 7.5, 0].map(v => button(v ? `Barra ${show(v)}` : "Sin barra", () => { S.barras[x.k] = S.discos.barra = v; keepSettings(); paint(); if (focused()) paintFocus(); }, barOf(x) === v ? "is-on" : "")));
      const bar = barOf(x), {used, rest: side} = discs(number(target.value) || 0, bar);
      if (side < 0) return result.replaceChildren(el("p", {}, "Ese peso es menor que la barra."));
      const total = bar + 2 * used.reduce((a, b) => a + b, 0);
      result.replaceChildren(used.length ? el("ul", {"aria-label": "Discos a cada lado"}, used.map(p => el("li", {style: `--p:${36 + p * 2.2}px`}, show(p)))) : el("p", {}, "Solo la barra."),
        el("p", {}, side > .01 ? `Lo más cerca que se puede es ${show(total)} kg.` : "A cada lado."));
    };
    paint();
    sheet("Calculadora de discos", () => [el("label", {class: "tr-field"}, "Peso total, en kg", target), bars, result]);
  }

  function addExercise() {
    window.PulsarBuscar?.({gym: now.gym, title: "Agregar ejercicio", cardio: true, create: true, take: row => {
      now.ej.push(fromList(row, now.gym));
      keepNow();
      render();
      if (focused() && now.ej.length > 1) say(`${now.ej.at(-1).n} quedó al final.`);
      box.querySelector(".tr-card:last-of-type")?.scrollIntoView({block: "center"});
    }});
  }
  function replace(x) {
    window.PulsarBuscar?.({gym: now.gym, title: `En vez de ${x.n}`, group: G().x.find(r => r[0] === x.k)?.[2] || "", like: x.k, cardio: true, create: true, take: row => {
      const fresh = {...fromList(row, now.gym), ss: x.ss};
      now.ej[now.ej.indexOf(x)] = fresh;
      now.en = [fresh.id, null];
      keepNow();
      render();
    }});
  }

  function editTime() {
    const paused = now.pausa > 0;
    const mins = el("input", {type: "text", inputmode: "numeric", value: String(Math.round(elapsed() / 60)), "aria-label": "Duración en minutos"});
    sheet("Duración", close => [el("p", {class: "tr-big"}, clock(elapsed())),
      button(paused ? "Reanudar" : "Pausar", () => {
        if (paused) { now.quieto += Date.now() - now.pausa; now.pausa = 0; } else now.pausa = Date.now();
        keepNow(); close(); tick();
      }, "tr-main"),
      el("label", {class: "tr-field"}, "Corregir, en minutos", mins),
      button("Guardar la corrección", () => {
        const m = number(mins.value);
        if (m === null || m > 720) return say("Escribe los minutos, hasta 720.");
        now.inicio = (now.pausa || Date.now()) - now.quieto - m * 60000;
        keepNow(); close(); tick();
      }, "tr-second")]);
  }
  function discard() {
    const n = doneSets().length;
    sheet("¿Descartar este entrenamiento?", close => [el("p", {}, n ? `Se pierden ${plural(n, "serie que ya marcaste", "series que ya marcaste")}. No se puede deshacer.` : "Todavía no marcas ninguna serie."),
      button("Descartar", () => { close(); over(); }, "tr-main is-bad"), button("Seguir entrenando", close, "tr-second")]);
  }
  function over() {
    now = null;
    faces.clear();
    pictures.clear();
    keepNow();
    stopRest();
    minimize();
  }

  const local = ms => { const d = new Date(ms); return new Date(ms - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); };
  function finish() {
    const done = doneSets().length, open_ = now.ej.reduce((t, x) => t + x.s.filter(s => !s.ok).length, 0);
    if (!done) return say("Marca al menos una serie con ✓ para guardar.");
    const note = el("textarea", {rows: 3, maxlength: 1000, placeholder: "Cómo te fue (opcional)", "aria-label": "Nota del entrenamiento"}, now.nota);
    const title = el("input", {type: "text", value: now.titulo, maxlength: 100, "aria-label": "Nombre"});
    const mins = el("input", {type: "text", inputmode: "numeric", value: String(Math.max(Math.round(elapsed() / 60), 1)), "aria-label": "Duración en minutos"});
    const hevy = window.PulsarHevy?.() ? el("input", {type: "checkbox", checked: S.hevy}) : null;
    sheet("Terminar entrenamiento", close => [
      el("ul", {class: "rp-facts"}, [[clock(elapsed()), "de entrenamiento"], [String(working()), working() === 1 ? "serie" : "series"], [`${Math.round(volume()).toLocaleString("es-CL")}`, "kg levantados"]].map(([b, t]) => el("li", {}, el("b", {}, b), el("span", {}, t)))),
      open_ ? el("p", {class: "tr-warn"}, `${plural(open_, "serie sin marcar no se guarda", "series sin marcar no se guardan")}.`) : null,
      el("label", {class: "tr-field"}, "Nombre", title), el("label", {class: "tr-field"}, "Duración, en minutos", mins), note,
      hevy ? el("label", {class: "tr-flip"}, el("span", {}, el("b", {}, "Mandarlo también a Hevy"), el("small", {}, "Queda en tu historial de Hevy.")), hevy) : null,
      button("Guardar entrenamiento", () => {
        const m = number(mins.value);
        if (!m || m > 720) return say("Revisa la duración: de 1 a 720 minutos.");
        now.titulo = title.value.trim() || now.titulo;
        now.nota = note.value;
        if (hevy) { S.hevy = hevy.checked; keepSettings(); }
        close();
        saveWorkout(m, Boolean(hevy?.checked));
      }, "tr-main"), button("Seguir entrenando", close, "tr-second")]);
  }
  function saveWorkout(minutes, hevy) {
    const gear = {Barra: "barbell", Discos: "plate", Mancuernas: "dumbbell", "Máquina": "machine", Polea: "machine", Smith: "machine", "Pesa rusa": "kettlebell", Banda: "resistance_band", "Peso corporal": "none"};
    const end = now.pausa || Date.now(), begin = end - minutes * 60000;
    const records = now.ej.flatMap(x => x.s.filter(s => s.ok && s.pr).map(s => `${x.n}: ${show(s.kg)} kg × ${s.r}`));
    const data = {id: now.id, titulo: now.titulo, inicio: local(begin), fin: local(end), utc: new Date(begin).toISOString(), nota: now.nota,
      ejercicios: now.ej.map(x => ({n: x.n, t: x.t, k: x.kind, m: x.m, e: gear[G()?.x.find(r => r[0] === x.k)?.[3]] || "", nota: x.nota, ss: x.ss,
        series: x.s.filter(s => s.ok).map(s => ({t: FULL_TYPE[s.t], kg: s.kg, r: s.r, s: s.s, m: s.m, rpe: s.t === "w" ? null : s.rpe}))})).filter(x => x.series.length)};
    if (!queue({accion: "entreno", perfil: now.perfil || window.PulsarPerfil?.() || "", datos: {guardar: data, hevy}, label: "Guardando tu entrenamiento…"})) {
      out = out.filter(x => x.datos.guardar !== data);
      return say("Este teléfono no tiene espacio para guardarlo. Libera espacio y vuelve a tocar Terminar.", 9000);
    }
    const day = now.dia, kg = Math.round(volume()), sets = working();
    over();
    if (day !== null && window.PulsarPlan?.arrange) {  // el que sigue, sin esperar a que vuelva del servidor
      const {order} = window.PulsarPlan.state();
      if (order.length) window.PulsarPlan.arrange({first: order[(order.indexOf(day) + 1) % order.length]});
    }
    sheet("Entrenamiento guardado", close => [
      el("ul", {class: "rp-facts"}, [[`${Math.round(minutes)}`, "minutos"], [String(sets), sets === 1 ? "serie" : "series"], [kg.toLocaleString("es-CL"), "kg levantados"]].map(([b, t]) => el("li", {}, el("b", {}, b), el("span", {}, t)))),
      records.length ? [el("h4", {}, plural(records.length, "récord", "récords")), el("ul", {class: "tr-records"}, records.map(r => el("li", {}, r)))] : null,
      el("p", {class: "tr-fine"}, "Está a salvo en este teléfono y se sube solo. En un minuto verás tu progreso al día."), button("Listo", close, "tr-main")].flat());
  }

  // ------------------------------------------------------------------ lo que corre siempre
  let barNow = null;
  function tick() {
    if (resting() && left() <= 0) return void restOver();
    const t = left();
    if (isOpen()) {
      box.classList.toggle("is-resting", resting());
      const face_ = box.querySelector("[data-elapsed]"), rest = box.querySelector("[data-rest]");
      if (face_) face_.textContent = (now?.pausa ? "Pausa · " : "") + clock(elapsed());
      if (rest) {
        rest.hidden = !resting();
        if (resting()) {
          rest.querySelector("[data-left]").textContent = clock(Math.ceil(t));
          rest.querySelector("[data-bar]").style.width = `${Math.max(Math.min(t / T.total, 1), 0) * 100}%`;
        }
      }
    }
    const want = now && !isOpen() || resting() && !isOpen();
    if (want && (!barNow || !barNow.isConnected)) {
      barNow = el("button", {type: "button", class: "tr-mini", onclick: () => now ? open() : openClock()}, el("b", {}), el("span", {}));
      host().append(barNow);
    }
    if (barNow) {
      barNow.hidden = !want;
      if (want) {
        barNow.firstChild.textContent = now ? `Entrenando · ${clock(elapsed())}` : "Temporizador";
        barNow.lastChild.textContent = resting() ? `Descanso ${clock(Math.ceil(t))}` : "Continuar";
      }
    }
  }
  setInterval(() => { if (now || T.end) tick(); }, 250);

  // ------------------------------------------------------------------ todos los ejercicios, una columna por gimnasio
  function openTable() {
    const data = G();
    if (!data) return;
    const gyms = Object.entries(data.g), was = new Map(gyms.map(([k, g]) => [k, new Set(g.v)])), off = new Map(gyms.map(([k, g]) => [k, new Set(g.v)]));
    for (const job of out.filter(x => x.datos.programa?.editar?.tabla)) for (const [key, where] of Object.entries(job.datos.programa.editar.tabla)) for (const [k] of gyms) {
      for (const m of [was, off]) if (where.includes(k)) m.get(k).add(key); else m.get(k).delete(key);  // lo que ya marcaste y todavía va en camino
    }
    let limit = 60;
    const text = el("input", {type: "search", placeholder: "Nombre, músculo o equipo", "aria-label": "Buscar ejercicio", autocomplete: "off", oninput: () => { limit = 60; paint(); }});
    const groups = Object.entries(data.m).filter(([k]) => data.x.some(r => r[2] === k));
    const muscle = el("select", {"aria-label": "Músculo"}, el("option", {value: ""}, "Todos los músculos"), groups.map(([k, t]) => el("option", {value: k}, t)));
    const zone = window.PulsarPartes?.zoneSelect(muscle, () => { limit = 60; paint(); });
    muscle.addEventListener("change", () => { limit = 60; paint(); });
    const only = el("select", {"aria-label": "Cuáles mostrar", onchange: () => { limit = 60; paint(); }}, [["", "Todos"], ["si", "Los que hago"], ["no", "Los vetados"]].map(([k, t]) => el("option", {value: k}, t)));
    const list = el("div", {class: "tb-rows"}), head = el("div", {class: "tb-head"}), more = button("Ver más", () => { limit += 120; paint(); }, "tr-second"), save = button("Guardar", () => store(), "tr-main");
    const TIRED = ["", "cansa poco", "cansa medio", "cansa mucho"];
    const changed = () => data.x.filter(([key]) => gyms.some(([k]) => was.get(k).has(key) !== off.get(k).has(key))).map(r => r[0]);
    const match = () => (window.PulsarHallar ? window.PulsarHallar(text.value, zone ? zone.where() : muscle.value) : data.x).filter(([key]) => !only.value || (only.value === "no" ? gyms.some(([k]) => off.get(k).has(key) || was.get(k).has(key)) : gyms.some(([, g]) => g.s[key])));
    const count = () => {
      const n = changed().length;
      save.hidden = !n;
      save.textContent = `Guardar ${plural(n, "cambio", "cambios")}`;
    };
    const paint = () => {
      const found = match();
      dialog.style.setProperty("--gyms", gyms.length);
      dialog.style.setProperty("--col", gyms.length === 1 ? "86px" : "");  // con un solo gimnasio, «Recomendar» entra entero
      head.replaceChildren(el("span", {}, plural(found.length, "ejercicio", "ejercicios")), ...gyms.map(([k, g]) => {
        const all = found.length > 0 && found.every(([key]) => !off.get(k).has(key));
        return el("button", {type: "button", "aria-label": `${all ? "Desmarcar" : "Marcar"} los ${found.length} que se ven en ${g.l || "tu gimnasio"}`, onclick: () => {
          for (const [key] of found) if (all) off.get(k).add(key); else off.get(k).delete(key);
          paint();
        }}, el("b", {}, g.l || "Recomendar"), el("small", {}, all ? "quitar" : "marcar"));
      }));
      const parted = window.PulsarPartes?.split(zone.where());
      let last = null;
      list.replaceChildren(...found.slice(0, limit).flatMap(([key, name, group, tool, image, , , , tired, , zone]) => {
        const title = parted && zone !== last ? [el("p", {class: "finder-part"}, zone || "Otros")] : [];
        last = zone;
        return [...title, el("div", {class: "tb-row"}, face(image),
        el("span", {}, el("b", {}, name), el("small", {}, [parted ? "" : data.m[group] + (zone ? `: ${zone[0].toLowerCase()}${zone.slice(1)}` : ""), tool, TIRED[tired]].filter(Boolean).join(" · "))),
        ...gyms.map(([k, g]) => el("label", {}, el("input", {type: "checkbox", checked: !off.get(k).has(key), "aria-label": `${name} en ${g.l || "tu gimnasio"}`, onchange: e => {
          if (e.target.checked) off.get(k).delete(key); else off.get(k).add(key);
          count();
        }}))))];
      }));
      if (!found.length) list.append(el("p", {class: "finder-none"}, "Nada con eso."));
      more.hidden = found.length <= limit;
      count();
    };
    const store = () => {
      const table = Object.fromEntries(changed().map(key => [key, gyms.filter(([k]) => off.get(k).has(key)).map(([k]) => k)]));
      for (const [k, g] of gyms) g.v = [...off.get(k)];
      queue({accion: "programa", datos: {programa: {editar: {tabla: table}}}, label: "Guardando tus ejercicios…"});
      dialog.close();
      say("Guardado aquí. Tus rutinas se ponen al día en unos segundos.", 5000);
    };
    const dialog = el("dialog", {class: "finder tb", "aria-label": "Ejercicios que me recomienda"}, el("header", {},
      button("Volver", () => dialog.close(), "plan-back"), el("h3", {}, "Ejercicios que me recomienda"),
      el("p", {}, gyms.length > 1 ? "Marcado: te lo puedo recomendar en ese gimnasio. Desmárcalo si no está o no te gusta." : "Marcado: te lo puedo recomendar. Desmárcalo si no está o no te gusta."),
      text, el("div", {class: "finder-by"}, muscle, zone?.select, only), head), list, more, el("footer", {}, save));
    dialog.addEventListener("close", () => dialog.remove());
    zone?.fill();
    paint();
    host().append(dialog);
    dialog.showModal();
  }

  // ------------------------------------------------------------------ el orden de tus entrenamientos
  const planState = () => window.PulsarPlan?.state?.() || {order: [], first: null, names: []};
  function arrange(change, message) {  // se ve al tiro y se guarda solo, sin esperar al servidor
    window.PulsarPlan.arrange(change);
    const {order, first} = planState(), before = pendingOf("orden")?.datos.programa.editar || {};
    const editar = {...before, ...(change.order ? {orden: order} : {}), sigue: {dia: first, desde: local(Date.now())}};
    write(KEY.order, {rev: G()?.p?.rev ?? 0, perfil: window.PulsarPerfil?.() || "", order, first});
    queue({accion: "programa", unico: "orden", callado: true, wait: 4000, datos: {programa: {editar}}, label: "Guardando el orden…"});
    say(message);
  }
  const program = (programa, label, message) => {
    queue({accion: "programa", datos: {programa}, label});
    say(message || "Guardado aquí. Se pone al día en unos segundos.", 4500);
  };

  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-train-start], [data-rt-skip], [data-rt-sort], [data-rt-pin], [data-ex-sort], [data-table-open], [data-train-settings], [data-clock-open], [data-deload], "
      + "[data-gym-set], [data-train-send], [data-train-delete], [data-mu-to], [data-mu-save], [data-gy-make], [data-load]");
    if (!b) return;
    const d = b.dataset, has = k => k in d;
    if (has("trainStart")) return start(d.trainStart);
    if (has("gymSet")) {  // el piloto automático, la prueba de 4 semanas y el cambio que se te propone
      if (b.getAttribute("role") === "switch") {  // el mismo interruptor va en la tarjeta de cada rutina
        const to = String(b.getAttribute("aria-checked") !== "true");
        document.querySelectorAll("[data-gym-set][role=switch]").forEach(x => { x.setAttribute("aria-checked", to); x.disabled = true; });
      }
      b.parentElement.querySelectorAll("[data-gym-set]").forEach(x => { x.disabled = true; });
      return program(JSON.parse(d.gymSet), "Guardando…");
    }
    if (has("tableOpen")) return openTable();
    if (has("trainSettings")) return openSettings();
    if (has("clockOpen")) return openClock();
    if (has("rtSkip") || has("rtPin")) {
      const {order, first, names} = planState();
      if (!order.length) return;
      const open_ = has("rtPin") ? window.PulsarPlan.current() : null;
      const to = has("rtPin") ? open_ : order[(order.indexOf(first) + 1) % order.length];
      if (to === null || to === undefined) return;
      b.hidden = has("rtPin");
      return arrange({first: to}, `Ahora sigue ${names[to]}.`);
    }
    if (has("rtSort")) {
      const {order, names} = planState();
      return sorter("Reordenar entrenamientos", order.map(i => names[i]), at => arrange({order: at.map(i => order[i]), first: order[at[0]]}, "Nuevo orden guardado."));
    }
    if (has("exSort")) {
      const list = b.closest("[data-plan-id]").querySelector(".plan-list"), rows = Array.from(list.children).filter(r => r.dataset.slot);  // lo que suma el plan de tendón no tiene lugar propio
      return sorter("Reordenar ejercicios", rows.map(r => r.querySelector(".ex-top b").textContent), at => {
        const slots = at.map(i => rows[i].dataset.slot);
        document.querySelectorAll(`[data-ex-sort="${d.exSort}"]`).forEach(x => {  // en todos tus gimnasios va igual
          const there = x.closest("[data-plan-id]").querySelector(".plan-list");
          slots.forEach(s => { const row = there.querySelector(`[data-slot="${s}"]`); if (row) there.append(row); });
          const plan = G()?.r[x.closest("[data-plan-id]").dataset.planId], keys = Array.from(there.children, r => r.dataset.banItem);
          if (plan) plan.ex.sort((p, q) => keys.indexOf(p.k) - keys.indexOf(q.k));
        });
        program({editar: {dentro: {[d.exSort]: slots}}}, "Guardando el orden…", "Nuevo orden guardado.");
      });
    }
    if (has("deload")) {
      b.disabled = true;
      return program({editar: {descarga: d.deload}}, "Guardando…", d.deload === "ya" ? "Esta es tu semana de descarga. Los pesos cambian en unos segundos." : "Esta semana entrenas normal. Los pesos cambian en unos segundos.");
    }
    if (has("trainSend")) {
      b.disabled = true;
      queue({accion: "entreno", datos: {enviar: d.trainSend === "todos" ? "todos" : [d.trainSend]}, label: "Mandando a Hevy…"});
      return say("Mandando a Hevy. Te aviso cuando llegue.");
    }
    if (has("trainDelete")) {
      if (!b.classList.contains("armed")) {
        b.classList.add("armed");
        b.textContent = "¿Borrar?";
        return void setTimeout(() => { b.classList.remove("armed"); b.textContent = "Borrar"; }, 4000);
      }
      b.closest("li").remove();
      return queue({accion: "entreno", datos: {borrar: d.trainDelete}, label: "Borrando…"});
    }
    if (has("muTo") || has("muSave")) {
      const all = b.closest("[data-mu-box]");
      if (has("muTo")) {
        const row = b.closest("[data-mu]");
        row.dataset.muNow2 = d.muTo;
        all.querySelector("[data-mu-body]")?.style.setProperty(`--g-${row.dataset.mu}`, `var(--mu-${d.muTo || "normal"})`);
        row.querySelectorAll("[data-mu-to]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
      }
      const rows = Array.from(all.querySelectorAll("[data-mu]")), of = r => r.dataset.muNow2 ?? r.dataset.muNow;
      const save = all.querySelector("[data-mu-save]");
      save.hidden = rows.every(r => of(r) === r.dataset.muNow);
      if (!has("muSave")) return;
      rows.forEach(r => { r.dataset.muNow = of(r); });
      const small = b.closest(".st-row")?.querySelector("summary [data-mu-body]");  // el de la fila, igual que el grande
      if (small) small.style.cssText = all.querySelector("[data-mu-body]").style.cssText;
      save.hidden = true;
      return program({musculos: Object.fromEntries(["mas", "no"].map(k => [k, rows.filter(r => of(r) === k).map(r => r.dataset.mu)]))}, "Guardando tus músculos…", "Guardado aquí. Tus rutinas cambian en unos segundos.");
    }
    if (has("load")) return openLoad(d.load);
    if (has("gyMake")) {
      document.querySelector("[data-gy-to=ajustes]")?.click();
      document.querySelector("[data-pg-form] input[value=pulsar]")?.click();
      document.querySelector("#quien-arma")?.scrollIntoView({block: "start"});
    }
  });

  addEventListener("online", () => later(500));
  addEventListener("pagehide", () => { if (now) keepNow(); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { if (now) keepNow(); return; }
    awake();
    tick();
    later(800);
  });

  window.PulsarEntreno = {
    mount() {  // la página se acaba de dibujar (o volver a dibujar)
      const saved = read(KEY.order, null), p = G()?.p;
      if (saved && p && saved.perfil === (window.PulsarPerfil?.() || "")) {
        if (saved.rev >= p.rev || pendingOf("orden")) window.PulsarPlan?.arrange?.(saved);
        else write(KEY.order, null);  // ya volvió del servidor
      }
      paintPending();
      tick();
      later(1500);
      window.PulsarFuerza?.mount();
      window.PulsarMolestia?.refresh();  // la hoja de la molestia, si está abierta
    },
    kit: {el, button, face, sheet, program},  // las piezas de las hojas, para molestia.js
    busy: () => isOpen(),
    queued: accion => out.some(x => x.accion === accion && !x.error && x.perfil === (window.PulsarPerfil?.() || "")),
    pasos: id => pasosOf(id),
    waiting: id => out.some(x => !x.error && localJob(x) && (!x.perfil || x.perfil === id)),
    drop(id) { out = out.filter(x => x.id !== id); write(KEY.out, out); paintPending(); },  // el teléfono ya dijo que no se puede
    say,
    later(job) {  // un cambio que se guarda solo mientras sigues (nube.js)
      if (queue(job) && !job.callado && !window.PulsarMotor?.warm()) say("Guardado aquí. Se pone al día en unos segundos.", 4000);
    },
  };
})();

// Escrito por Matías Hernán
// La rodilla dibujada: de frente y por atrás, para tocar dónde duele, y de lado, para ver hasta dónde doblarla. Qué cambia en cada punto lo dice rodilla.py;
// aquí solo se dibuja y se toca. Lo usa la hoja de «Tengo una molestia» (molestia.js), en el gimnasio y al correr.
(() => {
  "use strict";
  const W = 200, H = 250, GAP = 16;  // cada vista; la de atrás va a la derecha
  // La rodilla derecha vista de frente: por fuera queda a la izquierda del dibujo. La izquierda es la misma, al revés.
  const SPOTS = {arriba: [0, 100, 71], rotula: [0, 100, 114], abajo: [0, 100, 158], afuera: [0, 47, 121], adentro: [0, 153, 121], atras: [1, 100, 118]};
  const FRONT = `
    <path class="kn-skin" d="M27 0C28 34 36 66 45 92C49 105 48 118 46 131C44 146 42 160 43 178C45 204 53 228 57 250H143C148 228 156 204 157 180C158 160 156 146 154 131C152 118 151 105 155 92C164 66 172 34 173 0Z"/>
    <path class="kn-muscle" d="M36 0C37 30 44 60 56 88C62 97 71 98 77 91C71 62 70 30 72 0Z"/>
    <path class="kn-muscle" d="M76 0C74 28 76 50 86 66C91 72 109 72 114 66C124 50 126 28 124 0Z"/>
    <path class="kn-muscle" d="M128 0C130 28 130 56 123 86C126 104 142 106 149 92C158 66 163 32 164 0Z"/>
    <path class="kn-muscle" d="M52 176C55 204 62 228 67 250H88C82 224 77 198 76 172C68 164 55 164 52 176Z"/>
    <path class="kn-muscle" d="M149 172C152 200 144 228 136 250H120C126 224 131 198 131 172C136 160 147 162 149 172Z"/>
    <path class="kn-fiber" d="M45 8C48 34 54 58 63 82M58 6C58 32 62 58 70 82M88 6C86 26 87 44 92 58M100 4V60M112 6C114 26 113 44 108 58M142 6C142 34 139 60 133 88M154 8C152 36 146 62 141 92M60 176C62 204 70 228 76 246M69 178C70 204 76 226 81 246M141 176C142 200 136 224 130 246"/>
    <path class="kn-bone" d="M84 164C82 194 88 224 93 250H114C119 224 123 194 120 164C110 172 94 172 84 164Z"/>
    <path class="kn-band" data-part="afuera" d="M31 6C36 52 41 92 45 122C48 142 55 156 70 166L77 158C64 148 58 136 56 118C53 86 46 46 40 6Z"/>
    <path class="kn-band" data-part="adentro" d="M144 98C148 118 146 142 132 170L123 165C134 142 136 120 134 100Z"/>
    <path class="kn-tendon" data-part="arriba" d="M84 62C90 70 110 70 116 62L114 92C107 87 93 87 86 92Z"/>
    <path class="kn-cap" data-part="rotula" d="M100 86C115 86 124 97 123 112C122 127 110 138 100 141C90 138 78 127 77 112C76 97 85 86 100 86Z"/>
    <path class="kn-tendon" data-part="abajo" d="M87 135C95 142 105 142 113 135L109 172C105 178 95 178 91 172Z"/>`;
  const BACK = `
    <path class="kn-skin" d="M27 0C28 34 36 66 45 92C49 105 48 118 46 131C40 150 36 166 38 186C41 212 52 232 58 250H142C148 232 159 212 162 186C164 166 160 150 154 131C152 118 151 105 155 92C164 66 172 34 173 0Z"/>
    <path class="kn-muscle" d="M38 0C40 36 46 66 53 94C55 108 55 118 57 128L68 122C72 100 86 78 95 58C99 40 98 18 96 0Z"/>
    <path class="kn-muscle" d="M104 0C102 18 101 40 105 58C114 78 128 100 132 122L143 130C145 118 145 108 147 94C154 66 160 36 162 0Z"/>
    <path class="kn-muscle" d="M70 126C56 146 46 166 48 188C52 212 66 230 82 234C94 226 97 200 97 172C96 152 88 136 70 126Z"/>
    <path class="kn-muscle" d="M130 126C144 146 154 166 152 188C148 212 134 230 118 234C106 226 103 200 103 172C104 152 112 136 130 126Z"/>
    <path class="kn-fiber" d="M52 8C54 38 58 66 62 104M68 6C70 34 72 58 70 92M84 6C84 26 82 44 80 62M148 8C146 38 142 66 138 104M132 6C130 34 128 58 130 92M116 6C116 26 118 44 120 62M68 140C58 160 56 184 66 212M80 148C76 170 78 196 84 220M132 140C142 160 144 184 134 212M120 148C124 170 122 196 116 220"/>
    <path class="kn-tendon" d="M88 238C96 232 104 232 112 238L108 250H92Z"/>
    <path class="kn-hollow" data-part="atras" d="M100 68C112 88 124 104 127 120C117 130 106 142 100 158C94 142 83 130 73 120C76 104 88 88 100 68Z"/>`;

  // Arriba y abajo la pierna sigue: se desvanece
  const FADE = `<defs><linearGradient id="kn-up" x1="0" y1="0" x2="0" y2="1"><stop class="kn-fade" offset=".1"/><stop class="kn-fade" offset="1" stop-opacity="0"/></linearGradient><linearGradient id="kn-low" x1="0" y1="1" x2="0" y2="0"><stop class="kn-fade" offset=".1"/><stop class="kn-fade" offset="1" stop-opacity="0"/></linearGradient></defs>
    <rect x="-2" y="-1" width="${W * 2 + GAP + 4}" height="34" fill="url(#kn-up)"/><rect x="-2" y="${H - 33}" width="${W * 2 + GAP + 4}" height="34" fill="url(#kn-low)"/>`;

  const flip = side => side === "izquierda";
  const place = ([view, x, y], side) => [view * (W + GAP) + (flip(side) && !view ? W - x : x), y];
  const art = (inside, x, turned) => `<g transform="translate(${turned ? x + W : x} 0)${turned ? " scale(-1 1)" : ""}">${inside}</g>`;

  // side: qué rodilla es; on: los puntos elegidos; small: sin nada que tocar
  function markup(side, on = [], small = false) {
    const left = flip(side), x = W + GAP, out = left ? [W, "end", 0, "start"] : [0, "start", W, "end"];
    const word = (at, y, text, anchor = "middle") => `<text x="${at}" y="${y}" text-anchor="${anchor}">${text}</text>`;
    const dots = Object.entries(SPOTS).map(([k, at]) => {
      const [cx, cy] = place(at, side), chosen = on.includes(k);
      return `<circle class="kn-dot${chosen ? " is-on" : ""}" cx="${cx}" cy="${cy}" r="${chosen ? 13 : 7}"/>${chosen ? `<circle class="kn-in" cx="${cx}" cy="${cy}" r="4.5"/>` : ""}`;
    }).join("");
    const lit = html => on.reduce((s, k) => s.replace(`data-part="${k}"`, `data-part="${k}" data-on="1"`), html);
    return `<svg viewBox="0 0 ${W * 2 + GAP} ${H + (small ? 0 : 22)}" aria-hidden="true">${art(lit(FRONT), 0, left)}${art(lit(BACK), x, !left)}${FADE}${dots}${small ? "" :
      word(out[0], 196, "fuera", out[1]) + word(out[2], 196, "dentro", out[3]) + word(W / 2, H + 16, "De frente") + word(x + W / 2, H + 16, "Por atrás")}</svg>`;
  }

  // El dibujo que se toca. names: qué se lee en cada punto; tap(punto): se eligió o se soltó
  function draw(names, side, on, tap) {
    const {el} = window.PulsarEntreno.kit, box = el("div", {class: "kn"});
    const wide = W * 2 + GAP, tall = H + 22;
    box.innerHTML = markup(side, on);
    box.append(...Object.entries(SPOTS).map(([k, at]) => {
      const [x, y] = place(at, side);
      return el("button", {type: "button", "aria-label": names[k], "aria-pressed": String(on.includes(k)), style: `left:${x / wide * 100}%;top:${y / tall * 100}%`, onclick: () => tap(k)});
    }));
    return box;
  }

  // De lado: la canilla quieta y el muslo hasta donde se dobla hoy. 0: como siempre.
  function bend(degrees) {
    const to = degrees || 120, at = d => { const r = (d - 90) * Math.PI / 180; return [52 + 40 * Math.cos(r), 58 + 40 * Math.sin(r)]; };  // 0°: el muslo derecho hacia arriba
    const point = (d, far = 1) => at(d).map((v, i) => [52, 58][i] + (v - [52, 58][i]) * far).map(v => v.toFixed(1)).join(" ");
    const arc = (a, b, css) => `<path class="${css}" d="M${point(a, .62)}A24.8 24.8 0 0 1 ${point(b, .62)}"/>`;
    return `<svg class="kn-bend" viewBox="28 8 76 102" aria-hidden="true"><path class="kn-leg is-past" d="M52 58L${point(0)}"/>${degrees ? arc(degrees, 130, "kn-no") : ""}${arc(0, to, "kn-yes")}` +
      `<path class="kn-leg" d="M52 104V58"/><path class="kn-leg is-up" d="M52 58L${point(to)}"/><circle class="kn-cap" cx="52" cy="58" r="6"/></svg>`;
  }

  window.PulsarRodilla = {markup, draw, bend, SPOTS};
})();

// Escrito por Matías Hernán
// «Tengo una molestia»: decir dónde y cuánto molesta, ver qué ejercicios bajan de peso y volver de a poco. Las reglas viven en molestia.py;
// aquí solo se elige y se muestra. Los datos llegan en window.PulsarGimnasio.ac y lo que cambias va por la fila de entreno.js.
// Al correr (trote.py) es la misma hoja, con trote y caminata en vez de kilos: sus datos vienen en [data-run-ache-info] y los cambios los hace el servidor.
// Un resfrío (resfrio.py) se dice en la misma hoja, en su propia parte. El plan de 4 etapas para el tendón de la rodilla (tendon.py) también.
// En la rodilla se toca además el punto donde duele: el dibujo es de rodilla.js y lo que se sugiere en cada punto, de rodilla.py.
(() => {
  "use strict";
  const kit = () => window.PulsarEntreno.kit, AC = () => window.PulsarGimnasio?.ac || null;
  const RUN = () => { const box = document.querySelector("[data-run-ache-info]"); return box ? JSON.parse(box.dataset.runAcheInfo) : null; };
  const FRONT = 92, BACK = 280, WIDE = 372, TALL = 410;  // el centro de cada figura en el dibujo (cuerpo.py)
  const SIDES = {izquierda: "Izquierda", derecha: "Derecha", ambas: "Las dos"};
  const HOW = {cuidar: "Más liviano", igual: "Igual", pausa: "En pausa"};
  const tone = (n, [easy, most] = [3, 5]) => n <= easy ? "ok" : n <= most ? "mid" : "bad";
  let open = null;  // la hoja abierta: {dialog, close, paint, key}

  const save = (molestia, label, message) => kit().program({molestia}, label, message);
  const parts = (now, tab, go) => kit().el("div", {class: "tr-row tr-chips mo-tabs", role: "group", "aria-label": "Qué quieres ver"},
    (now ? [["vuelta", now.plan ? "Tu plan" : "Tu vuelta"], now.r ? ["rutina", "Tu rutina"] : null, ["resfrio", "Resfrío"]] : [["zona", "Una zona"], ["resfrio", "Un resfrío"]]).filter(Boolean)
      .map(([k, v]) => kit().button(v, () => go(k), tab === k ? "is-on" : "", {"aria-pressed": String(tab === k)})));

  // ------------------------------------------------------------------ dónde, cuánto y cómo
  const centers = (zone, side) => zone.p.flatMap(([view, x, y]) => {  // de frente, tu izquierda queda a la derecha del dibujo
    const at = view === "f" ? FRONT : BACK, left = view === "f" ? 1 : -1;
    if (!zone.s) return [{x: at + x, y, side: ""}];
    return [{x: at + left * x, y, side: "izquierda"}, {x: at - left * x, y, side: "derecha"}].filter(c => !side || side === "ambas" || c.side === side);
  });

  // ------------------------------------------------------------------ la rodilla, punto por punto
  const KN = () => window.PulsarRodilla;
  const names = data => Object.fromEntries(Object.entries(data.k).map(([k, s]) => [k, s.n]));
  const tendonOnly = (data, on) => on.length > 0 && on.every(k => data.k[k].t);
  const swap = (on, k) => on.includes(k) ? on.filter(x => x !== k) : [...on, k];

  // Qué conviene hacer en esos puntos. bend: hasta dónde doblarla hoy; sin decirlo, como se parte.
  function advise(data, on, run, bend = null) {
    const {el, face} = kit(), all = on.map(k => data.k[k]).filter(Boolean), out = el("div", {class: "kn-say"});
    if (!all.length) return out;
    const starts = all.map(s => s.b).filter(Boolean), limit = bend === null ? starts.length ? Math.min(...starts) : 0 : bend;
    const row = (pic, title, text) => el("li", {}, pic, el("div", {}, el("b", {}, title), text ? el("small", {}, text) : null));
    const leg = el("span", {class: "kn-pic"}), hip = all.some(s => s.hip) && data.hip, rows = [];
    leg.innerHTML = KN().bend(limit);
    if (!run) rows.push(row(leg, limit ? `Dobla la rodilla hasta ${limit}°` : "Dobla la rodilla como siempre", limit === 60 ? "Bastante menos que un ángulo recto. Al subir de peso, la doblas más." : limit === 90 ? "Un ángulo recto, no más." : ""));
    if (hip) rows.push(row(face(hip[1]), "Suma fuerza de cadera", run ? `${hip[0]}, en el gimnasio` : `${hip[0]}: lo agrego a tu rutina`));
    const mine = run || !data.kx ? [] : data.kx.filter(([, , where]) => where.split(" ").some(k => on.includes(k)));
    out.append(...all.map(s => el("p", {class: "kn-may"}, el("b", {}, s.n), ` ${s.may}`)), el("ul", {class: "kn-do"}, rows));
    if (mine.length) out.append(el("div", {class: "kn-mine"}, el("b", {}, "Cambian en tu rutina"), el("div", {}, mine.slice(0, 7).map(([name, image]) => { const f = face(image); f.title = name; return f; }), mine.length > 7 ? el("em", {}, `+${mine.length - 7}`) : null)));
    out.append(el("ul", {class: "kn-tips"}, [...new Set(all.flatMap(s => s.do))].map(t => el("li", {}, t))));
    const see = [...new Set(all.map(s => s.see).filter(Boolean))];
    if (see.length) out.append(el("p", {class: "kn-see"}, see.join(" ")));
    return out;
  }

  // Ya cuidas la rodilla: el dibujo con tus puntos y qué hacer. Al tocarlo se cambia el punto; al tocarlo de nuevo se cierra.
  function spots(data, now, tell, run) {
    const {el, button} = kit(), section = el("section", {class: "kn-box"});
    if (!now.knee) return null;
    let on = [...now.spot], open_ = !on.length;
    const paint = () => {
      if (!open_) {
        const small = el("button", {type: "button", class: "kn-mini", "aria-label": "Cambiar dónde duele", onclick: () => { open_ = true; paint(); }});
        small.innerHTML = KN().markup(now.side, on, true);
        small.append(el("span", {}, "Cambiar el punto"));
        return section.replaceChildren(small, advise(data, on, run, now.bend));
      }
      const same = on.length === now.spot.length && on.every(k => now.spot.includes(k));
      const go = button(!on.length ? "Toca el dibujo" : same ? "Cerrar" : "Cambiar a este punto", () => {
        if (same) { open_ = false; return paint(); }
        go.disabled = true;
        tell({punto: on});
      }, "tr-main");
      go.disabled = !on.length;
      section.replaceChildren(el("h4", {}, "¿En qué punto duele?"), KN().draw(names(data), now.side, on, k => { on = swap(on, k); paint(); }), advise(data, on, run), go);
    };
    paint();
    return section;
  }

  function first(box, ready, data = AC(), run = false) {
    const {el, button} = kit(), st = {z: "", side: "", pain: null, how: "poco", tendon: "", spots: []};
    let asked = false;
    const figure = el("div", {class: "mo-fig"});
    figure.innerHTML = `<svg viewBox="0 0 ${WIDE} ${TALL}" aria-hidden="true"><use href="#bm-f" width="184" height="${TALL}"/><use href="#bm-b" x="188" width="184" height="${TALL}"/><g></g></svg>`;
    const marks = figure.querySelector("g"), dot = (c, on) => {
      const node = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      Object.entries({cx: c.x, cy: c.y, r: on ? 19 : 4.5, class: on ? "is-on" : ""}).forEach(([k, v]) => node.setAttribute(k, v));
      return node;
    };
    const every = Object.entries(data.z).flatMap(([key, zone]) => centers(zone, "").map(c => ({...c, key})));
    figure.addEventListener("click", event => {  // el punto más cerca: no hay que apuntar bien
      const area = figure.querySelector("svg").getBoundingClientRect(), k = WIDE / area.width;
      const x = (event.clientX - area.left) * k, y = (event.clientY - area.top) * k;
      const near = every.reduce((a, b) => Math.hypot(b.x - x, b.y - y) < Math.hypot(a.x - x, a.y - y) ? b : a);
      st.z = near.key;
      st.side = near.side;
      paint();
    });
    const zone = el("select", {"aria-label": "Zona que te molesta", onchange: e => { st.z = e.target.value; if (!data.z[st.z]?.s) st.side = ""; paint(); }},
      el("option", {value: ""}, "Toca el dibujo"), Object.entries(data.z).map(([k, z]) => el("option", {value: k}, z.n)));
    const sides = el("div", {class: "mo-how"}), pain = el("div", {class: "mo-scale"}), said = el("p", {class: "mo-said"}), hows = el("div", {class: "mo-how"}), tendon = el("div", {class: "mo-how"});
    const knee = el("section", {}, el("h4", {}, "¿Duele hace meses?"), tendon, el("p", {class: "mo-said"}, "Si es así puede ser el tendón: necesita carga de a poco y paciencia. Para eso hay un plan de 4 etapas."));
    const point = el("section", {class: "kn-box"});
    let drawn = "";
    const go = button("Cuidar esta zona", () => {
      go.disabled = true;
      ready({zona: st.z, lado: st.side, dolor: st.pain, como: st.how, ...(st.z === "rodilla" ? {punto: st.spots} : {}), ...(!knee.hidden && st.tendon === "si" ? {plan: "tendon"} : {})});
    }, "tr-main");
    const pick = (box_, options, now, on) => box_.replaceChildren(...Object.entries(options).map(([k, v]) => button(v, () => { on(k); paint(); }, "", {"aria-pressed": String(k === now)})));
    const paint = () => {
      const z = data.z[st.z], [easy, most] = z?.l || [3, 5], begin = st.pain > easy ? 1 : st.how === "golpe" ? 2 : 3;  // molestia.Ache.first
      marks.replaceChildren(...every.map(c => dot(c, false)), ...(z && (st.side || !z.s) ? centers(z, st.side).map(c => dot(c, true)) : []));
      zone.value = st.z;
      sides.hidden = !z?.s;
      pick(sides, SIDES, st.side, k => { st.side = k; });
      pain.replaceChildren(...Array.from({length: 11}, (_, n) => button(String(n), () => { st.pain = n; paint(); }, "", {"data-l": tone(n, [easy, most]), "aria-label": `${n} de 10`, "aria-pressed": String(n === st.pain)})));
      pick(hows, {poco: "De a poco", golpe: "Un golpe o tirón"}, st.how, k => { st.how = k; });
      const joint = st.z === "rodilla" && Boolean(st.side), key = `${st.side}|${st.spots}`;
      point.hidden = !joint;
      if (joint && key !== drawn) {
        const fresh = !drawn;
        drawn = key;
        point.replaceChildren(el("h4", {}, "¿En qué punto?"), KN().draw(names(data), st.side, st.spots, k => { st.spots = swap(st.spots, k); paint(); }),
          st.spots.length ? advise(data, st.spots, run) : el("p", {class: "mo-said"}, "Toca dónde duele. Puede ser más de uno."));
        if (fresh) point.scrollIntoView({block: "start", behavior: "smooth"});
      }
      knee.hidden = run || st.z !== "rodilla" || st.how !== "poco" || !tendonOnly(data, st.spots);
      pick(tendon, {si: "Sí", no: "No"}, st.tendon, k => { st.tendon = k; });
      const plan = !knee.hidden && st.tendon === "si";
      const left = !knee.hidden && !st.tendon && st.pain !== null && Boolean(st.side || !z.s);  // solo falta decir si es el tendón
      const blank = joint && !st.spots.length && st.pain !== null;
      go.textContent = blank ? "Falta tocar dónde duele" : left ? "Falta la última pregunta" : plan ? "Empezar el plan" : "Cuidar esta zona";
      if (left && !asked) knee.scrollIntoView({block: "center", behavior: "smooth"});  // queda bajo el botón: se muestra sola, una vez
      asked = asked || left;
      said.textContent = st.pain === null ? "0 es nada y 10 es lo peor."
        : run ? st.pain > most ? "Mejor no trotes unos días. Caminar sí, mientras no duela." : `Partes con trote y caminata: ${data.say[begin]}.`
        : st.pain > 5 ? "Mejor descansa esa zona. Lo demás lo entrenas igual."
        : plan ? st.pain > 3 ? "Partes en la etapa 1: aguantar el peso sin mover." : "Partes en la etapa 2: peso lento."
        : `Puedes entrenarla con el ${st.pain > 3 ? 50 : st.how === "golpe" ? 60 : 70}% de tu peso.`;
      go.disabled = !z || z.s && !st.side || st.pain === null || joint && !st.spots.length || !knee.hidden && !st.tendon;
    };
    paint();
    box.replaceChildren(el("section", {}, el("div", {class: "mo-where"}, el("h4", {}, "¿Dónde?"), zone), figure, sides), point, el("section", {}, el("h4", {}, `¿Cuánto molesta al ${run ? "correr" : "entrenar"}?`), pain, said),
      el("section", {}, el("h4", {}, "¿Cómo empezó?"), hows), knee, el("div", {class: "mo-foot"}, el("p", {}, el("b", {}, run ? "No corras y consulta " : "No entrenes esa zona y consulta "), `si ${data.sig}.`), go));
  }

  // ------------------------------------------------------------------ un resfrío
  const KINDS = {leve: ["Nariz o garganta", "Estornudos, congestión o dolor de garganta. Sin fiebre y con ánimo de moverte."], fuerte: ["Fiebre, pecho o cuerpo", "Fiebre, tos con el pecho apretado, dolor de cuerpo o de estómago, dolor de cabeza fuerte o mucho cansancio."]};

  function cold(box, data, run, tell) {  // tell(lo que dijiste, qué decir)
    const {el, button} = kit(), c = data.cold, [, low, mid] = run ? c.jog : c.st, put = (...nodes) => box.append(...nodes.filter(Boolean));
    const warn = el("p", {class: "mo-warn"}, el("b", {}, `No ${run ? "corras" : "entrenes"} y consulta `), `si ${c.sig}.`);
    if (!c.on) {
      const st = {kind: ""}, said = el("p", {class: "mo-said"}), pick = el("div", {class: "mo-kinds"});
      const days = c.days ? el("select", {"aria-label": "Por cuántos días"}, Array.from({length: c.days[1] - c.days[0] + 1}, (_, i) => c.days[0] + i).map(n => el("option", {value: n, selected: n === c.days[2]}, `${n} días`))) : null;
      const go = button("Cuidarme", () => {
        go.disabled = true;
        tell({empezar: st.kind, ...(days ? {dias: Number(days.value)} : {})}, "Anotado.");
      }, "tr-main");
      const says = c.plan ? {leve: "Esos días, solo trotes suaves y cortos. Si a los 15 minutos te sientes peor, para. Después, una semana de vuelta y sigue tu plan.", fuerte: "Esos días no corres. Después, dos semanas de vuelta y sigue tu plan."}
        : run ? {leve: `Trotes suaves, de ${mid} min o menos, mientras dure. Si a los 15 minutos te sientes peor, para.`, fuerte: `No corras hasta pasar un día entero sin fiebre ni malestar. Después, 3 días con trotes de ${low} min y, hasta completar la semana, de ${mid}.`}
        : {leve: `Entrenas con el ${mid}% de tu peso y una serie menos, mientras dure. El cardio, suave. Si a los 15 minutos te sientes peor, para.`, fuerte: `Descansa hasta pasar un día entero sin fiebre ni malestar. Después, 3 días al ${low}%, hasta completar la semana al ${mid}%, y tu peso de siempre.`};
      const paint = () => {
        pick.replaceChildren(...Object.entries(KINDS).map(([k, [name, text]]) => el("button", {type: "button", "aria-pressed": String(k === st.kind), onclick: () => { st.kind = k; paint(); }}, el("b", {}, name), el("small", {}, text))));
        said.textContent = says[st.kind] || "Elige lo que más se parece.";
        go.disabled = !st.kind;
      };
      paint();
      return put(el("section", {}, el("h4", {}, "¿Cómo te sientes?"), pick, said), days ? el("section", {class: "mo-where"}, el("h4", {}, "¿Por cuántos días?"), days) : null, warn, el("div", {class: "mo-go"}, go));
    }
    const {step, say, back} = c.on, rule = (css, name, text) => el("li", {}, el("em", {"data-l": css}, name), el("span", {}, text));
    const one = (text, value, css, message) => button(text, e => { e.currentTarget.disabled = true; tell(value, message); }, css);
    const usual = run ? c.plan ? "Vuelves a tu plan de a poco" : "Corres como siempre" : "Tu peso de siempre";
    put(el("section", {}, el("div", {class: "mo-big"}, el("b", {}, step ? run ? "Suave" : `${c.st[step]}%` : "Descansa"), el("span", {}, !step ? "hoy no toca" : !run ? "de tu peso y una serie menos" : c.plan ? "trotes cortos" : `trotes de ${c.jog[step]} min o menos`)), el("p", {class: "mo-said"}, `${say}${run || !step ? "" : " El cardio, suave."}`)),
      el("section", {}, el("h4", {}, "Qué viene"), el("ul", {class: "mo-rules"}, step && !back ? rule("ok", "Al pasar", usual) : null,
        c.plan ? null : step ? rule("bad", "Si empeora", "Descansas y después vuelves de a poco") : rule("mid", "Al pasar", run ? `3 días con trotes de ${low} min y, hasta completar la semana, de ${mid}` : `3 días al ${low}% y, hasta completar la semana, al ${mid}%`),
        c.plan && step ? rule("bad", "Si empeora", "Dejas de correr unos días") : null, c.plan && !step ? rule("mid", "Al pasar", "Vuelves a tu plan de a poco") : null)), warn,
      step === 0 ? one("Pasé un día entero sin fiebre ni malestar", {como: "sano"}, "tr-main", "Anotado. Vuelves de a poco.") : back ? one(`Volver ${run ? "a lo" : "a mi peso"} de siempre, ahora`, {fin: true}, "tr-second", "Listo.") : one("Ya se me pasó", {como: "fue"}, "tr-main", "Qué bueno."),
      step === 0 ? null : one("Ahora tengo fiebre o me siento peor", {como: "peor"}, "tr-second", "Anotado. Descansa."));
  }

  // ------------------------------------------------------------------ tu rutina y tu vuelta
  function routine(box, st) {
    const {el, face} = kit(), now = AC().now, keys = Object.keys(now.r);
    if (!keys.length) return box.append(el("p", {}, "Todavía no tienes una rutina que adaptar."));
    const touched = k => now.r[k].e.some(r => r[5] === "cuidar" || r[5] === "pausa");
    if (st.fresh || !keys.includes(st.key)) st.key = [st.key, ...keys].find(k => now.r[k] && touched(k)) || (now.r[st.key] ? st.key : keys[0]);  // al empezar, una que cambie
    st.fresh = false;
    const rows = now.r[st.key].e, list = el("ul", {class: "mo-list"}, rows.map(([key, name, image, plan, before, how, , added, slow]) => {
      const mode = how || "igual";
      if (added) return el("li", {}, face(image), el("div", {}, el("b", {}, name), el("span", {}, plan)), el("em", {class: "mo-plus"}, now.plan ? "Lo suma el plan" : "Se suma por tu rodilla"));
      return el("li", {}, face(image), el("div", {}, el("b", {}, name), el("span", {}, plan), before ? el("small", {}, `antes ${before}`) : null),
        el("select", {"aria-label": `Qué hacer con ${name}`, "data-how": mode, onchange: e => {
          e.target.dataset.how = e.target.value;
          save({cambio: {ejercicio: key, como: e.target.value}}, "Guardando…");
        }}, Object.entries(HOW).map(([k, v]) => el("option", {value: k, selected: k === mode}, slow && k === "cuidar" ? "Lento" : v))));
    }));
    if (keys.length > 1) {
      box.append(el("select", {class: "mo-pick", "aria-label": "Rutina", onchange: e => { st.key = e.target.value; open.paint(); }},
        keys.map(k => el("option", {value: k, selected: k === st.key}, now.r[k].n))));
    }
    box.append(el("section", {}, list, touched(st.key) ? null : el("p", {class: "mo-said"}, "Nada de esta rutina carga esa zona: va como siempre.")));
    if (now.other && !now.plan && now.step < 6 && touched(st.key)) {
      box.append(el("section", {class: "mo-side"}, el("div", {}, el("b", {}, "Para no perder fuerza"), el("p", {}, `Series extra solo con ${now.other}: pueden ayudar a que el otro lado pierda menos.`)),
        el("button", {type: "button", class: "pl-switch", role: "switch", "aria-checked": String(now.sano), "aria-label": `Series solo con ${now.other}`, onclick: e => {
          const to = !now.sano;
          e.currentTarget.setAttribute("aria-checked", String(to));
          e.currentTarget.disabled = true;
          save({sano: to}, "Guardando…");
        }})));
    }
    box.append(el("p", {class: "tr-fine"}, `Tú decides qué hacer con cada uno.${now.leg ? " En el cardio, elige el que no la moleste." : ""}`));
  }

  // Lo que anotaste por cada sesión: se ve siempre y al tocarlo se corrige. Lo dibuja molestia.py (history).
  const diary = (log, run) => {
    const section = kit().el("section", {class: "mo-diary"}, kit().el("h4", {}, `Cuánto te ha molestado al ${run ? "correr" : "entrenar"}`)), rows = kit().el("div", {});
    rows.innerHTML = log;
    section.append(rows);
    return section;
  };

  // El plan de 4 etapas: dónde vas, qué ejercicio toca en cada una y las dos preguntas que lo mueven.
  const farewell = (text, stay) => {  // «Ya no me molesta»
    const {el, button} = kit(), end = el("div", {}, button("Ya no me molesta", () => end.replaceChildren(el("p", {class: "mo-said"}, "¿Cómo quieres volver?"),
      button("A mi peso de siempre, ahora", e => { e.currentTarget.disabled = true; save({fin: true}, "Guardando…", "Listo: vuelves a tu peso de siempre."); open.close(); }, "tr-main"),
      button(text, stay, "tr-second")), "tr-second"));
    return end;
  };
  const punto = value => save(value, "Guardando…", "Listo: ajusté tu rutina a donde duele.");
  function plan(box) {
    const {el, button, face} = kit(), data = AC(), now = data.now, p = now.plan;
    const rule = (css, name, text) => el("li", {}, el("em", {"data-l": css}, name), el("span", {}, text));
    let to = 0;
    const cards = el("ol", {class: "mo-stages"}, p.c.map((c, i) => {
      const n = i + 1, here = n === p.stage;
      const go = button(here ? "" : `${n < p.stage ? "Volver" : "Pasar"} a esta etapa`, () => {
        go.disabled = true;
        save({paso: c.to}, "Guardando…", `Listo: vas en la etapa ${n}.`);
      }, "tr-second");
      go.hidden = true;
      return el("li", {class: here ? "is-now" : "", onclick: e => {  // otra etapa: al tocarla se puede elegir, y al tocarla de nuevo se cierra
        if (here || c.off || e.target.closest("button") === go) return;
        to = to === n ? 0 : n;
        cards.querySelectorAll(":scope > li > .tr-second").forEach((b, j) => { b.hidden = j + 1 !== to; });
      }}, el("header", {}, el("i", {}, n < p.stage ? "✓" : String(n)), el("div", {}, el("b", {}, c.n), el("small", {}, c.off ? "Sin saltos: el plan se la salta" : c.s)), here ? el("em", {}, `semana ${p.week}`) : null),
        c.off ? null : c.e.map(([name, image, text]) => el("div", {class: "mo-one"}, face(image), el("span", {}, el("b", {}, name), el("small", {}, text)))), go);
    }));
    box.append(el("section", {}, el("div", {class: "mo-big"}, el("b", {}, p.stage ? `Etapa ${p.stage}` : "En pausa"), el("span", {}, p.stage ? p.said : "esa zona descansa")), el("p", {class: "mo-said"}, p.next)), diary(now.log, false),
      el("section", {}, cards), spots(data, now, punto, false) || "",
      el("section", {}, el("h4", {}, "Después de cada sesión"), el("ul", {class: "mo-rules"}, rule("ok", "0 a 5", "Se acepta, si a la mañana siguiente está como siempre"), rule("bad", "6 o más", "O amaneció peor: vuelves un paso"),
        rule("mid", "Prueba", "Una sentadilla a una pierna con 3 o menos: pasas de etapa"))),
      el("section", {class: "mo-side"}, el("div", {}, el("b", {}, "Con saltos"), el("p", {}, "Apágalo si no corres ni juegas a nada donde se salte.")),
        el("button", {type: "button", class: "pl-switch", role: "switch", "aria-checked": String(!!p.jumps), "aria-label": "Incluir los saltos", onclick: e => {
          e.currentTarget.setAttribute("aria-checked", String(!p.jumps));
          e.currentTarget.disabled = true;
          save({saltos: !p.jumps}, "Guardando…");
        }})),
      el("p", {class: "mo-warn"}, el("b", {}, "No es un diagnóstico. "), `Un kinesiólogo puede confirmar que es el tendón. Consulta también si ${now.slow ? "sigues igual después de 12 semanas, " : ""}aguantar el peso quieto la empeora o si ${data.sig}.`),
      farewell("Seguir con el plan", () => open.paint()),
      button("Prefiero solo bajar el peso", e => { e.currentTarget.disabled = true; save({plan: ""}, "Guardando…"); }, "mo-quiet"));
  }

  function back(box, st) {
    if (AC().now.plan) return plan(box);
    const {el, button} = kit(), data = AC(), now = data.now;
    st.to = null;
    const change = button("", () => { save({paso: st.to}, "Guardando…", st.to ? `Listo: vas en el paso ${st.to}.` : "Listo: la zona descansa."); st.to = null; change.disabled = true; }, "tr-main");
    const bars = el("div", {class: "mo-bars"}, data.st.slice(1).map((pct, i) => el("button", {type: "button", "aria-label": `Paso ${i + 1}: ${pct}% de tu peso`, class: i + 1 < now.step ? "is-done" : i + 1 === now.step ? "is-now" : "",
      onclick: e => {
        st.to = i + 1 === now.step ? null : i + 1;
        bars.querySelectorAll("button").forEach(b => b.classList.toggle("is-to", b === e.currentTarget && st.to !== null));
        change.hidden = st.to === null;
        change.textContent = `Cambiar al paso ${i + 1}`;
      }}, el("em", {}, `${pct}%`), el("i", {style: `height:${pct}px`}), el("small", {}, String(i + 1)))));
    change.hidden = true;
    const left = 2 - now.good, more = now.step === 0 ? "Vuelve al paso 1 cuando moleste 5 o menos." : now.step === 6 ? "Con dos sesiones buenas aquí, se cierra sola."
      : `${left === 1 ? "Falta 1 sesión buena" : "Faltan 2 sesiones buenas"} para subir. Toca otro paso si prefieres cambiarlo tú.`;
    const rule = (css, name, text) => el("li", {}, el("em", {"data-l": css}, name), el("span", {}, text));
    box.append(el("section", {}, el("div", {class: "mo-big"}, el("b", {}, now.step ? `Paso ${now.step}` : "En pausa"), el("span", {}, now.step ? `${data.st[now.step]}% de tu peso` : "esa zona descansa")), bars, el("p", {class: "mo-said"}, more), change), diary(now.log, false), spots(data, now, punto, false) || "",
      el("section", {}, el("h4", {}, "Cuándo cambia"), el("ul", {class: "mo-rules"}, rule("ok", "Sube", "2 sesiones seguidas con 3 o menos, sin amanecer peor"), rule("mid", "Se queda", "4 o 5, o todavía no son 2 sesiones"), rule("bad", "Baja", "6 o más, o amaneciste peor"))),
      now.can ? el("section", {class: "mo-side"}, el("div", {}, el("b", {}, "¿Duele ahí hace meses?"), el("p", {}, "Puede ser el tendón: necesita carga de a poco y paciencia. Hay un plan de 4 etapas.")),
        button("Empezarlo", e => { e.currentTarget.disabled = true; save({plan: "tendon"}, "Guardando…"); }, "mo-can")) : "",
      el("p", {class: "mo-warn"}, el("b", {}, "Consulta "), `${now.slow ? "a un kinesiólogo o médico: lleva más de 2 semanas sin mejorar. También " : ""}si ${data.sig}.`), farewell("De a poco, por los pasos", () => open.paint()));
  }

  // ------------------------------------------------------------------ al correr
  // Lo hace el servidor (cambia tu plan y tu reloj): se guarda aquí y sube solo. Mientras tanto, la tarjeta dice que está anotado.
  const waiting = text => {  // sin texto, vuelve lo que había
    document.querySelectorAll(".mo-box").forEach(box => {
      box.querySelector(".mo-wait")?.remove();
      const ask = box.querySelector(".mo-ask, .mo-in");
      if (ask) ask.style.display = text ? "none" : "";
      if (text) ask ? ask.after(kit().el("p", {class: "mo-slow mo-wait"}, text)) : box.querySelector(".mo-top")?.after(kit().el("p", {class: "mo-slow mo-wait"}, text));
    });
  };
  const send = (molestia, text) => {
    window.PulsarEntreno.later({accion: "plan-carrera", datos: {hacer: "molestia", molestia}, label: "Ajustando tus salidas…"});
    window.PulsarEntreno.say(`${text} Se pone al día en un minuto.`, 5000);
    waiting(`${text} Se pone al día en un minuto.`);
  };

  function jog(box, data, close) {
    const {el, button} = kit(), now = data.now, [easy, most] = now.l;
    let to = null;
    const change = button("", () => { send({paso: to}, "Anotado."); close(); }, "tr-main");
    change.hidden = true;
    const bars = el("div", {class: "mo-bars"}, data.w.slice(1).map((name, i) => el("button", {type: "button", "aria-label": `Paso ${i + 1}: ${data.say[i + 1]}`, class: i + 1 < now.step ? "is-done" : i + 1 === now.step ? "is-now" : "",
      onclick: e => {
        to = i + 1 === now.step ? null : i + 1;
        bars.querySelectorAll("button").forEach(b => b.classList.toggle("is-to", b === e.currentTarget && to !== null));
        change.hidden = to === null;
        change.textContent = `Cambiar al paso ${i + 1}`;
        said.textContent = to === null ? more : `Paso ${to}: ${data.say[to]}.`;
      }}, el("em", {}, name), el("i", {style: `height:${data.st[i + 1]}px`}), el("small", {}, String(i + 1)))));
    const left = 2 - now.good, more = now.step === 0 ? `Vuelves al paso 1 cuando moleste ${now.out} o menos${now.calm > 1 ? ` por ${now.calm} días` : ""}.` : now.step === 6 ? "Con dos salidas buenas aquí, se cierra sola."
      : `${left === 1 ? "Falta 1 salida buena" : "Faltan 2 salidas buenas"} para subir.${now.back ? ` Si todo va bien, tu plan completo vuelve el ${now.back}.` : ""}`;
    const said = el("p", {class: "mo-said"}, more), rule = (css, name, text) => el("li", {}, el("em", {"data-l": css}, name), el("span", {}, text));
    const end = el("div", {}, button("Ya no me molesta", () => end.replaceChildren(el("p", {class: "mo-said"}, "¿Cómo quieres volver?"),
      button("A correr como siempre, ahora", () => { send({fin: true}, "Listo."); close(); }, "tr-main"),
      button("De a poco, por los pasos", close, "tr-second")), "tr-second"));
    box.append(el("section", {}, el("div", {class: "mo-big"}, el("b", {}, now.step ? `Paso ${now.step}` : "Sin trotar"), el("span", {}, now.step ? data.say[now.step] : "esa zona descansa")), bars,
      el("p", {class: "mo-key"}, "Minutos de trote y de caminata en cada vuelta"), said, change), diary(now.log, true), spots(data, now, value => { send(value, "Anotado."); close(); }, true) || "",
      el("section", {}, el("h4", {}, "Cuándo cambia"), el("ul", {class: "mo-rules"}, rule("ok", "Sube", `2 salidas seguidas con ${easy} o menos, sin amanecer peor`), rule("mid", "Se queda", `${easy + 1} o ${most}, o todavía no son 2 salidas`),
        rule("bad", "Baja", `${most + 1} o más, o amaneciste peor`))),
      now.knee && now.spot.length ? "" : el("section", {class: "mo-side"}, el("div", {}, el("b", {}, "Mientras corres"), el("p", {}, now.tip))),
      el("p", {class: "mo-warn"}, el("b", {}, "No corras y consulta "), `${now.slow ? "a un kinesiólogo o médico: lleva más de 2 semanas sin mejorar. También " : ""}si ${data.sig}.`), end);
  }

  function running(tab) {
    const data = RUN(), K = kit(), box = K.el("div", {class: "mo-in-sheet"});
    if (!data) return;
    let close = () => {};
    const dialog = K.sheet("Tengo una molestia", done => { close = done; return [box]; }, {cls: "mo-sheet mo-jog"});
    const paint = to => {
      const ill = to === "resfrio", inside = K.el("div", {}), name = ill ? data.cold.on ? "Con un resfrío" : "Tengo una molestia" : data.now ? `Cuidando ${data.now.n}` : "Tengo una molestia";
      dialog.querySelector("h3").textContent = name;
      dialog.setAttribute("aria-label", name);
      box.replaceChildren(parts(data.now, to, paint), inside);
      if (ill) cold(inside, data, true, (resfrio, text) => { send({resfrio}, text); close(); });
      else if (data.now) jog(inside, data, close);
      else first(inside, answer => { send({empezar: answer}, "Anotado. Ajusto tus próximas salidas."); close(); }, data, true);
    };
    paint(tab || (data.now ? "vuelta" : "zona"));
  }

  function show(key, tab) {
    const K = kit(), st = {key, tab: tab || (AC().now ? "vuelta" : "zona"), to: null, wait: false, fresh: !!AC().now?.plan};
    const box = K.el("div", {class: "mo-in-sheet"});
    let close_ = () => {};
    const dialog = K.sheet("Tengo una molestia", close => { close_ = close; return [box]; }, {cls: "mo-sheet", onclose: () => { open = null; }});
    const title = text => { dialog.querySelector("h3").textContent = text; dialog.setAttribute("aria-label", text); };
    const paint = () => {
      const now = AC()?.now, ill = AC()?.cold?.on, top = dialog.scrollTop, inside = K.el("div", {});
      const go = k => { st.tab = k; paint(); };
      st.now = !!now;
      st.ill = JSON.stringify(ill || null);
      if (st.tab === "resfrio") {
        title(ill ? "Con un resfrío" : "Tengo una molestia");
        box.replaceChildren(parts(now, st.tab, go), inside);
        return cold(inside, AC(), false, (resfrio, text) => {
          const stay = window.PulsarMotor?.on() && !resfrio.fin && resfrio.como !== "fue";  // el teléfono lo calcula al momento: se ve cómo queda
          save({resfrio}, "Guardando…", stay ? text : `${text} Tus pesos cambian en unos segundos.`);
          if (!stay) close_();
        });
      }
      if (!now) {
        title("Tengo una molestia");
        box.replaceChildren(parts(now, "zona", go), inside);
        return first(inside, answer => {
          const here = window.PulsarMotor?.on();  // el teléfono lo calcula al momento; sin eso, lo hace el servidor
          st.wait = st.fresh = !!here;
          st.tab = "rutina";
          save({empezar: answer}, "Guardando…", here ? "Listo. Así queda tu rutina." : "Guardado aquí. Tus pesos cambian en unos segundos.");
          if (here) inside.replaceChildren(K.el("p", {class: "mo-said"}, "Preparando tu rutina…"));
          else close_();
        });
      }
      title(`Cuidando ${now.n}`);
      if (st.tab === "zona") st.tab = "vuelta";
      box.replaceChildren(parts(now, st.tab, go), inside);
      (st.tab === "rutina" ? routine : back)(inside, st);
      dialog.scrollTop = top;
    };
    open = {dialog, close: () => close_(), paint, st};
    paint();
  }

  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-ache-open], [data-run-ache]");
    if (!b) return;
    if (b.dataset.runAche) {
      const answer = JSON.parse(b.dataset.runAche), row = b.closest(".mo-told");
      if (row) {  // el servidor demora: mientras tanto se ve lo que pusiste
        b.parentElement.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
        if (answer.dolor) {
          const mark = row.querySelector("summary em");
          mark.textContent = answer.dolor.nivel;
          mark.dataset.l = b.dataset.l;
          row.querySelector("summary b").textContent = `Anotaste ${answer.dolor.nivel} de 10`;
        }
        row.open = false;
      }
      send(answer, "Anotado.");
    }
    else if (b.dataset.acheOpen === "correr") running(b.dataset.acheTab);
    else if (AC()) show(b.closest("[data-rt]")?.dataset.rt || "", b.dataset.acheTab);
  });

  window.PulsarMolestia = {
    failed: () => waiting(""),  // el servidor dijo que no: se puede volver a responder
    refresh() {  // la página se volvió a dibujar: la hoja abierta muestra lo nuevo
      if (window.PulsarEntreno.queued("plan-carrera")) waiting("Anotado. Se pone al día en un minuto.");  // lo que respondiste todavía va en camino
      const days = AC()?.now?.days || {};  // «Cómo te fue» está en Hoy, que no se vuelve a dibujar aquí
      document.querySelectorAll("#ultimo-entreno .mo-told").forEach(row => {
        const fresh = days[row.dataset.moDay];
        if (fresh && !row.querySelector("[data-run-ache]") && fresh !== row.outerHTML) row.outerHTML = fresh;
      });
      if (!open?.dialog.isConnected) return;
      if (open.st.tab === "resfrio") {  // solo si cambió: si no, se perdería lo que estás eligiendo
        const ill = AC()?.cold?.on;
        if (JSON.stringify(ill || null) !== open.st.ill) ill ? open.paint() : open.close();
      } else if (AC()?.now) open.paint();
      else if (!open.st.wait && open.st.now) open.close();  // se cerró la molestia
    },
  };
})();

// Escrito por Matías Hernán
// El foco de fuerza (fuerza_vista.py): elegir el ejercicio, los días y las semanas en Ajustes, y dejarlo. Todo se guarda como cualquier ajuste del gimnasio.
(() => {
  "use strict";
  const kit = () => window.PulsarEntreno.kit;
  const box = () => document.querySelector("[data-fz]");
  const on = (b, yes) => b.setAttribute("aria-pressed", String(yes));
  const chosen = (root, name) => root.querySelector(`[data-fz-${name}][aria-pressed=true]`);

  // En tu semana puede caber en uno, dos o tres días: los que no caben no se pueden tocar.
  function fit(root) {
    const most = Number(chosen(root, "lift")?.dataset.most || 3), days = Array.from(root.querySelectorAll("[data-fz-days]"));
    days.forEach(b => { b.disabled = Number(b.dataset.fzDays) > most; });
    if (chosen(root, "days")?.disabled) days.forEach(b => on(b, Number(b.dataset.fzDays) === most));
    const said = root.querySelector("[data-fz-said]");
    said.textContent = most > 2 ? said.dataset.usual : most > 1 ? "Con 2 se gana más que con 1. En tu semana caben 2 días." : "En tu semana cabe un día.";
  }
  function pick(root, tile) {
    root.querySelectorAll("[data-fz-lift]").forEach(b => on(b, b === tile));
    fit(root);
  }
  // Uno que no estaba entre los seis: su cuadro queda primero, ya elegido.
  function add(root, row) {
    const grid = root.querySelector(".fz-grid"), known = grid.querySelector(`[data-fz-lift="${CSS.escape(row[0])}"]`);
    if (known) return pick(root, known);
    grid.querySelector("[data-fz-found]")?.remove();
    const {el, face} = kit();
    const tile = el("button", {type: "button", class: "fz-tile", "data-fz-lift": row[0], "data-fz-found": "", "data-most": String(JSON.parse(root.dataset.keys)[row[0]] || 1), "aria-label": row[1]},
      face(row[4]), el("b", {}, row[1]), el("small", {}, "El que buscaste"));
    grid.prepend(tile);
    pick(root, tile);
  }

  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-fz-lift], [data-fz-days], [data-fz-weeks], [data-fz-find], [data-fz-start], [data-fz-stop], [data-fz-again]");
    if (!b) return;
    const d = b.dataset, root = b.closest("[data-fz]");
    if ("fzLift" in d) return pick(root, b);
    if ("fzDays" in d || "fzWeeks" in d) {
      b.parentElement.querySelectorAll("button").forEach(x => on(x, x === b));
      return;
    }
    if ("fzFind" in d) return window.PulsarBuscar?.({title: "¿Cuál quieres subir?", only: Object.keys(JSON.parse(root.dataset.keys)), take: row => add(root, row)});
    if ("fzStart" in d) {
      b.disabled = true;
      return kit().program({foco: {empezar: {ejercicio: chosen(root, "lift").dataset.fzLift, dias: Number(chosen(root, "days").dataset.fzDays), semanas: Number(chosen(root, "weeks").dataset.fzWeeks)}}},
        "Armando tu foco de fuerza…", "Listo. Tus rutinas cambian en unos segundos.");
    }
    if ("fzStop" in d) {  // con dos toques: lo que llevas se guarda, pero el foco no se retoma
      if (!b.classList.contains("armed")) {
        b.classList.add("armed");
        b.textContent = "¿Dejarlo? Toca otra vez";
        return void setTimeout(() => { b.classList.remove("armed"); b.textContent = "Dejar el foco"; }, 4000);
      }
      b.disabled = true;
      return kit().program({foco: {cerrar: true}}, "Guardando…", "Listo. Vuelves a tu rutina normal en unos segundos.");
    }
    // «¿Y ahora?»: te lleva a Ajustes con ese ejercicio ya elegido
    document.querySelector("[data-gy-to=ajustes]")?.click();
    const to = box();
    if (!to) return;
    const fold = to.closest("details");
    if (fold) fold.open = true;
    const tile = to.querySelector(`[data-fz-lift="${CSS.escape(d.fzAgain)}"]`);
    if (tile) pick(to, tile);
    else window.PulsarHallar?.("", "").filter(r => r[0] === d.fzAgain).slice(0, 1).forEach(r => add(to, r));
    (fold || to).scrollIntoView({block: "start"});
  });

  window.PulsarFuerza = {mount() { const root = box(); if (root) fit(root); }};  // la página se acaba de dibujar
})();

// Escrito por Matías Hernán
// La historia de un ejercicio (historia.py): se dibuja al abrirlo. «Tu mejor serie» une la mejor de cada sesión, con los kilos de alto y las repeticiones escritas;
// «Serie por serie» muestra las repeticiones de cada serie en tus últimas sesiones. Al pasar el dedo se lee ese día y al soltar vuelve el último. También mueve los
// meses de «Tus récords».
(() => {
  "use strict";
  const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const LIGHT = {1: "semana de descarga", 2: "más liviano a propósito"}, LAST = 6, W = 320, GAP = 2.6;
  const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
  const kg = v => String(Math.round(v * 100) / 100).replace(".", ",");
  const time = d => Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10));
  const day = d => `${+d.slice(8, 10)} ${MONTHS[+d.slice(5, 7) - 1]}`;
  const ago = d => {
    const now = new Date(), n = Math.round((Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - time(d)) / 864e5);
    return n < 1 ? "hoy" : n === 1 ? "ayer" : n < 14 ? `hace ${n} días` : n < 60 ? `hace ${Math.round(n / 7)} semanas` : `hace ${Math.round(n / 30.4)} meses`;
  };
  const when = x => [day(x[0]), ago(x[0]), LIGHT[x[3]]].filter(Boolean).join(" · ");
  const text = (x, y, said, more = "") => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" ${more}>${said}</text>`;

  // Tu mejor serie de cada sesión. Un cambio chico no se agranda: el alto abarca al menos un 6% de lo que levantas.
  function best(days) {
    const H = 184, L = 10, R = 282, T = 30, B = 152, tops = days.map(x => x[1][x[2]]), kilos = tops.map(s => s[0]);
    let lo = Math.min(...kilos), hi = Math.max(...kilos);
    const room = Math.max((hi - lo) * 0.18, hi * 0.03);
    lo -= room; hi += room;
    const t0 = time(days[0][0]), t1 = time(days[days.length - 1][0]), x = d => L + (R - L) * (time(d) - t0) / (t1 - t0 || 1), y = v => B - (B - T) * (v - lo) / (hi - lo);
    const step = [0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100].find(s => (hi - lo) / s <= 4) || 200, lines = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) lines.push(`<line class="hi-grid" x1="0" x2="${R + 6}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/>${text(W, y(v) + 4, kg(v), 'text-anchor="end"')}`);
    const spots = days.map((d, i) => [x(d[0]), y(kilos[i])]), names = [];
    for (let m = new Date(t0); m.getTime() <= t1; m = new Date(Date.UTC(m.getUTCFullYear(), m.getUTCMonth() + 1, 1))) {  // cada mes, donde empieza
      const at = clamp(L + (R - L) * (m.getTime() - t0) / (t1 - t0 || 1), L, R);
      names.push([at, MONTHS[m.getUTCMonth()]]);
    }
    const gap = names.length > 1 ? Math.ceil(30 / Math.max((R - L) / names.length, 1)) : 1;
    const shown = names.filter(([at], i) => i % gap === 0 && at < R - 8 && !(i === 0 && names[gap] && names[gap][0] - at < 26));
    const told = [];  // las repeticiones que caben sin encimarse; la última, siempre
    spots.forEach((p, i) => {
      if (i === spots.length - 1) while (told.length && p[0] - spots[told[told.length - 1]][0] < 21) told.pop();
      if (i === spots.length - 1 || !told.length || p[0] - spots[told[told.length - 1]][0] >= 21) told.push(i);
    });
    const draw = (n, live) => `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">${lines.join("")}${(shown.length ? shown : names.slice(0, 1)).map(([at, name]) => text(at, B + 22, name, at < 14 ? "" : 'text-anchor="middle"')).join("")}
${live ? `<line class="hi-at" x1="${spots[n][0].toFixed(1)}" x2="${spots[n][0].toFixed(1)}" y1="${T - 14}" y2="${B}"/>` : ""}<polyline points="${spots.map(p => p.map(v => v.toFixed(1)).join()).join(" ")}"/>
${spots.map((p, i) => `<circle class="${i === n ? "hi-now" : ""}${days[i][3] ? " hi-light" : ""}" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="${i === n ? 5.5 : 3.8}"/>`).join("")}${live ? "" : told.map(i => text(spots[i][0], spots[i][1] - 10, tops[i][1], 'class="hi-v" text-anchor="middle"')).join("")}</svg>`;
    const light = days.some(x => x[3]) ? "<span><i class='hi-o'></i>Más liviano a propósito</span>" : "";
    return {draw, size: days.length, say: n => `${kg(kilos[n])} kg × ${tops[n][1]}`, day: n => days[n], near: f => spots.reduce((a, p, i) => Math.abs(p[0] - f * W) < Math.abs(spots[a][0] - f * W) ? i : a, 0),
      key: `<span>La altura son los kilos; el número, las repeticiones.</span>${light}`, about: "Tu mejor serie de cada sesión"};
  }

  // Las repeticiones de cada serie, sesión por sesión.
  function sets(every) {
    const days = every.slice(-LAST), H = 190, T = 24, B = 146, high = Math.max(...days.flatMap(x => x[1].map(s => s[1]))), slot = W / Math.max(days.length, 3);
    const most = Math.max(...days.map(x => x[1].length)), bar = Math.min((slot - 6) / most - GAP, 14), left = (W - slot * days.length) / 2, ends = new Set(days.flatMap(x => x[1].map(s => s[2])));
    const mixed = days.some(x => new Set(x[1].map(s => s[0])).size > 1);
    const draw = (n, live) => `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true"><line class="hi-base" x1="0" x2="${W}" y1="${B}" y2="${B}"/>${days.map((x, i) => {
      const from = left + i * slot + (slot - x[1].length * (bar + GAP) + GAP) / 2, middle = left + i * slot + slot / 2;
      return `<g${live && i !== n ? ' class="hi-dim"' : ""}>${x[1].map((s, j) => {
        const at = from + j * (bar + GAP), up = B - Math.max((B - T) * s[1] / high, 4), r = Math.min(3, bar / 2);
        return `<path class="hi-e${s[2]}" d="M${at.toFixed(1)} ${B}V${(up + r).toFixed(1)}q0-${r} ${r}-${r}h${(bar - 2 * r).toFixed(1)}q${r} 0 ${r} ${r}V${B}z"/>${text(at + bar / 2, up - 5, s[1], `class="hi-v" text-anchor="middle" style="font-size:${bar < 9 ? 8 : bar < 12 ? 9.5 : 10.5}px"`)}`;
      }).join("")}${text(middle, B + 18, kg(Math.max(...x[1].map(s => s[0]))), 'class="hi-v" text-anchor="middle"')}${text(middle, B + 35, day(x[0]), 'text-anchor="middle"')}</g>`;
    }).join("")}</svg>`;
    const say = n => {
      const done = days[n][1];
      return done.every(s => s[0] === done[0][0]) ? `${kg(done[0][0])} kg × ${done.map(s => s[1]).join(" · ")}` : done.map(s => `${kg(s[0])}×${s[1]}`).join(" · ");
    };
    const key = [[1, "Te quedaban repeticiones"], [2, "Al fallo"], [0, "Sin RPE anotado"]].filter(([e]) => ends.has(e)).map(([e, name]) => `<span><i class="hi-e${e}"></i>${name}</span>`).join("");
    return {draw, size: days.length, say, day: n => days[n], near: f => clamp(Math.floor((f * W - left) / slot), 0, days.length - 1),
      key: `${key}<span>Debajo, ${mixed ? "el peso más alto de ese día" : "los kilos de ese día"}.</span>`, about: "Las repeticiones de cada serie en tus últimas sesiones"};
  }

  function build(fold) {
    const places = JSON.parse(fold.dataset.hi), box = document.createElement("div");
    let at = 0, mode = "best";
    box.className = "hi-in";
    box.innerHTML = `${places.length > 1 ? `<select aria-label="Gimnasio">${places.map(([name], i) => `<option value="${i}">${esc(name)}</option>`).join("")}</select>` : `<p class="hi-where">${esc(places[0][0])}</p>`}
<div class="seg" role="group" aria-label="Qué ver"><button type="button" data-hi-mode="best">Tu mejor serie</button><button type="button" data-hi-mode="sets">Serie por serie</button></div>
<p class="hi-read" aria-live="polite"><b></b><span></span></p><div class="hi-plot" role="img" tabindex="0"></div><p class="hi-key"></p>`;
    fold.append(box);
    const plot = box.querySelector(".hi-plot"), number = box.querySelector(".hi-read b"), note = box.querySelector(".hi-read span"), seg = box.querySelector(".seg");
    let chart = null, shown = null, held = false;
    const show = n => {  // null: nadie lo está tocando, va la última sesión
      if (n === shown && plot.firstChild) return;
      shown = n;
      const i = n === null ? chart.size - 1 : n;
      plot.innerHTML = chart.draw(i, n !== null);
      number.textContent = chart.say(i);
      number.classList.toggle("is-long", number.textContent.length > 22);
      note.textContent = when(chart.day(i));
    };
    const paint = () => {
      const days = places[at][1], few = days.length < 3;  // con una o dos sesiones no hay línea que dibujar
      seg.hidden = few;
      seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.hiMode === mode)));
      chart = few || mode === "sets" ? sets(days) : best(days);
      box.querySelector(".hi-key").innerHTML = chart.key;
      plot.setAttribute("aria-label", `${chart.about}. Con las flechas pasas de una a otra.`);
      plot.textContent = "";
      shown = undefined;
      show(null);
    };
    const under = e => { const r = plot.getBoundingClientRect(); show(chart.near((e.clientX - r.left) / r.width)); };
    const back = () => { held = false; show(null); };
    plot.addEventListener("pointerdown", e => { if (e.isPrimary) { held = true; under(e); } });
    plot.addEventListener("pointermove", e => { if (e.isPrimary && (held || e.pointerType === "mouse")) under(e); });
    ["pointerup", "pointercancel", "pointerleave"].forEach(name => plot.addEventListener(name, e => { if (name !== "pointerup" || e.pointerType !== "mouse") back(); else held = false; }));
    plot.addEventListener("contextmenu", e => { if (held) e.preventDefault(); });
    plot.addEventListener("keydown", e => {
      const move = {ArrowLeft: -1, ArrowRight: 1}[e.key];
      if (!move) return;
      e.preventDefault();
      show(clamp((shown === null ? chart.size - 1 : shown) + move, 0, chart.size - 1));
    });
    plot.addEventListener("blur", back);
    seg.addEventListener("click", e => { const b = e.target.closest("[data-hi-mode]"); if (b) { mode = b.dataset.hiMode; paint(); } });
    box.querySelector("select")?.addEventListener("change", e => { at = Number(e.target.value); paint(); });
    paint();
  }

  document.addEventListener("toggle", event => {
    const fold = event.target;
    if (fold.matches?.("[data-hi]") && fold.open && !fold.querySelector(".hi-in")) build(fold);
  }, true);

  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-rx-go], [data-rx-all]");
    if (!b) return;
    if ("rxAll" in b.dataset) {
      const late = Array.from(b.parentElement.querySelectorAll(".rx-late")), open = late[0].hidden;
      late.forEach(x => { x.hidden = !open; });
      b.textContent = open ? "Ver menos" : `Ver los ${b.parentElement.querySelectorAll("li").length}`;
      return;
    }
    const box = b.closest("[data-rx]"), all = Array.from(box.querySelectorAll("[data-rx-month]")), now = clamp(all.findIndex(x => !x.hidden) + Number(b.dataset.rxGo), 0, all.length - 1);
    all.forEach((x, i) => { x.hidden = i !== now; });
    box.querySelector("[data-rx-go='-1']").disabled = now === 0;
    box.querySelector("[data-rx-go='1']").disabled = now === all.length - 1;
  });
})();

// Escrito por Matías Hernán
// Los papers de «Qué hay detrás de Pulsar» (papel_vista.py). Se leen aquí mismo, página por página: en el teléfono, un toque acerca la columna que tocas y otro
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

  function read(pages, url, name, title) {
    const small = document.documentElement.clientWidth < 760;
    const close = make("button", {type: "button", className: "pill", textContent: "Cerrar"});
    const keep = make("button", {type: "button", className: "pill", textContent: "Descargar PDF"});
    const inner = make("div", {className: "paper-pages"});
    const view = make("div", {className: "paper-view", tabIndex: 0}, inner);
    const dialog = make("dialog", {className: "paper-read"}, make("header", {}, close, make("span", {textContent: small ? "Toca para acercar" : ""}), keep), view);
    dialog.setAttribute("aria-label", title);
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
    if (open) read(JSON.parse(open.dataset.paper), open.dataset.paperPdf, open.dataset.paperName, open.dataset.paperTitle);
    else if (link && touch() && navigator.canShare) {
      event.preventDefault();
      save(link.getAttribute("href"), link.download);
    }
  });
})();
