# Escrito por Matías Hernán
"""¿Es el mismo ejercicio en tus gimnasios? Lo dices tú, uno por uno.

El gimnasio sale del final del nombre de cada rutina: «Tirón (Centro)» (``gym.places``). La misma máquina puede pesar distinto
en otro gimnasio, así que cada uno se sigue por separado hasta que respondas. La regla es igual para todos los ejercicios,
también los de pesas libres: si dices que son iguales en dos o más gimnasios, ahí comparten historial (``progresion.History``).

Cada respuesta recuerda por qué gimnasios se preguntó: si después haces ese ejercicio en uno nuevo, se vuelve a preguntar y,
mientras tanto, vale lo que ya habías dicho."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from . import db, gym, pesos, progresion
from .analysis import SAME_KEY, Analysis, same_answers

MAX_ITEMS, MAX_GYMS, MAX_TEXT = 500, 20, 200
BAD = "No se entendieron tus respuestas. Vuelve a intentar."


def _names(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_GYMS or not all(isinstance(x, str) and len(x) <= MAX_TEXT for x in value):
        raise ValueError(BAD)
    return sorted({key for x in value if (key := gym.plain(x))})


def save(conn: sqlite3.Connection, value: Any) -> int:
    """Suma las respuestas que mandó la página a las de antes: {ejercicio: {"gyms": [...], "same": [...]}}. ValueError si no
    tienen sentido."""
    if not isinstance(value, Mapping) or not value or len(value) > MAX_ITEMS:
        raise ValueError(BAD)
    new = {}
    for name, answer in value.items():
        key = gym.plain(name) or name
        if not isinstance(answer, Mapping) or not key or len(name) > MAX_TEXT:
            raise ValueError(BAD)
        gyms, same = _names(answer.get("gyms")), _names(answer.get("same"))
        if len(gyms) < 2 or not set(same) <= set(gyms) or len(same) == 1:
            raise ValueError(BAD)
        new[key] = {"gyms": gyms, "same": same}
    with conn:
        db.set_meta(conn, SAME_KEY, json.dumps({**same_answers(conn), **new}, ensure_ascii=False))
    return len(new)


def message(count: int) -> str:
    return f"Guardado: {count} ejercicio{'s' if count != 1 else ''}."


def act(conn: sqlite3.Connection, data: Mapping[str, Any]) -> str:
    """Lo que mandó la página sobre tus ejercicios: cómo anotas sus pesos («pesos») o en qué gimnasios son iguales («respuestas»)."""
    return pesos.save(conn, data["pesos"]) if "pesos" in data else message(save(conn, data.get("respuestas")))


@dataclass(frozen=True)
class At:
    """El ejercicio en un gimnasio."""

    key: str
    label: str
    last: date
    sets: str  # tu serie principal de la última vez: «36 kg × 12»


@dataclass(frozen=True)
class Question:
    key: str
    exercise: str
    sessions: int
    gyms: tuple[At, ...]
    same: frozenset[str] | None  # los gimnasios que marcaste iguales (vacío: todos distintos; None: nunca respondiste)
    pending: bool  # falta responder, o apareció un gimnasio nuevo


def questions(a: Analysis) -> list[Question]:
    """Los ejercicios con peso que haces en dos gimnasios o más: primero los que faltan y los que más haces."""
    h = progresion.history(a.gym)
    found = []
    for key, routines in h.exercises.items():
        per: dict[str, list[progresion.Session]] = {}
        for routine, sessions in routines.items():
            if label := h.gyms.get(routine):
                per.setdefault(label, []).extend(sessions)
        everything = [s for sessions in per.values() for x in sessions for s in x.sets]
        kind = progresion._kind(everything, h.names[key]) if len(per) > 1 else None
        if kind not in ("peso", "asistido"):
            continue
        gyms = []
        for label, sessions in per.items():
            last = max(sessions, key=lambda x: x.order)
            weight = progresion.main_weight(last.sets, assisted=kind == "asistido")
            top = max((s.reps or 0 for s in progresion.at_weight(last.sets, weight)), default=0)
            gyms.append(At(gym.plain(label), label, last.day, f"{gym.kg(weight or 0)} kg × {top:.0f}"))
        answer = a.same_gear.get(key)
        found.append(Question(key, h.names[key], sum(map(len, per.values())), tuple(sorted(gyms, key=lambda g: g.label)),
                              frozenset(answer["same"]) if answer else None,
                              answer is None or not {g.key for g in gyms} <= set(answer["gyms"])))
    return sorted(found, key=lambda q: (not q.pending, -q.sessions, q.exercise))
