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
