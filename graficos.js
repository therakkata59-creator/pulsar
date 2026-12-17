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
        const what = a.km !== null ? `${fmt(a.km, 2)} km` : a.g && a.g.s ? `${a.g.s} series` : clock(a.t);
        const flag = a.spike ? scaleSwatch(SPIKES[a.spike[1]] || 3) : "";
        return `<button type="button" class="chip act-chip" data-act-open aria-label="${esc(`${a.n}: ${what}. Ver el día completo`)}">` +
          `${flag}<b>${esc(a.k)}</b><span>${what}</span></button>`;
      }).join("") || '<span class="chip chip-none">Descanso</span>') + "</div>";
      if (!acts.length) return out + '<p class="muted dc-rest">Sin actividades: día de descanso.</p>';
      return out + '<ul class="dc-acts">' + acts.map(a => {
        const g = a.g;  // lo anotado en Hevy
        const stats = [a.km !== null ? `${fmt(a.km, 2)} km` : "", clock(a.t), a.p || "", a.hr ? `${a.hr} lpm` : "",
          g ? `${g.s} series duras` : "", g && g.e !== null ? `RPE ${fmt(g.e, 1)}` : "",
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
        html.classList.remove("pulsar-lock");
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
      const dated = $$("[data-chart]").filter(c => CHARTS[c.dataset.chart] && CHARTS[c.dataset.chart].time);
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
      window.PulsarPlan = {added};
      const label = plan.querySelector("[data-action=hevy-send] .label");
      const name = () => {
        const n = added().length;
        if (label && !label.closest("button").disabled) label.textContent = n ? `Mandar a Hevy con ${n} más` : "Mandar a Hevy";
      };
      plan.querySelectorAll("[data-plan-add]").forEach(x => on(x, "change", name));
      const show = key => {
        panels.forEach(p => { p.hidden = p.dataset.planId !== key; });
        plan.toggleAttribute("data-plan-none", !panels.some(p => p.dataset.planId === key));
        name();
      };
      const choose = key => {
        if (!key && !pick.querySelector("option[value='']")) pick.prepend(new Option("Elige tu rutina…", ""));
        pick.value = key;
        pick.dispatchEvent(new Event("change"));
      };
      const inside = (x, gym) => !x.dataset.gym || x.dataset.gym === gym;
      // cambiar de gimnasio: sus rutinas, sus pesos y, si va con el programa, la misma sesión en ese lugar
      const move = gym => {
        gyms.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.gymTo === gym)));
        [...cards, ...plan.querySelectorAll("[data-note]")].forEach(c => { c.hidden = !inside(c, gym); });
        plan.querySelectorAll(".rt-list").forEach(list => {
          list.classList.toggle("is-empty", !Array.from(list.children).some(c => !c.hidden));
        });
        root.querySelectorAll("[data-gym-only]").forEach(x => { x.hidden = x.dataset.gymOnly !== gym; });
      };
      const current = () => cards.find(c => c.dataset.rt === pick.value);
      gyms.forEach(b => on(b, "click", () => {
        const before = current(), gym = b.dataset.gymTo;
        move(gym);
        store(KEYS.gym, JSON.stringify({day, key: gym}));
        if (before && inside(before, gym)) return;
        choose((cards.find(c => c.dataset.gym === gym && c.hasAttribute("data-next")) || {dataset: {rt: ""}}).dataset.rt);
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
      openPlan = () => {
        if (!panels.some(p => p.dataset.planId === pick.value)) return false;
        listAt = scroller().scrollTop;
        showPart("entrenar");
        view(pick.value);
        scroller().scrollTop = tabTop();
        return true;
      };
      cards.forEach(c => on(c, "click", () => {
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
        const next = cards.find(c => c.dataset.gym === here.dataset.gymTo && c.hasAttribute("data-next"));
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

    // Cambiar, vetar o volver a permitir ejercicios: se junta todo y se guarda de una vez.
    const editBar = $("[data-pg-bar]");
    let edits = {cambios: {}, libres: {}, vetar: [], permitir: []};
    if (editBar) {
      const swaps = Array.from(root.querySelectorAll("[data-swap-twins]"), box => {  // una página guardada de antes no los trae
        const radios = Array.from(box.querySelectorAll("input")), first = box.querySelector("input:checked");
        return {box, radios, first, gym: box.dataset.gym, slot: box.dataset.swap, twins: JSON.parse(box.dataset.swapTwins), all: false, free: new Map(),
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
        const found = x.value !== x.first.value && x.free.get(x.value), note = x.box.querySelector("[data-swap-note]");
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
      // «Buscar otro ejercicio»: toda la lista de Hevy, en su propia vista
      const finder = $("[data-finder]");
      if (finder) {
        const all = JSON.parse(finder.dataset.finder), part = name => finder.querySelector(`[data-find-${name}]`);
        const text = part("text"), muscle = part("muscle"), gear = part("gear"), list = part("list"), more = part("more");
        const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
        // los nombres de Hevy vienen en inglés: estas palabras también se entienden en español
        const WORDS = {sentadilla: "squat", banca: "bench", remo: "row", jalon: "pulldown", dominada: "pull up", prensa: "leg press", zancada: "lunge",
          estocada: "lunge", fondo: "dip", aperturas: "fly", elevacion: "raise", lateral: "lateral", rumano: "romanian", extension: "extension", plancha: "plank",
          inclinado: "incline", declinado: "decline", sentado: "seated", acostado: "lying", hombro: "shoulder", encogimiento: "shrug", frances: "skullcrusher",
          "peso muerto": "deadlift", flexiones: "push up", gemelos: "calf", polea: "cable"};
        const rows = all.x.map(([key, name, group, tool, image]) => ({key, name, group, tool, image, text: plain(`${name} ${all.m[group]} ${tool}`)}));
        let target = null, limit = 40;
        const draw = () => {
          let asked = plain(text.value).trim();
          const spanish = Object.entries(WORDS).filter(([es]) => asked.includes(es) || asked.length > 3 && es.startsWith(asked));
          const hits = (row, words) => words.split(/\s+/).every(w => row.text.includes(w));
          const translated = spanish.reduce((t, [es, en]) => t.includes(es) ? t.replace(new RegExp(`${es}(e?s)?`), en) : en, asked);
          const gym = all.g[target.gym];
          const here = new Set(target.box.closest(".plan-list") ? Array.from(target.box.closest(".plan-list").querySelectorAll("[data-ban-item]"), x => x.dataset.banItem) : []);
          const found = rows.filter(r => (!muscle.value || r.group === muscle.value) && (!gear.value || r.tool === gear.value)
            && (!asked || hits(r, asked) || hits(r, translated)));
          found.sort((a, b) => (gym.s[b.key] || 0) - (gym.s[a.key] || 0) || a.name.localeCompare(b.name));
          list.replaceChildren(...found.slice(0, limit).map(r => {
            const li = document.createElement("li"), b = document.createElement("button"), face = document.createElement("span"), said = document.createElement("span");
            b.type = "button";
            face.className = "ex-face";
            face.append(document.querySelector(".ex-face .ex-none").cloneNode(true));
            if (r.image) {
              const img = new Image(60, 60);
              Object.assign(img, {className: "ex-pic", alt: "", loading: "lazy", referrerPolicy: "no-referrer"});
              img.addEventListener("error", () => { img.hidden = true; });
              img.src = r.image;
              face.append(img);
            }
            const name = document.createElement("b"), small = document.createElement("small"), n = gym.s[r.key];
            name.textContent = r.name;
            const warn = here.has(r.key) ? "ya está en esta rutina" : gym.v.includes(r.key) ? "lo vetaste aquí" : !gym.e.includes(r.tool) ? "no marcaste ese equipo aquí" : "";
            small.textContent = [all.m[r.group], r.tool, n ? `${n} ${n === 1 ? "sesión" : "sesiones"}` : "", warn].filter(Boolean).join(" · ");
            b.disabled = here.has(r.key);
            said.append(name, small);
            b.append(face, said);
            b.addEventListener("click", () => take(r));
            li.append(b);
            return li;
          }));
          if (!found.length) {
            const li = document.createElement("li");
            li.className = "finder-none";
            li.textContent = muscle.value || gear.value ? "Nada con eso. Prueba con todos los músculos y todo el equipo." : "Nada con ese nombre.";
            list.append(li);
          }
          more.hidden = found.length <= limit;
        };
        const take = r => {
          const x = target, gym = all.g[x.gym];
          let radio = x.radios.find(o => o.value === r.key);
          if (!radio) {
            const card = x.first.closest("label").cloneNode(true);
            radio = card.querySelector("input");
            radio.value = r.key;
            radio.defaultChecked = radio.checked = false;  // la copia viene marcada: al sumarla desmarcaría la otra sin repintarla
            card.querySelector("b").textContent = r.name;
            card.querySelector("small").textContent = gym.s[r.key] ? `${gym.s[r.key]} sesiones` : "nuevo para ti";
            card.querySelector(".ex-face").replaceWith(faceOf(r));
            x.box.querySelector(".sw-list").append(card);
            x.radios.push(radio);
            on(radio, "change", paint);
            const was = x.box.dataset.swapGroup, sets = x.box.dataset.swapSets;
            x.free.set(r.key, [r.group !== was ? `Es de ${all.m[r.group].toLowerCase()}: ${all.m[was].toLowerCase()} pierde unas ${sets} series por semana en este plan.` : "",
              gym.v.includes(r.key) ? "Lo habías vetado aquí: al guardarlo se permite de nuevo en este gimnasio." : "",
              gym.e.includes(r.tool) ? "" : "No marcaste ese equipo en este gimnasio, pero lo pongo igual."].filter(Boolean).join(" "));
          }
          radio.checked = true;
          finder.close();
          paint();
          radio.closest("label").scrollIntoView({block: "center"});
        };
        const faceOf = r => {
          const face = Array.from(list.querySelectorAll("b")).find(b => b.textContent === r.name).closest("button").querySelector(".ex-face").cloneNode(true);
          return face;
        };
        root.querySelectorAll("[data-find-open]").forEach(b => on(b, "click", () => {
          target = swaps.find(x => x.box.contains(b));
          text.value = "";
          gear.value = "";
          muscle.value = target.box.dataset.swapGroup;
          limit = 40;
          draw();
          finder.showModal();
          finder.scrollTop = 0;
        }));
        const again = () => { limit = 40; draw(); finder.scrollTop = 0; };
        on(text, "input", () => { if (text.value.trim() && muscle.value === target.box.dataset.swapGroup) muscle.value = ""; again(); });  // al escribir se busca en todos
        on(muscle, "change", again);
        on(gear, "change", again);
        on(more, "click", () => { limit += 60; draw(); });
        on(part("close"), "click", () => finder.close());
      }
      bans.forEach(b => on(b, "click", () => toggle("vetar", b.dataset.ban, b.dataset.where)));
      allows.forEach(b => on(b, "click", () => toggle("permitir", b.dataset.allow, b.dataset.where)));
      on(editBar.querySelector("[data-pg-undo]"), "click", () => {
        edits = {cambios: {}, libres: {}, vetar: [], permitir: []};
        swaps.forEach(x => { x.first.checked = true; x.all = false; });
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
    if (window.PulsarCarrera) window.PulsarCarrera.mount(root);  // tu plan de carrera (carrera.js)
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
      const SCALE = 20;  // plan_semanal.SCALE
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
    // El mapa del cuerpo: de los últimos 7 días o el promedio; al tocar un músculo se ve de dónde vienen sus series.
    const map = $(".map-card");
    if (map) {
      const detail = map.querySelector("[data-map-detail]");
      const marked = Array.from(map.querySelectorAll("[data-m]"));
      let muscle = null;
      const paint = () => {
        const row = muscle && map.querySelector(`.bm-list [data-m="${muscle}"]`);
        map.classList.toggle("has-sel", !!row);
        marked.forEach(m => m.classList.toggle("on", !!row && m.dataset.m === muscle));
        detail.textContent = row ? row.dataset[`t${map.dataset.map}`] : detail.dataset.idle;
      };
      marked.forEach(m => on(m, "click", () => { muscle = muscle === m.dataset.m ? null : m.dataset.m; paint(); }));
      const picker = map.querySelector("[data-map-picker]");
      picker.hidden = false;
      picker.querySelectorAll("[data-map-to]").forEach(b => on(b, "click", () => {
        map.dataset.map = b.dataset.mapTo;
        picker.querySelectorAll("[data-map-to]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
        paint();
      }));
      detail.hidden = false;
      paint();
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
      glances.classList.add("is-live");
      arrange(null);
      cards.forEach(card => on(card.querySelector("summary"), "click", event => {
        event.preventDefault();
        const before = card.getBoundingClientRect().top;
        arrange(card.open ? null : card);
        scroller().scrollTop += card.getBoundingClientRect().top - before;  // queda a la misma altura en que la tocaste
      }));
      on(twoColumns, "change", () => arrange(null));
    }
    // Tu semana y cómo te fue en cada entrenamiento: las flechas pasan por los anteriores.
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
    const training = $(".training-card");
    const showTraining = pages(training, "training");
    if (showTraining) {
      training.querySelectorAll("[data-training-same]").forEach(p => { p.hidden = false; });
      training.querySelectorAll("[data-training-to]").forEach(b => on(b, "click", () => {
        showTraining(Number(b.dataset.trainingTo));
        training.scrollIntoView({behavior: "smooth", block: "start"});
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
        places[before] = y;
        if (move) scroller().scrollTop = key in places ? places[key] : Math.min(y, tabTop());
      }
      for (const view of views.values()) {  // lo que cambió mientras no se veía: período, tema o el ancho de la pantalla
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
    const goTo = target => {
      if (!target) return false;
      const holder = target.closest("[data-in]");
      const same = !holder || holder.dataset.in === html.dataset.tab;
      const part = target.closest("[data-gy]");
      if (part) showPart(part.dataset.gy);
      if (!same || part) showTab(holder.dataset.in, {move: false});
      const fold = target.closest("details");
      if (fold) fold.open = true;  // una tarjeta cerrada se abre al llegar a ella
      target.scrollIntoView({behavior: same ? "smooth" : "auto", block: "start"});
      return true;
    };
    $$("[data-goto]").forEach(b => on(b, "click", () => {
      goTo(root.querySelector("#" + CSS.escape(b.dataset.goto)));
      if (b.hasAttribute("data-plan-go")) openPlan();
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
    async function ask(button, datos, text, note) {
      const run = window.PulsarPlanCarrera;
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
      const yes = b.dataset.raceAccept === "1";
      ask(b, {hacer: "responder", cambio: b.dataset.raceAnswer, acepta: yes}, yes ? "Ajustando tu plan…" : "Guardando…");
    }));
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
    const f = dialog.querySelector("form"), {datos: data, meta} = JSON.parse(f.dataset.raceForm);
    const $ = s => dialog.querySelector(s), $$ = s => Array.from(dialog.querySelectorAll(s));
    const state = {step: 1, km: null, other: false, days: new Set(data ? data.dias : [1, 3, 6]), long: data ? data.largo : 6};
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
        dias: [...state.days].sort(), largo: state.long}, state.from ? "Trayendo tus entrenamientos…" : "Armando tu plan…", true);
      if (!result) return;
      if (result.ok) dialog.close();
      else error(result.message || "No se pudo. Vuelve a intentar.");
    }

    function check() {
      if (state.step === 1) {
        if (state.other) state.km = typed(f.km.value);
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
      if (meta) {
        f.fecha.value = meta.fecha;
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
      show(1);
      if (!data) {
        $$("[data-race-step]").forEach(x => { x.hidden = true; });
        $("[data-race-next]").hidden = true;
        error("Todavía no hay ninguna salida a correr en tus datos. Sal a trotar 20 minutos con el reloj, actualiza Pulsar y arma el plan.");
      }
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
