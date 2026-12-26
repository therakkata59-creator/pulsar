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
