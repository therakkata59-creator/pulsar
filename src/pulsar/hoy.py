# Escrito por Matías Hernán
"""Lo primero de Hoy: qué te toca, de un vistazo.

Dos tarjetas con el mismo estilo. Si hoy corres (carrera_vista.hero): los kilómetros en grande y un dibujo, que es el pulso que tienes que
mantener o, si la sesión tiene tramos, su forma. Si toca gimnasio (``gym_card``): las imágenes de tus ejercicios. Con las dos cosas el mismo
día, el gimnasio va en una línea al final (``also``).

La rutina que sigue puede cambiar sin volver a pedir la página: al elegir otro gimnasio, omitirla o reordenar. Por eso Gimnasio lleva una
plantilla por rutina (``template``) y graficos.js pone aquí la que corresponde.
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from . import coach, gym, molestia, progresion, resfrio
from .analysis import Analysis
from .formats import fmt, fmt_long

SHOWN = 5  # imágenes que caben en una fila
SMALL_WORDS = frozenset("de del la el los las al a con en y para por un una the of with to on".split())


def _esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def _svg(path: str) -> str:
    return (f"<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round' "
            f"aria-hidden='true'>{path}</svg>")


GYM = _svg("<path d='M7 7v10M17 7v10M4 9.5v5M20 9.5v5M7 12h10'/>")
MOON = _svg("<path d='M19 14.5A7.5 7.5 0 1 1 9.5 5a6 6 0 0 0 9.5 9.5z'/>")
MOVED = _svg("<path d='M4 9h13l-3.5-3.5M20 15H7l3.5 3.5'/>")


def today_word(day: date) -> str:
    """«Hoy». Si la página se armó otro día, el teléfono pone cuál (graficos.js)."""
    return f"<span data-td-day='{day.isoformat()}'>Hoy</span>"


# ------------------------------------------------------------------ tu rutina de gimnasio


@dataclass(frozen=True)
class Routine:
    key: str
    name: str
    said: str  # «6 ejercicios en 50 min»
    pictures: str  # la fila de imágenes, ya armada
    care: str = ""  # por qué hoy baja: un resfrío o la zona que cuidas, si esta rutina la toca
    planned: bool = False  # la pusiste tú en tu semana para hoy: no cambia con la que sigue


def _words(name: str) -> list[str]:
    return [w for w in re.sub(r"\([^)]*\)|[^\w\s-]", " ", name).split() if w.lower() not in SMALL_WORDS]


def labels(names: Sequence[str]) -> list[str]:
    """Un nombre corto para cada ejercicio: «Remo Inclinado (Barra)» es «Remo». Si dos partirían igual, lo que los distingue."""
    words = [_words(n) or [n] for n in names]
    out = []
    for i, w in enumerate(words):
        alike = [x for j, x in enumerate(words) if j != i and x[0].lower() == w[0].lower()]
        if alike and len(w) > 1:
            known = {y.lower() for x in alike for y in x}
            text = next((y for y in w[1:] if len(y) > 2 and y.lower() not in known), f"{w[0]} {w[1]}")
        else:
            text = f"{w[0]} {w[1].lower()}" if len(w) > 1 and len(w[0]) <= 4 and len(w[0]) + len(w[1]) <= 11 else w[0]
        out.append(text[:1].upper() + text[1:])
    return out


def routine(a: Analysis, plan: progresion.RoutinePlan, name: str, pictures: Mapping[str, str], face: Callable[[str], str]) -> Routine:
    """Lo que Hoy muestra de una rutina. ``face``: cómo se dibuja la imagen de un ejercicio."""
    found = [e.exercise for e in plan.exercises if not e.skipped and e.action != "pausa"]
    said = f"{len(found)} ejercicio{'s' if len(found) != 1 else ''}" + (f" en {fmt(max(round(plan.minutes / 5) * 5, 5), 0)} min" if plan.minutes else "")
    image = {x: gym.safe_image(pictures.get(gym.plain(x) or x)) for x in found}
    seen = found
    if len(found) > SHOWN:  # no caben todos: primero los que tienen imagen, en su orden
        first = sorted(range(len(found)), key=lambda i: not image[found[i]])[:SHOWN - 1]
        seen = [found[i] for i in sorted(first)]
    items = "".join(f"<span>{face(image[x])}<small>{_esc(label)}</small></span>" for x, label in zip(seen, labels(seen)))
    more = f"<span><b>+{len(found) - len(seen)}</b><small>más</small></span>" if len(found) > len(seen) else ""
    return Routine(plan.key, name, said, items + more, _care(a, {e.care for e in plan.exercises if not e.skipped}))


def template(r: Routine) -> str:
    return f"<template data-td-of='{_esc(r.key)}' data-n='{_esc(r.name)}' data-s='{_esc(r.said)}'><div>{r.pictures}</div><div>{r.care}</div></template>"


def _go(r: Routine | None) -> str:
    return "data-goto='proxima-sesion'" + (f" data-plan-go='{_esc(r.key)}'{' data-td-plan' if r.planned else ''}" if r else "")


def also(r: Routine | None, text: str) -> str:
    """El gimnasio en una línea, cuando lo primero de hoy es otra cosa. ``text``: qué decir si todavía no eliges rutina."""
    if not text:
        return ""
    said = f"<b>También: <span data-td-n>{_esc(r.name)}</span></b><small data-td-s>{_esc(r.said)}</small>" if r else f"<b>{_esc(text)}</b>"
    return f"<button type='button' class='td-also' {_go(r)}><span class='td-ico is-gym'>{GYM}</span><span>{said}</span></button>"


# ------------------------------------------------------------------ la frase que acompaña


def line(icon: str, text: str, css: str = "") -> str:
    return f"<p class='td-why{css}'>{icon}<span>{_esc(text)}</span></p>"


def _care(a: Analysis, lowered: set[str]) -> str:
    """Lo que hoy baja los pesos de una rutina. ``lowered``: por qué baja cada ejercicio (molestia.adapt); si ninguno, no se dice nada."""
    today, out = a.today.date, []
    cold, x = resfrio.current(a), molestia.current(a)
    if cold is not None and resfrio.NAME in lowered and 0 < (step := cold.step(today)) < resfrio.LAST:
        out.append(line(resfrio.ICON, f"Resfrío: {resfrio.pct(step)} del peso y una serie menos"))
    if x is not None and x.name in lowered and (step := x.walk(today)[0]) < molestia.LAST:
        out.append(line(molestia.ICON, f"Cuidando {x.name}: " + (f"{round(molestia.STEPS[step] * 100)}% del peso" if step else "esa zona descansa")))
    return "".join(out)


CALM = {said for said, _, _ in coach.TODAY.values()} | {"Buen día para entrenar"}  # titulares que no advierten nada más


def _status(care: str, r: coach.Reading) -> str:
    """Cómo amaneciste, en una línea. Si hay algo que tener en cuenta, también por qué."""
    careful = r.headline not in CALM
    why = f"<p class='td-more'>{_esc(r.summary)}</p>" if careful or r.warming_up else ""
    aside = "" if careful else f" data-td-calm{' hidden' if care else ''}"  # si hoy bajas pesos, «Puedes entrenar normal» no viene al caso
    return f"<div class='td-care' data-td-c>{care}</div><div class='td-care'{aside}>{line('<i></i>', r.headline, '' if careful else ' is-good')}{why}</div>"


def gym_card(a: Analysis | None, r: coach.Reading, x: Routine | None, text: str) -> str:
    """Hoy toca gimnasio, o nada en particular. ``text``: el botón si todavía no hay una rutina puesta («Elegir mi rutina»)."""
    title, lead, rest = r.headline, r.summary, r.scale >= 3
    if a is not None and (cold := resfrio.current(a)) is not None and cold.step(r.day) == 0:
        title, lead, rest = "Hoy, descanso", "Con fiebre o malestar no se entrena. Vuelves después de pasar un día entero sin eso.", True
    if x is None or rest or a is None:  # lo primero es cómo estás; la rutina, si hay, queda a mano
        word = f"Ver mi sesión: <span data-td-n>{_esc(x.name)}</span>" if x else _esc(text)
        button = f"<button type='button' class='cta{' calm' if rest else ''}' {_go(x)}>{word}</button>" if word else ""
        when = fmt_long(r.day) if title.startswith("Hoy") else today_word(r.day)  # «Hoy» no se dice dos veces
        return (f"<section class='card today td' aria-labelledby=\"hoy-titulo\"><p class='eyebrow'>{when}</p>"
                f"<h2 id=\"hoy-titulo\">{_esc(title)}</h2><p class='lead'>{_esc(lead)}</p>{button}</section>")
    return (f"<section class='card today td' aria-labelledby=\"hoy-titulo\"><div class='td-head'><span class='td-ico is-gym'>{GYM}</span><div>"
            f"<p class='eyebrow'>{today_word(r.day)} · <span data-td-s>{_esc(x.said)}</span></p><h2 id=\"hoy-titulo\" data-td-n>{_esc(x.name)}</h2></div></div>"
            f"<div class='td-pics' data-td-p aria-hidden='true'>{x.pictures}</div>{_status(x.care, r)}"
            f"<button type='button' class='cta' {_go(x)}>Ver mi sesión</button></section>")


# ------------------------------------------------------------------ si hoy corres


def pulse(low: int, high: int) -> str:
    """El pulso que tienes que mantener: tu franja, entre lo más tranquilo y lo más exigente."""
    span = max(high - low, 10)
    start, end = low - span * 1.15, high + span * 0.7

    def spot(v: float) -> str:
        angle = math.pi * (v - start) / (end - start)
        return f"{60 - 48 * math.cos(angle):.1f} {56 - 48 * math.sin(angle):.1f}"

    def piece(u: float, v: float, css: str) -> str:
        return f"<path class='{css}' d='M{spot(u)}A48 48 0 0 1 {spot(v)}'/>"

    gap = (end - start) * 0.075
    return ("<svg class='td-arc' viewBox='0 0 120 68' fill='none' stroke='#8b9199' stroke-width='9' stroke-linecap='round' role='img' "
            f"aria-label='Mantén el pulso entre {low} y {high}'>{piece(start, low - gap, 'td-side')}{piece(high + gap, end, 'td-side')}{piece(low, high, 'td-band')}"
            f"<text x='60' y='50' text-anchor='middle' stroke='none'>{low}–{high}</text><text class='td-u' x='60' y='63' text-anchor='middle' stroke='none'>tu pulso</text></svg>")


def rest(day: date, ahead: str, below: str = "") -> str:
    """Tu plan de carrera no pide nada hoy. ``ahead``: lo que viene."""
    return (f"<section class='card today td' aria-labelledby=\"hoy-titulo\"><div class='td-run'><div><p class='eyebrow'>{today_word(day)}</p>"
            f"<h2 id=\"hoy-titulo\">Descansas</h2><p class='td-time'>{_esc(ahead)}</p></div><span class='td-ico is-rest'>{MOON}</span></div>{below}</section>")
