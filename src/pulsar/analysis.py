# Escrito por Matías Hernán
"""Une la base local con los modelos: una fila por día, lista para graficar."""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import lru_cache
from statistics import median
from typing import Any

from . import catalogo, ciclo, clima, db, diario, efficiency, gym, load, molestia, parsers, pesos, pronostico, registro, states

DEFAULT_HR_REST = 60.0
HEVY_ONLY = "hevy"  # método de la carga: esfuerzo anotado en Hevy
TYPICAL = "esfuerzo_tipico"  # sesión de fuerza del reloj sin Hevy: tu esfuerzo típico en Hevy
SAME_KEY = "ejercicios_iguales"  # qué ejercicios son iguales en tus gimnasios, en la tabla meta (iguales.py)
PILOT_KEY = "piloto_hevy"  # «Piloto automático»: si está encendido y lo último que dejó en Hevy, en la tabla meta (piloto.py)
FOCUS_KEY = "foco_fuerza"  # el foco de fuerza, en la tabla meta (fuerza.py)
TRIAL_KEY = "prueba_gimnasio"  # la prueba de 4 semanas, en la tabla meta (prueba.py)
PROGRAM_KEY = "programa_gimnasio"  # las rutinas que te sugiere Pulsar, si lo pediste, en la tabla meta (programa.py)
PLAN_KEY = "plan_semana"  # tu semana de gimnasio, en la tabla meta (plan_semanal.py)
OFFERS_KEY = "garmin_entrenos"  # los entrenamientos de tu calendario de Garmin, en la tabla meta (traer.py)
RACE_PLAN_KEY = "plan_carrera"  # tu plan para una carrera, en la tabla meta (carrera.py)


@dataclass(frozen=True)
class Athlete:
    hr_max: float
    hr_rest: float
    gender: str | None
    lthr: float | None
    hr_max_source: str  # "garmin", "manual" u "observada"
    zone_floors: tuple[float, ...] = ()  # desde qué pulso parte cada zona de Garmin (1 a 5)


@dataclass(frozen=True)
class Split:
    """Un kilómetro de una salida (el último puede ser una parte)."""

    km: float
    seconds: float
    hr: float | None
    climb: float | None  # metros de diferencia entre su inicio y su final
    flat: float | None = None  # cuánto habría tardado en plano (con la pendiente descontada por Garmin)
    still: float = 0.0  # segundos sin avanzar (un semáforo, tomar agua)
    walk: float = 0.0  # segundos caminando
    # lo que sigue, solo mientras corrías
    cadence: float | None = None  # pasos por minuto
    stride: float | None = None  # centímetros por paso
    contact: float | None = None  # milésimas de segundo de cada pie en el suelo
    bounce: float | None = None  # centímetros que subes y bajas en cada paso
    power: float | None = None  # vatios que estima el reloj


@dataclass(frozen=True)
class Spot:
    """Un punto de la curva de una salida (curva.py)."""

    km: float
    pace: float | None  # segundos por km en plano, sin contar lo que estuviste sin avanzar
    hr: float | None
    cadence: float | None = None  # pasos por minuto, mientras corrías
    alt: float | None = None  # a qué altura ibas, en metros


@dataclass(frozen=True)
class Halt:
    """Un rato en que paraste o caminaste."""

    km: float
    seconds: float
    walked: bool  # si no, estabas sin avanzar


@dataclass(frozen=True)
class ActivityMetrics:
    activity_id: int
    date: str
    name: str
    type_key: str
    domain: str
    duration_s: float | None
    distance_m: float | None
    avg_hr: float | None
    trimp: float | None
    method: str
    garmin_load: float | None
    ef: float | None
    ef_adj: float | None
    zones_s: tuple[float, ...] | None = None  # segundos en las zonas de pulso 1 a 5 de Garmin
    best: tuple[tuple[float, float], ...] = ()  # mejores esfuerzos: (metros, segundos)
    decoupling: float | None = None  # en fondos de 1 hora o más: cuánto se despegó el pulso, en %
    gym: gym.Summary | None = None  # lo que anotaste en Hevy de esta sesión
    start: str = ""  # hora local de inicio (AAAA-MM-DDTHH:MM:SS), para ordenar
    max_hr: float | None = None
    elev_gain: float | None = None
    gap_speed: float | None = None  # m/s ajustada por pendiente
    cadence: float | None = None
    splits: tuple[Split, ...] = ()  # kilómetro a kilómetro, solo en tus últimas salidas
    film: tuple[Spot, ...] = ()  # la misma salida, punto a punto
    halts: tuple[Halt, ...] = ()  # dónde paraste o caminaste
    workout_id: int | None = None  # el entrenamiento de Garmin que seguiste
    weather: clima.Weather | None = None  # el aire que había, si corriste afuera
    heat: float = 0.0  # qué parte de tu velocidad se llevó el calor, al mismo pulso: ``ef_adj`` ya no la cuenta


@dataclass(frozen=True)
class Wellness:
    """Lo que mide el reloj de noche y en reposo (un registro por día)."""

    resting_hr: float | None
    hrv: float | None  # VFC de anoche, en ms
    hrv_week: float | None  # promedio de 7 días
    hrv_low: float | None  # tu rango normal, según Garmin
    hrv_high: float | None
    hrv_status: str | None
    sleep_h: float | None
    sleep_score: float | None
    sleep_need_h: float | None = None  # lo que Garmin estima que necesitabas dormir esa noche
    bed_h: float | None = None  # a qué hora te dormiste, contada desde la medianoche (−0,5 = 23:30)
    wake_h: float | None = None  # a qué hora despertaste, contada desde la misma medianoche
    respiration: float | None = None  # respiraciones por minuto, despierto (Garmin lo redondea)
    stress: float | None = None  # estrés promedio del día, de 0 a 100
    skin_temp: float | None = None  # temperatura de la piel de noche: °C sobre o bajo tu nivel de siempre (algunos relojes)
    breath: float | None = None  # respiraciones por minuto mientras dormías
    deep_h: float | None = None  # cuánto de tu sueño fue profundo, REM y ligero, según estima el reloj (fases.py)
    rem_h: float | None = None
    light_h: float | None = None


@dataclass(frozen=True)
class Day:
    date: date
    load: float
    load_aerobic: float
    load_strength: float
    ctl: float
    atl: float
    tsb: float
    ctl_aerobic: float
    atl_aerobic: float
    ctl_strength: float
    atl_strength: float
    ramp: float | None
    form: float
    phase: str | None
    fatigue: str
    level: float | None
    trend: float | None
    garmin_acute: float | None
    garmin_chronic: float | None
    vo2max: float | None


@dataclass(frozen=True)
class Analysis:
    athlete: Athlete
    model: load.HeartRateModel
    days: list[Day]
    activities: list[ActivityMetrics]
    races: list[tuple[str, str, str]]
    intensity_slope: float
    hr_ref: float
    warmup_until: date
    wellness: dict[str, Wellness] = field(default_factory=dict)  # fecha ISO -> registro
    gym: tuple[gym.GymWorkout, ...] = ()  # lo registrado en Hevy (vacío si no usa Hevy)
    exercise_list: tuple[dict[str, Any], ...] = ()  # todos los ejercicios: los de Hevy o, sin su llave, los de Pulsar
    own_workouts: tuple[registro.Mine, ...] = ()  # los que hiciste en Pulsar
    program: dict[str, Any] | None = None  # las rutinas sugeridas y lo que elegiste (programa.py)
    same_gear: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # ejercicio -> tu respuesta (iguales.py)
    loads: pesos.Loads = field(default_factory=pesos.Loads)  # cómo anotas cada peso y cuánto salta (pesos.py)
    week_plan: dict[int, str] = field(default_factory=dict)  # día (0 = lunes) -> la rutina que planificaste
    race_plan: dict[str, Any] | None = None  # tu plan para una carrera, tal como se guardó (carrera.py lo lee)
    race_guess: dict[float, float] = field(default_factory=dict)  # km -> segundos que te predice Garmin
    elapsed: float | None = None  # qué parte de hoy ya pasó (None: no se sabe la hora)
    offers: list[dict[str, Any]] = field(default_factory=list)  # los entrenamientos que ya tienes en tu calendario de Garmin
    tracks: dict[int, list[efficiency.Sample]] = field(default_factory=dict)  # tus salidas desde que empezó el plan, segundo a segundo
    journal: dict[str, tuple[str, ...]] = field(default_factory=dict)  # tu diario de hábitos: fecha -> lo que marcaste (diario.py)
    study: Any = None  # lo que te hace rendir (rendir.Study)
    pilot: dict[str, Any] = field(default_factory=dict)  # el piloto automático, tal como se guardó (piloto.py)
    trial: dict[str, Any] = field(default_factory=dict)  # tu prueba de 4 semanas, tal como se guardó (prueba.py)
    focus: dict[str, Any] = field(default_factory=dict)  # el ejercicio que quieres subir, tal como se guardó (fuerza.py)
    heat: clima.Heat = field(default_factory=clima.Heat)  # cuánto te frena el calor
    asks_weather: bool = True  # si se puede preguntar qué temperatura había (clima.py)
    forecast: pronostico.Forecast | None = None  # hora por hora, donde corres (pronostico.py)
    ache: dict[str, Any] = field(default_factory=dict)  # la zona que cuidas en el gimnasio, tal como se guardó (molestia.py)
    run_ache: dict[str, Any] = field(default_factory=dict)  # la que cuidas al correr (trote.py)
    cycle_starts: tuple[str, ...] = ()  # los días en que te llegó la regla, si los anotas (ciclo.py)
    cycle_more: ciclo.More = field(default_factory=ciclo.More)  # cómo te sentiste y lo que elegiste

    @property
    def today(self) -> Day:
        return self.days[-1]

    def day(self, when: date) -> Day | None:
        i = (when - self.days[0].date).days
        return self.days[i] if 0 <= i < len(self.days) else None


def _float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def athlete_from_db(conn: sqlite3.Connection) -> Athlete:
    params = {r["key"]: (r["value"], r["source"]) for r in conn.execute("SELECT key, value, source FROM athlete")}
    hr_max = _float(params.get("hr_max", (None,))[0])
    source = params.get("hr_max", (None, "garmin"))[1]
    observed = _float(conn.execute("SELECT MAX(max_hr) FROM activities").fetchone()[0])
    if observed and (hr_max is None or observed > hr_max):
        hr_max, source = observed, "observada"
    hr_rest = _float(params.get("hr_rest", (None,))[0])
    if hr_rest is None:
        rest = [r[0] for r in conn.execute("SELECT resting_hr FROM daily WHERE resting_hr IS NOT NULL")]
        hr_rest = median(rest) if rest else DEFAULT_HR_REST
    if hr_max is None:
        raise ValueError("No hay FC máxima: ni en el perfil de Garmin ni en las actividades.")
    return Athlete(
        hr_max=hr_max,
        hr_rest=hr_rest,
        gender=params.get("gender", (None,))[0],
        lthr=_float(params.get("lthr", (None,))[0]),
        hr_max_source=source,
        zone_floors=_floors(params.get("hr_zone_floors", (None,))[0]),
    )


def _floors(text: str | None) -> tuple[float, ...]:
    values = [_float(part) for part in (text or "").split(",")]
    good = [v for v in values if v is not None]
    return tuple(good) if len(good) == 5 and good == sorted(good) else ()


SPLIT_RUNS = 14  # de cuántas salidas se calcula el kilómetro a kilómetro
SPLIT_M, SPLIT_LAST_M = 1000.0, 100.0
STILL_SPEED = 0.5  # m/s: más lento que esto es estar parado
WALK_SPEED, WALK_CADENCE = 2.2, 130  # caminar: lento y con pocos pasos (un trote lento sigue teniendo más pasos)
MIN_RUNNING_S = 30  # corriendo menos que esto en un kilómetro, su técnica no se mide


def splits(samples: Sequence[tuple[float | None, float | None, float | None, float | None]]) -> tuple[Split, ...]:
    """Kilómetro a kilómetro, con muestras (segundos, FC, altura, metros acumulados). Entre dos muestras se interpola."""
    points = [(t, hr, alt, m) for t, hr, alt, m in samples if t is not None and m is not None]
    out: list[Split] = []
    if len(points) < 2:
        return ()
    start_t, start_m, start_alt = points[0][0], points[0][3], points[0][2]
    beats = timed = 0.0
    edge = start_m + SPLIT_M
    for (t0, hr, alt0, m0), (t1, _, alt1, m1) in zip(points, points[1:]):
        if m1 < m0 or t1 < t0:
            continue
        now = t0
        while m1 >= edge and m1 > m0:
            part = (edge - m0) / (m1 - m0)
            t, alt = t0 + part * (t1 - t0), alt0 + part * (alt1 - alt0) if alt0 is not None and alt1 is not None else alt1
            if hr:
                beats, timed = beats + hr * (t - now), timed + t - now
            out.append(Split((edge - start_m) / SPLIT_M, t - start_t, beats / timed if timed > 0 else None,
                             alt - start_alt if alt is not None and start_alt is not None else None))
            start_t, start_alt, now, edge, beats, timed = t, alt, t, edge + SPLIT_M, 0.0, 0.0
        if hr:
            beats, timed = beats + hr * (t1 - now), timed + t1 - now
    t, _, alt, m = points[-1]
    rest = m - (edge - SPLIT_M)
    if rest >= SPLIT_LAST_M:
        out.append(Split((m - start_m) / SPLIT_M, t - start_t, beats / timed if timed > 0 else None,
                         alt - start_alt if alt is not None and start_alt is not None else None))
    return tuple(out)


SPOTS = 56  # puntos de la curva de una salida
SPOT_M = 100.0  # y cada cuántos metros, como mucho de seguido
BLUR, BLUR_M = 0.045, (320.0, 900.0)  # cada punto promedia esta parte de la salida: menos es el ruido del GPS
HALT_S, HALT_GAP_S = 30.0, 15.0  # desde cuánto se anota una pausa; dos separadas por menos que esto son una


def film(samples: Sequence[Step]) -> tuple[tuple[Spot, ...], tuple[Halt, ...]]:
    """La salida punto a punto y dónde paraste o caminaste, con muestras (segundos, metros, velocidad, velocidad en plano, pulso,
    cadencia, altura)."""
    valid = [(t, m, v, g, hr, c, alt) for t, m, v, g, hr, c, alt in samples if t is not None and m is not None]
    if len(valid) < 30 or valid[-1][1] - valid[0][1] < 500:
        return (), ()
    begin, total = valid[0][1], valid[-1][1] - valid[0][1]
    beats = [c for _, _, v, _, _, c, _ in valid if c and v and v >= WALK_SPEED]
    twice = 2.0 if beats and median(beats) < 110 else 1.0  # algunos relojes cuentan los pasos de un solo pie
    # (metros, segundos corriendo, metros en plano, pulso × segundos, segundos con pulso, pasos × segundos, segundos con pasos)
    legs, halts = [], []
    for (t0, m0, v, g, hr, c, _), (t1, m1, *_) in zip(valid, valid[1:]):
        step = t1 - t0
        if step <= 0 or m1 < m0:
            continue
        # el reloj puede no anotar nada mientras estás parado: un salto largo sin metros también es una pausa
        still = v is None and m1 - m0 < STILL_SPEED * step or v is not None and v < STILL_SPEED or step > efficiency.MAX_GAP_S and m1 - m0 < STILL_SPEED * step
        walked = not still and v is not None and c is not None and v < WALK_SPEED and c * twice < WALK_CADENCE
        if still or walked:
            if halts and halts[-1][3] == walked and t0 - halts[-1][2] <= HALT_GAP_S:
                halts[-1][1], halts[-1][2] = halts[-1][1] + step, t1
            else:
                halts.append([m0 - begin, step, t1, walked])
        flat = (g if g is not None else v) if v else None
        run = 0.0 if still or flat is None or step > 30 else step
        paced = run if c and not walked else 0.0
        legs.append((m0 - begin, run, (flat or 0.0) * run, (hr or 0.0) * step, step if hr else 0.0, (c or 0.0) * twice * paced, paced))
    if not legs:
        return (), ()
    size = max(SPOT_M, total / SPOTS)
    half = min(max(total * BLUR, BLUR_M[0]), BLUR_M[1]) / 2
    out, lo, hi, n = [], 0, 0, max(2, round(total / size))
    sums = [0.0] * 6
    heights = [(m - begin, alt) for _, m, _, _, _, _, alt in valid if alt is not None]
    place = 0
    for i in range(n):
        at = (i + 0.5) * total / n
        while hi < len(legs) and legs[hi][0] <= at + half:
            sums = [a + b for a, b in zip(sums, legs[hi][1:])]
            hi += 1
        while lo < hi and legs[lo][0] < at - half:
            sums = [a - b for a, b in zip(sums, legs[lo][1:])]
            lo += 1
        while place + 1 < len(heights) and heights[place + 1][0] <= at:
            place += 1
        ran, metres, pulse, timed, steps, stepped = sums
        out.append(Spot(round(at / 1000, 3), 1000 * ran / metres if ran >= 5 and metres > 1 else None, pulse / timed if timed > 1 else None,
                        steps / stepped if stepped > 5 else None, heights[place][1] if heights else None))
    return tuple(out), tuple(Halt(round(m / 1000, 2), round(s), walked) for m, s, _, walked in halts if s >= HALT_S)


Run = tuple[tuple[Split, ...], tuple[Spot, ...], tuple[Halt, ...]]


def _run_splits(conn: sqlite3.Connection) -> dict[int, Run]:
    """El kilómetro a kilómetro de tus últimas salidas a correr, su curva y sus pausas."""
    recent = [r[0] for r in conn.execute("SELECT activity_id FROM activities WHERE type_key LIKE '%running%' AND "
                                         "distance_m >= 1000 ORDER BY start_gmt DESC LIMIT ?", (SPLIT_RUNS,))]
    out: dict[int, Run] = {}
    for i in recent:
        rows = conn.execute("SELECT t_s, hr, altitude, distance_m, speed, gap_speed, cadence, power, idx FROM activity_samples "
                            "WHERE activity_id = ? ORDER BY idx", (i,)).fetchall()
        raw = conn.execute("SELECT raw_gz FROM activity_details WHERE activity_id = ?", (i,)).fetchone()
        feet = _feet(raw[0]) if raw and raw[0] else {}
        parts = on_flat(splits([tuple(r)[:4] for r in rows]), [(r[0], r[3], r[4], r[5]) for r in rows])
        out[i] = (with_technique(parts, [(r[0], r[3], r[4], r[6], r[7], *feet.get(r[8], (None, None))) for r in rows]),
                  *film([(r[0], r[3], r[4], r[5], r[1], r[6], r[2]) for r in rows]))
    return out


@lru_cache(maxsize=64)
def _feet(raw_gz: bytes) -> dict[int, tuple[float | None, float | None]]:
    """(contacto con el suelo, rebote) de cada muestra. Solo están en la respuesta original de Garmin, no en ``activity_samples``."""
    try:
        rows = parsers.detail_rows(json.loads(gzip.decompress(raw_gz)))
    except (OSError, ValueError, TypeError, AttributeError):
        return {}
    return {i: (parsers.num(r.get("directGroundContactTime")), parsers.num(r.get("directVerticalOscillation"))) for i, r in enumerate(rows)}


Step = tuple[float | None, float | None, float | None, float | None, float | None, float | None, float | None]


def with_technique(parts: tuple[Split, ...], samples: Sequence[Step]) -> tuple[Split, ...]:
    """A cada kilómetro, cuánto estuviste sin avanzar o caminando y cómo corriste el resto, con muestras (segundos, metros, velocidad,
    cadencia, vatios, contacto, rebote)."""
    valid = [(t, v, *rest) for t, m, v, *rest in samples if t is not None and m is not None]
    if not parts or not valid:
        return parts
    beats = [c for _, v, c, *_ in valid if c and v and v >= WALK_SPEED]
    twice = 2.0 if beats and median(beats) < 110 else 1.0  # algunos relojes cuentan los pasos de un solo pie
    out, start, j = [], valid[0][0], 0
    for part in parts:
        end, still, walk, metres = start + part.seconds, 0.0, 0.0, 0.0
        sums = {k: [0.0, 0.0] for k in ("cadence", "contact", "bounce", "power")}
        while j + 1 < len(valid) and valid[j][0] < end:
            (t0, v, cadence, power, contact, bounce), t1 = valid[j], valid[j + 1][0]
            step = max(0.0, min(t1, end) - max(t0, start))
            cadence = cadence * twice if cadence else cadence
            if v is not None and v < STILL_SPEED:
                still += step
            elif v is not None and cadence is not None and v < WALK_SPEED and cadence < WALK_CADENCE:
                walk += step
            elif v and cadence:
                metres += v * step
                for k, value in (("cadence", cadence), ("contact", contact), ("bounce", bounce), ("power", power)):
                    if value:
                        sums[k][0], sums[k][1] = sums[k][0] + value * step, sums[k][1] + step
            if t1 > end:
                break
            j += 1
        start = end
        means = {k: total / timed if timed >= MIN_RUNNING_S else None for k, (total, timed) in sums.items()}
        steps = sums["cadence"][0] / 60
        out.append(replace(part, still=still, walk=walk, stride=metres / steps * 100 if means["cadence"] else None, **means))
    return tuple(out)


def on_flat(parts: tuple[Split, ...], samples: Sequence[tuple[float | None, float | None, float | None, float | None]]) -> tuple[Split, ...]:
    """A cada kilómetro, cuánto habría tardado en plano, con muestras (segundos, metros, velocidad, velocidad ajustada por
    pendiente). Se compara una velocidad con la otra, así no cuentan las pausas. Sin ese dato (cinta, pista) queda sin él."""
    valid = [(t, v, g) for t, m, v, g in samples if t is not None and m is not None]
    if not parts or not valid:
        return parts
    out, start, j = [], valid[0][0], 0
    for part in parts:
        end, real, flat, covered = start + part.seconds, 0.0, 0.0, 0.0
        while j + 1 < len(valid) and valid[j][0] < end:
            (t0, v, g), t1 = valid[j], valid[j + 1][0]
            step = max(0.0, min(t1, end) - max(t0, start))
            if v and g and v > 0.5 and step <= 30:
                real, flat, covered = real + v * step, flat + g * step, covered + step
            if t1 > end:
                break
            j += 1
        factor = min(max(flat / real, 0.7), 1.4) if real and covered >= part.seconds / 2 else None
        out.append(replace(part, flat=part.seconds / factor) if factor else part)
        start = end
    return tuple(out)


def _samples_by_activity(conn: sqlite3.Connection) -> dict[int, list[efficiency.Sample]]:
    samples: dict[int, list[efficiency.Sample]] = defaultdict(list)
    for r in conn.execute("SELECT activity_id, t_s, hr, speed, gap_speed FROM activity_samples ORDER BY activity_id, idx"):
        samples[r[0]].append((r[1], r[2], r[3], r[4]))
    return samples


def _garmin_reference(conn: sqlite3.Connection) -> dict[str, tuple[float | None, float | None, float | None]]:
    return {
        r["date"]: (r["garmin_acute_load"], r["garmin_chronic_load"], r["vo2max"])
        for r in conn.execute("SELECT date, garmin_acute_load, garmin_chronic_load, vo2max FROM daily")
    }


BEST_EFFORTS = (("fastest_1k_s", 1000.0), ("fastest_mile_s", 1609.344), ("fastest_5k_s", 5000.0),
                ("fastest_10k_s", 10000.0), ("fastest_half_s", 21097.5))


def _wellness(conn: sqlite3.Connection) -> dict[str, Wellness]:
    # el sueño que necesitabas, tus horas, la temperatura de la piel y tu respiración dormido salen de la respuesta original
    targets = {r["date"]: (*parsers.sleep_target(payload), parsers.wake_time(payload), parsers.skin_temp(payload),
                           parsers.sleep_respiration(payload))
               for r in conn.execute("SELECT date, payload FROM raw_daily WHERE kind = 'sleep'")
               for payload in (json.loads(r["payload"]),)}
    out: dict[str, Wellness] = {}
    for r in conn.execute(
        """SELECT date, resting_hr, hrv_last_night, hrv_weekly_avg, hrv_baseline_low, hrv_baseline_high, hrv_status,
                  sleep_s, sleep_score, respiration_avg, stress_avg, deep_s, rem_s, light_s FROM daily ORDER BY date"""
    ):
        sleep = _float(r["sleep_s"])
        need, bed, wake, temp, breath = targets.get(r["date"], (None,) * 5)
        deep, rem, light = (s / 3600 if sleep and (s := _float(r[k])) is not None else None for k in ("deep_s", "rem_s", "light_s"))
        out[r["date"]] = Wellness(
            resting_hr=_float(r["resting_hr"]), hrv=_float(r["hrv_last_night"]), hrv_week=_float(r["hrv_weekly_avg"]),
            hrv_low=_float(r["hrv_baseline_low"]), hrv_high=_float(r["hrv_baseline_high"]),
            hrv_status=r["hrv_status"], sleep_h=sleep / 3600 if sleep else None, sleep_score=_float(r["sleep_score"]),
            sleep_need_h=need if sleep else None, bed_h=bed if sleep else None, wake_h=wake if sleep else None,
            respiration=_float(r["respiration_avg"]) or None, stress=_float(r["stress_avg"]), skin_temp=temp,
            breath=breath, deep_h=deep, rem_h=rem, light_h=light,
        )
    return out


def _elapsed(end: date, now: datetime) -> float:
    """Qué parte del último día ya pasó: a las 6 de la mañana, un cuarto."""
    return (now.hour * 60 + now.minute) / 1440 if end == now.date() else 1.0 if end < now.date() else 0.0


def analyze(conn: sqlite3.Connection, today: date | None = None, now: datetime | None = None) -> Analysis | None:
    """Calcula carga, Fitness/Fatiga/Frescura, fI y estados. None si no hay actividades."""
    rows = conn.execute(
        f"""SELECT activity_id, date, name, type_key, start_local, duration_s, distance_m, avg_hr, garmin_load,
                  max_hr, elev_gain, avg_gap_speed, avg_cadence, json_extract(raw_json, '$.workoutId') AS workout_id,
                  hr_z1_s, hr_z2_s, hr_z3_s, hr_z4_s, hr_z5_s, {", ".join(f for f, _ in BEST_EFFORTS)}
           FROM activities WHERE date IS NOT NULL ORDER BY start_gmt"""
    ).fetchall()
    if not rows:
        return None
    athlete = athlete_from_db(conn)
    model = load.HeartRateModel.for_athlete(athlete.hr_max, athlete.hr_rest, athlete.gender)
    samples = _samples_by_activity(conn)
    by_km = _run_splits(conn)

    # Gimnasio anotado en Hevy: cada entrenamiento se empareja con la sesión del reloj de ese horario.
    how = pesos.read(conn)  # cómo anotas cada peso
    ache = molestia.saved(conn)
    workouts = molestia.mark(pesos.normal(gym.load_workouts(conn), how), ache)
    default_rpe = gym.typical_rpe(workouts)
    timed = [(r["activity_id"], r["type_key"], _when(r["start_local"]), r["duration_s"]) for r in rows]
    pairs = gym.match(workouts, [t for t in timed if t[2] is not None]) if workouts else {}  # type: ignore[misc]
    by_activity = {activity_id: workout_id for workout_id, activity_id in pairs.items()}
    by_id = {w.workout_id: w for w in workouts}
    pulse = {r["activity_id"]: load.session_trimp(r["duration_s"], r["avg_hr"],
                                                  [(s[0], s[1]) for s in samples.get(r["activity_id"], [])], model)
             for r in rows}
    # entre series cuenta tu pulso: el de esa sesión o, si no lo hay, el típico de tus sesiones de fuerza
    usual_rest = gym.rest_rate([t / (r["duration_s"] / 60) for r in rows if r["type_key"] in gym.GYM_TYPES
                                and r["duration_s"] and (t := pulse[r["activity_id"]][0])], model)
    typical = gym.typical_per_minute(workouts, model, default_rpe, usual_rest)

    from . import trote  # usa este módulo: arriba se importarían en círculo
    run_ache = molestia.saved(conn, trote.KEY)
    walks = trote.walked(run_ache, ((r["activity_id"], r["date"], when.isoformat()) for r in rows
                                    if "running" in (r["type_key"] or "") and (when := _when(r["start_local"]))))
    sessions: list[load.Session] = []
    raw_runs: list[tuple[int, date, float, float]] = []
    partial: list[tuple[sqlite3.Row, float | None, str, str, gym.Summary | None, tuple[float, float] | None,
                        float | None]] = []
    for r in rows:
        series = samples.get(r["activity_id"], [])
        trimp, method = pulse[r["activity_id"]]
        domain = load.domain_of(r["type_key"])
        workout = by_id.get(by_activity.get(r["activity_id"], ""))
        summary = gym.summarize(workout) if workout else None
        effort = gym.session_effort(workout, default_rpe) if workout else None
        if workout and effort is not None:  # gimnasio con Hevy: cuenta tu esfuerzo, no solo tu pulso
            minutes = (r["duration_s"] or 0) / 60 or workout.minutes
            rest = trimp / minutes if trimp else usual_rest
            trimp, method = max((trimp, method),
                                (gym.workout_load(workout, minutes, default_rpe, model, rest), HEVY_ONLY),
                                key=lambda pair: pair[0] or 0.0)
            domain = load.STRENGTH
        elif typical is not None and r["type_key"] in gym.GYM_TYPES and r["duration_s"]:
            trimp, method = max((trimp, method), (typical * r["duration_s"] / 60, TYPICAL),
                                key=lambda pair: pair[0] or 0.0)
        sessions.append(load.Session(r["date"], domain, trimp))
        outdoor = r["type_key"] in efficiency.EFFICIENCY_TYPES and r["activity_id"] not in walks  # con caminata a propósito, tu ritmo contra tu pulso no dice nada
        run = efficiency.run_efficiency(series, athlete.hr_rest) if outdoor else None
        if run:
            raw_runs.append((r["activity_id"], date.fromisoformat(r["date"]), run[0], run[1]))
        partial.append((r, trimp, method, domain, summary, run, efficiency.decoupling(series) if outdoor else None))

    air = clima.load(conn)
    heat = clima.learn([(day, ef, hr, air.get(key)) for key, day, ef, hr in raw_runs])
    # con calor el mismo pulso rinde menos: se devuelve esa parte, para que un día caluroso no parezca perder forma
    runs, slope, hr_ref = efficiency.adjust_for_intensity([(key, day, ef / (1 - heat.loss(air.get(key))), hr) for key, day, ef, hr in raw_runs])
    adjusted = {run.activity_id: run.ef_adj for run in runs}
    activities = [
        ActivityMetrics(
            activity_id=r["activity_id"],
            date=r["date"],
            name=r["name"] or "",
            type_key=r["type_key"] or "",
            domain=domain,
            duration_s=r["duration_s"],
            distance_m=r["distance_m"],
            avg_hr=r["avg_hr"],
            trimp=trimp,
            method=method,
            garmin_load=r["garmin_load"],
            ef=run[0] if run else None,
            ef_adj=adjusted.get(r["activity_id"]),
            zones_s=_zones(r),
            best=tuple((meters, float(r[f])) for f, meters in BEST_EFFORTS if r[f] and r[f] > 0),
            decoupling=drift,
            gym=summary,
            start=(_when(r["start_local"]) or datetime.fromisoformat(r["date"])).isoformat(),
            max_hr=r["max_hr"],
            elev_gain=r["elev_gain"],
            gap_speed=r["avg_gap_speed"],
            cadence=r["avg_cadence"],
            splits=(known := by_km.get(r["activity_id"], ((), (), ())))[0], film=known[1], halts=known[2],
            workout_id=r["workout_id"], weather=air.get(r["activity_id"]), heat=heat.loss(air.get(r["activity_id"])),
        )
        for r, trimp, method, domain, summary, run, drift in partial
    ]
    # lo anotado en Hevy sin una sesión del reloj al mismo tiempo también es entrenamiento
    matched = set(by_activity.values())
    for n, w in enumerate((w for w in workouts if w.workout_id not in matched), 1):
        effort = gym.session_effort(w, default_rpe)
        trimp = gym.workout_load(w, w.minutes, default_rpe, model, usual_rest) if effort is not None else None
        sessions.append(load.Session(w.date, load.STRENGTH, trimp))
        activities.append(ActivityMetrics(
            activity_id=-n, date=w.date, name=w.title or "Gimnasio", type_key="strength_training",
            domain=load.STRENGTH, duration_s=w.minutes * 60, distance_m=None, avg_hr=None, trimp=trimp,
            method=HEVY_ONLY, garmin_load=None, ef=None, ef_adj=None, gym=gym.summarize(w), start=w.start.isoformat(),
        ))
    activities.sort(key=lambda x: (x.date, x.start))

    dates = [date.fromisoformat(r["date"]) for r in rows] + [date.fromisoformat(w.date) for w in workouts]
    start = min(dates)
    end = max([today or date.today(), *dates])
    days = load.day_range(start, end)
    loads = load.daily_loads(sessions, days)
    elapsed = _elapsed(end, now or datetime.now()) if now or today is None else None  # hoy todavía no termina
    total, aerobic, strength = (load.load_series(loads[k]).with_open_day(elapsed or 0.0) for k in ("total", load.AEROBIC, load.STRENGTH))
    levels, trends = efficiency.form_series([(run.date, run.ef_adj) for run in runs], days)
    garmin = _garmin_reference(conn)
    tsb = total.tsb

    out: list[Day] = []
    for i, day in enumerate(days):
        ramp = states.weekly_ramp(total.ctl, i)
        form = states.form_pct(tsb[i], total.ctl[i])
        acute, chronic, vo2 = garmin.get(day.isoformat(), (None, None, None))
        out.append(
            Day(
                date=day,
                load=total.load[i],
                load_aerobic=aerobic.load[i],
                load_strength=strength.load[i],
                ctl=total.ctl[i],
                atl=total.atl[i],
                tsb=tsb[i],
                ctl_aerobic=aerobic.ctl[i],
                atl_aerobic=aerobic.atl[i],
                ctl_strength=strength.ctl[i],
                atl_strength=strength.atl[i],
                ramp=ramp,
                form=form,
                phase=states.phase(ramp),
                fatigue=states.fatigue(form),
                level=levels[i],
                trend=trends[i],
                garmin_acute=acute,
                garmin_chronic=chronic,
                vo2max=vo2,
            )
        )
    race_plan = _race_plan(conn)
    since = str((race_plan or {}).get("inicio") or "9999")
    from . import avance, rendir  # usan este módulo: arriba se importarían en círculo
    wellness, same = _wellness(conn), same_answers(conn)
    found = Analysis(
        athlete=athlete,
        model=model,
        days=out,
        activities=activities,
        races=db.races(conn),
        intensity_slope=slope,
        hr_ref=hr_ref,
        warmup_until=start + timedelta(days=load.CTL_DAYS - 1),
        wellness=wellness,
        elapsed=elapsed,
        gym=rendir.fair(workouts, None),
        pilot=saved_json(conn, PILOT_KEY),
        trial=saved_json(conn, TRIAL_KEY),
        focus=saved_json(conn, FOCUS_KEY),
        ache=ache,
        run_ache=run_ache,
        heat=heat,
        asks_weather=clima.on(conn),
        forecast=pronostico.load(conn, end),
        week_plan=_week_plan(conn),
        same_gear=same,
        loads=how,
        program=saved_program(conn),
        exercise_list=exercise_rows(conn),
        own_workouts=tuple(registro.mine(conn)),
        race_plan=race_plan,
        race_guess=_race_guess(conn),
        offers=_offers(conn),
        journal=diario.load(conn),
        cycle_starts=ciclo.load(conn),
        cycle_more=ciclo.more(conn),
        tracks={r["activity_id"]: samples[r["activity_id"]] for r in rows
                if r["date"] >= since and "running" in (r["type_key"] or "") and r["activity_id"] in samples},
    )
    study = rendir.study(avance.without_deloads(found), wellness, out[-1].date, same) if out else None  # sin las semanas en que levantaste menos a propósito
    return replace(found, gym=rendir.fair(found.gym, study), study=study) if study else found


def saved_json(conn: sqlite3.Connection, key: str) -> dict[str, Any]:
    """Un ajuste guardado como JSON en la tabla meta. Vacío si no está o se dañó."""
    try:
        value = json.loads(db.get_meta(conn, key) or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _race_plan(conn: sqlite3.Connection) -> dict[str, Any] | None:
    try:
        saved = json.loads(db.get_meta(conn, RACE_PLAN_KEY) or "null")
        return saved if isinstance(saved, dict) and saved.get("sesiones") else None
    except ValueError:
        return None


def _offers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    try:
        saved = json.loads(db.get_meta(conn, OFFERS_KEY) or "{}")
        return [x for x in saved.get("lista") or [] if isinstance(x, dict)]
    except (ValueError, AttributeError):
        return []


GUESS_KM = {"time5K": 5.0, "time10K": 10.0, "timeHalfMarathon": 21.0975, "timeMarathon": 42.195}


def _race_guess(conn: sqlite3.Connection) -> dict[float, float]:
    """Los tiempos que te predice Garmin para cada distancia, si los calcula."""
    row = conn.execute("SELECT payload FROM raw_profile WHERE kind = 'race_predictions'").fetchone()
    try:
        saved = json.loads(row["payload"]) if row else {}
    except ValueError:
        return {}
    saved = saved[0] if isinstance(saved, list) and saved else saved
    return {km: float(saved[k]) for k, km in GUESS_KM.items()
            if isinstance(saved, dict) and isinstance(saved.get(k), (int, float)) and saved[k] > 0}


def same_answers(conn: sqlite3.Connection) -> dict[str, dict[str, list[str]]]:
    """Lo que respondiste: {ejercicio: {"gyms": por cuáles se preguntó, "same": en cuáles es igual}}."""
    try:
        saved = json.loads(db.get_meta(conn, SAME_KEY) or "{}")
        found = {str(k): {"gyms": [str(g) for g in v["gyms"]], "same": [str(g) for g in v["same"]]} for k, v in saved.items()}
        new = gym.renamed(conn)  # respondiste con el nombre anterior del ejercicio: la respuesta sigue valiendo
        return {**{new[k]: v for k, v in found.items() if k in new}, **{k: v for k, v in found.items() if k not in new}}
    except (ValueError, AttributeError, KeyError, TypeError):
        return {}


def saved_program(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Las rutinas que sugirió Pulsar, tal como se guardaron (programa.py). None si nunca las pediste."""
    try:
        saved = json.loads(db.get_meta(conn, PROGRAM_KEY) or "null")
    except ValueError:
        return None
    if not isinstance(saved, dict):
        return None
    try:  # las imágenes, las que Hevy entrega hoy: pueden cambiar de dirección después de armar el plan
        images = {**catalogo.pictures(), **{r["template_id"]: r["url"] for r in conn.execute("SELECT template_id, url FROM hevy_images")}}
        options = [x for g in saved.get("gimnasios") or [] for day in g["rutinas"] for slot in day["huecos"] for x in slot["opciones"]]
        for x in [*options, *(saved.get("vetados") or [])]:
            x["i"] = images.get(x["id"], x["i"])
        _rename(saved, gym.names(conn))
    except (KeyError, TypeError, AttributeError):
        pass  # dañado: programa.py lo da por perdido
    return saved


def _rename(saved: dict[str, Any], names: dict[str, str]) -> None:
    """El plan guardó cada ejercicio con el nombre de ese día: se pone el de ahora, y el que estaba con dos nombres queda una vez."""
    for g in saved.get("gimnasios") or []:
        new: dict[str, str] = {}
        for slot in (slot for day in g["rutinas"] for slot in day["huecos"]):
            for x in slot["opciones"]:
                if name := names.get(x["id"]):
                    new[x["k"]] = gym.plain(name) or name
                    x["k"], x["n"] = new[x["k"]], name
            slot["opciones"] = list({x["k"]: x for x in reversed(slot["opciones"])}.values())[::-1]
        g["cambios"] = {slot: new.get(k, k) for slot, k in g["cambios"].items()}
        for x in (g.get("relevos") or {}).values():
            x["k"] = new.get(x["k"], x["k"])
    for b in saved.get("vetados") or []:
        if name := names.get(b["id"]):
            b["k"], b["n"] = gym.plain(name) or name, name


def exercise_rows(conn: sqlite3.Connection) -> tuple[dict[str, Any], ...]:
    """Todos los ejercicios, los tuyos incluidos: la lista de Hevy, con sus imágenes, si está tu llave; si no, la de Pulsar (catalogo.py)."""
    found = tuple(dict(r) for r in conn.execute(
        "SELECT t.template_id, t.title, t.kind, t.muscle, t.secondary, t.equipment, t.is_custom, i.url FROM hevy_templates t "
        "LEFT JOIN hevy_images i ON i.template_id = t.template_id ORDER BY t.is_custom, t.title"))
    if any(not r["is_custom"] for r in found):
        return found
    images = {r["template_id"]: r["url"] for r in conn.execute("SELECT template_id, url FROM hevy_images")}  # las de Hevy, si otro perfil tuyo las trajo
    return (*({**r, "url": images.get(r["template_id"], r["url"])} for r in catalogo.rows()), *found)


def _week_plan(conn: sqlite3.Connection) -> dict[int, str]:
    try:
        saved = json.loads(db.get_meta(conn, PLAN_KEY) or "{}")
        return {int(day): str(key) for day, key in sorted(saved.items()) if day in tuple("0123456") and key}
    except (ValueError, AttributeError):
        return {}


def _when(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def _zones(r: sqlite3.Row) -> tuple[float, ...] | None:
    zones = tuple(_float(r[f"hr_z{i}_s"]) or 0.0 for i in range(1, 6))
    return zones if sum(zones) > 0 else None
