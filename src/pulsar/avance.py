# Escrito por Matías Hernán
"""Cómo va la fuerza de cada músculo y cuántas series le convienen por eso.

Una vez por semana (con lo hecho hasta el domingo) se mira cada músculo: la mediana de cuánto cambió el 1RM estimado de sus ejercicios
en 6 semanas. Con eso:

* Sube: le alcanza con lo que hace. Si otro músculo se quedó atrás, cede hasta 2 series.
* Igual, o baja, y todavía no hace las series de su meta: la meta no se mueve. Primero hay que llegar a ella.
* Igual, y ya hacía las de su meta: se prueba con 2 más. Es una prueba, no una promesa: en gente entrenada, subir las series un 30 o un 60%
  no mostró en 8 semanas más músculo que mantenerlas (Barsuhn y cols., 2025), aunque con 29 personas una diferencia chica no se vería.
  Scarpelli y cols. (2022) no lo contradice: comparó un 20% más de lo propio con 22 series iguales para todos, no con mantener.
* Baja con muchas series, o bajan varios a la vez: no se suma nada. Suele ser cansancio, y ahí conviene una semana de descarga.

Nunca pasa de 20 por semana: es una regla propia, porque desde ahí otra serie suma bastante menos (Pelland y cols., 2026). Los músculos que dijiste que no te interesan
no reciben meta ni series propias, y los que quieres potenciar llevan más que el resto.

Lo que elegiste vive en la tabla ``meta``, con tu plan: {"musculos": {"mas": [...], "no": [...]}, "descargas": [lunes, ...]}.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import median
from typing import Any

from . import dosis, fuerza, gym, insights, molestia, progresion, prueba
from .analysis import Analysis
from .memoria import once

MAIN = tuple(k for k, _, _ in gym.GROUPS if k in dosis.MAIN)
SMALL = ("trapecios", "antebrazos", "abductores", "aductores")  # también se eligen, pero no tienen una meta que perseguir: casi siempre trabajan de paso con otros
CHOICE = tuple(k for k, _, _ in gym.GROUPS if k in MAIN or k in SMALL)
MORE, FLAT, LESS, UNKNOWN = "sube", "igual", "baja", "sin-datos"
STATES = {MORE: "Subiendo", FLAT: "Se mantiene", LESS: "Bajando", UNKNOWN: "Faltan sesiones"}
FOCUS_MORE = 1.3
STEP = 2.0
LOWEST = 8.0  # ceder series nunca deja a un músculo bajo la zona donde más rinde cada una
DELOADS = {"no": 0, "4": 4, "6": 6, "8": 8}


@dataclass(frozen=True)
class Trend:
    key: str
    change: float | None  # % de su 1RM estimado en 6 semanas
    lifts: int  # ejercicios con sesiones suficientes
    usual: float  # series duras por semana, promedio de 4 semanas
    before: float  # lo mismo, en las 4 anteriores

    @property
    def state(self) -> str:
        if self.change is None:
            return UNKNOWN
        return MORE if self.change >= progresion.STRENGTH_STEP else LESS if self.change <= -progresion.STRENGTH_STEP else FLAT


@dataclass(frozen=True)
class Aim:
    """La meta semanal de un músculo."""

    sets: float  # 0: no te interesa
    delta: float = 0.0  # cuánto se movió por cómo va tu fuerza
    why: str = ""


def muscles(raw: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(los que quieres potenciar, los que no te interesan)."""
    saved = raw.get("musculos") if isinstance(raw, Mapping) else None
    if not isinstance(saved, Mapping):
        old = raw.get("ajustes") if isinstance(raw, Mapping) else None
        one = old.get("foco") if isinstance(old, Mapping) else ""
        return ((one,) if one in CHOICE else ()), ()
    more, no = (saved.get(k) if isinstance(saved.get(k), list) else [] for k in ("mas", "no"))
    return tuple(k for k in CHOICE if k in more and k not in no), tuple(k for k in CHOICE if k in no)


def skipped(a: Analysis) -> frozenset[str]:
    return frozenset(muscles(a.program)[1])


def deload_weeks(raw: Any, today: date) -> frozenset[date]:
    """Los lunes de tus semanas de descarga, hasta la de hoy: las que pediste y las que tocaban cada cierto tiempo."""
    if not isinstance(raw, Mapping):
        return frozenset()
    found, now = set(), insights.monday(today)
    for x in raw.get("descargas") or [] if isinstance(raw.get("descargas"), list) else []:
        try:
            found.add(insights.monday(date.fromisoformat(str(x))))
        except ValueError:
            continue
    try:
        every = DELOADS.get(str(raw["ajustes"].get("descarga") or "no"), 0)
        start = insights.monday(date.fromisoformat(str(raw["inicio"]))) + timedelta(days=7 * max(int(raw.get("pausa") or 0), 0))
    except (KeyError, TypeError, ValueError, AttributeError):
        every, start = 0, now
    if every and raw.get("modo") == "pulsar":
        week = start + timedelta(days=7 * (every - 1))
        while week <= now:
            found.add(week)
            week += timedelta(days=7 * every)
    return frozenset(x for x in found if x <= now)


@once()
def without_deloads(a: Analysis) -> tuple[gym.GymWorkout, ...]:
    """Tus entrenamientos sin las semanas de descarga: ahí se levanta menos a propósito y no dice nada de tu fuerza."""
    weeks, workouts = deload_weeks(a.program, a.today.date), fuerza.without_light(a)
    return tuple(w for w in workouts if insights.monday(date.fromisoformat(w.date)) not in weeks) if weeks else workouts


def trends(a: Analysis) -> list[Trend]:
    """Cada músculo, con lo hecho hasta el domingo pasado: así la meta no cambia a mitad de semana."""
    cut = insights.monday(a.today.date) - timedelta(days=1)
    key = (cut, len(a.gym), repr((a.program or {}).get("descargas")), repr((a.program or {}).get("inicio")))
    kept = a.__dict__.get("_avance")
    if kept and kept[0] == key:
        return kept[1]
    done = [w for w in without_deloads(a) if w.date <= cut.isoformat()]
    changes: dict[str, list[float]] = {}
    for x in progresion.lift_trends(done, cut, a.same_gear):
        changes.setdefault(x.group, []).append(x.change or 0.0)
    now, before = gym.weekly_group_sets(done, cut), gym.weekly_group_sets(done, cut - timedelta(days=28))
    found = [Trend(k, median(changes[k]) if k in changes else None, len(changes.get(k, ())), now.get(k, 0.0), before.get(k, 0.0)) for k in MAIN]
    object.__setattr__(a, "_avance", (key, found))
    return found


def tired(found: list[Trend]) -> bool:
    """¿Bajan varios músculos a la vez? Eso suele ser cansancio acumulado, no falta de series."""
    known = [t for t in found if t.change is not None]
    down = sum(t.state == LESS for t in known)
    return down >= 3 and down * 2 >= len(known)


def aims(a: Analysis, base: Mapping[str, float] | None = None) -> dict[str, Aim]:
    """La meta semanal de cada músculo. ``base``: la de tu nivel (gym.target si no se dice)."""
    more, no = muscles(a.program)
    found = trends(a)
    general = tired(found)
    cared = molestia.groups(a)
    behind = [t.key for t in found if t.state in (FLAT, LESS) and t.key not in no and t.key not in cared]
    out = {}
    for t in found:
        goal = float((base or {}).get(t.key, gym.target(t.key)))
        if t.key in no:
            out[t.key] = Aim(0.0, 0.0, "No te interesa: no le busco series.")
            continue
        if t.key in more:
            goal *= FOCUS_MORE
        delta, why = 0.0, "Lo quieres potenciar." if t.key in more else ""
        gives = bool(behind) and t.key not in more and goal - STEP >= LOWEST  # ¿puede ceder series a los que se quedaron atrás?
        if t.key in cared:  # si venía cediendo lo sigue haciendo: que duela no puede devolverle esas series
            delta, why = -STEP if gives and t.state in (MORE, UNKNOWN) else 0.0, "Lo estás cuidando: no le sumo series."
        elif t.state == FLAT:
            short = t.usual < goal - 0.5
            delta = 0.0 if short else STEP
            why = f"Tu fuerza sigue igual hace 6 semanas{', pero aún no llegas a esta meta: primero eso.' if short else ' con las series de tu meta: es una prueba.'}"
        elif t.state == LESS and general:
            why = "Bajan varios músculos a la vez: suele ser cansancio."
        elif t.state == LESS and t.usual >= goal - 0.5:
            why = "Baja aunque hace hartas series: suele ser cansancio."
        elif t.state == LESS:
            why = "Tu fuerza viene bajando y aún no llegas a esta meta: primero eso."
        elif t.state == MORE and gives:
            delta, why = -STEP, "Va subiendo: cede 2 a los que se quedaron atrás."
        sets = min(goal + delta, max(dosis.WEEK_MAX, goal))
        out[t.key] = Aim(sets, round(sets - goal, 1), why)
    return out


def resting(a: Analysis) -> bool:
    """¿Esta es una semana de descarga?"""
    return insights.monday(a.today.date) in deload_weeks(a.program, a.today.date)


def plans(a: Analysis, ready: progresion.Readiness | None = None) -> list[progresion.RoutinePlan]:
    """Tus propias rutinas, con las series según cómo va cada músculo y, si es tu semana de descarga, más livianas."""
    found = progresion.plans(without_deloads(a), a.today.date, ready, same=a.same_gear, goals=goals(a), loads=a.loads, keep=molestia.remember(a), aims=fuerza.usual(a))
    if resting(a):
        found = [replace(p, exercises=tuple(progresion.lighten(x) for x in p.exercises), minutes=p.minutes * 0.6 if p.minutes else None) for p in found]
    elif prueba.current(a):
        found = [replace(p, exercises=prueba.mark(a, p.exercises)) for p in found]
    return [molestia.care(a, p) for p in fuerza.own(a, found, ready, deload=resting(a))]


@once()
def goals(a: Analysis) -> dict[str, float]:
    """Músculo -> series por semana. Es la única meta que se muestra y se usa en toda la app: la de tu plan, si las rutinas las arma
    Pulsar, o la común ajustada a cómo va tu fuerza. 0: no te interesa."""
    from . import programa  # programa usa este módulo: arriba se importarían en círculo
    plan = programa.programs(a)
    return {k: plan[0].goal(k) if plan else x.sets for k, x in (plan[0].aims if plan else aims(a)).items()}
