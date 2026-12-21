# Escrito por Matías Hernán
"""Tu ciclo menstrual, si quieres anotarlo: solo en perfiles de mujer, y siempre opcional.

Anotas el día en que te llega la regla. Con eso Pulsar sabe en qué día y fase estás:

* El largo del ciclo es la mediana de tus últimos ciclos entre ``SHORTEST`` y ``LONGEST`` días; sin ellos, 28. La ovulación se calcula
  unos 14 días antes del próximo: es una estimación, no una medición.
* En la segunda mitad (fase lútea) es normal que suban el pulso en reposo, la temperatura de la piel y la respiración, y que baje la VFC
  (Goodale y cols., 2019; Alzueta y cols., 2022). Pulsar lo dice cuando esas señales se salen, en vez de tratarlo como algo raro.
* El rendimiento casi no cambia entre fases: en promedio baja muy poco al comienzo, y depende de cada mujer (McNulty y cols., 2020). Por eso
  no se cambia el entrenamiento: se recomienda guiarse por cómo te sientes.

Se guarda en la tabla ``meta`` del perfil, con la clave ``KEY``: la lista de días en que te llegó.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Any

from . import db

KEY = "ciclo_menstrual"
SHORTEST, LONGEST, USUAL = 21, 40, 28
PERIOD_DAYS = 5
LUTEAL = 14  # días de la ovulación a la próxima regla
BACK_DAYS = 60  # se puede anotar hasta dos meses atrás
LATE = 10  # días de atraso desde los que se pregunta, con suavidad
PHASES = {  # fase -> (nombre, lo que suele pasar, en palabras amables)
    "regla": ("Regla", "Si tienes dolor o poca energía, está bien ir más suave. Si te sientes bien, entrena normal."),
    "folicular": ("Fase folicular", "Muchas mujeres se sienten con más energía en estos días. Si te toca algo exigente, aprovéchalo según cómo te sientas."),
    "ovulacion": ("Mitad del ciclo", "Alrededor de la ovulación. Para entrenar, guíate por cómo te sientes."),
    "lutea": ("Fase lútea", "Es normal que tu pulso en reposo y tu temperatura suban un poco y que tu VFC baje: Pulsar lo tiene en cuenta. Si te sientes "
                            "más cansada, ve según cómo te sientas."),
}


def load(conn: sqlite3.Connection) -> tuple[str, ...]:
    try:
        saved = json.loads(db.get_meta(conn, KEY) or "[]")
    except ValueError:
        return ()
    return tuple(sorted({str(d) for d in saved if isinstance(d, str)})) if isinstance(saved, list) else ()


def act(conn: sqlite3.Connection, data: Any, today: date) -> str:
    """``{"inicio": día}`` anota que te llegó; ``{"borrar": día}`` lo quita."""
    if not isinstance(data, dict):
        raise ValueError("No se entendió. Vuelve a intentar.")
    starts = set(load(conn))
    if data.get("borrar"):
        starts.discard(str(data["borrar"]))
        said = "Borrado."
    else:
        try:
            day = date.fromisoformat(str(data.get("inicio") or ""))
        except ValueError:
            raise ValueError("Elige el día en que te llegó.") from None
        if not today - timedelta(days=BACK_DAYS) <= day <= today:
            raise ValueError("Elige un día de los últimos dos meses.")
        if any(abs((date.fromisoformat(d) - day).days) < PERIOD_DAYS and d != day.isoformat() for d in starts):
            raise ValueError("Ya anotaste una regla esos días.")
        starts.add(day.isoformat())
        said = "Anotado: día 1 de tu ciclo." if day == today else "Anotado."
    with conn:
        db.set_meta(conn, KEY, json.dumps(sorted(starts)))
    return said


@dataclass(frozen=True)
class Cycle:
    day: int  # 1 = el día en que te llegó
    length: int  # tu largo de siempre (o 28, si todavía no se sabe)
    phase: str  # regla | folicular | ovulacion | lutea
    next: date  # cuándo se espera la próxima
    known: bool  # el largo sale de tus propios ciclos
    late: bool  # ya pasó bastante de la fecha esperada

    @property
    def name(self) -> str:
        return PHASES[self.phase][0]

    @property
    def text(self) -> str:
        return PHASES[self.phase][1]


def length(starts: tuple[str, ...]) -> tuple[int, bool]:
    days = [date.fromisoformat(d) for d in starts]
    gaps = [(b - a).days for a, b in zip(days, days[1:]) if SHORTEST <= (b - a).days <= LONGEST][-6:]
    return (round(median(gaps)), True) if gaps else (USUAL, False)


def cycle(starts: tuple[str, ...], day: date) -> Cycle | None:
    """En qué día y fase estabas ese día; None si no hay una regla anotada antes."""
    before = [d for d in starts if d <= day.isoformat()]
    if not before:
        return None
    last = date.fromisoformat(before[-1])
    size, known = length(tuple(before))
    n = (day - last).days + 1
    if n > LONGEST + LATE:
        return None  # hace mucho que no anotas: mejor no suponer
    ovulation = size - LUTEAL
    phase = "regla" if n <= PERIOD_DAYS else "folicular" if n < ovulation - 1 else "ovulacion" if n <= ovulation + 1 else "lutea"
    return Cycle(n, size, phase, last + timedelta(days=size), known, n > size + LATE)


def phases(c: Cycle, today: date) -> list[tuple[str, date, date]]:
    """Las fases de este ciclo con sus fechas estimadas: (fase, primer día, último día)."""
    start, ovulation = today - timedelta(days=c.day - 1), c.length - LUTEAL
    edges = (("regla", 1, PERIOD_DAYS), ("folicular", PERIOD_DAYS + 1, ovulation - 2), ("ovulacion", ovulation - 1, ovulation + 1), ("lutea", ovulation + 2, c.length))
    return [(key, start + timedelta(days=first - 1), start + timedelta(days=last - 1)) for key, first, last in edges if last >= first]


def for_woman(gender: str | None) -> bool:
    return (gender or "").upper() == "FEMALE"
