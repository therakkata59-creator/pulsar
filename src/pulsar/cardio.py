# Escrito por Matías Hernán
"""Cardio para quien no corre seguido: cuántos minutos llevas en la semana, cuántos te faltan y cómo vienen tus semanas.

La meta es la de la OMS: 150 minutos por semana de actividad moderada (Bull y cols., 2020). Se cuentan todas tus sesiones de cardio del reloj
(bicicleta, escaladora, trote…), sin las de fuerza. Con un resfrío no se persigue: con fiebre se descansa y, si no, basta con algo corto (resfrio.py). Quien corre seguido ve en su lugar su plan, sus ritmos y sus kilómetros (carrera_vista.py).
"""

from __future__ import annotations

import html
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from . import insights, load, resfrio
from .analysis import ActivityMetrics, Analysis
from .formats import LONG_MONTHS, MONTHS, duration, fmt, fmt_short

GOAL = 150  # minutos por semana
WEEKS = 12  # las que se muestran, además de la de ahora
MONTHS_BACK = 12
USUAL = (45, 20, 75)  # lo que dura una sesión si todavía no se sabe, y entre qué se propone
TOO_LONG = 90  # más que esto por sesión no se propone para alcanzar la meta
NUMBERS = ("cero", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete")


@dataclass(frozen=True)
class Week:
    start: date
    minutes: float
    sessions: int


def sessions(a: Analysis) -> list[ActivityMetrics]:
    return [x for x in a.activities if x.domain == load.AEROBIC and not insights.is_strength(x) and x.duration_s]


def weeks(a: Analysis, count: int = WEEKS + 1) -> list[Week]:
    """De la más antigua a la de ahora, desde la primera con datos de tu reloj."""
    done, out = sessions(a), []
    if not done:
        return []
    first = insights.monday(min(date.fromisoformat(x.date) for x in done))
    for start in insights.weeks_back(a, count):
        if start < first:
            continue
        end = (start + timedelta(days=6)).isoformat()
        here = [x for x in done if start.isoformat() <= x.date <= end]
        out.append(Week(start, sum(x.duration_s or 0 for x in here) / 60, len(here)))
    return out


def usual(a: Analysis) -> int:
    """Lo que suele durar una sesión tuya, en minutos, de a 5."""
    since = (a.today.date - timedelta(weeks=WEEKS)).isoformat()
    found = [(x.duration_s or 0) / 60 for x in sessions(a) if x.date >= since]
    other, low, high = USUAL
    return min(max(round(median(found) / 5) * 5, low), high) if found else other


def next_step(a: Analysis, now: Week) -> tuple[str, str]:
    """(lo primero que se lee, cómo llegar a la meta con los días que quedan)."""
    today, left = a.today.date, GOAL - now.minutes
    if (cold := resfrio.current(a)) is not None:
        step = cold.step(today)
        return ("De a poco", f"{'Volviendo de' if cold.back(today) else 'Con'} un resfrío, algo suave de {resfrio.JOG[step]} min o menos: no persigas los minutos.") if step else (
            "Descansa", "Con fiebre o malestar no se entrena. Vuelves después de un día entero sin eso.")
    if left <= 0:
        return "Meta cumplida", f"Llevas {now.minutes:.0f} min esta semana. Lo que sumes ahora es extra."
    trained = any(x.date == today.isoformat() for x in sessions(a))
    days = 7 - today.weekday() - trained
    title = f"Te faltan {left:.0f} min"
    if days < 1:
        return title, "El lunes parte una semana nueva."
    n = min(max(round(left / usual(a)), 1), days)
    each = math.ceil(left / n / 5) * 5
    if each > TOO_LONG:
        return title, f"Ya no alcanza sin exagerar: suma {'una sesión' if days == 1 else f'{NUMBERS[days]} sesiones'} de {usual(a)} min y el lunes partes de cero."
    return title, (f"Con una sesión suave de {each} min llegas." if n == 1 else f"Son {NUMBERS[n]} sesiones de unos {each} min, suaves.")


def bars(values: Sequence[tuple[str, str, float, str]], *, goal: float = 0, top: float = 0, decimals: int = 0, low: bool = False) -> str:
    """Barras con su número arriba: (etiqueta, lo que se lee en voz alta, valor, clase). ``goal``: una raya que cruza; ``low``: más bajas."""
    top = max([v for _, _, v, _ in values] + [top, 1]) * 1.12
    items = "".join(f"<li class='{css}'><span class='vh'>{html.escape(said)}</span><b aria-hidden='true'>{fmt(v, decimals if v < 10 else 0) if round(v) else ''}</b>"
                    f"<i aria-hidden='true' style='height:{max(v / top * 100, 1.5 if v else 0):.1f}%'></i><small aria-hidden='true'>{label}</small></li>" for label, said, v, css in values)
    line = f"<span class='cb-goal' style='bottom:{goal / top * 100:.1f}%' aria-hidden='true'>{fmt(goal, 0)}</span>" if goal else ""
    return f"<div class='cb{' is-tight' if len(values) > MONTHS_BACK else ''}{' is-low' if low else ''}'>{line}<ul>{items}</ul></div>"


def week_card(a: Analysis) -> str:
    """Lo de esta semana, las últimas 12 y tu año. Vacío si nunca hiciste cardio con el reloj."""
    found = weeks(a)
    if not found:
        return ""
    now, past, today = found[-1], found[:-1], a.today.date
    title, text = next_step(a, now)
    share = min(now.minutes / GOAL, 1) * 100
    ring = (f"<section class='card cd-now'><div class='cd-ring' style='--p:{share:.1f}' role='img' aria-label='{now.minutes:.0f} de {GOAL} minutos esta semana'><b>{now.minutes:.0f}</b>"
            f"<small>de {GOAL} min</small></div><div><h3>{title}</h3><p>{text}</p></div></section>")
    reached = sum(w.minutes >= GOAL for w in past)
    drawn = bars([("hoy" if w is now else fmt_short(w.start, today) if (len(found) - 1 - n) % 4 == 0 else "",
                   f"Semana del {fmt_short(w.start, today)}: {w.minutes:.0f} minutos", w.minutes, "is-now" if w is now else "is-ok" if w.minutes >= GOAL else "") for n, w in enumerate(found)],
                 goal=GOAL, top=GOAL)
    said = f"Llegaste a {GOAL} en {reached} de las últimas {len(past)}" if len(past) > 1 else f"La meta es {GOAL}"
    year = [x for x in sessions(a) if x.date >= f"{today.year}-01-01"]
    split = insights.zone_split(a)
    tiles = [(f"{split[0]:.0f}%", "suave, último mes")] if split else []
    tiles += [(str(len(year)), f"{'sesión' if len(year) == 1 else 'sesiones'} en {today.year}"), (f"{sum(x.duration_s or 0 for x in year) / 3600:.0f} h", f"en {today.year}")]
    return (f"{ring}<section class='card'><h3>Minutos por semana</h3><p class='sub muted'>{said}</p>{drawn}</section>"
            f"<ul class='cd-tiles'>{''.join(f'<li><b>{b}</b><span>{t}</span></li>' for b, t in tiles)}</ul>")


def month_card(a: Analysis) -> str:
    """Horas de cardio de cada mes, desde que hay datos de tu reloj."""
    done, today = sessions(a), a.today.date
    if not done:
        return ""
    first, at, found = date.fromisoformat(min(x.date for x in done)).replace(day=1), today.replace(day=1), []
    while at >= first and len(found) < MONTHS_BACK:
        here = [x for x in done if x.date[:7] == at.isoformat()[:7]]
        found.append((at, sum(x.duration_s or 0 for x in here) / 3600, len(here)))
        at = (at - timedelta(days=1)).replace(day=1)
    if len(found) < 2:
        return ""
    found.reverse()
    best = max(found[:-1], key=lambda m: m[1])
    now = found[-1]
    said = f"Llevas {duration(now[1])} en {LONG_MONTHS[today.month - 1]}. Tu mejor mes fue {LONG_MONTHS[best[0].month - 1]}, con {duration(best[1])}."
    drawn = bars([(MONTHS[m.month - 1], f"{LONG_MONTHS[m.month - 1]}: {f"{duration(h)}, {n} {'sesión' if n == 1 else 'sesiones'}" if h else 'nada'}", h, "is-now" if m == now[0] else "is-ok" if m == best[0] else "") for m, h, n in found], decimals=1)
    return f"<section class='card'><h3>Horas por mes</h3><p class='sub muted'>{said}</p>{drawn}</section>"
