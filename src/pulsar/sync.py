# Escrito por Matías Hernán
"""Sincronización incremental Garmin Connect -> base local.

La primera vez descarga todo el historial; después solo lo nuevo (más los
últimos días, que Garmin sigue corrigiendo). Todo se guarda a medida que llega,
así que si se corta se puede volver a correr y sigue donde quedó.
"""

from __future__ import annotations

import gzip
import json
import sqlite3
import statistics
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any

from . import db, parsers
from .garmin import STOP_ERRORS, GarminApi

PAGE_SIZE = 100
REFRESH_DAYS = 3            # días recientes que se vuelven a pedir siempre
ACTIVITY_OVERLAP_DAYS = 7   # margen al buscar actividades nuevas o editadas
DEFAULT_HISTORY_DAYS = 90   # historia diaria si todavía no hay actividades

# Datos diarios que Garmin entrega por rango: tipo -> (método, días por consulta)
RANGE_KINDS: dict[str, tuple[str, int]] = {
    "daily_summary": ("get_daily_summaries", 28),
    "sleep": ("get_sleep_daily", 28),
    "hrv": ("get_hrv_data_range", 28),
    "readiness": ("get_training_readiness_range", 28),
    "rhr": ("get_rhr_daily", 180),
    "vo2max": ("get_max_metrics_range", 28),
}
# Datos diarios que solo se pueden pedir día por día.
DAY_KINDS: dict[str, str] = {
    "training_status": "get_daily_training_status",
}
KIND_LABELS = {
    "daily_summary": "Resumen diario (FC, estrés, Body Battery, pasos)",
    "sleep": "Sueño",
    "hrv": "Variabilidad cardiaca (VFC)",
    "readiness": "Training Readiness",
    "rhr": "FC en reposo",
    "vo2max": "VO2max",
    "training_status": "Carga aguda/crónica de Garmin",
}
# Perfil del atleta: tipo -> (método, argumentos con nombre)
PROFILE_CALLS: dict[str, tuple[str, dict[str, Any]]] = {
    "user_settings": ("get_user_profile", {}),
    "personal_info": ("get_personal_information", {}),
    "hr_zones": ("get_heart_rate_zones", {}),
    "lactate_threshold": ("get_lactate_threshold", {"latest": True}),
    "personal_records": ("get_personal_record", {}),
    "race_predictions": ("get_race_predictions", {}),
}
BLOCK_SUFFIX = ":bloque"    # respuestas por rango que no se pudieron repartir por fecha

Log = Callable[[str], None]
# Avance para una barra de progreso: (fase, hechos, total). Fases: perfil, actividades,
# detalles, diarios, estado, ordenando, listo.
Progress = Callable[[str, int, int], None]


def _no_progress(phase: str, done: int, total: int) -> None:
    pass


@dataclass
class SyncReport:
    activities_seen: int = 0
    activities_new: int = 0
    details_ok: int = 0
    details_without_data: int = 0
    daily_days: dict[str, int] = field(default_factory=dict)
    profile_items: int = 0
    api_calls: int = 0
    errors: list[str] = field(default_factory=list)
    weather: str = ""  # cómo salió lo del clima, para el registro del servidor

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _short(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return f"{type(exc).__name__}: {text[:160]}" if text else type(exc).__name__


def _chunks(start: date, end: date, days: int) -> Iterator[tuple[date, date]]:
    current = start
    while current <= end:
        stop = min(current + timedelta(days=days - 1), end)
        yield current, stop
        current = stop + timedelta(days=1)


def _days(start: date, end: date) -> Iterator[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def _has_undated_data(response: Any) -> bool:
    if isinstance(response, list):
        return bool(response)
    if isinstance(response, dict):
        return any(isinstance(v, list) and v for v in response.values())
    return False


# ----------------------------------------------------------------- cobertura


def _coverage(conn: sqlite3.Connection, kind: str) -> tuple[date, date] | None:
    value = db.get_meta(conn, f"coverage:{kind}")
    if not value or ".." not in value:
        return None
    first, last = value.split("..", 1)
    try:
        return date.fromisoformat(first), date.fromisoformat(last)
    except ValueError:
        return None


def _set_coverage(conn: sqlite3.Connection, kind: str, start: date, today: date) -> None:
    current = _coverage(conn, kind)
    first = min(start, current[0]) if current else start
    db.set_meta(conn, f"coverage:{kind}", f"{first.isoformat()}..{today.isoformat()}")
    conn.commit()


def ranges_to_fetch(
    coverage: tuple[date, date] | None, start: date, today: date, full: bool
) -> list[tuple[date, date]]:
    """Rangos de fechas a pedir dado lo que ya se descargó antes."""
    if start > today:
        return []
    if full or coverage is None:
        return [(start, today)]
    covered_from, covered_to = coverage
    ranges = []
    if start < covered_from:
        ranges.append((start, covered_from - timedelta(days=1)))
    refresh_from = max(start, min(covered_to, today) - timedelta(days=REFRESH_DAYS))
    ranges.append((refresh_from, today))
    return ranges


# ------------------------------------------------------------------ pasos


def _sync_profile(conn: sqlite3.Connection, api: GarminApi, report: SyncReport, log: Log) -> None:
    log("Perfil del atleta (zonas de FC, umbral, récords)...")
    for kind, (method, kwargs) in PROFILE_CALLS.items():
        try:
            payload = api.call(method, **kwargs)
        except STOP_ERRORS:
            raise
        except Exception as exc:  # un dato de perfil que falla no frena lo demás
            report.errors.append(f"perfil/{kind}: {_short(exc)}")
            continue
        if payload is not None:
            db.put_raw_profile(conn, kind, payload)
            report.profile_items += 1
    conn.commit()


def _store_activity(conn: sqlite3.Connection, raw: dict[str, Any], report: SyncReport) -> None:
    row = parsers.parse_activity(raw)
    is_new = not db.activity_exists(conn, row["activity_id"])
    row["raw_json"] = json.dumps(raw, ensure_ascii=False)
    row["synced_at"] = db.now_iso()
    db.upsert(conn, "activities", row, "activity_id")
    report.activities_seen += 1
    report.activities_new += int(is_new)


def _sync_activities(
    conn: sqlite3.Connection, api: GarminApi, report: SyncReport, log: Log, *, today: date, full: bool
) -> None:
    log("Actividades...")
    last = db.last_activity_date(conn)
    try:
        if full or last is None:
            start = 0
            while True:
                page = parsers.activity_list(api.call("get_activities", start, PAGE_SIZE))
                for raw in page:
                    _store_activity(conn, raw, report)
                conn.commit()
                if page:
                    log(f"  {report.activities_seen} actividades leídas")
                if len(page) < PAGE_SIZE:
                    break
                start += PAGE_SIZE
        else:
            since = date.fromisoformat(last) - timedelta(days=ACTIVITY_OVERLAP_DAYS)
            until = today + timedelta(days=1)
            page = parsers.activity_list(api.call("get_activities_by_date", since.isoformat(), until.isoformat()))
            for raw in page:
                _store_activity(conn, raw, report)
            conn.commit()
    except STOP_ERRORS:
        raise
    except Exception as exc:
        report.errors.append(f"actividades: {_short(exc)}")
    log(f"  {report.activities_seen} revisadas, {report.activities_new} nuevas")


def store_details(conn: sqlite3.Connection, activity_id: int, details: Any) -> int:
    """Guarda el detalle crudo (comprimido) y sus muestras. Devuelve cuántas muestras hubo."""
    samples = parsers.parse_detail_samples(details)
    n_samples = db.replace_samples(conn, activity_id, samples)
    if n_samples:
        status = "ok"
    else:
        status = "empty" if details is not None else "not_found"
    raw_gz = None
    if details is not None:
        raw_gz = gzip.compress(json.dumps(details, ensure_ascii=False).encode("utf-8"))
    db.upsert(
        conn,
        "activity_details",
        {
            "activity_id": activity_id,
            "status": status,
            "n_samples": n_samples,
            "raw_gz": raw_gz,
            "fetched_at": db.now_iso(),
        },
        "activity_id",
    )
    return n_samples


def _sync_details(
    conn: sqlite3.Connection, api: GarminApi, report: SyncReport, log: Log, progress: Progress = _no_progress
) -> None:
    pending = db.activities_without_details(conn)
    if not pending:
        log("Detalle de actividades: al día")
        return
    log(f"Detalle segundo a segundo de {len(pending)} actividades (FC, ritmo, potencia)...")
    for n, activity_id in enumerate(pending, 1):
        progress("detalles", n - 1, len(pending))
        try:
            details = api.call("get_activity_details", str(activity_id))
        except STOP_ERRORS:
            raise
        except Exception as exc:
            report.errors.append(f"detalle {activity_id}: {_short(exc)}")
            continue
        if store_details(conn, activity_id, details):
            report.details_ok += 1
        else:
            report.details_without_data += 1
        conn.commit()
        if n % 25 == 0 or n == len(pending):
            log(f"  {n}/{len(pending)}")
    progress("detalles", len(pending), len(pending))


def _sync_daily(
    conn: sqlite3.Connection,
    api: GarminApi,
    report: SyncReport,
    log: Log,
    *,
    start: date,
    today: date,
    full: bool,
    progress: Progress = _no_progress,
) -> None:
    log(f"Datos diarios desde {start.isoformat()}...")
    for i, (kind, (method, chunk_days)) in enumerate(RANGE_KINDS.items()):
        progress("diarios", i, len(RANGE_KINDS))
        days, ok = 0, True
        for first, last in ranges_to_fetch(_coverage(conn, kind), start, today, full):
            for c_from, c_to in _chunks(first, last, chunk_days):
                try:
                    response = api.call(method, c_from.isoformat(), c_to.isoformat())
                except STOP_ERRORS:
                    raise
                except Exception as exc:
                    ok = False
                    report.errors.append(f"{kind} {c_from}..{c_to}: {_short(exc)}")
                    continue
                by_date = parsers.split_by_date(response)
                if not by_date and _has_undated_data(response):
                    # Formato inesperado: se guarda entero para no perderlo.
                    db.put_raw_daily(conn, kind + BLOCK_SUFFIX, c_from.isoformat(), response)
                    report.errors.append(
                        f"{kind} {c_from}..{c_to}: formato no reconocido (quedó guardado en bruto)"
                    )
                for day, items in by_date.items():
                    db.put_raw_daily(conn, kind, day, items)
                days += len(by_date)
                conn.commit()
        if ok:
            _set_coverage(conn, kind, start, today)
        report.daily_days[kind] = days
        log(f"  {KIND_LABELS[kind]}: {days} días")

    for kind, method in DAY_KINDS.items():
        pending = [
            day
            for first, last in ranges_to_fetch(_coverage(conn, kind), start, today, full)
            for day in _days(first, last)
        ]
        if len(pending) > 10:
            log(f"  {KIND_LABELS[kind]}: {len(pending)} días, uno por uno...")
        days, ok = 0, True
        for n, day in enumerate(pending, 1):
            progress("estado", n - 1, len(pending))
            try:
                response = api.call(method, day.isoformat())
            except STOP_ERRORS:
                raise
            except Exception as exc:
                ok = False
                report.errors.append(f"{kind} {day}: {_short(exc)}")
                continue
            if response:
                db.put_raw_daily(conn, kind, day.isoformat(), [response])
                days += 1
            if n % 25 == 0:
                conn.commit()
                log(f"    {n}/{len(pending)}")
        conn.commit()
        if ok:
            _set_coverage(conn, kind, start, today)
        report.daily_days[kind] = days
        log(f"  {KIND_LABELS[kind]}: {days} días")


def default_daily_start(conn: sqlite3.Connection, today: date) -> date:
    first = db.first_activity_date(conn)
    return date.fromisoformat(first) if first else today - timedelta(days=DEFAULT_HISTORY_DAYS)


# ---------------------------------------------------------------- principal


def _sync_offers(conn: sqlite3.Connection, api: GarminApi, today: date, log: Log) -> None:
    """Los entrenamientos de tu calendario de Garmin, una vez al día. Es un extra: si falla, lo demás sigue."""
    from . import traer  # usa el análisis, que se arma con lo que guarda este módulo

    try:
        found = traer.refresh(conn, api, today)
    except STOP_ERRORS:
        raise
    except Exception as exc:
        log(f"  No se pudo leer tu calendario de entrenamientos: {_short(exc)}")
        return
    if found is not None:
        log(f"  Entrenamientos en tu calendario: {found}")


def _weather(conn: sqlite3.Connection, today: date, log: Log) -> str:
    """Qué temperatura había en cada salida (clima.py) y la de los próximos días (pronostico.py). Es un extra: si falla, lo demás sigue."""
    from . import clima, pronostico

    told = []
    for what, ask in (("el clima de tus salidas", clima.refresh), ("el pronóstico", pronostico.refresh)):
        try:
            if found := ask(conn, today):
                told.append("Pronóstico al día" if ask is pronostico.refresh else f"Clima de {found} salida{'' if found == 1 else 's'}")
        except Exception as exc:
            told.append(f"No se pudo traer {what}: {_short(exc)}")
    if said := ". ".join(told):
        log(f"  {said}")
    return said


def _care(conn: sqlite3.Connection, today: date, log: Log) -> None:
    """La zona que cuidas al correr: tus próximas salidas, según cómo vas hoy (trote.py). Es un extra: si falla, lo demás sigue."""
    from . import trote  # usa lo que guarda este módulo

    try:
        if trote.renew(conn, today):
            log("  Plan al día con la zona que cuidas")
    except Exception as exc:
        log(f"  No se pudo poner al día la zona que cuidas: {_short(exc)}")


def _auto_send(conn: sqlite3.Connection, api: GarminApi, today: date, log: Log) -> None:
    """«Mandar solas al reloj»: lo de las próximas 2 semanas que no está al día en tu Garmin. Es un extra: si falla, lo demás sigue."""
    from . import analysis, carrera, reloj  # usan lo que guarda este módulo

    try:
        raw = analysis._race_plan(conn)
        plan = carrera.Plan.from_dict(raw) if raw else None
    except (KeyError, TypeError, ValueError):
        return
    if plan is None or not plan.auto:
        return
    done = {r["date"] for r in conn.execute("SELECT date FROM activities WHERE type_key LIKE '%running%' AND date >= ?", (today.isoformat(),))}
    waiting = [s for s in reloj.coming(plan, today) if s.date.isoformat() not in done]
    if not waiting and not plan.drop and not plan.lift:
        return
    try:
        sent = reloj.send(api, plan, waiting, lambda p: carrera.save(conn, p))
    except STOP_ERRORS:
        raise
    except Exception as exc:
        log(f"  No se pudo mandar tu plan al reloj: {_short(exc)}")
        return
    if sent.total:
        log(f"  Plan en tu reloj: {sent.total} sesiones al día")


def run_sync(
    conn: sqlite3.Connection,
    api: GarminApi,
    *,
    today: date | None = None,
    since: date | None = None,
    full: bool = False,
    details: bool = True,
    daily: bool = True,
    log: Log = print,
    progress: Progress = _no_progress,
) -> SyncReport:
    """Sincroniza perfil, actividades, detalle y datos diarios; luego normaliza."""
    today = today or date.today()
    report = SyncReport()
    log_id = db.start_sync_log(conn)
    status = "interrumpido"
    try:
        progress("perfil", 0, 1)
        _sync_profile(conn, api, report, log)
        progress("actividades", 0, 1)
        _sync_activities(conn, api, report, log, today=today, full=full)
        if details:
            _sync_details(conn, api, report, log, progress)
        if daily:
            start = since or default_daily_start(conn, today)
            _sync_daily(conn, api, report, log, start=start, today=today, full=full, progress=progress)
            _sync_offers(conn, api, today, log)
            report.weather = _weather(conn, today, log)
            _care(conn, today, log)
            _auto_send(conn, api, today, log)
        progress("ordenando", 0, 1)
        rebuild(conn)
        progress("listo", 1, 1)
        status = "ok" if not report.errors else "ok con avisos"
        return report
    finally:
        report.api_calls = api.calls
        db.finish_sync_log(conn, log_id, status, report.to_dict())


def rebuild(conn: sqlite3.Connection, *, samples: bool = False) -> dict[str, int]:
    """Vuelve a armar las tablas normalizadas desde lo crudo guardado (sin red). O queda todo, o nada cambia."""
    conn.commit()  # lo descargado hasta aquí queda guardado pase lo que pase
    with conn:  # si algo falla a mitad de camino, se deshace entero: nunca datos a medias
        return _rebuild(conn, samples)


def _rebuild(conn: sqlite3.Connection, samples: bool) -> dict[str, int]:
    counts: dict[str, int] = {}

    rows = conn.execute("SELECT activity_id, raw_json FROM activities").fetchall()
    for r in rows:
        db.update(conn, "activities", parsers.parse_activity(json.loads(r["raw_json"])), "activity_id")
    counts["activities"] = len(rows)

    if samples:
        rows = conn.execute(
            "SELECT activity_id, raw_gz FROM activity_details WHERE raw_gz IS NOT NULL"
        ).fetchall()
        for r in rows:
            details = json.loads(gzip.decompress(r["raw_gz"]))
            n = db.replace_samples(conn, r["activity_id"], parsers.parse_detail_samples(details))
            conn.execute(
                "UPDATE activity_details SET n_samples = ?, status = ? WHERE activity_id = ?",
                (n, "ok" if n else "empty", r["activity_id"]),
            )
        counts["details"] = len(rows)

    by_date: dict[str, dict[str, list[Any]]] = {}
    blocks: list[tuple[str, Any]] = []
    for r in conn.execute("SELECT kind, date, payload FROM raw_daily ORDER BY kind, date"):
        payload = json.loads(r["payload"])
        if r["kind"].endswith(BLOCK_SUFFIX):
            blocks.append((r["kind"][: -len(BLOCK_SUFFIX)], payload))
            continue
        items = payload if isinstance(payload, list) else [payload]
        by_date.setdefault(r["date"], {})[r["kind"]] = items
    for kind, payload in blocks:
        for day, items in parsers.split_by_date(payload).items():
            by_date.setdefault(day, {}).setdefault(kind, items)

    conn.execute("DELETE FROM daily")
    n_daily = 0
    for day in sorted(by_date):
        row = parsers.parse_daily(day, by_date[day])
        if parsers.has_metrics(row):
            db.upsert(conn, "daily", row, "date")
            n_daily += 1
    counts["daily"] = n_daily

    profile = {r["kind"]: json.loads(r["payload"]) for r in conn.execute("SELECT kind, payload FROM raw_profile")}
    params = parsers.parse_athlete(profile)
    if "hr_rest" not in params:
        recent = [
            r[0]
            for r in conn.execute(
                "SELECT resting_hr FROM daily WHERE resting_hr IS NOT NULL ORDER BY date DESC LIMIT 30"
            )
        ]
        if recent:
            params["hr_rest"] = round(statistics.median(recent), 1)
    for key, value in params.items():
        db.set_athlete_param(conn, key, value, "garmin")
    counts["athlete"] = len(params)
    return counts
