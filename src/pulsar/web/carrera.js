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
