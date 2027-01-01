# Escrito por Matías Hernán
"""La historia de cada ejercicio y tus récords, mes a mes. Van dentro de «Tu progreso», en Gimnasio.

La historia se abre al tocar un ejercicio: tu mejor serie de cada sesión del último año o, sesión por sesión, todas las series. Los kilos son siempre los que
levantaste (el 1RM estimado solo sirve para elegir la mejor serie, no se muestra) y cada gimnasio va por su lado, salvo donde dijiste que la máquina es igual.
Aquí se preparan los datos; el dibujo lo hace historia.js."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from . import avance, fuerza, gym, insights, progresion, semana
from .analysis import Analysis

DAYS = 365  # hasta dónde llega la historia
MONTHS = 12  # y los récords
SEEN = 3  # sesiones que necesita una rutina sin gimnasio en su nombre para mostrarse aparte
FIRST = 5  # los récords que se ven sin abrir el resto
NAMES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")
LOOSE = "Rutina "  # sin gimnasio en el nombre no se sabe si es la misma máquina: va con el nombre de la rutina
LEFT, FAILED, BLANK = 1, 2, 0  # cómo terminó la serie: te quedaban repeticiones, al fallo, o no lo anotaste
REST, CARE = 1, 2  # por qué una sesión fue liviana a propósito: semana de descarga, o cuidar una zona (o la semana suave de un foco)


def _end(s: gym.GymSet) -> int:
    return FAILED if s.to_failure else LEFT if s.rpe is not None else BLANK


def stories(a: Analysis) -> dict[str, list[list[Any]]]:
    """Cada ejercicio con peso: [[gimnasio, [[día, [[kilos, repeticiones, cómo terminó], …], cuál fue la mejor, si fue liviana a propósito], …]], …]. Primero el
    gimnasio donde lo hiciste hace menos, y cada uno de la sesión más antigua a la de ahora."""
    today = a.today.date
    since, soft = (today - timedelta(days=DAYS)).isoformat(), avance.deload_weeks(a.program, today)
    h = progresion.history(a.gym, a.same_gear)
    found: dict[str, dict[str, list[list[Any]]]] = defaultdict(lambda: defaultdict(list))
    for w in sorted(fuerza.without_light(a), key=lambda w: w.start):
        if not since <= w.date <= today.isoformat():
            continue
        routine, resting = progresion.routine_key(w.title), insights.monday(date.fromisoformat(w.date)) in soft
        by: dict[str, list[gym.GymSet]] = defaultdict(list)
        for s in progresion.straight(x for x in w.sets if x.working):
            by[gym.plain(s.exercise) or s.exercise].append(s)
        for key, sets in by.items():
            best = max(range(len(sets)), key=lambda i: (progresion.estimate(sets[i].weight_kg or 0.0, sets[i].reps or 0.0) or 0.0, sets[i].weight_kg or 0.0))
            light = CARE if any(s.cared for s in sets) else REST if resting else 0
            known = routine in h.gyms or routine.startswith(progresion.MADE)
            found[key][h.place(key, routine) if known else f"{LOOSE}«{h.place(key, routine)}»"].append([w.date, [[round(s.weight_kg or 0.0, 2), round(s.reps or 0), _end(s)] for s in sets], best, light])
    out = {}
    for key, places in found.items():
        every = sorted(places.items(), key=lambda p: p[1][-1][0], reverse=True)
        out[key] = [[place, days] for i, (place, days) in enumerate(every) if i == 0 or not place.startswith(LOOSE) or len(days) >= SEEN]
    return out


def row(head: str, story: list[list[Any]] | None) -> str:
    """Un ejercicio de la lista: se abre con un toque y se cierra con el mismo."""
    if not story:
        return f"<li>{head}</li>"
    return f"<li><details class='hi' data-hi='{html.escape(json.dumps(story, ensure_ascii=False, separators=(',', ':')), quote=True)}'><summary>{head}</summary></details></li>"


@dataclass(frozen=True)
class Month:
    first: date
    records: tuple[semana.Record, ...]
    workouts: int

    @property
    def name(self) -> str:
        return NAMES[self.first.month - 1]


def months(a: Analysis) -> list[Month]:
    """Los meses del último año en que superaste algo, del más antiguo al de ahora. Un mes sin récords no se muestra: al empezar en un gimnasio nuevo no hay con
    qué comparar, y parecería que ese mes te fue mal."""
    today, h, found = a.today.date, progresion.history(a.gym, a.same_gear), []
    first = today.replace(day=1)
    for _ in range(MONTHS):
        last = min((first + timedelta(days=32)).replace(day=1) - timedelta(days=1), today)
        if records := semana.strength_records(h, first, last):
            found.append(Month(first, tuple(records), sum(first.isoformat() <= w.date <= last.isoformat() for w in a.gym)))
        first = (first - timedelta(days=1)).replace(day=1)
    return found[::-1]


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def records(a: Analysis, face: Callable[[str], str], images: Mapping[str, str]) -> tuple[str, str]:
    """(«Tus récords», mes a mes; lo que dice la línea antes de abrirla)."""
    found, today = months(a), a.today.date
    if not found:
        return "", ""

    def item(r: semana.Record, late: bool) -> str:
        now, _, before = r.sets.partition(" (antes, ")
        picture = face(gym.safe_image(images.get(gym.plain(r.exercise) or r.exercise)))
        place = f"<i>{html.escape(r.place)}</i>" if r.place else ""
        return (f"<li{' class=rx-late hidden' if late else ''}>{picture}<span><b>{html.escape(r.exercise)}</b><small><i>antes {html.escape(before.rstrip(')'))}</i>{place}</small></span>"
                f"<strong>{html.escape(now)}</strong></li>")

    panels = []
    for i, m in enumerate(found):
        rows = "".join(item(r, n >= FIRST) for n, r in enumerate(m.records))
        more = f"<button type='button' class='rx-all' data-rx-all>Ver los {len(m.records)}</button>" if len(m.records) > FIRST else ""
        panels.append(f"<div data-rx-month{'' if i == len(found) - 1 else ' hidden'}><p class='rx-head'><b>{m.name.capitalize()}{f' {m.first.year}' if m.first.year != today.year else ''}</b>"
                      f"<span>{_plural(len(m.records), 'récord', 'récords')} en {_plural(m.workouts, 'entrenamiento', 'entrenamientos')}</span></p><ul class='rx-list'>{rows}</ul>{more}</div>")
    steps = ("<button type='button' class='rx-go' data-rx-go='-1' aria-label='Mes anterior'></button><button type='button' class='rx-go' data-rx-go='1' aria-label='Mes siguiente' disabled></button>"
             if len(found) > 1 else "")
    return f"<div class='rx' data-rx>{steps}{''.join(panels)}</div>", f"{len(found[-1].records)} en {found[-1].name}"
