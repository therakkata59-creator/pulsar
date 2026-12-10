// Escrito por Matías Hernán
// Pulsar en el iPhone (o en cualquier navegador). Esta página no trae datos tuyos: los lee de tu
// repositorio privado de GitHub con una llave que queda guardada solo en este dispositivo, y le pide
// cada acción (actualizar, agregar una cuenta, carreras...) al servidor de Pulsar en GitHub Actions.
// Tu contraseña de Garmin y los códigos de verificación viajan cifrados con la llave pública del
// servidor: solo él puede leerlos.
"use strict";
(() => {
  const root = document.getElementById("app");
  const KEY_TOKEN = "pulsar-llave";
  const KEY_ACTIVE = "pulsar-perfil";
  const KEY_TASK = "pulsar-tarea";
  const CACHE = "pulsar-datos-v1";
  const WORKFLOW = "pulsar.yml";
  const POLL_MS = 3000;
  const FIRST_RUN_POLL_MS = 15000;
  const TASK_TIMEOUT_MS = 45 * 60 * 1000;
  const NO_RUN_TIMEOUT_MS = 2 * 60 * 1000;
  const FINAL = new Set(["listo", "error", "login"]);
  const LOGIN_STAGES = new Set(["Preparando tus datos", "Iniciando sesión en Garmin", "Verificando el código"]);
  const LOGO = '<svg class="logo" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" ' +
    'fill="currentColor"/><path d="M5 17h5l2.5-6 4 12 3-9 1.8 3H27" fill="none" stroke="#fff" stroke-width="2.6" ' +
    'stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const REFRESH = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M16 10a6 6 0 1 1-1.8-4.3M16 3.5v3.7h-3.7" ' +
    'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  let config = null;
  let token = "";
  let index = null;       // perfiles.json de la rama de datos
  let currentId = null;   // perfil en pantalla
  let charts = null;      // gráficos montados (se desmontan al cambiar de perfil)
  let task = null;        // acción en curso: solo una a la vez
  let shownVersion = {};  // perfil -> "generado" del dashboard en pantalla
  let firstRunTimer = null;
  let publicKey = null;
  let viewData = null;    // dashboard en pantalla (sus carreras alimentan el diálogo)
  let globalWired = false;

  // ------------------------------------------------------------ utilidades
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];
  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const local = {
    get(key) { try { return localStorage.getItem(key); } catch (e) { return null; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch (e) { /* sin espacio: seguimos */ } },
    del(key) { try { localStorage.removeItem(key); } catch (e) { /* nada */ } },
  };
  const profileById = id => (index?.perfiles || []).find(p => p.id === id) || null;

  function ago(iso) {
    if (!iso) return "sin actualizar";
    const then = new Date(iso);
    if (Number.isNaN(then.getTime())) return "sin actualizar";
    const seconds = (Date.now() - then.getTime()) / 1000;
    if (seconds < 90) return "recién";
    if (seconds < 3600) return `hace ${Math.round(seconds / 60)} min`;
    const now = new Date();
    if (seconds < 86400 && now.toDateString() === then.toDateString()) return `hace ${Math.round(seconds / 3600)} h`;
    const day = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const days = Math.round((day(now) - day(then)) / 86400000);
    if (days <= 1) return "ayer";
    if (days < 30) return `hace ${days} días`;
    return then.toLocaleDateString("es");
  }

  let toastTimer = null;
  function toast(message) {
    const element = $("#toast");
    if (!element) return;
    element.textContent = message;
    element.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { element.hidden = true; }, 4000);
  }

  function showError(element, message) {
    if (!element) return;
    element.textContent = message || "";
    element.hidden = !message;
  }

  // ----------------------------------------------------------------- GitHub
  const STATUS_TEXT = {
    0: "Sin conexión a internet.",
    401: "Tu llave de GitHub no es válida o venció.",
    403: "La llave no tiene permiso para esto, o GitHub está limitando los pedidos. Prueba en un rato.",
    404: "No se encontró en tu repositorio.",
    422: "GitHub no aceptó el pedido.",
  };

  class ApiError extends Error {
    constructor(status, detail = "") {  // el mensaje de GitHub (en inglés) queda en detail
      super(STATUS_TEXT[status] ||
        (status >= 500 ? "GitHub tiene problemas en este momento. Vuelve a intentar en un rato." : `GitHub respondió ${status}.`));
      this.status = status;
      this.detail = detail;
    }
  }

  async function gh(path, {method = "GET", body, accept = "application/vnd.github+json", raw = false} = {}) {
    const headers = {"Accept": accept, "Authorization": `Bearer ${token}`};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    let response;
    try {
      response = await fetch(config.api + path, {
        method, headers, cache: "no-store", body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (e) {
      throw new ApiError(0);
    }
    if (!response.ok) {
      let detail = "";
      try { detail = (await response.json()).message || ""; } catch (e) { /* sin cuerpo */ }
      throw new ApiError(response.status, detail);
    }
    if (raw) return response;
    return response.status === 204 ? null : response.json();
  }

  const repo = suffix => `/repos/${config.owner}/${config.repo}${suffix}`;

  async function readFile(path, branch) {
    try {
      return await gh(repo(`/contents/${path}?ref=${branch}`), {accept: "application/vnd.github.raw", raw: true});
    } catch (e) {
      if (e.status === 404) return null;
      throw e;
    }
  }

  async function readJson(path, branch) {
    const response = await readFile(path, branch);
    if (!response) return null;
    const bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes[0] === 0x1f && bytes[1] === 0x8b) {  // .json.gz
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      return new Response(stream).json();
    }
    return JSON.parse(new TextDecoder().decode(bytes));
  }

  async function cacheGet(key) {
    try {
      const cache = await caches.open(CACHE);
      const hit = await cache.match(`./__pulsar/${key}`);
      return hit ? hit.json() : null;
    } catch (e) { return null; }
  }

  async function cachePut(key, value) {
    try {
      const cache = await caches.open(CACHE);
      await cache.put(`./__pulsar/${key}`, new Response(JSON.stringify(value), {headers: {"Content-Type": "application/json"}}));
    } catch (e) { /* el caché es solo para abrir más rápido */ }
  }

  // ---------------------------------------------------------------- cifrado
  const b64u = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

  async function seal(value) {
    if (!publicKey) {
      const der = Uint8Array.from(atob(config.clave), c => c.charCodeAt(0));
      publicKey = await crypto.subtle.importKey("spki", der, {name: "RSA-OAEP", hash: "SHA-256"}, false, ["encrypt"]);
    }
    const secret = crypto.getRandomValues(new Uint8Array(32));
    const nonce = crypto.getRandomValues(new Uint8Array(12));
    const aes = await crypto.subtle.importKey("raw", secret, "AES-GCM", false, ["encrypt"]);
    const data = new Uint8Array(await crypto.subtle.encrypt({name: "AES-GCM", iv: nonce}, aes,
      new TextEncoder().encode(JSON.stringify(value))));
    const wrapped = new Uint8Array(await crypto.subtle.encrypt({name: "RSA-OAEP"}, publicKey, secret));
    secret.fill(0);
    return ["p1", b64u(wrapped), b64u(nonce), b64u(data)].join(".");
  }

  // ------------------------------------------------------- pantalla: llave
  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const standalone = navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;

  function tokenUrl() {
    const params = new URLSearchParams({
      name: "Pulsar iPhone", target_name: config.owner, expires_in: "366", contents: "write", actions: "write",
      description: `Pulsar: ver tus datos y pedir actualizaciones (repositorio ${config.owner}/${config.repo}).`,
    });
    return `https://github.com/settings/personal-access-tokens/new?${params}`;
  }

  function showConnect(problem = "") {
    stopFirstRunWatch();
    if (charts) { charts.dispose(); charts = null; }
    const homeHint = isIOS && !standalone ? `
      <div class="hint" id="hint-home">
        <p><b>Primero, déjala como app:</b> toca <b>Compartir</b> (el cuadrado con la flecha) y luego
        <b>«Agregar a inicio»</b>. Después abre Pulsar desde ese ícono y conecta la llave ahí: la app del inicio
        guarda sus datos aparte de Safari.</p>
        <button type="button" class="link" data-show-connect>Prefiero seguir en Safari</button>
      </div>` : "";
    root.innerHTML = `
      <div class="welcome">
        <div class="welcome-card">
          <div class="brand big">${LOGO}<span>Pulsar</span></div>
          <h1>Conecta Pulsar con tu GitHub</h1>
          <p class="lead">Tus datos están en tu repositorio privado <b>${esc(config.owner)}/${esc(config.repo)}</b>.
          Para verlos, este dispositivo necesita una llave de GitHub. Se crea una sola vez.</p>
          ${homeHint}
          <div id="connect-steps" ${homeHint ? "hidden" : ""}>
            <ol class="steps">
              <li>Toca <b>Crear la llave</b>: se abre GitHub con casi todo listo (inicia sesión si te lo pide).</li>
              <li>En <b>Repository access</b> elige <b>Only select repositories</b> y marca
                <b>${esc(config.repo)}</b>.</li>
              <li>Baja hasta el final, toca <b>Generate token</b> y copia la llave.</li>
              <li>Vuelve aquí, pégala y toca <b>Conectar</b>.</li>
            </ol>
            <p><a class="button-link" href="${esc(tokenUrl())}" target="_blank" rel="noopener noreferrer">Crear la llave en GitHub</a></p>
            <form data-connect novalidate>
              <label>Llave de GitHub
                <input name="llave" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false"
                  placeholder="github_pat_…"></label>
              <p class="form-error" role="alert" ${problem ? "" : "hidden"}>${esc(problem)}</p>
              <div class="form-actions"><button type="submit" class="primary"><span class="label">Conectar</span></button></div>
            </form>
          </div>
          <p class="fine"><span aria-hidden="true">🔒</span> La llave queda guardada solo en este dispositivo y sirve
          únicamente para tu repositorio de Pulsar. Puedes borrarla cuando quieras en GitHub.</p>
        </div>
        <p class="signature">Escrito por Matías Hernán</p>
      </div>`;
    $("[data-show-connect]")?.addEventListener("click", () => {
      $("#hint-home").hidden = true;
      $("#connect-steps").hidden = false;
    });
    $("form[data-connect]").addEventListener("submit", async event => {
      event.preventDefault();
      const form = event.currentTarget;
      const error = $(".form-error", form);
      const submit = $("button[type=submit]", form);
      const value = form.llave.value.trim().replace(/\s+/g, "");
      if (!value) return showError(error, "Pega la llave que copiaste de GitHub.");
      showError(error, "");
      busy(submit, true, "Revisando la llave…");
      token = value;
      try {
        await gh(repo(""));
        await gh(repo(`/actions/workflows/${WORKFLOW}`));
      } catch (e) {
        token = "";
        busy(submit, false);
        if (e.status === 401) return showError(error, "GitHub no reconoce esa llave. Revisa que la copiaste completa.");
        if (e.status === 404 || e.status === 403) {
          return showError(error, `La llave no tiene acceso a ${config.repo}. Créala de nuevo: en «Repository access» ` +
            "marca ese repositorio y dale permiso de «Actions» y «Contents».");
        }
        return showError(error, e.message || "No se pudo revisar la llave.");
      }
      local.set(KEY_TOKEN, token);
      start();
    });
  }

  // ------------------------------------------------------- pantalla: app
  function renderShell() {
    if ($("#contenido")) { renderSidebar(); return; }
    root.innerHTML = `
      <div class="shell">
        <aside class="sidebar">
          <a class="brand" href="#">${LOGO}<span>Pulsar</span></a>
          <p class="side-label">Perfiles</p>
          <nav class="profiles" aria-label="Perfiles"></nav>
          <button type="button" class="add" data-action="add-account"><span aria-hidden="true">＋</span>
            <span class="add-text">Agregar cuenta</span></button>
          <div class="side-foot">Tus datos viven en tu repositorio privado de GitHub y se actualizan solos cada 3 horas.<br>
            Escrito por Matías Hernán</div>
        </aside>
        <main class="content">
          <header class="topbar" id="topbar"></header>
          <div class="banner" id="banner" role="status" hidden>
            <div class="banner-row"><span class="banner-text"><b data-label></b> <span data-detail></span></span>
              <span class="banner-side"></span></div>
            <div class="progress"><div class="bar"></div></div>
          </div>
          <div id="contenido"></div>
          <footer>Pulsar · tus datos de Garmin, en tu GitHub · Escrito por Matías Hernán</footer>
        </main>
      </div>
      ${dialogs()}
      <div class="toast" id="toast" role="status" hidden></div>`;
    wireShell();
    renderSidebar();
  }

  function renderSidebar() {
    const nav = $(".profiles");
    if (!nav) return;
    nav.innerHTML = (index?.perfiles || []).map(p => {
      const current = p.id === currentId;
      return `<a class="profile${current ? " active" : ""}" href="#p=${encodeURIComponent(p.id)}"
        ${current ? 'aria-current="page"' : ""} title="${esc(p.name)}">
        <span class="avatar" style="--c:${esc(p.color)}">${esc(p.initials)}</span>
        <span class="who"><b>${esc(p.name)}</b><small>${esc(ago(p.last_sync))}</small></span></a>`;
    }).join("");
  }

  function renderTopbar(profile) {
    const bar = $("#topbar");
    if (!bar) return;
    if (!profile) { bar.innerHTML = ""; return; }
    const status = profile.last_sync ? `Actualizado ${ago(profile.last_sync)}` : "Sin actualizar";
    const summary = profile.summary || (profile.has_session ? "Sin datos todavía" : "Sin sesión de Garmin");
    bar.innerHTML = `
      <div class="title">
        <h1>${esc(profile.name)}</h1>
        <p class="muted">${esc(summary)}${profile.account ? ` · ${esc(profile.account)}` : ""}</p>
        <p class="muted sync-line"><span id="sync-status">${esc(status)}</span> · se actualiza solo cada 3 horas</p>
      </div>
      <div class="actions">
        <button type="button" class="primary" data-action="sync">${REFRESH}<span>Actualizar</span></button>
        <button type="button" data-action="races">Carreras</button>
        <div class="menu">
          <button type="button" class="icon" data-action="menu" aria-haspopup="menu" aria-expanded="false"
            aria-label="Más opciones">⋯</button>
          <div class="menu-items" role="menu" hidden>
            <button type="button" role="menuitem" data-action="rename">Cambiar nombre</button>
            <button type="button" role="menuitem" data-action="relogin">Volver a iniciar sesión</button>
            <button type="button" role="menuitem" data-action="sync-all">Actualizar todos los perfiles</button>
            <button type="button" role="menuitem" class="danger-text" data-action="delete">Quitar perfil…</button>
            <button type="button" role="menuitem" data-action="disconnect">Desconectar este dispositivo…</button>
          </div>
        </div>
      </div>`;
    setBusy(Boolean(task));
  }

  function profileNotice(profile) {
    if (task) return;
    if (profile && profile.message) {
      const login = profile.last_status === "sesión vencida" || !profile.has_session;
      banner({state: login ? "login" : "error", label: login ? "Hay que volver a iniciar sesión." : "Aviso",
        detail: profile.message});
    } else {
      hideBanner();
    }
  }

  function stateCard(title, text, button = "") {
    return `<section class="card state-card"><h2>${esc(title)}</h2><p class="muted">${esc(text)}</p>${button}</section>`;
  }

  function renderNoProfiles() {
    renderTopbar(null);
    hideBanner();
    currentId = null;
    document.title = "Pulsar";
    $("#contenido").innerHTML = stateCard("Agrega tu primera cuenta de Garmin",
      "Pulsar inicia sesión desde el servidor de GitHub y descarga tu historial. Después se actualiza solo.",
      '<button type="button" class="primary" data-action="add-account">Agregar cuenta</button>' +
      '<p><button type="button" class="link" data-action="disconnect">Desconectar este dispositivo</button></p>');
  }

  async function openProfile(id) {
    const profile = profileById(id);
    if (!profile) return;
    const switched = currentId !== id;
    currentId = id;
    local.set(KEY_ACTIVE, id);
    renderSidebar();
    renderTopbar(profile);
    profileNotice(profile);
    document.title = `${profile.name} · Pulsar`;
    const content = $("#contenido");
    if (!profile.has_data) {
      if (charts) { charts.dispose(); charts = null; }
      shownVersion[id] = null;
      viewData = null;
      content.innerHTML = profile.has_session
        ? stateCard("Todavía no hay datos", "Toca «Actualizar» para descargar tus actividades de Garmin.")
        : stateCard("Este perfil no tiene sesión de Garmin",
          "Inicia sesión otra vez con la cuenta de este perfil para descargar sus datos.",
          '<button type="button" class="primary" data-action="relogin">Iniciar sesión</button>');
      return;
    }
    if (switched || !shownVersion[id]) {
      const cached = await cacheGet(`vista-${id}`);
      if (currentId !== id) return;
      if (cached) showView(cached);
      else content.innerHTML = '<section class="card state-card"><div class="spinner" aria-hidden="true"></div>' +
        '<p class="muted">Cargando tus gráficos…</p></section>';
    }
    let fresh = null;
    try {
      fresh = await readJson(`perfiles/${encodeURIComponent(id)}.json.gz`, "datos");
    } catch (e) {
      if (e.status === 401) return tokenProblem();
      if (!shownVersion[id]) content.innerHTML = stateCard("No se pudieron cargar tus datos", e.message);
      return;
    }
    if (currentId !== id || !fresh) return;
    cachePut(`vista-${id}`, fresh);
    if (shownVersion[id] !== fresh.generado) showView(fresh);
  }

  function showView(view) {
    const content = $("#contenido");
    if (charts) { charts.dispose(); charts = null; }
    shownVersion[view.id] = view.generado;
    viewData = view;
    if (!view.body) {
      content.innerHTML = stateCard("Todavía no hay actividades",
        "Garmin no tiene actividades en esta cuenta. Cuando grabes una con tu reloj, toca «Actualizar».");
      return;
    }
    content.innerHTML = view.body;
    if (window.PulsarGraficos) charts = window.PulsarGraficos.mount(view.figs, view.span, content);
  }

  function pickProfile() {
    const fromHash = decodeURIComponent((location.hash.match(/^#p=(.+)$/) || [])[1] || "");
    const wanted = [fromHash, currentId, local.get(KEY_ACTIVE), index?.activo];
    for (const id of wanted) if (id && profileById(id)) return id;
    return index?.perfiles?.[0]?.id || null;
  }

  async function refreshIndex() {
    let fresh;
    try {
      fresh = await readJson("perfiles.json", "datos");
    } catch (e) {
      if (e.status === 401) return tokenProblem();
      if (!index) {
        root.innerHTML = `<div class="welcome"><div class="welcome-card">${stateCard("No se pudo abrir Pulsar", e.message,
          '<button type="button" class="primary" data-retry>Reintentar</button>')}</div></div>`;
        $("[data-retry]").addEventListener("click", start);
      } else {
        toast(e.status === 0 ? "Sin conexión: muestro lo último que tenía." : `No se pudo actualizar: ${e.message}`);
      }
      return;
    }
    if (!fresh) return showFirstRun();
    stopFirstRunWatch();
    index = fresh;
    cachePut("perfiles", fresh);
    renderShell();
    const id = pickProfile();
    if (!id) return renderNoProfiles();
    await openProfile(id);
  }

  // Recién instalado: el servidor todavía está preparando los datos por primera vez.
  function showFirstRun() {
    index = {perfiles: []};
    renderShell();
    renderTopbar(null);
    $("#contenido").innerHTML = `<section class="card state-card"><div class="spinner" aria-hidden="true"></div>
      <h2>Preparando Pulsar en la nube</h2>
      <p class="muted">El servidor está subiendo tus perfiles y calculando tus gráficos por primera vez. Tarda unos
      minutos; esta pantalla se actualiza sola.</p></section>`;
    if (!firstRunTimer) firstRunTimer = setInterval(() => { if (!task) refreshIndex(); }, FIRST_RUN_POLL_MS);
  }

  function stopFirstRunWatch() {
    if (firstRunTimer) { clearInterval(firstRunTimer); firstRunTimer = null; }
  }

  function tokenProblem() {
    local.del(KEY_TOKEN);
    token = "";
    showConnect("Tu llave de GitHub venció o ya no es válida. Crea una nueva y pégala aquí.");
  }

  // -------------------------------------------------- avisos y progreso
  function banner({state = "running", label = "", detail = "", percent = null} = {}) {
    const element = $("#banner");
    if (!element) return;
    element.hidden = false;
    element.classList.toggle("is-error", state === "error");
    element.classList.toggle("is-login", state === "login");
    $("[data-label]", element).textContent = label;
    $("[data-detail]", element).textContent = detail || "";
    const bar = $(".bar", element);
    bar.style.width = `${percent ?? 0}%`;
    bar.classList.toggle("indeterminate", state === "running" && percent === null);
    const side = $(".banner-side", element);
    side.replaceChildren();
    if (state === "login") side.append(button("Iniciar sesión", () => openLogin({relogin: true}), "primary"));
    if (state === "error") side.append(button("Reintentar", () => runSync(currentId)));
  }

  function hideBanner() {
    const element = $("#banner");
    if (element) element.hidden = true;
  }

  function button(text, onClick, className = "") {
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = text;
    if (className) element.className = className;
    element.addEventListener("click", onClick);
    return element;
  }

  function busy(element, on, text) {
    if (!element) return;
    const label = $(".label", element) || element;
    if (on) {
      if (!element.dataset.idle) element.dataset.idle = label.textContent;
      label.textContent = text;
      element.disabled = true;
    } else {
      if (element.dataset.idle) label.textContent = element.dataset.idle;
      delete element.dataset.idle;
      element.disabled = false;
    }
  }

  function setBusy(on) {
    $$("[data-action=sync]").forEach(b => { b.disabled = on; b.classList.toggle("is-busy", on); });
    $$("[data-action=races], [data-action=rename], [data-action=delete], [data-action=sync-all]")
      .forEach(b => { b.disabled = on; });
  }

  // ------------------------------------------------ acciones en la nube
  function requestId() {
    const random = Array.from(crypto.getRandomValues(new Uint8Array(8)), b => (b % 36).toString(36)).join("");
    return `${Date.now().toString(36)}-${random}`;
  }

  async function findRun(id) {
    const data = await gh(repo(`/actions/workflows/${WORKFLOW}/runs?per_page=20`));
    const run = (data?.workflow_runs || []).find(r => String(r.display_title || r.name || "").includes(id));
    return run ? run.id : null;
  }

  // Pide una acción al servidor y la sigue hasta el final. Devuelve {estado, mensaje, perfil, nuevas}.
  async function runTask(accion, {perfil = "", datos = null, label = "", onNote = null} = {}) {
    if (task) {
      toast("Espera a que termine lo que está en curso.");
      return null;
    }
    const id = requestId();
    const inputs = {accion, perfil, solicitud: id};
    task = {id, accion, perfil, label, started: Date.now(), runId: null};
    setBusy(true);
    banner({label: label || "Pidiendo al servidor…", detail: "", percent: 2});
    try {
      if (datos) inputs.datos = await seal(datos);
      await gh(repo(`/actions/workflows/${WORKFLOW}/dispatches`), {method: "POST", body: {ref: "main", inputs}});
    } catch (e) {
      task = null;
      setBusy(false);
      if (e.status === 401) { tokenProblem(); return null; }
      const message = e.status === 403 || e.status === 404
        ? "La llave no tiene permiso para pedir actualizaciones (falta «Actions: Read and write»)."
        : e.message;
      banner({state: "error", label: "No se pudo pedir.", detail: message});
      return {estado: "error", mensaje: message};
    }
    local.set(KEY_TASK, JSON.stringify(task));
    return follow(task, onNote);
  }

  async function follow(current, onNote) {
    let lastNote = "";
    while (true) {
      await sleep(POLL_MS);
      if (Date.now() - current.started > TASK_TIMEOUT_MS) {
        return endTask({estado: "error", mensaje: "Está tardando demasiado. Revisa más tarde si se actualizó."});
      }
      let note = null;
      try {
        note = await readJson(`buzon/${current.id}.json`, "buzon");
      } catch (e) {
        if (e.status === 401) { endTask(null); tokenProblem(); return null; }
      }
      if (note) {
        const key = `${note.estado}|${note.hora}|${note.etapa || ""}|${note.porcentaje ?? ""}`;
        if (key !== lastNote) {
          lastNote = key;
          if (FINAL.has(note.estado)) return endTask(note);
          if (note.estado === "trabajando") {
            banner({label: note.etapa || "Trabajando…", detail: note.detalle || "", percent: note.porcentaje ?? null});
          }
          if (onNote) onNote(note);
        }
      }
      try {
        if (!current.runId) current.runId = await findRun(current.id);
        if (!current.runId) {
          if (!note && Date.now() - current.started > NO_RUN_TIMEOUT_MS) {
            return endTask({estado: "error", mensaje: "GitHub no empezó la tarea. Revisa que la llave tenga permiso de «Actions»."});
          }
          continue;
        }
        const run = await gh(repo(`/actions/runs/${current.runId}`));
        if (run.status !== "completed") {
          const waiting = ["queued", "pending", "waiting", "requested"].includes(run.status);
          if (!note) banner({label: waiting ? "Esperando turno en GitHub…" : "Preparando el servidor…", percent: null});
          continue;
        }
        const last = await readJson(`buzon/${current.id}.json`, "buzon").catch(() => null);
        if (last && FINAL.has(last.estado)) return endTask(last);
        return endTask({estado: run.conclusion === "success" ? "listo" : "error",
          mensaje: run.conclusion === "cancelled"
            ? "Se canceló porque había otra actualización en fila. Vuelve a intentar."
            : (run.conclusion === "success" ? "" : "El servidor no pudo terminar. Vuelve a intentar en un rato.")});
      } catch (e) {
        if (e.status === 401) { endTask(null); tokenProblem(); return null; }
        // sin conexión por un momento: se sigue intentando
      }
    }
  }

  async function endTask(note) {
    task = null;
    local.del(KEY_TASK);
    setBusy(false);
    if (!note) return null;
    hideBanner();
    await refreshIndex();
    return {estado: note.estado, mensaje: note.mensaje || "", perfil: note.perfil || "", nuevas: note.nuevas || 0};
  }

  async function runSync(profileId, {all = false} = {}) {
    const profile = profileById(profileId);
    const result = await runTask("actualizar", {
      perfil: all ? "" : profileId,
      label: all ? "Actualizando todos los perfiles…" : "Actualizando con Garmin…",
    });
    if (!result) return;
    if (result.estado === "listo") {
      const n = Number(result.nuevas || 0);
      toast(n ? `Listo: ${n} actividad${n === 1 ? "" : "es"} nueva${n === 1 ? "" : "s"}` : "Todo al día");
    } else {
      const after = profileById(profileId) || profile;
      banner({state: result.estado === "login" ? "login" : "error",
        label: result.estado === "login" ? "Hay que volver a iniciar sesión." : "No se pudo actualizar.",
        detail: result.mensaje || after?.message || ""});
    }
  }

  // Si la app se cerró con algo en curso (por ejemplo, para ir a buscar el código al correo), se retoma.
  async function resumeTask() {
    let saved = null;
    try { saved = JSON.parse(local.get(KEY_TASK) || "null"); } catch (e) { saved = null; }
    if (!saved || Date.now() - saved.started > TASK_TIMEOUT_MS) { local.del(KEY_TASK); return; }
    task = saved;
    setBusy(true);
    banner({label: saved.label || "Retomando lo que estaba en curso…", percent: null});
    const onNote = saved.accion === "agregar" ? loginNote : null;
    if (saved.accion === "agregar") openLoginWaiting(saved.perfil);
    const result = await follow(saved, onNote);
    if (saved.accion === "agregar") loginResult(result);
    else if (result && result.estado !== "listo") {
      banner({state: result.estado === "login" ? "login" : "error", label: "No se pudo terminar.", detail: result.mensaje});
    }
  }

  // ---------------------------------------------------------------- diálogos
  function dialogs() {
    return `
      <dialog id="dlg-login" class="dlg" aria-labelledby="dlg-login-title">
        <form class="login-form" data-login novalidate>
          <h2 id="dlg-login-title" data-title>Agregar cuenta de Garmin</h2>
          <p class="muted" data-subtitle></p>
          <div class="step step-credentials">
            <label>Email de Garmin Connect
              <input type="email" name="email" autocomplete="username" spellcheck="false" autocapitalize="off"></label>
            <label>Contraseña de Garmin
              <input type="password" name="password" autocomplete="current-password"></label>
          </div>
          <div class="step step-mfa" hidden>
            <p>Garmin te envió un código de verificación (por correo o SMS). Escríbelo aquí:</p>
            <label>Código de verificación
              <input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="12"></label>
          </div>
          <div class="step step-wait" hidden>
            <div class="spinner" aria-hidden="true"></div>
            <p class="wait-text" data-wait>Conectando con Garmin…</p>
            <p class="fine">El servidor de GitHub inicia sesión por ti. Tarda alrededor de un minuto; puedes salir de
            la app y volver.</p>
          </div>
          <p class="form-error" role="alert" hidden></p>
          <div class="form-actions">
            <button type="button" data-close>Cancelar</button>
            <button type="submit" class="primary"><span class="label">Conectar con Garmin</span></button>
          </div>
          <p class="fine"><span aria-hidden="true">🔒</span> Tu contraseña viaja cifrada: solo el servidor de Pulsar
          puede leerla, la usa una vez para pedirle a Garmin un permiso de acceso y no la guarda.</p>
        </form>
      </dialog>
      <dialog id="dlg-rename" class="dlg" aria-labelledby="dlg-rename-title">
        <form data-rename novalidate>
          <h2 id="dlg-rename-title">Cambiar nombre</h2>
          <label>Nombre del perfil <input name="name" maxlength="60"></label>
          <p class="form-error" role="alert" hidden></p>
          <div class="form-actions"><button type="button" data-close>Cancelar</button>
            <button type="submit" class="primary"><span class="label">Guardar</span></button></div>
        </form>
      </dialog>
      <dialog id="dlg-delete" class="dlg" aria-labelledby="dlg-delete-title">
        <form data-delete>
          <h2 id="dlg-delete-title">¿Quitar este perfil?</h2>
          <p>Se borran de tu GitHub sus datos y su sesión de Garmin. En Garmin Connect no se borra nada. No se puede
          deshacer.</p>
          <p class="form-error" role="alert" hidden></p>
          <div class="form-actions"><button type="button" data-close>Cancelar</button>
            <button type="submit" class="danger"><span class="label">Quitar perfil</span></button></div>
        </form>
      </dialog>
      <dialog id="dlg-races" class="dlg wide" aria-labelledby="dlg-races-title">
        <h2 id="dlg-races-title">Carreras</h2>
        <p class="muted">Las pasadas se ven como líneas verticales en los gráficos. Marca también tu próxima carrera:
        el resumen te dirá cuántos días faltan y cómo llegar.</p>
        <ul class="race-list"></ul>
        <form data-race-add class="race-add" novalidate>
          <label>Fecha <input type="date" name="date"></label>
          <label class="grow">Nombre <input name="name" maxlength="80" placeholder="Si lo dejas vacío, se usa el de la actividad"></label>
          <button type="submit" class="primary"><span class="label">Agregar</span></button>
        </form>
        <p class="form-error" role="alert" hidden></p>
        <div class="form-actions"><button type="button" data-close>Listo</button></div>
      </dialog>
      <dialog id="dlg-disconnect" class="dlg" aria-labelledby="dlg-disconnect-title">
        <form data-disconnect>
          <h2 id="dlg-disconnect-title">¿Desconectar este dispositivo?</h2>
          <p>Se borra de aquí la llave de GitHub y lo guardado para abrir rápido. Tus datos siguen en tu GitHub; para
          volver a verlos aquí, pega otra vez una llave.</p>
          <div class="form-actions"><button type="button" data-close>Cancelar</button>
            <button type="submit" class="danger">Desconectar</button></div>
        </form>
      </dialog>`;
  }

  function closeMenu() {
    const items = $(".menu-items");
    if (!items) return;
    items.hidden = true;
    $("[data-action=menu]")?.setAttribute("aria-expanded", "false");
  }

  function wireShell() {
    $$("dialog [data-close]").forEach(b => b.addEventListener("click", () => b.closest("dialog").close()));
    $$("dialog").forEach(d => d.addEventListener("click", event => { if (event.target === d) d.close(); }));
    $("form[data-login]").addEventListener("submit", submitLogin);
    $("form[data-rename]").addEventListener("submit", submitRename);
    $("form[data-delete]").addEventListener("submit", submitDelete);
    $("form[data-race-add]").addEventListener("submit", submitRace);
    $("form[data-disconnect]").addEventListener("submit", disconnect);
    if (globalWired) return;  // los manejadores de la página entera se registran una sola vez
    globalWired = true;
    document.addEventListener("click", event => {
      const target = event.target.closest("[data-action]");
      if (!target || target.disabled) {
        if (!event.target.closest(".menu")) closeMenu();
        return;
      }
      const action = target.dataset.action;
      if (action === "menu") {
        event.stopPropagation();
        const items = $(".menu-items");
        items.hidden = !items.hidden;
        target.setAttribute("aria-expanded", String(!items.hidden));
        return;
      }
      closeMenu();
      if (action === "add-account") openLogin();
      else if (action === "relogin") openLogin({relogin: true});
      else if (action === "sync") runSync(currentId);
      else if (action === "sync-all") runSync(currentId, {all: true});
      else if (action === "races") openRaces();
      else if (action === "rename") openRename();
      else if (action === "delete") $("#dlg-delete").showModal();
      else if (action === "disconnect") $("#dlg-disconnect").showModal();
    });
    document.addEventListener("keydown", event => { if (event.key === "Escape") closeMenu(); });
  }

  async function disconnect(event) {
    event.preventDefault();
    for (const key of [KEY_TOKEN, KEY_TASK, KEY_ACTIVE]) local.del(key);
    try { await caches.delete(CACHE); } catch (e) { /* nada */ }
    token = "";
    index = null;
    currentId = null;
    viewData = null;
    shownVersion = {};
    showConnect();
  }

  // -------------------------------------------------- agregar cuenta / login
  const loginForm = () => $("form[data-login]");

  function loginStep(step) {
    const form = loginForm();
    $(".step-credentials", form).hidden = step !== "credentials";
    $(".step-mfa", form).hidden = step !== "mfa";
    $(".step-wait", form).hidden = step !== "wait";
    form.dataset.step = step;
    const submit = $("button[type=submit]", form);
    submit.hidden = step === "wait";
    delete submit.dataset.idle;
    $(".label", submit).textContent = step === "mfa" ? "Verificar código" : "Conectar con Garmin";
    submit.disabled = false;
    // Mientras el servidor trabaja, cerrar el diálogo no cancela nada: sigue en la franja de arriba.
    $("[data-close]", form).textContent = step === "wait" ? "Cerrar" : "Cancelar";
  }

  function openLogin({relogin = false} = {}) {
    const dialog = $("#dlg-login");
    const form = loginForm();
    const profile = relogin ? profileById(currentId) : null;
    form.reset();
    form.dataset.profile = profile ? profile.id : "";
    showError($(".form-error", form), "");
    $("[data-title]", dialog).textContent = profile ? `Volver a iniciar sesión · ${profile.name}` : "Agregar cuenta de Garmin";
    $("[data-subtitle]", dialog).textContent = profile
      ? (profile.account ? `Usa la cuenta de Garmin de este perfil (${profile.account}).` : "Usa la cuenta de Garmin de este perfil.")
      : "Cada cuenta queda como un perfil. Después pasas de uno a otro sin volver a iniciar sesión.";
    if (task && task.accion === "agregar") loginStep("wait");
    else loginStep("credentials");
    dialog.showModal();
    if (form.dataset.step === "credentials") form.email.focus();
  }

  function openLoginWaiting(profileId) {
    const dialog = $("#dlg-login");
    if (!dialog) return;
    loginForm().dataset.profile = profileId || "";
    loginStep("wait");
    if (!dialog.open) dialog.showModal();
  }

  function loginNote(note) {
    const form = loginForm();
    const dialog = $("#dlg-login");
    if (note.estado === "codigo") {
      if (!dialog.open) dialog.showModal();
      loginStep("mfa");
      showError($(".form-error", form), note.mensaje || "");
      form.code.value = "";
      form.code.focus();
      return;
    }
    if (note.estado === "trabajando") {
      const stage = note.etapa || "";
      if (dialog.open && form.dataset.step === "wait") $("[data-wait]", form).textContent = stage || "Trabajando…";
      // Ya inició sesión (el aviso trae el perfil y no es una etapa del login): el resto se ve en la franja.
      if (note.perfil && stage && !LOGIN_STAGES.has(stage) && dialog.open) {
        dialog.close();
        toast("Cuenta conectada: descargando tus datos…");
      }
    }
  }

  async function loginResult(result) {
    const dialog = $("#dlg-login");
    const form = loginForm();
    if (!result) return;
    if (result.perfil) {  // la sesión quedó guardada, aunque la descarga haya tenido problemas
      if (dialog.open) dialog.close();
      if (profileById(result.perfil)) location.hash = `#p=${encodeURIComponent(result.perfil)}`;
      if (result.estado === "listo") toast("Cuenta conectada");
      else banner({state: result.estado === "login" ? "login" : "error",
        label: "Cuenta conectada, pero no se pudo descargar todo.", detail: result.mensaje});
      return;
    }
    if (!dialog.open) dialog.showModal();
    loginStep("credentials");
    showError($(".form-error", form), result.mensaje || "No se pudo iniciar sesión.");
  }

  async function submitLogin(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const error = $(".form-error", form);
    showError(error, "");
    if (form.dataset.step === "mfa") {
      const code = form.code.value.replace(/\s+/g, "");
      if (!code) return showError(error, "Escribe el código que te envió Garmin.");
      const submit = $("button[type=submit]", form);
      busy(submit, true, "Enviando…");
      try {
        await sendCode(code);
        loginStep("wait");
        $("[data-wait]", form).textContent = "Verificando el código…";
      } catch (e) {
        busy(submit, false);
        showError(error, e.status === 403 || e.status === 404
          ? "La llave no tiene permiso para mandar el código (falta «Contents: Read and write»)."
          : (e.message || "No se pudo enviar el código."));
      }
      return;
    }
    const email = form.email.value.trim();
    const password = form.password.value;
    if (!email || !password) return showError(error, "Escribe tu email y tu contraseña de Garmin.");
    if (task) return showError(error, "Espera a que termine lo que está en curso.");
    form.password.value = "";
    loginStep("wait");
    $("[data-wait]", form).textContent = "Pidiendo al servidor…";
    const result = await runTask("agregar", {
      perfil: form.dataset.profile || "", datos: {email, password}, label: "Iniciando sesión en Garmin…", onNote: loginNote,
    });
    loginResult(result);
  }

  async function sendCode(code) {
    if (!task) throw new Error("No hay un inicio de sesión en curso.");
    const sealed = await seal({codigo: code});
    const path = `buzon/${task.id}-codigo.json`;
    const body = {message: "Pulsar: código de verificación", content: btoa(sealed), branch: "buzon"};
    try {
      await gh(repo(`/contents/${path}`), {method: "PUT", body});
    } catch (e) {
      if (e.status !== 409 && e.status !== 422) throw e;
      const meta = await gh(repo(`/contents/${path}?ref=buzon`));  // ya había uno: se reemplaza
      await gh(repo(`/contents/${path}`), {method: "PUT", body: Object.assign(body, {sha: meta.sha})});
    }
  }

  // ------------------------------------------------- nombre, quitar, carreras
  function openRename() {
    const profile = profileById(currentId);
    if (!profile) return;
    const form = $("form[data-rename]");
    form.name.value = profile.name;
    showError($(".form-error", form), "");
    $("#dlg-rename").showModal();
    form.name.select();
  }

  async function simpleTask(form, accion, datos, label) {
    const submit = $("button[type=submit]", form);
    busy(submit, true, "Guardando en la nube…");
    const result = await runTask(accion, {perfil: currentId, datos, label});
    busy(submit, false);
    if (!result) return null;
    if (result.estado !== "listo") showError($(".form-error", form.closest("dialog")), result.mensaje || "No se pudo.");
    return result;
  }

  async function submitRename(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const name = form.name.value.trim();
    if (!name) return showError($(".form-error", form), "El nombre no puede quedar vacío.");
    const result = await simpleTask(form, "renombrar", {nombre: name}, "Cambiando el nombre…");
    if (result?.estado === "listo") { $("#dlg-rename").close(); toast("Nombre cambiado"); }
  }

  async function submitDelete(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const gone = currentId;
    const result = await simpleTask(form, "quitar", null, "Quitando el perfil…");
    if (result?.estado === "listo") {
      $("#dlg-delete").close();
      toast(result.mensaje || "Perfil quitado");
      if (currentId === gone) {
        currentId = null;
        local.del(KEY_ACTIVE);
        await refreshIndex();
      }
      history.replaceState(null, "", currentId ? `#p=${encodeURIComponent(currentId)}` : "#");
    }
  }

  async function openRaces() {
    const dialog = $("#dlg-races");
    showError($(".form-error", dialog), "");
    await paintRaces();
    dialog.showModal();
  }

  async function paintRaces() {
    const list = $("#dlg-races .race-list");
    const races = viewData && viewData.id === currentId ? viewData.races || [] : [];
    if (!races.length) {
      list.innerHTML = '<li class="empty">No hay carreras marcadas todavía.</li>';
      return;
    }
    list.innerHTML = races.map(([day, name, source]) => {
      const when = new Date(`${day}T12:00:00`).toLocaleDateString("es", {day: "numeric", month: "short", year: "numeric"});
      const action = source === "garmin" ? '<small class="muted">marcada en Garmin</small>'
        : `<button type="button" class="link" data-race-delete="${esc(day)}">Quitar</button>`;
      return `<li><span class="date">${esc(when)}</span><span class="name">${esc(name)}</span>${action}</li>`;
    }).join("");
    $$("[data-race-delete]", list).forEach(b => b.addEventListener("click", async () => {
      b.disabled = true;
      const result = await runTask("quitar-carrera", {perfil: currentId, datos: {fecha: b.dataset.raceDelete},
        label: "Quitando la carrera…"});
      if (result && result.estado !== "listo") showError($("#dlg-races .form-error"), result.mensaje);
      await paintRaces();
    }));
  }

  async function submitRace(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const dialog = $("#dlg-races");
    if (!form.date.value) return showError($(".form-error", dialog), "Elige la fecha de la carrera.");
    showError($(".form-error", dialog), "");
    const result = await simpleTask(form, "carrera", {fecha: form.date.value, nombre: form.name.value},
      "Guardando la carrera…");
    if (result?.estado === "listo") {
      form.reset();
      toast("Carrera guardada");
      await paintRaces();
    }
  }

  // ----------------------------------------------------------------- inicio
  async function start() {
    token = local.get(KEY_TOKEN) || "";
    if (!token) return showConnect();
    const cached = await cacheGet("perfiles");
    if (cached && !index) {
      index = cached;
      renderShell();
      const id = pickProfile();
      if (id) openProfile(id); else renderNoProfiles();
    } else if (!index) {
      root.innerHTML = '<div class="boot"><div class="spinner" aria-hidden="true"></div></div>';
    }
    await refreshIndex();
    if (local.get(KEY_TASK) && !task) resumeTask();
  }

  window.addEventListener("hashchange", () => {
    const id = pickProfile();
    if (index && id && id !== currentId) openProfile(id);
  });

  let lastCheck = Date.now();
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible" || !token || task) return;
    if (Date.now() - lastCheck > 5 * 60 * 1000) { lastCheck = Date.now(); refreshIndex(); }
  });

  (async () => {
    try {
      config = await (await fetch("config.json", {cache: "no-cache"})).json();
    } catch (e) {
      root.innerHTML = '<div class="welcome"><div class="welcome-card"><h1>No se pudo abrir Pulsar</h1>' +
        '<p class="lead">Revisa tu conexión a internet y vuelve a abrir la app.</p></div></div>';
      return;
    }
    config.api = String(config.api || "https://api.github.com").replace(/\/$/, "");
    if (!window.crypto?.subtle || !window.DecompressionStream) {
      root.innerHTML = '<div class="welcome"><div class="welcome-card"><h1>Actualiza tu navegador</h1>' +
        '<p class="lead">Pulsar necesita iOS 16.4 o más nuevo (o un navegador actualizado).</p></div></div>';
      return;
    }
    start();
  })();
})();
