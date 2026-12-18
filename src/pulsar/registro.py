# Escrito por Matías Hernán
"""Los entrenamientos que haces en Pulsar, serie por serie, con o sin Hevy.

La página (web/entreno.js) lleva el entrenamiento completo en el teléfono, también sin internet, y lo manda al terminar. Aquí se revisa y
se guarda junto a los de Hevy, en las mismas tablas: desde ese momento cuenta igual para tus pesos, tus series y tu progreso.

Si tienes tu llave de Hevy, se puede mandar uno o todos los que falten, como entrenamientos ya hechos, por su API oficial. Al volver de Hevy,
su copia reemplaza a la de aquí: nunca queda dos veces. El original se guarda aparte (tabla ``pulsar_workouts``), con tus notas.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import catalogo, db, gym, hevy

SOURCE = "pulsar"
BAD = "No se entendió el entrenamiento. No se perdió: sigue guardado en este teléfono."
TYPES = ("normal", "warmup", "dropset", "failure")
RPES = (6.0, 7.0, 7.5, 8.0, 8.5, 9.0, 9.5, 10.0)  # los que acepta Hevy
MAX_EXERCISES, MAX_SETS, MAX_HOURS, MAX_TEXT = 60, 60, 12, 1000
WORKOUT_ID = re.compile(r"^pulsar-[a-z0-9-]{6,40}$")


@dataclass(frozen=True)
class Saved:
    workout_id: str
    title: str
    sets: int
    new: bool

    @property
    def message(self) -> str:
        return f"{'Guardado' if self.new else 'Actualizado'}: «{self.title}», {self.sets} serie{'s' if self.sets != 1 else ''}."


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    return "\n".join(" ".join(line.split()) for line in str(value or "").splitlines()).strip()[:limit]


def _number(value: Any, top: float) -> float | None:
    """Un número que tenga sentido; vacío es «no lo anoté»."""
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not 0 <= value <= top:
        raise ValueError(BAD)
    return float(value)


def _when(value: Any) -> datetime:
    try:
        found = datetime.fromisoformat(str(value))
    except ValueError:
        raise ValueError(BAD) from None
    return found.replace(tzinfo=None, microsecond=0)


def _clean(data: Any) -> dict[str, Any]:
    """El entrenamiento que mandó la página, revisado. Las series sin nada anotado se dejan fuera."""
    if not isinstance(data, Mapping) or not WORKOUT_ID.match(str(data.get("id") or "")) or not isinstance(data.get("ejercicios"), list):
        raise ValueError(BAD)
    start, end = _when(data.get("inicio")), _when(data.get("fin"))
    if not start <= end <= start + timedelta(hours=MAX_HOURS) or start > datetime.now() + timedelta(days=1, hours=1):
        raise ValueError("Revisa la hora de inicio y la duración del entrenamiento.")
    exercises = []
    for x in data["ejercicios"][:MAX_EXERCISES]:
        if not isinstance(x, Mapping) or not isinstance(x.get("series"), list) or not _text(x.get("n"), 120):
            raise ValueError(BAD)
        sets = []
        for s in x["series"][:MAX_SETS]:
            if not isinstance(s, Mapping) or s.get("t") not in TYPES:
                raise ValueError(BAD)
            item = {"t": s["t"], "kg": _number(s.get("kg"), 2000), "r": _number(s.get("r"), 1000), "s": _number(s.get("s"), 12 * 3600),
                    "m": _number(s.get("m"), 500_000), "rpe": _number(s.get("rpe"), 10)}
            if item["rpe"] is not None and item["rpe"] not in RPES:
                raise ValueError(BAD)
            if item["r"] or item["s"] or item["m"]:
                sets.append(item)
        if sets:
            pair = x.get("ss")
            exercises.append({"n": _text(x["n"], 120), "t": _text(x.get("t"), 80), "k": _text(x.get("k"), 30), "m": _text(x.get("m"), 30),
                              "e": _text(x.get("e"), 30), "nota": _text(x.get("nota")), "ss": pair if isinstance(pair, int) and 0 <= pair < 100 else None,
                              "series": sets})
    if not exercises:
        raise ValueError("Marca al menos una serie para guardar el entrenamiento.")
    utc = hevy._utc(data.get("utc"))
    return {"id": str(data["id"]), "titulo": _text(data.get("titulo"), 100) or "Entrenamiento", "inicio": start.isoformat(), "fin": end.isoformat(),
            "utc": utc.isoformat() if utc else None, "nota": _text(data.get("nota")), "ejercicios": exercises}


def _muscles() -> frozenset[str]:
    return frozenset(m for _, _, found in gym.GROUPS for m in found) | {"cardio"}


def _create(conn: Any, x: dict[str, Any]) -> str:
    """El identificador del ejercicio. Uno que creaste tú queda guardado para la próxima."""
    if x["t"] and (x["t"] in catalogo.by_id() or conn.execute("SELECT 1 FROM hevy_templates WHERE template_id = ?", (x["t"],)).fetchone()):
        return x["t"]
    key = gym.plain(x["n"])
    for r in conn.execute("SELECT template_id, title FROM hevy_templates"):
        if gym.plain(r["title"] or "") == key:
            return r["template_id"]
    own = catalogo.slug(x["n"])
    if own in catalogo.by_id():
        return own
    db.upsert(conn, "hevy_templates", {
        "template_id": own, "title": x["n"], "kind": x["k"] if x["k"] in catalogo.KINDS else "weight_reps",
        "muscle": x["m"] if x["m"] in _muscles() else gym.guess_muscle(x["n"]), "secondary": "[]",
        "equipment": x["e"] if x["e"] in ("barbell", "dumbbell", "machine", "kettlebell", "plate", "resistance_band", "none") else "other",
        "is_custom": 1}, "template_id")
    return own


def _write(conn: Any, data: Mapping[str, Any]) -> int:
    rows = [hevy.SetRow(e, i, x["n"], x["t"] or None, s["t"], s["kg"], s["r"], s["m"], s["s"], s["rpe"])
            for e, x in enumerate(data["ejercicios"]) for i, s in enumerate(x["series"])]
    utc = hevy._utc(data["utc"])
    return hevy._write(conn, workout_id=data["id"], title=data["titulo"], start=_when(data["inicio"]), end=_when(data["fin"]),
                       start_utc=hevy._iso(utc.astimezone(timezone.utc)) if utc else None, source=SOURCE, updated_at=None, sets=rows)


def save(conn: Any, value: Any) -> Saved:
    """Guarda un entrenamiento hecho en Pulsar. Mandarlo dos veces no lo duplica. ValueError (con un mensaje para mostrar) si no se entiende."""
    data = _clean(value)
    before = conn.execute("SELECT hevy_at FROM pulsar_workouts WHERE workout_id = ?", (data["id"],)).fetchone()
    with conn:
        for x in data["ejercicios"]:
            x["t"] = _create(conn, x)
        db.upsert(conn, "pulsar_workouts", {"workout_id": data["id"], "data": json.dumps(data, ensure_ascii=False), "saved_at": db.now_iso(),
                                            "hevy_at": before["hevy_at"] if before else None}, "workout_id")
        if not (before and before["hevy_at"]):  # si ya está en Hevy, manda la copia de allá
            _write(conn, data)
    return Saved(data["id"], data["titulo"], sum(len(x["series"]) for x in data["ejercicios"]), before is None)


def delete(conn: Any, workout_id: str) -> str:
    """Borra un entrenamiento hecho en Pulsar. Si ya lo mandaste a Hevy, allá sigue: se borra en Hevy."""
    with conn:
        found = conn.execute("DELETE FROM pulsar_workouts WHERE workout_id = ?", (workout_id,)).rowcount
        conn.execute("DELETE FROM hevy_workouts WHERE workout_id = ? AND source = ?", (workout_id, SOURCE))
    if not found:
        raise ValueError("Ese entrenamiento ya no está.")
    return "Entrenamiento borrado."


def restore(conn: Any) -> int:
    """Vuelve a poner los que hiciste en Pulsar y ya no están: al borrar lo de Hevy se va también su copia."""
    count = 0
    for r in conn.execute("SELECT data FROM pulsar_workouts").fetchall():
        data = json.loads(r["data"])
        near = hevy._near(_when(data["inicio"]))
        if conn.execute("SELECT 1 FROM hevy_workouts WHERE start_local BETWEEN ? AND ? LIMIT 1", near).fetchone() is None:
            _write(conn, data)
            count += 1
    conn.execute("UPDATE pulsar_workouts SET hevy_at = NULL WHERE workout_id IN (SELECT workout_id FROM hevy_workouts WHERE source = ?)", (SOURCE,))
    conn.commit()
    return count


@dataclass(frozen=True)
class Mine:
    """Un entrenamiento hecho en Pulsar, para la lista."""

    workout_id: str
    title: str
    start: datetime
    sets: int
    sent: bool
    ready: bool  # tiene algún ejercicio que Hevy conoce


def mine(conn: Any) -> list[Mine]:
    """Los que hiciste en Pulsar, del más nuevo al más antiguo."""
    out = []
    for r in conn.execute("SELECT workout_id, data, hevy_at FROM pulsar_workouts"):
        try:
            data = json.loads(r["data"])
            out.append(Mine(r["workout_id"], data["titulo"], _when(data["inicio"]), sum(len(x["series"]) for x in data["ejercicios"]), bool(r["hevy_at"]),
                            any(_known(x["t"]) for x in data["ejercicios"])))
        except (ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda x: x.start, reverse=True)


def _known(template: str) -> bool:
    return bool(template) and not template.startswith(catalogo.OWN)


def _for_hevy(data: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """El entrenamiento como lo pide Hevy, y los ejercicios que allá no existen."""
    start = hevy._utc(data["utc"]) or _when(data["inicio"]).astimezone(timezone.utc)
    end = start + (_when(data["fin"]) - _when(data["inicio"]))
    missing = [x["n"] for x in data["ejercicios"] if not _known(x["t"])]
    exercises = [{"exercise_template_id": x["t"], "superset_id": x["ss"], "pinned_notes": [{"content": x["nota"]}] if x["nota"] else [], "sets": [{
        "type": s["t"], "weight_kg": s["kg"], "reps": int(s["r"]) if s["r"] else None, "distance_meters": round(s["m"]) if s["m"] else None,
        "duration_seconds": round(s["s"]) if s["s"] else None, "custom_metric": None, "rpe": s["rpe"]} for s in x["series"]]}
        for x in data["ejercicios"] if _known(x["t"])]
    note = "\n".join(t for t in (data["nota"], "Hecho en Pulsar.", f"No está en Hevy: {', '.join(missing)}." if missing else "") if t)
    return {"title": data["titulo"], "description": note, "start_time": hevy._utc_text(start), "end_time": hevy._utc_text(end), "is_private": True,  # no aparece en el muro de quienes te siguen
            "exercises": exercises}, missing


def send(conn: Any, api: hevy.HevyApi, ids: Iterable[str] | None = None) -> str:
    """Manda a Hevy los entrenamientos que elegiste (o todos los que faltan) y devuelve qué decir. Se anota uno por uno: si se corta a la
    mitad, los que ya llegaron no se repiten. HevyError si no se pudo mandar ninguno."""
    wanted = None if ids is None else {str(x) for x in ids}
    rows = [r for r in conn.execute("SELECT workout_id, data, hevy_at FROM pulsar_workouts ORDER BY saved_at").fetchall()
            if not r["hevy_at"] and (wanted is None or r["workout_id"] in wanted)]
    if not rows:
        return "No queda ninguno por mandar a Hevy."
    done, skipped, lost, problem = [], 0, [], None
    for r in rows:
        body, missing = _for_hevy(json.loads(r["data"]))
        if not body["exercises"]:
            skipped += 1
            continue
        try:
            api.create_workout(body)
        except hevy.HevyError as exc:
            problem = exc
            break
        with conn:
            conn.execute("UPDATE pulsar_workouts SET hevy_at = ? WHERE workout_id = ?", (db.now_iso(), r["workout_id"]))
        done.append(body["title"])
        lost += missing
    if problem and not done:
        raise problem
    if not done:
        raise hevy.HevyError("Hevy no tiene esos ejercicios: son de la lista de Pulsar o los creaste aquí.")
    text = f"«{done[0]}» ya está en Hevy, en privado." if len(done) == 1 else f"{len(done)} entrenamientos ya están en Hevy, en privado."
    if lost:
        text += f" Sin {', '.join(dict.fromkeys(lost))}: Hevy no los tiene."
    if problem:
        text += f" Faltaron {len(rows) - len(done) - skipped}: {problem}"
    return text


def act(conn: Any, token_dir: Path, data: Mapping[str, Any], *, transport: hevy.Transport = hevy.urllib_transport,
        sleep: Callable[[float], None] = time.sleep) -> str:
    """Lo que pide la página: {"guardar": {...}, "hevy": true} · {"enviar": [ids] | "todos"} · {"borrar": id}. Devuelve qué decir.
    ValueError o HevyError, con un mensaje para mostrar, si no se puede."""
    key = hevy.read_key(token_dir)

    def api() -> hevy.HevyApi:
        if key is None:
            raise hevy.HevyError("Para mandar entrenamientos hace falta tu llave de Hevy Pro (botón «Hevy»).")
        return hevy.HevyApi(key, transport=transport, sleep=sleep)

    if "guardar" in data:
        found = save(conn, data["guardar"])
        if not data.get("hevy"):
            return found.message
        try:
            return f"{found.message} {send(conn, api(), [found.workout_id])}"
        except hevy.HevyError as exc:  # guardado está: solo faltó Hevy, y se puede mandar después
            return f"{found.message} A Hevy no llegó: {exc}"
    if "enviar" in data:
        ids = data["enviar"]
        if ids != "todos" and not (isinstance(ids, Sequence) and not isinstance(ids, str)):
            raise ValueError(BAD)
        return send(conn, api(), None if ids == "todos" else ids)
    if "borrar" in data:
        return delete(conn, str(data["borrar"]))
    raise ValueError(BAD)
