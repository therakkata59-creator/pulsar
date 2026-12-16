# Escrito por Matías Hernán
"""Lo que dicen los estudios, aplicado a tus datos.

- Picos de distancia: cada salida contra la más larga de los 30 días previos
  (Frandsen et al., Br J Sports Med 2025; 5.200 corredores con relojes Garmin).
- Monotonía y tensión de la semana (Foster, Med Sci Sports Exerc 1998).
- Recuperación: tu VFC (HRV) contra tu rango normal, el pulso en reposo y el sueño. Entrenar fuerte
  solo cuando la VFC está en su rango dio mejores resultados en corredores recreativos
  (Vesterinen et al., Med Sci Sports Exerc 2016).
- Sueño que te falta: lo que dormiste contra lo que Garmin estima que necesitas cada noche. Es información de fondo: el
  consejo de hoy sale solo de anoche, porque a casi nadie le alcanza y un aviso de todos los días no avisa nada. Una mala
  noche casi no cambia la fuerza; varias seguidas pueden bajarla en ejercicios de varias articulaciones
  (Knowles et al., J Sci Med Sport 2018).
- Intensidad: minutos por zona de pulso cada semana. Los maratonistas más rápidos suman más volumen
  sobre todo a intensidad baja (Muniz-Pumares et al., Sports Med 2024).
- Puesta a punto: 2 semanas bajando el volumen 41–60%, sin tocar intensidad ni frecuencia
  (Bosquet et al., Med Sci Sports Exerc 2007).
- Velocidad crítica desde tus mejores esfuerzos de entrenamiento y el ritmo de maratón que suele
  sostenerse con ella (Smyth y Muniz-Pumares, Med Sci Sports Exerc 2020).
- Durabilidad: cuánto se despega el pulso del ritmo en tus fondos largos (Maunder et al., Sports Med
  2021; Smyth et al., Sports Med 2022).

Son asociaciones y promedios de grupos: sirven de guía, no son diagnósticos.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean, median, pstdev, quantiles

from . import gym, load, states
from .analysis import ActivityMetrics, Analysis, Wellness

RUN_TYPES = frozenset({"running", "track_running", "trail_running", "treadmill_running", "street_running",
                       "indoor_running", "virtual_run", "ultra_run", "obstacle_run"})

# ------------------------------------------------------------ picos de distancia
SPIKE_WINDOW = 30
SPIKE_SAFE = 1.10  # hasta +10% sobre la más larga del mes: el grupo de referencia del estudio
SPIKE_LEVELS = ((SPIKE_SAFE, None), (1.30, "pequeño"), (2.00, "moderado"), (math.inf, "grande"))
MIN_RUN_M = 1000.0


def is_run(activity: ActivityMetrics) -> bool:
    return activity.type_key in RUN_TYPES or activity.type_key.endswith("_running")


def runs(a: Analysis) -> list[ActivityMetrics]:
    """Las salidas a correr con distancia, en orden."""
    return [x for x in a.activities if is_run(x) and (x.distance_m or 0) >= MIN_RUN_M]


@dataclass(frozen=True)
class Spike:
    activity_id: int
    date: str
    km: float
    longest_km: float  # la más larga de los 30 días previos
    pct: float  # cuánto más larga que esa, en %
    level: str | None  # None (hasta +10%), "pequeño", "moderado" o "grande"


def spikes(a: Analysis) -> dict[int, Spike]:
    """Cada salida comparada con la más larga de los 30 días anteriores."""
    out: dict[int, Spike] = {}
    done = runs(a)
    for i, run in enumerate(done):
        since = date.fromisoformat(run.date) - timedelta(days=SPIKE_WINDOW)
        previous = [r.distance_m or 0.0 for r in done[:i] if date.fromisoformat(r.date) >= since]
        if not previous or not run.distance_m:
            continue
        longest = max(previous)
        ratio = run.distance_m / longest
        level = next(name for limit, name in SPIKE_LEVELS if ratio <= limit)
        out[run.activity_id] = Spike(run.activity_id, run.date, run.distance_m / 1000, longest / 1000,
                                     (ratio - 1) * 100, level)
    return out


@dataclass(frozen=True)
class RunLimit:
    longest_km: float
    longest_date: str
    limit_km: float  # tu próxima salida, hasta acá sin pasar el +10%


def run_limit(a: Analysis) -> RunLimit | None:
    today = a.today.date
    since = today - timedelta(days=SPIKE_WINDOW - 1)
    recent = [r for r in runs(a) if since <= date.fromisoformat(r.date) <= today]
    if not recent:
        return None
    best = max(recent, key=lambda r: r.distance_m or 0.0)
    km = (best.distance_m or 0.0) / 1000
    return RunLimit(km, best.date, km * SPIKE_SAFE)


# ------------------------------------------------------------ semana: monotonía y tensión
MONOTONY_HIGH = 2.0  # sobre 2 se considera alta en la práctica


@dataclass(frozen=True)
class Week:
    load: float  # carga de los últimos 7 días
    monotony: float | None  # carga media / desviación: alta = todos los días iguales
    strain: float | None  # carga × monotonía


def week(a: Analysis, end: int | None = None) -> Week:
    end = len(a.days) if end is None else end
    loads = [d.load for d in a.days[max(0, end - 7):end]]
    total = sum(loads)
    spread = pstdev(loads) if len(loads) > 1 else 0.0
    monotony = mean(loads) / spread if spread > 0 and total > 0 else None
    return Week(total, monotony, total * monotony if monotony is not None else None)


# ------------------------------------------------------------ recuperación
RHR_HIGH = 5.0  # lpm sobre tu pulso en reposo habitual
SHORT_SLEEP_H = 6.0
SLEEP_DROP_H = 1.0  # una noche corta solo es señal si además dormiste esto menos que de costumbre
NIGHT = ((90, "excelente"), (80, "buena"), (60, "regular"), (0, "mala"))  # cómo llama Garmin a cada puntaje de sueño
GOOD_NIGHT, POOR_NIGHT = 80, 60
STATUS = {"BALANCED": "normal", "UNBALANCED": "desequilibrada", "LOW": "baja", "POOR": "muy baja"}


@dataclass(frozen=True)
class Recovery:
    day: date  # día del registro (anoche)
    hrv: float | None
    hrv_week: float | None
    hrv_low: float | None
    hrv_high: float | None
    hrv_state: str | None  # "normal", "alta", "desequilibrada", "baja", "muy baja"
    rhr: float | None
    rhr_usual: float | None  # mediana de los 30 días previos
    sleep_h: float | None
    sleep_score: float | None
    sleep_week_h: float | None
    flags: tuple[str, ...]  # razones para ir con calma, en palabras
    level: str  # "bien", "atencion" o "baja"
    bad_night: str = ""  # «poco» o «mal», si dormiste claramente peor que de costumbre

    @property
    def good_night(self) -> bool:
        """Una noche buena o excelente según Garmin o, sin puntaje, de 7 horas o más."""
        return self.sleep_score >= GOOD_NIGHT if self.sleep_score is not None else (self.sleep_h or 0) >= 7


def night_label(score: float) -> str:
    return next(label for low, label in NIGHT if score >= low)


def _bad_night(w: Wellness, usual_h: float | None) -> str:
    """Si anoche fue una mala noche para ti: dormiste «poco» o «mal». Dormir lo de siempre, aunque sea corto, no lo es."""
    if w.sleep_h is None:
        return ""
    short = w.sleep_h < SHORT_SLEEP_H
    if short and (usual_h is None or usual_h - w.sleep_h >= SLEEP_DROP_H):
        return "poco"
    if w.sleep_score is not None and w.sleep_score < POOR_NIGHT:
        return "poco" if short else "mal"
    return ""


def usual_sleep(a: Analysis, day: date) -> tuple[float, float] | None:
    """Entre qué horas cae tu sueño 8 de cada 10 noches, con las 30 anteriores. None con menos de dos semanas de datos.

    No es la mediana ± lo que sueles variar, como las otras señales: el sueño cambia tanto de una noche a otra que ese rango
    iría de 3 a casi 8 horas y no diría nada."""
    nights = [w.sleep_h for k in range(1, 31) if (w := a.wellness.get((day - timedelta(days=k)).isoformat())) and w.sleep_h]
    if len(nights) < 14:
        return None
    cuts = quantiles(nights, n=10)
    return cuts[0], cuts[-1]


def _hrv_state(w: Wellness) -> str | None:
    if w.hrv_week is not None and w.hrv_low is not None and w.hrv_high is not None:
        if w.hrv_week < w.hrv_low:
            return "baja"
        if w.hrv_week > w.hrv_high:
            return "alta"
        return STATUS.get((w.hrv_status or "").upper(), "normal")
    return STATUS.get((w.hrv_status or "").upper())


def recovery(a: Analysis) -> Recovery | None:
    """Cómo dormiste y cómo amaneció tu cuerpo, contra tu propia normalidad."""
    if not a.wellness:
        return None
    today = a.today.date
    day = next((today - timedelta(days=k) for k in range(3)
                if (w := a.wellness.get((today - timedelta(days=k)).isoformat()))
                and (w.hrv is not None or w.resting_hr is not None or w.sleep_h is not None)), None)
    if day is None:
        return None
    w = a.wellness[day.isoformat()]
    previous = [a.wellness.get((day - timedelta(days=k)).isoformat()) for k in range(1, 31)]
    usual_rhr = [p.resting_hr for p in previous if p and p.resting_hr]
    rhr_usual = median(usual_rhr) if len(usual_rhr) >= 7 else None
    week_sleep = [x.sleep_h for x in [w, *previous[:6]] if x and x.sleep_h]
    hrv_state = _hrv_state(w)
    flags: list[str] = []
    if hrv_state in ("baja", "muy baja"):
        flags.append("tu VFC está bajo tu rango normal")
    elif hrv_state == "desequilibrada":
        flags.append("tu VFC está desequilibrada")
    if w.resting_hr and rhr_usual and w.resting_hr - rhr_usual >= RHR_HIGH:
        flags.append(f"tu pulso en reposo está {w.resting_hr - rhr_usual:.0f} lpm sobre lo habitual")
    nights = [p.sleep_h for p in previous if p and p.sleep_h]
    bad_night = _bad_night(w, median(nights) if len(nights) >= 7 else None)
    if bad_night == "poco":
        hours, minutes = divmod(round((w.sleep_h or 0) * 60), 60)
        flags.append(f"dormiste {hours} h {minutes:02d}")
    elif bad_night:
        flags.append(f"dormiste mal ({w.sleep_score:.0f} puntos de 100)")
    strong = hrv_state in ("baja", "muy baja") or len(flags) >= 2
    return Recovery(
        day=day, hrv=w.hrv, hrv_week=w.hrv_week, hrv_low=w.hrv_low, hrv_high=w.hrv_high, hrv_state=hrv_state,
        rhr=w.resting_hr, rhr_usual=rhr_usual, sleep_h=w.sleep_h, sleep_score=w.sleep_score,
        sleep_week_h=mean(week_sleep) if week_sleep else None, flags=tuple(flags),
        level="baja" if strong else "atencion" if flags else "bien", bad_night=bad_night,
    )


SYNC_NIGHTS, SYNC_AFTER_H, SYNC_UNTIL_H = 3, 1.0, 15.0


def sleep_pending(a: Analysis) -> bool:
    """Ya deberías haber despertado y el sueño de anoche no llega: casi siempre, el reloj aún no se sincroniza con Garmin Connect. No cuenta
    si no sueles dormir con el reloj (menos de 3 de las últimas 7 noches), ni desde las 15 h: ahí lo más probable es que no lo usaste."""
    if a.elapsed is None:
        return False
    nights = [a.wellness.get((a.today.date - timedelta(days=k)).isoformat()) for k in range(15)]
    if (nights[0] and nights[0].sleep_h) or sum(1 for w in nights[1:8] if w and w.sleep_h) < SYNC_NIGHTS:
        return False
    wakes = [w.wake_h for w in nights[1:] if w and w.wake_h is not None]
    return (median(wakes) if wakes else 8.0) + SYNC_AFTER_H <= a.elapsed * 24 < SYNC_UNTIL_H


# ------------------------------------------------------------ sueño que te falta
SLEEP_WEEK, SLEEP_MONTH = 7, 28
SLEEP_MIN_NIGHTS = 4  # noches con datos, de las últimas 7, para poder hablar de tu semana
SLEEP_FINE_H = 20 / 60  # menos que esto por noche no es una falta
SLEEP_SHORT_H = 1.0
SLEEP_VERY_SHORT_H = 2.0


@dataclass(frozen=True)
class SleepDebt:
    nights: int  # noches con datos de las últimas 7
    slept_h: float  # lo que dormiste por noche
    need_h: float  # lo que Garmin estima que necesitas por noche
    missing_h: float  # lo que te falta por noche (0 si duermes de más)
    month_h: float | None  # lo mismo en las últimas 4 semanas
    bed_h: float | None  # a qué hora te sueles dormir, contada desde la medianoche


def _missing(a: Analysis, nights: int) -> list[tuple[float, float]]:
    """(dormiste, necesitabas) de las últimas noches que tienen los dos datos."""
    found = (a.wellness.get((a.today.date - timedelta(days=k)).isoformat()) for k in range(nights))
    return [(w.sleep_h, w.sleep_need_h) for w in found if w and w.sleep_h and w.sleep_need_h]


def sleep_debt(a: Analysis) -> SleepDebt | None:
    """Cuánto te falta dormir por noche esta semana, contra lo que Garmin estima que necesitas."""
    week_nights, month = _missing(a, SLEEP_WEEK), _missing(a, SLEEP_MONTH)
    if len(week_nights) < SLEEP_MIN_NIGHTS:
        return None
    slept, need = mean(s for s, _ in week_nights), mean(n for _, n in week_nights)
    beds = [w.bed_h for k in range(SLEEP_WEEK * 2)
            if (w := a.wellness.get((a.today.date - timedelta(days=k)).isoformat())) and w.bed_h is not None]
    return SleepDebt(
        nights=len(week_nights), slept_h=slept, need_h=need, missing_h=max(need - slept, 0.0),
        month_h=max(mean(n - s for s, n in month), 0.0) if len(month) >= SLEEP_MONTH / 2 else None,
        bed_h=median(beds) if len(beds) >= SLEEP_WEEK else None,
    )


# ------------------------------------------------------------ a qué te dedicas
FOCUS_DAYS = 84  # 12 semanas
MIN_STRENGTH = 6  # una sesión de fuerza cada dos semanas
MIN_RUNS = 4  # una salida cada tres semanas: con menos, la eficiencia al correr no se puede medir
MIN_CARDIO = 6


@dataclass(frozen=True)
class Focus:
    """Qué entrenaste las últimas 12 semanas: decide qué preguntas responde el resumen."""

    strength: int  # sesiones de fuerza
    runs: int
    cardio: int  # otro cardio: bicicleta, elíptica, natación...

    @property
    def lifter(self) -> bool:
        return self.strength >= MIN_STRENGTH

    @property
    def runner(self) -> bool:
        """Corre o, si todavía no se sabe a qué se dedica, se supone que sí."""
        return self.runs >= MIN_RUNS or not (self.lifter or self.cardio >= MIN_CARDIO)

    @property
    def strength_first(self) -> bool:
        return self.lifter and self.strength > self.runs


def is_strength(activity: ActivityMetrics) -> bool:
    return activity.gym is not None or activity.type_key in gym.GYM_TYPES


def focus(a: Analysis) -> Focus:
    since = (a.today.date - timedelta(days=FOCUS_DAYS - 1)).isoformat()
    strength = runs_count = cardio = 0
    for x in a.activities:
        if x.date < since:
            continue
        if is_strength(x):
            strength += 1
        elif is_run(x):
            runs_count += 1
        else:
            cardio += 1
    return Focus(strength, runs_count, cardio)


# ------------------------------------------------------------ intensidad y volumen
ZONES = ("Zona 1", "Zona 2", "Zona 3", "Zona 4", "Zona 5")


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def weeks_back(a: Analysis, count: int) -> list[date]:
    last = monday(a.today.date)
    return [last - timedelta(weeks=k) for k in range(count - 1, -1, -1)]


def zone_weeks(a: Analysis, count: int = 16) -> list[tuple[date, list[float]]]:
    """Minutos en cada zona de pulso de Garmin, por semana (lunes a domingo)."""
    weeks = {start: [0.0] * 5 for start in weeks_back(a, count)}
    for x in a.activities:
        if x.domain != load.AEROBIC or not x.zones_s:
            continue
        bucket = weeks.get(monday(date.fromisoformat(x.date)))
        if bucket is not None:
            for i, seconds in enumerate(x.zones_s):
                bucket[i] += seconds / 60
    return sorted(weeks.items())


def zone_split(a: Analysis, days: int = 28) -> tuple[float, float, float] | None:
    """% del tiempo en zonas 1–2, 3 y 4–5 en las últimas 4 semanas."""
    since = a.today.date - timedelta(days=days - 1)
    totals = [0.0] * 5
    for x in a.activities:
        if x.domain == load.AEROBIC and x.zones_s and date.fromisoformat(x.date) >= since:
            totals = [t + s for t, s in zip(totals, x.zones_s)]
    total = sum(totals)
    if total < 30 * 60:  # menos de media hora medida: no dice nada
        return None
    return ((totals[0] + totals[1]) / total * 100, totals[2] / total * 100, (totals[3] + totals[4]) / total * 100)


def run_weeks(a: Analysis, count: int = 16) -> list[tuple[date, float, float]]:
    """(lunes, km de la semana, salida más larga) para correr."""
    weeks = {start: [0.0, 0.0] for start in weeks_back(a, count)}
    for r in runs(a):
        bucket = weeks.get(monday(date.fromisoformat(r.date)))
        if bucket is not None:
            km = (r.distance_m or 0.0) / 1000
            bucket[0] += km
            bucket[1] = max(bucket[1], km)
    return [(start, km, longest) for start, (km, longest) in sorted(weeks.items())]


# ------------------------------------------------------------ puesta a punto
TAPER_DAYS = 14
TAPER_WEEKS = (0.65, 0.35)  # carga de la penúltima y la última semana, en fracción de la habitual (≈ −50%)
TAPER_HORIZON = 35  # se muestra desde 5 semanas antes


@dataclass(frozen=True)
class Projection:
    tsb: float
    form: float
    state: str


@dataclass(frozen=True)
class Taper:
    race: str
    race_date: date
    days_left: int
    start: date  # desde cuándo bajar
    usual: float  # tu carga diaria habitual (promedio de 4 semanas)
    same: Projection  # si sigues igual hasta la carrera
    tapered: Projection  # con la puesta a punto


def _project(a: Analysis, race_day: date, plan) -> Projection:  # type: ignore[no-untyped-def]
    # hoy no ha terminado: se parte de como cerraste ayer y hoy cuenta entero, con lo que entrenaste o lo que falta
    last = a.days[-2] if len(a.days) > 1 else a.today
    ctl, atl = last.ctl, last.atl
    day = last.date + timedelta(days=1)
    while day < race_day:  # hasta la víspera: así amaneces el día de la carrera
        daily = a.today.load if day == a.today.date and a.today.load else plan(day)
        ctl += (daily - ctl) / load.CTL_DAYS
        atl += (daily - atl) / load.ATL_DAYS
        day += timedelta(days=1)
    form = states.form_pct(ctl - atl, ctl)
    return Projection(ctl - atl, form, states.fatigue(form))


def taper(a: Analysis) -> Taper | None:
    today = a.today.date
    coming = sorted((date.fromisoformat(d), name) for d, name, _ in a.races if date.fromisoformat(d) > today)
    if not coming:
        return None
    race_day, name = coming[0]
    left = (race_day - today).days
    if left > TAPER_HORIZON:
        return None
    usual = mean(d.load for d in a.days[-28:])
    start = race_day - timedelta(days=TAPER_DAYS)

    def tapered(day: date) -> float:
        if day < start:
            return usual
        return usual * TAPER_WEEKS[0 if (race_day - day).days > 7 else 1]

    return Taper(name, race_day, left, start, usual, _project(a, race_day, lambda _d: usual),
                 _project(a, race_day, tapered))


# ------------------------------------------------------------ velocidad crítica
CS_WINDOW = 112  # 16 semanas
CS_MIN_S, CS_MAX_S = 120.0, 2400.0  # esfuerzos de 2 a 40 minutos: donde vale el modelo
MARATHON = 42195.0
MARATHON_SHARE = (0.93, 0.85, 0.79)  # % de la velocidad crítica que sostienen en maratón: rápidos, promedio, lentos


@dataclass(frozen=True)
class CriticalSpeed:
    speed: float  # m/s
    d_prime: float  # metros que puedes correr por sobre esa velocidad
    efforts: tuple[tuple[float, float, str], ...]  # (metros, segundos, fecha)
    marathon_s: tuple[float, float, float]  # tiempo de maratón a 93%, 85% y 79% de la velocidad crítica


def critical_speed(a: Analysis) -> CriticalSpeed | None:
    """Modelo distancia-tiempo con tus mejores esfuerzos de 2 a 40 minutos de las últimas 16 semanas."""
    since = a.today.date - timedelta(days=CS_WINDOW - 1)
    best: dict[float, tuple[float, str]] = {}
    for r in runs(a):
        if date.fromisoformat(r.date) < since:
            continue
        for meters, seconds in r.best:
            if CS_MIN_S <= seconds <= CS_MAX_S and (meters not in best or seconds < best[meters][0]):
                best[meters] = (seconds, r.date)
    points = sorted((seconds, meters, day) for meters, (seconds, day) in best.items())
    if len(points) < 2 or points[-1][0] / points[0][0] < 2.5:
        return None
    ts = [p[0] for p in points]
    ds = [p[1] for p in points]
    t_mean, d_mean = mean(ts), mean(ds)
    spread = sum((t - t_mean) ** 2 for t in ts)
    speed = sum((t - t_mean) * (d - d_mean) for t, d in zip(ts, ds)) / spread
    d_prime = d_mean - speed * t_mean
    if not 2.0 <= speed <= 7.0 or not 0 <= d_prime <= 1000:
        return None
    marathon = tuple(MARATHON / (share * speed) for share in MARATHON_SHARE)
    return CriticalSpeed(speed, d_prime, tuple((m, s, d) for s, m, d in points), marathon)  # type: ignore[arg-type]


# ------------------------------------------------------------ durabilidad
DURABLE = 5.0  # % de desacople: bajo esto, tu pulso se mantiene pegado a tu ritmo


def long_runs(a: Analysis, count: int = 8) -> list[ActivityMetrics]:
    return [x for x in a.activities if x.decoupling is not None][-count:]


def durability(a: Analysis) -> float | None:
    """Mediana del desacople en tus últimos 5 fondos de 1 hora o más."""
    recent = [x.decoupling for x in long_runs(a, 5) if x.decoupling is not None]
    return median(recent) if recent else None


def pace(speed: float) -> str:
    """m/s → «4:35 min/km»."""
    seconds = round(1000 / speed)
    return f"{seconds // 60}:{seconds % 60:02d} min/km"


def clock(seconds: float) -> str:
    total = round(seconds)
    hours, rest = divmod(total, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def safe_series(values: Sequence[float | None]) -> list[float | None]:
    return [None if v is None or (isinstance(v, float) and math.isnan(v)) else v for v in values]
