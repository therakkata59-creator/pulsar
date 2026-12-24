// Escrito por Matías Hernán
// «Tengo una molestia»: decir dónde y cuánto molesta, ver qué ejercicios bajan de peso y volver de a poco. Las reglas viven en molestia.py;
// aquí solo se elige y se muestra. Los datos llegan en window.PulsarGimnasio.ac y lo que cambias va por la fila de entreno.js.
(() => {
  "use strict";
  const kit = () => window.PulsarEntreno.kit, AC = () => window.PulsarGimnasio?.ac || null;
  const FRONT = 92, BACK = 280, WIDE = 372, TALL = 410;  // el centro de cada figura en el dibujo (cuerpo.py)
  const SIDES = {izquierda: "Izquierda", derecha: "Derecha", ambas: "Las dos"};
  const HOW = {cuidar: "Más liviano", igual: "Igual", pausa: "En pausa"};
  const tone = n => n <= 3 ? "ok" : n <= 5 ? "mid" : "bad";
  let open = null;  // la hoja abierta: {dialog, close, paint, key}

  const save = (molestia, label, message) => kit().program({molestia}, label, message);

  // ------------------------------------------------------------------ dónde, cuánto y cómo
  const centers = (zone, side) => zone.p.flatMap(([view, x, y]) => {  // de frente, tu izquierda queda a la derecha del dibujo
    const at = view === "f" ? FRONT : BACK, left = view === "f" ? 1 : -1;
    if (!zone.s) return [{x: at + x, y, side: ""}];
    return [{x: at + left * x, y, side: "izquierda"}, {x: at - left * x, y, side: "derecha"}].filter(c => !side || side === "ambas" || c.side === side);
  });

  function first(box, ready) {
    const {el, button} = kit(), data = AC(), st = {z: "", side: "", pain: null, how: "poco"};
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
    const sides = el("div", {class: "mo-how"}), pain = el("div", {class: "mo-scale"}), said = el("p", {class: "mo-said"}), hows = el("div", {class: "mo-how"});
    const go = button("Cuidar esta zona", () => {
      go.disabled = true;
      ready({zona: st.z, lado: st.side, dolor: st.pain, como: st.how});
    }, "tr-main");
    const pick = (box_, options, now, on) => box_.replaceChildren(...Object.entries(options).map(([k, v]) => button(v, () => { on(k); paint(); }, "", {"aria-pressed": String(k === now)})));
    const paint = () => {
      const z = data.z[st.z];
      marks.replaceChildren(...every.map(c => dot(c, false)), ...(z && (st.side || !z.s) ? centers(z, st.side).map(c => dot(c, true)) : []));
      zone.value = st.z;
      sides.hidden = !z?.s;
      pick(sides, SIDES, st.side, k => { st.side = k; });
      pain.replaceChildren(...Array.from({length: 11}, (_, n) => button(String(n), () => { st.pain = n; paint(); }, "", {"data-l": tone(n), "aria-label": `${n} de 10`, "aria-pressed": String(n === st.pain)})));
      pick(hows, {poco: "De a poco", golpe: "Un golpe o tirón"}, st.how, k => { st.how = k; });
      said.textContent = st.pain === null ? "0 es nada y 10 es lo peor." : st.pain > 5 ? "Mejor descansa esa zona. Lo demás lo entrenas igual."
        : `Puedes entrenarla con el ${st.pain > 3 ? 50 : st.how === "golpe" ? 60 : 70}% de tu peso.`;
      go.disabled = !z || z.s && !st.side || st.pain === null;
    };
    paint();
    box.replaceChildren(el("section", {}, el("div", {class: "mo-where"}, el("h4", {}, "¿Dónde?"), zone), figure, sides), el("section", {}, el("h4", {}, "¿Cuánto molesta al entrenar?"), pain, said),
      el("section", {}, el("h4", {}, "¿Cómo empezó?"), hows), el("div", {class: "mo-foot"}, el("p", {}, el("b", {}, "No entrenes esa zona y consulta "), `si ${data.sig}.`), go));
  }

  // ------------------------------------------------------------------ tu rutina y tu vuelta
  function routine(box, st) {
    const {el, face} = kit(), now = AC().now, keys = Object.keys(now.r);
    if (!keys.length) return box.append(el("p", {}, "Todavía no tienes una rutina que adaptar."));
    const touched = k => now.r[k].e.some(r => r[5] === "cuidar" || r[5] === "pausa");
    if (st.fresh || !keys.includes(st.key)) st.key = [st.key, ...keys].find(k => now.r[k] && touched(k)) || (now.r[st.key] ? st.key : keys[0]);  // al empezar, una que cambie
    st.fresh = false;
    const rows = now.r[st.key].e, list = el("ul", {class: "mo-list"}, rows.map(([key, name, image, plan, before, how, hits]) => {
      const mode = how || "igual";
      return el("li", {}, face(image), el("div", {}, el("b", {}, name), el("span", {}, plan), before ? el("small", {}, `antes ${before}`) : null),
        el("select", {"aria-label": `Qué hacer con ${name}`, "data-how": mode, onchange: e => {
          e.target.dataset.how = e.target.value;
          save({cambio: {ejercicio: key, como: e.target.value}}, "Guardando…");
        }}, Object.entries(HOW).map(([k, v]) => el("option", {value: k, selected: k === mode}, v))));
    }));
    if (keys.length > 1) {
      box.append(el("select", {class: "mo-pick", "aria-label": "Rutina", onchange: e => { st.key = e.target.value; open.paint(); }},
        keys.map(k => el("option", {value: k, selected: k === st.key}, now.r[k].n))));
    }
    box.append(el("section", {}, list, touched(st.key) ? null : el("p", {class: "mo-said"}, "Nada de esta rutina carga esa zona: va como siempre.")));
    if (now.other && now.step < 6 && touched(st.key)) {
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

  function back(box, st) {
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
    const end = el("div", {}, button("Ya no me molesta", () => end.replaceChildren(el("p", {class: "mo-said"}, "¿Cómo quieres volver?"),
      button("A mi peso de siempre, ahora", e => { e.currentTarget.disabled = true; save({fin: true}, "Guardando…", "Listo: vuelves a tu peso de siempre."); open.close(); }, "tr-main"),
      button("De a poco, por los pasos", () => open.paint(), "tr-second")), "tr-second"));
    box.append(el("section", {}, el("div", {class: "mo-big"}, el("b", {}, now.step ? `Paso ${now.step}` : "En pausa"), el("span", {}, now.step ? `${data.st[now.step]}% de tu peso` : "esa zona descansa")), bars, el("p", {class: "mo-said"}, more), change),
      el("section", {}, el("h4", {}, "Cuándo cambia"), el("ul", {class: "mo-rules"}, rule("ok", "Sube", "2 sesiones seguidas con 3 o menos, sin amanecer peor"), rule("mid", "Se queda", "4 o 5, o todavía no son 2 sesiones"), rule("bad", "Baja", "6 o más, o amaneciste peor"))),
      el("p", {class: "mo-warn"}, el("b", {}, "Consulta "), `${now.slow ? "a un kinesiólogo o médico: lleva más de 2 semanas sin mejorar. También " : ""}si ${data.sig}.`), end);
  }

  function show(key, tab) {
    const K = kit(), st = {key, tab: tab || "vuelta", to: null, wait: false};
    const box = K.el("div", {class: "mo-in-sheet"});
    let close_ = () => {};
    const dialog = K.sheet("Tengo una molestia", close => { close_ = close; return [box]; }, {cls: "mo-sheet", onclose: () => { open = null; }});
    const title = text => { dialog.querySelector("h3").textContent = text; dialog.setAttribute("aria-label", text); };
    const paint = () => {
      const now = AC()?.now, top = dialog.scrollTop;
      box.replaceChildren();
      if (!now) {
        title("Tengo una molestia");
        return first(box, answer => {
          const here = window.PulsarMotor?.on();  // el teléfono lo calcula al momento; sin eso, lo hace el servidor
          st.wait = st.fresh = !!here;
          st.tab = "rutina";
          save({empezar: answer}, "Guardando…", here ? "Listo. Así queda tu rutina." : "Guardado aquí. Tus pesos cambian en unos segundos.");
          if (here) box.replaceChildren(K.el("p", {class: "mo-said"}, "Preparando tu rutina…"));
          else close_();
        });
      }
      title(`Cuidando ${now.n}`);
      const tabs = K.el("div", {class: "tr-row tr-chips mo-tabs"}, [["vuelta", "Tu vuelta"], ["rutina", "Tu rutina"]].map(([k, v]) => K.button(v, () => { st.tab = k; paint(); }, st.tab === k ? "is-on" : "", {"aria-pressed": String(st.tab === k)})));
      box.append(tabs);
      (st.tab === "rutina" ? routine : back)(box, st);
      dialog.scrollTop = top;
    };
    open = {dialog, close: () => close_(), paint, st};
    paint();
  }

  document.addEventListener("click", event => {
    const b = event.target.closest?.("[data-ache-open]");
    if (b && AC()) show(b.closest("[data-rt]")?.dataset.rt || "");
  });

  window.PulsarMolestia = {
    refresh() {  // la página se volvió a dibujar: la hoja abierta muestra lo nuevo
      if (!open?.dialog.isConnected) return;
      if (AC()?.now) open.paint();
      else if (!open.st.wait && open.dialog.querySelector(".mo-tabs")) open.close();  // se cerró la molestia
    },
  };
})();
