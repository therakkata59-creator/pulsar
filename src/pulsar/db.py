# Escrito por Matías Hernán
"""Base de datos local (SQLite) de Pulsar.

Tiene dos capas:
  * cruda: las respuestas de Garmin tal como llegan (``activities.raw_json``,
    ``activity_details.raw_gz``, ``raw_daily``, ``raw_profile``). Así no se
    pierde nada y se puede reinterpretar sin volver a descargar.
  * normalizada: tablas con columnas claras para el análisis
    (``activities``, ``activity_samples``, ``daily``, ``athlete``).
  * gimnasio: lo registrado en Hevy, serie por serie (``hevy_workouts``, ``hevy_sets``,
    ``hevy_templates``).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 3  # 3: entrenamientos de Hevy

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS activities (
    activity_id        INTEGER PRIMARY KEY,
    name               TEXT,
    type_key           TEXT,
    parent_type_id     INTEGER,
    event_type         TEXT,
    start_local        TEXT,
    start_gmt          TEXT,
    date               TEXT,
    duration_s         REAL,
    moving_s           REAL,
    elapsed_s          REAL,
    distance_m         REAL,
    avg_speed          REAL,
    max_speed          REAL,
    avg_gap_speed      REAL,
    elev_gain          REAL,
    elev_loss          REAL,
    avg_hr             REAL,
    max_hr             REAL,
    hr_z1_s            REAL,
    hr_z2_s            REAL,
    hr_z3_s            REAL,
    hr_z4_s            REAL,
    hr_z5_s            REAL,
    avg_power          REAL,
    norm_power         REAL,
    max_power          REAL,
    avg_cadence        REAL,
    calories           REAL,
    aerobic_te         REAL,
    anaerobic_te       REAL,
    te_label           TEXT,
    garmin_load        REAL,
    vo2max             REAL,
    fastest_1k_s       REAL,
    fastest_mile_s     REAL,
    fastest_5k_s       REAL,
    fastest_10k_s      REAL,
    fastest_half_s     REAL,
    fastest_marathon_s REAL,
    is_manual          INTEGER NOT NULL DEFAULT 0,
    device_id          INTEGER,
    location           TEXT,
    raw_json           TEXT NOT NULL,
    synced_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activities_date ON activities(date);
CREATE INDEX IF NOT EXISTS idx_activities_type ON activities(type_key);

CREATE TABLE IF NOT EXISTS activity_details (
    activity_id INTEGER PRIMARY KEY REFERENCES activities(activity_id) ON DELETE CASCADE,
    status      TEXT NOT NULL,              -- ok | empty | not_found
    n_samples   INTEGER NOT NULL DEFAULT 0,
    raw_gz      BLOB,                       -- JSON original comprimido con gzip
    fetched_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_samples (
    activity_id INTEGER NOT NULL REFERENCES activities(activity_id) ON DELETE CASCADE,
    idx         INTEGER NOT NULL,
    t_s         REAL,     -- segundos de cronómetro desde el inicio
    ts_ms       REAL,     -- marca de tiempo UTC en milisegundos
    hr          REAL,     -- lpm
    speed       REAL,     -- m/s
    gap_speed   REAL,     -- m/s ajustada por pendiente
    power       REAL,     -- W
    cadence     REAL,
    altitude    REAL,     -- m
    distance_m  REAL,     -- m acumulados
    PRIMARY KEY (activity_id, idx)
) WITHOUT ROWID;

-- El aire de cada salida al aire libre (clima.py). Sin temperatura: se preguntó y no había.
CREATE TABLE IF NOT EXISTS weather (
    activity_id INTEGER PRIMARY KEY REFERENCES activities(activity_id) ON DELETE CASCADE,
    temp        REAL,     -- °C, el promedio de la salida
    dew         REAL,     -- punto de rocío, °C
    first       REAL,     -- °C al partir
    last        REAL,     -- °C al terminar
    fetched_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw_daily (
    kind       TEXT NOT NULL,
    date       TEXT NOT NULL,
    payload    TEXT NOT NULL,               -- JSON: lista de elementos de ese día
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (kind, date)
);

CREATE TABLE IF NOT EXISTS raw_profile (
    kind       TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily (
    date                TEXT PRIMARY KEY,
    resting_hr          REAL,
    min_hr              REAL,
    max_hr              REAL,
    hrv_last_night      REAL,
    hrv_weekly_avg      REAL,
    hrv_status          TEXT,
    hrv_baseline_low    REAL,
    hrv_baseline_high   REAL,
    sleep_s             REAL,
    deep_s              REAL,
    light_s             REAL,
    rem_s               REAL,
    awake_s             REAL,
    sleep_score         REAL,
    stress_avg          REAL,
    bb_high             REAL,
    bb_low              REAL,
    bb_charged          REAL,
    bb_drained          REAL,
    steps               REAL,
    active_kcal         REAL,
    im_moderate         REAL,
    im_vigorous         REAL,
    respiration_avg     REAL,
    spo2_avg            REAL,
    readiness_score     REAL,
    readiness_level     TEXT,
    recovery_time_min   REAL,
    garmin_acute_load   REAL,
    garmin_chronic_load REAL,
    garmin_acwr         REAL,
    training_status     TEXT,
    vo2max              REAL
);

CREATE TABLE IF NOT EXISTS athlete (
    key        TEXT PRIMARY KEY,
    value      TEXT,
    source     TEXT NOT NULL,                -- garmin | manual
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT,
    summary     TEXT
);

-- Carreras marcadas a mano (las marcadas como "Carrera" en Garmin se leen de activities).
CREATE TABLE IF NOT EXISTS races (
    date       TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Gimnasio registrado en Hevy: por su API (con la llave de Hevy Pro) o importado de su archivo.
CREATE TABLE IF NOT EXISTS hevy_workouts (
    workout_id  TEXT PRIMARY KEY,            -- id de Hevy; los del archivo: "archivo-" + huella
    title       TEXT,
    date        TEXT NOT NULL,               -- día local AAAA-MM-DD
    start_local TEXT NOT NULL,               -- AAAA-MM-DDTHH:MM:SS, hora local
    end_local   TEXT,
    start_utc   TEXT,                        -- solo los que llegan por la API
    source      TEXT NOT NULL,               -- api | archivo | pulsar
    updated_at  TEXT,
    synced_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hevy_start ON hevy_workouts(start_local);

CREATE TABLE IF NOT EXISTS hevy_sets (
    workout_id   TEXT NOT NULL REFERENCES hevy_workouts(workout_id) ON DELETE CASCADE,
    exercise_idx INTEGER NOT NULL,
    set_idx      INTEGER NOT NULL,
    exercise     TEXT NOT NULL,
    template_id  TEXT,
    set_type     TEXT NOT NULL,              -- normal | warmup | failure | dropset
    weight_kg    REAL,
    reps         REAL,
    distance_m   REAL,
    duration_s   REAL,
    rpe          REAL,
    PRIMARY KEY (workout_id, exercise_idx, set_idx)
) WITHOUT ROWID;

-- Los entrenamientos hechos en Pulsar, tal como se anotaron (registro.py). También van a hevy_workouts, para que cuenten igual.
CREATE TABLE IF NOT EXISTS pulsar_workouts (
    workout_id TEXT PRIMARY KEY,
    data       TEXT NOT NULL,                -- JSON: ejercicios, series y notas
    saved_at   TEXT NOT NULL,
    hevy_at    TEXT                          -- cuándo se mandó a Hevy
);

-- Ejercicios de Hevy: su grupo muscular (lo da la API; sin ella se deduce del nombre).
CREATE TABLE IF NOT EXISTS hevy_templates (
    template_id TEXT PRIMARY KEY,
    title       TEXT,
    kind        TEXT,
    muscle      TEXT,
    secondary   TEXT,                        -- JSON: lista de grupos secundarios
    equipment   TEXT,
    is_custom   INTEGER NOT NULL DEFAULT 0
);

-- La miniatura de cada ejercicio: la dirección que entrega la API de Hevy (la imagen no se copia).
CREATE TABLE IF NOT EXISTS hevy_images (
    template_id TEXT PRIMARY KEY,
    url         TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    """Abre (y si hace falta crea) la base de datos."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO meta(key, value) VALUES ('schema_version', ?) ON CONFLICT(key) DO NOTHING",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
    return conn


def table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]


def upsert(conn: sqlite3.Connection, table: str, row: Mapping[str, Any], key: str | tuple[str, ...]) -> None:
    """INSERT o UPDATE por clave primaria (sin borrar la fila, para no perder hijos)."""
    cols = list(row)
    keys = (key,) if isinstance(key, str) else key
    updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in keys)
    action = f"UPDATE SET {updates}" if updates else "NOTHING"
    conn.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT({', '.join(keys)}) DO {action}",
        [row[c] for c in cols],
    )


def update(conn: sqlite3.Connection, table: str, row: Mapping[str, Any], key: str) -> None:
    """UPDATE de las columnas de ``row`` en la fila existente con esa clave."""
    cols = [c for c in row if c != key]
    conn.execute(
        f"UPDATE {table} SET {', '.join(f'{c} = ?' for c in cols)} WHERE {key} = ?",
        [*(row[c] for c in cols), row[key]],
    )


# ----------------------------------------------------------------- meta


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    upsert(conn, "meta", {"key": key, "value": value}, "key")


# ----------------------------------------------------------- actividades


def activity_exists(conn: sqlite3.Connection, activity_id: int) -> bool:
    return conn.execute("SELECT 1 FROM activities WHERE activity_id = ?", (activity_id,)).fetchone() is not None


def first_activity_date(conn: sqlite3.Connection) -> str | None:
    return conn.execute("SELECT MIN(date) FROM activities").fetchone()[0]


def last_activity_date(conn: sqlite3.Connection) -> str | None:
    return conn.execute("SELECT MAX(date) FROM activities").fetchone()[0]


def activities_without_details(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute(
        """
        SELECT a.activity_id FROM activities a
        LEFT JOIN activity_details d ON d.activity_id = a.activity_id
        WHERE d.activity_id IS NULL AND a.is_manual = 0
        ORDER BY a.start_gmt DESC
        """
    )
    return [r[0] for r in rows]


def replace_samples(conn: sqlite3.Connection, activity_id: int, samples: Iterable[Mapping[str, Any]]) -> int:
    conn.execute("DELETE FROM activity_samples WHERE activity_id = ?", (activity_id,))
    cols = ("activity_id", "idx", "t_s", "ts_ms", "hr", "speed", "gap_speed", "power", "cadence", "altitude", "distance_m")
    data = [(activity_id, *(s.get(c) for c in cols[1:])) for s in samples]
    conn.executemany(
        f"INSERT INTO activity_samples ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
        data,
    )
    return len(data)


# ---------------------------------------------------------- crudo diario


def put_raw_daily(conn: sqlite3.Connection, kind: str, day: str, payload: Any) -> None:
    upsert(
        conn,
        "raw_daily",
        {"kind": kind, "date": day, "payload": json.dumps(payload, ensure_ascii=False), "fetched_at": now_iso()},
        ("kind", "date"),
    )


def put_raw_profile(conn: sqlite3.Connection, kind: str, payload: Any) -> None:
    upsert(
        conn,
        "raw_profile",
        {"kind": kind, "payload": json.dumps(payload, ensure_ascii=False), "fetched_at": now_iso()},
        "kind",
    )


# --------------------------------------------------------------- atleta


def set_athlete_param(conn: sqlite3.Connection, key: str, value: Any, source: str) -> None:
    """Guarda un parámetro del atleta; los valores 'manual' no los pisa Garmin."""
    current = conn.execute("SELECT source FROM athlete WHERE key = ?", (key,)).fetchone()
    if current and current["source"] == "manual" and source != "manual":
        return
    upsert(
        conn,
        "athlete",
        {"key": key, "value": None if value is None else str(value), "source": source, "updated_at": now_iso()},
        "key",
    )


def athlete_params(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM athlete ORDER BY key")}


# ------------------------------------------------------------- carreras


def add_race(conn: sqlite3.Connection, day: str, name: str) -> None:
    upsert(conn, "races", {"date": day, "name": name, "created_at": now_iso()}, "date")
    conn.commit()


def remove_race(conn: sqlite3.Connection, day: str) -> bool:
    removed = conn.execute("DELETE FROM races WHERE date = ?", (day,)).rowcount > 0
    conn.commit()
    return removed


def races(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """(fecha, nombre, origen) de las carreras: marcadas a mano o como "Carrera" en Garmin."""
    found = {r["date"]: (r["date"], r["name"], "manual") for r in conn.execute("SELECT date, name FROM races")}
    for r in conn.execute("SELECT date, name FROM activities WHERE event_type = 'race' AND date IS NOT NULL"):
        found.setdefault(r["date"], (r["date"], r["name"] or "Carrera", "garmin"))
    return sorted(found.values())


# ------------------------------------------------------------ registro


def start_sync_log(conn: sqlite3.Connection) -> int:
    cur = conn.execute("INSERT INTO sync_log (started_at, status) VALUES (?, 'en curso')", (now_iso(),))
    conn.commit()
    return int(cur.lastrowid)


def finish_sync_log(conn: sqlite3.Connection, log_id: int, status: str, summary: Mapping[str, Any]) -> None:
    conn.execute(
        "UPDATE sync_log SET finished_at = ?, status = ?, summary = ? WHERE id = ?",
        (now_iso(), status, json.dumps(summary, ensure_ascii=False), log_id),
    )
    conn.commit()
