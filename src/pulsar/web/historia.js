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
