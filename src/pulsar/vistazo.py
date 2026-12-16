# Escrito por Matías Hernán
"""Lo que se entiende de un vistazo: la curva que va en cada tarjeta de «Hoy».

Cada tarjeta dice una cosa con una palabra («Poco», «Más fuerte») y la muestra con su curva de las últimas 6 semanas. No llevan
ejes: para leer valores están los gráficos grandes. Cada dato tiene siempre su color, el mismo de «Tu forma física».
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from . import charts, insights, progresion
from .analysis import Analysis
from .formats import fmt

DAYS = 42
WEEKS = 6  # semanas de las barras de sesiones
TOP, BOTTOM = 12.0, 82.0  # la curva no toca los bordes
NOW = 92.0  # dónde queda hoy: a su derecha sigue el color hasta el borde, para que el punto no quede cortado


@dataclass(frozen=True)
class Glance:
    token: str  # su color (charts.THEMES)
    drawing: str  # el SVG y sus marcas
    number: str  # «Fatiga 60»
    change: str = ""  # «▼ 14 en 7 días»


def _path(points: Sequence[tuple[float, float]]) -> str:
    """Una curva suave que pasa por todos los puntos sin inventar subidas ni bajadas (cúbica monótona)."""
    if len(points) < 3:
        return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in points)
    slopes = [(y1 - y0) / (x1 - x0) for (x0, y0), (x1, y1) in zip(points, points[1:])]
    tangents = [slopes[0], *(0.0 if a * b <= 0 else 2 * a * b / (a + b) for a, b in zip(slopes, slopes[1:])), slopes[-1]]
    out = [f"M{points[0][0]:.1f},{points[0][1]:.1f}"]
    for (x0, y0), (x1, y1), t0, t1 in zip(points, points[1:], tangents, tangents[1:]):
        third = (x1 - x0) / 3
        out.append(f"C{x0 + third:.1f},{y0 + t0 * third:.1f} {x1 - third:.1f},{y1 - t1 * third:.1f} {x1:.1f},{y1:.1f}")
    return " ".join(out)


def curve(values: Sequence[float | None], token: str, *, low: Sequence[float | None] = (), high: Sequence[float | None] = (),
          least: float = 0.0) -> str:
    """Una curva con su área, de borde a borde, y un punto en el último valor. ``low`` y ``high``: la franja de lo normal en ti.
    ``least``: el cambio más chico que llena el alto, para que algo casi quieto se vea casi quieto."""
    points = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(points) < 3:
        return ""
    band = [(i, lo, hi) for i, (lo, hi) in enumerate(zip(low, high)) if lo is not None and hi is not None]
    every = [v for _, v in points] + [v for _, lo, hi in band for v in (lo, hi)]
    middle, span = (min(every) + max(every)) / 2, max(max(every) - min(every), least, abs(sum(every) / len(every)) * 0.01, 1e-6)
    last = len(values) - 1

    def xy(i: float, v: float) -> tuple[float, float]:
        return i / last * NOW, (TOP + BOTTOM) / 2 - (v - middle) / span * (BOTTOM - TOP)

    line = [xy(i, v) for i, v in points]
    path = _path(line)
    plain = charts.resolve(token, "dark")
    stripe = ""
    if len(band) >= 3:
        (_, low_now, high_now), over = band[-1], band[-1][0] == last
        edge = ([xy(i, hi) for i, _, hi in band] + ([(100.0, xy(last, high_now)[1]), (100.0, xy(last, low_now)[1])] if over else [])
                + [xy(i, lo) for i, lo, _ in reversed(band)])
        stripe = f"<polygon class='gl-band' fill='{plain}' opacity='.16' points='{' '.join(f'{x:.1f},{y:.1f}' for x, y in edge)}'/>"
    shade = f"gl-{token.lstrip('@')}"
    area = "" if stripe else (
        f"<defs><linearGradient id='{shade}' x1='0' y1='0' x2='0' y2='1'><stop class='gl-stop' offset='0' stop-color='{plain}' stop-opacity='.45'/>"
        f"<stop class='gl-stop' offset='1' stop-color='{plain}' stop-opacity='.04'/></linearGradient></defs>"
        f"<path class='gl-area' fill='url(#{shade})' d='{path} L100,{line[-1][1]:.1f} L100,100 L{line[0][0]:.1f},100 Z'/>")
    return (f"<svg viewBox='0 0 100 100' preserveAspectRatio='none' width='100%' height='56' fill='none' aria-hidden='true'>{stripe}{area}"
            f"<path class='gl-line' stroke='{plain}' stroke-width='2.5' d='{path}'/></svg>"
            f"<i class='gl-dot' style='left:{line[-1][0]:.1f}%;top:{line[-1][1]:.1f}%'></i>")


def bars(values: Sequence[float], token: str) -> str:
    """Una barra por semana, la última más viva."""
    if len(values) < 3 or not max(values):
        return ""
    plain, width = charts.resolve(token, "dark"), 84 / len(values)
    items = "".join(f"<rect class='gl-bar{' gl-now' if i == len(values) - 1 else ''}' fill='{plain}' x='{8 + (i + 0.14) * width:.1f}' "
                    f"width='{width * 0.72:.1f}' y='{100 - max(v / max(values) * 88, 2):.1f}' height='{max(v / max(values) * 88, 2):.1f}'/>"
                    for i, v in enumerate(values))
    return f"<svg viewBox='0 0 100 100' preserveAspectRatio='none' width='100%' height='56' aria-hidden='true'>{items}</svg>"


def _moved(now: float, before: float | None, decimals: int = 0) -> str:
    if before is None:
        return ""
    change = round(now - before, decimals)
    return f"{'▲' if change > 0 else '▼' if change < 0 else '='} {fmt(abs(change), decimals)} en 7 días" if change else "igual que hace 7 días"


def _body(a: Analysis) -> Glance | None:
    """Tu VFC de 7 días con su franja; sin VFC, tu pulso en reposo."""
    days = [a.wellness.get((a.today.date - timedelta(days=k)).isoformat()) for k in range(DAYS - 1, -1, -1)]
    rec = insights.recovery(a)
    if rec is None:
        return None
    week = [w.hrv_week if w else None for w in days]
    drawing = curve(week, "@body", low=[w.hrv_low if w else None for w in days], high=[w.hrv_high if w else None for w in days])
    if drawing and rec.hrv_week is not None:
        return Glance("@body", drawing, f"VFC {fmt(rec.hrv_week, 0)} ms", "promedio de 7 días")
    drawing = curve([w.resting_hr if w else None for w in days], "@body", least=6)
    return Glance("@body", drawing, f"Pulso en reposo {fmt(rec.rhr, 0)}") if drawing and rec.rhr is not None else None


def _load(a: Analysis, attr: str, token: str, name: str) -> Glance | None:
    drawing = curve([getattr(d, attr) for d in a.days[-DAYS:]], token, least=8)
    week = a.day(a.today.date - timedelta(days=7))
    now = getattr(a.today, attr)
    return Glance(token, drawing, f"{name} {fmt(now, 0)}", _moved(now, getattr(week, attr) if week else None)) if drawing else None


def strength_curve(a: Analysis) -> list[float]:
    """Cuánto has sumado de fuerza, en %, semana a semana: se acumula el mismo cambio que muestra «Fuerza», visto cada 7 días."""
    total, out = 0.0, []
    for back in range(DAYS, -1, -7):
        day = a.today.date - timedelta(days=back)
        found = progresion.strength([w for w in a.gym if w.date <= day.isoformat()], day, a.same_gear)
        if found is None:
            if out:
                return []
            continue
        total += found.change / 4  # el cambio es de 4 semanas
        out.append(total)
    return out


def _strength(a: Analysis) -> Glance | None:
    if a.gym:
        now = progresion.strength(a.gym, a.today.date, a.same_gear)
        drawing = curve(strength_curve(a), "@strength", least=3) if now else ""
        return Glance("@strength", drawing, f"{fmt(now.change, 1, signed=True)}%", "en 4 semanas") if now and drawing else None
    weeks = [sum(1 for x in a.activities if insights.is_strength(x)
                 and (a.today.date - timedelta(days=7 * k + 6)).isoformat() <= x.date <= (a.today.date - timedelta(days=7 * k)).isoformat())
             for k in range(WEEKS - 1, -1, -1)]
    drawing = bars(weeks, "@strength")
    return Glance("@strength", drawing, f"{weeks[-1]} en los últimos 7 días", "cada barra, una semana") if drawing else None


def _running(a: Analysis) -> Glance | None:
    levels = [d.level for d in a.days[-DAYS:]]
    drawing = curve(levels, "@aerobic", least=(a.today.level or 1.0) * 0.04)
    if not drawing or a.today.level is None or a.today.trend is None:
        return None
    before = a.day(a.today.date - timedelta(days=DAYS))
    change = f"{fmt((a.today.level / before.level - 1) * 100, 0, signed=True)}% en 6 semanas" if before and before.level else ""
    return Glance("@aerobic", drawing, f"{fmt(a.today.level, 2)} m/latido", change)


def glances(a: Analysis) -> dict[str, Glance]:
    """La curva de cada respuesta del resumen que tiene una (por su ``key``, ver coach.Answer)."""
    found = {"recuperacion": _body(a), "hoy": _load(a, "atl", "@atl", "Fatiga"), "entrenamiento": _load(a, "ctl", "@ctl", "Fitness"),
             "fuerza": _strength(a), "correr": _running(a)}
    return {key: g for key, g in found.items() if g is not None}
