// Escrito por Matías Hernán
// El gimnasio de Pulsar, calculado en este teléfono: corre el mismo código del servidor (movil.py) dentro del navegador, en su propio hilo
// para que la pantalla nunca se congele. El intérprete es Pyodide (https://pyodide.org, licencia MPL 2.0), servido desde la propia página.
"use strict";

let ready = null, open = null, apply = null;

async function start({motor, codigo}) {
  const base = new URL(motor, self.location.href).href;
  const {loadPyodide} = await import(`${base}pyodide.mjs`);
  const py = await loadPyodide({indexURL: base});
  const code = new Uint8Array(await (await fetch(new URL(codigo, self.location.href))).arrayBuffer());
  py.unpackArchive(code, "zip", {extractDir: "/motor"});
  py.runPython(`
import sys, json
sys.path.insert(0, "/motor")
from pathlib import Path
from pulsar import movil
abierto = None
def _paso(x):
    try:
        return {"ok": True, "mensaje": abierto.apply(x["accion"], x["datos"])}
    except ValueError as e:
        return {"ok": False, "mensaje": str(e)}
def abrir(paquete, pasos):
    global abierto
    abierto = None
    abierto = movil.Movil(paquete.to_bytes(), Path("/gimnasio.db"))
    hechos = [_paso(x) for x in json.loads(pasos)]
    return json.dumps({"ok": True, "pasos": hechos, "html": abierto.html() if hechos else None})
def aplicar(paso):
    hecho = _paso(json.loads(paso))
    return json.dumps({**hecho, "html": abierto.html() if hecho["ok"] else None})
`);
  open = py.globals.get("abrir");
  apply = py.globals.get("aplicar");
}

let line = Promise.resolve();  // de a uno, en el orden en que llegan
self.onmessage = ({data}) => {
  line = line.then(async () => {
    let answer;
    try {
      ready ||= start(data);
      await ready;
      answer = data.accion === "abrir" ? open(new Uint8Array(data.paquete), JSON.stringify(data.pasos)) : apply(JSON.stringify(data.paso));
      answer = JSON.parse(answer);
    } catch (e) { answer = {roto: String(e?.message || e).slice(-400)}; }
    self.postMessage({id: data.id, ...answer});
  });
};
