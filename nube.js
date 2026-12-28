// Escrito por Matías Hernán
// Pulsar en el iPhone (o en cualquier navegador). Esta página no trae datos de nadie: cada persona la
// conecta con SU repositorio privado de GitHub (con una llave que queda guardada solo en su dispositivo),
// y le pide cada acción (actualizar, agregar una cuenta, carreras, Hevy...) al servidor de Pulsar que corre en
// SU GitHub Actions. La primera vez, la página misma deja Pulsar instalado en ese repositorio: crea la
// llave de cifrado en el navegador, la guarda en los secretos de GitHub y escribe el flujo de trabajo.
// Tu contraseña de Garmin y los códigos de verificación viajan cifrados con la llave pública de tu
// servidor: solo él puede leerlos.
"use strict";
(() => {
  const root = document.getElementById("app");
  const KEY_TOKEN = "pulsar-llave";
  const KEY_HOME = "pulsar-repo";            // {owner, repo, branch}: el repositorio privado de este dispositivo
  const KEY_PUBLIC = "pulsar-clave-publica"; // llave pública del servidor, para cifrar sin conexión
  const SECRET = "PULSAR_CLAVE";
  const ZONE_VAR = "PULSAR_ZONA";
  const STORE_TAG = "almacen";
  const KEY_ACTIVE = "pulsar-perfil";
  const KEY_TASK = "pulsar-tarea";
  const KEY_NOTICES = "pulsar-avisos";       // {perfil: teléfono}: lo que este dispositivo activó
  const CACHE = "pulsar-datos-v1";
  const PHOTOS = "pulsar-fotos-1";           // las fotos de los ejercicios y los papers (sw.js)
  const KEY_KEPT = "pulsar-guardado";        // {perfil: qué datos suyos ya están completos en este teléfono}
  const WORKFLOW = "pulsar.yml";
  const POLL_MS = 1500;
  const READ_WAIT_MS = 15000;  // una señal que no contesta en este rato es lo mismo que no tener internet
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

  const BELL = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3a4.5 4.5 0 0 0-4.5 4.5c0 4-1.6 5-1.6 5.9h12.2' +
    'c0-.9-1.6-1.9-1.6-5.9A4.5 4.5 0 0 0 10 3zM8.3 16.2a1.8 1.8 0 0 0 3.4 0" fill="none" stroke="currentColor" ' +
    'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  const FLAG = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 17.5V3M5 3.8h10.2l-2.4 3.4 2.4 3.4H5" fill="none" stroke="currentColor" ' +
    'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  let config = null;
  let token = "";
  let index = null;       // perfiles.json de la rama de datos
  let currentId = null;   // perfil en pantalla
  let charts = null;      // gráficos montados (se desmontan al cambiar de perfil)
  let task = null;        // acción en curso: solo una a la vez
  let quiet = null;       // la actualización que Pulsar pidió sola al abrirse: no bloquea nada
  let shownVersion = {};  // perfil -> "generado" del dashboard en pantalla
  let firstRunTimer = null;
  let publicKey = null;   // la llave pública ya importada en WebCrypto
  let publicKeyB64 = "";  // ...y de qué texto salió
  let home = null;        // {owner, repo, branch}
  let homeChecked = false; // ya se vio que la llave tiene acceso a ese repositorio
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
  function toast(message, ms = 4000, act = null) {  // act: {text, run} pone un botón al lado
    const element = $("#toast");
    if (!element) return;
    element.textContent = message;
    if (act) element.append(" ", button(act.text, () => { element.hidden = true; act.run(); }, "toast-act"));
    element.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { element.hidden = true; }, ms);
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
    const late = new AbortController(), timer = method === "GET" ? setTimeout(() => late.abort(), READ_WAIT_MS) : 0;
    try {
      response = await fetch(config.api + path, {
        method, headers, cache: "no-store", signal: late.signal, body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch (e) {
      connection(false);
      throw new ApiError(0);
    } finally {
      clearTimeout(timer);
    }
    connection(true);
    if (!response.ok) {
      let detail = "";
      try { detail = (await response.json()).message || ""; } catch (e) { /* sin cuerpo */ }
      throw new ApiError(response.status, detail);
    }
    if (raw) return response;
    return response.status === 204 ? null : response.json();
  }

  const repo = suffix => `/repos/${home.owner}/${home.repo}${suffix}`;
  const repoName = () => config.privado || "pulsar-privado";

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
    const bytes = new Uint8Array(await response.arrayBuffer().catch(() => { throw new ApiError(0); }));  // se cortó a la mitad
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

  // ----------------------------------------------------------- sin internet
  // Todo lo que ya tenías se ve igual sin internet. La app y el perfil que miras quedan guardados al abrirlos (sw.js, openProfile). Aquí se
  // guarda lo demás, por detrás y de a poco: tus otros perfiles, las fotos de los ejercicios y los papers. Y se nota solo cuándo vuelve.
  const RETRY_MS = 30000, KEEP_AFTER_MS = 4000, KEEP_WAIT_MS = 40000, BATCH = 6;
  const PICTURE = /https:\/\/(?:[\w-]+\.)*(?:pump-app\.s3\.eu-west-2\.amazonaws\.com|d2l9nsnmtah87f\.cloudfront\.net|hevy\.com|hevyapp\.com)\/[^"'\\\s<>]+?\.(?:jpe?g|png|webp|gif)(?=["'\\\s<>]|&quot;|&#)|figuras\/[a-z0-9-]+\.png/gi;
  const PAPER = /papel\/[\w.-]+\?v=[0-9a-f]+/g;
  let down = false, retrying = 0, keeping = false;

  function connection(ok) {
    if (down === !ok) return;
    down = !ok;
    paintSync();
    clearTimeout(retrying);
    if (down) retrying = setTimeout(retry, RETRY_MS);
  }

  async function retry() {
    clearTimeout(retrying);
    if (!down || !token || !home) return;
    if (document.visibilityState === "visible" && navigator.onLine !== false) await readFile("perfiles.json", "datos").catch(() => {});
    if (down) retrying = setTimeout(retry, RETRY_MS);
    else if (!task && !reading()) refreshIndex();
  }

  window.addEventListener("offline", () => connection(false));
  window.addEventListener("online", retry);
  // Una foto guardada que no se puede mostrar llegó mal: se borra, y se vuelve a pedir la próxima vez.
  document.addEventListener("error", event => {
    if (event.target instanceof HTMLImageElement) caches.open(PHOTOS).then(cache => cache.delete(event.target.src)).catch(() => {});
  }, true);

  const isOld = (view, p) => !view || (p.generado ? view.generado !== p.generado : Date.parse(view.generado) < Date.parse(p.last_sync || ""));

  async function keepProfile(p) {
    let view = await cacheGet(`vista-${p.id}`);
    if (p.id !== currentId && isOld(view, p) && !window.PulsarEntreno?.waiting(p.id)) {
      view = await readJson(`perfiles/${encodeURIComponent(p.id)}.json.gz`, "datos") || view;
      if (view) await cachePut(`vista-${p.id}`, view);
    }
    await Motor.renew(p);
    return view;
  }

  function askWorker(urls) {  // cuántas quedaron guardadas; null si nadie contestó
    return new Promise(done => {
      const {port1, port2} = new MessageChannel(), worker = navigator.serviceWorker, timer = setTimeout(() => end(null), KEEP_WAIT_MS);
      const end = kept => { clearTimeout(timer); worker.removeEventListener("controllerchange", changed); port1.close(); done(kept); };
      const changed = () => end(null);  // llegó una versión nueva de sw.js: la de antes ya no contesta
      worker.addEventListener("controllerchange", changed);
      port1.onmessage = ({data}) => end(data.guardadas);
      worker.controller.postMessage({pulsar: "guardar", urls}, [port2]);
    });
  }

  async function keepAll() {
    if (keeping || !index || !navigator.serviceWorker?.controller || navigator.connection?.saveData) return;
    keeping = true;
    try {
      await sleep(KEEP_AFTER_MS);  // primero lo que estás mirando
      const stop = () => down || !token || document.visibilityState !== "visible";
      const profiles = index.perfiles.filter(p => p.has_data), stamp = JSON.stringify(profiles.map(p => [p.id, p.generado || p.last_sync]));
      if (stop() || local.get(KEY_KEPT) === stamp) return;
      const seen = [], hidden = [], papers = [];
      for (const p of profiles) {
        if (stop()) return;
        const view = await keepProfile(p);
        if (!view?.body) continue;
        seen.push(...(view.body.match(/<img\b[^>]*>/g) || []).join(" ").matchAll(PICTURE));  // las que están a la vista, antes que las de los menús
        hidden.push(...view.body.matchAll(PICTURE), ...JSON.stringify(view.graficos || "").matchAll(PICTURE));
        papers.push(...view.body.matchAll(PAPER));
      }
      const have = new Set();
      for (const name of await caches.keys()) for (const {url} of await (await caches.open(name)).keys()) have.add(url);
      const wanted = [...new Set([...seen, ...hidden, ...papers].map(([text]) => new URL(text.replace(/&amp;/g, "&"), document.baseURI).href))].filter(url => !have.has(url));
      let missing = 0;
      for (let i = 0; i < wanted.length; i += BATCH) {
        if (stop()) return;
        const urls = wanted.slice(i, i + BATCH), kept = await askWorker(urls);
        if (kept === null) return;
        missing += urls.length - kept;
      }
      if (!missing) local.set(KEY_KEPT, stamp);
    } catch (e) { /* se sigue la próxima vez */ } finally { keeping = false; }
  }

  navigator.serviceWorker?.addEventListener("controllerchange", () => setTimeout(keepAll, 1000));  // la primera vez, sw.js parte después que la página

  // ---------------------------------------------------------------- cifrado
  const b64u = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

  const b64 = bytes => {
    let text = "";
    for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(text);
  };
  const unb64 = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));

  // La llave pública del servidor de ESTE repositorio: viene con los perfiles (perfiles.json); la página la
  // guarda para cifrar aunque no haya conexión. Los dispositivos conectados antes usan la de config.json.
  function currentPublicKey() {
    const legacy = home && config.owner === home.owner && config.repo === home.repo ? config.clave : "";
    return index?.clave || local.get(KEY_PUBLIC) || legacy || "";
  }

  const b64uLong = bytes => b64(bytes).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

  function seal(value) {
    return sealBytes(new TextEncoder().encode(JSON.stringify(value)));
  }

  async function sealBytes(plain) {
    const text = currentPublicKey();
    if (!text) throw new Error("Pulsar todavía se está preparando en tu GitHub. Espera unos minutos y vuelve a intentar.");
    if (!publicKey || publicKeyB64 !== text) {
      publicKey = await crypto.subtle.importKey("spki", unb64(text), {name: "RSA-OAEP", hash: "SHA-256"}, false, ["encrypt"]);
      publicKeyB64 = text;
    }
    const secret = crypto.getRandomValues(new Uint8Array(32));
    const nonce = crypto.getRandomValues(new Uint8Array(12));
    const aes = await crypto.subtle.importKey("raw", secret, "AES-GCM", false, ["encrypt"]);
    const data = new Uint8Array(await crypto.subtle.encrypt({name: "AES-GCM", iv: nonce}, aes, plain));
    const wrapped = new Uint8Array(await crypto.subtle.encrypt({name: "RSA-OAEP"}, publicKey, secret));
    secret.fill(0);
    return ["p1", b64u(wrapped), b64u(nonce), b64uLong(data)].join(".");
  }

  // ------------------------------------------------------- pantalla: llave
  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const standalone = navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;

  function tokenUrl(kind) {
    const install = kind === "nuevo";
    const params = new URLSearchParams({
      name: install ? "Pulsar" : "Pulsar (este dispositivo)",
      description: install ? `Pulsar: instalarlo y usarlo en tu repositorio privado ${repoName()}.`
        : `Pulsar: ver tus datos y pedir actualizaciones (repositorio ${repoName()}).`,
      expires_in: "366", contents: "write", actions: "write",
    });
    if (install) for (const name of ["secrets", "actions_variables", "workflows"]) params.set(name, "write");
    return `https://github.com/settings/personal-access-tokens/new?${params}`;
  }

  function newRepoUrl() {
    const params = new URLSearchParams({name: repoName(), visibility: "private",
      description: "Pulsar: mis datos de Garmin (privado)"});
    return `https://github.com/new?${params}`;
  }

  const outLink = (href, text, cls = "") =>
    `<a class="${cls}" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${text}</a>`;

  function showConnect(problem = "", mode = null) {
    stopFirstRunWatch();
    if (charts) { charts.dispose(); charts = null; }
    const canInstall = Boolean(config.codigo?.repo);
    let current = canInstall ? (mode || "nuevo") : "conectar";
    const homeHint = isIOS && !standalone ? `
      <div class="hint" id="hint-home">
        <p><b>Primero, déjala como app:</b> toca <b>Compartir</b> (el cuadrado con la flecha) y luego
        <b>«Agregar a inicio»</b>. Después abre Pulsar desde ese ícono y sigue ahí: la app del inicio
        guarda sus datos aparte de Safari.</p>
        <button type="button" class="link" data-show-connect>Prefiero seguir en Safari</button>
      </div>` : "";
    const firstSteps = `
      <ol class="steps big-steps">
        <li><b>Tu cuenta de GitHub.</b> Si no tienes, ${outLink("https://github.com/signup", "créala gratis")}
          (es donde quedan tus datos, solo para ti).</li>
        <li><b>Tu repositorio privado.</b> ${outLink(newRepoUrl(), "Crear el repositorio", "button-link small")}
          <span class="step-note">Deja el nombre <b>${esc(repoName())}</b>, revisa que diga <b>Private</b> y toca
          <b>Create repository</b>.</span></li>
        <li><b>Tu llave.</b> ${outLink(tokenUrl("nuevo"), "Crear la llave", "button-link small")}
          <span class="step-note">En <b>Repository access</b> elige <b>Only select repositories</b> y marca
          <b>${esc(repoName())}</b>. Baja hasta el final, toca <b>Generate token</b> y copia la llave.</span></li>
        <li><b>Pégala aquí</b> y toca <b>Instalar Pulsar</b>: la página deja todo listo en tu GitHub en un minuto.</li>
      </ol>`;
    const againSteps = `
      <ol class="steps">
        <li>Toca <b>Crear la llave</b>: se abre GitHub con casi todo listo (inicia sesión si te lo pide).</li>
        <li>En <b>Repository access</b> elige <b>Only select repositories</b> y marca tu repositorio de Pulsar
          (<b>${esc(repoName())}</b>).</li>
        <li>Baja hasta el final, toca <b>Generate token</b> y copia la llave.</li>
        <li>Vuelve aquí, pégala y toca <b>Conectar</b>.</li>
      </ol>
      <p>${outLink(tokenUrl("conectar"), "Crear la llave en GitHub", "button-link")}</p>`;
    root.innerHTML = `
      <div class="welcome">
        <div class="welcome-card">
          <div class="brand big">${LOGO}<span>Pulsar</span></div>
          <h1>Tu forma, latido a latido</h1>
          <p class="lead">Pulsar lee tu reloj Garmin y cada día te dice cómo estás: si toca entrenar fuerte, suave o
          descansar, y cómo vas hacia tu carrera. Tus datos quedan en <b>tu</b> GitHub, en un repositorio privado.</p>
          ${homeHint}
          <div id="connect-steps" ${homeHint ? "hidden" : ""}>
            ${canInstall ? `<div class="seg mode-switch" role="group" aria-label="¿Ya usas Pulsar?">
              <button type="button" data-mode="nuevo" aria-pressed="${current === "nuevo"}">Es mi primera vez</button>
              <button type="button" data-mode="conectar" aria-pressed="${current === "conectar"}">Ya tengo Pulsar</button>
            </div>` : ""}
            <div data-pane="nuevo" ${current === "nuevo" ? "" : "hidden"}>${canInstall ? firstSteps : ""}</div>
            <div data-pane="conectar" ${current === "conectar" ? "" : "hidden"}>${againSteps}</div>
            <form data-connect novalidate>
              <label>Llave de GitHub
                <input name="llave" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false"
                  placeholder="github_pat_…"></label>
              <p class="form-error" role="alert" ${problem ? "" : "hidden"}>${esc(problem)}</p>
              <ol class="checklist" hidden></ol>
              <div class="form-actions"><button type="submit" class="primary"><span class="label">${
                current === "nuevo" ? "Instalar Pulsar" : "Conectar"}</span></button></div>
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
    const form = $("form[data-connect]");
    $$("[data-mode]").forEach(b => b.addEventListener("click", () => {
      current = b.dataset.mode;
      $$("[data-mode]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
      $$("[data-pane]").forEach(pane => { pane.hidden = pane.dataset.pane !== current; });
      $(".label", form).textContent = current === "nuevo" ? "Instalar Pulsar" : "Conectar";
      showError($(".form-error", form), "");
    }));
    form.addEventListener("submit", event => {
      event.preventDefault();
      const value = form.llave.value.trim().replace(/\s+/g, "");
      if (!value) return showError($(".form-error", form), "Pega la llave que copiaste de GitHub.");
      connectWith(value, form);
    });
  }

  // Revisa la llave, encuentra el repositorio de Pulsar de esa persona y, si hace falta, instala Pulsar ahí.
  async function connectWith(value, form) {
    const error = $(".form-error", form);
    const submit = $("button[type=submit]", form);
    showError(error, "");
    busy(submit, true, "Revisando la llave…");
    token = value;
    let found;
    try {
      found = await findHome();
      if (!found.installed) {
        if (!config.codigo?.repo) {
          throw new SetupError(`Tu repositorio ${found.owner}/${found.repo} todavía no tiene Pulsar. Pídele a quien te ` +
            "compartió la app que active la instalación para otras personas.");
        }
        busy(submit, true, "Instalando Pulsar…");
        await installPulsar(found, $(".checklist", form));
      }
    } catch (e) {
      token = "";
      busy(submit, false);
      return showError(error, connectProblem(e));
    }
    home = {owner: found.owner, repo: found.repo, branch: found.branch};
    local.set(KEY_TOKEN, token);
    local.set(KEY_HOME, JSON.stringify(home));
    if (found.key) local.set(KEY_PUBLIC, found.key);
    start();
  }

  class SetupError extends Error {}

  function connectProblem(e) {
    if (e instanceof SetupError) return e.message;
    if (e.status === 401) return "GitHub no reconoce esa llave. Revisa que la copiaste completa.";
    if (e.status === 0) return "Sin conexión con GitHub. Revisa tu internet y vuelve a intentar.";
    if (e.status === 403 || e.status === 404) {
      return "Tu llave no tiene los permisos que hacen falta. Créala de nuevo con el botón de arriba (ya trae los " +
        `permisos marcados) y recuerda marcar el repositorio ${repoName()}.`;
    }
    return e.message || "No se pudo conectar con GitHub.";
  }

  // El repositorio de Pulsar de quien es dueño de la llave: el de nombre conocido o, si la llave solo ve uno, ese.
  async function findHome() {
    const user = await gh("/user");
    let info = null;
    try {
      info = await gh(`/repos/${encodeURIComponent(user.login)}/${encodeURIComponent(repoName())}`);
    } catch (e) {
      if (e.status !== 404 && e.status !== 403) throw e;
    }
    if (!info) {
      let mine = [];
      try { mine = (await gh("/user/repos?per_page=100&affiliation=owner&sort=updated")) || []; } catch (e) { mine = []; }
      const candidates = mine.filter(r => r.private);
      for (const r of candidates.slice(0, 8)) {
        try { await gh(`/repos/${r.full_name}/actions/workflows/${WORKFLOW}`); info = r; break; } catch (e) { /* sin Pulsar */ }
      }
      if (!info && candidates.length === 1) info = candidates[0];
    }
    if (!info) {
      throw new SetupError(`No encuentro tu repositorio «${repoName()}». ¿Lo creaste? Al crear la llave, en ` +
        "«Repository access» tiene que estar marcado.");
    }
    if (!info.private) {
      throw new SetupError(`Tu repositorio ${info.full_name} es público: ahí no se pueden guardar datos de salud. ` +
        "Hazlo privado en GitHub (Settings → Danger Zone → Change visibility) o crea otro.");
    }
    const found = {owner: info.owner.login, repo: info.name, branch: info.default_branch || "main",
      installed: false, key: ""};
    try {
      await gh(`/repos/${found.owner}/${found.repo}/actions/workflows/${WORKFLOW}`);
      found.installed = true;
    } catch (e) {
      if (e.status !== 404) throw e;
    }
    return found;
  }

  // ------------------------------------------- instalar Pulsar en el GitHub de esta persona
  const INSTALL_STEPS = ["Revisando tu repositorio", "Creando tu llave de cifrado", "Guardándola en los secretos de GitHub",
    "Instalando el servidor de Pulsar", "Pidiendo la primera actualización"];

  async function installPulsar(found, list) {
    const base = `/repos/${found.owner}/${found.repo}`;
    list.hidden = false;
    list.innerHTML = INSTALL_STEPS.map(text => `<li><span class="check" aria-hidden="true"></span>${esc(text)}</li>`).join("");
    const items = $$("li", list);
    let step = -1;
    const next = (note = "") => {
      if (step >= 0) {
        items[step].className = "done";
        if (note) items[step].insertAdjacentHTML("beforeend", ` <span class="muted">· ${esc(note)}</span>`);
      }
      step += 1;
      if (items[step]) items[step].className = "doing";
    };
    const fail = (e, why) => {
      if (items[step]) items[step].className = "failed";
      if (e instanceof SetupError) throw e;
      if (e.status === 401) throw e;
      if (e.status === 403 || e.status === 404) throw new SetupError(why);
      throw new SetupError(`${why} (${e.message || "error de GitHub"})`);
    };
    const exists = async path => {
      try { await gh(base + path); return true; } catch (e) { if (e.status === 404) return false; throw e; }
    };

    // 1. Que el código esté publicado y ver si este repositorio ya tenía datos de Pulsar (no hay que perderlos).
    next();
    let keepKey = false, empty = false;
    try {
      const code = config.codigo;
      try {
        await gh(`/repos/${code.repo}/branches/${encodeURIComponent(code.rama || "codigo")}`);
      } catch (e) {
        if (e.status === 404) throw new SetupError("El código de Pulsar todavía no está disponible para instalar. " +
          "Avísale a quien te compartió la app.");
      }
      const vault = await exists(`/releases/tags/${STORE_TAG}`);
      const secret = await exists(`/actions/secrets/${SECRET}`);
      if (vault && !secret) {
        throw new SetupError("Este repositorio tiene datos de Pulsar cifrados con una llave que ya no está en sus " +
          "secretos. Usa un repositorio nuevo para empezar de cero.");
      }
      keepKey = vault && secret;
      empty = !(await exists(`/branches/${encodeURIComponent(found.branch)}`));
    } catch (e) {
      fail(e, "Tu llave no puede leer el repositorio: créala de nuevo con el botón de arriba y marca " + repoName() + ".");
    }

    // 2 y 3. La llave de cifrado: se crea aquí, en el navegador, y va directo a los secretos de tu repositorio.
    if (keepKey) {
      next("ya tenías una");
      next("sin cambios");
    } else {
      next();
      let pem = "";
      try {
        const pair = await crypto.subtle.generateKey({name: "RSA-OAEP", modulusLength: 3072,
          publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256"}, true, ["encrypt", "decrypt"]);
        const pkcs8 = new Uint8Array(await crypto.subtle.exportKey("pkcs8", pair.privateKey));
        found.key = b64(new Uint8Array(await crypto.subtle.exportKey("spki", pair.publicKey)));
        pem = `-----BEGIN PRIVATE KEY-----\n${b64(pkcs8).match(/.{1,64}/g).join("\n")}\n-----END PRIVATE KEY-----\n`;
        pkcs8.fill(0);
      } catch (e) {
        fail(new SetupError("Este navegador no pudo crear la llave de cifrado. Prueba con Safari o Chrome actualizados."));
      }
      next();
      try {
        const box = await gh(base + "/actions/secrets/public-key");
        const sealed = window.PulsarSello.seal(new TextEncoder().encode(pem), unb64(box.key));
        await gh(base + `/actions/secrets/${SECRET}`, {method: "PUT", body: {encrypted_value: b64(sealed), key_id: box.key_id}});
      } catch (e) {
        fail(e, "A tu llave le falta el permiso «Secrets» (lectura y escritura). Créala de nuevo con el botón de arriba.");
      } finally {
        pem = "";
      }
    }

    // 4. El servidor: el flujo de trabajo que corre varias veces al día, la zona horaria y una nota de qué es cada cosa.
    next();
    try {
      const [flow, readme] = await Promise.all(["flujo.yml", "leeme-privado.md"].map(async name => {
        const response = await fetch(name, {cache: "no-cache"});
        if (!response.ok) throw new SetupError("No se pudieron leer los archivos de instalación. Recarga la página.");
        return response.text();
      }));
      await putFile(base, ".github/workflows/pulsar.yml", flow, empty ? null : found.branch, "Pulsar: servidor");
      await putFile(base, "LEEME.md", readme, found.branch, "Pulsar: qué hay en este repositorio");
    } catch (e) {
      fail(e, "A tu llave le falta el permiso «Workflows» (lectura y escritura). Créala de nuevo con el botón de arriba.");
    }
    try {
      const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "America/Santiago";
      try {
        await gh(base + `/actions/variables/${ZONE_VAR}`, {method: "PATCH", body: {name: ZONE_VAR, value: zone}});
      } catch (e) {
        if (e.status !== 404) throw e;
        await gh(base + "/actions/variables", {method: "POST", body: {name: ZONE_VAR, value: zone}});
      }
    } catch (e) {
      fail(e, "A tu llave le falta el permiso «Variables» (lectura y escritura). Créala de nuevo con el botón de arriba.");
    }

    // 5. La primera vuelta del servidor (GitHub tarda unos segundos en reconocer un flujo nuevo).
    next();
    try {
      for (let attempt = 0; ; attempt++) {
        try {
          await gh(base + `/actions/workflows/${WORKFLOW}/dispatches`, {method: "POST",
            body: {ref: found.branch, inputs: {accion: "actualizar", solicitud: requestId()}}});
          break;
        } catch (e) {
          if ((e.status === 404 || e.status === 422) && attempt < 20) { await sleep(3000); continue; }
          throw e;
        }
      }
    } catch (e) {
      fail(e, "Pulsar quedó instalado, pero GitHub no aceptó la primera actualización. Revisa que Actions esté " +
        "activado en tu repositorio (pestaña Actions) y vuelve a conectar.");
    }
    next();
  }

  async function putFile(base, path, text, branch, message) {
    let sha;
    if (branch) {
      try {
        sha = (await gh(`${base}/contents/${path}?ref=${encodeURIComponent(branch)}`))?.sha;
      } catch (e) {
        if (e.status !== 404) throw e;
      }
    }
    const body = {message, content: b64(new TextEncoder().encode(text))};
    if (branch) body.branch = branch;
    if (sha) body.sha = sha;
    await gh(`${base}/contents/${path}`, {method: "PUT", body});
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
          <div class="side-foot">Tus datos viven en tu repositorio privado de GitHub y se actualizan solos varias veces al día.<br>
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

  const syncText = profile => down ? offText(profile) : `${profile.last_sync ? `Actualizado ${ago(profile.last_sync)}` : "Sin actualizar"}${
    quiet?.perfil === profile.id ? " · buscando lo nuevo…" : " · se actualiza solo"}`;

  function offText(profile) {
    const when = profile.last_sync ? ago(profile.last_sync) : "";
    return `Sin internet${when && ` · ${when === "recién" ? "de hace un rato" : /^\d/.test(when) ? `del ${when}` : `de ${when}`}`}`;
  }

  function paintSync() {
    const status = $("#sync-status"), profile = profileById(currentId);
    if (!status || !profile) return;
    status.textContent = syncText(profile);
    status.classList.toggle("is-off", down);
  }

  function renderTopbar(profile) {
    const bar = $("#topbar");
    if (!bar) return;
    if (!profile) { bar.innerHTML = ""; return; }
    const summary = profile.summary || (profile.has_session ? "Sin datos todavía" : "Sin sesión de Garmin");
    // sin Hevy, el botón no ocupa la barra: queda en el menú ⋯, por si algún día quiere conectarlo
    const usesHevy = Boolean(profile.hevy?.conectado || Number(profile.hevy?.entrenamientos || 0));
    const about = `${summary}${profile.account ? ` · ${profile.account}` : ""}`;
    // En el teléfono solo quedan a la vista actualizar, carreras y avisos, en un ícono: lo demás va en el menú ⋯ (clases wide y phone).
    bar.innerHTML = `
      <div class="title">
        <h1>${esc(profile.name)}</h1>
        <p class="muted about">${esc(about)}</p>
        <p class="muted sync-line"><span id="sync-status" class="${down ? "is-off" : ""}">${esc(syncText(profile))}</span></p>
      </div>
      <div class="actions">
        <button type="button" class="primary" data-action="sync">${REFRESH}<span>Actualizar</span></button>
        <button type="button" class="flag" data-action="races">${FLAG}<span>Carreras</span></button>
        ${usesHevy ? '<button type="button" class="wide" data-action="hevy" title="Tu gimnasio anotado en Hevy">Hevy</button>' : ""}
        <button type="button" class="bell" data-action="notices">${BELL}<span>Avisos</span></button>
        <div class="menu">
          <button type="button" class="icon" data-action="menu" aria-haspopup="menu" aria-expanded="false"
            aria-label="Más opciones">⋯</button>
          <div class="menu-items" role="menu" hidden>
            <p class="menu-about phone">${esc(about)}</p>
            ${usesHevy ? '<button type="button" role="menuitem" class="phone" data-action="hevy">Hevy</button>' : ""}
            <button type="button" role="menuitem" data-action="rename">Cambiar nombre</button>
            <button type="button" role="menuitem" data-action="relogin">Volver a iniciar sesión</button>
            ${usesHevy ? "" : '<button type="button" role="menuitem" data-action="hevy">Conectar Hevy…</button>'}
            <button type="button" role="menuitem" data-action="sync-all">Actualizar todos los perfiles</button>
            <button type="button" role="menuitem" class="danger-text" data-action="delete">Quitar perfil…</button>
            <button type="button" role="menuitem" data-action="disconnect">Desconectar este dispositivo…</button>
          </div>
        </div>
      </div>`;
    setBusy(Boolean(task));
    paintBell();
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
      if (!shownVersion[id]) content.innerHTML = e.status === 0
        ? stateCard("Este perfil todavía no está guardado aquí", "Sin internet no se puede traer. Aparece solo cuando vuelva.")
        : stateCard("No se pudieron cargar tus datos", e.message);
      return;
    }
    if (currentId !== id || !fresh || await outdated(fresh)) return;
    if (viewData?.id === id && Motor.can() && window.PulsarEntreno?.waiting(id)) return Motor.wake();  // falta subir algo tuyo: lo que ves va más adelante que esto
    cachePut(`vista-${id}`, fresh);
    if (shownVersion[id] === fresh.generado) return Motor.wake();
    if (Motor.on()) { Motor.id = ""; setTimeout(() => Motor.open(id), 50); }  // el motor sigue desde los datos nuevos
    if (sameView(fresh)) { shownVersion[id] = fresh.generado; viewData = fresh; }  // nada cambió: no se redibuja
    else showView(fresh);
    Motor.wake();
  }

  // Los datos se dibujaron con otra hoja de estilos: si hay una versión nueva de la página, primero se trae (si no, los
  // gráficos saldrían sin color). La recarga los vuelve a pedir.
  const STYLE = (document.querySelector('link[href*="dashboard.css?v="]')?.href.match(/v=([0-9a-f]+)/) || [])[1] || "";
  const outdated = async fresh => Boolean(fresh.estilo && STYLE && fresh.estilo !== STYLE && await newVersion());

  const sameView = fresh => Boolean(viewData && viewData.id === fresh.id && viewData.version === fresh.version && viewData.body &&
    viewData.body === fresh.body && JSON.stringify(viewData.graficos) === JSON.stringify(fresh.graficos));

  const VIEW_VERSION = 2;  // nube.FORMAT_VERSION

  // Lo que ya viste de cada perfil (entrenamientos y noches): se recuerda en este teléfono para no avisarte dos veces de lo mismo.
  const KEY_SEEN = "pulsar-visto";
  const seenNews = () => { try { return JSON.parse(local.get(KEY_SEEN) || "{}") || {}; } catch (e) { return {}; } };
  const unseen = view => { const seen = seenNews()[view.id]; return seen ? (view.novedades || []).filter(x => !seen.includes(x)) : []; };
  const markSeen = view => { if (view.novedades) local.set(KEY_SEEN, JSON.stringify({...seenNews(), [view.id]: view.novedades})); };

  function showView(view) {
    const content = $("#contenido");
    markSeen(view);
    if (charts) { charts.dispose(); charts = null; }
    shownVersion[view.id] = view.generado;
    viewData = view;
    if (!view.body) {
      content.innerHTML = stateCard("Todavía no hay actividades",
        "Garmin no tiene actividades en esta cuenta. Cuando grabes una con tu reloj, toca «Actualizar».");
      return;
    }
    if (view.version !== VIEW_VERSION) {  // datos de una versión anterior de Pulsar: se rehacen en la próxima actualización
      content.innerHTML = stateCard("Pulsar se actualizó",
        "Tus gráficos se están rehaciendo con la nueva versión. Toca «Actualizar» o espera unos minutos.");
      return;
    }
    content.innerHTML = view.body;
    if (window.PulsarGraficos && view.graficos) charts = window.PulsarGraficos.mount(view.graficos, content);
    paintSend();
  }

  function pickProfile() {
    const fromHash = decodeURIComponent((location.hash.match(/^#p=([^&]+)/) || [])[1] || "");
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
        toast(e.status === 0 ? "Ves lo último que quedó guardado. Se actualiza solo cuando vuelva internet." : `No se pudo actualizar: ${e.message}`);
      }
      return;
    }
    if (!fresh) {
      if (!homeChecked) {  // ¿no hay datos todavía, o esta llave no ve el repositorio?
        try {
          await gh(repo(""));
          try {
            await gh(repo(`/actions/workflows/${WORKFLOW}`));
          } catch (e) {
            if (e.status !== 404) throw e;
            if (!config.codigo?.repo) throw e;
            local.del(KEY_TOKEN);  // sin el flujo nunca llegarían datos: hay que instalar (o reinstalar) Pulsar
            token = "";
            return showConnect(`Pulsar no está instalado en ${home.owner}/${home.repo}. Pega tu llave para instalarlo.`, "nuevo");
          }
          homeChecked = true;
        } catch (e) {
          if (e.status === 401) return tokenProblem();
          if (e.status === 404 || e.status === 403) {
            const name = `${home.owner}/${home.repo}`;
            for (const key of [KEY_HOME, KEY_TOKEN]) local.del(key);
            home = null;
            token = "";
            return showConnect(`Esta llave no tiene acceso a ${name}. Créala de nuevo y marca tu repositorio de Pulsar.`,
              "conectar");
          }
        }
      }
      return showFirstRun();
    }
    homeChecked = true;
    stopFirstRunWatch();
    if (fresh.clave) local.set(KEY_PUBLIC, fresh.clave);
    index = fresh;
    cachePut("perfiles", fresh);
    renderShell();
    const id = pickProfile();
    if (!id) return renderNoProfiles();
    await openProfile(id);
    checkNotices();
    freshen();
    keepAll();
  }

  // Recién instalado: el servidor todavía está preparando los datos por primera vez.
  function showFirstRun() {
    index = {perfiles: []};
    renderShell();
    renderTopbar(null);
    $("#contenido").innerHTML = `<section class="card state-card"><div class="spinner" aria-hidden="true"></div>
      <h2>Preparando Pulsar en tu GitHub</h2>
      <p class="muted">El servidor de Pulsar está dando su primera vuelta en tu cuenta. Tarda unos minutos; esta
      pantalla se actualiza sola.</p></section>`;
    if (!firstRunTimer) firstRunTimer = setInterval(() => { if (!task) refreshIndex(); }, FIRST_RUN_POLL_MS);
  }

  function stopFirstRunWatch() {
    if (firstRunTimer) { clearInterval(firstRunTimer); firstRunTimer = null; }
  }

  function tokenProblem() {
    local.del(KEY_TOKEN);
    token = "";
    showConnect("Tu llave de GitHub venció o ya no es válida. Crea una nueva y pégala aquí.", "conectar");
  }

  // -------------------------------------------------- avisos y progreso
  const endBanner = () => { const element = $("#banner"); if (element) element.hidden = true; };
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
    $$("[data-action=races], [data-action=rename], [data-action=delete], [data-action=sync-all], [data-action=hevy], [data-action=hevy-send], [data-action=hevy-send-all], [data-action=notices]")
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
  async function runTask(accion, {perfil = "", datos = null, label = "", onNote = null, prepare = null, callado = false} = {}) {
    if (task) {
      toast("Espera a que termine lo que está en curso.");
      return null;
    }
    const id = requestId();
    const inputs = {accion, perfil, solicitud: id};
    task = {id, accion, perfil, label, callado, started: Date.now(), runId: null};
    setBusy(true);
    banner({label: label || "Pidiendo al servidor…", detail: "", percent: 2});
    try {
      if (datos) inputs.datos = await seal(datos);
      if (prepare) await prepare(id);
      await gh(repo(`/actions/workflows/${WORKFLOW}/dispatches`), {method: "POST", body: {ref: home.branch || "main", inputs}});
    } catch (e) {
      task = null;
      setBusy(false);
      if (e.status === 401) { tokenProblem(); return null; }
      if (callado && !e.prepared && (!e.status || e.status >= 500)) { endBanner(); return null; }  // sin internet: se intenta de nuevo solo
      const message = e.prepared ? e.message : e.status === 403 || e.status === 404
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
      if (task !== current) return null;  // desconectaste el teléfono: esta tarea ya no es de esta pantalla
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

  // Lo que se guardó en segundo plano no te borra lo que estás cambiando ahora: la pantalla se pone al día cuando terminas.
  let catchUp = 0;
  function refreshWhenFree() {
    clearTimeout(catchUp);
    if (task) return;
    if (editingPlan() || document.querySelector("dialog[open]") || window.PulsarEntreno?.busy()) catchUp = setTimeout(refreshWhenFree, 2000);
    else refreshIndex();
  }

  async function endTask(note) {
    const quietly = task?.callado;
    task = null;
    local.del(KEY_TASK);
    setBusy(false);
    if (!note) return null;
    hideBanner();
    if (quietly) refreshWhenFree();
    else await refreshIndex();
    return {estado: note.estado, mensaje: note.mensaje || "", perfil: note.perfil || "", nuevas: note.nuevas || 0,
      hevy: note.hevy || ""};
  }

  async function runSync(profileId, {all = false} = {}) {
    if (down) {
      await Promise.race([retry(), sleep(3000)]);  // puede que ya haya vuelto y Pulsar todavía no lo note
      if (down) return toast("Todavía no hay internet. Pulsar se actualiza solo cuando vuelva.");
    }
    const profile = profileById(profileId);
    const label = all ? "Actualizando todos los perfiles…" : "Actualizando con Garmin…";
    const result = !all && !task && quiet?.perfil === profileId ? await adopt(label)
      : await runTask("actualizar", {perfil: all ? "" : profileId, label});
    if (!result) return;
    if (result.estado === "listo") {
      const n = Number(result.nuevas || 0);
      if (result.hevy) toast(result.hevy, 9000);  // Garmin anduvo, pero Hevy no
      else toast(n ? `Listo: ${n} actividad${n === 1 ? "" : "es"} nueva${n === 1 ? "" : "s"}` : $("[data-sync-note]")
        ? "Garmin todavía no tiene tu sueño de anoche: abre Garmin Connect y vuelve a actualizar." : "Todo al día");
    } else {
      const after = profileById(profileId) || profile;
      banner({state: result.estado === "login" ? "login" : "error",
        label: result.estado === "login" ? "Hay que volver a iniciar sesión." : "No se pudo actualizar.",
        detail: result.mensaje || after?.message || ""});
    }
  }

  // ------------------------------------------ al abrir, Pulsar se pone al día solo
  // GitHub corre las actualizaciones automáticas cuando puede, a veces con muchas horas de atraso. Por eso, si al abrir
  // la app los datos tienen un rato, la página pide una sin que toques nada. No bloquea ningún botón ni te mueve lo que
  // estás leyendo: si llega algo nuevo y ya vas más abajo, te avisa y tú decides cuándo verlo.
  const STALE_MS = 45 * 60 * 1000, ASK_AGAIN_MS = 30 * 60 * 1000, QUIET_TIMEOUT_MS = 8 * 60 * 1000;
  const KEY_QUIET = "pulsar-al-abrir";  // {perfil: cuándo se pidió la última vez}

  async function freshen() {
    const profile = profileById(currentId);
    if (!profile?.has_session || profile.last_status === "sesión vencida" || !token || !home || task || quiet || local.get(KEY_TASK)) return;
    let asked = {};
    try { asked = JSON.parse(local.get(KEY_QUIET) || "{}") || {}; } catch (e) { /* dato dañado */ }
    const now = Date.now();
    if (now - (Date.parse(profile.last_sync || "") || 0) < STALE_MS || now - (asked[profile.id] || 0) < ASK_AGAIN_MS) return;
    local.set(KEY_QUIET, JSON.stringify({...asked, [profile.id]: now}));
    const mine = {id: requestId(), accion: "actualizar", perfil: profile.id, label: "", started: now, runId: null};
    quiet = mine;
    paintSync();
    let sent = true;
    try {
      await gh(repo(`/actions/workflows/${WORKFLOW}/dispatches`), {method: "POST",
        body: {ref: home.branch || "main", inputs: {accion: mine.accion, perfil: mine.perfil, solicitud: mine.id}}});
    } catch (e) {  // sin conexión o sin permiso: queda el botón «Actualizar», que sí lo explica
      sent = false;
      if (e.status === 0) local.set(KEY_QUIET, JSON.stringify(asked));  // no alcanzó a pedirse: se pide apenas vuelva internet
    }
    while (sent && quiet === mine && Date.now() - mine.started < QUIET_TIMEOUT_MS) {
      await sleep(4000);
      const note = await readJson(`buzon/${mine.id}.json`, "buzon").catch(() => null);
      if (note && FINAL.has(note.estado)) break;
    }
    if (quiet !== mine) return;  // la tomó «Actualizar»
    quiet = null;
    paintSync();
    if (sent) await arrived(mine.perfil);
  }

  // «Actualizar» mientras ya se estaba poniendo al día: se sigue esa misma, sin pedir otra.
  function adopt(label) {
    task = {...quiet, label};
    quiet = null;
    paintSync();
    setBusy(true);
    banner({label, percent: null});
    local.set(KEY_TASK, JSON.stringify(task));
    return follow(task, null);
  }

  const reading = () => editingPlan() || window.PulsarEntreno?.busy() || document.querySelector("dialog[open]") || $("#contenido details[open], #contenido [data-plan][data-open]") ||
    (document.scrollingElement || document.documentElement).scrollTop > 240;

  async function arrived(id) {
    if (task || currentId !== id) return;
    const fresh = await readJson(`perfiles/${encodeURIComponent(id)}.json.gz`, "datos").catch(() => null);
    if (!fresh || task || currentId !== id) return;
    if (!window.PulsarEntreno?.waiting(id)) cachePut(`vista-${id}`, fresh);  // aunque sigas leyendo, ya queda guardado
    if (sameView(fresh) || !reading()) return refreshIndex();
    const news = unseen(fresh);
    if (!news.length) {  // solo avanzaron los números: no se interrumpe ni se mueve lo que estás leyendo
      const latest = await readJson("perfiles.json", "datos").catch(() => null);
      if (latest && !task) { index = latest; paintSync(); }
      return;
    }
    markSeen(fresh);
    const trained = news.some(x => !x.startsWith("sueno:"));
    toast(trained ? "Llegó tu entrenamiento." : "Llegó tu sueño de anoche.", 20000, {text: "Ver", run: async () => {
      if (!task) await refreshIndex();
      charts?.goTo?.(trained ? ".training-card" : ".glances");
    }});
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
        <h2 id="dlg-races-title" tabindex="-1" autofocus>Carreras</h2>
        <div class="race-plan"><div><b>Prepararme para una carrera</b><p class="muted">Dices qué día es y Pulsar te arma el plan hasta ese día.</p></div>
    <button type="button" class="primary" data-race-open>Armar mi plan</button></div>
        <h3 class="race-sub">Tus carreras</h3>
        <ul class="race-list"></ul>
        <details class="race-past"><summary>Anotar una carrera que ya corriste</summary>
        <p class="muted small">Solo la marca con una línea en tus gráficos.</p>
        <form data-race-add class="race-add" novalidate>
          <label>¿Qué día la corriste? <span class="date-pick is-empty"><input type="date" name="date"></span></label>
          <label class="grow">Nombre <input name="name" maxlength="80" placeholder="Si lo dejas vacío, se usa el de la actividad"></label>
          <button type="submit"><span class="label">Anotar</span></button>
        </form></details>
        <p class="form-error" role="alert" hidden></p>
        <div class="form-actions"><button type="button" data-close>Listo</button></div>
      </dialog>
      <dialog id="dlg-hevy" class="dlg wide" aria-labelledby="dlg-hevy-title">
        <h2 id="dlg-hevy-title">Hevy: tu gimnasio en Pulsar</h2>
        <p class="muted">Si anotas tus series en Hevy, Pulsar cuenta tu esfuerzo real en el gimnasio (series, peso y
        RPE) y no solo tu pulso, que en las pesas sube poco. Si no usas Hevy, no necesitas hacer nada.</p>
        <div class="hevy-state" data-hevy-state></div>
        <section class="hevy-way">
          <h3 data-hevy-key-title>Con Hevy Pro: se actualiza solo</h3>
          <p class="muted small">Entra a hevy.com → Settings → Developer, crea tu llave (API key) y pégala aquí. Viaja
          cifrada: solo el servidor de Pulsar puede leerla. Lee tus entrenamientos y solo escribe en Hevy cuando tocas
          «Mandar a Hevy».</p>
          <form data-hevy-key class="race-add" novalidate>
            <label class="grow">Llave de Hevy <input type="password" name="key" autocomplete="off" spellcheck="false"
              autocapitalize="off" placeholder="Pega tu llave"></label>
            <button type="submit" class="primary"><span class="label">Conectar</span></button>
          </form>
        </section>
        <section class="hevy-way">
          <h3>Sin Hevy Pro: importa tu archivo</h3>
          <p class="muted small">En la app de Hevy: Perfil → Ajustes → Exportar e importar datos → Exportar
          entrenamientos, y guárdalo en Archivos. Elígelo aquí (.csv). Para sumar lo nuevo, vuelve a importarlo:
          reemplaza al anterior.</p>
          <form data-hevy-file class="race-add" novalidate>
            <label class="grow">Archivo de Hevy <input type="file" name="file" accept=".csv,text/csv,text/plain"></label>
            <button type="submit" class="primary"><span class="label">Importar</span></button>
          </form>
        </section>
        <section class="hevy-way" data-hevy-manage hidden>
          <h3>Desconectar</h3>
          <p class="muted small"><span data-hevy-keep-text>Sin la llave, Pulsar deja de traer lo nuevo y mantiene lo
          que ya trajo. </span>Borrar todo quita de Pulsar los entrenamientos de Hevy de este perfil; en Hevy no se
          borra nada.</p>
          <div class="row-actions"><button type="button" data-hevy-off="keep">Quitar la llave</button>
            <button type="button" class="danger-soft" data-hevy-off="forget">Borrar todo lo de Hevy…</button></div>
        </section>
        <p class="form-error" role="alert" hidden></p>
        <div class="form-actions"><button type="button" data-close>Listo</button></div>
      </dialog>
      <dialog id="dlg-notices" class="dlg" aria-labelledby="dlg-notices-title">
        <form data-notices novalidate>
          <h2 id="dlg-notices-title">Avisos en este dispositivo</h2>
          <p class="muted">Del perfil <b data-notices-who></b>. Llegan entre las 8:00 y las 22:00, pocos y sin tus datos
          de salud a la vista.</p>
          <p class="hint" data-notices-cannot hidden></p>
          <div data-notices-can>
            <label class="check-row"><input type="checkbox" name="entreno"><span><b>Cómo te fue al entrenar</b>
              <small>Cuando tu sesión ya está revisada: lo mejor, qué corregir y qué sigue.</small></span></label>
            <label class="check-row"><input type="checkbox" name="semana"><span><b>Tu semana está lista</b>
              <small>El domingo en la tarde: qué mejoró, qué faltó y un consejo.</small></span></label>
            <label class="check-row"><input type="checkbox" name="plan"><span><b>Tu plan de carrera</b>
              <small>Solo cuando conviene cambiar una sesión.</small></span></label>
            <label class="check-row"><input type="checkbox" name="cuerpo"><span><b>Algo cambió en tu cuerpo</b>
              <small>Solo si varias señales del reloj se salen de lo tuyo a la vez.</small></span></label>
            <label class="check-row"><input type="checkbox" name="sesion"><span><b>Garmin te pide iniciar sesión</b>
              <small>Para que no te quedes sin datos nuevos.</small></span></label>
          </div>
          <p class="form-error" role="alert" hidden></p>
          <div class="form-actions"><button type="button" class="danger-soft" data-notices-off hidden><span
              class="label">Apagar</span></button><button type="button" data-close>Cerrar</button>
            <button type="submit" class="primary"><span class="label">Activar avisos</span></button></div>
        </form>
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
    $("form[data-hevy-key]").addEventListener("submit", submitHevyKey);
    $("form[data-hevy-file]").addEventListener("submit", submitHevyFile);
    $$("[data-hevy-off]").forEach(b => b.addEventListener("click", () => hevyOff(b)));
    $("form[data-notices]").addEventListener("submit", submitNotices);
    $("[data-notices-off]").addEventListener("click", noticesOff);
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
      else if (action === "hevy") openHevy();
      else if (action === "hevy-send" || action === "hevy-send-all") sendToHevy(target, action === "hevy-send-all");
      else if (action === "notices") openNotices();
      else if (action === "rename") openRename();
      else if (action === "delete") $("#dlg-delete").showModal();
      else if (action === "disconnect") $("#dlg-disconnect").showModal();
    });
    document.addEventListener("keydown", event => { if (event.key === "Escape") closeMenu(); });
    document.addEventListener("submit", event => {
      if (event.target.matches("[data-pg-form], [data-pg-edits]")) {
        event.preventDefault();
        saveProgram(event.target);
        return;
      }
      const same = event.target.matches("[data-eq-form]");
      if (!same && !event.target.matches("[data-wp-form]")) return;
      event.preventDefault();
      if (same) saveSame(event.target);
      else saveWeekPlan(event.target);
    });
  }

  async function disconnect(event) {
    event.preventDefault();
    pushSubscription().then(s => s?.unsubscribe()).catch(() => {});  // el servidor lo nota y lo olvida
    for (const key of [KEY_TOKEN, KEY_TASK, KEY_ACTIVE, KEY_HOME, KEY_PUBLIC, KEY_NOTICES, KEY_SEEN, KEY_KEPT]) local.del(key);
    home = null;
    homeChecked = false;
    publicKey = null;
    publicKeyB64 = "";
    try { await Promise.all([CACHE, PHOTOS].map(name => caches.delete(name))); } catch (e) { /* nada */ }
    token = "";
    task = null;
    quiet = null;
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
    $("form[data-race-add]", dialog).date.max = localDay();
    $(".race-past", dialog).open = false;
    await paintRaces();
    dialog.showModal();
  }

  const localDay = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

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
    if (!form.date.value) return showError($(".form-error", dialog), "Elige qué día la corriste.");
    if (form.date.value > localDay()) return showError($(".form-error", dialog), "Esa fecha todavía no llega. Para una carrera que viene, toca «Armar mi plan».");
    showError($(".form-error", dialog), "");
    const result = await simpleTask(form, "carrera", {fecha: form.date.value, nombre: form.name.value},
      "Guardando la carrera…");
    if (result?.estado === "listo") {
      form.reset();
      toast("Carrera guardada");
      await paintRaces();
    }
  }

  // «No la voy a correr», en la tarjeta de la carrera (carrera.js)
  window.PulsarQuitarCarrera = async (fecha, label) => {
    const result = await runTask("quitar-carrera", {perfil: currentId, datos: {fecha}, label});
    if (!result) return null;
    const ok = result.estado === "listo";
    toast(ok ? "Carrera quitada" : result.mensaje || "No se pudo.", 7000);
    return {ok, message: result.mensaje};
  };

  // El plan de una carrera (carrera.js): crearlo, cambiarlo, mandarlo al reloj o quitarlo
  window.PulsarPlanCarrera = async (datos, label, quiet) => {
    const result = await runTask("plan-carrera", {perfil: currentId, datos, label});
    if (!result) return null;
    const ok = result.estado === "listo";
    if (ok || !quiet) toast(result.mensaje || (ok ? "Listo" : "No se pudo."), 8000);
    return {ok, message: result.mensaje};
  };

  // -------------------------------------------------------------------- Hevy
  const shortDate = iso => new Date(`${iso}T12:00:00`).toLocaleDateString("es", {day: "numeric", month: "short",
    year: iso.slice(0, 4) === String(new Date().getFullYear()) ? undefined : "numeric"});

  function paintHevy() {
    const info = profileById(currentId)?.hevy || {};
    const dialog = $("#dlg-hevy");
    const state = $("[data-hevy-state]", dialog);
    const n = Number(info.entrenamientos || 0);
    if (!info.conectado && !n) {
      state.innerHTML = "<p>Todavía no hay entrenamientos de Hevy en este perfil.</p>";
    } else {
      let count = `${n} entrenamiento${n === 1 ? "" : "s"}`;
      if (info.primero && info.ultimo) count += `, del ${shortDate(info.primero)} al ${shortDate(info.ultimo)}`;
      const head = info.conectado ? "<b>Conectado con tu llave</b>: se actualiza solo cada vez que se actualiza Pulsar."
        : `<b>Importado del archivo</b>${info.importado ? ` ${esc(ago(info.importado))}` : ""}.`;
      state.innerHTML = `<p>${head} ${esc(count)}.</p>` +
        (info.problema ? `<p class="hevy-problem">${esc(info.problema)}</p>` : "");
    }
    $("[data-hevy-key-title]", dialog).textContent = info.conectado ? "Cambiar la llave" : "Con Hevy Pro: se actualiza solo";
    $("[data-hevy-manage]", dialog).hidden = !info.conectado && !n;
    $("[data-hevy-off=keep]", dialog).hidden = !info.conectado;
    $("[data-hevy-keep-text]", dialog).hidden = !info.conectado;
    const forget = $("[data-hevy-off=forget]", dialog);
    forget.setAttribute("data-armed", "0");
    forget.textContent = "Borrar todo lo de Hevy…";
  }

  function openHevy() {
    const dialog = $("#dlg-hevy");
    showError($(".form-error", dialog), "");
    $$("form", dialog).forEach(form => form.reset());
    paintHevy();
    dialog.showModal();
  }

  async function hevyDone(result) {
    if (!result) return;
    if (result.estado === "listo") {
      $("#dlg-hevy").close();
      toast(result.mensaje || "Listo", 7000);
    } else {
      showError($("#dlg-hevy .form-error"), result.mensaje || "No se pudo.");
      if ($("#dlg-hevy").open) paintHevy();
    }
  }

  // «Mandar a Hevy»: la próxima sesión de la rutina elegida, como rutina en la app de Hevy
  let sent = null;  // {id, key, ok, text}: lo último que se mandó, para mostrarlo aunque la página se vuelva a dibujar

  function paintSend() {
    const on = Boolean(profileById(currentId)?.hevy?.conectado);
    $$("[data-needs-hevy]").forEach(x => { x.hidden = !on; });
    const box = $("[data-hevy-send]");
    if (!box) return;
    box.hidden = !profileById(currentId)?.hevy?.conectado;
    $$("[data-action=hevy-send]").forEach(b => { b.disabled = !!task; });
    $$("[data-hevy-sent]").forEach(note => {
      const card = note.closest("[data-rt]");  // en la tarjeta de una rutina, solo lo de esa rutina
      const mine = sent && sent.id === currentId && (!card || card.dataset.rt === sent.key) ? sent : null;
      note.classList.toggle("bad", !!mine && !mine.ok);
      note.textContent = mine?.text || "";
      note.hidden = !mine;
    });
  }

  async function sendToHevy(button, all = false) {
    const id = currentId;
    const open = $("[data-plan-pick]")?.value || "";
    const key = all ? `*${$("[data-plan-id]:not([hidden])")?.dataset.gym || ""}` : button.dataset.routine || open;  // desde la tarjeta, la suya; desde una rutina abierta, esa
    sent = null;
    paintSend();
    busy(button, true, "Mandando a Hevy…");
    const result = await runTask("hevy-rutina", {perfil: id, datos: {rutina: key, sumar: all || key !== open ? [] : window.PulsarPlan?.added() || []}, label: all ? "Mandando tus rutinas a Hevy…" : "Mandando tu rutina a Hevy…"});
    busy(button, false);
    if (result) sent = {id, key, ok: result.estado === "listo", text: result.mensaje || "No se pudo mandar."};
    paintSend();
  }

  async function submitHevyKey(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const key = form.key.value.trim();
    if (!key) return showError($("#dlg-hevy .form-error"), "Pega tu llave de Hevy.");
    form.key.value = "";  // la llave no queda en la página
    showError($("#dlg-hevy .form-error"), "");
    await hevyDone(await simpleTask(form, "hevy", {llave: key}, "Conectando con Hevy…"));
  }

  // El archivo no cabe en los datos de la solicitud: va comprimido y cifrado al buzón, y el servidor lo lee de ahí.
  async function packHevyFile(file) {
    let bytes = new Uint8Array(await file.arrayBuffer());
    if (typeof CompressionStream !== "undefined") {
      const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("gzip"));
      bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    }
    return sealBytes(bytes);
  }

  async function submitHevyFile(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const error = $("#dlg-hevy .form-error");
    const file = form.file.files[0];
    if (!file) return showError(error, "Elige el archivo que exportaste de Hevy.");
    if (file.size > 40 * 1024 * 1024) return showError(error, "El archivo es demasiado grande (más de 40 MB).");
    showError(error, "");
    const submit = $("button[type=submit]", form);
    busy(submit, true, "Preparando…");
    let sealed;
    try {
      sealed = await packHevyFile(file);
    } catch (e) {
      busy(submit, false);
      return showError(error, e.message && e.message.startsWith("Pulsar") ? e.message : "No se pudo leer el archivo.");
    }
    busy(submit, false);
    busy(submit, true, "Enviando a tu GitHub…");
    const result = await runTask("hevy-archivo", {
      perfil: currentId, label: "Importando tu archivo de Hevy…",
      prepare: async id => {
        try {
          // el nombre lleva el número de esta solicitud: nunca existe antes, así que se escribe directo
          await gh(repo(`/contents/buzon/${id}-hevy.txt`), {method: "PUT",
            body: {message: "Pulsar: archivo de Hevy", content: btoa(sealed), branch: "buzon"}});
        } catch (e) {
          const problem = new Error(e.status === 404 || e.status === 422
            ? "No se pudo dejar el archivo en tu GitHub. Toca «Actualizar» una vez y vuelve a intentar."
            : e.message);
          problem.prepared = true;
          throw problem;
        }
      },
    });
    busy(submit, false);
    form.reset();
    await hevyDone(result);
  }

  async function hevyOff(button) {
    const forget = button.dataset.hevyOff === "forget";
    if (forget && button.getAttribute("data-armed") !== "1") {  // borrar pide un segundo toque
      button.setAttribute("data-armed", "1");
      button.textContent = "Toca de nuevo para borrar";
      setTimeout(() => {
        if (button.disabled) return;
        button.setAttribute("data-armed", "0");
        button.textContent = "Borrar todo lo de Hevy…";
      }, 4000);
      return;
    }
    showError($("#dlg-hevy .form-error"), "");
    busy(button, true, forget ? "Borrando…" : "Quitando…");
    const result = await runTask("hevy", {perfil: currentId, datos: {quitar: true, borrar: forget},
      label: forget ? "Borrando lo de Hevy…" : "Quitando la llave de Hevy…"});
    busy(button, false);
    await hevyDone(result);
  }

  // ------------------------------------------------- tu semana de gimnasio
  const editingPlan = () => Boolean($("[data-wp-form]:not([hidden]), .eq-save:not([hidden]), [data-pg-form]:not([data-sent]) [data-pg-save]:not([hidden]), [data-pg-bar]:not([hidden])"));  // hay algo sin guardar

  // «¿Es el mismo en tus gimnasios?»: guarda tus respuestas
  // En segundo plano: queda en la fila de entreno.js y puedes seguir usando la app. False si esta página no la trae.
  function saveLater(accion, datos, label) {
    if (!window.PulsarEntreno?.later) return false;
    window.PulsarEntreno.later({accion, datos: JSON.parse(JSON.stringify(datos)), label});
    return true;
  }

  async function saveSame(form) {
    if (saveLater("iguales", {respuestas: JSON.parse(form.dataset.eqAnswers || "{}")}, "Guardando tus respuestas…")) {
      form.querySelector(".eq-save").hidden = true;
      return;
    }
    const error = $(".wp-error", form), submit = $("button[type=submit]", form);
    showError(error, "");
    busy(submit, true, "Guardando, tarda un minuto…");
    const result = await runTask("iguales", {perfil: currentId, datos: {respuestas: JSON.parse(form.dataset.eqAnswers || "{}")},
      label: "Guardando tus respuestas…"});
    busy(submit, false);
    if (!result) return;
    if (result.estado === "listo") toast(result.mensaje || "Guardado", 5000);
    else showError(error, result.mensaje || "No se pudo guardar.");
  }

  // «¿Quién arma tus rutinas?» y los ejercicios que cambias en una sugerida
  async function saveProgram(form) {
    if (form.matches("[data-pg-edits]") && saveLater("programa", {programa: window.PulsarPrograma.answer(form)}, "Guardando tus cambios…")) {
      form.hidden = true;
      return;
    }
    if (form.matches("[data-pg-form]") && Motor.on()) {  // un plan nuevo, o volver al tuyo: lo arma este teléfono
      const error = $(".wp-error", form), submit = $("[data-pg-save]", form), datos = JSON.parse(JSON.stringify({programa: window.PulsarPrograma.answer(form)}));
      showError(error, "");
      busy(submit, true, "Armando…");
      form.dataset.sent = "1";
      const done = await Motor.run("programa", datos);
      busy(submit, false);
      delete form.dataset.sent;
      if (done) {
        if (!done.ok) return showError(error, done.mensaje);
        window.PulsarEntreno.later({accion: "programa", datos, label: "Guardando tu plan…", hecho: true});
        return;
      }
    }
    const error = $(".wp-error", form), submit = $("[data-pg-save]", form);
    showError(error, "");
    busy(submit, true, "Guardando, tarda un minuto…");
    const result = await runTask("programa", {perfil: currentId, datos: {programa: window.PulsarPrograma.answer(form)},
      label: "Guardando tus rutinas…"});
    busy(submit, false);
    if (!result) return;
    if (result.estado === "listo") toast(result.mensaje || "Guardado", 5000);
    else showError(error, result.mensaje || "No se pudo guardar.");
  }

  async function saveWeekPlan(form) {
    const error = $(".wp-error", form), submit = $("button[type=submit]", form);
    const dias = Object.fromEntries($$("[data-wp-day]", form).map(s => [s.dataset.wpDay, s.value]));
    if (saveLater("plan-semana", {dias}, "Guardando tu semana…")) {
      form.hidden = true;
      return;
    }
    showError(error, "");
    busy(submit, true, "Guardando, tarda un minuto…");
    const result = await runTask("plan-semana", {perfil: currentId, datos: {dias}, label: "Guardando tu semana…"});
    busy(submit, false);
    if (!result) return;
    if (result.estado === "listo") toast(result.mensaje || "Plan guardado", 5000);
    else showError(error, result.mensaje || "No se pudo guardar.");
  }

  // ------------------------------------------------- el gimnasio, calculado en este teléfono (motor.js)
  // Se enciende por detrás la primera vez que miras Gimnasio. Si algo falla, todo sigue como antes: lo hace el servidor.
  const Motor = {
    worker: null, waits: new Map(), n: 0, id: "", broken: false, opening: null, warm: false, html: "", timer: 0,
    links: () => ({motor: config.motor, codigo: $("link[data-motor=zip]", document)?.getAttribute("href"), js: $("link[data-motor=js]", document)?.getAttribute("href")}),
    can() { return Boolean(!this.broken && config.motor && window.Worker); },
    on() { return Boolean(this.id && this.id === currentId && !this.broken); },
    fail(why) {
      console.warn("Pulsar: el gimnasio lo calcula el servidor.", why);
      this.broken = true;
      this.worker?.terminate();
      this.worker = null;
      this.waits.forEach(done => done({roto: why}));
      this.waits.clear();
    },
    ask(message, transfer = []) {
      const {js, ...links} = this.links();
      if (!this.worker) {
        this.worker = new Worker(js, {type: "module"});
        this.worker.onmessage = ({data}) => { this.waits.get(data.id)?.(data); this.waits.delete(data.id); };
        this.worker.onerror = e => this.fail(e.message || "no partió");
      }
      const id = ++this.n;
      return new Promise(done => { this.waits.set(id, done); this.worker.postMessage({id, ...links, ...message}, transfer); });
    },
    // Abre los datos de un perfil y les aplica lo que ya cambiaste y todavía no sube.
    async open(id) {
      const links = this.links();
      if (this.broken || this.opening === id || !id || !links.motor || !links.js || !links.codigo || !window.Worker || !window.PulsarEntreno?.pasos) return;
      this.opening = id;
      try {
        const bytes = await this.pack(id);
        if (!bytes || currentId !== id || this.broken) return;
        this.id = id;  // desde aquí, lo que cambies va a la fila de este motor
        const answer = await this.ask({accion: "abrir", paquete: bytes, pasos: window.PulsarEntreno.pasos(id)}, [bytes]);
        if (answer.roto) {
          if (/\bversion\b/.test(answer.roto)) { this.id = ""; return; }  // la página y tus datos son de versiones distintas: se arregla en la próxima vuelta
          return this.fail(answer.roto);
        }
        this.warm = true;
        if (answer.html) this.show(id, answer.html);
      } catch (e) {
        this.id = "";
      } finally {
        this.opening = null;
        if (this.id !== id) console.info("Pulsar: gimnasio en el servidor por ahora");
      }
    },
    async pack(id) {
      const key = `./__pulsar/motor-${id}`;
      try {
        const answer = await readFile(`perfiles/${encodeURIComponent(id)}.motor`, "datos");
        if (!answer) return null;
        const bytes = await answer.arrayBuffer();
        const of = {"X-Generado": profileById(id)?.generado || ""};
        try { await (await caches.open(CACHE)).put(key, new Response(bytes.slice(0), {headers: of})); } catch (e) { /* solo para usarlo sin internet */ }
        return bytes;
      } catch (e) {
        if (e.status === 401) throw e;
        return (await (await caches.open(CACHE)).match(key))?.arrayBuffer() || null;
      }
    },
    // Si ya lo usaste en este teléfono, su copia para usarlo sin internet avanza junto con lo que ves.
    async renew(p) {
      const kept = await (await caches.open(CACHE)).match(`./__pulsar/motor-${p.id}`);
      if (kept && p.generado && kept.headers.get("X-Generado") !== p.generado) await this.pack(p.id);
    },
    async run(accion, datos) {  // null: no se pudo calcular aquí
      const id = currentId, answer = await this.ask({accion: "aplicar", paso: {accion, datos}});
      if (answer.roto) { this.fail(answer.roto); return null; }
      if (answer.ok) this.show(id, answer.html);
      return answer;
    },
    async apply(job) {
      const answer = await this.run(job.accion, job.datos);
      if (!answer) return refreshWhenFree();
      if (answer.ok) { if (!job.callado && job.accion !== "entreno") window.PulsarEntreno.say(answer.mensaje, 4000); return; }
      window.PulsarEntreno.drop(job.id);
      window.PulsarEntreno.say(answer.mensaje, 7000);
      if (viewData?.id === currentId) showView(viewData);  // la pantalla vuelve a lo que vale
    },
    // Cambia solo la pestaña Gimnasio, sin mover lo que miras. Si estás a medias de algo, espera.
    show(id, html) { this.html = html; this.paint(id); },
    paint(id) {
      clearTimeout(this.timer);
      if (!this.html || viewData?.id !== id || currentId !== id) return;
      // La hoja de la molestia no espera: está fuera de la página y se pone al día sola (molestia.js).
      if (editingPlan() || document.querySelector("dialog[open]:not(.mo-sheet)") || window.PulsarEntreno?.busy()) { this.timer = setTimeout(() => this.paint(id), 400); return; }
      const [a, b] = ["<!--gimnasio-->", "<!--/gimnasio-->"], from = viewData.body.indexOf(a), to = viewData.body.indexOf(b);
      if (from < 0 || to < 0) return;
      const body = viewData.body.slice(0, from + a.length) + this.html + viewData.body.slice(to);
      this.html = "";
      const page = document.scrollingElement || document.documentElement, at = page.scrollTop;
      const label = d => (d.querySelector("summary b") || d.querySelector("summary"))?.textContent.slice(0, 60);  // solo el título: lo que dice al lado cambia
      const open = $$("#contenido details[open]").map(label), slot = $("#contenido .plan:not([hidden]) .ex-d[open]")?.closest("[data-slot]")?.dataset.slot;
      showView({...viewData, body});
      $$("#contenido .gy-fold").forEach(d => { d.open = open.includes(label(d)); });
      if (slot) { const d = $(`#contenido .plan:not([hidden]) [data-slot="${slot}"] .ex-d`); if (d) d.open = true; }
      page.scrollTop = at;
      cachePut(`vista-${id}`, viewData);
    },
    wake() { if (currentId && this.id !== currentId && document.documentElement.dataset.tab === "gimnasio") this.open(currentId); },
  };
  window.PulsarMotor = {on: () => Motor.on(), warm: () => Motor.on() && Motor.warm, apply: job => Motor.apply(job)};
  new MutationObserver(() => Motor.wake()).observe(document.documentElement, {attributes: true, attributeFilter: ["data-tab"]});

  // ------------------------------------------------- entrenar en Pulsar (entreno.js)
  // Lo que se guarda solo: el entrenamiento que terminaste, el orden de la semana, los ejercicios que marcas. Null: ahora no se puede.
  window.PulsarPerfil = () => currentId || "";
  window.PulsarLote = true;
  window.PulsarHevy = () => Boolean(profileById(currentId)?.hevy?.conectado);
  window.PulsarTarea = async (accion, datos, label, perfil) => {
    if (task || !token || !home) return null;
    const result = await runTask(accion, {perfil: perfil || currentId, datos, label, callado: true});
    return result && {ok: result.estado === "listo", message: result.mensaje};
  };

  // ------------------------------------------------- avisos en el teléfono
  // Este dispositivo se suscribe al servicio de avisos de su sistema (el de Apple, en el iPhone) y le pasa la
  // dirección, cifrada, al servidor de Pulsar. El servidor la guarda en su almacén y en perfiles.json deja solo una
  // huella: con ella la página sabe si los avisos siguen activos aquí.
  let pushId = "";  // la huella de este dispositivo ("" si no está suscrito)

  const canPush = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  async function pushRegistration() {
    if (!canPush()) return null;
    return Promise.race([navigator.serviceWorker.ready, sleep(8000).then(() => null)]);
  }

  async function pushSubscription() {
    return (await (await pushRegistration())?.pushManager.getSubscription()) || null;
  }

  async function readPushId() {
    let subscription = null;
    try { subscription = await pushSubscription(); } catch (e) { /* sin avisos */ }
    if (!subscription) return (pushId = "");
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(subscription.endpoint)));
    return (pushId = Array.from(hash, b => b.toString(16).padStart(2, "0")).join("").slice(0, 16));
  }

  const myNotices = () => (pushId && (profileById(currentId)?.avisos || []).find(d => d.id === pushId)) || null;
  const remembered = () => { try { return JSON.parse(local.get(KEY_NOTICES) || "{}"); } catch (e) { return {}; } };

  // tu ciclo (graficos.js): el teléfono que recibe el aviso del día antes; sin avisos activos, se abre su ventana para activarlos
  window.PulsarEquipo = () => (myNotices() ? pushId : "");
  window.PulsarAvisos = () => openNotices();
  function rememberNotices(on) {
    const all = remembered();
    if (on) all[currentId] = true; else delete all[currentId];
    local.set(KEY_NOTICES, JSON.stringify(all));
  }

  function paintBell() {
    const bell = $("[data-action=notices]");
    if (!bell) return;
    const on = Boolean(myNotices());
    bell.classList.toggle("is-on", on);
    bell.setAttribute("aria-label", on ? "Avisos: activados en este dispositivo" : "Avisos: sin activar en este dispositivo");
  }

  // Después de traer los perfiles: ¿siguen activos los avisos que activaste aquí?
  async function checkNotices() {
    await readPushId();
    paintBell();
    if (!remembered()[currentId] || myNotices() || task) return;
    rememberNotices(false);
    toast("Los avisos dejaron de llegar a este dispositivo. Toca «Avisos» para activarlos de nuevo.", 9000);
  }

  function noticesProblem() {
    if (!canPush()) {
      return isIOS && !standalone
        ? "Los avisos llegan solo a la app del inicio. Abre Pulsar desde su ícono o, si no lo tienes, toca Compartir y «Agregar a inicio»."
        : isIOS ? "Tu iPhone necesita iOS 16.4 o más nuevo para recibir avisos." : "Este navegador no puede recibir avisos.";
    }
    if (Notification.permission === "denied") {
      return isIOS ? "Los avisos de Pulsar están bloqueados. Actívalos en Ajustes → Notificaciones → Pulsar y vuelve a abrir la app."
        : "Los avisos de Pulsar están bloqueados en este navegador. Actívalos en los permisos del sitio y recarga la página.";
    }
    if (!index?.avisos) return "Toca «Actualizar» una vez para terminar de preparar los avisos y vuelve aquí.";
    return "";
  }

  async function openNotices() {
    const dialog = $("#dlg-notices"), form = $("form[data-notices]");
    const paint = () => {
      const mine = myNotices(), problem = noticesProblem();
      $("[data-notices-who]", dialog).textContent = profileById(currentId)?.name || "";
      $("[data-notices-cannot]", dialog).textContent = problem;
      $("[data-notices-cannot]", dialog).hidden = !problem;
      $("[data-notices-can]", dialog).hidden = Boolean(problem);
      $("button[type=submit]", form).hidden = Boolean(problem);
      $("button[type=submit] .label", form).textContent = mine ? "Guardar" : "Activar avisos";
      $("[data-notices-off]", dialog).hidden = !mine;
      $$("input[type=checkbox]", form).forEach(box => { box.checked = mine ? mine.tipos.includes(box.name) : true; });
    };
    showError($(".form-error", form), "");
    paint();
    dialog.showModal();
    await readPushId();
    if (dialog.open) paint();
  }

  async function submitNotices(event) {
    event.preventDefault();
    const form = event.currentTarget, error = $(".form-error", form), submit = $("button[type=submit]", form);
    const tipos = $$("input[type=checkbox]", form).filter(box => box.checked).map(box => box.name);
    if (!tipos.length) return showError(error, "Elige al menos uno. Para no recibir ninguno, toca «Apagar».");
    showError(error, "");
    const first = !myNotices();
    busy(submit, true, first ? "Activando…" : "Guardando…");
    let equipo;
    try {
      // el permiso se pide primero: el iPhone solo deja pedirlo como respuesta directa a un toque
      if (await Notification.requestPermission() !== "granted") throw new Error("Sin tu permiso no se pueden mandar avisos.");
      const registration = await pushRegistration();
      if (!registration) throw new Error("Pulsar todavía se está guardando en este dispositivo. Cierra la app, ábrela y vuelve a intentar.");
      const key = Uint8Array.from(atob(index.avisos.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
      let subscription = await registration.pushManager.getSubscription();
      const used = subscription?.options?.applicationServerKey;
      if (used && b64uLong(new Uint8Array(used)) !== index.avisos) {  // de otro repositorio de Pulsar
        await subscription.unsubscribe();
        subscription = null;
      }
      subscription = subscription || await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key});
      equipo = subscription.toJSON();
      await readPushId();
    } catch (e) {
      busy(submit, false);
      return showError(error, /^(Sin tu permiso|Pulsar todavía)/.test(e.message || "") ? e.message
        : "Este dispositivo no dejó activar los avisos. Cierra Pulsar, ábrelo y vuelve a intentar.");
    }
    const result = await runTask("avisos", {perfil: currentId, datos: {equipo, tipos},
      label: first ? "Activando los avisos…" : "Guardando los avisos…"});
    busy(submit, false);
    noticesDone(result, true);
  }

  async function noticesOff(event) {
    const button = event.currentTarget;
    busy(button, true, "Apagando…");
    const result = await runTask("avisos", {perfil: currentId, datos: {quitar: pushId}, label: "Apagando los avisos…"});
    busy(button, false);
    noticesDone(result, false);
  }

  function noticesDone(result, on) {
    if (!result) return;
    if (result.estado !== "listo") return showError($("#dlg-notices .form-error"), result.mensaje || "No se pudo.");
    rememberNotices(on);
    paintBell();
    $("#dlg-notices").close();
    toast(result.mensaje || "Listo", 7000);
  }

  // Tocaste un aviso (sw.js lo dejó anotado): se traen los datos nuevos y se muestra justo eso.
  const SEE = {entreno: ".training-card", semana: ".week-card", cuerpo: ".odd", plan: ".rc-change", ciclo: ".cycle-group"};
  let seeing = false;
  async function seeNotice() {
    if (seeing) return;
    seeing = true;
    try { await showNotice(); } finally { seeing = false; }
  }

  async function showNotice() {
    let wanted = null;
    try {
      const cache = await caches.open(CACHE);
      wanted = await (await cache.match("./__pulsar/ver"))?.json();
      await cache.delete("./__pulsar/ver");
    } catch (e) { return; }
    if (!wanted || Date.now() - wanted.hora > 5 * 60 * 1000 || !index || !token) return;
    if (document.querySelector("dialog[open]") || editingPlan()) return;
    if (profileById(wanted.perfil) && wanted.perfil !== currentId) {
      history.replaceState(null, "", `#p=${encodeURIComponent(wanted.perfil)}`);
      currentId = wanted.perfil;
      shownVersion[currentId] = null;
    }
    if (!task) await refreshIndex();
    if (wanted.ver === "sesion") {
      if (profileById(currentId)?.message && !task) openLogin({relogin: true});
    } else if (SEE[wanted.ver]) charts?.goTo?.(SEE[wanted.ver]);
  }
  navigator.serviceWorker?.addEventListener("message", event => { if (event.data?.pulsar === "ver") seeNotice(); });

  // ----------------------------------------------------------------- inicio
  // El repositorio de este dispositivo. Los que se conectaron antes de que existiera esta opción usan el de
  // quien publicó la página (config.json).
  function savedHome() {
    try {
      const saved = JSON.parse(local.get(KEY_HOME) || "null");
      if (saved && saved.owner && saved.repo) return saved;
    } catch (e) { /* dato viejo o dañado */ }
    if (config.owner && config.repo) return {owner: config.owner, repo: config.repo, branch: "main"};
    return null;
  }

  async function start() {
    token = local.get(KEY_TOKEN) || "";
    if (!token) return showConnect();
    home = home || savedHome();
    if (!home) {
      try {
        const found = await findHome();
        if (found.installed) {
          home = {owner: found.owner, repo: found.repo, branch: found.branch};
          local.set(KEY_HOME, JSON.stringify(home));
        }
      } catch (e) {
        if (e.status === 401) return tokenProblem();
      }
      if (!home) return showConnect("", "conectar");
    }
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
    seeNotice();
    if (local.get(KEY_TASK) && !task) resumeTask();
  }

  window.addEventListener("hashchange", () => {
    const id = pickProfile();
    if (index && id && id !== currentId) openProfile(id).then(freshen);
  });

  // ------------------------------------------------------- versión nueva
  // El iPhone deja la app abierta por días y solo se refrescan los datos. Si mientras tanto se publicó otra
  // versión de Pulsar (config.json trae otra «build»), la página se recarga sola, salvo que estés en medio de
  // algo: con una ventana abierta o una tarea en curso, espera a la próxima vez que vuelvas a la app.
  const BUILD = document.querySelector('meta[name="pulsar-build"]')?.content || "";
  const KEY_RELOAD = "pulsar-recarga";

  function reloadFor(build) {
    if (!BUILD || !build || build === BUILD || navigator.onLine === false || task || editingPlan() || document.querySelector("dialog[open]")) return false;
    try {
      if (sessionStorage.getItem(KEY_RELOAD) === build) return false;  // ya se intentó: nunca recargar en bucle
      sessionStorage.setItem(KEY_RELOAD, build);
    } catch (e) { return false; }
    // otra dirección (?v=...), para que ni el iPhone ni GitHub entreguen la página vieja que tienen guardada
    location.replace(`${location.pathname}?v=${encodeURIComponent(build)}${location.hash}`);
    return true;
  }

  async function newVersion() {
    try {
      const live = await (await fetch(`config.json?t=${Date.now()}`, {cache: "no-store"})).json();
      return reloadFor(live.build);
    } catch (e) { return false; }  // sin conexión: sigue con esta versión
  }

  let lastCheck = Date.now(), lastBuildCheck = Date.now();
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible") return;
    if (Date.now() - lastBuildCheck > 60 * 1000) {
      lastBuildCheck = Date.now();
      if (await newVersion()) return;
    }
    if (!token || task || editingPlan()) return;
    seeNotice();
    if (down || Date.now() - lastCheck > 5 * 60 * 1000) { lastCheck = Date.now(); refreshIndex(); }
    else keepAll();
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
    // la copia de respaldo de la app en el teléfono (sw.js): si GitHub entrega archivos vacíos, se abre la última
    // versión completa en vez de una página en blanco
    navigator.serviceWorker?.register("sw.js").catch(() => {});
    if (standalone) navigator.storage?.persist?.().catch(() => {});  // que el teléfono no borre lo guardado cuando le falte espacio
    if (reloadFor(config.build)) return;  // esta página es una copia vieja: trae la nueva
    if (!window.crypto?.subtle || !window.DecompressionStream) {
      root.innerHTML = '<div class="welcome"><div class="welcome-card"><h1>Actualiza tu navegador</h1>' +
        '<p class="lead">Pulsar necesita iOS 16.4 o más nuevo (o un navegador actualizado).</p></div></div>';
      return;
    }
    start();
  })();
})();
