# Escrito por Matías Hernán
"""«Mandar a Hevy»: tu próxima sesión como una rutina lista en tu app de Hevy.

Solo corre cuando lo pides. La rutina va en una carpeta aparte, «Pulsar», con el mismo nombre que la tuya: así
los entrenamientos que hagas con ella quedan en la misma historia y Pulsar sigue tu progreso sin cortes. La
próxima vez se reemplaza esa misma rutina, en vez de juntar copias. Las rutinas que hiciste tú nunca se tocan;
si está la original, se copian de ella los descansos (si no tiene, va el que conviene), las superseries y tus notas. Las notas que escribas en la de
la carpeta «Pulsar» también se conservan.

Cada ejercicio lleva el peso y las repeticiones que recomienda progresion.py, y una nota con lo que conviene tener a
la vista al entrenar: la meta, por qué, el esfuerzo y lo que hiciste la última vez. Los calentamientos y lo que Pulsar
no recomienda (el cardio) van como la última vez. Necesita la llave de Hevy (Hevy Pro): con el archivo
importado no se sabe a qué ejercicio de Hevy corresponde cada nombre.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from . import analysis, gym, hevy, insights, progresion, senales
from .analysis import Analysis
from .formats import fmt_date, fmt_short

FOLDER = "Pulsar"
SIGN = "Pulsar"  # así parten sus notas: en el próximo envío se cambian esas y se conservan las tuyas
NO_KEY = "Para mandarla hace falta tu llave de Hevy (botón «Hevy»). Con el archivo importado no se puede."
GONE = "Esa rutina ya no está entre tus próximas sesiones. Recarga la página y vuelve a elegirla."
NOTHING = "Hevy no reconoce los ejercicios de esta rutina. Actualiza Pulsar y vuelve a intentar."


def readiness(a: Analysis) -> progresion.Readiness | None:
    """Cómo amaneciste, si el dato es de hoy o de ayer."""
    rec = insights.recovery(a)
    fresh = rec is not None and (a.today.date - rec.day).days <= 1
    if senales.alert(a) is not None:
        return progresion.readiness("baja", ("varias señales de tu cuerpo cambiaron a la vez",), a.today.fatigue)
    return progresion.readiness(rec.level if rec and fresh else None, rec.flags if rec and fresh else (),
                                a.today.fatigue)


def templates(workouts: Sequence[gym.GymWorkout]) -> dict[str, str]:
    """Ejercicio -> su identificador en Hevy, el de la última vez que lo hiciste."""
    return {gym.plain(s.exercise) or s.exercise: s.template_id
            for w in sorted(workouts, key=lambda w: w.start) for s in w.sets if s.template_id}


def can_send(workouts: Sequence[gym.GymWorkout]) -> bool:
    return any(s.template_id for w in workouts for s in w.sets)


def _set(kind: str, weight: float | None, reps: tuple[int, int] | None = None, seconds: float | None = None,
         meters: float | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "type": kind, "weight_kg": round(weight, 2) if weight is not None else None,
        "reps": reps[0] if reps and reps[0] == reps[1] else None,
        "distance_meters": round(meters) if meters else None, "duration_seconds": round(seconds) if seconds else None,
        "custom_metric": None,
    }
    if reps and reps[0] != reps[1]:
        item["rep_range"] = {"start": reps[0], "end": reps[1]}
    return item


def _as_done(s: gym.GymSet) -> dict[str, Any]:
    reps = int(s.reps) if s.reps else 0
    return _set(s.set_type, s.weight_kg, (reps, reps) if reps else None, s.duration_s, s.distance_m)


def _notes(exercise: Mapping[str, Any]) -> list[str]:
    """Las notas que le pusiste a un ejercicio de tu rutina (``notes`` es el formato antiguo)."""
    pinned = [str(n.get("content") or "").strip() for n in exercise.get("pinned_notes") or [] if isinstance(n, Mapping)]
    return [n for n in pinned if n] or ([str(exercise["notes"]).strip()] if exercise.get("notes") else [])


def note(x: progresion.Advice, today: date) -> str:
    """Lo que conviene tener a la vista en Hevy al hacer el ejercicio, de lo más a lo menos importante."""
    rest = f" Descansa {x.rest // 60} minutos entre series." if x.rest else ""
    lines = [f"{SIGN} · {x.plan}", x.why, *x.notes, f"Esfuerzo: {x.effort.replace(' · ', ', ')}.{rest}",
             f"Última vez ({fmt_short(x.last_day, today)}): {x.last}"]
    return "\n".join(line for line in lines if line)


def _by_template(routine: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    return {str(x.get("exercise_template_id")): x for x in (routine or {}).get("exercises") or [] if isinstance(x, Mapping)}


def build(plan: progresion.RoutinePlan, workouts: Sequence[gym.GymWorkout], today: date,
          original: Mapping[str, Any] | None = None,
          ours: Mapping[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Los ejercicios de la rutina, como los pide Hevy, y los que no se pudieron incluir."""
    ids = templates(workouts)
    mine = sorted((w for w in workouts if progresion.routine_key(w.title) == plan.key), key=lambda w: w.start)
    advice = {gym.plain(x.exercise) or x.exercise: x for x in plan.exercises}
    last: dict[str, list[gym.GymSet]] = {}
    warmups: dict[str, list[gym.GymSet]] = {}
    for w in mine:
        done: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            done.setdefault(gym.plain(s.exercise) or s.exercise, []).append(s)
        warmups.update({key: [s for s in sets if s.set_type == "warmup"] for key, sets in done.items()})
        last = done
    yours, sent = _by_template(original), _by_template(ours)
    exercises, missing = [], []
    for key in dict.fromkeys([*last, *advice]):  # en el orden de la última vez y, al final, los que te saltaste
        x, sets = advice.get(key), last.get(key, [])
        name, template = x.exercise if x else sets[0].exercise, ids.get(key)
        if not template:
            missing.append(name)
            continue
        if x:
            series = [_as_done(s) for s in warmups.get(key, [])]
            series += [_set(s.kind, s.weight, s.reps, s.seconds) for s in x.series]
        else:
            series = [_as_done(s) for s in sets]
        own = yours.get(template) or sent.get(template) or {}
        mine_notes = [n for n in (*_notes(yours.get(template, {})), *_notes(sent.get(template, {}))) if not n.startswith(SIGN)]
        notes = [*([note(x, today)] if x else []), *dict.fromkeys(mine_notes)]
        exercises.append({
            "exercise_template_id": template, "superset_id": own.get("superset_id"),
            # el descanso que pusiste tú manda; si no pusiste ninguno, el que conviene en ese ejercicio
            "rest_seconds": own.get("rest_seconds") or (x.rest if x and x.rest else None), "pinned_notes": [{"content": n} for n in notes], "sets": series,
        })
    shared = Counter(e["superset_id"] for e in exercises)
    for e in exercises:  # una superserie de un solo ejercicio no es una superserie
        if e["superset_id"] is not None and shared[e["superset_id"]] < 2:
            e["superset_id"] = None
    return exercises, missing


@dataclass(frozen=True)
class Sent:
    title: str
    exercises: int
    updated: bool  # ya estaba en la carpeta «Pulsar» y se reemplazó
    missing: tuple[str, ...]

    @property
    def message(self) -> str:
        what = "Se actualizó" if self.updated else "Quedó"
        text = (f"{what} «{self.title}» en Hevy, en la carpeta «{FOLDER}», con {self.exercises} "
                f"ejercicio{'s' if self.exercises != 1 else ''}.")
        if self.missing:
            text += f" No se pudo incluir: {', '.join(self.missing)}."
        return text


def send(api: hevy.HevyApi, a: Analysis, key: str) -> Sent:
    """Deja en Hevy la próxima sesión de una rutina. HevyError (con un mensaje para mostrar) si no se puede."""
    plan = next((p for p in progresion.plans(a.gym, a.today.date, readiness(a), same=a.same_gear) if p.key == key), None)
    if plan is None:
        raise hevy.HevyError(GONE)
    folder = next((f.get("id") for f in api.folders()
                   if str(f.get("title") or "").strip().lower() == FOLDER.lower() and f.get("id") is not None), None)
    ours: dict[str, Any] | None = None
    original: dict[str, Any] | None = None
    for routine in api.routines():
        if progresion.routine_key(str(routine.get("title") or "")) != plan.key:
            continue
        if folder is not None and routine.get("folder_id") == folder:
            ours = ours or routine
        elif original is None or str(routine.get("updated_at") or "") > str(original.get("updated_at") or ""):
            original = routine
    exercises, missing = build(plan, a.gym, a.today.date, original, ours)
    if not exercises:
        raise hevy.HevyError(NOTHING)
    if folder is None:
        folder = api.create_folder(FOLDER)
    routine = {"title": plan.title, "folder_id": folder,
               "notes": f"Tu próxima sesión según Pulsar, del {fmt_date(a.today.date)}. Si una serie muestra un rango, "
                        "como 9–12, haz al menos el primer número: la meta es el segundo. Se reemplaza cada vez que la "
                        "mandas de nuevo.",
               "exercises": exercises}
    updated = bool(ours and ours.get("id") and api.update_routine(str(ours["id"]), routine))
    if not updated:
        api.create_routine(routine)
    return Sent(plan.title, len(exercises), updated, tuple(missing))


def send_from(conn: Any, token_dir: Path, key: str, *, transport: hevy.Transport = hevy.urllib_transport,
              sleep: Callable[[float], None] = time.sleep) -> Sent:
    """Lo mismo, desde la base del perfil y con su llave guardada."""
    secret = hevy.read_key(token_dir)
    if secret is None:
        raise hevy.HevyError(NO_KEY)
    a = analysis.analyze(conn)
    if a is None or not a.gym:
        raise hevy.HevyError(GONE)
    return send(hevy.HevyApi(secret, transport=transport, sleep=sleep), a, key)
