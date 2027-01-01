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
