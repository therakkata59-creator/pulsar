# Escrito por Matías Hernán
"""El gimnasio de Pulsar, calculado en el teléfono.

La página trae este mismo código y lo corre dentro del navegador (web/nube/motor.js). Así, cambiar un ejercicio, un veto, un músculo o el
orden, y guardar un entrenamiento, se ve al momento y sin internet. El servidor aplica después los mismos cambios, con las mismas reglas, y
queda como copia: lo que manda al final es siempre lo del servidor.

``guardar`` corre en el servidor y arma lo que el teléfono necesita: lo ya analizado y las tablas del gimnasio. Nunca lleva tu llave de Hevy ni
tu sesión de Garmin. ``abrir`` y ``aplicar`` corren en el teléfono. Si el código de uno y otro no es el mismo, no se abre: la página sigue
funcionando como antes, con el servidor.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import pickle
import sqlite3
import sys
from collections.abc import Mapping
from dataclasses import is_dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import analysis, ciclo, dashboard, db, gym, iguales, molestia, pesos, piloto, plan_semanal, registro, rendir
from .analysis import Analysis

TABLES = ("hevy_workouts", "hevy_sets", "hevy_templates", "hevy_images", "pulsar_workouts")
META = (analysis.PROGRAM_KEY, analysis.SAME_KEY, analysis.PLAN_KEY, analysis.PILOT_KEY, analysis.TRIAL_KEY, analysis.FOCUS_KEY, pesos.KEY, molestia.KEY)
ACTIONS = ("programa", "iguales", "plan-semana", "entreno")  # lo que se puede hacer sin servidor
START, END = "<!--gimnasio-->", "<!--/gimnasio-->"  # dónde va esa pestaña en la página (dashboard.render_parts)
# lo único que se reconstruye al abrir el paquete, además de las fichas (dataclass) de Pulsar
SAFE = {"datetime": ("date", "datetime", "time", "timedelta", "timezone"), "collections": ("Counter", "OrderedDict", "defaultdict"),
        "builtins": ("dict", "float", "frozenset", "int", "list", "set", "str", "tuple")}


@lru_cache(maxsize=1)
def version() -> str:
    """La huella de este código: el teléfono y el servidor tienen que ser iguales para entenderse."""
    parts = [f"{p.name}\n".encode() + p.read_bytes() for p in sorted(Path(__file__).parent.glob("*.py"))]
    return hashlib.sha256(b"\0".join(parts)).hexdigest()[:16]


def act(conn: sqlite3.Connection, action: str, data: Mapping[str, Any]) -> str:
    """Aplica un cambio y devuelve qué decir. ValueError, con un mensaje para mostrar, si no se puede. Lo mismo aquí y en el servidor."""
    if action == "programa":
        return piloto.choose(conn, data.get("programa"))
    if action == "iguales":
        return iguales.act(conn, data)
    if action == "plan-semana":
        return plan_semanal.message(plan_semanal.save(conn, data.get("dias")))
    if action == "entreno" and "guardar" in data:
        return registro.save(conn, data["guardar"]).message
    if action == "entreno" and "borrar" in data:
        return registro.delete(conn, str(data["borrar"]))
    raise ValueError("Eso necesita internet.")


def guardar(conn: sqlite3.Connection, a: Analysis) -> bytes:
    """Lo que el teléfono necesita para calcular el gimnasio de este perfil."""
    small = sqlite3.connect(":memory:")
    small.executescript(db.SCHEMA)
    for table in TABLES:
        rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        if rows:
            names = rows[0].keys()
            small.executemany(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})", [tuple(r) for r in rows])
    small.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", [(k, v) for k in META if (v := db.get_meta(conn, k))])
    small.commit()
    light = replace(a, tracks={}, offers=[], race_plan=None, forecast=None, cycle_more=ciclo.More(), activities=[replace(x, splits=(), film=(), halts=()) for x in a.activities])
    cards = {"c-sets": next((dashboard._chart_card(c) for c in dashboard.charts.charts(a) if c.id == "c-sets"), "")}
    packed = pickle.dumps({"base": small.serialize(), "analisis": light, "tarjetas": cards}, protocol=5)
    small.close()
    return version().encode() + b"\n" + gzip.compress(packed, 6, mtime=0)


class _Paquete(pickle.Unpickler):
    """Un pickle alterado puede pedir cualquier función y ejecutarla. Este solo entrega datos: quien cambiara el archivo en tu repositorio
    no consigue correr nada en tu teléfono."""

    def find_class(self, module: str, name: str) -> Any:
        if name in SAFE.get(module, ()):
            return super().find_class(module, name)
        # con un punto, pickle buscaría dentro de lo que el módulo importa (os, gzip...)
        if module.startswith("pulsar.") and module in sys.modules and "." not in name:
            found = getattr(sys.modules[module], name, None)
            if isinstance(found, type) and found.__module__ == module and is_dataclass(found):
                return found
        raise pickle.UnpicklingError(f"El paquete pide algo que no es de Pulsar: {module}.{name}")


class Movil:
    """El gimnasio abierto en el teléfono."""

    def __init__(self, packed: bytes, path: Path) -> None:
        stamp, _, rest = packed.partition(b"\n")
        if stamp.decode() != version():
            raise RuntimeError("version")
        saved = _Paquete(io.BytesIO(gzip.decompress(rest))).load()
        for old in (path, *(path.with_name(path.name + x) for x in ("-journal", "-wal", "-shm"))):
            old.unlink(missing_ok=True)
        path.write_bytes(saved["base"])
        self.conn = db.connect(path)
        self.a: Analysis = saved["analisis"]
        self.cards: dict[str, str] = saved["tarjetas"]

    def apply(self, action: str, data: Mapping[str, Any]) -> str:
        said = act(self.conn, action, data)
        changes: dict[str, Any] = {"program": analysis.saved_program(self.conn), "pilot": analysis.saved_json(self.conn, analysis.PILOT_KEY),
                                   "trial": analysis.saved_json(self.conn, analysis.TRIAL_KEY),
                                   "focus": analysis.saved_json(self.conn, analysis.FOCUS_KEY), "ache": molestia.saved(self.conn)}
        if changes["ache"] != self.a.ache:
            changes["gym"] = self._workouts(self.a.loads)
        if action == "iguales":
            changes["same_gear"] = analysis.same_answers(self.conn)
            if "pesos" in data:
                loads = pesos.read(self.conn)
                changes |= {"loads": loads, "gym": self._workouts(loads)}
        elif action == "plan-semana":
            changes["week_plan"] = analysis._week_plan(self.conn)
        elif action == "entreno":
            changes |= {"gym": self._workouts(self.a.loads), "own_workouts": tuple(registro.mine(self.conn)), "exercise_list": analysis.exercise_rows(self.conn),
                        "same_gear": analysis.same_answers(self.conn)}
        self.a = replace(self.a, **changes)
        return said

    def _workouts(self, loads: pesos.Loads) -> tuple[gym.GymWorkout, ...]:
        return rendir.fair(molestia.mark(pesos.normal(gym.load_workouts(self.conn), loads), molestia.saved(self.conn)), self.a.study)

    def html(self) -> str:
        return dashboard.gym_part(self.a, self.cards, in_app=True).html
