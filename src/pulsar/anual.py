# Escrito por Matías Hernán
"""Tu año de entrenamiento en una pantalla: cuántas veces entrenaste, cuánto levantaste, tu músculo del año y lo que más creció.

Todo sale de lo que ya anotaste. «Lo que más creció» compara series de verdad, nunca un máximo estimado, y siempre en el mismo gimnasio: los
kilos de una máquina no valen lo mismo en otra. Se mira la mejor serie de tus dos primeras sesiones del año contra la de las tres últimas.
"""

from __future__ import annotations

import html
import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from . import cardio, cuerpo, gym, insights, progresion
from .analysis import Analysis
from .formats import LONG_MONTHS, fmt, fmt_short
from .memoria import once

LEAST = 10  # con menos entrenamientos todavía no hay año que contar
GROWTH = 5.0  # %: desde aquí se dice que creció
FIRST, LAST, SESSIONS, APART = 2, 3, 5, 56  # sesiones que se miran al principio y al final, las que tiene que haber y los días entre medio
TOO_MUCH = 1.8  # casi el doble de peso en un año no es fuerza: lo anotaste de otra forma o cambió la máquina
RUNS = 20  # salidas en el año desde las que se cuentan tus mejores tiempos
DISTANCES = ((1000.0, "1 km"), (5000.0, "5 km"), (10000.0, "10 km"), (21097.5, "Media maratón"), (42195.0, "Maratón"))


@dataclass(frozen=True)
class Month:
    start: date
    workouts: int = 0
    tons: float = 0.0
    hours: float = 0.0
    km: float = 0.0  # corriendo


@dataclass(frozen=True)
class Growth:
    exercise: str
    place: str  # el gimnasio, si tus rutinas lo dicen
    since: date
    before: tuple[float, int]  # (kilos, repeticiones)
    after: tuple[float, int]
    change: float  # %


@dataclass(frozen=True)
class Year:
    year: int
    until: date  # hoy o el 31 de diciembre
    months: tuple[Month, ...]
    workouts: int  # de fuerza
    cardio: int
    tons: float
    hours: float
    streak: int  # semanas seguidas entrenando: hasta hoy o, en un año que terminó, la racha más larga
    km: float  # corriendo
    sets: dict[str, float]  # músculo -> series duras
    weeks: float  # las que lleva
    grew: tuple[Growth, ...]
    times: tuple[tuple[str, float, date], ...]  # tus mejores tiempos: (distancia, segundos, día)

    @property
    def muscle(self) -> tuple[str, float] | None:
        found = {k: v for k, v in self.sets.items() if k != "otros"}
        return max(found.items(), key=lambda kv: kv[1]) if found else None


@once()
def _strength(a: Analysis) -> list[tuple[date, float, float]]:
    """(día, minutos, toneladas) de cada entrenamiento de fuerza: los de Hevy y los que solo anotó el reloj."""
    days = {w.date for w in a.gym}
    found = [(date.fromisoformat(w.date), w.minutes, gym.summarize(w).volume_kg / 1000) for w in a.gym if any(s.working for s in w.sets)]
    found += [(date.fromisoformat(x.date), (x.duration_s or 0) / 60, 0.0) for x in a.activities if insights.is_strength(x) and x.gym is None and x.date not in days]
    return sorted(found)


def _streaks(days: Iterable[date]) -> list[tuple[date, int]]:
    """Cada racha de semanas seguidas: (el lunes de la última, cuántas)."""
    out: list[tuple[date, int]] = []
    for week in sorted({insights.monday(d) for d in days}):
        out.append((week, out.pop()[1] + 1) if out and week - out[-1][0] == timedelta(days=7) else (week, 1))
    return out


def _best(sessions: list[progresion.Session]) -> tuple[float, float, int] | None:
    """(1RM estimado, kilos, repeticiones) de la mejor serie: el estimado solo sirve para elegirla, no se muestra."""
    found = [(e, s.weight_kg or 0.0, int(s.reps or 0)) for x in sessions for s in progresion.straight(x.sets) if (e := progresion.estimate(s.weight_kg or 0.0, s.reps or 0))]
    return max(found) if found else None


def growth(a: Analysis, first: date, last: date) -> list[Growth]:
    h, out = progresion.history(a.gym, a.same_gear), []
    for key in h.exercises:
        for place, every in h.by_gym(key).items():
            done = [x for x in every if first <= x.day <= last]
            if len(done) < SESSIONS or (done[-1].day - done[0].day).days < APART or progresion._kind([s for x in done[-3:] for s in x.sets], h.names[key]) != "peso":
                continue
            old, new = _best(done[:FIRST]), _best(done[-LAST:])
            if not old or not new or new[1] < old[1] or new[1] > old[1] * TOO_MUCH:
                continue
            change = (new[0] / old[0] - 1) * 100
            if change >= GROWTH:
                out.append(Growth(h.names[key], place if place in h.gyms.values() or " y " in place else "", done[0].day, old[1:], new[1:], change))
    best: dict[str, Growth] = {}
    for g in sorted(out, key=lambda g: -g.change):
        best.setdefault(g.exercise, g)
    return list(best.values())


def _times(a: Analysis, first: date, last: date) -> tuple[tuple[str, float, date], ...]:
    runs = [x for x in insights.runs(a) if first.isoformat() <= x.date <= last.isoformat()]
    if len(runs) < RUNS:
        return ()
    out = []
    for meters, name in DISTANCES:
        found = [(s, x.date) for x in runs for m, s in x.best if abs(m - meters) <= meters * 0.002]
        if found:
            out.append((name, min(found)[0], date.fromisoformat(min(found)[1])))
    return tuple(out)


def year(a: Analysis, number: int) -> Year:
    first, last = date(number, 1, 1), min(date(number, 12, 31), a.today.date)
    strength = [x for x in _strength(a) if first <= x[0] <= last]
    moved = [(date.fromisoformat(x.date), (x.duration_s or 0) / 60) for x in cardio.sessions(a)]
    here = [x for x in moved if first <= x[0] <= last]
    by: dict[int, list[float]] = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for day, minutes, tons in strength:
        by[day.month][0] += 1
        by[day.month][1] += tons
        by[day.month][2] += minutes / 60
    for day, minutes in here:
        by[day.month][2] += minutes / 60
    for x in insights.runs(a):
        if first.isoformat() <= x.date <= last.isoformat():
            by[int(x.date[5:7])][3] += (x.distance_m or 0) / 1000
    months = tuple(Month(date(number, m, 1), int(by[m][0]), *by[m][1:]) if m in by else Month(date(number, m, 1)) for m in range(1, last.month + 1))
    every = [x[0] for x in _strength(a)] + [x[0] for x in moved]
    if last < a.today.date:
        streak = max((n for _, n in _streaks(d for d in every if first <= d <= last)), default=0)
    else:  # la semana de ahora puede no haber partido todavía
        streak = next((n for week, n in reversed(_streaks(every)) if insights.monday(last) - week <= timedelta(days=7)), 0)
    dates = sorted(d for d in every if first <= d <= last)
    weeks = max(((last - (dates[0] if dates else first)).days + 1) / 7, 1)
    return Year(number, last, months, len(strength), len(here), sum(x[2] for x in strength), sum(m.hours for m in months), streak,
                sum(m.km for m in months),
                {k: v for k, v in gym.group_sets(a.gym, first, last).items() if v}, weeks, tuple(growth(a, first, last)[:3]), _times(a, first, last))


def years(a: Analysis) -> list[Year]:
    """Los años con algo que contar, primero el que se muestra: el de ahora o, si recién parte, el que terminó."""
    now = a.today.date.year
    found = [y for y in (year(a, n) for n in (now, now - 1)) if y.workouts + y.cardio >= LEAST]
    return found


# ------------------------------------------------------------------ la pantalla
SHARE = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M12 15V4M8 7.5 12 3.5l4 4M6 11.5H5V20h14v-8.5h-1'/></svg>"


def _kg(value: float) -> str:
    return fmt(value, 1 if round(value, 1) % 1 else 0)


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def _count(n: int, one: str, many: str) -> str:
    return f"{fmt(n, 0)} {one if n == 1 else many}"


@dataclass(frozen=True)
class Lead:
    """El número grande y sus barras: kilómetros si corres seguido; si no, entrenamientos de fuerza."""
    value: str
    label: str
    css: str
    bars: tuple[float, ...]


def lead(y: Year, runner: bool) -> Lead:
    if y.km >= 1 and (runner or not y.workouts):
        return Lead(fmt(y.km, 0), "kilómetros corriendo", "yr-cardio", tuple(m.km for m in y.months))
    if not y.workouts:
        return Lead(fmt(y.cardio, 0), "sesiones de cardio", "yr-cardio", ())
    return Lead(fmt(y.workouts, 0), "entrenamientos de fuerza", "yr-fuerza", tuple(float(m.workouts) for m in y.months))


def _tiles(y: Year, runner: bool) -> list[tuple[str, str]]:
    found = [(fmt(y.tons, 0), "toneladas")] if y.tons >= 1 else []
    found.append((f"{fmt(y.hours, 0)} h", "entrenando"))
    if runner and y.workouts:
        found.append((fmt(y.workouts, 0), "de fuerza"))
    if y.streak > 1:
        found.append((str(y.streak), "semanas seguidas"))
    elif y.cardio and not runner:
        found.append((fmt(y.cardio, 0), "de cardio"))
    return found[:3]


def _bars(values: Sequence[float]) -> str:
    top = max(values, default=0)
    if len(values) < 2 or not top:
        return ""
    items = "".join(f"<li{' class=is-top' if round(v) == round(top) else ''}><span class='vh'>{LONG_MONTHS[m].capitalize()}: {fmt(v, 0)}</span><b aria-hidden='true'>{fmt(v, 0) if round(v) else ''}</b>"
                    f"<i aria-hidden='true' style='height:{v / top * 100:.1f}%'></i><small aria-hidden='true'>{LONG_MONTHS[m][0].upper()}</small></li>" for m, v in enumerate(values))
    return f"<ul class='yr-bars'>{items}</ul>"


def _table(y: Year) -> str:
    """Mes por mes, del último al primero."""
    cols = [("Fuerza", [fmt(m.workouts, 0) for m in y.months], y.workouts), ("Toneladas", [fmt(m.tons, 0) for m in y.months], y.tons >= 1),
            ("Km", [fmt(m.km, 0) for m in y.months], y.km >= 10), ("Horas", [fmt(m.hours, 0) for m in y.months], True)]
    cols = [(name, values) for name, values, shown in cols if shown]
    first = next((n for n, m in enumerate(y.months) if m.hours), 0)
    rows = "".join(f"<tr><th scope='row'>{LONG_MONTHS[n].capitalize()}</th>{''.join(f'<td>{values[n]}</td>' for _, values in cols)}</tr>" for n in reversed(range(first, len(y.months))))
    return f"<table class='yr-tab'><thead><tr><th scope='col'>Mes</th>{''.join(f'<th scope=col>{name}</th>' for name, _ in cols)}</tr></thead><tbody>{rows}</tbody></table>"


def _since(g: Growth) -> str:
    return f"{html.escape(g.place)}, desde {LONG_MONTHS[g.since.month - 1]}" if g.place else f"Desde {LONG_MONTHS[g.since.month - 1]}"


def _inside(y: Year, runner: bool, picture: Callable[[str], str]) -> str:
    big = lead(y, runner)
    top = f"<p class='yr-n {big.css}'><b>{big.value}</b>{big.label}</p>"
    bars = f"<div class='{big.css}'>{_bars(big.bars)}</div>"
    tiles = f"<ul class='cd-tiles'>{''.join(f'<li><b>{b}</b><span>{t}</span></li>' for b, t in _tiles(y, runner))}</ul>"
    muscle = ""
    if y.muscle:
        name, sets = y.muscle
        muscle = (f"<section class='card yr-mus'>{cuerpo.mini({k: v / y.weeks for k, v in y.sets.items()}, weekly=True)}<p><span>Tu músculo del año</span>"
                  f"<b>{gym.GROUP_LABELS[name]}</b><span>{_count(round(sets), 'serie dura', 'series duras')}</span></p></section>")
    grew = "".join(f"<li>{picture(g.exercise)}<div><b>{html.escape(g.exercise)}</b><small>{_since(g)}</small></div>"
                   f"<p><s><span class='vh'>Antes </span>{_kg(g.before[0])} × {g.before[1]}</s><strong><span class='vh'>Ahora </span>{_kg(g.after[0])} × {g.after[1]}</strong></p></li>" for g in y.grew)
    grew = f"<section class='card'><h3>Lo que más creció</h3><p class='sub muted'>Tu mejor serie, en kilos × repeticiones</p><ul class='yr-up'>{grew}</ul></section>" if grew else ""
    times = "".join(f"<li><div><b>{name}</b><small>{fmt_short(day, y.until)}</small></div><p><strong>{_clock(s)}</strong></p></li>" for name, s, day in y.times)
    times = f"<section class='card'><h3>Tus mejores tiempos</h3><ul class='yr-up'>{times}</ul></section>" if times else ""
    return top + bars + tiles + (times + muscle + grew if runner else muscle + grew + times)


def _shared(y: Year, runner: bool) -> str:
    """Lo que va en la imagen para compartir. Sin lugares: es lo único que podría decir por dónde andas."""
    big = lead(y, runner)
    data = {"year": y.year, "value": big.value, "label": big.label, "cardio": big.css == "yr-cardio", "bars": [round(v) for v in big.bars],
            "tiles": _tiles(y, runner), "muscle": [gym.GROUP_LABELS[y.muscle[0]], _count(round(y.muscle[1]), "serie dura", "series duras")] if y.muscle else None,
            "rows": [[name, "", _clock(s)] for name, s, _ in y.times] if runner and y.times else
                    [[g.exercise, f"{_kg(g.before[0])} × {g.before[1]}", f"{_kg(g.after[0])} × {g.after[1]}"] for g in y.grew]}
    return html.escape(json.dumps(data, ensure_ascii=False), quote=True)


def card(a: Analysis, picture: Callable[[str], str] = lambda name: "") -> str:
    """«Tu año», con sus meses y el año anterior guardados en una línea cada uno. Vacío si todavía hay poco que contar."""
    found = years(a)
    if not found:
        return ""
    y, before = found[0], found[1:]
    runner = insights.focus(a).runner and y.km >= 1
    start = min((m.start for m in y.months if m.hours), default=date(y.year, 1, 1))
    span = f"De {LONG_MONTHS[start.month - 1]} al {y.until.day} de {LONG_MONTHS[y.until.month - 1]}"
    folds = f"<details class='gy-fold'><summary><b>Mes por mes</b></summary><div class='gy-in'>{_table(y)}</div></details>"
    for old in before:
        big = lead(old, runner)
        folds += (f"<details class='gy-fold'><summary><b>Tu {old.year}</b><span>{big.value} {big.label}</span></summary><div class='gy-in yr'>{_inside(old, runner, picture)}{_table(old)}</div></details>")
    return (f"<section class='group yr' id='tu-ano'><div class='yr-top'><div><p>{span}</p><h2>Tu {y.year}</h2></div>"
            f"<button type='button' class='yr-share' data-year-share='{_shared(y, runner)}' aria-label='Compartir tu {y.year} como imagen'>{SHARE}</button></div>"
            f"{_inside(y, runner, picture)}{folds}</section>")
