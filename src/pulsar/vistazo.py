# Escrito por Matías Hernán
"""Los dibujos de las tarjetas de «Hoy»: Cuerpo, Fitness, Fatiga, Frescura, Fuerza, Fase y Al correr.

Cada dato usa el dibujo que mejor lo explica, y ninguno necesita leer un eje de números:

* un arco, para lo que se mueve dentro de un rango (tu VFC): dónde estás y cuál es tu rango;
* dos lados, para lo que es distinto según el lado (tu Frescura, tu Fase, cómo corres): el cero al medio, un color arriba y otro abajo, y
  en palabras qué significa cada lado;
* un área con su máximo y su mínimo escritos, para lo que sube y baja (tu Fitness);
* una línea sobre tu franja, para lo que tiene un tramo que te conviene (tu Fatiga): azul si baja de ella y rojo si la pasa, como en Frescura;
* columnas, para lo que se va sumando semana a semana (tu fuerza).

Al pasar el dedo por cualquiera de ellos (menos el arco), el número grande de su tarjeta cambia al de ese día: cada dibujo lleva escrito el de
todos (``_reading``) y graficos.js lo muestra. Las explicaciones y los períodos están en los gráficos grandes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import timedelta

from . import avance, charts, progresion
from .analysis import Analysis
from .formats import fmt

DAYS = 42
WEEKS = progresion.TREND_WEEKS  # semanas de «Fuerza»: las mismas con que se calcula su número


# ------------------------------------------------------------------ dibujos


def reach(value: float, low: float, high: float, goal: float | None = None) -> tuple[float, float]:
    """Hasta dónde llega la escala de un rango: tu rango al medio y un poco a cada lado. Un valor muy lejano no la estira sin límite,
    para que tu rango no se achique hasta no verse."""
    span = max(high - low, 1e-6)
    start = max(min(low - span * 0.45, value - span * 0.12), low - span)
    end = min(max(high + span * 0.45, value + span * 0.12), high + span)
    return start, max(end, min(goal + span * 0.15, high + span * 1.7)) if goal is not None else end


def arc(value: float, low: float, high: float, text: str, unit: str, *, bad: int) -> str:
    """Un arco con tu rango al medio y un punto donde estás. ``bad``: el lado que preocupa (−1 abajo, 1 arriba)."""
    start, end = reach(value, low, high)
    cx, cy, radius, gap = 60.0, 58.0, 48.0, 0.035

    def at(v: float) -> float:
        return min(max((v - start) / (end - start), 0.03), 0.97)

    def spot(share: float) -> tuple[float, float]:
        angle = math.pi * (1 - share)
        return cx + radius * math.cos(angle), cy - radius * math.sin(angle)

    def piece(a: float, b: float, css: str, colour: str) -> str:
        (x0, y0), (x1, y1) = spot(a), spot(b)
        return f"<path class='{css}' stroke='{colour}' d='M{x0:.1f},{y0:.1f} A{radius:.0f},{radius:.0f} 0 0 1 {x1:.1f},{y1:.1f}'/>"

    left, right = at(low), at(high)
    out = value < low if bad < 0 else value > high
    x, y = spot(at(value))
    red, grey, mine = charts.resolve("@neg", "dark"), charts.resolve("@muted", "dark"), charts.resolve("@body", "dark")
    return ("<svg class='gl-arc' viewBox='0 0 120 66' fill='none' stroke-width='9' stroke-linecap='round' aria-hidden='true'>"
            + piece(0.0, left - gap, "arc-bad" if bad < 0 else "arc-side", red if bad < 0 else grey)
            + piece(left + gap, right - gap, "arc-mine", mine)
            + piece(right + gap, 1.0, "arc-bad" if bad > 0 else "arc-side", red if bad > 0 else grey)
            + f"<circle class='arc-now{' arc-out' if out else ''}' cx='{x:.1f}' cy='{y:.1f}' r='7' stroke='none' fill='#fff'/>"
            f"<text class='arc-n' x='60' y='55' text-anchor='middle' stroke='none' fill='#999'>{text}<tspan class='arc-u' dx='2'>{unit}</tspan></text></svg>")


def _line(points: Sequence[tuple[float, float]]) -> str:
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)


def _dot(point: tuple[float, float], css: str = "") -> str:
    return f"<i class='gl-dot{css}' style='left:{point[0]:.1f}%;top:{point[1]:.1f}%'></i>"


def _reading(said: Sequence[str], spots: Sequence[tuple[float, str] | None] = (), *, days: int = 1, last: str = "hoy") -> str:
    """La línea que sigue al dedo, con lo que dice cada punto: el número como lo escribe la tarjeta y, si el dibujo es una línea, a qué alto
    va el punto y de qué color (g, b o c: gl-good, gl-bad o gl-calm). ``days``: cuántos días hay entre un punto y el siguiente; ``last``: cómo se llama el último."""
    if not said:
        return ""
    at = " ".join("-" if x is None else f"{x[0]:.1f}{x[1]}" for x in spots)
    return f"<i class='gl-read' data-said='{'|'.join(said)}'{f" data-at='{at}'" if at else ''} data-days='{days}' data-last='{last}'></i>"


def _svg(inside: str) -> str:
    return f"<svg viewBox='0 0 100 100' preserveAspectRatio='none' width='100%' height='90' fill='none' aria-hidden='true'>{inside}</svg>"


def sides(values: Sequence[float | None], up: str, down: str, *, least: float, name: str, digits: int = 0, unit: str = "", calm: float = 0.0,
          said: Sequence[str] = ()) -> str:
    """Arriba del cero, un color; abajo, otro. ``up`` y ``down``: qué quiere decir cada lado, en una palabra. ``least``: lo menos que
    abarca cada lado, para que casi nada se vea como casi nada. ``calm``: hasta dónde se mueve solo; ahí va en gris, porque no es un cambio.
    ``said``: el número de cada día, para leerlo con el dedo."""
    points = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(points) < 3:
        return ""
    least = max(least, calm * 1.25)
    top, bottom = max(max(v for _, v in points), least), min(min(v for _, v in points), -least)
    last, now = len(values) - 1, points[-1][1]

    def xy(i: float, v: float) -> tuple[float, float]:
        return i / last * 100, 17 + (top - v) / (top - bottom) * 66

    def tone(v: float) -> str:
        return "calm" if calm and abs(v) <= calm else "good" if v >= 0 else "bad"

    line, zero, high, low = [xy(i, v) for i, v in points], xy(0, 0)[1], xy(0, calm)[1], xy(0, -calm)[1]
    path = _line(line)
    good, bad = charts.resolve("@pos", "dark"), charts.resolve("@neg", "dark")
    sheet = f"{path} L{line[-1][0]:.1f},{zero:.1f} L{line[0][0]:.1f},{zero:.1f} Z"
    parts = "".join(
        f"<clipPath id='gl-{name}-{side}'><rect x='0' y='{y:.1f}' width='100' height='{height:.1f}'/></clipPath><g clip-path='url(#gl-{name}-{side})'>"
        f"<path class='gl-fill {side}' fill='{colour}' opacity='.26' d='{sheet}'/><path class='gl-line {side}' stroke='{colour}' stroke-width='2.5' d='{path}'/></g>"
        for side, colour, y, height in (("gl-good", good, 0.0, high), ("gl-bad", bad, low, 100 - low)))
    if calm:
        parts += (f"<clipPath id='gl-{name}-gl-calm'><rect x='0' y='{high:.1f}' width='100' height='{low - high:.1f}'/></clipPath>"
                  f"<rect class='gl-still' x='0' y='{high:.1f}' width='100' height='{low - high:.1f}' fill='#777' opacity='.2'/>"
                  f"<g clip-path='url(#gl-{name}-gl-calm)'><path class='gl-line gl-calm' stroke='#999' stroke-width='2.5' d='{path}'/></g>")
    return (_svg(parts + f"<line class='gl-zero' x1='0' x2='100' y1='{zero:.1f}' y2='{zero:.1f}' stroke='#777' stroke-width='1'/>")
            + _reading(said, [None if v is None else (xy(i, v)[1], tone(v)[0]) for i, v in enumerate(values)]) + _dot(line[-1], f" gl-{tone(now)}")
            + f"<u class='gl-word gl-top'>{up}</u><u class='gl-word gl-low'>{down}</u>"
            + "".join(f"<u class='gl-tick' style='top:{xy(0, v)[1]:.1f}%'>{fmt(v, digits, signed=True)}{unit}</u>"
                      for v in (max(v for _, v in points), min(v for _, v in points)) if abs(xy(0, v)[1] - zero) > 14)
            + f"<u class='gl-tick' style='top:{zero:.1f}%'>{'igual' if calm else '0'}</u>")


def area(values: Sequence[float | None], token: str, *, least: float, said: Sequence[str] = ()) -> str:
    """Una línea con su área y, a la derecha, su máximo y su mínimo. ``least``: el cambio más chico que llena el alto. ``said``: como en ``sides``."""
    points = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(points) < 3:
        return ""
    low, high = min(v for _, v in points), max(v for _, v in points)
    middle, span = (low + high) / 2, max(high - low, least)
    last = len(values) - 1

    def xy(i: float, v: float) -> tuple[float, float]:
        return i / last * 100, 48 - (v - middle) / span * 74

    line, plain, shade = [xy(i, v) for i, v in points], charts.resolve(token, "dark"), f"gl-{token.lstrip('@')}"
    path, (top, bottom) = _line(line), (xy(0, high)[1], xy(0, low)[1])
    grid = "".join(f"<line class='gl-grid' x1='0' x2='100' y1='{y:.1f}' y2='{y:.1f}' stroke='#777' stroke-width='1' opacity='.35'/>" for y in (top, bottom))
    words = [f"<u class='gl-tick' style='top:{top:.1f}%'>{fmt(high, 0)}</u>"]
    if bottom - top > 18:  # si casi no se movió, un solo número: dos se tapan
        words.append(f"<u class='gl-tick' style='top:{bottom:.1f}%'>{fmt(low, 0)}</u>")
    return (_svg(f"<defs><linearGradient id='{shade}' x1='0' y1='0' x2='0' y2='1'><stop class='gl-stop' offset='0' stop-color='{plain}' stop-opacity='.5'/>"
                 f"<stop class='gl-stop' offset='1' stop-color='{plain}' stop-opacity='.03'/></linearGradient></defs>{grid}"
                 f"<path fill='url(#{shade})' d='{path} L{line[-1][0]:.1f},100 L{line[0][0]:.1f},100 Z'/>"
                 f"<path class='gl-line' stroke='{plain}' stroke-width='2.5' d='{path}'/>")
            + _reading(said, [None if v is None else (xy(i, v)[1], "") for i, v in enumerate(values)]) + _dot(line[-1]) + "".join(words))


def band(values: Sequence[float], limits: Sequence[tuple[float, float]], *, name: str, said: Sequence[str] = ()) -> str:
    """Una línea sobre su franja, que se mueve contigo. A la derecha, dónde empieza y dónde termina hoy. ``said``: como en ``sides``."""
    if len(values) < 3:
        return ""
    lows, highs = [x for x, _ in limits], [x for _, x in limits]
    top, bottom, last = max(*values, *highs), min(*values, *lows), len(values) - 1
    span = max(top - bottom, 1e-6)

    def xy(i: float, v: float) -> tuple[float, float]:
        return i / last * 100, 8 + (top - v) / span * 84

    line, over, under = ([xy(i, v) for i, v in enumerate(x)] for x in (values, highs, lows))
    path, roof, floor = _line(line), _line(over), _line(under)
    good, bad, blue = (charts.resolve(x, "dark") for x in ("@pos", "@neg", "@ctl"))
    back = " ".join(f"L{x:.1f},{y:.1f}" for x, y in reversed(line))
    outside = "".join(
        f"<clipPath id='gl-{name}-{side}'><path d='{edge} L100,{end} L0,{end} Z'/></clipPath><g clip-path='url(#gl-{name}-{side})'>"
        f"<path class='gl-fill {side}' fill='{colour}' opacity='.26' d='{edge} {back} Z'/><path class='gl-line {side}' stroke='{colour}' stroke-width='2.5' d='{path}'/></g>"
        for side, colour, edge, end in (("gl-good", good, floor, 100), ("gl-bad", bad, roof, 0)))
    tones = ["bad" if v > high else "good" if v < low else "" for v, low, high in zip(values, lows, highs, strict=True)]
    ticks = [(over[-1][1], highs[-1]), (under[-1][1], lows[-1])]
    return (_svg(f"<path class='gl-band' fill='{blue}' opacity='.2' d='{roof} {' '.join(f'L{x:.1f},{y:.1f}' for x, y in reversed(under))} Z'/>"
                 f"<path class='gl-line' stroke='{charts.resolve('@atl', 'dark')}' stroke-width='2.5' d='{path}'/>{outside}")
            + _reading(said, [(y, tone[:1]) for (_, y), tone in zip(line, tones, strict=True)]) + _dot(line[-1], f" gl-{tones[-1]}" if tones[-1] else "")
            + "".join(f"<u class='gl-tick' style='top:{y:.1f}%'>{fmt(v, 0)}</u>" for y, v in ticks))


def columns(values: Sequence[float], *, least: float, labels: Sequence[str] = (), said: Sequence[str] = (), last: str = "hoy") -> str:
    """Una columna por semana, desde cero; la última, más viva y con su valor. ``labels``: lo que va sobre cada una. ``said``: como en ``sides``;
    ``last``: cómo se llama la última."""
    if len(values) < 3 or not any(values):
        return ""
    top, bottom = max(max(values), least if max(values) > 0 else 0.0, 0.0), min(min(values), 0.0)
    if bottom < 0:
        bottom = min(bottom, -least)
    zero = top / (top - bottom) * 100
    items = []
    for i, v in enumerate(values):
        height = max(abs(v) / (top - bottom) * 100, 2.5)
        place = f"bottom:{100 - zero:.1f}%" if v >= 0 else f"top:{zero:.1f}%"
        text = f"<u>{labels[i]}</u>" if i < len(labels) and labels[i] else ""
        items.append(f"<span><i class='{'gl-last ' if i == len(values) - 1 else ''}{'gl-under' if v < 0 else ''}' style='height:{height:.1f}%;{place}'>{text}</i></span>")
    return f"<span class='gl-cols'>{''.join(items)}</span>{_reading(said, days=7, last=last)}"


# ------------------------------------------------------------------ datos


def recent(a: Analysis, attr: str) -> list[float | None]:
    """Un valor por día, de las últimas 6 semanas hasta hoy."""
    return [getattr(d, attr) for d in a.days[-DAYS:]]


def strength_steps(a: Analysis) -> list[float]:
    """Cuánto has sumado de fuerza, en %, semana a semana: se acumula el mismo cambio que muestra «Fuerza», visto cada 7 días. La última termina
    en el número de hoy, para que la tarjeta no diga dos cosas."""
    total, out = 0.0, []
    for back in range((WEEKS - 1) * 7, -1, -7):
        day = a.today.date - timedelta(days=back)
        found = avance.strength(a, day)
        if found is None:
            if out:
                return []
            continue
        total += found.rate / WEEKS  # el cambio es de 6 semanas
        out.append(total)
    now = avance.strength(a)
    return [x - total + now.change for x in out] if now else []
