# Escrito por Matías Hernán
"""Traducción de las respuestas crudas de Garmin a filas normalizadas.

Todas las funciones son puras y tolerantes: Garmin agrega, quita y renombra
campos sin aviso, así que un dato ausente se convierte en ``None`` en vez de
cortar la sincronización. Las respuestas originales se guardan aparte, de modo
que si algo se interpreta mal basta con corregir este archivo y correr
``pulsar rebuild`` (sin volver a descargar nada).
"""

from __future__ import annotations

import math
from typing import Any

# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------


def num(value: Any) -> float | None:
    """Convierte a float; None si no es un número finito."""
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(result) or math.isinf(result) else result


def nonneg(value: Any) -> float | None:
    """Como ``num`` pero descarta negativos (Garmin usa -1/-2 para 'sin dato')."""
    result = num(value)
    return result if result is not None and result >= 0 else None


def coalesce(*values: Any) -> Any:
    """Primer valor que no sea None."""
    for value in values:
        if value is not None:
            return value
    return None


def dig(obj: Any, *path: str | int) -> Any:
    """Recorre diccionarios/listas anidados; None si algún paso no existe."""
    current = obj
    for step in path:
        if isinstance(current, dict):
            current = current.get(step)
        elif (
            isinstance(current, list)
            and isinstance(step, int)
            and -len(current) <= step < len(current)
        ):
            current = current[step]
        else:
            return None
        if current is None:
            return None
    return current


def find_key(obj: Any, key: str, max_depth: int = 6) -> Any:
    """Busca ``key`` en cualquier nivel de un JSON anidado (la más superficial gana)."""
    level = [obj]
    for _ in range(max_depth + 1):
        next_level: list[Any] = []
        for node in level:
            if isinstance(node, dict):
                if node.get(key) is not None:
                    return node[key]
                next_level.extend(node.values())
            elif isinstance(node, list):
                next_level.extend(node)
        if not next_level:
            break
        level = next_level
    return None


def pick(obj: Any, *keys: str) -> Any:
    """Primer valor no nulo entre varias claves: primero arriba, luego en profundidad."""
    if isinstance(obj, dict):
        for key in keys:
            if obj.get(key) is not None:
                return obj[key]
    for key in keys:
        value = find_key(obj, key)
        if value is not None:
            return value
    return None


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


# --------------------------------------------------------------------------
# Actividades
# --------------------------------------------------------------------------

ACTIVITY_COLUMNS = (
    "activity_id", "name", "type_key", "parent_type_id", "event_type",
    "start_local", "start_gmt", "date",
    "duration_s", "moving_s", "elapsed_s", "distance_m",
    "avg_speed", "max_speed", "avg_gap_speed", "elev_gain", "elev_loss",
    "avg_hr", "max_hr", "hr_z1_s", "hr_z2_s", "hr_z3_s", "hr_z4_s", "hr_z5_s",
    "avg_power", "norm_power", "max_power", "avg_cadence", "calories",
    "aerobic_te", "anaerobic_te", "te_label", "garmin_load", "vo2max",
    "fastest_1k_s", "fastest_mile_s", "fastest_5k_s", "fastest_10k_s",
    "fastest_half_s", "fastest_marathon_s",
    "is_manual", "device_id", "location",
)


def parse_activity(raw: dict[str, Any]) -> dict[str, Any]:
    """Resumen de actividad (lista de Garmin Connect) -> fila de ``activities``."""
    start_local = _text(raw.get("startTimeLocal"))
    manual = raw.get("manualActivity") or raw.get("isManualActivity")
    device = raw.get("deviceId")
    return {
        "activity_id": int(raw["activityId"]),
        "name": _text(raw.get("activityName")),
        "type_key": _text(dig(raw, "activityType", "typeKey")),
        "parent_type_id": num(dig(raw, "activityType", "parentTypeId")),
        "event_type": _text(dig(raw, "eventType", "typeKey")),
        "start_local": start_local,
        "start_gmt": _text(raw.get("startTimeGMT")),
        "date": start_local[:10] if start_local and len(start_local) >= 10 else None,
        "duration_s": num(raw.get("duration")),
        "moving_s": num(raw.get("movingDuration")),
        "elapsed_s": num(raw.get("elapsedDuration")),
        "distance_m": num(raw.get("distance")),
        "avg_speed": num(raw.get("averageSpeed")),
        "max_speed": num(raw.get("maxSpeed")),
        "avg_gap_speed": num(raw.get("avgGradeAdjustedSpeed")),
        "elev_gain": num(raw.get("elevationGain")),
        "elev_loss": num(raw.get("elevationLoss")),
        "avg_hr": num(raw.get("averageHR")),
        "max_hr": num(raw.get("maxHR")),
        "hr_z1_s": num(raw.get("hrTimeInZone_1")),
        "hr_z2_s": num(raw.get("hrTimeInZone_2")),
        "hr_z3_s": num(raw.get("hrTimeInZone_3")),
        "hr_z4_s": num(raw.get("hrTimeInZone_4")),
        "hr_z5_s": num(raw.get("hrTimeInZone_5")),
        "avg_power": num(raw.get("avgPower")),
        "norm_power": num(raw.get("normPower")),
        "max_power": num(raw.get("maxPower")),
        "avg_cadence": num(
            coalesce(
                raw.get("averageRunningCadenceInStepsPerMinute"),
                raw.get("averageBikingCadenceInRevPerMinute"),
            )
        ),
        "calories": num(raw.get("calories")),
        "aerobic_te": num(raw.get("aerobicTrainingEffect")),
        "anaerobic_te": num(raw.get("anaerobicTrainingEffect")),
        "te_label": _text(raw.get("trainingEffectLabel")),
        "garmin_load": num(raw.get("activityTrainingLoad")),
        "vo2max": num(raw.get("vO2MaxValue")),
        "fastest_1k_s": num(raw.get("fastestSplit_1000")),
        "fastest_mile_s": num(raw.get("fastestSplit_1609")),
        "fastest_5k_s": num(raw.get("fastestSplit_5000")),
        "fastest_10k_s": num(raw.get("fastestSplit_10000")),
        "fastest_half_s": num(raw.get("fastestSplit_21098")),
        "fastest_marathon_s": num(raw.get("fastestSplit_42195")),
        "is_manual": 1 if manual else 0,
        "device_id": int(device) if isinstance(device, int) and not isinstance(device, bool) else None,
        "location": _text(raw.get("locationName")),
    }


def activity_list(page: Any) -> list[dict[str, Any]]:
    """Extrae la lista de actividades de una página de ``get_activities``."""
    if isinstance(page, list):
        return [a for a in page if isinstance(a, dict) and "activityId" in a]
    if isinstance(page, dict):
        for value in page.values():
            if isinstance(value, list) and value and isinstance(value[0], dict) and "activityId" in value[0]:
                return [a for a in value if isinstance(a, dict) and "activityId" in a]
    return []


# --------------------------------------------------------------------------
# Detalle de actividad (series de tiempo)
# --------------------------------------------------------------------------

SAMPLE_CHANNELS: dict[str, tuple[str, ...]] = {
    "hr": ("directHeartRate",),
    "speed": ("directSpeed", "directEnhancedSpeed"),
    "gap_speed": ("directGradeAdjustedSpeed",),
    "power": ("directPower",),
    "cadence": ("directDoubleCadence", "directRunCadence", "directBikeCadence"),
    "altitude": ("directElevation", "directEnhancedElevation"),
    "distance_m": ("sumDistance",),
}

SAMPLE_COLUMNS = ("activity_id", "idx", "t_s", "ts_ms", *SAMPLE_CHANNELS)


def detail_rows(details: dict[str, Any]) -> list[dict[str, Any]]:
    """Resuelve las métricas posicionales de ``get_activity_details`` en dicts por muestra."""
    index_to_key: dict[int, str] = {}
    for descriptor in details.get("metricDescriptors") or []:
        if not isinstance(descriptor, dict):
            continue
        key, index = descriptor.get("key"), descriptor.get("metricsIndex")
        if isinstance(key, str) and isinstance(index, int) and not isinstance(index, bool) and index >= 0:
            index_to_key[index] = key
    rows = []
    for sample in details.get("activityDetailMetrics") or []:
        metrics = (sample.get("metrics") or []) if isinstance(sample, dict) else []
        rows.append({key: metrics[i] for i, key in index_to_key.items() if i < len(metrics)})
    return rows


def parse_detail_samples(details: Any) -> list[dict[str, Any]]:
    """Detalle de actividad -> muestras con tiempo, FC, velocidad, potencia, etc.

    ``t_s`` son los segundos de cronómetro (``sumDuration``); si no vienen, se
    calculan desde la marca de tiempo. ``ts_ms`` es la marca de tiempo UTC en ms.
    """
    if not isinstance(details, dict):
        return []
    rows = detail_rows(details)
    t0 = next((num(r.get("directTimestamp")) for r in rows if num(r.get("directTimestamp")) is not None), None)
    samples = []
    for idx, row in enumerate(rows):
        ts = num(row.get("directTimestamp"))
        t = num(coalesce(row.get("sumDuration"), row.get("sumElapsedDuration")))
        if t is None and ts is not None and t0 is not None:
            t = (ts - t0) / 1000.0
        sample: dict[str, Any] = {"idx": idx, "t_s": t, "ts_ms": ts}
        for column, keys in SAMPLE_CHANNELS.items():
            sample[column] = num(coalesce(*(row.get(k) for k in keys)))
        if t is not None or any(sample[c] is not None for c in SAMPLE_CHANNELS):
            samples.append(sample)
    return samples


# --------------------------------------------------------------------------
# Datos diarios (respuestas por rango que se reparten por fecha)
# --------------------------------------------------------------------------

_DATE_KEYS = ("calendarDate", "summaryDate", "date")
_NESTED_DATE_PATHS = (
    ("generic", "calendarDate"),
    ("dailySleepDTO", "calendarDate"),
    ("hrvSummary", "calendarDate"),
)
_LIST_KEYS = ("data", "hrvSummaries", "individualStats", "dailySummaries", "entries", "metrics")


def _is_date(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) >= 10
        and value[4] == "-"
        and value[7] == "-"
        and value[:4].isdigit()
        and value[5:7].isdigit()
        and value[8:10].isdigit()
    )


def item_date(item: Any) -> str | None:
    """Fecha (YYYY-MM-DD) a la que corresponde un elemento de una respuesta de Garmin."""
    if not isinstance(item, dict):
        return None
    for key in _DATE_KEYS:
        if _is_date(item.get(key)):
            return item[key][:10]
    for path in _NESTED_DATE_PATHS:
        value = dig(item, *path)
        if _is_date(value):
            return value[:10]
    return None


def _is_dated_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(x, dict) for x in value)
        and any(item_date(x) for x in value)
    )


def dated_items(response: Any) -> list[dict[str, Any]]:
    """Lista de elementos con fecha dentro de una respuesta (lista o dict envoltorio)."""
    if isinstance(response, list):
        return [x for x in response if isinstance(x, dict)]
    if not isinstance(response, dict):
        return []
    for key in _LIST_KEYS:
        if _is_dated_list(response.get(key)):
            return response[key]
    for value in response.values():
        if _is_dated_list(value):
            return value
    return [response] if item_date(response) else []


def split_by_date(response: Any) -> dict[str, list[dict[str, Any]]]:
    """Reparte una respuesta por rango en {fecha: [elementos]}."""
    out: dict[str, list[dict[str, Any]]] = {}
    for item in dated_items(response):
        day = item_date(item)
        if day:
            out.setdefault(day, []).append(item)
    return out


DAILY_COLUMNS = (
    "date",
    "resting_hr", "min_hr", "max_hr",
    "hrv_last_night", "hrv_weekly_avg", "hrv_status", "hrv_baseline_low", "hrv_baseline_high",
    "sleep_s", "deep_s", "light_s", "rem_s", "awake_s", "sleep_score",
    "stress_avg", "bb_high", "bb_low", "bb_charged", "bb_drained",
    "steps", "active_kcal", "im_moderate", "im_vigorous", "respiration_avg", "spo2_avg",
    "readiness_score", "readiness_level", "recovery_time_min",
    "garmin_acute_load", "garmin_chronic_load", "garmin_acwr", "training_status",
    "vo2max",
)


def _first_item(items_by_kind: dict[str, list[Any]], kind: str) -> dict[str, Any] | None:
    for item in items_by_kind.get(kind) or []:
        if isinstance(item, dict):
            return item
    return None


def morning_entry(entries: Any) -> dict[str, Any] | None:
    """Entre varios cálculos de Training Readiness del día, el de al despertar."""
    entries = [e for e in (entries or []) if isinstance(e, dict)]
    if not entries:
        return None
    for entry in entries:
        if entry.get("inputContext") == "AFTER_WAKEUP_RESET":
            return entry
    return min(entries, key=lambda e: str(e.get("timestampLocal") or e.get("timestamp") or ""))


# (columna, ruta en el formato anidado actual, claves del formato plano antiguo)
_SUMMARY_FIELDS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("resting_hr", ("heartRate", "restingValue"), ("restingHeartRate",)),
    ("min_hr", ("heartRate", "minValue"), ("minHeartRate",)),
    ("max_hr", ("heartRate", "maxValue"), ("maxHeartRate",)),
    ("stress_avg", ("stress", "avgLevel"), ("averageStressLevel",)),
    ("bb_high", ("bodyBattery", "maxValue"), ("bodyBatteryHighestValue",)),
    ("bb_low", ("bodyBattery", "minValue"), ("bodyBatteryLowestValue",)),
    ("bb_charged", ("bodyBattery", "chargedValue"), ("bodyBatteryChargedValue",)),
    ("bb_drained", ("bodyBattery", "drainedValue"), ("bodyBatteryDrainedValue",)),
    ("steps", ("movement", "steps", "value"), ("totalSteps",)),
    ("active_kcal", ("calories", "burnedActive"), ("activeKilocalories",)),
    ("im_moderate", ("intensityMinutes", "moderate"), ("moderateIntensityMinutes",)),
    ("im_vigorous", ("intensityMinutes", "vigorous"), ("vigorousIntensityMinutes",)),
    ("respiration_avg", ("respiration", "avgValue"), ("avgWakingRespirationValue", "averageRespirationValue")),
    ("spo2_avg", ("pulseOx", "avgValue"), ("averageSpo2",)),
)


def _sleep_values(sleep: dict[str, Any]) -> dict[str, Any]:
    # Rango: {"calendarDate", "values": {...}}; día suelto: {"dailySleepDTO": {...}}.
    return next((sleep[k] for k in ("values", "dailySleepDTO") if isinstance(sleep.get(k), dict)), sleep)


SLEEP_NEED_MIN = (240.0, 840.0)  # fuera de 4 a 14 horas no es una necesidad de sueño creíble


def sleep_target(payload: Any) -> tuple[float | None, float | None]:
    """(horas que Garmin estima que necesitabas dormir esa noche, hora a la que te dormiste).

    La hora va contada desde la medianoche: 1,5 es la 1:30 y −0,5 son las 23:30.
    """
    sleep = _first_item({"sleep": payload if isinstance(payload, list) else [payload]}, "sleep")
    if not sleep:
        return None, None
    values = _sleep_values(sleep)
    need = nonneg(coalesce(dig(values, "sleepNeed", "actual"), dig(values, "sleepNeed", "baseline"),
                           pick(values, "sleepNeed")))
    if need is not None and not SLEEP_NEED_MIN[0] <= need <= SLEEP_NEED_MIN[1]:
        need = None
    start = nonneg(pick(values, "localSleepStartTimeInMillis", "sleepStartTimestampLocal"))
    bed = None
    if start:
        hour = start / 3_600_000 % 24  # Garmin manda la hora local como si fuera UTC
        bed = hour - 24 if hour >= 12 else hour
    return (need / 60 if need is not None else None), bed


SLEEP_MAX_H = 18.0  # una noche más larga que esto es un registro roto


def wake_time(payload: Any) -> float | None:
    """A qué hora despertaste, contada desde la misma medianoche que la hora de dormirte de ``sleep_target``."""
    sleep = _first_item({"sleep": payload if isinstance(payload, list) else [payload]}, "sleep")
    if not sleep:
        return None
    values = _sleep_values(sleep)
    start = nonneg(pick(values, "localSleepStartTimeInMillis", "sleepStartTimestampLocal"))
    end = nonneg(pick(values, "localSleepEndTimeInMillis", "sleepEndTimestampLocal"))
    if not start or not end or not 0 < end - start <= SLEEP_MAX_H * 3_600_000:
        return None
    hour = start / 3_600_000 % 24
    return (hour - 24 if hour >= 12 else hour) + (end - start) / 3_600_000


SKIN_TEMP_MAX = 8.0  # °C; más lejos que esto de lo habitual es un registro roto


def skin_temp(payload: Any) -> float | None:
    """Temperatura de la piel esa noche: cuántos °C sobre o bajo tu nivel de siempre. None si el reloj no la mide."""
    sleep = _first_item({"sleep": payload if isinstance(payload, list) else [payload]}, "sleep")
    if not sleep:
        return None
    value = coalesce(pick(_sleep_values(sleep), "skinTempC", "avgSkinTempDeviationC"), sleep.get("avgSkinTempDeviationC"))
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not abs(value) <= SKIN_TEMP_MAX:
        return None
    return float(value) + 0.0  # Garmin a veces manda −0,0


BREATHS = (5.0, 40.0)  # respiraciones por minuto creíbles


def sleep_respiration(payload: Any) -> float | None:
    """Respiraciones por minuto mientras dormías, con decimales. None si el reloj no las mide."""
    sleep = _first_item({"sleep": payload if isinstance(payload, list) else [payload]}, "sleep")
    if not sleep:
        return None
    value = pick(_sleep_values(sleep), "respiration", "averageRespirationValue")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not BREATHS[0] <= value <= BREATHS[1]:
        return None
    return float(value)


def parse_daily(day: str, items_by_kind: dict[str, list[Any]]) -> dict[str, Any]:
    """Combina todo lo que Garmin dio para un día en una fila de ``daily``."""
    row: dict[str, Any] = dict.fromkeys(DAILY_COLUMNS)
    row["date"] = day

    summary = _first_item(items_by_kind, "daily_summary")
    if summary:
        for column, nested, flat in _SUMMARY_FIELDS:
            # Rutas exactas: buscar "maxValue" a ciegas mezclaría FC, Body Battery y respiración.
            row[column] = nonneg(coalesce(dig(summary, *nested), *(summary.get(k) for k in flat)))

    rhr = _first_item(items_by_kind, "rhr")
    if row["resting_hr"] is None and rhr:
        row["resting_hr"] = nonneg(pick(rhr, "value", "restingHeartRate"))

    sleep_hrv = None
    sleep = _first_item(items_by_kind, "sleep")
    if sleep:
        values = _sleep_values(sleep)
        row["sleep_s"] = nonneg(pick(values, "totalSleepTimeInSeconds", "sleepTimeSeconds"))
        row["deep_s"] = nonneg(pick(values, "deepTime", "deepSleepSeconds"))
        row["light_s"] = nonneg(pick(values, "lightTime", "lightSleepSeconds"))
        row["rem_s"] = nonneg(pick(values, "remTime", "remSleepSeconds"))
        row["awake_s"] = nonneg(pick(values, "awakeTime", "awakeSleepSeconds"))
        score = values.get("sleepScore") if isinstance(values, dict) else None
        if isinstance(score, dict):
            score = score.get("value")
        row["sleep_score"] = nonneg(coalesce(score, dig(find_key(values, "sleepScores"), "overall", "value")))
        if row["resting_hr"] is None:
            row["resting_hr"] = nonneg(pick(values, "restingHeartRate"))
        sleep_hrv = nonneg(pick(values, "avgOvernightHrv"))

    hrv = _first_item(items_by_kind, "hrv")
    if hrv:
        h = hrv["hrvSummary"] if isinstance(hrv.get("hrvSummary"), dict) else hrv
        row["hrv_last_night"] = nonneg(h.get("lastNightAvg"))
        row["hrv_weekly_avg"] = nonneg(h.get("weeklyAvg"))
        row["hrv_status"] = _text(h.get("status"))
        row["hrv_baseline_low"] = nonneg(dig(h, "baseline", "balancedLow"))
        row["hrv_baseline_high"] = nonneg(dig(h, "baseline", "balancedUpper"))
    if row["hrv_last_night"] is None:
        row["hrv_last_night"] = sleep_hrv

    readiness = morning_entry(items_by_kind.get("readiness"))
    readiness_acute = None
    if readiness:
        row["readiness_score"] = nonneg(readiness.get("score"))
        level = _text(readiness.get("level"))
        row["readiness_level"] = None if level == "NONE" else level  # "NONE": reloj aún calibrando
        row["recovery_time_min"] = nonneg(readiness.get("recoveryTime"))
        readiness_acute = nonneg(readiness.get("acuteLoad"))

    status = _first_item(items_by_kind, "training_status")
    status_acute = None
    if status:
        acute = find_key(status, "acuteTrainingLoadDTO")
        if isinstance(acute, dict):
            status_acute = nonneg(acute.get("dailyTrainingLoadAcute"))
            row["garmin_chronic_load"] = nonneg(acute.get("dailyTrainingLoadChronic"))
            row["garmin_acwr"] = nonneg(acute.get("dailyAcuteChronicWorkloadRatio"))
        row["training_status"] = _text(find_key(status, "trainingStatusFeedbackPhrase"))
        if row["training_status"] is None and find_key(status, "trainingPaused") is True:
            row["training_status"] = "PAUSED"
    row["garmin_acute_load"] = coalesce(status_acute, readiness_acute)

    vo2 = _first_item(items_by_kind, "vo2max")
    row["vo2max"] = nonneg(
        coalesce(
            dig(vo2, "generic", "vo2MaxPreciseValue"),
            dig(vo2, "generic", "vo2MaxValue"),
            pick(vo2, "vo2MaxPreciseValue", "vo2MaxValue") if vo2 else None,
        )
    )
    return row


def has_metrics(row: dict[str, Any]) -> bool:
    return any(row.get(c) is not None for c in DAILY_COLUMNS if c != "date")


# --------------------------------------------------------------------------
# Perfil del atleta
# --------------------------------------------------------------------------


def _hr_zone_config(zones: Any) -> dict[str, Any] | None:
    """Configuración de zonas de FC: la de running si existe, si no la general."""
    configs = [z for z in (zones if isinstance(zones, list) else [zones]) if isinstance(z, dict)]
    for sport in ("RUNNING", "DEFAULT"):
        for config in configs:
            if str(config.get("sport", "")).upper() == sport:
                return config
    return configs[0] if configs else None


def parse_athlete(profile: dict[str, Any]) -> dict[str, Any]:
    """Parámetros fisiológicos del atleta a partir de las respuestas de perfil."""
    settings = profile.get("user_settings")
    user = dig(settings, "userData") or {}
    personal = profile.get("personal_info")
    info = dig(personal, "userInfo") or {}
    bio = dig(personal, "biometricProfile") or {}
    zones = _hr_zone_config(profile.get("hr_zones")) or {}
    lactate = profile.get("lactate_threshold")

    weight = num(coalesce(user.get("weight"), bio.get("weight")))
    if weight is not None and weight > 300:  # Garmin guarda el peso en gramos
        weight = round(weight / 1000.0, 1)
    floors = [num(zones.get(f"zone{i}Floor")) for i in range(1, 6)]

    out = {
        "gender": _text(coalesce(user.get("gender"), info.get("genderType"), info.get("gender"))),
        "birth_date": _text(coalesce(user.get("birthDate"), info.get("birthDate"))),
        "weight_kg": weight,
        "height_cm": num(coalesce(user.get("height"), bio.get("height"))),
        "hr_max": num(zones.get("maxHeartRateUsed")),
        "hr_rest": num(zones.get("restingHeartRateUsed")),
        "lthr": num(
            coalesce(
                zones.get("lactateThresholdHeartRateUsed"),
                find_key(lactate, "heartRate"),
                find_key(lactate, "hearRate"),  # error de tipeo histórico de Garmin
                user.get("lactateThresholdHeartRate"),
                bio.get("lactateThresholdHeartRate"),
            )
        ),
        "hr_zone_method": _text(zones.get("trainingMethod")),
        "hr_zone_floors": ",".join(f"{f:g}" for f in floors) if all(f is not None for f in floors) else None,
        "vo2max_running": num(coalesce(user.get("vo2MaxRunning"), bio.get("vo2Max"))),
    }
    return {k: v for k, v in out.items() if v is not None}
