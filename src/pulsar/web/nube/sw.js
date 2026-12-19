// Escrito por Matías Hernán
// La copia de respaldo de la app dentro del teléfono. GitHub a veces entrega archivos vacíos justo después de
// publicar y la app quedaba en blanco: aquí se guarda la última versión que llegó completa, y una nueva solo la
// reemplaza cuando todos sus archivos llegaron bien. También deja abrir la app sin internet.
// Solo mira los archivos de la propia página: nunca toca api.github.com ni guarda tus datos.
// Y es quien muestra los avisos (avisos.py los manda cifrados; solo este teléfono puede leerlos).
"use strict";

const CACHE = "pulsar-app-1";
const PAGE = new URL("./", self.location.href).href;
const CONFIG = new URL("config.json", PAGE).href;
const PAGE_WAIT = 4000;     // cuánto espera la página nueva antes de abrir la guardada
const UPDATE_WAIT = 12000;  // y cuánto espera los archivos de una versión nueva

const late = ms => new Promise((_, no) => setTimeout(() => no(new Error("tarde")), ms));
const within = (promise, ms) => Promise.race([promise, late(ms)]);
const later = (event, promise) => { try { event.waitUntil(promise.catch(() => {})); } catch (e) { /* ya terminó */ } };
const html = text => new Response(text, {headers: {"Content-Type": "text/html; charset=utf-8"}});
const json = text => new Response(text, {headers: {"Content-Type": "application/json; charset=utf-8"}});
const whole = text => text.includes('name="pulsar-build"') && text.includes("</html>");
const assetsOf = text => [...text.matchAll(/(?:src|href)="([^"]+\?v=[0-9a-f]+)"/g)].map(m => new URL(m[1], PAGE).href);

async function sha256(buffer) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", buffer));
  return Array.from(hash, b => b.toString(16).padStart(2, "0")).join("");
}

// La página, completa. Si llega vacía, se vuelve a pedir saltándose las copias guardadas por el camino.
async function freshPage() {
  for (const [url, cache] of [[PAGE, "no-cache"], [`${PAGE}?t=${Date.now()}`, "reload"]]) {
    const answer = await fetch(url, {cache});
    const text = answer.ok ? await answer.text() : "";
    if (whole(text)) return text;
  }
  throw new Error("la página llegó incompleta");
}

// Un archivo de la página. Su dirección lleva su huella (?v=...): si lo que llega no calza, está incompleto.
async function freshAsset(url) {
  const want = new URL(url).searchParams.get("v");
  for (const [where, cache] of [[url, "default"], [url, "reload"], [`${url}&t=${Date.now()}`, "reload"]]) {
    const answer = await fetch(where, {cache});
    if (!answer.ok) continue;
    const body = await answer.arrayBuffer();
    if ((await sha256(body)).startsWith(want)) {
      return new Response(body, {headers: {"Content-Type": answer.headers.get("Content-Type") || ""}});
    }
  }
  throw new Error(`incompleto: ${url}`);
}

async function freshConfig() {
  let problem;
  for (const [url, cache] of [[CONFIG, "no-cache"], [`${CONFIG}?t=${Date.now()}`, "reload"]]) {
    try {
      const text = await (await fetch(url, {cache})).text();
      JSON.parse(text);
      return text;
    } catch (e) { problem = e; }
  }
  throw problem;
}

// Guarda una versión entera: primero todos sus archivos y, al final, la página que los usa.
async function keep(cache, text) {
  const assets = assetsOf(text);
  await Promise.all(assets.map(async url => {
    if (!await cache.match(url)) await cache.put(url, await freshAsset(url));
  }));
  try { await cache.put(CONFIG, json(await freshConfig())); } catch (e) { /* se guarda cuando la pida la app */ }
  await cache.put(PAGE, html(text));
  for (const {url} of await cache.keys()) {
    if (new URL(url).searchParams.has("v") && !assets.includes(url)) await cache.delete(url);
  }
}

async function page(event) {
  const cache = await caches.open(CACHE);
  const saved = await (await cache.match(PAGE))?.text();
  let text;
  try {
    text = await (saved ? within(freshPage(), PAGE_WAIT) : freshPage());
  } catch (e) {
    return saved ? html(saved) : fetch(event.request);
  }
  if (text === saved) return html(text);
  const kept = keep(cache, text);
  later(event, kept);  // si tarda, queda lista para la próxima vez
  if (!saved) return html(text);
  try {
    await within(kept, UPDATE_WAIT);
    return html(text);
  } catch (e) {
    return html(saved);  // la versión nueva no llegó completa: sigue la de antes
  }
}

async function asset(event) {
  const cache = await caches.open(CACHE);
  return await cache.match(event.request.url) || freshAsset(event.request.url);
}

// Los dibujos de los ejercicios y el motor del gimnasio: una vez bajados quedan guardados, para usarlos sin internet.
async function figure(event) {
  const cache = await caches.open(CACHE);
  const kept = await cache.match(event.request.url);
  if (kept) return kept;
  const answer = await fetch(event.request);
  if (!answer.ok) return answer;
  const body = await answer.arrayBuffer(), copy = () => new Response(body, {headers: {"Content-Type": answer.headers.get("Content-Type") || ""}});
  if (body.byteLength > 200) later(event, cache.put(event.request.url, copy()));  // GitHub a veces entrega archivos vacíos
  return copy();
}

async function settings(event) {
  const cache = await caches.open(CACHE);
  try {
    const text = await within(freshConfig(), PAGE_WAIT);
    later(event, cache.put(CONFIG, json(text)));
    return json(text);
  } catch (e) {
    return await cache.match(CONFIG) || fetch(event.request);
  }
}

self.addEventListener("install", event => {
  self.skipWaiting();
  event.waitUntil((async () => {
    try { await keep(await caches.open(CACHE), await freshPage()); } catch (e) { /* se guarda al abrirla */ }
  })());
});

self.addEventListener("activate", event => event.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name.startsWith("pulsar-app-") && name !== CACHE) await caches.delete(name);
  }
  await self.clients.claim();
})()));

// ------------------------------------------------------------------ avisos
const SEE = new URL("__pulsar/ver", PAGE).href;  // qué aviso tocaste: lo lee la página (nube.js)

self.addEventListener("push", event => {
  let note = {};
  try { note = event.data ? event.data.json() : {}; } catch (e) { /* se muestra igual: el iPhone lo exige */ }
  const tag = `pulsar-${note.tipo || "aviso"}-${note.perfil || ""}`;
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({type: "window", includeUncontrolled: true}).catch(() => []);
    // con Pulsar a la vista, los datos nuevos aparecen solos en la pantalla: el aviso no suena y se quita
    const looking = note.tipo === "entreno" && pages.some(c => c.visibilityState === "visible");
    await self.registration.showNotification(note.titulo || "Pulsar", {
      body: note.texto || "Hay algo nuevo en Pulsar.", icon: "icono-192.png", lang: "es", tag, silent: looking,
      data: {perfil: note.perfil || "", ver: note.ver || ""},
    });
    if (!looking) return;
    await new Promise(done => setTimeout(done, 4000));
    for (const shown of await self.registration.getNotifications({tag})) shown.close();
  })());
});

// Al tocar un aviso se abre Pulsar justo en lo que avisa. Queda anotado en el teléfono porque, si la app estaba
// dormida, el mensaje puede perderse: la página lo busca al abrirse o al volver a verse.
self.addEventListener("notificationclick", event => {
  event.notification.close();
  event.waitUntil((async () => {
    try {
      await (await caches.open("pulsar-datos-v1")).put(SEE, json(JSON.stringify({...event.notification.data, hora: Date.now()})));
    } catch (e) { /* se abre igual, en el resumen */ }
    const pages = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    const open = pages.find(c => c.url.startsWith(PAGE));
    if (!open) return self.clients.openWindow(PAGE);
    open.postMessage({pulsar: "ver"});
    return open.focus();
  })());
});

self.addEventListener("fetch", event => {
  const {request} = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || !url.href.startsWith(PAGE)) return;
  const plain = () => fetch(request);  // ante cualquier problema, como si esto no existiera
  const where = url.origin + url.pathname;
  if (request.mode === "navigate") {
    if (where === PAGE || where === `${PAGE}index.html`) event.respondWith(page(event).catch(plain));
  } else if (where === CONFIG) event.respondWith(settings(event).catch(plain));
  else if (where.startsWith(`${PAGE}figuras/`) || where.startsWith(`${PAGE}motor/`)) event.respondWith(figure(event).catch(plain));
  else if (url.searchParams.has("v")) event.respondWith(asset(event).catch(plain));
});
