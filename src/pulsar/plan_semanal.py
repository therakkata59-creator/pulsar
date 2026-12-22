# Escrito por Matías Hernán
"""Tu semana de gimnasio, planificada por ti: qué rutina haces cada día.

Pulsar no propone ninguna rutina. Tú eliges una para cada día (o lo dejas libre) y el plan se repite todas las
semanas hasta que lo cambies. Con eso Pulsar te muestra dos cosas: qué llevas hecho de la semana y cuántas series
duras suma cada músculo, entre lo hecho y lo que queda. Si cambias de día o de rutina sobre la marcha, cuenta igual:
una rutina del plan está hecha si la hiciste cualquier día de la semana.

El plan se guarda en la base del perfil (tabla ``meta``): {"0": "tiron", "1": "pierna"...}, con 0 = lunes.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from . import db, gym, insights, progresion
from .analysis import PLAN_KEY, Analysis

DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
SHORT = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
MAX_KEY = 200
SCALE = 24  # series que llenan la barra de un músculo: algo más que la meta más alta


def save(conn: sqlite3.Connection, value: Any) -> dict[int, str]:
    """Guarda el plan que mandó la página. ValueError (con un mensaje para mostrar) si no tiene sentido."""
    if not isinstance(value, Mapping):
        raise ValueError("No se entendió tu plan. Vuelve a intentar.")
    days = {}
    for day in range(7):
        key = value.get(str(day)) or ""
        if not isinstance(key, str) or len(key) > MAX_KEY:
            raise ValueError("No se entendió tu plan. Vuelve a intentar.")
        if key.strip():
            days[day] = progresion.routine_key(key)
    with conn:
        db.set_meta(conn, PLAN_KEY, json.dumps(days, ensure_ascii=False))
    return days


def message(days: Mapping[int, str]) -> str:
    if not days:
        return "Tu semana quedó sin rutinas."
    return f"Plan guardado: {len(days)} día{'s' if len(days) != 1 else ''} de gimnasio por semana."


@dataclass(frozen=True)
class Day:
    date: date
    key: str  # la rutina que planificaste ("" si el día está libre)
    title: str
    state: str  # hecha | otro-dia | pendiente | sin-hacer | hoy | libre
    when: date | None  # el día en que la hiciste
    extra: tuple[str, ...]  # lo que hiciste ese día y no estaba en el plan


@dataclass(frozen=True)
class Week:
    start: date
    planned: bool  # hay al menos un día con rutina
    days: tuple[Day, ...]
    done: dict[str, float]  # músculo -> series duras ya hechas esta semana
    left: dict[str, float]  # músculo -> las que suma lo que queda del plan

    @property
    def today(self) -> Day | None:
        """Lo que planificaste para hoy, si todavía no lo haces."""
        return next((d for d in self.days if d.state == "hoy"), None)


def routine_sets(workouts: Sequence[gym.GymWorkout]) -> dict[str, dict[str, float]]:
    """Rutina -> series duras por músculo, las de la última vez que la hiciste."""
    last = {progresion.routine_key(w.title): w for w in sorted(workouts, key=lambda w: w.start)}
    return {key: {g: v for g, v in gym.group_sets([w], date.min, date.max).items() if g != "otros"}
            for key, w in last.items()}


def titles(workouts: Sequence[gym.GymWorkout]) -> dict[str, str]:
    return {progresion.routine_key(w.title): w.title for w in sorted(workouts, key=lambda w: w.start)}


def last_week(a: Analysis) -> dict[int, str]:
    """Lo que hiciste cada día de la semana pasada: un punto de partida, no una propuesta."""
    monday = insights.monday(a.today.date)
    return {day.weekday(): progresion.routine_key(w.title) for w in sorted(a.gym, key=lambda w: w.start)
            if monday - timedelta(days=7) <= (day := date.fromisoformat(w.date)) < monday}


def week(a: Analysis) -> Week:
    today, monday = a.today.date, insights.monday(a.today.date)
    names = titles(a.gym)
    plan = {d: key for d, key in a.week_plan.items() if key in names}
    done: dict[int, list[str]] = defaultdict(list)
    for w in sorted(a.gym, key=lambda w: w.start):
        if monday <= (when := date.fromisoformat(w.date)) <= today:
            done[when.weekday()].append(progresion.routine_key(w.title))

    # Cada sesión hecha cumple un solo día del plan: primero el mismo día; después, cualquier otro de la semana.
    free = {d: list(keys) for d, keys in done.items()}
    made: dict[int, int] = {}
    for day, key in plan.items():
        if key in free.get(day, []):
            free[day].remove(key)
            made[day] = day
    for day, key in sorted(plan.items()):
        if day not in made and (other := next((d for d in sorted(free) if key in free[d]), None)) is not None:
            free[other].remove(key)
            made[day] = other

    days, left = [], defaultdict(float)
    sets = routine_sets(a.gym)
    for day in range(7):
        when = monday + timedelta(days=day)
        key = plan.get(day, "")
        if not key:
            state = "libre"
        elif day in made:
            state = "hecha" if made[day] == day else "otro-dia"
        else:
            state = "hoy" if when == today else "pendiente" if when > today else "sin-hacer"
            if when >= today:
                for group, value in sets.get(key, {}).items():
                    left[group] += value
        days.append(Day(when, key, names.get(key, ""), state,
                        monday + timedelta(days=made[day]) if day in made else None,
                        tuple(names[k] for k in free.get(day, []))))
    hard = {g: v for g, v in gym.group_sets(a.gym, monday, today).items() if g != "otros"}
    return Week(monday, bool(plan), tuple(days), hard, dict(left))


def for_today(a: Analysis) -> str:
    """La rutina que planificaste para hoy y que aún no haces ("" si no hay)."""
    found = week(a).today if a.week_plan and a.gym else None
    return found.key if found else ""
