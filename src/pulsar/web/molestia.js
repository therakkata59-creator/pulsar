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
