# Escrito por Matías Hernán
"""La temperatura de una corrida, en «Cómo te fue» y en «Por km»: cómo estaba, cuánto te costó y cómo te fue descontándola (``air`` y ``strip``).

Y «El calor y tu ritmo», en Correr: a cuánto te sale el mismo trote según la temperatura, y tus salidas detrás de ese número.

Todo va en la misma unidad: tu ritmo suave de hoy, al mismo pulso. Cada punto es una salida llevada a eso: cuánto rindió cada latido ese día, sin
quitarle el calor, contra tu nivel de esas semanas; así lo que mejoraste en el año no se confunde con el clima. La línea es lo que Pulsar descuenta
(clima.Heat). También va aquí la opción de no preguntar la temperatura, que se ve en «Más».
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from statistics import mean, median

from . import carrera, clima, insights
from .analysis import ActivityMetrics, Analysis
from .ejecucion import Check
from .formats import fmt, fmt_short

LEAST = 15  # salidas con temperatura para que valga la pena mirarlas
OLD = 120  # días: si hace más que no corres afuera, no se muestra
STEPS = (20, 25, 30)  # °C de la tabla
FAR = 0.16  # una salida más lejos que esto de tu nivel (un paseo, un GPS malo) se dibuja en el borde
LITTLE, MUCH = 0.3, 0.75  # % por °C: bajo y sobre lo que se ve en los estudios
ZONES = ((0, 5, "frio", "frío"), (5, 15, "ideal", "ideal"), (15, 20, "templado", "templado"), (20, 35, "calor", "calor"))  # °C: la regla que se dibuja
FELT_S = 4  # segundos por km: menos que esto no se nota
ODD, ODD_RUNS = 4.0, 3  # °C sobre o bajo lo que sueles tener, y cuántas corridas hacen falta para saber qué es lo tuyo
SAME = 3.0  # % de tu nivel: más cerca que esto es lo de siempre


@dataclass(frozen=True)
class Air:
    """Lo que se dice de la temperatura de una corrida."""

    weather: clima.Weather
    title: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Dot:
    day: date
    temp: float
    pace: float  # segundos por km, a tu pulso suave y con tu forma de hoy
    warm: bool


def clock(seconds: float) -> str:
    total = round(seconds)
    return f"{total // 60}:{total % 60:02d}"


def _cost(a: Analysis, x: ActivityMetrics, speed: float, check: Check | None) -> tuple[str, str]:
    """(cuánto frenó, a cuánto equivale con fresco): en los tramos rápidos si los había; si no, en toda la corrida, al mismo pulso."""
    fast = check is not None and bool(check.paces)
    v = mean(check.paces) if check is not None and check.paces else speed
    cost = clima.seconds(v, clima.effort_loss(x.weather) if fast else a.heat.loss(x.weather))
    if cost < FELT_S:
        return "El calor casi no te frenó", "A esta temperatura se nota muy poco."
    pace = 1000 / v
    return f"El calor te costó unos {cost} s por km", (f"Tus tramos rápidos a {clock(pace)} valen como {clock(pace - cost)} en un día fresco." if fast else
                                             f"Con el mismo pulso y fresco, habrías ido cerca de {clock(pace - cost)} en vez de {clock(pace)}.")


def air(a: Analysis, x: ActivityMetrics, speed: float, check: Check | None = None, *, compared: bool = True) -> Air | None:
    """El análisis de la temperatura de una corrida. ``speed``: a cuánto fuiste, sin las pausas; ``compared``: si tu pulso y tu ritmo dicen algo ese día."""
    w = x.weather
    if w is None or speed <= 0:
        return None
    day, lines = date.fromisoformat(x.date), []
    if w.temp < clima.COLD:
        title = "Hacía frío"
        lines.append(f"Bajo {fmt(clima.COLD, 0)} °C conviene calentar unos minutos más antes de apurar.")
    elif not w.excess:
        title = "Buena temperatura para correr"
        lines.append("El calor no influyó en tu ritmo.")
    else:
        title, worth = _cost(a, x, speed, check)
        lines.append(worth)
        before = a.day(day - timedelta(days=1))
        if compared and not (check is not None and check.paces) and x.ef_adj and before is not None and before.level:
            change = (x.ef_adj / before.level - 1) * 100
            lines.append("Descontando el calor, corriste en tu nivel." if abs(change) < SAME else
                         f"Descontando el calor, corriste un {fmt(abs(change), 0)}% {'mejor' if change > 0 else 'más lento'} que tu nivel.")
    if w.first is not None and w.last is not None and abs(w.last - w.first) >= clima.MOVED:
        lines.append(f"{'Subió' if w.last > w.first else 'Bajó'} de {fmt(w.first, 0)} a {fmt(w.last, 0)} °C mientras corrías.")
    others = [r.weather.temp for r in insights.runs(a) if r.weather and r.activity_id != x.activity_id and 0 <= (day - date.fromisoformat(r.date)).days <= carrera.PULSE_DAYS]
    if len(others) >= ODD_RUNS and abs(gap := w.temp - median(others)) >= ODD:
        lines.append(f"Hacía {fmt(abs(gap), 0)} °C {'más' if gap > 0 else 'menos'} que en tus corridas de estas semanas.")
    if w.damp >= clima.HUMID:
        lines.append("Además estaba húmedo, y así el sudor enfría menos.")
    return Air(w, title, tuple(lines))


def strip(found: Air | None) -> str:
    """Una regla de temperaturas con la tuya marcada, y qué significó."""
    if found is None:
        return ""
    low, high, w = ZONES[0][0], ZONES[-1][1], found.weather

    def x(temp: float) -> float:
        return min(max((temp - low) / (high - low) * 100, 0), 100)

    zones = "".join(f"<i class='te-{key}' style='width:{(b - t) / (high - low) * 100:.2f}%'><small>{name}</small></i>" for t, b, key, name in ZONES)
    at = min(max(x(w.temp), 7), 93)
    said = f"{fmt(w.temp, 0)} grados. {found.title}. {' '.join(found.lines)}"
    return (f"<section class='te' aria-label='{escape(f'La temperatura: {said}', quote=True)}'><p class='te-title'><b>{escape(found.title)}</b></p>"
            f"<div class='te-rule' aria-hidden='true'><b style='left:{at:.1f}%'>{fmt(w.temp, 0)} °C</b><s style='left:{x(w.temp):.1f}%'></s><div>{zones}</div></div>"
            f"<p class='te-said'>{escape(' '.join(found.lines))}</p></section>")


def pace_at(a: Analysis, temp: float) -> float | None:
    """Tu ritmo suave a esa temperatura, en segundos por km: el mismo pulso que ahora, con más o menos calor que en tus salidas de estas semanas."""
    fit = carrera.fitness(a)
    if fit is None or not fit.easy_speed:
        return None
    cool = fit.easy_speed / (1 - a.heat.at(carrera.usual_excess(a) or 0.0))
    return 1000 / (cool * (1 - a.heat.at(max(0.0, min(temp, clima.HOTTEST) - clima.COMFORT))))


def dots(a: Analysis) -> list[Dot]:
    base = pace_at(a, clima.COMFORT)
    if base is None:
        return []
    levels, out = {d.date: d.level for d in a.days}, []
    for r in insights.runs(a):
        day = date.fromisoformat(r.date)
        if r.weather is None or not r.ef_adj or not (level := levels.get(day)):
            continue
        part = min(max(r.ef_adj * (1 - r.heat) / level, 1 - FAR), 1 + FAR)
        out.append(Dot(day, r.weather.temp, base / part, r.weather.warm))
    return sorted(out, key=lambda d: d.day)


def _chart(a: Analysis, found: list[Dot]) -> str:
    low, high = min(5 * (min(d.temp for d in found) // 5), 10), max(-5 * (-max(d.temp for d in found) // 5), 30)
    line = [(t, p) for t in (low, clima.COMFORT, 20, 25, high) if low <= t <= high and (p := pace_at(a, t))]
    paces = [d.pace for d in found] + [p for _t, p in line]
    fast, slow = min(paces), max(paces)
    step = 15 if slow - fast <= 60 else 30 if slow - fast <= 130 else 60
    grid = [v for v in range(int(fast // step) * step, int(slow) + step, step) if fast - 6 <= v <= slow + 6]
    fast, slow = min([fast, *grid]) - 6, max([slow, *grid]) + 6

    def x(temp: float) -> float:
        return (temp - low) / (high - low) * 100

    def y(pace: float) -> float:
        return (pace - fast) / (slow - fast) * 100

    path = " ".join(f"{x(t):.1f},{y(p):.1f}" for t, p in line)
    rows = "".join(f"<line x1='0' x2='100' y1='{y(v):.1f}' y2='{y(v):.1f}'/>" for v in grid)
    sides = "".join(f"<small style='top:{y(v):.1f}%'>{clock(v)}</small>" for v in grid)
    points = "".join(f"<i class='{'is-warm' if d.warm else ''}' style='left:{x(d.temp):.1f}%;top:{y(d.pace):.1f}%' data-t='{escape(f'{fmt_short(d.day, a.today.date)} · {fmt(d.temp, 0)} °C · {clock(d.pace)} por km', quote=True)}'></i>"
                     for d in found)
    under = "".join(f"<small style='left:{x(t):.1f}%'>{t}°</small>" for t in range(int(low), int(high) + 1, 5))
    warm = sum(d.warm for d in found)
    said = f"Tu ritmo suave en {len(found)} salidas según la temperatura, de {fmt(min(d.temp for d in found), 0)} a {fmt(max(d.temp for d in found), 0)} grados. " + "; ".join(
        f"a {fmt(t, 0)} grados, cerca de {clock(p)} por kilómetro" for t, p in line)
    return (f"<div class='ca' data-ca role='img' aria-label='{escape(said, quote=True)}'><p class='ca-title' aria-hidden='true'>Cada punto es una salida</p>"
            f"<div class='ca-plot' aria-hidden='true'><svg viewBox='0 0 100 100' preserveAspectRatio='none'>{rows}<polyline points='{path}'/></svg>{sides}{points}</div>"
            f"<div class='ca-x' aria-hidden='true'>{under}</div>"
            f"<ul class='ca-key' aria-hidden='true'><li>Fresco o templado ({len(found) - warm})</li><li class='is-warm'>Con calor, desde {fmt(clima.WARM, 0)}° ({warm})</li><li class='is-line'>Lo que espera Pulsar</li></ul>"
            "<p class='ca-note'>Más arriba es más rápido. Todas van a tu pulso suave y con tu forma de hoy. Toca un punto para ver qué salida es.</p></div>")


def _known(a: Analysis) -> str:
    """De dónde sale el número: de tus salidas o, todavía, de los estudios."""
    h = a.heat
    if h.mine:
        much = " Te afecta menos que a la mayoría." if h.slope < LITTLE else " Te afecta más que a la mayoría." if h.slope > MUCH else ""
        return f"Sale de tus {h.runs} salidas, {h.warm} con calor.{much}"
    count = f"{h.warm} con calor" if h.warm != 1 else "una con calor"
    return f"Llevas {h.runs} salidas, {count}: todavía son pocas para saber cuánto te frena a ti. Por ahora pesan más los estudios, y se va ajustando con cada salida."


def card(a: Analysis) -> tuple[str, str]:
    """(lo que se lee con la tarjeta cerrada, lo de adentro). Vacíos si no hay con qué."""
    found = dots(a)
    if len(found) < LEAST or (a.today.date - found[-1].day).days > OLD:
        return "", ""
    base = pace_at(a, clima.COMFORT)
    assert base is not None
    paces = [(t, pace_at(a, t) or base) for t in STEPS]
    tiles = f"<li><small>Hasta {fmt(clima.COMFORT, 0)}°</small><b>{clock(base)}</b><span>fresco</span></li>" + "".join(
        f"<li class='{'is-warm' if t >= clima.WARM else ''}'><small>{t}°</small><b>{clock(p)}</b><span>+{round(p - base)} s</span></li>" for t, p in paces)
    cost, usual = round(paces[1][1] - base), carrera.usual_excess(a) or 0.0
    now = pace_at(a, clima.COMFORT + usual)
    here = f"Estas semanas corres con unos {fmt(clima.COMFORT + usual, 0)}°: por eso hoy tu ritmo suave es {clock(now)}. " if now and usual >= 2 and sum((a.today.date - d.day).days <= carrera.PULSE_DAYS for d in found) >= 3 else ""
    return (f"a {STEPS[1]}°, unos {cost} s por km",
            f"<p class='ca-said'>Con el mismo pulso, así cambia tu trote suave:</p><ul class='ca-steps'>{tiles}</ul>"
            f"<p class='ca-said'>{here}Con calor, guíate por el pulso y deja que el ritmo baje: <b>entrenas igual</b>.</p>"
            f"{_chart(a, found)}<p class='ca-note'>{_known(a)}</p>")


def switch(a: Analysis) -> str:
    """En «Más»: qué se pregunta, a quién, y cómo apagarlo."""
    on = a.asks_weather
    return ("<div class='theme-row'><span class='muted'>Temperatura al correr</span><div class='seg' role='group' aria-label='Temperatura al correr' data-clima>"
            f"<button type='button' data-clima-on='1' aria-pressed='{'true' if on else 'false'}'>Sí</button><button type='button' data-clima-on='0' aria-pressed='{'false' if on else 'true'}'>No</button></div></div>"
            f"<p class='note'>Datos del clima: {clima.SOURCE}. Se le manda solo el lugar de cada salida, redondeado a unos 10 km, y el mes. Nunca tu nombre, tu recorrido ni el día.</p>")
