# Escrito por Matías Hernán
"""El pronóstico de los próximos días donde corres, hora por hora. Con él, mejor_hora.py dice cuándo conviene salir.

Sale del mismo servicio que clima.py y con el mismo cuidado: se manda solo el lugar de tu última salida, redondeado a unos 10 km, y la altura
redondeada a 50 m. Lo pide quien actualiza tus datos, nunca el teléfono. Si apagas la temperatura en «Más», tampoco se pide esto.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import clima, db

KEY = "pronostico"
URL = "https://api.open-meteo.com/v1/forecast"
DAYS = 4  # hoy y tres más: si mañana la actualización se atrasa, el día siguiente ya está
FRESH_H = 2  # horas: antes no se vuelve a preguntar
STALE = 1  # días: uno más viejo ya no se usa
RECENT = 45  # días desde tu última salida al aire libre: después ya no se sabe dónde vas a correr


@dataclass(frozen=True)
class Forecast:
    asked: date  # el día en que se pidió
    hours: dict[str, tuple[float, float | None]] = field(default_factory=dict)  # «2026-01-05T07:00», en hora del lugar -> (temperatura, punto de rocío)
    rain: dict[str, float] = field(default_factory=dict)  # a esa hora, la probabilidad de lluvia (%)

    def air(self, start: datetime, seconds: float) -> clima.Weather | None:
        """El aire que habría si partes a esa hora y corres ese rato."""
        return clima.average(self.hours, start, seconds)

    def wet(self, start: datetime, seconds: float) -> float | None:
        """La probabilidad de lluvia más alta mientras corres."""
        at, seen = start.replace(minute=0, second=0, microsecond=0), []
        while at < start + timedelta(seconds=seconds):
            if (v := self.rain.get(at.strftime(clima.STAMP))) is not None:
                seen.append(v)
            at += timedelta(hours=1)
        return max(seen, default=None)


def _saved(conn: sqlite3.Connection) -> dict:
    try:
        d = json.loads(db.get_meta(conn, KEY) or "{}")
    except (ValueError, sqlite3.OperationalError):
        return {}
    return d if isinstance(d, dict) else {}


def load(conn: sqlite3.Connection, today: date) -> Forecast | None:
    """El último pronóstico guardado, si todavía sirve."""
    if not clima.on(conn) or not (d := _saved(conn)):
        return None
    try:
        asked = date.fromisoformat(d["dia"])
        found = Forecast(asked, {k: (float(t), None if w is None else float(w)) for k, (t, w, _r) in d["horas"].items()},
                         {k: float(r) for k, (_t, _w, r) in d["horas"].items() if r is not None})
    except (KeyError, TypeError, ValueError):
        return None
    return found if found.hours and abs((today - asked).days) <= STALE else None


def refresh(conn: sqlite3.Connection, today: date, *, now: datetime | None = None, post: clima.Post | None = None) -> bool:
    """Pide el pronóstico si el guardado ya tiene unas horas o si cambió el lugar. Devuelve si llegó uno nuevo."""
    now = now or datetime.now(timezone.utc)
    last = clima.last_place(conn, today - timedelta(days=RECENT)) if clima.on(conn) else None
    if last is None:
        return False
    old = _saved(conn)
    try:
        if old.get("lugar") == list(last.place) and old.get("dia") == today.isoformat() and timedelta(0) <= now - datetime.fromisoformat(old["pedido"]) < timedelta(hours=FRESH_H):
            return False
    except (KeyError, TypeError, ValueError):
        pass  # lo guardado no se entiende: se pide de nuevo
    body = {"latitude": [last.place[0]], "longitude": [last.place[1]], "hourly": ["temperature_2m", "dew_point_2m", "precipitation_probability"],
            "timezone": ["auto"], "forecast_days": DAYS}  # la hora del lugar
    if last.height is not None:
        body["elevation"] = [clima.rounded(last.height)]
    answer = (post or clima.urllib_post)(URL, json.dumps(body).encode())
    place = answer[0] if isinstance(answer, list) and len(answer) == 1 else answer
    hours = clima.by_hour(place)
    if not hours:
        raise ValueError("el pronóstico llegó vacío")
    rain = clima.column(place, "precipitation_probability")
    db.set_meta(conn, KEY, json.dumps({"pedido": now.isoformat(timespec="seconds"), "dia": today.isoformat(), "lugar": list(last.place),
                                       "horas": {k: [t, w, rain.get(k)] for k, (t, w) in hours.items()}}))
    conn.commit()
    return True
