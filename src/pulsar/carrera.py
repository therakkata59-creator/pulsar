# Escrito por Matías Hernán
"""Tu plan para una carrera: en qué forma estás, qué tiempo es razonable y qué sesión toca cada día.

1. **Tu forma de hoy** (``fitness``): cuánto tardarías en correr 10 km. Sale de hasta tres fuentes, y se usa la del medio: tus
   mejores tramos de las últimas 26 semanas, el ritmo que llevarías a tu pulso de umbral según tu eficiencia y lo que predice
   Garmin. Nunca queda más lenta que lo que ya corriste. Un tramo de hace semanas se trae a hoy con lo que cambió tu pulso (``kept``): mientras
   sigues un plan casi nada va a fondo, y sin esto cumplir los ritmos pedidos se leía como haber empeorado. Además se mira de dónde vienes (``history``): cuánto mejoras por semana, tu mejor
   forma del año y los kilómetros que ya aguantaste.
2. **Otras distancias** (``time_for``): la fórmula de Riegel con exponente 1,07. Calza bien hasta la media maratón, pero en maratón
   da 10 minutos de menos a la mitad de los corredores (Vickers y Vertosick, 2016): por eso se suma un recargo, mayor mientras
   menos kilómetros corres por semana.
3. **Hasta dónde puedes llegar** (``outlook``): en 10 km, los aficionados mejoraron entre 3,6 y 5% en 10 semanas, corriendo 5 o 6 días (Muñoz y cols.,
   2014), y en 12 semanas un 2,9% con un plan fijo y un 6,2% con uno que se ajustaba a su recuperación (Nuuttila y cols., 2022). De ahí salen el tiempo razonable
   y el ambicioso. Más allá, la meta se puede elegir igual, pero la app lo dice.
4. **Las semanas** (``volumes``): los kilómetros suben de a poco desde lo que corres hoy, con una semana más suave cada cuatro (una regla práctica: ningún
   estudio la probó). De una semana a la otra nunca más de un 30%, tampoco después de la suave: en 5.200 corredores el total de la semana no se asoció a lesiones
   (Frandsen y cols., 2025), pero en dos estudios más chicos los saltos grandes sí (Nielsen y cols., 2014; Damsted y cols., 2019). Y la puesta a punto al final (Bosquet y cols., 2007; Wang y cols., 2023; Smyth y Lawlor, 2021). Ninguna salida larga pasa en más de un 10% a la más larga del mes
   anterior, que es lo que más se asoció a lesiones (Frandsen y cols., 2025).
5. **Las sesiones** (``build``): la mayoría suaves, por pulso, y una o dos con ritmo por semana, sin pasar del 20% del tiempo: en pirámide. Con polos no
   se ha visto una diferencia clara en los tiempos (Rosenblat y cols., 2025; Silva Oliveira y cols., 2024).

El plan se guarda en la base del perfil (tabla ``meta``). Los cambios según cómo estés son de ajustes.py; el envío al reloj, de
reloj.py.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from statistics import mean, median, pstdev
from typing import Any

from . import clima, db, efficiency, gym, insights, plan_semanal
from .analysis import RACE_PLAN_KEY, ActivityMetrics, Analysis
from .formats import fmt
from .memoria import once

RIEGEL = 1.07
HALF, MARATHON = 21.0975, 42.195
MIN_KM, MAX_KM = 3.0, 50.0
MIN_DAYS, MAX_DAYS = 2, 6
MAX_WEEKS = 52
EFFORT_DAYS = 112  # 16 semanas: hasta aquí un tramo vale aunque no haya pulso con qué ponerlo al día
KEPT_DAYS = 182  # 26 semanas: y hasta aquí, si tu pulso dice cuánto cambiaste desde entonces
PULSE_DAYS = 56
LTHR_SHARE = 0.89  # del pulso máximo, si Garmin no sabe tu umbral
EASY_LOW, EASY_HIGH = 0.72, 0.89  # del pulso de umbral: lo suave termina antes de que cueste conversar
EASY_SPEED = 0.80  # del ritmo de 10 km: para calcular cuánto dura una salida suave
GAIN, BEST_GAIN, GAIN_WEEKS = 0.10, 0.18, 26.0  # 3,7% y 6,7% en 12 semanas, y cada vez menos
USUAL_RATE = 0.35  # % por semana que mejora la gente con un plan: contra esto se mira tu propio avance
RATE_WEEKS, RATE_RUNS = 8, 6
RATE_SURE = 2.0  # cuántas veces lo que esa cifra se mueve sola es un cambio claro: repartiendo al azar salidas de verdad, con menos se decía «mejoras» o «bajaste» 6 de cada 10 veces
FORM_LOOSE = 1.5  # la mediana de tus salidas y tus mejores tramos se mueven más que un promedio perfecto: también medido repartiendo al azar salidas de verdad
RATE_APART = 0.5  # cuánto se aparta una persona de lo habitual, en partes de ello: con más azar que esto, tu propio avance pesa menos en la proyección
PULL_LOW, PULL_HIGH, PULL_BACK = 0.9, 1.15, 0.35  # cuánto pesa tu avance: poco hacia abajo (puede ser el calor), más si recuperas una forma que ya tuviste
MOST_GAIN = 1.6
FADE = 0.0005  # un tramo de hace más de 6 semanas cuenta un poco menos por cada día, si tu pulso no dice que sigues igual
KEPT_FROM, KEPT_RUNS = 14, 4  # desde cuántos días se mira tu pulso para poner al día un tramo, y con cuántas salidas a cada lado
DAYS_GAIN = {2: 0.75, 3: 0.92, 4: 1.0, 5: 1.05, 6: 1.08}
CALM_DAYS = 5  # los últimos días antes de la carrera
FAST_SHARE = 0.20  # del tiempo de la semana va a ritmo, como mucho: los mejores corren suave el 80% o más de sus kilómetros (Haugen y cols., 2022) y 92 planes de maratón piden de 18 a 24% a ritmo o más rápido (Knopp y cols., 2024)
BLOCK_PART, FIRST_PART = 0.65, 0.6  # de esa parte: lo más que se lleva la larga con ritmo y lo que se lleva la primera de dos sesiones
CAN_RUN_KM = 5.0  # quien corrió esto de una vez en el último año no parte de cero

LEGS = ("cuadriceps", "isquios", "gluteos", "pantorrillas")
HARD = ("largo", "umbral", "series", "ritmo", "cambios", "preparacion")
NAMES = {"suave": "Rodaje suave", "rectas": "Rodaje con rectas", "largo": "Salida larga", "umbral": "Umbral", "series": "Series",
         "ritmo": "Ritmo de carrera", "cambios": "Cambios de ritmo", "caminata": "Trote y caminata", "activacion": "Activación",
         "carrera": "Tu carrera", "preparacion": "Carrera de preparación"}
WHY = {
    "suave": "La mayoría de tus kilómetros van así: construyen tu base sin cansarte para las sesiones que importan.",
    "rectas": "Suave, con unas rectas cortas al final para mantener las piernas ágiles. No son a fondo: termina cada una con ganas de más.",
    "largo": "Es la sesión que más prepara para la distancia. El ritmo da lo mismo: lo que cuenta es terminar con ganas de más.",
    "umbral": "Un ritmo exigente pero que controlas: sube la velocidad que puedes sostener mucho rato.",
    "series": "Tramos rápidos con descanso: suben tu techo, y tu ritmo de carrera se siente más fácil.",
    "ritmo": "El ritmo exacto de tu meta, para que el día de la carrera lo conozcas de memoria.",
    "cambios": "Un primer paso hacia lo rápido, en tramos cortos y con pausas para recuperarte.",
    "caminata": "Alternar trote y caminata te deja sumar minutos sin sobrecargar las piernas. Caminar es parte del entrenamiento.",
    "activacion": "Corta a propósito: no mejora tu forma, solo te deja las piernas despiertas para la carrera.",
    "carrera": "Parte a tu ritmo, no al de los demás: los primeros kilómetros tienen que sentirse fáciles.",
    "preparacion": "Una carrera más corta antes de la tuya: prueba tu ritmo, tu calentamiento y tus nervios. Córrela fuerte, pero no a morir.",
}
MODES = {"carrera": "Una carrera", "rapido": "Bajar mi tiempo", "mantener": "Mantenerme", "volver": "Volver a correr"}
MODE_WEEKS = {"rapido": (6, 8, 10, 12), "mantener": (4, 8, 12), "volver": (6, 8, 10)}  # semanas que se ofrecen en cada uno
TUNE_BEFORE, TUNE_GAP = 7, 14  # la carrera de preparación: desde una semana desde hoy y hasta dos antes de la tuya


# ------------------------------------------------------------------ tiempos y distancias


def between(x: float, points: Sequence[tuple[float, float]]) -> float:
    """Interpola en línea recta entre puntos ordenados; fuera de ellos se queda en el borde."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def _clip(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def penalty(km: float, weekly: float) -> float:
    """Lo que se suma al tiempo de Riegel en lo largo, según cuánto corres por semana: en maratón, 4% con 64 km semanales (los
    10 minutos o más de la mitad de los corredores de Vickers y Vertosick) y hasta 12% con muy pocos, que es un ajuste propio."""
    half = _clip(0.06 - 0.002 * (weekly - 10), 0.0, 0.06)
    marathon = _clip(0.10 - 0.0015 * (weekly - 25), 0.01, 0.12)
    return between(math.log(km), ((math.log(10), 0.0), (math.log(HALF), half), (math.log(MARATHON), max(marathon, half))))


def time_for(ten_s: float, km: float, weekly: float) -> float:
    """El tiempo en esa distancia de alguien que corre 10 km en ``ten_s`` segundos."""
    return ten_s * (km / 10) ** RIEGEL * (1 + penalty(km, weekly))


def ten_for(seconds: float, km: float, weekly: float) -> float:
    """Al revés: los 10 km que equivalen a ese tiempo."""
    return seconds / ((km / 10) ** RIEGEL * (1 + penalty(km, weekly)))


def speed(ten_s: float, km: float) -> float:
    """m/s a los que correrías esa distancia (sin el recargo de lo largo: es para ritmos de entrenamiento)."""
    return km * 1000 / (ten_s * (km / 10) ** RIEGEL)


def threshold_speed(ten_s: float) -> float:
    """El ritmo que aguantarías una hora."""
    km = 10 * (3600 / ten_s) ** (1 / RIEGEL)
    return km * 1000 / 3600


# ------------------------------------------------------------------ tu forma de hoy


@dataclass(frozen=True)
class Fitness:
    ten_s: float  # en cuánto correrías 10 km hoy
    weekly_km: float  # lo que corres por semana (últimas 4, sin castigar una semana floja)
    longest_km: float  # tu salida más larga de los últimos 30 días
    runs: int  # salidas en 6 semanas
    best_year_km: float  # la más larga del último año
    sources: tuple[str, ...]  # tramos | pulso | garmin
    easy: float = 0.0  # m/s a tu pulso suave (0: se supone)
    rate: float | None = None  # % por semana que vienes mejorando (negativo: bajando); None si no hay con qué saberlo
    best_ten: tuple[float, date] | None = None  # tu mejor forma del último año
    peak_week: tuple[float, date] | None = None  # tu mejor promedio de 4 semanas del último año, en km
    noise: float = 0.0  # cuánto se mueve ``rate`` sola, aunque no cambies nada

    @property
    def easy_speed(self) -> float:
        return self.easy or speed(self.ten_s, 10) * EASY_SPEED

    @property
    def said(self) -> str:
        """Tu tiempo de 10 km, como se dice en todas partes: al medio minuto, porque es una estimación."""
        return insights.clock(round(self.ten_s / 30) * 30)

    @property
    def moving(self) -> float | None:
        """Cuánto mejoras por semana, si se distingue de lo que varías de una salida a otra; 0 si no. None si no hay con qué saberlo."""
        return self.rate if self.rate is None or abs(self.rate) > RATE_SURE * self.noise else 0.0

    @property
    def pull(self) -> float:
        """Cuánto más (o menos) que el promedio se espera que mejores, según cómo vienes avanzando. Recuperar una forma que ya tuviste
        es más rápido que ganarla por primera vez: por eso ahí el tope es mayor."""
        if self.rate is None:
            return 1.0
        behind = _clip((self.ten_s / self.best_ten[0] - 1) / 0.05, 0, 1) if self.best_ten else 0.0
        sure = min(0.6 * _clip(self.runs / 10, 0, 1), RATE_APART**2 / (RATE_APART**2 + (self.noise / USUAL_RATE) ** 2))
        return _clip(1 + sure * (self.rate / USUAL_RATE - 1), PULL_LOW, PULL_HIGH + PULL_BACK * behind)

    @property
    def new(self) -> bool:
        """Hace semanas que no corres (o nunca): se parte con trote y caminata."""
        return self.runs < 3

    @property
    def solid(self) -> bool:
        return len(self.sources) >= 2 and self.runs >= 4


def _days_ago(day: str, today: date) -> int:
    return (today - date.fromisoformat(day)).days


def threshold_hr(a: Analysis) -> float:
    return a.athlete.lthr or a.athlete.hr_max * LTHR_SHARE


def easy_hr(a: Analysis) -> tuple[int, int]:
    top = threshold_hr(a)
    return round(top * EASY_LOW), round(top * EASY_HIGH)


def weekly_km(a: Analysis) -> float:
    """Tus kilómetros por semana: el promedio de 28 días o, si hubo una semana floja, el 80% de tus dos mejores de las últimas 6."""
    today = a.today.date
    weeks = [0.0] * 6
    for r in insights.runs(a):
        k = _days_ago(r.date, today) // 7
        if 0 <= k < 6:
            weeks[k] += (r.distance_m or 0.0) / 1000
    return max(sum(weeks[:4]) / 4, 0.8 * mean(sorted(weeks)[-2:]))


def efforts(runs: Iterable[ActivityMetrics], day: date, weekly: float, window: int = EFFORT_DAYS, *, excess: float | None = None,
            worth: Callable[[date, date], float | None] | None = None) -> list[tuple[float, ActivityMetrics, float, float]]:
    """(10 km equivalentes, salida, metros, segundos) de tus mejores tramos hasta ese día, del mejor al peor.
    ``excess``: como si todas hubieran sido con ese calor (clima.Weather.excess); ``worth``: cuánto vale hoy un tiempo de ese día (``kept``)."""
    out = []
    for r in runs:
        ago = _days_ago(r.date, day)
        if 0 <= ago <= window and (times := worth(date.fromisoformat(r.date), day) if worth else 1 + FADE * max(ago - 42, 0)):
            fresh = (1 - clima.effort_loss(r.weather)) / (1 - clima.EFFORT * excess / 100) if excess is not None and r.weather else 1.0
            out += [(ten_for(s, m / 1000, weekly) * times * fresh, r, m, s) for m, s in r.best if m >= 1600]
    return sorted(out, key=lambda x: x[0])


def form_noise(a: Analysis, then: date, now: date) -> float:
    """Cuánto se mueve sola tu forma (``form``) entre dos fechas, en partes de uno: con lo que varías de una salida a otra, dos meses iguales nunca dan
    el mismo número. Mientras más salidas comparten las dos fechas, menos."""
    one, two = ({x.activity_id for x in a.activities if x.ef_adj and 0 <= _days_ago(x.date, day) <= PULSE_DAYS} for day in (then, now))
    if not one or not two:
        return 0.0
    apart = 1 / len(one) + 1 / len(two) - 2 * len(one & two) / (len(one) * len(two))
    return FORM_LOOSE * efficiency.spread([x.ef_adj for x in a.activities if x.ef_adj]) * math.sqrt(max(apart, 0.0))


@once()
def _cool(a: Analysis, day: date) -> float | None:
    """Lo que decía tu pulso ese día, sin contar el calor. None con pocas salidas: una o dos tranquilas no dicen cómo estabas."""
    return _by_pulse(a, insights.runs(a), day, PULSE_DAYS, excess=0.0, least=KEPT_RUNS)


def kept(a: Analysis, then: date, day: date) -> float | None:
    """Por cuánto se multiplica hoy un tiempo de ``then`` (1,02: un 2% más lento). Pasadas 6 semanas vale un poco menos, salvo que tu pulso diga que
    sigues igual; si dice que mejoraste, se cuenta, sin pasar de lo que mejora la gente. Y si dice que bajaste, un tramo de estas 16 semanas pesa lo de
    siempre: ya lo corriste. Uno más viejo vale solo por lo que diga tu pulso. None si no hay cómo saberlo."""
    ago = (day - then).days
    fade = 1 + FADE * max(ago - 42, 0)
    before, now = (_cool(a, then), _cool(a, day)) if ago > KEPT_FROM else (None, None)
    if before is None or now is None:
        return fade if ago <= EFFORT_DAYS else None
    return max(now / before if ago > EFFORT_DAYS else min(now / before, fade), 1 - USUAL_RATE / 100 * ago / 7)


def _by_pulse(a: Analysis, runs: Iterable[ActivityMetrics], day: date, window: int, *, excess: float | None = None, least: int = 2) -> float | None:
    """Los 10 km que correrías según tu eficiencia: los metros de una hora a tu pulso de umbral. Con el calor típico de esas salidas, porque de aquí
    salen los ritmos que te toca entrenar; ``excess``: como si todas hubieran sido con ese calor; ``least``: con menos salidas no se sabe."""
    recent = [(r.ef_adj, r.heat) for r in runs if r.ef_adj is not None and 0 <= _days_ago(r.date, day) <= window]
    if len(recent) < least:
        return None
    beat, level = threshold_hr(a), median(ef for ef, _ in recent) * (1 - (median(h for _, h in recent) if excess is None else a.heat.at(excess)))
    ef = level * (1 + _clip(a.intensity_slope * (beat - a.hr_ref) / level, -0.2, 0.0))
    metres = ef * (beat - a.athlete.hr_rest) / 60 * 3600
    return 3600 * (10000 / metres) ** RIEGEL if metres > 4000 else None


def usual_excess(a: Analysis, window: int = PULSE_DAYS, day: date | None = None) -> float | None:
    """Los °C de más con que sueles correr ahora (o antes de ``day``). None si no se sabe el clima de tus salidas."""
    end = day - timedelta(days=1) if day else a.today.date
    found = [r.weather.excess for r in insights.runs(a) if r.weather and 0 <= _days_ago(r.date, end) <= window]
    return median(found) if found else None


HISTORY_WEEKS = 26
POINT_RUNS, POINT_BEAT = 4, 0.92  # una o dos salidas tranquilas no dicen tu forma: hacen falta 4, o una exigente de verdad


def history(a: Analysis, weeks: int = HISTORY_WEEKS, *, excess: float | None = None) -> list[tuple[date, float]]:
    """Tu forma semana a semana (los 10 km que habrías corrido), con lo que hiciste hasta cada punto. ``excess``: como si todas hubieran sido con ese
    calor, para que el verano no parezca una pérdida de forma. Se cuenta igual que la de hoy (``fitness``), sin la predicción de Garmin: de esa solo
    se conoce la última."""
    runs, today, weekly = insights.runs(a), a.today.date, weekly_km(a)
    out = []
    for k in range(weeks, -1, -1):
        day = today - timedelta(weeks=k)
        near = [r for r in runs if 0 <= _days_ago(r.date, day) <= 42]
        enough = len(near) >= POINT_RUNS
        if enough:
            found = _said(a, runs, day, weekly, excess=excess)
        else:
            hard = efforts([r for r in near if (r.avg_hr or 0) >= threshold_hr(a) * POINT_BEAT], day, weekly, 42, excess=excess)
            found = {"tramos": hard[0][0]} if hard else {}
        if found:
            out.append((day, _middle(found)))
    # una semana rara entre dos parecidas no es un cambio de forma; la última se deja tal cual, para no demorar una mejora
    return [(d, v if i in (0, len(out) - 1) else median((out[i - 1][1], v, out[i + 1][1]))) for i, (d, v) in enumerate(out)]


def rate(points: Sequence[tuple[date, float]], today: date, runs: int) -> float | None:
    """% por semana que vienes mejorando en los últimos dos meses: una recta robusta sobre tu forma de cada semana."""
    recent = [((d - today).days / 7, math.log(v)) for d, v in points if (today - d).days <= RATE_WEEKS * 7]
    return -efficiency.theil_sen(recent) * 100 if len(recent) >= 5 and runs >= RATE_RUNS else None


def rate_noise(a: Analysis, today: date) -> float:
    """Cuánto se mueve ``rate`` sola, en % por semana: lo que varías de una salida a otra, repartido entre las salidas que miran esas semanas."""
    weeks = [-_days_ago(x.date, today) / 7 for x in a.activities if x.ef_adj and 0 <= _days_ago(x.date, today) <= RATE_WEEKS * 7 + 42]
    if len(weeks) < 3 or not (apart := pstdev(weeks)):
        return 0.0
    return efficiency.spread([x.ef_adj for x in a.activities if x.ef_adj]) * 100 / (math.sqrt(len(weeks)) * apart)


def _peak_week(runs: Sequence[ActivityMetrics], today: date) -> tuple[float, date] | None:
    """Tu mejor promedio de 4 semanas seguidas del último año."""
    best = None
    for k in range(48):
        end = today - timedelta(weeks=k)
        km = sum((r.distance_m or 0.0) / 1000 for r in runs if 0 <= _days_ago(r.date, end) < 28) / 4
        if km and (best is None or km > best[0]):
            best = (km, end)
    return best


def _easy_speed(a: Analysis, runs: Sequence[ActivityMetrics], ten: float) -> float:
    """A qué velocidad vas de verdad cuando corres suave: la mediana de tus últimas salidas con pulso suave."""
    top = easy_hr(a)[1]
    found = [r.distance_m / r.duration_s for r in runs if r.type_key in efficiency.EFFICIENCY_TYPES and r.avg_hr and r.avg_hr <= top + 2
             and r.distance_m and r.duration_s and r.distance_m >= 3000 and _days_ago(r.date, a.today.date) <= 84]
    race = speed(ten, 10)
    return _clip(median(found), race * 0.68, race * 0.9) if len(found) >= 3 else 0.0


def _said(a: Analysis, runs: Sequence[ActivityMetrics], day: date, weekly: float, *, excess: float | None = None) -> dict[str, float]:
    """Los 10 km de ese día según tus tramos y según tu pulso."""
    hard = efforts(runs, day, weekly, KEPT_DAYS, excess=excess, worth=lambda then, now: kept(a, then, now))
    pulse = _by_pulse(a, runs, day, PULSE_DAYS, excess=excess)
    return ({"tramos": hard[0][0]} if hard else {}) | ({"pulso": pulse} if pulse else {})


def best_effort(a: Analysis) -> tuple[ActivityMetrics, float, float] | None:
    """El tramo que hoy dice tu forma: (salida, metros, segundos)."""
    hard = efforts(insights.runs(a), a.today.date, weekly_km(a), KEPT_DAYS, worth=lambda then, now: kept(a, then, now))
    return hard[0][1:] if hard else None


def _middle(found: Mapping[str, float]) -> float:
    """El valor del medio, y nunca uno más lento que lo que ya corriste."""
    ten = median(found.values())
    return min(ten, found["tramos"]) if "tramos" in found else ten


@once()
def form(a: Analysis, day: date) -> float | None:
    """Tu forma de ese día, medida siempre igual y sin contar el calor: para saber cuánto cambiaste entre dos fechas."""
    found = _said(a, insights.runs(a), day, weekly_km(a), excess=0.0)
    return _middle(found) if found else None


@once()
def fitness(a: Analysis) -> Fitness | None:
    """Tu forma de hoy y de dónde vienes. None si no hay nada con qué estimarla (ni salidas ni predicción de Garmin)."""
    today, weekly = a.today.date, weekly_km(a)
    runs = insights.runs(a)
    found = _said(a, runs, today, weekly)
    if a.race_guess:
        km = min(a.race_guess, key=lambda k: abs(k - 10))
        found["garmin"] = a.race_guess[km] * (10 / km) ** RIEGEL
    if not found:
        return None
    ten = _middle(found)
    month = [(r.distance_m or 0.0) / 1000 for r in runs if _days_ago(r.date, today) <= insights.SPIKE_WINDOW]
    year = [(r.distance_m or 0.0) / 1000 for r in runs if _days_ago(r.date, today) <= 365]
    ten = _clip(ten, 1560, 7200)
    points = history(a, 52)
    best = min(points, key=lambda p: p[1], default=None)
    return Fitness(ten, weekly, max(month, default=0.0), sum(1 for r in runs if _days_ago(r.date, today) < 42), max(year, default=0.0), tuple(found),
                   easy=_easy_speed(a, runs, ten), rate=rate(points if (now := usual_excess(a)) is None else history(a, 52, excess=now), today, sum(1 for r in runs if _days_ago(r.date, today) <= RATE_WEEKS * 7)),
                   best_ten=(best[1], best[0]) if best else None, peak_week=_peak_week(runs, today), noise=rate_noise(a, today))


# ------------------------------------------------------------------ semanas y kilómetros


def peak_km(km: float, days: int) -> float:
    """A cuántos kilómetros semanales conviene llegar para esa distancia, con esos días."""
    goal = between(km, ((5, 32), (10, 42), (HALF, 52), (MARATHON, 68)))
    return min(goal, days * between(km, ((5, 9), (10, 11), (HALF, 13.5), (MARATHON, 17))))


def taper_weeks(km: float, weeks: int) -> int:
    """Semanas de puesta a punto, contando la de la carrera: 3 en maratón, 2 en lo demás, 1 si hay poco tiempo."""
    wanted = 3 if km > 30 else 2
    return max(1, min(wanted, (weeks + 1) // 3))


TAPER = {1: (0.5,), 2: (0.7, 0.45), 3: (0.8, 0.6, 0.4)}
CALM_EVERY, CALM = 4, 0.85  # cada cuántas semanas una más suave, y cuánto de lo tuyo lleva
WEEK_JUMP = 1.3  # lo más que sube una semana sobre la anterior: con más, los principiantes tuvieron más lesiones propias de sumar distancia (Nielsen y cols., 2014)
ROUNDING = 0.05  # las sesiones se redondean a medio kilómetro: se deja ese margen para no pasar del tope


@dataclass(frozen=True)
class Week:
    km: float
    phase: str  # base | especifica | suave | puesta | carrera


def volumes(weeks: int, start: float, km: float, days: int, known: float = 0.0) -> list[Week]:
    """Los kilómetros de cada semana, desde lo que corres hoy hasta la carrera. ``known``: los que ya aguantaste en tu mejor mes del año;
    hasta ahí se vuelve un poco más rápido. Después de una semana suave, la siguiente tampoco pasa de ``WEEK_JUMP`` sobre ella."""
    taper = taper_weeks(km, weeks)
    building = weeks - taper
    most = max(start * min(1 + weeks / 12, 3), 22 + weeks * 0.6)  # como mucho, el doble de lo que corres hoy en 12 semanas
    top = max(min(peak_km(km, days), max(most, known * 1.1)), start * 0.9)
    out: list[Week] = []
    volume = start
    for i in range(building):
        phase = "especifica" if i >= building * 0.45 else "base"
        if i % CALM_EVERY == CALM_EVERY - 1 and i < building - 1:  # cada cuatro, una más suave para asimilar
            out.append(Week(volume * CALM, "suave"))
            continue
        if i and volume < top:
            volume = min(volume * (1.10 if volume >= max(25, known * 0.85) else 1.15), volume + days, top, out[-1].km * (WEEK_JUMP - ROUNDING))
        out.append(Week(volume, phase))
    out += [Week(volume * share, "carrera" if k == taper - 1 else "puesta") for k, share in enumerate(TAPER[taper])]
    return out


def steady(weeks: int, start: float, grow: float) -> list[Week]:
    """Semanas sin carrera: parten de lo que corres y suben ``grow`` por semana (0 para mantenerte), con una más suave cada cuatro."""
    out, volume = [], start
    for i in range(weeks):
        if i % CALM_EVERY == CALM_EVERY - 1:
            out.append(Week(volume * CALM, "suave"))
            continue
        if i:
            volume = min(volume * (1 + grow), out[-1].km * (WEEK_JUMP - ROUNDING))
        out.append(Week(volume, "base" if grow else "especifica" if i >= weeks * 0.5 else "base"))
    return out


LONG_SHARE = {2: 0.62, 3: 0.52, 4: 0.44, 5: 0.38, 6: 0.34}
BACK_START_KM, BACK_GROW = 8.0, 0.1  # volver a correr: desde unos 8 km por semana, un 10% más cada semana


def long_cap(km: float, easy: float) -> float:
    """La salida larga más larga que vale la pena para esa distancia. Con un tope de tiempo: 2 h 30, y 3 h 15 en maratón."""
    best = between(km, ((5, 10), (10, 14), (HALF, 22), (30, 26), (MARATHON, 32)))  # Fokkema: en media, más de 21 km fue de la mano con llegar antes; en maratón, sobre 35 no mejora
    return min(best, easy * 3.6 * (3.25 if km > 30 else 2.5))


def longs(plan: Sequence[Week], days: int, km: float, longest: float, easy: float) -> list[float]:
    """La salida larga de cada semana, de a medio kilómetro: crece con la semana, sin pasar lo que Pulsar llama «de a poco» (insights.next_long) sobre la más
    larga del último mes. Ya redondeada: si el plan pidiera un poco más que ese tope, después lo retaría por hacerle caso."""
    cap, done, out = long_cap(km, easy), [longest] * 4, []
    for week in plan:
        want = min(week.km * LONG_SHARE[days], cap) * (0.85 if week.phase == "puesta" else 1.0)
        most = insights.next_long(max(done[-4:]))
        out.append(max(_half(want) if _half(want) <= most else half_down(most), 3.0))
        done.append(out[-1])
    return out


# ------------------------------------------------------------------ qué meta es razonable


NEED = ((5, 3.0), (10, 7.0), (HALF, 15.0), (30, 20.0), (MARATHON, 25.0))  # la salida larga que conviene haber hecho: 25 en maratón es de Fokkema y cols. (2020); el resto, regla propia


NEAR_NEED = 0.9


@dataclass(frozen=True)
class Outlook:
    now: float  # lo que harías hoy
    likely: float  # lo razonable para el día de la carrera
    best: float  # si todo sale muy bien
    longest: float  # la salida más larga a la que alcanzas a llegar subiendo de a poco
    need: float  # la que conviene haber hecho
    weeks: float

    @property
    def short(self) -> bool:
        """Falta tiempo para la distancia, no solo para el ritmo."""
        return self.longest < self.need * NEAR_NEED


def known_km(fit: Fitness) -> float:
    return fit.peak_week[0] if fit.peak_week else 0.0


def _start_km(fit: Fitness, days: int) -> float:
    return max(fit.weekly_km, 3.0 * min(days, 3))


GRID_WEEKS = (*range(1, 21), 22, 24, 26, 30, 36, 44, 52)  # entre medio se interpola: así la página, que usa la misma tabla, dice lo mismo


def outlook(fit: Fitness, km: float, weeks: float, days: int = 4) -> Outlook:
    """Hasta dónde puedes llegar en ese plazo."""
    weeks = _clip(weeks, 0.0, MAX_WEEKS)
    now = time_for(fit.ten_s, km, fit.weekly_km)
    high = next(w for w in GRID_WEEKS if w >= weeks)
    top = _outlook_at(fit, km, high, days)
    i = GRID_WEEKS.index(high)
    low = _outlook_at(fit, km, GRID_WEEKS[i - 1], days) if i else replace(top, likely=now, best=now)
    before = GRID_WEEKS[i - 1] if i else 0
    part = (weeks - before) / (high - before)
    return replace(top, likely=low.likely + (top.likely - low.likely) * part, best=low.best + (top.best - low.best) * part, weeks=weeks)


def _outlook_at(fit: Fitness, km: float, weeks: int, days: int) -> Outlook:
    whole = weeks
    start = _start_km(fit, days)
    plan = volumes(whole, start, km, days, known_km(fit))
    grown = max(w.km for w in plan)
    factor = min(DAYS_GAIN[days] * (1.35 if fit.weekly_km < 15 else 1.0) * fit.pull, MOST_GAIN)  # quien corre poco tiene más por ganar
    share = 1 - math.exp(-weeks / GAIN_WEEKS)
    now = time_for(fit.ten_s, km, fit.weekly_km)

    def reach(gain: float) -> float:
        return min(time_for(fit.ten_s * (1 - gain * factor * share), km, grown), now)

    building = longs(plan[: whole - taper_weeks(km, whole)] or plan[:1], days, km, fit.longest_km, fit.easy_speed)
    return Outlook(now, reach(GAIN), reach(BEST_GAIN), max([*building, fit.longest_km]), between(km, NEED), weeks)


def nice(seconds: float, km: float) -> int:
    """Un tiempo redondo para proponer como meta, sin pasarse de exigente."""
    step = 10 if km <= 5 else 30 if km <= 12 else 60 if km <= 25 else 300
    return math.ceil(seconds / step) * step


def verdict(target: float | None, o: Outlook) -> str:
    """libre (sin tiempo) | facil | alcance | ambiciosa | irreal."""
    if target is None:
        return "libre"
    if target > o.now * 1.005:
        return "facil"
    if target >= o.likely * 0.995:
        return "alcance"
    return "ambiciosa" if target >= o.best * 0.995 else "irreal"


# ------------------------------------------------------------------ el plan


@dataclass(frozen=True)
class Goal:
    date: date
    name: str
    km: float
    target: int | None  # segundos; None: solo llegar bien
    days: tuple[int, ...]  # 0 = lunes
    long_day: int
    asked: int | None = None  # el tiempo que escribiste, si elegiste otro
    mode: str = "carrera"  # carrera | rapido (termina en una prueba) | mantener | volver (MODES)
    tune: tuple[date, float] | None = None  # una carrera de preparación: (día, km)

    @property
    def race(self) -> bool:
        """¿Termina en una carrera o una prueba? Mantenerte y volver a correr terminan en una semana como las demás."""
        return self.mode in ("carrera", "rapido")

    def to_dict(self) -> dict[str, Any]:
        d = {"fecha": self.date.isoformat(), "nombre": self.name, "km": self.km, "tiempo": self.target, "dias": list(self.days), "largo": self.long_day}
        if self.mode != "carrera":
            d["modo"] = self.mode
        if self.tune:
            d["preparacion"] = {"fecha": self.tune[0].isoformat(), "km": self.tune[1]}
        return d

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Goal:
        tune = d.get("preparacion")
        return cls(date.fromisoformat(d["fecha"]), d["nombre"], float(d["km"]), d.get("tiempo"), tuple(d["dias"]), int(d["largo"]),
                   mode=d.get("modo") or "carrera", tune=(date.fromisoformat(tune["fecha"]), float(tune["km"])) if tune else None)


@dataclass(frozen=True)
class Session:
    id: str
    date: date
    kind: str
    name: str
    km: float
    seconds: int
    steps: tuple[dict[str, Any], ...]
    week: int  # 1 = la primera del plan
    garmin: dict[str, Any] | None = None  # {"id", "agenda", "fecha", "firma"}: lo que ya está en tu cuenta
    note: str = ""  # por qué cambió

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"id": self.id, "fecha": self.date.isoformat(), "tipo": self.kind, "nombre": self.name, "km": self.km,
                             "s": self.seconds, "pasos": list(self.steps), "semana": self.week}
        if self.garmin:
            d["garmin"] = self.garmin
        if self.note:
            d["nota"] = self.note
        return d

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Session:
        return cls(str(d["id"]), date.fromisoformat(d["fecha"]), d["tipo"], d["nombre"], float(d["km"]), int(d["s"]), tuple(d["pasos"]),
                   int(d["semana"]), d.get("garmin"), d.get("nota", ""))

    @property
    def hard(self) -> bool:
        return self.kind in HARD


@dataclass(frozen=True)
class Plan:
    goal: Goal
    created: date
    start: date  # el lunes de la primera semana
    phases: tuple[str, ...]  # la fase de cada semana
    sessions: tuple[Session, ...]
    ten_start: float  # tu 10 km cuando se calcularon los ritmos
    ten_goal: float  # el que hace falta para tu meta
    paced: date  # cuándo se calcularon
    answers: dict[str, str] = field(default_factory=dict)  # lo que respondiste a cada propuesta
    drop: tuple[int, ...] = ()  # entrenamientos que hay que borrar de tu cuenta de Garmin
    origin: str = "pulsar"  # pulsar | garmin (los trajiste de tu calendario: traer.py)
    lift: tuple[int, ...] = ()  # originales que hay que sacar del calendario, sin borrarlos
    parked: tuple[tuple[int, str], ...] = ()  # originales fuera del calendario: (número, su día), para devolverlos
    unwell: dict[str, str] = field(default_factory=dict)  # «No me siento bien»: motivo, nivel, vuelta, desde, hasta, calma (ajustes.py)
    held: tuple[Session, ...] = ()  # las sesiones como eran antes de ese ajuste, para volver a ellas
    pace_log: tuple[dict[str, Any], ...] = ()  # cada cambio de ritmos: fecha, antes, después, quién y cómo estaban (para deshacer)
    auto: bool = False  # «Mandar solas al reloj»: las próximas 2 semanas quedan en tu Garmin sin tocar nada (reloj.py)
    cared: tuple[Session, ...] = ()  # las sesiones como eran antes de cuidar una zona al correr (trote.py)

    def to_dict(self) -> dict[str, Any]:
        return {"version": 1, "meta": self.goal.to_dict(), "creado": self.created.isoformat(), "inicio": self.start.isoformat(),
                "fases": list(self.phases), "sesiones": [s.to_dict() for s in self.sessions], "diez": [self.ten_start, self.ten_goal],
                "ritmos": self.paced.isoformat(), "respuestas": self.answers, "sobran": list(self.drop), "origen": self.origin, "sacar": list(self.lift),
                "guardados": [list(x) for x in self.parked], "malestar": self.unwell, "apartadas": [s.to_dict() for s in self.held],
                "historial_ritmos": list(self.pace_log), "auto_reloj": self.auto,
                "cuidadas": [s.to_dict() for s in self.cared]}

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Plan:
        return cls(Goal.from_dict(d["meta"]), date.fromisoformat(d["creado"]), date.fromisoformat(d["inicio"]), tuple(d["fases"]),
                   tuple(Session.from_dict(s) for s in d["sesiones"]), float(d["diez"][0]), float(d["diez"][1]),
                   date.fromisoformat(d["ritmos"]), dict(d.get("respuestas") or {}), tuple(d.get("sobran") or ()),
                   d.get("origen") or "pulsar", tuple(d.get("sacar") or ()), tuple((int(n), str(x)) for n, x in d.get("guardados") or ()),
                   dict(d.get("malestar") or {}), tuple(Session.from_dict(s) for s in d.get("apartadas") or ()),
                   tuple(dict(x) for x in d.get("historial_ritmos") or ()), bool(d.get("auto_reloj")),
                   tuple(Session.from_dict(s) for s in d.get("cuidadas") or ()))

    @property
    def weeks(self) -> int:
        return len(self.phases)

    def week_of(self, day: date) -> int:
        return (insights.monday(day) - self.start).days // 7 + 1

    def ten_on(self, day: date) -> float:
        """Los 10 km con que cuenta el plan ese día: de tu forma al partir a la que pide tu meta, en línea recta."""
        span = max((self.goal.date - self.paced).days, 1)
        return self.ten_start + (self.ten_goal - self.ten_start) * _clip((day - self.paced).days / span, 0.0, 1.0)


def load(a: Analysis) -> Plan | None:
    """El plan guardado; None si no hay o si quedó ilegible."""
    if not a.race_plan:
        return None
    try:
        return Plan.from_dict(a.race_plan)
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def save(conn: sqlite3.Connection, plan: Plan | None) -> None:
    with conn:
        db.set_meta(conn, RACE_PLAN_KEY, json.dumps(plan.to_dict() if plan else None, ensure_ascii=False, separators=(",", ":")))


# ---- los pasos de una sesión


def easy_step(hr: tuple[int, int], *, km: float | None = None, s: int | None = None, kind: str = "rodaje") -> dict[str, Any]:
    return {"k": kind, **({"m": round(km * 1000)} if km is not None else {"s": s}), "fc": list(hr)}


def fast_step(v: float, *, km: float | None = None, s: int | None = None, spread: float = 0.015) -> dict[str, Any]:
    """Un tramo a ritmo: de ``v`` −1,5% a +1,5%, en m/s."""
    return {"k": "rapido", **({"m": round(km * 1000)} if km is not None else {"s": s}), "v": [round(v * (1 - spread), 3), round(v * (1 + spread), 3)]}


def rest_step(s: int) -> dict[str, Any]:
    return {"k": "suave", "s": s}


def repeat(times: int, *steps: dict[str, Any]) -> dict[str, Any]:
    return {"x": times, "pasos": list(steps)}


def measure(steps: Iterable[Mapping[str, Any]], easy: float) -> tuple[float, float]:
    """(kilómetros, segundos) de unos pasos. ``easy``: tu velocidad suave, en m/s."""
    km = seconds = 0.0
    for p in steps:
        if "x" in p:
            k, s = measure(p["pasos"], easy)
            km, seconds = km + k * p["x"], seconds + s * p["x"]
            continue
        v = sum(p["v"]) / 2 if "v" in p else {"suave": easy * 0.85, "caminar": 1.5, "recta": easy * 1.35}.get(p["k"], easy)
        metres = p["m"] if "m" in p else p["s"] * v
        km, seconds = km + metres / 1000, seconds + (p["s"] if "s" in p else metres / v)
    return km, seconds


def paced(steps: Iterable[Mapping[str, Any]]) -> float:
    """Los segundos a ritmo de unos pasos: sin el calentamiento, las pausas ni la vuelta a la calma."""
    return sum(paced(p["pasos"]) * p["x"] if "x" in p else 0.0 if p["k"] != "rapido" else p["s"] if "s" in p else p["m"] / (sum(p["v"]) / 2) for p in steps)


RECOVER_DAYS = ((5.0, 3), (10.0, 5), (HALF, 10), (MARATHON, 21))  # días solo suaves después de una carrera: regla práctica


def rested_on(day: date, km: float) -> date:
    """Hasta cuándo ir solo suave después de correr una carrera de esos kilómetros."""
    return day + timedelta(days=round(between(km, RECOVER_DAYS)))


def raced(a: Analysis) -> tuple[date, date] | None:
    """(El día de tu última carrera, hasta cuándo te recuperas de ella), si esos días todavía no terminan."""
    today, plan = a.today.date, load(a)
    known = {day for day, *_ in a.races} | ({plan.goal.date.isoformat()} if plan is not None and plan.goal.race else set())
    since = (today - timedelta(days=RECOVER_DAYS[-1][1])).isoformat()
    ran = [(date.fromisoformat(r.date), (r.distance_m or 0.0) / 1000) for r in insights.runs(a) if since <= r.date <= today.isoformat() and r.date in known]
    if not ran:
        return None
    day = max(ran)[0]
    end = rested_on(day, max(km for when, km in ran if when == day))
    return (day, end) if today <= end else None


def _half(value: float) -> float:
    """De a medio kilómetro."""
    return round(value * 2) / 2


half_down = insights.half_down


def _race_sizes(km: float) -> tuple[float, ...]:
    """Los tramos a ritmo de carrera, en kilómetros, del más corto al más largo."""
    return (0.6, 0.8, 1.0) if km <= 5 else (1.0, 1.5, 2.0) if km <= 12 else (2.0, 3.0, 4.0, 5.0) if km <= 25 else (3.0, 4.0, 5.0, 6.0)


@dataclass(frozen=True)
class _Coach:
    """Lo que hace falta para armar una semana."""

    goal: Goal
    hr: tuple[int, int]
    easy: float
    race: float  # m/s de tu meta

    def make(self, kind: str, day: date, week: int, steps: Sequence[dict[str, Any]], detail: str = "") -> Session:
        km, seconds = measure(steps, self.easy)
        return Session(f"{day.isoformat()}-{kind}", day, kind, f"{NAMES[kind]}{f' {detail}' if detail else ''}", round(km, 1),
                       round(seconds / 60) * 60, tuple(steps), week)

    def around(self, work: Sequence[dict[str, Any]], most: float = math.inf) -> list[dict[str, Any]] | None:
        """Con su calentamiento y su vuelta a la calma, más cortos si así cabe en ``most`` kilómetros. None si ni así: todavía no es para ti."""
        for warm, cool in ((900, 600), (600, 300)):
            out = [easy_step(self.hr, s=warm, kind="calentamiento"), *work, easy_step(self.hr, s=cool, kind="vuelta")]
            if measure(out, self.easy)[0] <= most:
                return out
        return None

    def quality(self, kind: str, ten: float, week: Week, progress: float, most: float = math.inf) -> tuple[list[dict[str, Any]], str]:
        """Los pasos y el nombre de una sesión con ritmo, en proporción a los kilómetros de la semana y sin pasar de ``most`` segundos a ritmo."""
        km, cut = self.goal.km, 0.7 if week.phase in ("suave", "puesta") else 1.0
        if kind == "cambios":
            n = max(min(round(between(progress, ((0, 6), (1, 10))) * cut), round(most / 60) if most < math.inf else 10), 4)
            return [repeat(n, fast_step(speed(ten, 7), s=60, spread=0.03), rest_step(90))], f"{n} × 1 min"
        if kind == "umbral":
            v = threshold_speed(ten)
            total = _clip(min(week.km * 0.14 * 1000 / v / 60 * cut, most / 60), 12, 36)
            each = next((m for m in (12, 10, 8, 6, 5) if total / m >= 2 and m <= 6 + 8 * progress), 5)
            n = int(_clip(round(total / each), 2, 4))
            return [repeat(n, fast_step(v, s=each * 60), rest_step(180 if each >= 10 else 120))], f"{n} × {each} min"
        if kind == "series":
            each = 0.4 if progress < 0.2 and km <= 5 else 0.8 if progress < 0.6 else 1.0
            v = speed(ten, 5)
            n = int(_clip(round(min(_clip(week.km * 0.12, 2.0, 8.0) * cut, most * v / 1000) / each), 3, 10))
            rest = int(_clip(round(each * 1000 / v * 0.55 / 30) * 30, 60, 180))
            return [repeat(n, fast_step(v, km=each), rest_step(rest))], f"{n} × {fmt(each * 1000, 0)} m"
        # ritmo de carrera
        sizes = _race_sizes(km)
        total = _clip(min(week.km * 0.22 * cut, most * self.race / 1000), sizes[0] * 2, 5 if km <= 5 else 8 if km <= 12 else 12 if km <= 25 else 18)
        each = next((x for x in reversed(sizes[: 1 + round(progress * (len(sizes) - 1))]) if total / x >= 1.9), sizes[0])
        n = int(_clip(round(total / each), 2, 6))
        text = f"{n} × {fmt(each * 1000, 0)} m" if each < 1 else f"{n} × {fmt(each, 0 if each % 1 == 0 else 1)} km"
        return [repeat(n, fast_step(self.race, km=each), rest_step(120 if each <= 1.5 else 180))], text


def _far(day: int, other: int) -> int:
    gap = abs(day - other) % 7
    return min(gap, 7 - gap)


def hard_days(goal: Goal, count: int, legs: Iterable[int] = ()) -> list[int]:
    """En qué días van las sesiones con ritmo: lo más lejos posible de la larga y, si se puede, no al día siguiente de hacer pierna."""
    after_legs = {(d + 1) % 7 for d in legs}
    taken, out = [goal.long_day], []
    for _ in range(count):
        free = [d for d in goal.days if d not in taken and (not out or min(_far(d, t) for t in taken) >= 2)]
        if not free:
            break
        day = max(free, key=lambda d: (min(_far(d, t) for t in taken) - (1.5 if d in after_legs else 0), -abs(d - 3)))
        taken.append(day)
        out.append(day)
    return out


ROTATION = {"base": ("cambios", "umbral"), 5: ("series", "umbral"), 10: ("ritmo", "series", "umbral"), 21: ("ritmo", "umbral", "ritmo", "series"),
            42: ("ritmo", "umbral")}


def build(goal: Goal, fit: Fitness, hr: tuple[int, int], today: date, *, legs: Iterable[int] = (), done_km: float = 0.0,
          first_week: int = 1, ten_goal: float | None = None) -> tuple[list[Session], list[str], float]:
    """(sesiones, fase de cada semana, los 10 km que pide tu meta), desde hoy hasta la carrera.

    ``done_km``: lo que ya corriste esta semana. ``first_week``: el número de esta semana, si el plan ya venía andando."""
    monday, last = insights.monday(today), insights.monday(goal.date)
    count = (last - monday).days // 7 + 1
    first = _start_km(fit, len(goal.days))
    if goal.mode == "volver":
        weeks = steady(count, BACK_START_KM, BACK_GROW)  # se vuelve desde poco, aunque antes corrieras más
    elif goal.mode == "mantener":
        weeks = steady(count, first, 0.0)
    elif goal.date.weekday() <= 2 and count >= 3:  # de lunes a miércoles: la última semana de verdad es la anterior
        weeks = volumes(count - 1, first, goal.km, len(goal.days), known_km(fit))
        weeks = [*weeks[:-1], Week(weeks[-1].km, "puesta"), weeks[-1]]
    else:
        weeks = volumes(count, first, goal.km, len(goal.days), known_km(fit))
    grown = max(w.km for w in weeks)
    if ten_goal is None:
        ten_goal = (fit.ten_s if not goal.race else min(ten_for(goal.target, goal.km, grown), fit.ten_s) if goal.target else fit.ten_s * 0.97)
    easy = fit.easy_speed
    race = goal.km * 1000 / goal.target if goal.target else goal.km * 1000 / time_for(ten_goal, goal.km, grown)
    coach = _Coach(goal, hr, easy, race)
    long_kms = longs(weeks, len(goal.days), goal.km, fit.longest_km, easy)
    walking = (2 if fit.best_year_km >= CAN_RUN_KM else 5) if fit.new else 0  # semanas de trote y caminata
    if goal.mode == "volver":  # se vuelve siempre caminando un poco
        walking = min(max(walking, 2 if fit.best_year_km >= CAN_RUN_KM else 4), max(count - 2, 1))
    rotation = ROTATION[min((5, 10, 21, 42), key=lambda k: abs(math.log(goal.km / k)))]
    sessions: list[Session] = []
    turn = {"base": 0, "especifica": 0, "larga": 0}
    for i, week in enumerate(weeks):
        start = monday + timedelta(weeks=i)
        number = first_week + i
        ten = fit.ten_s + (ten_goal - fit.ten_s) * (i / max(count - 1, 1))
        progress = i / max(count - 1, 1)
        days = [start + timedelta(days=d) for d in sorted(goal.days)]
        if week.phase == "carrera":
            sessions += _race_week(coach, start, days, today, number, week)
            continue
        open_days = [d for d in days if today <= d < goal.date - timedelta(days=1) or (not goal.race and today <= d <= goal.date)]
        if not open_days:
            continue
        if i < walking:
            sessions += _walk_week(coach, open_days, number, i, walking)
            continue
        calm = goal.date - timedelta(days=CALM_DAYS) if goal.race else goal.date + timedelta(days=1)  # desde aquí, solo suave
        long = next((d for d in open_days if d.weekday() == goal.long_day and d < calm), None)
        fits = min(week.km, long_kms[i] * (1 + 0.8 * (len(days) - 1)))  # en distancias cortas no caben todos los kilómetros de la semana
        fast = FAST_SHARE * fits * 1000 / easy  # segundos a ritmo que caben esta semana
        block = _long_block(goal, week, i, count, long_kms[i], fast * BLOCK_PART * race / 1000) if long else 0.0
        fast -= block * 1000 / race
        # si la larga ya lleva ritmo, con una sesión más basta
        hard = hard_days(goal, 0 if goal.mode == "volver" or (fit.new and i < walking + 1) else 2 if len(goal.days) >= 4 and week.km >= 35 and not block else 1, legs)
        left = max(week.km - (done_km if i == 0 else 0.0), 0.0)
        if i == 0:  # la primera semana suele partir a medias: solo lo que cabe en los días que quedan
            left = min(left, week.km * len(open_days) / len(days) * 1.15)
        made: dict[date, Session] = {}
        if long:
            size = long_kms[i]
            steps = ([easy_step(hr, km=size - block), fast_step(race, km=block)] if block else [easy_step(hr, km=size)])
            made[long] = coach.make("largo", long, number, steps, f"{fmt(size, 0 if size % 1 == 0 else 1)} km"
                                    + (f", {fmt(block, 0)} a ritmo de carrera" if block else ""))
        phase = "base" if week.phase == "base" or (week.phase == "suave" and progress < 0.45) else "especifica"
        pushed = [d for d in open_days if d.weekday() in hard and d < calm]
        for n, day in enumerate(pushed):
            if n == 0:
                kinds = ROTATION["base"] if phase == "base" else tuple(k for k in rotation if k != "ritmo") if block else rotation
                of = "larga" if block else phase
                kind = kinds[turn[of] % len(kinds)]
                turn[of] += 1
                if week.phase == "puesta" and "ritmo" in rotation:
                    kind = "ritmo"  # al final se corre menos, pero al ritmo de la carrera
                if kind == "ritmo" and fast * race / 1000 < _race_sizes(goal.km)[0] * 1.6:
                    kind = "umbral"  # con tan pocos kilómetros, dos tramos a ritmo ya serían demasiado
            else:
                kind = "umbral" if phase == "especifica" and made and kind != "umbral" else "cambios"
            steps, detail = coach.quality(kind, ten, week, progress, fast * FIRST_PART if n == 0 and len(pushed) > 1 else fast)
            whole = coach.around(steps, insights.next_long(max(([fit.longest_km] * 4 + long_kms)[i:i + 4])))  # las cuatro semanas de antes, como en ``longs``
            if whole is None:
                continue  # más larga que todo lo que has corrido este mes: ese día va suave
            fast -= paced(steps)
            made[day] = coach.make(kind, day, number, whole, detail)
        rest = [d for d in open_days if d not in made]
        if rest:
            spare = left - sum(s.km for s in made.values())
            most = max(_half(long_kms[i] * 0.8), 3.0)
            each = _half(_clip(spare / len(rest), 3.0, most))
            for n, day in enumerate(rest):
                if n == 0 and phase == "base" and not fit.new and goal.mode != "volver" and week.km >= 12 and week.phase != "suave":
                    steps = [easy_step(hr, km=max(each - 1, 2)), repeat(5, {"k": "recta", "s": 20}, rest_step(60))]
                    made[day] = replace(coach.make("rectas", day, number, steps, f"{fmt(each, 0 if each % 1 == 0 else 1)} km"), km=each)
                else:
                    made[day] = coach.make("suave", day, number, [easy_step(hr, km=each)], f"{fmt(each, 0 if each % 1 == 0 else 1)} km")
        sessions += [made[d] for d in sorted(made)]
    if goal.mode == "rapido":  # termina en una prueba contra el reloj, no en una carrera
        sessions = [replace(s, name=f"Prueba de {race_name(goal.km)}") if s.kind == "carrera" else s for s in sessions]
    if goal.tune and today <= goal.tune[0] < goal.date:
        sessions = _tune(sessions, coach, goal, fit, ten_goal, count, monday, first_week)
    return sessions, [w.phase for w in weeks], ten_goal


def _tune(sessions: list[Session], coach: _Coach, goal: Goal, fit: Fitness, ten_goal: float, count: int, monday: date, first_week: int) -> list[Session]:
    """La carrera de preparación en su día, con dos días suaves antes y después: nada exigente pegado a ella."""
    day, km = goal.tune or (goal.date, 0.0)
    i = (insights.monday(day) - monday).days // 7
    ten = fit.ten_s + (ten_goal - fit.ten_s) * (i / max(count - 1, 1))
    steps = [easy_step(coach.hr, s=900, kind="calentamiento"), fast_step(speed(ten, km), km=km, spread=0.02), easy_step(coach.hr, s=600, kind="vuelta")]
    race = coach.make("preparacion", day, first_week + i, steps, f"{fmt(km, 0 if km % 1 == 0 else 1)} km")
    out = [race]
    for s in sessions:
        if s.date == day:
            continue
        if s.hard and 1 <= abs((s.date - day).days) <= 2:
            size = _half(_clip(s.km * 0.6, 3, 8))
            s = coach.make("suave", s.date, s.week, [easy_step(coach.hr, km=size)], f"{fmt(size, 0 if size % 1 == 0 else 1)} km")
        out.append(s)
    return sorted(out, key=lambda s: s.date)


def _long_block(goal: Goal, week: Week, i: int, count: int, long_km: float, most: float) -> float:
    """Los kilómetros finales de la larga a ritmo de carrera: en media y maratón, una semana sí y otra no, en la segunda mitad. ``most``: los que caben."""
    if goal.km < 15 or week.phase != "especifica" or (count - i) % 2:
        return 0.0
    share = between(i / count, ((0.45, 0.2), (0.85, 0.4)))
    return float(math.floor(_clip(min(long_km * share, most), 2, 14)))


def _walk_week(coach: _Coach, days: Sequence[date], number: int, i: int, total: int) -> list[Session]:
    """Trote y caminata, con tramos de trote cada vez más largos."""
    run = ((4, 8) if total == 2 else (2, 3, 4, 6, 9))[i]
    minutes = (25, 30) if total == 2 else (24, 25, 28, 30, 30)
    n = max(round(minutes[i] / (run + 1)), 2)
    steps = [{"k": "caminar", "s": 300}, repeat(n, easy_step(coach.hr, s=run * 60), {"k": "caminar", "s": 60})]
    return [coach.make("caminata", d, number, steps, f"{n} × {run} min") for d in days[:4]]


def _race_week(coach: _Coach, start: date, days: Sequence[date], today: date, number: int, week: Week) -> list[Session]:
    """La semana de la carrera: poco, con un toque a tu ritmo; el día antes, descanso."""
    goal = coach.goal
    before = [d for d in days if today <= d <= goal.date - timedelta(days=2)]
    out = []
    for n, day in enumerate(reversed(before[-3:])):
        if n == 0:
            steps = [easy_step(coach.hr, s=900, kind="calentamiento"), repeat(3, fast_step(coach.race, s=90, spread=0.02), rest_step(90)),
                     easy_step(coach.hr, s=300, kind="vuelta")]
            out.append(coach.make("activacion", day, number, steps, "3 × 90 s a ritmo de carrera"))
        else:
            size = _half(_clip(week.km * 0.3, 3, 8))
            out.append(coach.make("suave", day, number, [easy_step(coach.hr, km=size)], f"{fmt(size, 0 if size % 1 == 0 else 1)} km"))
    race = coach.make("carrera", goal.date, number, [fast_step(coach.race, km=goal.km, spread=0.02)])
    out.append(replace(race, km=goal.km, name=goal.name))
    return sorted(out, key=lambda s: s.date)


def leg_days(a: Analysis) -> list[int]:
    """Los días en que haces pierna en el gimnasio: los que planificaste o, si no planificas, los que se repiten en tus últimas 6 semanas."""
    if not a.gym:
        return []

    def legs(sets: Mapping[str, float]) -> bool:
        return sum(v for g, v in sets.items() if g in LEGS) >= 4

    if a.week_plan:
        sets = plan_semanal.routine_sets(a.gym)
        return [d for d, key in a.week_plan.items() if legs(sets.get(key, {}))]
    count: dict[int, set[int]] = {}
    for w in a.gym:
        ago = _days_ago(w.date, a.today.date)
        if 0 <= ago < 42 and legs(gym.group_sets([w], date.min, date.max)):
            count.setdefault(date.fromisoformat(w.date).weekday(), set()).add(ago // 7)
    return sorted(d for d, weeks in count.items() if len(weeks) >= 3)


def usual_days(a: Analysis) -> tuple[list[int], int]:
    """(los días en que sueles correr, el de tu salida larga): el punto de partida del formulario."""
    recent = [r for r in insights.runs(a) if _days_ago(r.date, a.today.date) <= 70]
    count: dict[int, int] = {}
    size: dict[int, list[float]] = {}
    for r in recent:
        d = date.fromisoformat(r.date).weekday()
        count[d] = count.get(d, 0) + 1
        size.setdefault(d, []).append(r.distance_m or 0.0)
    often = sorted(sorted(count, key=lambda d: -count[d])[:4]) if len(recent) >= 6 else []
    often = [d for d in often if count[d] >= 2]
    if len(often) < 2:
        return [1, 3, 6], 6
    return often, max(often, key=lambda d: mean(size[d]))


# ------------------------------------------------------------------ crear y leer


class BadGoal(ValueError):
    """El pedido no sirve; el mensaje es para mostrar."""


def read_goal(value: Any, today: date) -> Goal:
    """Lo que escribiste en el formulario, revisado."""
    if not isinstance(value, Mapping):
        raise BadGoal("No se entendió tu carrera. Vuelve a intentar.")
    try:
        day = date.fromisoformat(str(value.get("fecha") or ""))
    except ValueError:
        raise BadGoal("Elige la fecha de la carrera.") from None
    if day <= today:
        raise BadGoal("Para armar un plan, la carrera tiene que ser desde mañana en adelante.")
    if (day - today).days > MAX_WEEKS * 7:
        raise BadGoal("Esa carrera está a más de un año: arma el plan cuando falte menos.")
    try:
        km = float(value.get("km") or 0)
    except (TypeError, ValueError):
        km = 0.0
    if not MIN_KM <= km <= MAX_KM:
        raise BadGoal(f"Elige una distancia entre {MIN_KM:.0f} y {MAX_KM:.0f} km.")
    target = value.get("tiempo")
    if target is not None:
        if not isinstance(target, (int, float)) or isinstance(target, bool) or not 120 <= target / km <= 1200:
            raise BadGoal("Ese tiempo no calza con la distancia. Revisa las horas y los minutos.")
        target = round(target)
    days = value.get("dias")
    if not isinstance(days, list) or not all(isinstance(d, int) and 0 <= d <= 6 for d in days):
        raise BadGoal("Elige qué días quieres correr.")
    days = sorted(set(days))
    if not MIN_DAYS <= len(days) <= MAX_DAYS:
        raise BadGoal("Elige entre 2 y 6 días por semana: al menos uno tiene que ser de descanso.")
    long_day = value.get("largo")
    if long_day not in days:
        long_day = days[-1]
    mode = value.get("modo") if value.get("modo") in MODES else "carrera"
    if mode != "carrera":
        weeks = (day - today).days / 7
        if not 3 <= weeks <= 17:
            raise BadGoal("Elige cuántas semanas quieres entrenar.")
        target = target if mode == "rapido" else None
        km = 5.0 if mode == "volver" else km
        if mode != "rapido":  # sin carrera, el bloque termina el domingo de su última semana
            day = insights.monday(today) + timedelta(days=round((day - today).days / 7) * 7 - 1)
    tune = _read_tune(value.get("preparacion"), today, day, km) if mode == "carrera" else None
    name = " ".join(str(value.get("nombre") or "").split())[:80] or {"rapido": f"Bajar mi tiempo en {race_name(km)}", "mantener": "Mantenerme",
                                                                       "volver": "Volver a correr"}.get(mode, race_name(km))
    return Goal(day, name, km, target, tuple(days), long_day, mode=mode, tune=tune)


def _read_tune(value: Any, today: date, race: date, km: float) -> tuple[date, float] | None:
    """La carrera de preparación, si la pusiste: desde una semana desde hoy, hasta dos antes de la tuya y no más larga que ella."""
    if not isinstance(value, Mapping) or not value.get("fecha"):
        return None
    try:
        day, size = date.fromisoformat(str(value["fecha"])), float(value.get("km") or 0)
    except (TypeError, ValueError):
        raise BadGoal("Revisa la fecha de tu carrera de preparación.") from None
    if not today + timedelta(days=TUNE_BEFORE) <= day <= race - timedelta(days=TUNE_GAP):
        raise BadGoal("La carrera de preparación tiene que ser desde una semana desde hoy y hasta dos semanas antes de tu carrera.")
    if not MIN_KM <= size <= km:
        raise BadGoal("La carrera de preparación tiene que ser más corta que la tuya.")
    return day, size


def race_name(km: float) -> str:
    return next((n for k, n in ((5, "5 km"), (10, "10 km"), (HALF, "Media maratón"), (MARATHON, "Maratón")) if abs(km - k) < 0.2),
                f"Carrera de {fmt(km, 0 if km % 1 == 0 else 1)} km")


def _done_this_week(a: Analysis) -> float:
    monday = insights.monday(a.today.date).isoformat()
    return sum((r.distance_m or 0.0) / 1000 for r in insights.runs(a) if r.date >= monday)


def ran_today(a: Analysis) -> bool:
    return any(r.date == a.today.date.isoformat() for r in insights.runs(a))


def weeks_to(day: date, today: date) -> float:
    return (day - today).days / 7


def create(a: Analysis, goal: Goal) -> Plan:
    fit = fitness(a)
    if fit is None:
        raise BadGoal("Todavía no hay ninguna salida a correr en tus datos. Sal a trotar 20 minutos con el reloj, actualiza Pulsar y arma el plan.")
    start = a.today.date + timedelta(days=1 if ran_today(a) else 0)
    start = min(start, goal.date)
    sessions, phases, ten_goal = build(goal, fit, easy_hr(a), start, legs=leg_days(a), done_km=_done_this_week(a))
    return Plan(goal, a.today.date, insights.monday(start), tuple(phases), tuple(sessions), fit.ten_s, ten_goal, a.today.date)


# ------------------------------------------------------------------ para el formulario

GRID = (3.0, 5.0, 10.0, 15.0, HALF, 30.0, MARATHON, 50.0)


def form_data(a: Analysis) -> dict[str, Any] | None:
    """Lo que necesita la página para decirte, mientras escribes, si tu meta es razonable: los mismos números que usa el plan, ya
    calculados para cada cantidad de días, semana y distancia (carrera.js interpola)."""
    fit = fitness(a)
    if fit is None:
        return None
    days, long_day = usual_days(a)
    table = {}
    for n in range(MIN_DAYS, MAX_DAYS + 1):
        rows = [[_outlook_at(fit, km, w, n) for km in GRID] for w in GRID_WEEKS]
        table[n] = [[[round(o.likely) for o in row], [round(o.best) for o in row], [round(o.longest, 1) for o in row]] for row in rows]
    return {"hoy": a.today.date.isoformat(), "parte": "mañana" if ran_today(a) else "hoy", "km": list(GRID), "ahora": [round(time_for(fit.ten_s, km, fit.weekly_km)) for km in GRID],
            "semanas": list(GRID_WEEKS), "tabla": table, "falta": [round(between(km, NEED), 1) for km in GRID],
            "dias": days, "largo": long_day, "seguro": fit.solid, "nuevo": fit.new, "semanal": round(fit.weekly_km, 1)}
