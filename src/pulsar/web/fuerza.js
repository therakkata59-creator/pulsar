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
