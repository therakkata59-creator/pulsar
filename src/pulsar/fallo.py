# Escrito por Matías Hernán
"""Qué tan cerca del fallo terminan tus series, contra lo que pide Pulsar.

Pide dejar 1 o 2 repeticiones guardadas, y que solo la última serie de un ejercicio de un músculo pueda llegar al fallo: eso nunca se cuenta como
pasarse, ni tampoco las que pidió llevar hasta ahí una prueba de 4 semanas (prueba.py). Hay series que pide hacer fáciles: semanas de descarga, mañanas malas,
volver después de una pausa, cuidar una zona y el ejercicio de tu foco de fuerza. Ahí dejar 3 o más es cumplir. Se cuenta igual que en el resto de la app:
al fallo es RPE 9,5 o más.
"""

from __future__ import annotations

import html
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from . import avance, entreno, gym, insights, progresion, prueba
from .analysis import Analysis
from .formats import fmt

DAYS = 28
ENOUGH = 20  # series anotadas para decir algo
LOGGED = 0.6  # y qué parte de todas tiene que tener su RPE
MANY, SOME = 0.25, 0.1  # qué parte al fallo sin que se pida ya es mucho, o casi nada
SPARE = 0.4  # y qué parte con 3 o más guardadas, de las que tocaba acercar al fallo
OFTEN = (3, 1 / 3)  # para nombrar un ejercicio: cuántas al fallo sin que se pida, y qué parte de sus series
SHOWN = 4


@dataclass(frozen=True)
class Near:
    left: tuple[int, int, int, int]  # series en que te quedaban 3 o más, 2, 1 o ninguna
    asked: int  # al fallo, de las que Pulsar deja llevar hasta ahí
    easy: int  # con 3 o más guardadas, de las que pidió hacer fáciles
    due: int  # en las que tocaba acercarse al fallo
    often: tuple[tuple[str, int, int], ...]  # (ejercicio, al fallo sin que se pida, series): donde más pasa

    @property
    def total(self) -> int:
        return sum(self.left)

    @property
    def over(self) -> float:
        """Qué parte llegó al fallo sin que se pidiera."""
        return (self.left[3] - self.asked) / self.total


def near(a: Analysis) -> Near | None:
    """None si en 4 semanas hay pocas series con su RPE."""
    today, soft = a.today.date, avance.deload_weeks(a.program, a.today.date)
    since, left, asked, easy, due, blank = today - timedelta(days=DAYS - 1), [0] * 4, 0, 0, 0, 0
    found: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # ejercicio -> (al fallo sin que se pida, series)
    before: dict[str, date] = {}  # la última vez que hiciste cada ejercicio
    for w in a.gym:
        day, seen = date.fromisoformat(w.date), dict(before)
        before.update((s.exercise, day) for s in w.sets if s.working)
        if not since <= day <= today:
            continue
        light = insights.monday(day) in soft
        hard = {id(s) for s in entreno.pushed(a, w, light)}
        tired, trial = entreno.drained(a, day), prueba.to_failure(a, day)
        by_exercise: dict[str, list[gym.GymSet]] = defaultdict(list)
        for s in w.sets:
            if s.working and not s.duration_s:
                by_exercise[s.exercise].append(s)
        for name, sets in by_exercise.items():
            single = not progresion.compound(name, sets[0].muscle)
            slow = tired or name in seen and (day - seen[name]).days >= entreno.LONG_GAP  # ese día tocaba aflojar, o retomarlo sin apurarse
            for i, s in enumerate(sets):
                if s.to_failure:
                    fine = id(s) in hard and single and (i == len(sets) - 1 or trial and i == 0)
                    left[3] += 1
                    asked += fine
                    found[name][0] += not fine
                elif s.rpe is None:
                    blank += 1
                    continue
                else:
                    at = 2 if s.rpe > 8 else 1 if s.rpe > 7 else 0
                    left[at] += 1
                    easy += at == 0 and (slow or id(s) not in hard)
                due += id(s) in hard and not slow
                found[name][1] += 1
    total = sum(left)
    if total < ENOUGH or total < (total + blank) * LOGGED:
        return None
    often = sorted(((name, n, every) for name, (n, every) in found.items() if n >= OFTEN[0] and n >= every * OFTEN[1]), key=lambda x: (-x[1], x[2], x[0]))
    return Near(tuple(left), asked, easy, due, tuple(often[:SHOWN]))


def said(x: Near) -> str:
    """Una sola idea: si te pasas, si te guardas de más o si vas bien."""
    if x.over >= SOME:
        lead = f"El {fmt(x.over * 100, 0)}% llegó al fallo sin que te lo pidiera."
        why = "creces parecido, las que siguen te salen mejor y te recuperas antes."
        return f"{lead} Deja 1 o 2 repeticiones guardadas: {why}" if x.over >= MANY else f"La mayoría queda como te pido. {lead} Con 1 o 2 guardadas {why}"
    if x.left[0] - x.easy >= max(x.due, 1) * SPARE:
        return "En muchas te quedaban 3 o más repeticiones. Acércate un poco más al fallo: que te queden 1 o 2."
    return "Casi todas quedan como te pido."


def card(x: Near | None, face: Callable[[str], str], pictures: Mapping[str, str]) -> str:
    """Cuatro columnas, de lejos a cerca del fallo: en verde lo que pide Pulsar."""
    if x is None:
        return ""
    top, names, over, spare = max(x.left), ("3 o más", "2", "1", "Al fallo"), x.left[3] - x.asked, x.left[0] - x.easy
    parts = ([("igual", spare), ("bien", x.easy)], [("bien", x.left[1])], [("bien", x.left[2])], [("ojo", over), ("bien", x.asked)])
    cells = "".join(
        f"<div class='tc-up' style='--c:{at}'><b>{fmt(n / x.total * 100, 0)}%</b>{''.join(f'<i class=\'t-{tone}\' style=\'--h:{k / top:.3f}\'></i>' for tone, k in stack if k)}</div>"
        f"<span style='--c:{at}'>{name}</span>" for at, (name, n, stack) in enumerate(zip(names, x.left, parts), 1))
    spoken = "; ".join(f"{name}: {fmt(n / x.total * 100, 0)}%" for name, n in zip(("Te quedaban 3 o más", "Te quedaban 2", "Te quedaba 1", "Al fallo"), x.left))
    rows = "".join(f"<li>{face(gym.safe_image(pictures.get(gym.plain(name) or name)))}<span>{html.escape(name)}<small>{n} de {every} series</small></span></li>" for name, n, every in x.often)
    often = f"<h5>Dónde llegas sin que te lo pida</h5><ul class='ex-named'>{rows}</ul>" if rows and x.over >= SOME else ""
    key = "<li class='t-bien'>Como te pido</li>" + ("<li class='t-ojo'>Al fallo sin que te lo pida</li>" if over else "") + ("<li class='t-igual'>Te sobraban</li>" if spare else "")
    fine = " ".join([*(["En los ejercicios de un solo músculo, la última serie sí puede llegar al fallo."] if x.asked else []),
                     *(["Las que te pido hacer fáciles también van en verde."] if x.easy else [])])
    return (f"<section class='ef-near'><h4>¿Qué tan cerca del fallo llegas?</h4><p class='sub'>Cuántas repeticiones te quedaban en tus {x.total} series de 4 semanas</p>"
            f"<div class='tc-cols' role='img' aria-label='{html.escape(spoken, quote=True)}' style='--n:4'>{cells}</div><ul class='ef-key'>{key}</ul>"
            f"<p class='ef-say'>{said(x)}</p>{often}" + (f"<p class='fine'>{fine}</p>" if fine else "") + "</section>")
