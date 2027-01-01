# Escrito por Matías Hernán
"""Índice de forma fI (diseño propio).

Eficiencia de cada carrera al aire libre (en cinta la velocidad la estima la muñeca):

    EF = velocidad ajustada por pendiente / (FC − FC reposo)      [metros por latido]

La EF baja cuando la intensidad sube, así que se corrige con tu propia relación
entre EF y FC (pendiente de Theil–Sen entre tus carreras) y se lleva a tu FC típica.

    Nivel (fI_abs)  = promedio de la EF corregida con peso e^(−días/42): tu historia acumulada.
    Tendencia (fI)  = tanh((nivel a 14 días / nivel a 42 días − 1) / 5%),
                      atenuada cuando hay pocas carreras recientes.

fI > 0: la misma FC te lleva más lejos que en tus semanas anteriores (mejorando).
fI < 0: te cuesta más (perdiendo forma o fatiga acumulada).

La EF cambia sola de una salida a otra (en una persona real, cerca de un 7%), y con eso la tendencia también se mueve sin que cambies nada.
Por eso solo se dice que mejoras o empeoras cuando pasa de lo que se movería por azar (``margin``).

El calor también baja la EF: si se sabe la temperatura de la carrera, esa parte se devuelve antes (clima.py, analysis.py).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from statistics import median

EFFICIENCY_TYPES = frozenset({"running", "track_running", "trail_running"})
WARMUP_S = 300.0  # los primeros 5 minutos la FC todavía está subiendo
MIN_VALID_S = 600.0
MIN_SPEED, MAX_SPEED = 1.5, 7.0  # m/s: fuera de esto es caminar, detenerse o un salto del GPS
MIN_HR_ABOVE_REST = 20.0
MAX_GAP_S = 30.0
MIN_RUNS_FOR_SLOPE = 8
MIN_RUNS_FOR_LEVEL = 3
LEVEL_DAYS = 42.0
TREND_DAYS = 14.0
TREND_SCALE = 0.05  # un 5% de diferencia entre niveles da fI ≈ ±0,76
FULL_EVIDENCE = 2.0  # "carreras recientes" (con peso) para que la tendencia valga completa
SURE = 2.0  # cuántas veces lo que se mueve sola la tendencia tiene que cambiar para decir que corres mejor o peor
SPREAD, SPREAD_LEAST, SPREAD_RUNS = 0.06, 0.02, 9  # lo que cambia la EF de una salida a otra: mientras no se conoce, lo mínimo, y las salidas para conocerlo

Sample = tuple[float | None, float | None, float | None, float | None]  # (segundo, FC, vel., vel. GAP)


def run_efficiency(samples: Sequence[Sample], hr_rest: float) -> tuple[float, float] | None:
    """(EF en m/latido sobre reposo, FC media de los tramos usados), o None si no alcanza."""
    distance = beats = covered = hr_time = 0.0
    for (t0, hr, speed, gap), following in zip(samples, samples[1:]):
        t1 = following[0]
        v = gap if gap is not None else speed
        if t0 is None or t1 is None or hr is None or v is None or t0 < WARMUP_S:
            continue
        if not MIN_SPEED <= v <= MAX_SPEED or hr < hr_rest + MIN_HR_ABOVE_REST:
            continue
        dt = min(t1 - t0, MAX_GAP_S)
        if dt <= 0:
            continue
        distance += v * dt
        beats += (hr - hr_rest) * dt
        covered += dt
        hr_time += hr * dt
    if covered < MIN_VALID_S or beats <= 0:
        return None
    return distance / beats * 60.0, hr_time / covered


STEADY_SKIP_S, STEADY_JUMP = 180.0, 1.12  # desde el minuto 3, un rato un 12% más rápido que todo lo anterior ya es otro ritmo
STEADY_SPAN, STEADY_LEAST_S = 0.08, 300.0  # cuánto tiene que durar ese rato: un 8% de la salida, y 5 minutos o más
DECOUPLING_MIN_S = 3600.0  # solo fondos de 1 hora o más
DECOUPLING_SKIP_S = 600.0  # sin los primeros 10 minutos: la FC todavía está subiendo


def steady(samples: Sequence[Sample]) -> bool:
    """¿Fue de un tirón, sin apurar a propósito en el camino? Series, umbral o un final a ritmo de carrera son otra cosa; ir bajando el ritmo, no."""
    points = [(t, v) for t, _, speed, gap in samples if t is not None and (v := gap if gap is not None else speed) is not None and t >= STEADY_SKIP_S and MIN_SPEED <= v <= MAX_SPEED]
    steps = [(min(t1 - t0, MAX_GAP_S), v) for (t0, v), (t1, _) in zip(points, points[1:]) if t1 > t0]
    total = sum(dt for dt, _ in steps)
    span = max(total * STEADY_SPAN, STEADY_LEAST_S)
    if total < span * 2:
        return True
    times, metres = [0.0], [0.0]
    for dt, v in steps:
        times.append(times[-1] + dt)
        metres.append(metres[-1] + v * dt)
    j = 0
    for i, t in enumerate(times):
        if t < STEADY_LEAST_S:
            continue
        while j < len(times) - 1 and times[j] < t + span:
            j += 1
        if times[j] < t + span:
            return True
        if (metres[j] - metres[i]) / (times[j] - t) >= metres[i] / t * STEADY_JUMP:
            return False
    return True


def decoupling(samples: Sequence[Sample]) -> float | None:
    """Desacople pulso:velocidad de un fondo, en %: cuánto pulso de más por metro en la segunda mitad.

    Compara latidos por metro (FC / velocidad ajustada por pendiente) entre la primera y la segunda
    mitad del tiempo en movimiento, sin los primeros 10 minutos. Cuanto más bajo, más «durable»:
    tu pulso no se despega de tu ritmo con el paso de los kilómetros (Maunder et al., 2021;
    Smyth et al., 2022). El calor también lo sube. Solo dice algo si fuiste parejo: con series, o con
    un final a ritmo de carrera, el pulso cambia porque cambió el ritmo.
    """
    if not steady(samples):
        return None
    parts: list[tuple[float, float, float]] = []
    for (t0, hr, speed, gap), following in zip(samples, samples[1:]):
        t1 = following[0]
        v = gap if gap is not None else speed
        if t0 is None or t1 is None or hr is None or v is None or t0 < DECOUPLING_SKIP_S:
            continue
        if not MIN_SPEED <= v <= MAX_SPEED or hr <= 0:
            continue
        dt = min(t1 - t0, MAX_GAP_S)
        if dt > 0:
            parts.append((dt, hr, v))
    covered = sum(p[0] for p in parts)
    if covered + DECOUPLING_SKIP_S < DECOUPLING_MIN_S:
        return None
    halves = [[0.0, 0.0], [0.0, 0.0]]  # [latidos, metros] de cada mitad
    elapsed = 0.0
    for dt, hr, v in parts:
        half = halves[0 if elapsed < covered / 2 else 1]
        half[0] += hr * dt
        half[1] += v * dt
        elapsed += dt
    (beats1, meters1), (beats2, meters2) = halves
    if min(beats1, meters1, beats2, meters2) <= 0:
        return None
    return ((beats2 / meters2) / (beats1 / meters1) - 1.0) * 100.0


def theil_sen(points: Sequence[tuple[float, float]]) -> float:
    """Pendiente robusta: la mediana de las pendientes entre todos los pares."""
    slopes = [
        (y2 - y1) / (x2 - x1)
        for i, (x1, y1) in enumerate(points)
        for x2, y2 in points[i + 1:]
        if x2 != x1
    ]
    return median(slopes) if slopes else 0.0


@dataclass(frozen=True)
class RunEfficiency:
    activity_id: int
    date: date
    ef: float  # m/latido sobre reposo
    hr: float  # FC media de los tramos usados
    ef_adj: float  # corregida a la FC de referencia


def adjust_for_intensity(
    runs: Sequence[tuple[int, date, float, float]],
) -> tuple[list[RunEfficiency], float, float]:
    """Corrige cada EF a tu FC típica. Devuelve (carreras, pendiente EF/lpm, FC de referencia)."""
    if not runs:
        return [], 0.0, 0.0
    slope = theil_sen([(hr, ef) for _, _, ef, hr in runs]) if len(runs) >= MIN_RUNS_FOR_SLOPE else 0.0
    hr_ref = median(hr for _, _, _, hr in runs)
    adjusted = [
        RunEfficiency(activity_id, day, ef, hr, ef - slope * (hr - hr_ref))
        for activity_id, day, ef, hr in runs
    ]
    return sorted(adjusted, key=lambda r: r.date), slope, hr_ref


def weighted_level(runs: Sequence[tuple[date, float]], day: date, tau: float) -> tuple[float | None, float, int]:
    """Promedio con peso e^(−antigüedad/tau) de las carreras hasta ``day``.

    Devuelve (nivel, suma de pesos, cantidad de carreras consideradas).
    """
    total = weights = 0.0
    count = 0
    for run_day, value in runs:
        age = (day - run_day).days
        if age < 0:
            break
        w = math.exp(-age / tau)
        total += w * value
        weights += w
        count += 1
    return (total / weights if weights else None), weights, count


def spread(values: Sequence[float]) -> float:
    """Cuánto cambia tu EF de una salida a la siguiente, en partes de uno. Se mira de a dos seguidas: así una mejora lenta no cuenta como variación."""
    steps = [abs(math.log(y / x)) for x, y in zip(values, values[1:]) if x > 0 and y > 0]
    return max(median(steps) / 0.954, SPREAD_LEAST) if len(steps) >= SPREAD_RUNS - 1 else SPREAD  # la mediana de |x − y| es 0,954 desvíos


def margin(runs: Sequence[tuple[date, float]], day: date) -> float:
    """Desde qué tendencia se puede decir que algo cambió ese día: por debajo, se movería igual aunque corrieras siempre igual."""
    known = [(d, v) for d, v in runs if d <= day]
    if not known:
        return 1.0
    short, long = ([math.exp(-(day - d).days / tau) for d, _ in known] for tau in (TREND_DAYS, LEVEL_DAYS))
    alone = spread([v for _, v in known]) * math.sqrt(sum((x / sum(short) - y / sum(long)) ** 2 for x, y in zip(short, long)))
    return math.tanh(SURE * alone / TREND_SCALE) * min(1.0, sum(short) / FULL_EVIDENCE)


def form_series(
    runs: Sequence[tuple[date, float]], days: Sequence[date]
) -> tuple[list[float | None], list[float | None]]:
    """Nivel (fI_abs) y tendencia (fI) para cada día. ``runs`` debe venir ordenado por fecha."""
    levels: list[float | None] = []
    trends: list[float | None] = []
    for day in days:
        long_level, _, count = weighted_level(runs, day, LEVEL_DAYS)
        short_level, evidence, _ = weighted_level(runs, day, TREND_DAYS)
        if long_level is None or short_level is None or count < MIN_RUNS_FOR_LEVEL:
            levels.append(None)
            trends.append(None)
            continue
        change = short_level / long_level - 1.0
        trends.append(math.tanh(change / TREND_SCALE) * min(1.0, evidence / FULL_EVIDENCE))
        levels.append(long_level)
    return levels, trends
