// Escrito por Matías Hernán
// El motor de Pulsar dentro del navegador, en su propio hilo para que la pantalla no se congele.
const V = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const PY = `
import sys, json, time
sys.path.insert(0, "/motor")
from dataclasses import replace
from pulsar import analysis, db, programa, rutinas
from pathlib import Path
conn = db.connect(Path("/demo.db"))
a = None
def ver():
    ready = rutinas.readiness(a)
    every, found = programa.programs(a), programa.suggestions(a, ready)
    return [{"lugar": x.place, "n": x.name, "ex": [{"hueco": s.key, "n": e.exercise, "plan": e.plan, "k": s.chosen.key, "op": [[o.key, o.name] for o in s.options]}
             for s, e in zip(x.slots, x.plan.exercises)]} for x in found if x.place == every[0].place]
def todo():
    global a
    t = time.perf_counter(); a = analysis.analyze(conn); m = time.perf_counter(); v = ver()
    return json.dumps({"v": v, "leer": m - t, "rutinas": time.perf_counter() - m})
def cambiar(orden):
    global a
    t = time.perf_counter(); programa.save(conn, json.loads(orden)); m = time.perf_counter()
    a = replace(a, program=analysis.saved_program(conn)); v = ver()
    return json.dumps({"v": v, "guardar": m - t, "rutinas": time.perf_counter() - m})
`;
let py = null;
self.onmessage = async ({data}) => {
  try {
    const t0 = performance.now(), lap = () => Math.round(performance.now() - t0);
    if (data.accion === "partir") {
      const {loadPyodide} = await import(V + "pyodide.mjs");
      py = await loadPyodide({indexURL: V});
      const motor = lap();
      self.postMessage({paso: "Motor listo. Cargando Pulsar…"});
      await py.loadPackage("sqlite3").catch(() => {});  // en las versiones nuevas ya viene incluido
      const [code, base] = await Promise.all(["motor.zip", "demo.db"].map(async f => new Uint8Array(await (await fetch(f)).arrayBuffer())));
      py.unpackArchive(code, "zip", {extractDir: "/motor"});
      py.FS.writeFile("/demo.db", base);
      py.runPython(PY);
      const pulsar = lap(), r = JSON.parse(py.globals.get("todo")());
      self.postMessage({listo: r.v, tiempos: {"Encender el motor": motor, "Cargar Pulsar": pulsar - motor, "Leer tu historial": Math.round(r.leer * 1000), "Calcular tus rutinas": Math.round(r.rutinas * 1000), total: lap()}});
    } else {
      const r = JSON.parse(py.globals.get("cambiar")(JSON.stringify(data.orden)));
      self.postMessage({cambio: r.v, guardar: Math.round(r.guardar * 1000), rutinas: Math.round(r.rutinas * 1000), total: lap(), inicio: data.inicio});
    }
  } catch (e) { self.postMessage({error: String(e.message || e).slice(-700)}); }
};
