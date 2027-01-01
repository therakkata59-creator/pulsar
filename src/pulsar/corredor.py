# Escrito por Matías Hernán
"""Correr sin un plan armado: tu carrera, cuánto llevas esta semana y cómo repartir lo que falta, tus kilómetros y tus mejores tiempos.

La meta de la semana es lo que tú ya corres (``usual``), no un número de tabla. Si vuelves de dos semanas o más sin correr va menos, igual que con un plan
(ajustes.BACK), y desde ahí nunca más de un 30% por semana (``goal``). Después de una carrera no hay meta: primero te recuperas. La salida larga nunca pasa
del 10% sobre la más larga del último mes (insights.run_limit). Con un plan armado, todo esto lo reemplaza carrera_vista.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

from . import ajustes, cardio, carrera, gym, insights, resfrio, trote
from .analysis import Analysis
from .formats import WEEKDAYS, fmt, fmt_short, join_words

WEEKS = 12  # las que se muestran, además de la de ahora
LONG_SHARE = 0.5  # la parte de la semana que se lleva la salida larga
SHORTEST = 3  # km: menos que esto no se propone
ENOUGH = 0.92  # con esta parte de tu semana de siempre, ya está hecha
MARKS = ((1000.0, "1 km"), (5000.0, "5 km"), (10000.0, "10 km"), (21097.5, "Media"), (42195.0, "Maratón"))
SHOWN = 4
AWAY, LOST = 2, 4  # semanas seguidas sin correr: desde aquí se vuelve de a poco; desde aquí, se parte de nuevo
YEAR = 365
LONGS = 5
SAME = 0.15  # % por semana: menos que esto es ir igual


@dataclass(frozen=True)
class Mark:
    label: str
    seconds: float
    day: date


def distance_of(name: str) -> float | None:
    """Los kilómetros que dice el nombre de tu carrera: «Media maratón», «10K», «Corrida 5 km»."""
    plain = gym.plain(name)
    if re.search(r"\b(?:media|medio|half)\b", plain):
        return carrera.HALF
    if re.search(r"\bmaraton\b", plain):
        return carrera.MARATHON
    said = re.search(r"\b(\d{1,2})\s*k(?:m|ms)?\b", plain)
    km = float(said.group(1)) if said else 0.0
    return next((k for k in (carrera.HALF, carrera.MARATHON) if km and abs(k - km) < 0.5), km) or None


def marks(a: Analysis) -> list[Mark]:
    """Tu mejor tiempo del último año en cada distancia, según los tramos que mide el reloj."""
    since, best = (a.today.date - timedelta(days=YEAR)).isoformat(), {}
    for r in insights.runs(a):
        if r.date < since:
            continue
        for metres, seconds in r.best:
            if metres not in best or seconds < best[metres].seconds:
                label = next((name for m, name in MARKS if abs(m - metres) < 1), "")
                best[metres] = Mark(label, seconds, date.fromisoformat(r.date))
    return [best[m] for m in sorted(best) if best[m].label]


def _past(a: Analysis) -> list[float]:
    """Los kilómetros de tus últimas 6 semanas, sin contar la de ahora."""
    return [km for _, km, _ in insights.run_weeks(a, 7)[:-1]]


def usual(a: Analysis) -> int:
    """Lo que corres en una semana tuya, sin contar la de ahora: el promedio de las últimas 4 o, si hubo flojas, el 80% de tus dos mejores de 6."""
    past = _past(a)
    return round(max(sum(past[-4:]) / 4, 0.8 * sum(sorted(past)[-2:]) / 2))


def goal(a: Analysis) -> int:
    """Lo que te conviene correr esta semana: lo de siempre, o menos si vienes de una pausa."""
    past, most = _past(a), usual(a)
    out = next((n for n, km in enumerate(reversed(past)) if km >= SHORTEST), len(past))
    if out >= LOST:
        return 0
    if out >= AWAY:
        return min(most, round(ajustes.BACK[0][1] * mean(sorted(past)[-2:])))
    paused = any(max(past[n:n + AWAY]) < SHORTEST for n in range(len(past) - AWAY))
    return min(most, round(carrera.WEEK_JUMP * max(past[-2:]))) if paused else most


def _calm(a: Analysis) -> bool:
    """¿Hoy manda otra cosa y no los kilómetros: una zona que cuidas, un resfrío o la carrera que recién corriste?"""
    return trote.current(a) is not None or resfrio.current(a) is not None or carrera.raced(a) is not None


def share_out(a: Analysis, left: float) -> dict[date, int]:
    """Cómo repartir lo que falta en los días en que sueles correr, con la larga en su día. Vacío si ya no quedan días."""
    today, (days, long_day) = a.today.date, carrera.usual_days(a)
    ran = carrera.ran_today(a)
    ahead = [insights.monday(today) + timedelta(days=d) for d in days if d > today.weekday() or (d == today.weekday() and not ran)]
    if not ahead:
        return {}
    limit, wanted = insights.run_limit(a), max(goal(a) * LONG_SHARE, SHORTEST)
    top = int(min(wanted, limit.limit_km) if limit else wanted) or SHORTEST
    out: dict[date, int] = {}
    for n, day in enumerate(sorted(ahead, key=lambda d: d.weekday() != long_day)):
        km = min(round(left / (len(ahead) - n)) if day.weekday() != long_day else top, top, round(left))
        if km >= SHORTEST:
            out[day] = km
            left -= km
    return dict(sorted(out.items()))


def next_step(a: Analysis, done: float) -> tuple[str, str]:
    """(lo primero que se lee, cómo llegar a lo de siempre con los días que quedan)."""
    if (care := trote.current(a)) is not None:
        return "De a poco", f"Mientras cuidas {care.name}, manda cada salida: no persigas los kilómetros."
    if (cold := resfrio.current(a)) is not None:
        step = cold.step(a.today.date)
        return ("De a poco", f"{'Volviendo de' if cold.back(a.today.date) else 'Con'} un resfrío, trotes suaves de {resfrio.JOG[step]} min o menos: no persigas los kilómetros.") if step else (
            "Descansa", "Con fiebre o malestar no se corre. Vuelves después de un día entero sin eso.")
    if (race := carrera.raced(a)) is not None:
        return "Recupérate de tu carrera", f"Hasta el {fmt_short(race[1], a.today.date)}, descansa los primeros días y después solo trotes suaves y cortos: no persigas los kilómetros."
    target = goal(a)
    if target < SHORTEST:
        return "Vuelve de a poco", "Dos salidas de 20 min, trote y caminata, bastan para empezar."
    left, back = target - done, target < usual(a)
    if done >= target * ENOUGH:
        return "Semana cumplida", f"Llevas {fmt(done, 0)} km, " + ("lo justo para volver. La próxima semana subes un poco." if back else "lo tuyo de siempre. Si quieres más, que sea suave.")
    title, plan = f"{'Vuelve de a poco: te' if back else 'Te'} faltan {fmt(left, 0)} km", share_out(a, left)
    if not plan:
        return title, "No los recuperes de una vez: el lunes parte una semana nueva."
    parts = [f"{km}{' km' if n == 0 else ''} {'hoy' if day == a.today.date else 'el ' + WEEKDAYS[day.weekday()]}" for n, (day, km) in enumerate(plan.items())]
    said = f"{join_words(parts)}, {'suave' if len(plan) == 1 else 'suaves'}."
    if sum(plan.values()) < left * 0.85:
        return title, f"No hace falta alcanzarlos todos: {said}"
    return title, f"Por ejemplo, {said}"


def week_card(a: Analysis) -> str:
    """Esta semana, los kilómetros de las últimas 12 y tus mejores tiempos. Vacío si el reloj no tiene salidas tuyas."""
    found = insights.run_weeks(a, WEEKS + 1)
    while found and not found[0][1]:
        found.pop(0)
    if not found:
        return ""
    today, target, done, own = a.today.date, 0 if _calm(a) else goal(a), found[-1][1], usual(a)
    title, text = next_step(a, done)
    share = min(done / target, 1) * 100 if target else 0
    ring = (f"<section class='card cd-now'><div class='cd-ring' style='--p:{share:.1f}' role='img' aria-label='{done:.0f} de {target} kilómetros esta semana'><b>{done:.0f}</b>"
            f"<small>de {target} km</small></div><div><h3>{title}</h3><p>{text}</p></div></section>" if target else
            f"<section class='card cd-now'><div><h3>{title}</h3><p>{text}</p></div></section>")
    past = found[:-1]
    reached = sum(km >= own for _, km, _ in past)
    bars = cardio.bars([("hoy" if n == len(found) - 1 else fmt_short(start, today) if (len(found) - 1 - n) % 4 == 0 else "",
                         f"Semana del {fmt_short(start, today)}: {km:.0f} km, la más larga de {longest:.0f}", km,
                         "is-now" if n == len(found) - 1 else "is-ok" if own and km >= own else "") for n, (start, km, longest) in enumerate(found)],
                       goal=own, top=own, low=True)
    said = f"{reached} de {len(past)} sobre {own}" if len(past) > 1 and own else ""
    return f"{ring}<section class='card'><div class='cr-top'><h3>Kilómetros por semana</h3><p class='sub muted'>{said}</p></div>{bars}</section>{marks_card(a)}"


def marks_card(a: Analysis) -> str:
    found = marks(a)[-SHOWN:]
    if not found:
        return ""
    items = "".join(f"<li><span>{m.label}</span><b>{insights.clock(m.seconds)}</b><small>{fmt_short(m.day, a.today.date)}</small></li>" for m in found)
    return f"<section class='card cr-marks'><h3>Tus mejores tiempos</h3><ul>{items}</ul></section>"


def _best_at(a: Analysis, km: float | None) -> Mark | None:
    """Tu mejor tiempo del último año en esa distancia."""
    return next((m for m in marks(a) if km and any(abs(metres / 1000 - km) < 0.35 and m.label == label for metres, label in MARKS)), None)


def race_line(a: Analysis, name: str) -> str:
    """Lo que ya hiciste en la distancia de tu carrera, si se sabe cuál es: un dato, no un pronóstico."""
    mine = _best_at(a, distance_of(name))
    if mine is None:
        return ""
    what = {"Media": "tu mejor media", "Maratón": "tu mejor maratón"}.get(mine.label, f"tus mejores {mine.label}")
    return f"{what[:1].upper()}{what[1:]}: <b>{insights.clock(mine.seconds)}</b>"


def _facts(a: Analysis, fit: carrera.Fitness, race_km: float | None = None) -> str:
    rate = fit.moving
    trend = ("—", "faltan salidas") if rate is None else ("Mejor", f"{fmt(rate)}% por semana") if rate >= SAME else ("Más lento", f"{fmt(-rate)}% por semana, sin contar el calor" if a.heat.runs else "el calor también influye") if rate <= -SAME else ("Igual", "sin un cambio claro en dos meses")
    limit = insights.run_limit(a)
    mine = _best_at(a, race_km)
    first = ((f"Tu mejor {mine.label.lower()}" if mine.label[:1] == "M" else f"Tus mejores {mine.label}", insights.clock(mine.seconds), f"el {fmt_short(mine.day, a.today.date)}") if mine
             else ("Hoy harías 10 km en", fit.said, "estimado"))
    rows = [first, ("Vienes", *trend)]
    if limit:
        rows.append(("Tu salida más larga", f"{fmt(limit.longest_km, 0)} km", f"la próxima, hasta {limit.said}"))
    return "<dl class='wk-facts cr-facts'>" + "".join(f"<div><dt>{k}</dt><dd>{v}<small>{n}</small></dd></div>" for k, v, n in rows) + "</dl>"


def _paces(a: Analysis, fit: carrera.Fitness) -> str:
    low, high = carrera.easy_hr(a)
    rows = [("suave", "Suave", fit.easy_speed, f"Pulso de {low} a {high}: puedes conversar"), ("umbral", "Exigente", carrera.threshold_speed(fit.ten_s), "Lo que aguantas una hora"),
            ("series", "Rápido", carrera.speed(fit.ten_s, 5), "Series de 3 a 5 minutos")]
    items = "".join(f"<li class='cr-{key}'><i aria-hidden='true'></i><div><b>{name}</b><small>{text}</small></div><strong>{insights.pace(v).replace(' min/km', '')}<small> /km</small></strong></li>"
                    for key, name, v, text in rows)
    return f"<section class='card cr-paces'><h3>Tus ritmos</h3><ul>{items}</ul></section>"


def _longs(a: Analysis) -> str:
    rows = [r for r in insights.long_runs(a, LONGS) if insights.is_run(r)]
    if not rows:
        return ""
    top = max(r.distance_m or 0 for r in rows) or 1
    items = "".join(f"<li class='{'is-ok' if (r.decoupling or 0) < insights.DURABLE else ''}'><span>{fmt_short(date.fromisoformat(r.date), a.today.date)}</span>"
                    f"<span class='cr-bar' role='img' aria-label='{'Firme hasta el final' if (r.decoupling or 0) < insights.DURABLE else 'Te costó el final'}'><i style='--w:{(r.distance_m or 0) / top * 100:.0f}'></i></span>"
                    f"<b>{fmt((r.distance_m or 0) / 1000, 0)} km</b></li>" for r in reversed(rows))
    return (f"<section class='card cr-longs'><h3>Tus salidas largas</h3><ul>{items}</ul>"
            "<ul class='km-legend'><li class='g-bien'>Firme hasta el final</li><li class='g-ojo'>Te costó el final</li></ul><p class='fine'>Te costó el final si, al mismo ritmo, tu pulso subió 5% o más en la segunda mitad. "
            "El calor y la falta de agua también lo suben.</p></section>")


def progress_card(a: Analysis, race_km: float | None = None, *, paces: bool = True) -> str:
    """Tu forma de hoy, tus ritmos y cómo terminas las salidas largas. ``race_km``: la distancia de tu plan, para ver tu mejor tiempo en ella.
    ``paces``: False si el plan ya trae los suyos."""
    fit = carrera.fitness(a)
    if fit is None or not insights.runs(a):
        return ""
    return _facts(a, fit, race_km) + (_paces(a, fit) if paces else "") + _longs(a)

