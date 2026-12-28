# Escrito por Matías Hernán
"""A qué hora conviene tu próxima salida: la más fresca y, si solo puedes con calor, a qué ritmo partir.

Para cada hora de partida se promedia el aire del rato que vas a correr (una larga que parte fresca puede terminar con calor) y se calcula lo que
costaría, con las mismas reglas que explican tus salidas (clima.py). Se recomiendan las horas que no cuestan más que la mejor; si hay varias,
primero las tuyas de siempre. Si da lo mismo, también se dice.

La recomendación de hoy cambia con el reloj: a las 14 ya no sirve «antes de las 9». Como la página puede quedar abierta, aquí se escribe lo que
corresponde a cada momento del día (``Say.since``) y graficos.js muestra el que toca, aunque no haya internet.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from html import escape
from statistics import mean, median

from . import ajustes, calor, carrera, clima, ejecucion, insights, leccion
from .analysis import Analysis
from .calor import clock
from .formats import fmt

FIRST, LAST = 7, 21  # las horas de partida que se comparan
AHEAD = 2  # días: más allá, el pronóstico por hora ya no es de fiar
EVEN = 8  # segundos por km: si entre la mejor hora y la peor hay menos, da lo mismo
COLD = calor.ZONES[0][1]  # °C: con menos que eso no se recomienda, si hay otra hora
WET = 60  # %: desde cuánto se avisa la lluvia
USUAL_DAYS = 90
FAST = ("umbral", "series", "ritmo", "cambios", "preparacion")  # donde manda el ritmo; en las demás, el pulso
FEW, MINUTES = 3, 40 * 60  # sin plan: con menos salidas que esas no se sabe cuánto corres, y se supone esto


@dataclass(frozen=True)
class Slot:
    """Partir a esa hora."""

    hour: int
    weather: clima.Weather
    wet: float | None
    cost: int  # segundos por km, contra un día fresco
    pace: str  # a qué ritmo saldría el mismo esfuerzo
    slower: bool  # si es más lento que lo que pide tu plan


@dataclass(frozen=True)
class Say:
    """Lo que se recomienda desde esa hora del día."""

    since: int
    title: str
    text: str
    good: tuple[int, ...]
    box: tuple[str, str] = ("", "")  # si solo puedes a otra hora
    short: str = ""  # para Hoy. Vacío: no hay nada que valga la pena decir ahí


@dataclass(frozen=True)
class Hours:
    day: date
    slots: tuple[Slot, ...]
    says: tuple[Say, ...]
    fast: bool


def usual_hours(a: Analysis) -> Counter[int]:
    """A qué horas partes tus salidas."""
    since = (a.today.date - timedelta(days=USUAL_DAYS)).isoformat()
    return Counter(int(r.start[11:13]) for r in insights.runs(a) if r.date >= since and len(r.start) >= 13 and r.start[11:13].isdigit())


def _slots(a: Analysis, day: date, seconds: float, asked: tuple[float, float] | None) -> list[Slot]:
    assert a.forecast is not None
    usual, out = clima.EFFORT * (carrera.usual_excess(a) or 0.0) / 100, []
    cool = calor.pace_at(a, clima.COMFORT)
    for hour in range(FIRST, LAST + 1):
        start = datetime.combine(day, time(hour))
        w = a.forecast.air(start, seconds)
        if w is None or (asked is None and cool is None):
            continue
        wet, planned = a.forecast.wet(start, seconds), ""
        if asked is not None:  # los ritmos del plan ya suponen el calor de estas semanas: solo se baja lo que pase de ahí
            loss = clima.effort_loss(w)
            cost, less = clima.seconds(mean(asked) / (1 - usual), loss), (1 - loss) / (1 - usual)
            slower = clima.seconds(mean(asked), max(0.0, 1 - less)) >= calor.FELT_S
            planned = leccion.between([ajustes.snap(v * less) for v in asked] if slower else asked)
        else:
            pace = calor.pace_at(a, w.felt) or 0.0
            cost, slower, planned = round(pace - (cool or pace)), True, clock(pace)
        out.append(Slot(hour, w, wet, cost, planned, slower))
    return out


def _groups(hours: Sequence[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for h in hours:
        if out and h == out[-1][-1] + 1:
            out[-1].append(h)
        else:
            out.append([h])
    return out


def _when(group: Sequence[int], first: int, last: int) -> str:
    """«antes de las 9», «a partir de las 20», «entre las 17 y las 19»."""
    if group[0] == first:
        return f"antes de las {group[-1] + 1}"
    return f"a partir de las {group[0]}" if group[-1] == last else f"entre las {group[0]} y las {group[-1] + 1}"


def _degrees(slots: Sequence[Slot]) -> str:
    low, high = (round(f(s.weather.temp for s in slots)) for f in (min, max))
    return f"entre {low} y {high}\u00a0°C" if high - low >= 2 else f"unos {round(mean(s.weather.temp for s in slots))}\u00a0°C"


def _box(s: Slot, title: str, asked: tuple[float, float] | None) -> tuple[str, str]:
    if asked is None:
        return title, f"Mantén el mismo pulso y deja que el ritmo baje, cerca de {s.pace} por km. Entrenas igual."
    if not s.slower:
        return title, "Mantén el ritmo de tu plan: ya considera el calor de estas semanas."
    return title, f"Parte a {s.pace} en vez de {leccion.between(asked)}. Es el mismo esfuerzo."


def _say(slots: Sequence[Slot], usual: Counter[int], asked: tuple[float, float] | None, since: int) -> Say:
    best, worst = min(s.cost for s in slots), max(s.cost for s in slots)
    if worst - best < EVEN:
        there = f"Habrá {_degrees(slots)}"
        rain = " Puede llover a cualquier hora." if min(s.wet or 0.0 for s in slots) >= WET else ""
        if worst < EVEN:
            return Say(since, "Cualquier hora sirve", f"{there}: el calor no te va a frenar.{rain}", ())
        s = max(slots, key=lambda s: (usual[s.hour], s.cost))
        box = _box(s, f"Si sales a las {s.hour}", asked)
        if best < EVEN:
            return Say(since, "Cualquier hora sirve", f"{there}, pero entre la hora más fresca y la más calurosa cambian solo unos {worst - best} s por km.{rain}", (), box)
        return Say(since, "Hará calor a la hora que salgas", f"{there}, y eso te frena {'al menos' if worst > best else 'unos'} {best} s por km.{rain}", (), box, f"Hará calor: {_degrees(slots)}")
    by = {s.hour: s for s in slots}
    cheap = [s.hour for s in slots if s.cost < best + calor.FELT_S]
    groups = _groups([h for h in cheap if by[h].weather.felt >= COLD] or cheap)
    first, last = slots[0].hour, slots[-1].hour
    # las tuyas de siempre y, si no hay, las más frescas; a igualdad, las primeras
    group = max(groups, key=lambda g: (sum(usual[h] for h in g), -min(by[h].weather.excess for h in g), -g[0]))
    mine = [by[h] for h in group]
    when = _when(group, first, last)
    text = f"Habrá {_degrees(mine)}."
    rest = [_when(g, first, last) for g in groups if g is not group]
    if rest:
        text += f" También sirve {rest[0]}."
    others = [s for s in slots if s.hour not in cheap and s.cost - best >= EVEN]
    s = max(others, key=lambda s: (usual[s.hour], s.cost))
    more = s.cost - best
    text += f" A las {s.hour} habrá {fmt(s.weather.temp, 0)}\u00a0°C" + (f": el mismo ritmo te costaría unos {more} s más por km." if asked is not None else f" e irías unos {more} s por km más lento.")
    wet = max((x.wet or 0.0 for x in mine), default=0.0)
    if wet >= WET:
        text += f" Puede llover ({fmt(wet, 0)}%)."
    return Say(since, f"Sal {when}", text, tuple(group), _box(s, f"Si solo puedes a las {s.hour}", asked), f"Mejor {when}: {_degrees(mine)}")


def hours(a: Analysis, day: date, seconds: float, asked: tuple[float, float] | None = None) -> Hours | None:
    """La recomendación para salir ese día. ``asked``: los ritmos de sus tramos rápidos, si manda el ritmo. None si no hay pronóstico."""
    if a.forecast is None or not 0 <= (day - a.today.date).days <= AHEAD:
        return None
    slots, usual = _slots(a, day, seconds, asked), usual_hours(a)
    if [s.hour for s in slots] != list(range(FIRST, LAST + 1)):
        return None  # un día a medias no se compara
    says: list[Say] = []
    for since in range(FIRST, LAST + 1):
        new = _say(slots[since - FIRST:], usual, asked, since)
        if not says or (new.title, new.text, new.good, new.box) != (says[-1].title, says[-1].text, says[-1].good, says[-1].box):
            says.append(new)
    return Hours(day, tuple(slots), tuple(says), asked is not None)


def for_session(a: Analysis, s: carrera.Session) -> Hours | None:
    """La de una sesión de tu plan. Una carrera ya tiene su hora."""
    if s.kind in ("carrera", "descanso"):
        return None
    parts = ejecucion.fast_parts(s.steps) if s.kind in FAST else []
    asked = (mean(p[1] for p in parts), mean(p[2] for p in parts)) if parts else None
    return hours(a, s.date, s.seconds, asked)


def without_plan(a: Analysis) -> list[Hours]:
    """Hoy, si todavía no corres, y mañana: un trote suave de los que sueles hacer."""
    today = a.today.date
    recent = [r for r in insights.runs(a) if (today - date.fromisoformat(r.date)).days <= carrera.PULSE_DAYS and r.duration_s]
    seconds = median(r.duration_s or 0.0 for r in recent) if len(recent) >= FEW else MINUTES
    ran = any(r.date == today.isoformat() for r in recent)
    found = (hours(a, today + timedelta(days=i), seconds) for i in range(int(ran), 2))
    return [x for x in found if x is not None]


# ------------------------------------------------------------------ en pantalla


CLOCK = ("<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
         "<circle cx='12' cy='12' r='8.2'/><path d='M12 7.4V12l3 2'/></svg>")
HINT = "Toca una hora para ver a qué ritmo irías"


def _zone(w: clima.Weather) -> tuple[str, str]:
    return next(((key, name) for low, high, key, name in calor.ZONES if w.felt < high), calor.ZONES[-1][2:])


def _tap(s: Slot, fast: bool) -> str:
    wet = f" · lluvia {fmt(s.wet, 0)}%" if s.wet is not None and s.wet >= WET else ""
    return f"A las {s.hour} · {fmt(s.weather.temp, 0)}\u00a0°C · {'parte a' if fast else 'cerca de'} {s.pace}{wet}"


def piece(x: Hours | None, *, dated: bool = False) -> str:
    """La recomendación y las horas en columnas. ``dated``: dice de qué día es."""
    if x is None:
        return ""
    now = x.says[0]
    low, high = min(s.weather.temp for s in x.slots), max(s.weather.temp for s in x.slots)
    base, span = low - 6, max(high - low + 6, 12)  # las columnas comparan entre sí: parten 6 °C bajo la más fresca
    bars = "".join(f"<i class='te-{_zone(s.weather)[0]}{' is-best' if s.hour in now.good else ''}' data-h='{s.hour}' data-t='{escape(_tap(s, x.fast), quote=True)}' "
                   f"style='height:{(s.weather.temp - base) / span * 100:.0f}%'>{f'<b>{fmt(s.weather.temp, 0)}</b>' if i % 2 == 0 else ''}</i>" for i, s in enumerate(x.slots))
    under = "".join(f"<small>{s.hour if i % 2 == 0 else ''}</small>" for i, s in enumerate(x.slots))
    zones = dict.fromkeys(_zone(s.weather) for s in sorted(x.slots, key=lambda s: s.weather.felt))
    key = "".join(f"<li class='te-{k}'>{name}</li>" for k, name in zones) + f"<li class='is-best' data-mh-key{'' if now.good else ' hidden'}>la mejor hora</li>"
    data = json.dumps({"dia": x.day.isoformat(), "dice": [[s.since, s.title, s.text, s.good, *s.box, s.short] for s in x.says]}, ensure_ascii=False, separators=(",", ":"))
    told = f"Temperatura por hora de partida: {', '.join(f'a las {s.hour}, {fmt(s.weather.temp, 0)} grados' for s in x.slots)}"
    return (f"<section class='mh' data-mh='{escape(data, quote=True)}'>{f'<p class=mh-day data-mh-day={x.day.isoformat()}></p>' if dated else ''}"
            f"<h4 data-mh-title>{escape(now.title)}</h4><p class='mh-text' data-mh-text>{escape(now.text)}</p>"
            f"<p class='mh-read' data-mh-read aria-live='polite'>{HINT}</p><div class='mh-bars' role='img' aria-label='{escape(told, quote=True)}'>{bars}</div><div class='mh-x' aria-hidden='true'>{under}</div>"
            f"<ul class='mh-key' aria-hidden='true'>{key}</ul>"
            f"<div class='mh-box' data-mh-box{'' if now.box[0] else ' hidden'}><b>{escape(now.box[0])}</b><p>{escape(now.box[1])}</p></div>"
            "<p class='mh-note'>Grados arriba, hora de partida abajo. Es un pronóstico: puede cambiar.</p></section>")


def fold(a: Analysis) -> str:
    """En Correr, si no hay un plan que diga qué toca: hoy y mañana, y se ve el que todavía sirve."""
    found = [x for x in without_plan(a) if x.slots]
    if not found:
        return ""
    return (f"<details class='gy-fold' data-mh-in='correr'><summary><b>A qué hora salir</b><span data-mh-short>{escape(brief(found[0].says[0]))}</span></summary>"
            f"<div class='gy-in'>{''.join(piece(x, dated=True) for x in found)}</div></details>")


def brief(s: Say) -> str:
    """«antes de las 9», para el lado de un título."""
    text = s.title.removeprefix("Sal ")
    return text[:1].lower() + text[1:]


def short(x: Hours | None) -> str:
    """La línea de Hoy, o vacío si da lo mismo la hora."""
    return x.says[0].short if x is not None else ""


def today_line(x: Hours | None) -> str:
    """En la tarjeta de Hoy: una línea que se abre con un toque."""
    if x is None or not any(s.short for s in x.says):
        return ""
    return (f"<details class='td-steps td-hours' data-mh-in='hoy'{'' if short(x) else ' hidden'}><summary>{CLOCK}<span data-mh-short>{escape(short(x))}</span></summary>{piece(x)}</details>")
