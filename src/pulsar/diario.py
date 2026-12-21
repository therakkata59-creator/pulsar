# Escrito por Matías Hernán
"""Tu diario de hábitos: lo que hiciste ayer, si quieres anotarlo, y qué de eso te afecta de verdad.

Es opcional del todo: no hay avisos ni rachas, y un día sin anotar no cuenta para nada. Por eso existe «Nada de esto»: así se distingue un
día en que no hiciste nada de la lista de uno en que no anotaste. Solo se comparan días anotados.

Lo que se mira es la mañana siguiente: tu VFC de esa noche, tu pulso en reposo y la nota de tu sueño, en los días con el hábito contra los
días anotados sin él. Hace falta al menos ``MIN_WITH`` noches con el hábito y ``MIN_WITHOUT`` sin él; con menos, se dice que todavía faltan.
Es una comparación de tus propias noches, no un experimento: puede coincidir con otra cosa (por ejemplo, el alcohol suele ir con acostarse
tarde). El alcohol, por ejemplo, bajó la recuperación de las primeras horas de sueño en 4.098 personas (Pietilä y cols., 2018).

Se guarda en la tabla ``meta`` del perfil, con la clave ``KEY``: fecha -> lo que marcaste.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean
from typing import Any

from . import db
from .formats import fmt

KEY = "diario_habitos"
HABITS = (  # clave, nombre, ícono
    ("alcohol", "Alcohol", "🍷"),
    ("cena", "Cena tarde", "🍽️"),
    ("cafe", "Café de tarde", "☕"),
    ("estres", "Mucho estrés", "😮‍💨"),
    ("pantallas", "Pantallas en la cama", "📱"),
    ("viaje", "Viaje", "✈️"),
)
NONE = "nada"  # «Nada de esto»: un día anotado sin ninguno
NAMES = {k: name for k, name, _ in HABITS}
BACK_DAYS = 14  # se puede anotar hasta dos semanas atrás
LOOK_DAYS = 180  # lo que se compara
MIN_WITH, MIN_WITHOUT = 3, 5
HRV_PCT, RHR_BPM, SLEEP_POINTS = 5.0, 2.0, 5.0  # desde aquí una diferencia se menciona


def load(conn: sqlite3.Connection) -> dict[str, tuple[str, ...]]:
    try:
        saved = json.loads(db.get_meta(conn, KEY) or "{}")
    except ValueError:
        return {}
    known = {*NAMES, NONE}
    return {d: tuple(m for m in marks if m in known) for d, marks in saved.items() if isinstance(marks, list)} if isinstance(saved, dict) else {}


def save(conn: sqlite3.Connection, day: Any, marks: Any, today: date) -> str:
    """Guarda lo de ese día. Sin marcas, el día queda sin anotar (no es lo mismo que «Nada de esto»)."""
    try:
        when = date.fromisoformat(str(day))
    except ValueError:
        raise ValueError("No se entendió el día.") from None
    if not today - timedelta(days=BACK_DAYS) <= when <= today:
        raise ValueError("Solo se puede anotar desde hace dos semanas hasta hoy.")
    picked = [m for m in marks if m in NAMES or m == NONE] if isinstance(marks, list) else []
    if NONE in picked:
        picked = [NONE]
    saved = load(conn)
    if picked:
        saved[when.isoformat()] = tuple(dict.fromkeys(picked))
    else:
        saved.pop(when.isoformat(), None)
    cut = (today - timedelta(days=LOOK_DAYS * 2)).isoformat()  # lo muy antiguo ya no se usa
    with conn:
        db.set_meta(conn, KEY, json.dumps({d: list(m) for d, m in sorted(saved.items()) if d >= cut}, ensure_ascii=False))
    return "Anotado." if picked else "Borrado."


@dataclass(frozen=True)
class Effect:
    key: str
    nights: int  # con el hábito
    others: int  # anotadas sin él
    hrv_pct: float | None  # tu VFC de esa noche, en % contra las otras
    rhr: float | None  # pulso en reposo a la mañana siguiente, en lpm
    sleep: float | None  # nota del sueño, en puntos

    @property
    def clear(self) -> bool:
        return any(x is not None and abs(x) >= limit for x, limit in ((self.hrv_pct, HRV_PCT), (self.rhr, RHR_BPM), (self.sleep, SLEEP_POINTS)))

    @property
    def bad(self) -> bool:
        """¿Va hacia el lado malo? (VFC más baja, pulso más alto o peor sueño)"""
        return ((self.hrv_pct or 0) <= -HRV_PCT) or ((self.rhr or 0) >= RHR_BPM) or ((self.sleep or 0) <= -SLEEP_POINTS)

    def text(self) -> str:
        if not self.clear:
            return f"En {self.nights} noches no se ve una diferencia clara en ti."
        parts = []
        if self.hrv_pct is not None and abs(self.hrv_pct) >= HRV_PCT:
            parts.append(f"tu VFC fue un {fmt(abs(self.hrv_pct), 0)}% más {'baja' if self.hrv_pct < 0 else 'alta'}")
        if self.rhr is not None and abs(self.rhr) >= RHR_BPM:
            parts.append(f"tu pulso en reposo {fmt(abs(self.rhr), 0)} lpm más {'alto' if self.rhr > 0 else 'bajo'}")
        if self.sleep is not None and abs(self.sleep) >= SLEEP_POINTS:
            parts.append(f"tu sueño {fmt(abs(self.sleep), 0)} puntos {'peor' if self.sleep < 0 else 'mejor'}")
        said = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " y " + parts[-1]
        return f"Las {self.nights} noches después: {said}."


def _morning(wellness: Mapping[str, Any], day: str) -> Any:
    return wellness.get((date.fromisoformat(day) + timedelta(days=1)).isoformat())


def effects(journal: Mapping[str, Iterable[str]], wellness: Mapping[str, Any], today: date) -> list[Effect]:
    """Qué cambia en ti la mañana siguiente a cada hábito. Los que dicen algo claro van primero."""
    since = (today - timedelta(days=LOOK_DAYS)).isoformat()
    days = {d: set(m) for d, m in journal.items() if since <= d < today.isoformat()}
    out = []
    for key in NAMES:
        with_, without = [d for d, m in days.items() if key in m], [d for d, m in days.items() if key not in m]
        if len(with_) < MIN_WITH or len(without) < MIN_WITHOUT:
            continue

        def avg(found: list[str], field: str) -> float | None:
            values = [v for d in found if (w := _morning(wellness, d)) is not None and (v := getattr(w, field, None)) is not None]
            return mean(values) if len(values) >= min(MIN_WITH, len(found)) and values else None

        hrv = [avg(x, "hrv") for x in (with_, without)]
        rhr = [avg(x, "resting_hr") for x in (with_, without)]
        sleep = [avg(x, "sleep_score") for x in (with_, without)]
        out.append(Effect(key, len(with_), len(without),
                          (hrv[0] / hrv[1] - 1) * 100 if None not in hrv and hrv[1] else None,
                          rhr[0] - rhr[1] if None not in rhr else None,
                          sleep[0] - sleep[1] if None not in sleep else None))
    return sorted(out, key=lambda e: (not e.clear, -abs(e.hrv_pct or 0)))


def act(conn: sqlite3.Connection, data: Any, today: date) -> str:
    """Lo que manda la página: ``{"habitos": {"fecha", "marcas"}}`` (y lo que se sume después). ValueError con un mensaje para mostrar."""
    if not isinstance(data, Mapping):
        raise ValueError("No se entendió. Vuelve a intentar.")
    if isinstance(data.get("habitos"), Mapping):
        found = data["habitos"]
        return save(conn, found.get("fecha"), found.get("marcas"), today)
    if isinstance(data.get("ciclo"), Mapping):
        from . import ciclo  # el ciclo menstrual viaja por el mismo camino

        return ciclo.act(conn, dict(data["ciclo"]), today)
    raise ValueError("No se entendió. Vuelve a intentar.")


def waiting(journal: Mapping[str, Iterable[str]], today: date) -> int:
    """Cuántos días anotados hay en el período que se compara."""
    since = (today - timedelta(days=LOOK_DAYS)).isoformat()
    return sum(1 for d in journal if d >= since)
