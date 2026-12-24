// Escrito por Matías Hernán
// Comportamiento de la app: login (con código de verificación), perfiles, sincronización, carreras y Hevy.
"use strict";
(() => {
  const token = document.querySelector('meta[name="pulsar-token"]')?.content || "";
  const DATA = JSON.parse(document.getElementById("pulsar-data")?.textContent || "{}");
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const profile = DATA.profile || null;

  async function api(path, body) {
    const options = {method: body === undefined ? "GET" : "POST", headers: {"X-Pulsar-Token": token}};
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    try {
      const response = await fetch(path, options);
      let data = {};
      try { data = await response.json(); } catch (e) { /* respuesta vacía */ }
      if (!response.ok && !data.message) data.message = `Error ${response.status}`;
      return Object.assign({ok: response.ok && data.status !== "error"}, data);
    } catch (e) {
      return {ok: false, status: "error",
        message: "Se perdió la conexión con Pulsar. Si cerraste su ventana negra, vuelve a abrir pulsar.cmd."};
    }
  }

  function showError(element, message) {
    if (!element) return;
    element.textContent = message || "";
    element.hidden = !message;
  }

  function busy(button, on, text) {
    if (!button) return;
    const label = $(".label", button) || button;
    if (on) {
      button.dataset.idle = label.textContent;
      label.textContent = text;
      button.disabled = true;
    } else {
      if (button.dataset.idle) label.textContent = button.dataset.idle;
      button.disabled = false;
    }
  }

  let toastTimer = null;
  function toast(message, ms = 3500) {
    const element = $("#toast");
    if (!element) return;
    element.textContent = message;
    element.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { element.hidden = true; }, ms);
  }

  // ------------------------------------------------------------------ diálogos
  $$("dialog [data-close]").forEach(button => button.addEventListener("click", () => button.closest("dialog").close()));
  $$("dialog").forEach(dialog => dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();  // clic fuera del cuadro
  }));

  // -------------------------------------------------------------------- login
  $$("form[data-login]").forEach(form => {
    let loginId = null;
    const error = $(".form-error", form);
    const submit = $("button[type=submit]", form);
    const defaultLabel = $(".label", submit).textContent;

    form.resetLogin = () => {
      loginId = null;
      $(".step-credentials", form).hidden = false;
      $(".step-mfa", form).hidden = true;
      $(".label", submit).textContent = defaultLabel;
      form.code.value = "";
      showError(error, "");
    };

    form.addEventListener("submit", async event => {
      event.preventDefault();
      showError(error, "");
      let result;
      if (!loginId) {
        const email = form.email.value.trim();
        const password = form.password.value;
        if (!email || !password) return showError(error, "Escribe tu email y tu contraseña de Garmin.");
        busy(submit, true, "Conectando con Garmin…");
        result = await api("/api/login", {email, password, profile_id: form.profile_id.value || null});
        busy(submit, false);
      } else {
        const code = form.code.value.trim();
        if (!code) return showError(error, "Escribe el código que te envió Garmin.");
        busy(submit, true, "Verificando…");
        result = await api("/api/login/mfa", {login_id: loginId, code});
        busy(submit, false);
      }
      if (result.status === "ok") {
        form.password.value = "";
        busy(submit, true, "Listo, abriendo tu perfil…");
        location.href = result.url;
        return;
      }
      if (result.status === "mfa") {
        loginId = result.login_id;
        form.password.value = "";
        $(".step-credentials", form).hidden = true;
        $(".step-mfa", form).hidden = false;
        $(".label", submit).textContent = "Verificar código";
        form.code.focus();
        return;
      }
      if (result.restart) form.resetLogin();
      showError(error, result.message || "No se pudo iniciar sesión.");
    });
  });

  function openLogin({profileId = "", title = "", subtitle = ""} = {}) {
    const dialog = $("#dlg-login");
    if (!dialog) return;
    const form = $("form[data-login]", dialog);
    form.reset();
    form.resetLogin();
    form.profile_id.value = profileId;
    $("[data-title]", dialog).textContent = title || "Agregar cuenta de Garmin";
    $("[data-subtitle]", dialog).textContent = subtitle ||
      "Cada cuenta queda como un perfil. Después pasas de uno a otro sin volver a iniciar sesión.";
    dialog.showModal();
    form.email.focus();
  }

  function openRelogin(message) {
    if (!profile) return;
    openLogin({
      profileId: profile.id,
      title: `Volver a iniciar sesión · ${profile.name}`,
      subtitle: (message ? message + " " : "") +
        (profile.account ? `Usa la cuenta de Garmin de este perfil (${profile.account}).` : "Usa la cuenta de Garmin de este perfil."),
    });
  }

  $$("[data-action=add-account]").forEach(button => button.addEventListener("click", () => openLogin()));
  $$("[data-action=relogin]").forEach(button => button.addEventListener("click", () => { closeMenu(); openRelogin(); }));

  // -------------------------------------------------------------------- menú
  const menuButton = $("[data-action=menu]");
  const menuItems = $(".menu-items");
  function closeMenu() {
    if (!menuItems) return;
    menuItems.hidden = true;
    menuButton.setAttribute("aria-expanded", "false");
  }
  if (menuButton && menuItems) {
    menuButton.addEventListener("click", event => {
      event.stopPropagation();
      menuItems.hidden = !menuItems.hidden;
      menuButton.setAttribute("aria-expanded", String(!menuItems.hidden));
    });
    document.addEventListener("click", event => { if (!event.target.closest(".menu")) closeMenu(); });
    document.addEventListener("keydown", event => { if (event.key === "Escape") closeMenu(); });
  }

  if (!profile) return;  // lo que sigue es de la pantalla de un perfil
  const base = `/api/perfiles/${encodeURIComponent(profile.id)}`;

  // ------------------------------------------------------------ sincronizar
  const syncButtons = $$("[data-action=sync]");
  const status = $("#sync-status");
  let pollTimer = null;

  function setSyncing(on) {
    syncButtons.forEach(button => {
      button.disabled = on;
      button.classList.toggle("is-busy", on);
    });
  }

  function paintProgress(root, job) {
    if (!root) return;
    const bar = $(".bar", root);
    if (bar) bar.style.width = `${job.percent || 0}%`;
    const label = $("[data-label]", root);
    if (label) label.textContent = job.label || "Actualizando con Garmin";
    const detail = $("[data-detail]", root);
    if (detail) detail.textContent = job.detail || "";
    const percent = $("[data-percent]", root);
    if (percent) percent.textContent = `${job.percent || 0}%`;
  }

  function showJob(job) {
    const banner = $("#banner");
    const first = $("#first-sync");
    if (!job) return;
    banner.classList.remove("is-error", "is-login");
    $(".banner-side", banner).replaceChildren();
    if (job.state === "running") {
      setSyncing(true);
      status.textContent = "Actualizando…";
      if (first) paintProgress(first, job);
      else { banner.hidden = false; paintProgress(banner, job); }
      return;
    }
    setSyncing(false);
    if (job.hevy) toast(job.hevy, 9000);  // Hevy no pudo: aviso, aunque Garmin haya andado
    if (job.state === "done") {
      if (job.first || job.new_activities > 0 || job.hevy_new > 0) {
        status.textContent = "Listo, cargando…";
        if (first) paintProgress(first, job); else paintProgress(banner, job);
        location.reload();
        return;
      }
      banner.hidden = true;
      status.textContent = "Actualizado recién";
      const when = $(".profile.active small");
      if (when) when.textContent = "recién";
      if (!job.hevy) toast(job.warnings ? "Al día (con algunos avisos de Garmin)" : "Todo al día");
      return;
    }
    // error o sesión vencida: el aviso va en la franja de arriba
    banner.hidden = false;
    banner.classList.add(job.state === "login" ? "is-login" : "is-error");
    $("[data-label]", banner).textContent = job.state === "login" ? "Hay que volver a iniciar sesión." : "No se pudo actualizar.";
    $("[data-detail]", banner).textContent = job.message || "";
    const action = document.createElement("button");
    action.type = "button";
    if (job.state === "login") {
      action.className = "primary";
      action.textContent = "Iniciar sesión";
      action.addEventListener("click", () => openRelogin());
    } else {
      action.textContent = "Reintentar";
      action.addEventListener("click", startSync);
    }
    $(".banner-side", banner).append(action);
    status.textContent = "Sin actualizar";
    if (first) {
      first.querySelector(".spinner")?.remove();
      const text = $(".progress-text", first);
      if (text) text.textContent = job.message || "";
    }
  }

  async function startSync() {
    setSyncing(true);
    const result = await api(`${base}/sync`, {});
    if (result.job) showJob(result.job);
    else showJob({state: "error", message: result.message});
    if (result.job && result.job.state === "running") poll();
  }

  function poll() {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(async () => {
      const result = await api(`${base}/sync`);
      if (!result.ok) return showJob({state: "error", message: result.message});
      if (!result.job) return;
      showJob(result.job);
      if (result.job.state === "running") poll();
    }, 1000);
  }

  syncButtons.forEach(button => button.addEventListener("click", startSync));
  if (DATA.job) {
    showJob(DATA.job);
    if (DATA.job.state === "running") poll();
  } else if (DATA.auto_sync) {
    startSync();
  }

  // ------------------------------------------------------- nombre y borrar
  $$("[data-action=rename]").forEach(button => button.addEventListener("click", () => {
    closeMenu();
    const dialog = $("#dlg-rename");
    dialog.showModal();
    $("input[name=name]", dialog).select();
  }));
  $("form[data-rename]")?.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const result = await api(`${base}/nombre`, {name: form.name.value});
    if (result.ok) location.reload();
    else showError($(".form-error", form), result.message);
  });

  $$("[data-action=delete]").forEach(button => button.addEventListener("click", () => {
    closeMenu();
    $("#dlg-delete").showModal();
  }));
  $("form[data-delete]")?.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = $("button[type=submit]", form);
    busy(submit, true, "Eliminando…");
    const result = await api(`${base}/eliminar`, {});
    if (result.ok) { location.href = "/"; return; }
    busy(submit, false);
    showError($(".form-error", form), result.message);
  });

  // ---------------------------------------------------------------- carreras
  const racesDialog = $("#dlg-races");
  $$("[data-action=races]").forEach(button => button.addEventListener("click", () => racesDialog.showModal()));
  $("form[data-race-add]")?.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.date.value) return showError($(".form-error", racesDialog), "Elige qué día la corriste.");
    if (form.date.max && form.date.value > form.date.max) return showError($(".form-error", racesDialog), "Esa fecha todavía no llega. Para una carrera que viene, toca «Armar mi plan».");
    const result = await api(`${base}/carreras`, {date: form.date.value, name: form.name.value});
    if (result.ok) location.reload();
    else showError($(".form-error", racesDialog), result.message);
  });
  $$("[data-race-delete]").forEach(button => button.addEventListener("click", async () => {
    const result = await api(`${base}/carreras/borrar`, {date: button.dataset.raceDelete});
    if (result.ok) location.reload();
    else showError($(".form-error", racesDialog), result.message);
  }));

  // «No la voy a correr», en la tarjeta de la carrera (carrera.js)
  if (base) window.PulsarQuitarCarrera = async date => {
    const result = await api(`${base}/carreras/borrar`, {date});
    toast(result.ok ? "Carrera quitada" : result.message || "No se pudo.", 7000);
    if (result.ok) setTimeout(() => location.reload(), 900);
    return result;
  };

  // El plan de una carrera (carrera.js): crearlo, cambiarlo, mandarlo al reloj o quitarlo
  if (base) window.PulsarPlanCarrera = async (datos, label, quiet) => {
    const result = await api(`${base}/plan-carrera`, datos);
    if (result.ok || !quiet) toast(result.message || (result.ok ? "Listo" : "No se pudo."), 7000);
    if (result.ok) setTimeout(() => location.reload(), 1600);
    return result;
  };

  // -------------------------------------------------------------------- Hevy
  const hevyDialog = $("#dlg-hevy");
  const hevyError = hevyDialog ? $(".form-error", hevyDialog) : null;
  $$("[data-action=hevy]").forEach(button => button.addEventListener("click", () => {
    showError(hevyError, "");
    hevyDialog.showModal();
  }));

  async function hevyAction(button, text, path, body) {
    showError(hevyError, "");
    busy(button, true, text);
    const result = await api(`${base}/hevy/${path}`, body);
    if (result.ok) {
      hevyDialog.close();
      toast(result.message || "Listo", 6000);
      setTimeout(() => location.reload(), 900);
      return;
    }
    busy(button, false);
    showError(hevyError, result.message || "No se pudo.");
  }

  $("form[data-hevy-key]")?.addEventListener("submit", event => {
    event.preventDefault();
    const form = event.currentTarget;
    const key = form.key.value.trim();
    if (!key) return showError(hevyError, "Pega tu llave de Hevy.");
    form.key.value = "";  // la llave no queda en la página
    hevyAction($("button[type=submit]", form), "Conectando… (la primera vez trae todo tu historial)", "llave", {key});
  });

  $("form[data-hevy-file]")?.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const file = form.file.files[0];
    if (!file) return showError(hevyError, "Elige el archivo que exportaste de Hevy.");
    if (file.size > 40 * 1024 * 1024) return showError(hevyError, "El archivo es demasiado grande (más de 40 MB).");
    let csv;
    try { csv = await file.text(); } catch (e) { return showError(hevyError, "No se pudo leer el archivo."); }
    hevyAction($("button[type=submit]", form), "Importando…", "archivo", {csv});
  });

  // «Tu semana de gimnasio»: guarda la rutina que elegiste para cada día
  $("[data-wp-form]")?.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = $("button[type=submit]", form);
    showError($(".wp-error", form), "");
    busy(submit, true, "Guardando…");
    const dias = Object.fromEntries($$("[data-wp-day]", form).map(s => [s.dataset.wpDay, s.value]));
    const result = await api(`${base}/plan-semana`, {dias});
    if (result.ok) { location.reload(); return; }
    busy(submit, false);
    showError($(".wp-error", form), result.message || "No se pudo guardar.");
  });

  // «¿Es el mismo en tus gimnasios?»: guarda tus respuestas
  $("[data-eq-form]")?.addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget, submit = $("button[type=submit]", form);
    showError($(".wp-error", form), "");
    busy(submit, true, "Guardando…");
    const result = await api(`${base}/iguales`, {respuestas: JSON.parse(form.dataset.eqAnswers || "{}")});
    if (result.ok) { location.reload(); return; }
    busy(submit, false);
    showError($(".wp-error", form), result.message || "No se pudo guardar.");
  });

  // «¿Quién arma tus rutinas?» y los ejercicios que cambias en una sugerida
  $$("[data-pg-form], [data-pg-edits]").forEach(form => form.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = $("[data-pg-save]", form), error = $(".wp-error", form);
    showError(error, "");
    busy(submit, true, "Guardando…");
    const result = await api(`${base}/programa`, {programa: window.PulsarPrograma.answer(form)});
    if (result.ok) { location.reload(); return; }
    busy(submit, false);
    showError(error, result.message || "No se pudo guardar.");
  }));

  // «Mandar a Hevy»: la próxima sesión de la rutina elegida, como rutina en tu app de Hevy
  const send = $("[data-hevy-send]");
  if (send && profile?.hevy_key) {
    const notes = $$("[data-hevy-sent]");
    const say = (text, bad = false, key = "") => notes.forEach(note => {
      const card = note.closest("[data-rt]");  // en la tarjeta de una rutina, solo lo de esa rutina
      note.classList.toggle("bad", bad);
      showError(note, !card || card.dataset.rt === key ? text : "");
    });
    const pick = $("[data-plan-pick]");
    send.hidden = false;
    pick?.addEventListener("change", () => say(""));
    $$("[data-action=hevy-send], [data-action=hevy-send-all]").forEach(b => b.addEventListener("click", async event => {
      const button = event.currentTarget, all = button.dataset.action === "hevy-send-all";
      const key = all ? `*${$("[data-plan-id]:not([hidden])")?.dataset.gym || ""}` : button.dataset.routine || pick?.value || "";
      say("");
      busy(button, true, "Mandando a Hevy…");
      const result = await api(`${base}/hevy/rutina`, {key, sumar: all || key !== pick?.value ? [] : window.PulsarPlan?.added() || []});
      busy(button, false);
      say(result.message || (result.ok ? "Listo" : "No se pudo."), !result.ok, key);
    }));
  }

  // Entrenar en Pulsar (entreno.js): lo que se guarda solo
  if (base) {
    if (profile?.hevy_key) $$("[data-needs-hevy]").forEach(x => { x.hidden = false; });
    window.PulsarPerfil = () => profile?.id || "";
    window.PulsarHevy = () => Boolean(profile?.hevy_key);
    window.PulsarTarea = async (accion, datos, _label, perfil) => {
      const result = await api(`/api/perfiles/${perfil || profile.id}/${accion}`, datos);
      return {ok: Boolean(result.ok), message: result.message};
    };
    window.PulsarRecargar = () => setTimeout(() => {
      if (document.querySelector("dialog.mo-sheet[open]")) window.PulsarRecargar();  // la hoja de la molestia: se recarga al cerrarla
      else if (!window.PulsarEntreno?.busy() && !document.querySelector("dialog[open]")) location.reload();
    }, 1500);
  }

  $$("[data-hevy-off]").forEach(button => button.addEventListener("click", () => {
    const forget = button.dataset.hevyOff === "forget";
    if (forget && button.getAttribute("data-armed") !== "1") {  // borrar pide un segundo toque
      const idle = button.textContent;
      button.setAttribute("data-armed", "1");
      button.textContent = "Toca de nuevo para borrar";
      setTimeout(() => {
        if (button.disabled) return;
        button.setAttribute("data-armed", "0");
        button.textContent = idle;
      }, 4000);
      return;
    }
    hevyAction(button, forget ? "Borrando…" : "Quitando…", "desconectar", {forget});
  }));
})();
