# Escrito por Matías Hernán
"""Lo que te hace rendir: qué mueve tu fuerza de verdad, buscado en tus propios entrenamientos y noches.

Cada ejercicio se compara consigo mismo, en el mismo gimnasio y contra su propia tendencia de esas semanas (``scores``): así no se confunde
estar progresando con haber tenido un buen día. Después se separan los días por la hora, el sueño, el descanso o la carga, y solo se muestra lo que
se repite: el intervalo del 95% (remuestreo por bloques de días seguidos) tiene que dejar fuera el cero; a lo demás que se mira de paso se le pide
el 99%, porque buscando en muchas cosas alguna sale por casualidad. Lo que no se nota también se dice.

Se mira con lo hecho hasta el domingo pasado, para que no cambie de un día a otro. Es lo que muestran tus datos, no una prueba de que una cosa
cause la otra: para eso están las pruebas de 4 semanas (prueba.py).
"""

from __future__ import annotations

import html
import math
import random
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean, pstdev
from typing import Any

from . import gym, insights, progresion
from .formats import WEEKDAYS, fmt, join_words

NIGHT = 19  # desde qué hora se cuenta como noche
BANDS = ((0, 12, "antes 12"), (12, 15, "12 a 15"), (15, 19, "15 a 19"), (19, 21, "19 a 21"), (21, 24, "desde 21"))
MIN_SESSIONS = 60  # días con fuerza medida para decir algo
MIN_SIDE = 25  # y a cada lado de la comparación
MIN_BAND = 12
SURE = 0.99  # para lo que se mira de paso
MIN_PAIRS = 20
NEAR = 42  # días alrededor con que se compara cada sesión
ODD = 25.0  # % de diferencia que ya es otra máquina u otro modo de anotar
BLOCK, TRIES = 10, 1000  # días seguidos por bloque y remuestreos
FAILED = 9.75  # RPE desde el que una serie fue al fallo
SHORT_GAP, SHORT_Z = 0.4, 3.0  # horas de menos, y qué tan claro tiene que ser, para nombrar las noches cortas


@dataclass(frozen=True)
class Effect:
    """Cuánto cambia, en %, con su intervalo del 95%."""

    value: float
    low: float
    high: float
    n: int

    @property
    def clear(self) -> bool:
        return self.low > 0 or self.high < 0


@dataclass(frozen=True)
class Study:
    sessions: int
    nights: int
    bands: tuple[tuple[str, float, int], ...]  # (franja, % contra tu nivel, sesiones)
    late: Effect | None  # entrenar de noche contra el resto del día
    failure: Effect | None  # repeticiones de las dos series que siguen, si la primera fue al fallo
    short: tuple[tuple[int, ...], float, float] | None  # (noches de la semana en que duermes menos, horas, horas en las demás)
    factors: tuple[tuple[str, Effect], ...]  # lo demás que se miró

    @property
    def found(self) -> bool:
        return bool((self.late and self.late.clear) or (self.failure and self.failure.clear) or self.short)

    @property
    def handicap(self) -> float:
        """Lo que se le suma a la fuerza de una sesión de noche para compararla con una de día."""
        return -self.late.value / 100 if self.late and self.late.clear else 0.0


def scores(h: progresion.History) -> list[tuple[date, str, float]]:
    """(día, músculo, % contra lo esperado ese día) de cada ejercicio con peso: una recta sobre las sesiones de alrededor, sin contar la propia."""
    out = []
    for ex in h.exercises:
        for sessions in h.by_gym(ex).values():
            points = [(x.day, math.log(max(v)), x.sets[0].muscle) for x in sessions
                      if (v := [e for s in progresion.straight(x.sets) if (s.reps or 0) <= 25 and (e := progresion.estimate(s.weight_kg or 0, s.reps or 0, min(progresion.rir(s, 9.0), 4)))])]
            for i, (day, value, muscle) in enumerate(points):
                near = [((d - day).days, v) for j, (d, v, _) in enumerate(points) if j != i and abs((d - day).days) <= NEAR]
                if sum(x < 0 for x, _ in near) < 2 or not any(x > 0 for x, _ in near):
                    continue
                weights = [1 - (x / (NEAR + 7)) ** 2 for x, _ in near]
                total = sum(weights)
                mx, my = (sum(k * p[c] for k, p in zip(weights, near)) / total for c in (0, 1))
                spread = sum(k * (x - mx) ** 2 for k, (x, _) in zip(weights, near))
                slope = sum(k * (x - mx) * (v - my) for k, (x, v) in zip(weights, near)) / spread if spread else 0.0
                off = (value - (my - slope * mx)) * 100
                if abs(off) < ODD:
                    out.append((day, gym.group_of(muscle), off))
    return out


def by_day(rows: Sequence[tuple[date, str, float]]) -> dict[date, float]:
    """La fuerza de cada día: el promedio de sus ejercicios, sin los extremos."""
    found: dict[date, list[float]] = defaultdict(list)
    for day, _, off in rows:
        found[day].append(off)
    return {d: mean(sorted(v)[len(v) // 5: len(v) - len(v) // 5]) for d, v in sorted(found.items()) if len(v) >= 3}


def compare(rows: Sequence[tuple[bool, float]], sure: float = 0.95) -> Effect | None:
    """La diferencia entre los marcados y los demás, en el orden en que pasaron."""
    def gap(some: Sequence[tuple[bool, float]]) -> float | None:
        yes, no = [v for k, v in some if k], [v for k, v in some if not k]
        return mean(yes) - mean(no) if yes and no else None

    marked = sum(k for k, _ in rows)
    if min(marked, len(rows) - marked) < MIN_SIDE:
        return None
    rnd, n = random.Random(7), len(rows)
    tries = []
    for _ in range(TRIES):
        some = [rows[(at + k) % n] for at in (rnd.randrange(n) for _ in range(n // BLOCK + 1)) for k in range(BLOCK)][:n]
        if (x := gap(some)) is not None:
            tries.append(x)
    return effect(gap(rows) or 0.0, tries, len(rows), sure)


def effect(value: float, tries: list[float], n: int, sure: float = 0.95) -> Effect:
    tries.sort()
    out = (1 - sure) / 2
    return Effect(value, tries[int(len(tries) * out)], tries[min(int(len(tries) * (1 - out)), len(tries) - 1)], n)


def failure(h: progresion.History) -> Effect | None:
    """Las repeticiones de la segunda y la tercera serie, si la primera fue al fallo o no: mismo ejercicio, gimnasio y peso."""
    found: dict[tuple[str, str, float], tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    for ex in h.exercises:
        for place, sessions in h.by_gym(ex).items():
            for x in sessions:
                sets = progresion.straight(x.sets)[:3]
                if len(sets) == 3 and len({s.weight_kg for s in sets}) == 1 and sets[0].rpe is not None:
                    found[ex, place, sets[0].weight_kg or 0.0][sets[0].rpe < FAILED].append((sets[1].reps or 0) + (sets[2].reps or 0))
    gaps = [(mean(yes) / mean(no) - 1) * 100 for yes, no in found.values() if yes and no and mean(no)]
    if len(gaps) < MIN_PAIRS:
        return None
    rnd = random.Random(7)
    return effect(mean(gaps), [mean(rnd.choices(gaps, k=len(gaps))) for _ in range(TRIES)], len(gaps))


def short_nights(wellness: Mapping[str, Any]) -> tuple[tuple[int, ...], float, float] | None:
    """Las noches de la semana en que duermes claramente menos. El dato lleva la fecha en que despiertas: la noche es la del día anterior."""
    nights: dict[int, list[float]] = defaultdict(list)
    for day, w in wellness.items():
        if w.sleep_h:
            nights[(date.fromisoformat(day).weekday() - 1) % 7].append(w.sleep_h)
    if len(nights) < 7 or min(len(v) for v in nights.values()) < 8:
        return None
    usual = mean(x for v in nights.values() for x in v)
    low = tuple(sorted(sorted((d for d in nights if mean(nights[d]) < usual - 0.25), key=lambda d: mean(nights[d]))[:2]))
    if not low:
        return None
    few, rest = ([x for d, v in nights.items() if (d in low) is side for x in v] for side in (True, False))
    gap, error = mean(rest) - mean(few), math.sqrt(pstdev(few) ** 2 / len(few) + pstdev(rest) ** 2 / len(rest))
    return (low, mean(few), mean(rest)) if gap >= SHORT_GAP and error and gap / error >= SHORT_Z else None


def _thirds(days: Sequence[date], value: Callable[[date], float | None], score: Mapping[date, float]) -> Effect | None:
    """El tercio más alto contra el más bajo de una medida."""
    found = [(d, v) for d in days if (v := value(d)) is not None]
    if len(found) < MIN_SIDE * 3:
        return None
    ranked = sorted(v for _, v in found)
    low, high = ranked[len(ranked) // 3], ranked[-len(ranked) // 3]
    return compare([(v >= high, score[d]) for d, v in found if v <= low or v >= high], SURE) if high > low else None


def study(workouts: Sequence[gym.GymWorkout], wellness: Mapping[str, Any], today: date, same: Any = None) -> Study | None:
    """Todo lo que se busca. None si todavía hay pocos entrenamientos."""
    cut = insights.monday(today).isoformat()
    done = [w for w in workouts if w.date < cut]
    if len(done) < MIN_SESSIONS:
        return None
    h = progresion.history(done, same)
    rows = scores(h)
    score = by_day(rows)
    if len(score) < MIN_SESSIONS:
        return None
    days = list(score)
    first: dict[date, gym.GymWorkout] = {}
    for w in sorted(done, key=lambda w: w.start):
        first.setdefault(date.fromisoformat(w.date), w)
    hour = {d: first[d].start.hour for d in days}
    bands = tuple((label, mean(v), len(v)) for low, high, label in BANDS if len(v := [score[d] for d in days if low <= hour[d] < high]) >= MIN_BAND)
    tons: dict[date, float] = defaultdict(float)
    trained: dict[str, list[date]] = defaultdict(list)
    for w in done:
        day = date.fromisoformat(w.date)
        tons[day] += gym.summarize(w).volume_kg
        for g in {gym.group_of(s.muscle) for s in w.sets if s.hard}:
            trained[g].append(day)

    def slept(d: date) -> float | None:
        w = wellness.get(d.isoformat())
        return w.sleep_h if w and w.sleep_h else None

    def rested(d: date, group: str) -> int | None:
        before = [(d - x).days for x in trained[group] if x < d]
        return min(before) if before else None

    rest = [(k >= 5, off) for d, g, off in sorted(rows) if (k := rested(d, g)) is not None and (k <= 3 or k >= 5)]
    factors = [("Dormir poco la noche anterior", _thirds(days, lambda d: -s if (s := slept(d)) else None, score)),
               ("Cinco días o más de descanso", compare(rest, SURE)),
               ("Venir de una semana muy cargada", _thirds(days, lambda d: sum(tons.get(d - timedelta(days=k), 0.0) for k in range(1, 8)), score))]
    return Study(len(done), sum(1 for w in wellness.values() if w.sleep_h), bands, compare([(hour[d] >= NIGHT, score[d]) for d in days]), failure(h), short_nights(wellness),
                 tuple((name, x) for name, x in factors if x))


def fair(workouts: Sequence[gym.GymWorkout], found: Study | None) -> tuple[gym.GymWorkout, ...]:
    """Tus entrenamientos, con lo que hay que descontar en los de noche para compararlos con los de día (progresion.session_level)."""
    extra = found.handicap if found else 0.0
    return tuple(replace(w, handicap=extra if w.start.hour >= NIGHT else 0.0) if extra or w.handicap else w for w in workouts)


# ------------------------------------------------------------------ cómo se ve


def _pct(value: float) -> str:
    return f"{fmt(abs(value))}% {'menos' if value < 0 else 'más'}"


def hours(h: float) -> str:
    whole, minutes = divmod(round(h * 60), 60)
    return f"{whole} h {minutes:02d}"


def _hour_card(s: Study) -> str:
    if not s.late or not s.late.clear:
        return ""
    worse = s.late.value < 0
    top = max(max((abs(v) for _, v, _ in s.bands), default=1), 1)
    bars = "".join(f"<li><span class='vh'>{label}: {fmt(v, signed=True)}%, {n} sesiones</span><span class='{'is-low' if v < 0 else ''}' style='--h:{abs(v) / top * 100:.0f}%' aria-hidden='true'><b>{fmt(v, signed=True)}%</b></span>"
                   f"<small aria-hidden='true'>{label}</small></li>" for label, v, n in s.bands)
    chart = f"<ul class='rd-hours'>{bars}</ul>" if len(s.bands) > 2 else ""
    said = f"Desde las {NIGHT} h levantas <b>{_pct(s.late.value)}</b>." + (" Pulsar lo descuenta al comparar tus sesiones: si de noche igualas lo del día, mejoraste." if worse else "")
    return f"<section class='rd-card'><h3>{'Entrena temprano si puedes' if worse else 'De noche rindes más'}</h3><p class='sub muted'>Tu fuerza según la hora</p>{chart}<p class='rd-do'>{said}</p></section>"


def card(s: Study | None) -> str:
    """«Lo que te hace rendir», completa de un vistazo. Vacío si no hay nada claro que contar."""
    if s is None or not s.found:
        return ""
    two = ""
    if s.failure and s.failure.clear:
        two += (f"<section class='rd-card'><h3>Partir al fallo</h3><p class='rd-big'>{fmt(s.failure.value, 0, signed=True)}%</p><p>repeticiones en las dos series que siguen</p></section>")
    if s.short:
        days, few, rest = s.short
        two += (f"<section class='rd-card is-sleep'><h3>Noches cortas</h3><p class='rd-big'>{hours(few)}</p><p>{join_words([WEEKDAYS[d] for d in days])}; las demás, {hours(rest)}</p></section>")
    some = [(name, x) for name, x in s.factors if x.clear]
    none = [name for name, x in s.factors if not x.clear]
    rows = "".join(f"<li class='is-some'><span>{html.escape(name)}: <b>{_pct(x.value)}</b></span></li>" for name, x in some) + "".join(f"<li>{html.escape(name)}</li>" for name in none)
    rest_ = f"<section class='rd-card rd-none'><h3>{'Lo demás que miré' if some else 'No se notó en tu fuerza'}</h3><ul>{rows}</ul>{'<p class=fine>Con = no se notó en tu fuerza.</p>' if some and none else ''}</section>" if rows else ""
    base = f"{s.sessions} entrenamientos" + (f" y {s.nights} noches" if s.nights else "")
    return f"{_hour_card(s)}{f'<div class=rd-two>{two}</div>' if two else ''}{rest_}<p class='fine'>Se revisa solo, cada lunes: ya van {base}.</p>"


def headline(s: Study) -> str:
    """Lo principal, para la línea cerrada."""
    if s.late and s.late.clear:
        return f"De noche, {_pct(s.late.value)}"
    return "Partir al fallo te resta" if s.failure and s.failure.clear and s.failure.value < 0 else "Tus noches cortas" if s.short else ""
