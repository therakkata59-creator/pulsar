# Escrito por Matías Hernán
"""El gráfico que te cuenta tu salida: tu ritmo y tu pulso de principio a fin, con lo que pasó escrito encima.

No decide nada por su cuenta: dice sobre la curva lo mismo que «Lo que pasó» (kilometros.py), con los mismos números. Se escribe una sola cosa del ritmo
(cómo partiste y cómo terminaste, si fuiste parejo o cuáles fueron tu kilómetro más rápido y el más lento) y una del pulso. Las pausas largas van
marcadas debajo, porque explican un bajón. Más abajo van el terreno, tu pulso y los números de cada kilómetro. Una sesión con series medidas no lleva curva sino su huella (huella.py).

Las líneas se dibujan en un cuadro de 100 × 100 que se estira; los textos van aparte, en su tamaño, para que se lean igual en cualquier pantalla.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

from . import huella, kilometros
from .formats import fmt
from .kilometros import Run, clock

SPREAD = 70.0  # segundos por km entre arriba y abajo, por lo menos: un ritmo parejo se ve parejo
FASTEST, SLOWEST = 0.78, 1.25  # más allá de esto, contra tu ritmo típico, es un salto del GPS o caminar: no achata el resto
BEATS = 30.0  # lo mismo para el pulso
TICKS = (10, 15, 20, 30, 60, 120, 300)  # cada cuántos segundos por km va una línea
APART = 30.0  # en % del ancho: dos textos más juntos que esto se tapan
HILLS, HILLY = 10.0, 20.0  # metros: con menos diferencia de altura no se dibuja el terreno; y lo que ocupa todo el alto, por lo menos
BLOCKS, STEPS = 8, (1, 2, 3, 4, 5, 6, 8, 10, 15)  # cuántas columnas de números caben, y de a cuántos kilómetros va cada una
TAIL = 0.6  # un pedazo final más corto que esta parte de una columna no lleva la suya
STOP_S, WALK_S = 45, 30  # desde cuánto se escribe bajo la curva una pausa, y un rato caminando (ese sí se ve en el ritmo)
LETTER, WIDE = 6.3, 270.0  # píxeles: lo que ocupa una letra y el ancho del dibujo en un teléfono
PULSE_H, BRIEF_H = 78.0, 58.0  # alto del pulso, en píxeles (pulsar.css): en «Por km» y en Hoy


@dataclass(frozen=True)
class Mark:
    """Una parte de la curva pintada, con su ritmo escrito arriba."""

    start: float  # km
    end: float
    tone: str  # calido | frio | bien
    value: str
    word: str
    dot: bool = False  # un punto sobre la curva en vez de pintar debajo
    means: str = ""  # qué quiere decir el color, para la línea de abajo


def _between(points: Sequence[tuple[float, float]], a: float, b: float) -> list[tuple[float, float]]:
    """Los puntos entre dos kilómetros, con las puntas calculadas para que el borde quede derecho."""
    def at(x: float) -> float:
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x0 <= x <= x1:
                return y0 + (y1 - y0) * (x - x0) / ((x1 - x0) or 1.0)
        return points[0][1] if x < points[0][0] else points[-1][1]

    return [(a, at(a)), *((x, y) for x, y in points if a < x < b), (b, at(b))]


def _marks(r: Run) -> list[Mark]:
    """Lo que la curva dice del ritmo."""
    full = kilometros._full(r.kms)
    if r.kind == "fuerte":
        hard = [k for k in full if k.grade == "top"]
        best = min(hard, key=lambda k: k.flat, default=None)
        return [Mark(k.n - 1, k.n, "calido", clock(k.flat) if k is best else "", "tu km más rápido" if k is best else "", means="Tus kilómetros rápidos") for k in hard]
    ends = kilometros._ends(r.kms, 3)
    if ends:
        n, change = max(1, len(full) // 3), ends[1] / ends[0] - 1
        early = kilometros._too_fast_early(r.kind, r.kms)
        if early or change >= kilometros.LOST or change <= -0.02:
            last = [k.hr for k in full[-n:] if k.hr]
            high = r.kind == "suave" and r.ceiling and last and sum(last) / len(last) > r.ceiling + kilometros.MARGIN
            tones = ("calido", "frio") if early else ("frio", "calido" if change > 0 or high else "bien")
            many = f"{n} km" if n > 1 else "km"
            first, end = (f"Primeros {many}", f"Últimos {many}") if n > 1 else ("Primer km", "Último km")
            told = ("más rápido de lo que convenía", "para comparar") if early else ("para comparar", "se te fue el ritmo" if change > 0 else "más rápido, pero sobre tu pulso suave" if high else "más rápido que al partir")
            return [Mark(full[0].n - 1, full[n - 1].n, tones[0], clock(ends[0]), "partiste", means=f"{first}: {told[0]}"),
                    Mark(full[-n].n - 1, full[-1].n, tones[1], clock(ends[1]), "terminaste", means=f"{end}: {told[1]}")]
    if len(full) >= 2 and kilometros._uneven(r.kms, r.typical) > kilometros.UNEVEN:
        fast, slow = min(full, key=lambda k: k.flat), max(full, key=lambda k: k.flat)
        return sorted((Mark(k.n - 0.5, k.n - 0.5, tone, clock(k.flat), word, True) for k, tone, word in ((fast, "frio", "tu km más rápido"), (slow, "calido", "tu km más lento"))),
                      key=lambda m: m.start)
    return [Mark(0, 0, "bien", clock(r.typical), "parejo de principio a fin", means="Tu ritmo de esta salida: casi todo quedó dentro")] if len(full) >= 2 else []


def _note(r: Run, beats: Sequence[tuple[float, float]]) -> tuple[int | None, str]:
    """Lo que la curva dice del pulso: (en qué punto, qué)."""
    if not beats:
        return None, ""
    values, top = [h for _, h in beats], r.ceiling

    def since(limit: float) -> int | None:  # desde dónde te quedaste ahí arriba: el resto de la salida, en su mayoría
        for i, h in enumerate(values):
            rest = values[i:]
            if h >= limit and len(rest) >= 4 and sum(x >= limit - 1 for x in rest) >= len(rest) * 0.7:
                return i
        return None

    over = top and any(kilometros._over(k, top) > kilometros.MARGIN for k in r.kms if k.hr)  # la misma cuenta de «Lo que pasó»: por kilómetro
    if over and (i := since(top + kilometros.MARGIN + 0.5)) is not None:
        return i, "desde aquí, sobre\ntu pulso suave"
    if any(f.title == "Tu pulso se despegó del ritmo" for f in r.findings) and (km := kilometros._unhitched(r.kms)):
        return next((i for i, (x, _) in enumerate(beats) if x >= km - 1), len(beats) - 1), "desde aquí, el mismo\nritmo te costó más"
    if top and (i := since(top - 1.5)) is not None:
        return i, "desde aquí, en el tope\nde tu pulso suave"
    peak = max(range(len(values)), key=values.__getitem__)
    if top and values[peak] <= top + kilometros.MARGIN:
        always = (r.peak or values[peak]) <= top + kilometros.MARGIN  # la curva suaviza los segundos en que te pasaste
        return None, f"{'siempre' if always else 'casi siempre'} dentro de tu pulso suave"
    return peak, "aquí, tu pulso más alto"  # el número va en el título: el de la curva está suavizado y es algo menor


def _lines(low: float, high: float) -> list[int]:
    """Las líneas de ritmo: tres o menos, en números redondos."""
    for step in TICKS:
        found = [v for v in range(int(low // step + 1) * step, int(high) + 1, step) if low + 4 <= v <= high - 4]
        if len(found) <= 3:
            return found
    return []


def _columns(r: Run) -> list[list[kilometros.Km]]:
    """Los kilómetros de cada columna de números: de a uno o, en una salida larga, de a dos, tres…"""
    kms = [k for k in r.kms if k.length >= 0.5] or list(r.kms)
    step = next((s for s in STEPS if len(kms) / s <= BLOCKS), 20)
    out = [kms[i:i + step] for i in range(0, len(kms), step)]
    if len(out) > 1 and sum(k.length for k in out[-1]) < step * TAIL:
        out[-2:] = [out[-2] + out[-1]]
    return out


def _mean(kms: Sequence[kilometros.Km], of) -> float | None:  # noqa: ANN001
    known = [(v, k.length) for k in kms if (v := of(k)) is not None]
    return sum(v * n for v, n in known) / sum(n for _, n in known) if known else None


def _numbers(columns: Sequence[Sequence[kilometros.Km]], px, brief: bool = False) -> str:  # noqa: ANN001
    """Una fila por medida, bajo la curva: el ritmo de verdad (el que marcó el reloj), el pulso y los pasos por minuto."""
    places = [px((c[0].n - 1 + c[-1].n - 1 + c[-1].length) / 2) for c in columns]
    rows = [("km", [f"{c[0].n}" if len(c) == 1 else f"{c[0].n}–{c[-1].n}" for c in columns]),
            ("ritmo", [clock(_mean(c, lambda k: k.pace) or 0) for c in columns])]
    for name, of in () if brief else (("pulso", lambda k: k.hr), ("pasos", lambda k: k.cadence)):
        found = [_mean(c, of) for c in columns]
        if any(found):
            rows.append((name, [fmt(v, 0) if v else "–" for v in found]))
    return "".join(f"<p class='cv-row is-{name}'>" + "".join(f"<span style='left:{x:.1f}%'>{v}</span>" for x, v in zip(places, values)) + f"<small>{name}</small></p>" for name, values in rows)


def _terrain(r: Run, px) -> str:  # noqa: ANN001
    """El terreno: explica por qué un kilómetro costó más. Nada si fue plano."""
    heights = [(px(s.km), s.alt) for s in r.film if s.alt is not None]
    if len(heights) < 8:
        return ""
    low, high = min(h for _, h in heights), max(h for _, h in heights)
    if high - low < HILLS:
        return ""
    tall = max(high - low, HILLY)
    line = [(x, 96 - (h - low) / tall * 88) for x, h in heights]
    line = [(0.0, line[0][1]), *line, (100.0, line[-1][1])]
    said = f"subiste {fmt(r.climbed, 0)} m en total" if r.climbed else f"{fmt(high - low, 0)} m entre lo más bajo y lo más alto"
    return (f"<p class='cv-title' aria-hidden='true'>El terreno<span>{said}</span></p><div class='cv-plot cv-hills' aria-hidden='true'><svg viewBox='0 0 100 100' preserveAspectRatio='none'>"
            f"<polygon points='0,100 {_path(line)} 100,100'/><polyline points='{_path(line)}'/></svg></div>")


def _spread(xs: Sequence[float], low: float, high: float) -> list[float]:
    """Dónde va cada texto: sobre su marca, sin salirse ni taparse."""
    out = [min(max(x, low), high) for x in xs]
    if len(out) == 2 and out[1] - out[0] < APART:
        middle = min(max(sum(out) / 2, low + APART / 2), high - APART / 2)
        out = [middle - APART / 2, middle + APART / 2]
    return out


def _path(points: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def _halts(r: Run, total: float) -> str:
    """Las pausas más largas, bajo la curva: explican un bajón."""
    found: list[tuple[float, str]] = []
    for h in sorted(r.halts, key=lambda h: -h.seconds * (2 if h.walked else 1)):
        x = min(max(h.km / total * 100, 13), 87)
        if h.seconds >= (WALK_S if h.walked else STOP_S) and len(found) < 2 and all(abs(x - y) >= APART + 8 for y, _ in found):
            found.append((x, f"{'caminaste' if h.walked else 'paraste'} {kilometros._span(h.seconds)}"))
    return f"<p class='cv-halts'>{''.join(f'<span style=left:{x:.0f}%>{said}</span>' for x, said in found)}</p>" if found else ""


def _key(marks: Sequence[Mark]) -> str:
    """Qué quiere decir cada color pintado bajo la curva."""
    rows = "".join(f"<li class='is-{tone}'>{escape(said)}</li>" for tone, said in dict.fromkeys((m.tone, m.means) for m in marks if m.means))
    return f"<ul class='cv-key'>{rows}</ul>" if rows else ""


def draw(r: Run, brief: bool = False) -> str:
    """El dibujo de una salida: su huella si tenía series medidas; si no, la curva. "" si tu reloj no grabó lo suficiente. ``brief``: el mismo, más bajo y
    sin el terreno ni todos los números, para «Cómo te fue» en Hoy; esos van en su detalle y en «Por km»."""
    if r.trace is not None:
        return huella.big(r.trace, full=not brief, brief=brief)
    paces = [(s.km, s.pace) for s in r.film if s.pace]
    if len(paces) < 8 or not r.kms:
        return ""
    total = max(r.km, r.film[-1].km)
    fast, slow = max(min(p for _, p in paces), r.typical * FASTEST), min(max(p for _, p in paces), r.typical * SLOWEST)
    if slow - fast < SPREAD:
        fast, slow = (fast + slow - SPREAD) / 2, (fast + slow + SPREAD) / 2

    def py(pace: float) -> float:
        return 5 + (min(max(pace, fast), slow) - fast) / (slow - fast) * 88

    def px(km: float) -> float:
        return min(max(km / total * 100, 0), 100)

    line = [(px(km), py(p)) for km, p in paces]
    line = [(0.0, line[0][1]), *line, (100.0, line[-1][1])]
    marks, under, dots = _marks(r), "", ""
    for m in marks:
        if m.dot:
            x, y = _between(line, px(m.start), px(m.start))[0]
            dots += f"<i class='cv-dot is-{m.tone}' style='left:{x:.1f}%;top:{y:.1f}%'></i>"
        elif m.end > m.start:
            part = _between(line, px(m.start), px(m.end))
            under += f"<polygon class='is-{m.tone}' points='{part[0][0]:.1f},100 {_path(part)} {part[-1][0]:.1f},100'/>"
        else:
            apart = max(kilometros._uneven(r.kms, r.typical) * r.typical, 6)
            under += f"<rect class='is-{m.tone}' x='0' width='100' y='{py(r.typical - apart):.1f}' height='{py(r.typical + apart) - py(r.typical - apart):.1f}'/>"
    named = [m for m in marks if m.value]
    places = _spread([50.0 if m.start == m.end and not m.dot else px((m.start + m.end) / 2) for m in named], 12, 88) if len(named) < 3 else []
    if len(named) == 1 and not named[0].dot and named[0].start == named[0].end:
        places = [50.0]
    head = "".join(f"<span class='is-{m.tone}' style='left:{x:.0f}%'><b>{m.value}</b>{m.word}</span>" for m, x in zip(named, places))
    grid = _lines(fast, slow)
    rows = "".join(f"<line x1='0' x2='100' y1='{py(v):.1f}' y2='{py(v):.1f}'/>" for v in grid)
    sides = "".join(f"<small style='top:{py(v):.1f}%'>{clock(v)}</small>" for v in grid)
    beats = [(s.km, s.hr) for s in r.film if s.hr]
    columns = _columns(r)
    cuts = "".join(f"<line class='cv-cut' x1='{x:.1f}' x2='{x:.1f}' y1='0' y2='100'/>" for c in columns[1:] if (x := px(c[0].n - 1)))
    pulse, spoken = _pulse(r, beats, px, cuts, BRIEF_H if brief else PULSE_H) if len(beats) >= 8 else ("", "")
    said = "; ".join([*(f"{m.word} a {m.value}" if m.word in ("partiste", "terminaste") else f"{m.word}: {m.value}" for m in named), *([spoken] if spoken else [])])
    said = ". ".join(x for x in (said, *dict.fromkeys(m.means for m in marks if m.means)) if x)
    spots = json.dumps([[round(px(s.km), 1), f"km {fmt(s.km, 1)}", clock(s.pace) if s.pace else "", round(s.hr) if s.hr else 0, round(s.cadence) if s.cadence else 0,
                         round(s.alt) if s.alt is not None else None] for s in r.film],
                       separators=(",", ":"), ensure_ascii=False)
    note = "Más alto, más rápido. Toca la curva para leerla." if brief else "Más alto es más rápido, sin contar los cerros. Toca la curva para ver cada punto."
    return (f"<div class='cv{' is-brief' if brief else ''}' data-cv='{spots}' role='img' aria-label='{escape('Tu ritmo por km: ' + said if said else 'Tu ritmo de principio a fin', quote=True)}'>"
            f"<p class='cv-head' aria-hidden='true'>{head}</p><div class='cv-plot cv-pace' aria-hidden='true'><svg viewBox='0 0 100 100' preserveAspectRatio='none'>{under}{cuts}{rows}"
            f"<polyline points='{_path(line)}'/></svg>{sides}{dots}</div>{_halts(r, total)}{_key(marks)}{pulse}{'' if brief else _terrain(r, px)}<div class='cv-nums' aria-hidden='true'>{_numbers(columns, px, brief)}</div>"
            f"<p class='cv-note'>{note}</p></div>")


def _pulse(r: Run, beats: Sequence[tuple[float, float]], px, cuts: str, tall: float = PULSE_H) -> tuple[str, str]:  # noqa: ANN001
    """La curva del pulso, con tu tope suave y lo que pasó. Devuelve (dibujo, lo mismo en palabras)."""
    values = [h for _, h in beats]
    high = max([*values, *([r.ceiling] if r.ceiling else [])])
    low = min(min(values), high - BEATS)

    def y(h: float) -> float:
        return 8 + (high - h) / (high - low) * 88

    line = [(px(km), y(h)) for km, h in beats]
    line = [(0.0, line[0][1]), *line, (100.0, line[-1][1])]
    limit = (f"<line class='cv-top' x1='0' x2='100' y1='{y(r.ceiling):.1f}' y2='{y(r.ceiling):.1f}'/>", f"<small class='cv-top' style='top:{y(r.ceiling):.1f}%'>{r.ceiling}</small>") if r.ceiling else ("", "")
    at, said = _note(r, beats)
    facts = " · ".join(f"{name} {fmt(v, 0)}" for name, v in (("promedio", r.beat), ("máximo", r.peak)) if v)
    dot, note, room = "", "", 0.0
    if said:
        rows = said.split("\n")
        wide = max(map(len, rows)) * LETTER / WIDE * 100
        x = px(beats[at][0]) if at is not None else 100 - wide
        left = max(min(x - 2, 100 - wide), 0)
        below = max(v for _, v in _between(line, left, min(left + wide, 100))) * tall / 100 + 7  # el texto va bajo la línea, donde no la tapa
        room = below + 16 * len(rows) - tall
        note = f"<span class='cv-said' style='left:{left:.0f}%;top:{below:.0f}px'>{'<br>'.join(rows)}</span>"
        if at is not None:
            dot = f"<i class='cv-dot is-pulso' style='left:{x:.1f}%;top:{y(beats[at][1]):.1f}%'></i>"
    return (f"<p class='cv-title' aria-hidden='true'>Tu pulso{f'<span>{facts}</span>' if facts else ''}</p><div class='cv-plot cv-pulse'{f' style=margin-bottom:{room:.0f}px' if room > 0 else ''} aria-hidden='true'><svg viewBox='0 0 100 100' preserveAspectRatio='none'>{cuts}{limit[0]}"
            f"<polyline points='{_path(line)}'/></svg>{limit[1]}{dot}{note}</div>", f"pulso: {said}".replace("\n", " ") if said else "")
