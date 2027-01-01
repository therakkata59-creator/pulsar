# Escrito por Matías Hernán
"""Cómo va la fuerza de cada músculo y cuántas series le convienen por eso.

Cada semana (con lo hecho hasta el domingo) se mira cada músculo: la mediana de cuánto cambió el 1RM estimado de sus ejercicios en 6 semanas, con su
error (progresion.Drift): solo sube o baja lo que cambia más de lo que tus sesiones varían de un día a otro. La meta, en cambio, se revisa cada 6 semanas
(``reviewed``) y entre medio no se mueve: antes de eso no alcanza a verse si un cambio sirvió. En esa revisión:

* Sube: le alcanza con lo que hace. Si otro músculo se quedó atrás, cede hasta 2 series.
* Igual, o baja, y todavía no hace las series de su meta: la meta no se mueve. Primero hay que llegar a ella.
* Igual, y ya hacía las de su meta: se prueba con 2 más. Es una prueba, no una promesa: en gente entrenada, subir las series un 30 o un 60%
  no mostró en 8 semanas más músculo que mantenerlas (Barsuhn y cols., 2025), aunque con 29 personas una diferencia chica no se vería.
  Scarpelli y cols. (2022) no lo contradice: comparó un 20% más de lo propio con 22 series iguales para todos, no con mantener.
* Baja con muchas series, o bajan varios a la vez: no se suma nada, y eso no espera a la revisión. Suele ser cansancio, y ahí conviene una semana de descarga.

Nunca pasa de 20 por semana: es una regla propia, porque desde ahí otra serie suma bastante menos (Pelland y cols., 2026). Los músculos que dijiste que no te interesan
no reciben meta ni series propias, y los que quieres potenciar llevan más que el resto.

Lo que elegiste vive en la tabla ``meta``, con tu plan: {"musculos": {"mas": [...], "no": [...]}, "descargas": [lunes, ...]}.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from . import dosis, fuerza, gym, insights, molestia, progresion, prueba
from .analysis import Analysis
from .formats import fmt_short
from .memoria import once

MAIN = tuple(k for k, _, _ in gym.GROUPS if k in dosis.MAIN)
SMALL = ("trapecios", "antebrazos", "abductores", "aductores")  # también se eligen, pero no tienen una meta que perseguir: casi siempre trabajan de paso con otros
CHOICE = tuple(k for k, _, _ in gym.GROUPS if k in MAIN or k in SMALL)
MORE, FLAT, LESS, UNKNOWN = progresion.UP, progresion.SAME, progresion.DOWN, "sin-datos"
STATES = {MORE: "Subiendo", FLAT: "Se mantiene", LESS: "Bajando", UNKNOWN: "Faltan sesiones"}
FOCUS_MORE = 1.3
STEP = 2.0
REVIEW_WEEKS = 6
LOWEST = 8.0  # ceder series nunca deja a un músculo bajo la zona donde más rinde cada una
DELOADS = {"no": 0, "4": 4, "6": 6, "8": 8}


@dataclass(frozen=True)
class Trend:
    key: str
    drift: progresion.Drift | None  # cuánto cambió el 1RM estimado de sus ejercicios en 6 semanas (None: todavía no se sabe)
    lifts: int  # ejercicios con sesiones para comparar
    usual: float  # series duras por semana, promedio de 4 semanas
    before: float  # lo mismo, en las 4 anteriores

    @property
    def change(self) -> float | None:
        return self.drift.change if self.drift else None

    @property
    def state(self) -> str:
        return self.drift.way if self.drift else UNKNOWN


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


def strength(a: Analysis, day: date | None = None) -> progresion.Strength | None:
    """Cómo va tu fuerza en general (hoy, o ese día). Es la misma cuenta en toda la app: sin las semanas en que Pulsar te pidió levantar menos."""
    return progresion.strength(without_deloads(a), day or a.today.date, a.same_gear)


def reviewed(a: Analysis) -> date:
    """El lunes de la última revisión de tus metas: cada 6 semanas desde que partió tu plan o, si las rutinas las armas tú, desde tu primer entrenamiento."""
    monday, raw = insights.monday(a.today.date), a.program or {}
    try:
        start = date.fromisoformat(str(raw["inicio"])) if raw.get("modo") == "pulsar" else None
    except (KeyError, ValueError):
        start = None
    start = insights.monday(start or min((date.fromisoformat(w.date) for w in a.gym), default=monday))
    return start + timedelta(weeks=(monday - start).days // 7 // REVIEW_WEEKS * REVIEW_WEEKS) if start < monday else monday


def trends(a: Analysis, monday: date | None = None) -> list[Trend]:
    """Cada músculo, con lo hecho hasta el domingo pasado (o el de antes de ``monday``)."""
    cut = (monday or insights.monday(a.today.date)) - timedelta(days=1)
    key = (cut, len(a.gym), repr((a.program or {}).get("descargas")), repr((a.program or {}).get("inicio")))
    if "_avance" not in a.__dict__:
        object.__setattr__(a, "_avance", {})
    if key in a.__dict__["_avance"]:
        return a.__dict__["_avance"][key]
    done = [w for w in without_deloads(a) if w.date <= cut.isoformat()]
    changes: dict[str, list[progresion.Drift]] = {}
    for x in progresion.lift_trends(done, cut, a.same_gear):
        changes.setdefault(x.group, []).extend([x.drift] if x.drift else [])
    out = deload_weeks(a.program, a.today.date)
    now, before = gym.weekly_group_sets(done, cut, out=out), gym.weekly_group_sets(done, cut - timedelta(days=28), out=out)
    known = {k: x for k, v in changes.items() if (x := progresion.joined(v)) and x.error <= progresion.MAX_ERROR}
    found = [Trend(k, known.get(k), len(changes.get(k, ())), now.get(k, 0.0), before.get(k, 0.0)) for k in MAIN]
    a.__dict__["_avance"][key] = found
    return found


def tired(found: list[Trend]) -> bool:
    """¿Bajan varios músculos a la vez? Eso suele ser cansancio acumulado, no falta de series."""
    known = [t for t in found if t.change is not None]
    down = sum(t.state == LESS for t in known)
    return down >= 3 and down * 2 >= len(known)


def aims(a: Analysis, base: Mapping[str, float] | None = None) -> dict[str, Aim]:
    """La meta semanal de cada músculo. ``base``: la de tu nivel, si las rutinas las arma Pulsar (gym.target si no se dice). Se mueve por cómo iba en tu última
    revisión, y se queda así hasta la que viene; si ahora baja con claridad, no espera."""
    more, no = muscles(a.program)
    found, since = trends(a), reviewed(a)
    then, until = {t.key: t for t in trends(a, since)}, f"hasta el {fmt_short(since + timedelta(weeks=REVIEW_WEEKS), a.today.date)}"
    general = tired(found)
    cared = molestia.groups(a)
    behind = [t.key for t in then.values() if t.state in (FLAT, LESS) and t.key not in no and t.key not in cared]
    out = {}
    for t in found:
        goal, was = float((base or {}).get(t.key, gym.target(t.key))), then[t.key]
        if t.key in no:
            out[t.key] = Aim(0.0, 0.0, "No te interesa: no le busco series.")
            continue
        if t.key in more:
            goal *= FOCUS_MORE
        delta, why = 0.0, "Lo quieres potenciar." if t.key in more else ""
        gives = bool(behind) and t.key not in more and goal - STEP >= LOWEST  # ¿puede ceder series a los que se quedaron atrás?
        if t.key in cared:  # si venía cediendo lo sigue haciendo: que duela no puede devolverle esas series
            delta, why = -STEP if gives and was.state in (MORE, UNKNOWN) else 0.0, "Lo estás cuidando: no le sumo series."
        elif t.state != LESS and was.state == FLAT and was.usual >= goal - 0.5:
            delta, why = STEP, f"Seguía igual con las series de tu meta: es una prueba, {until}."
        elif t.state != LESS and was.state == MORE and gives:
            delta, why = -STEP, f"Venía subiendo: las cede a los que se quedaron atrás, {until}."
        elif t.state == FLAT and t.usual < goal - 0.5:
            long = t.drift is not None and (t.drift.days[-1] - t.drift.days[0]).days >= 7 * (REVIEW_WEEKS - 1)
            why = f"Tu fuerza sigue igual{' hace 6 semanas' if long else ''}" + (", pero aún no llegas a esta meta: primero eso." if base is None else
                                                                               ". Tu plan le da las series que caben en tu tiempo.")
        elif t.state == LESS and general:
            why = "Bajan varios músculos a la vez: suele ser cansancio."
        elif t.state == LESS and t.usual >= goal - 0.5:
            why = "Baja aunque hace hartas series: suele ser cansancio."
        elif t.state == LESS:
            why = "Tu fuerza viene bajando y aún no llegas a esta meta: primero eso." if base is None else "Tu fuerza viene bajando. Tu plan le da las series que caben en tu tiempo."
        sets = min(goal + delta, max(dosis.WEEK_MAX, goal))
        out[t.key] = Aim(sets, round(sets - goal, 1), why)
    return out


def context(a: Analysis, ready: progresion.Readiness | None = None) -> progresion.Context:
    """Tu historial listo para decidir la próxima sesión: sin las semanas en que levantaste menos a propósito, que tampoco cuentan como semanas en cero."""
    return progresion.context(without_deloads(a), a.today.date, ready, a.same_gear, a.loads, goals(a), deload_weeks(a.program, a.today.date),
                              fuerza.without_light(a), molestia.remember(a))


def resting(a: Analysis) -> bool:
    """¿Esta es una semana de descarga?"""
    return insights.monday(a.today.date) in deload_weeks(a.program, a.today.date)


def _own(a: Analysis, today: date, ready: progresion.Readiness | None, before: gym.GymWorkout | None = None) -> list[progresion.RoutinePlan]:
    """Tus propias rutinas a ese día. ``before``: solo la de esa sesión, con tu historial de antes de ella."""
    cared = molestia.groups(a)  # a lo que estás cuidando no se le suman series; con un resfrío, ya se quitan (resfrio.py)
    workouts, real = ([x for x in found if before is None or x.start < before.start] for found in (without_deloads(a), fuerza.without_light(a)))
    return progresion.plans(workouts, today, ready, only=before and progresion.routine_key(before.title), same=a.same_gear,
                            goals={k: 0.0 if k in cared else v for k, v in goals(a).items()}, loads=a.loads, keep=molestia.remember(a), aims=fuerza.usual(a),
                            out=deload_weeks(a.program, today), real=real, careful=molestia.remember(a, today))


def asked(a: Analysis, w: gym.GymWorkout, ready: progresion.Readiness | None = None) -> progresion.RoutinePlan | None:
    """Lo que tocaba en una de tus rutinas, con tu historial de antes de esa sesión."""
    return next(iter(_own(a, date.fromisoformat(w.date), ready, w)), None)


def plans(a: Analysis, ready: progresion.Readiness | None = None) -> list[progresion.RoutinePlan]:
    """Tus propias rutinas, con las series según cómo va cada músculo y, si es tu semana de descarga, más livianas."""
    found = _own(a, a.today.date, ready)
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
