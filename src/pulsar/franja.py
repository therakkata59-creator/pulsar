# Escrito por Matías Hernán
"""Tu franja: cuánta Fatiga aguanta hoy tu Fitness, y dónde quedarías con tus sesiones de siempre.

Garmin llama «carga aguda» a lo que aquí es la Fatiga, y dibuja lo óptimo como una franja alrededor de tu base. Esta hace lo mismo con la
carga de Pulsar, que sí cuenta el gimnasio. Sus límites son los de tu Frescura (states.py): bajo la franja es «muy fresco» y sobre ella,
«sobrecarga». Así las dos tarjetas nunca se contradicen.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from statistics import median

from . import entreno, insights, load, states
from .analysis import ActivityMetrics, Analysis, Day
from .formats import fmt

WINDOW = 42  # de cuándo salen tus sesiones de siempre
MONTH = 30  # y tu salida más larga
LEAST = 3  # con menos sesiones de un tipo, no es algo que hagas siempre
LONGER = 1.3  # desde aquí tu salida más larga es otra cosa que la de siempre
PLACES = {"muy_fresco": "bajo", "sobrecarga": "sobre"}


@dataclass(frozen=True)
class Option:
    label: str  # «Gimnasio», «Correr 12 km»
    place: str  # bajo | dentro | sobre
    atl: float  # la Fatiga con que terminarías ese día


@dataclass(frozen=True)
class Ahead:
    when: str  # hoy | mañana
    options: tuple[Option, ...]


def limits(ctl: float) -> tuple[float, float]:
    """Desde y hasta qué Fatiga estás en tu franja, con ese Fitness."""
    base = max(ctl, states.CTL_FLOOR)
    return max(ctl - base * states.VERY_FRESH / 100, 0.0), ctl - base * states.OVERLOAD / 100


def place(atl: float, ctl: float) -> str:
    return PLACES.get(states.fatigue(states.form_pct(ctl - atl, ctl)), "dentro")


def _usual(a: Analysis) -> list[tuple[str, float]]:
    """Tus sesiones de siempre y cuánto pesa cada una: la del medio de tus últimas 6 semanas."""
    today, runner = a.today.date, insights.focus(a).runner

    def since(days: int) -> list[ActivityMetrics]:
        first = (today - timedelta(days=days - 1)).isoformat()
        return [x for x in a.activities if x.date >= first and x.trimp and (x.duration_s or 0) >= entreno.MIN_MINUTES * 60]

    recent = since(WINDOW)
    lifts = [x for x in recent if insights.is_strength(x)]
    runs = [x for x in recent if insights.is_run(x) and x.distance_m] if runner else []
    other = [x for x in recent if not insights.is_strength(x) and not (runner and insights.is_run(x) and x.distance_m)]
    out: list[tuple[str, float]] = []
    gym, cardio = ("Gimnasio" if a.gym else "Fuerza"), "Cardio"
    if len(lifts) >= LEAST:
        out.append((gym, median(x.trimp for x in lifts)))
    if len(other) >= LEAST:
        out.append((cardio, median(x.trimp for x in other)))
    if len({x.date for x in lifts} & {x.date for x in other}) >= LEAST and len(out) == 2:  # sueles hacer las dos el mismo día
        out.append((f"{gym} y cardio", out[0][1] + out[1][1]))
    if len(runs) >= LEAST:
        usual = sorted(runs, key=lambda x: x.trimp)[len(runs) // 2]
        out.append((f"Correr {fmt(usual.distance_m / 1000, 0)} km", usual.trimp))
        longest = max((x for x in since(MONTH) if insights.is_run(x) and x.distance_m), key=lambda x: x.distance_m, default=usual)
        if longest.distance_m >= usual.distance_m * LONGER:
            out.append((f"Correr {fmt(longest.distance_m / 1000, 0)} km", longest.trimp))
    return out


def ahead(a: Analysis) -> Ahead | None:
    """Dónde quedarías con cada sesión de siempre: hoy, si aún no entrenas; si ya entrenaste, mañana."""
    if len(a.days) < 2 or not (usual := _usual(a)):
        return None
    before, today = a.days[-2], a.today

    def after(atl: float, ctl: float, trimp: float) -> tuple[float, float]:
        return atl + (trimp - atl) / load.ATL_DAYS, ctl + (trimp - ctl) / load.CTL_DAYS

    done = today.load > 0
    start = after(before.atl, before.ctl, today.load) if done else (before.atl, before.ctl)
    options = []
    for label, trimp in [("Descanso", 0.0), *usual]:
        atl, ctl = after(*start, trimp)
        options.append(Option(label, place(atl, ctl), atl))
    return Ahead("mañana" if done else "hoy", tuple(options))


def outcome(now: str, then: str) -> str:
    """Cómo se dice: «sigues dentro», «vuelves a entrar», «quedas sobre»."""
    if now == then:
        return f"sigues {then}"
    return "vuelves a entrar" if then == "dentro" else f"quedas {then}"


def streak(days: Sequence[Day]) -> int:
    """Días seguidos, hasta el último, en que estuviste donde estás ahora."""
    places = [place(d.atl, d.ctl) for d in days]
    return next((n for n, x in enumerate(reversed(places)) if x != places[-1]), len(places))
