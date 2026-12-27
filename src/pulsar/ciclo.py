# Escrito por Matías Hernán
"""Tu ciclo menstrual, si quieres anotarlo: solo en perfiles de mujer, y siempre opcional.

Anotas el día en que te llega la regla (y las anteriores, si las recuerdas) y, cuando quieras, cómo te sientes. Con eso Pulsar dice qué se acerca:

* El largo del ciclo es la mediana de tus últimos ciclos entre ``SHORTEST`` y ``LONGEST`` días; sin ellos, 28. La ovulación se calcula
  unos 14 días antes del próximo: es una estimación, no una medición.
* La próxima regla se dice como un rango, no como un día. Los ciclos de una misma persona cambian varios días (unos 3,8 en promedio a los 35 a 39
  años, la edad en que menos cambian: Li y cols., 2023). Con pocas fechas anotadas además no se sabe bien tu largo: por eso el rango parte ancho y se achica (``ahead``).
* En la segunda mitad (fase lútea) es normal que suban el pulso en reposo, la temperatura de la piel y la respiración, y que baje la VFC
  (Goodale y cols., 2019; Alzueta y cols., 2022). Pulsar lo dice cuando esas señales se salen, en vez de tratarlo como algo raro.
* El rendimiento casi no cambia entre fases: en promedio baja muy poco al comienzo, y depende de cada mujer (McNulty y cols., 2020). Por eso
  la fase no cambia tu entrenamiento. Lo cambia cómo te sientes, y solo si tú quieres (``ajustes.gentle``).

Se guarda en la tabla ``meta`` del perfil: con ``KEY``, la lista de días en que te llegó; con ``MORE_KEY``, lo demás.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import mean, median
from typing import Any

from . import db

KEY, MORE_KEY = "ciclo_menstrual", "ciclo_mas"
SHORTEST, LONGEST, USUAL = 21, 40, 28
PERIOD_DAYS = 5
LUTEAL = 14  # días de la ovulación a la próxima regla
BACK_DAYS = 400  # se puede anotar hasta poco más de un año atrás
APART = 14  # dos reglas anotadas no pueden estar más cerca que esto
LATE = 10  # días de atraso desde los que se pregunta, con suavidad
SURE = 8.0  # con más días de duda que estos, no se dice en qué parte del ciclo caería un día
SPREAD, DOUBT, PRIOR = 3.8, 3.0, 2  # cuánto cambian los ciclos de una persona, cuánto el largo de una a otra, y cuánto pesa lo primero contra tus propios ciclos
WINDOW = (2, 7)  # el rango que se muestra: entre estos días para cada lado
PHASES = {  # fase -> (nombre, lo que suele pasar, en palabras amables)
    "regla": ("Regla", "Si tienes dolor o poca energía, está bien ir más suave. Si te sientes bien, entrena normal."),
    "folicular": ("Fase folicular", "Entrena según tu plan y cómo te sientas."),
    "ovulacion": ("Mitad del ciclo", "Alrededor de la ovulación. Para entrenar, guíate por cómo te sientes."),
    "lutea": ("Fase lútea", "Es normal que tu pulso en reposo y tu temperatura suban un poco y que tu VFC baje: Pulsar lo tiene en cuenta."),
}
FEELINGS = {  # clave -> (nombre, cómo se dice cuando se repite, qué puede ayudar)
    "colico": ("Cólicos", "Suelen llegar los cólicos", "El calor en el vientre suele aliviar los cólicos, y entrenar seguido puede ayudar con los meses."),
    "cansancio": ("Cansancio", "Suele bajarte la energía", "Guíate por el pulso y no por el ritmo: hoy el mismo esfuerzo puede salir más lento."),
    "cabeza": ("Dolor de cabeza", "Suele dolerte la cabeza", "Toma agua y evita entrenar con calor. Si es muy fuerte o distinto a otros, consúltalo."),
    "hinchazon": ("Hinchazón", "Suele llegar la hinchazón", "Elige ropa suelta. Suele pasar sola en unos días."),
    "animo": ("Ánimo bajo", "Suele bajarte el ánimo", "Moverte suave suele ayudar al ánimo. Descansar también vale."),
    "sueno": ("Dormí mal", "Sueles dormir peor", "Si puedes, hoy baja la exigencia y acuéstate más temprano."),
}
LEVELS = {1: "Leve", 2: "Me molesta", 3: "Fuerte"}
PILLS = {"no": "No", "pastillas": "Pastillas", "otro": "Otro"}
FEEL_BACK, FEEL_KEEP = 14, 400  # se anota hasta dos semanas atrás; lo muy antiguo se olvida
BEFORE, AFTER = 7, 3  # los días alrededor de la regla en que se busca lo que se repite
CYCLES, TIMES = 3, 2  # se repite: al menos 2 de las últimas 3 veces
NIGHTS, PULSE_CYCLES, PULSE_BPM = 4, 3, 1.0


@dataclass(frozen=True)
class More:
    """Lo que acompaña a tus fechas. Nada de esto es obligatorio."""

    pills: str = ""  # PILLS; vacío: no lo dijiste
    feel: Mapping[str, tuple[tuple[str, ...], int]] = field(default_factory=dict)  # día -> (lo que marcaste, cuánto molesta: 0 si no lo dijiste)
    private: bool = False  # solo se ve en los teléfonos donde lo pediste
    notify: str = ""  # el teléfono que pidió el aviso del día antes (avisos.device_id)
    left: tuple[str, ...] = ()  # las sesiones que preferiste dejar como están

    @property
    def hormonal(self) -> bool:
        return self.pills in ("pastillas", "otro")


# ------------------------------------------------------------------ lo que anotas


def load(conn: sqlite3.Connection) -> tuple[str, ...]:
    try:
        saved = json.loads(db.get_meta(conn, KEY) or "[]")
    except ValueError:
        return ()
    return tuple(sorted({str(d) for d in saved if isinstance(d, str)})) if isinstance(saved, list) else ()


def more(conn: sqlite3.Connection) -> More:
    try:
        saved = json.loads(db.get_meta(conn, MORE_KEY) or "{}")
    except ValueError:
        return More()
    if not isinstance(saved, dict):
        return More()
    feel = {}
    for day, value in (saved.get("sentir") or {}).items() if isinstance(saved.get("sentir"), dict) else ():
        what = tuple(k for k in value.get("que") or () if k in FEELINGS) if isinstance(value, dict) else ()
        if what:
            feel[str(day)] = (what, value["cuanto"] if value.get("cuanto") in LEVELS else 0)
    return More(saved.get("anticonceptivo") if saved.get("anticonceptivo") in PILLS else "", feel, bool(saved.get("privado")), str(saved.get("avisar") or ""),
                tuple(str(x) for x in saved.get("dejadas") or ()))


def _store(conn: sqlite3.Connection, m: More) -> None:
    data = {"anticonceptivo": m.pills, "sentir": {d: {"que": list(what), "cuanto": much} for d, (what, much) in sorted(m.feel.items())}, "privado": m.private,
            "avisar": m.notify, "dejadas": list(m.left)}
    with conn:
        db.set_meta(conn, MORE_KEY, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def _day(value: Any, wrong: str) -> date:
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        raise ValueError(wrong) from None


def _add(starts: set[str], day: date, today: date) -> None:
    if not today - timedelta(days=BACK_DAYS) <= day <= today:
        raise ValueError("Elige un día del último año.")
    near = next((d for d in sorted(starts) if d != day.isoformat() and abs((date.fromisoformat(d) - day).days) < APART), None)
    if near:
        raise ValueError(f"El {day.day}/{day.month} queda muy cerca de otra que ya anotaste ({int(near[8:])}/{int(near[5:7])}).")
    starts.add(day.isoformat())


def act(conn: sqlite3.Connection, data: Any, today: date) -> str:
    """``inicio``: día en que te llegó (con ``en_vez``, la que reemplaza). ``fechas``: varias, de antes. ``borrar``: quita una. ``sentir``, ``anticonceptivo``, ``privado``, ``avisar`` y
    ``dejar``: lo demás. ValueError, con un mensaje para mostrar, si no se puede; entonces no se guarda nada."""
    if not isinstance(data, Mapping):
        raise ValueError("No se entendió. Vuelve a intentar.")
    starts, m, said = set(load(conn)), more(conn), ""
    if data.get("borrar"):
        starts.discard(str(data["borrar"]))
        said = "Borrado."
    elif "inicio" in data:
        day = _day(data["inicio"], "Elige el día en que te llegó.")
        starts.discard(str(data.get("en_vez") or ""))  # la última estaba mal: esta va en su lugar
        _add(starts, day, today)
        said = "Anotado: día 1 de tu ciclo." if day == today else "Anotado."
    elif data.get("fechas") and isinstance(data["fechas"], list):
        before = len(starts)
        for value in data["fechas"][:24]:
            _add(starts, _day(value, "Una de las fechas no se entendió."), today)
        new = len(starts) - before
        said = "Ya estaban anotadas." if not new else f"{new} {'fecha anotada' if new == 1 else 'fechas anotadas'}."
    if said:
        with conn:
            db.set_meta(conn, KEY, json.dumps(sorted(starts)))
    fresh, extra = _more_from(m, data, today)
    if fresh != m:
        _store(conn, fresh)
    if not (said or extra):
        raise ValueError("Elige el día en que te llegó.")
    return said or extra


def _more_from(m: More, data: Mapping[str, Any], today: date) -> tuple[More, str]:
    """Lo demás que puede venir en el mismo pedido, y qué decir."""
    now, said = {"pills": m.pills, "feel": dict(m.feel), "private": m.private, "notify": m.notify, "left": m.left}, ""
    if data.get("anticonceptivo") in PILLS:
        now["pills"], said = data["anticonceptivo"], "Guardado."
    if isinstance(data.get("sentir"), Mapping):
        value = data["sentir"]
        day = _day(value.get("fecha"), "No se entendió el día.")
        if not today - timedelta(days=FEEL_BACK) <= day <= today:
            raise ValueError("Solo se puede anotar desde hace dos semanas hasta hoy.")
        what = tuple(k for k in FEELINGS if k in (value.get("que") or ())) if isinstance(value.get("que"), list) else ()
        if what:
            now["feel"][day.isoformat()] = (what, value["cuanto"] if value.get("cuanto") in LEVELS else 0)
        else:
            now["feel"].pop(day.isoformat(), None)
        cut = (today - timedelta(days=FEEL_KEEP)).isoformat()
        now["feel"], said = {d: v for d, v in now["feel"].items() if d >= cut}, "Anotado." if what else "Borrado."
    if "privado" in data:
        now["private"] = data["privado"] is True
        said = "Listo: tu ciclo se ve solo en este teléfono." if now["private"] else "Listo: tu ciclo se ve en todos los teléfonos con este perfil."
    if "avisar" in data:
        now["notify"] = str(data["avisar"] or "")[:16]
        said = "Listo: te aviso el día antes en este teléfono." if now["notify"] else "Listo: sin aviso."
    if data.get("dejar"):
        now["left"], said = tuple(dict.fromkeys([*m.left, str(data["dejar"])]))[-20:], "Listo: queda como está."
    return More(**now), said


# ------------------------------------------------------------------ en qué día vas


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


def gaps(starts: tuple[str, ...]) -> list[int]:
    """El largo de tus últimos ciclos. Un salto muy largo es una regla sin anotar, no un ciclo."""
    days = [date.fromisoformat(d) for d in starts]
    return [(b - a).days for a, b in zip(days, days[1:]) if SHORTEST <= (b - a).days <= LONGEST][-6:]


def length(starts: tuple[str, ...]) -> tuple[int, bool]:
    found = gaps(starts)
    return (round(median(found)), True) if found else (USUAL, False)


def cycle(starts: tuple[str, ...], day: date) -> Cycle | None:
    """En qué día y fase estabas ese día; None si no hay una regla anotada antes."""
    before = tuple(d for d in starts if d <= day.isoformat())
    if not before:
        return None
    last = date.fromisoformat(before[-1])
    size, known = length(before)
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


# ------------------------------------------------------------------ lo que viene


@dataclass(frozen=True)
class Next:
    """Una regla que viene: el día más probable y cuánto se puede correr."""

    day: date
    sd: float  # en días

    @property
    def reach(self) -> int:
        return round(min(max(self.sd, WINDOW[0]), WINDOW[1]))

    def window(self, today: date) -> tuple[date, date]:
        """El rango que se muestra: dentro caen unas 2 de cada 3 veces."""
        return max(self.day - timedelta(days=self.reach), today), max(self.day + timedelta(days=self.reach), today)


def ahead(starts: tuple[str, ...], today: date, n: int = 1) -> Next | None:
    """Tu regla número ``n`` desde hoy. Mientras más lejos y con menos ciclos anotados, menos se sabe."""
    c = cycle(starts, today)
    if c is None:
        return None
    found = gaps(tuple(d for d in starts if d <= today.isoformat()))
    k = len(found)
    middle = mean(found) if found else 0.0
    own = (PRIOR * SPREAD**2 + sum((x - middle) ** 2 for x in found)) / (PRIOR + max(k - 1, 0))  # con pocos ciclos tuyos manda lo habitual
    doubt = 1 / (1 / DOUBT**2 + k / own)  # lo que no se sabe de tu largo se suma en cada ciclo
    return Next(max(c.next, today) + timedelta(days=(n - 1) * c.length), (n * own + n * n * doubt) ** 0.5)


def day_of(starts: tuple[str, ...], today: date, day: date) -> int | None:
    """Qué día del ciclo sería, si todo va como siempre."""
    c = cycle(starts, today)
    if c is None or day < today:
        return None
    due = max(c.next, today)
    return (day - due).days % c.length + 1 if day >= due else c.day + (day - today).days


def overdue(starts: tuple[str, ...], today: date) -> bool:
    """Ya pasó todo el rango en que se esperaba: hasta que llegue, lo que sigue no se puede calcular."""
    c, x = cycle(starts, today), ahead(starts, today)
    return c is not None and x is not None and today > c.next + timedelta(days=x.reach)


# ------------------------------------------------------------------ lo tuyo


@dataclass(frozen=True)
class Again:
    """Algo que se te repite cerca de la regla."""

    key: str
    first: int  # días contra el día en que te llega (−4: cuatro días antes)
    last: int
    times: int
    of: int

    @property
    def text(self) -> str:
        return FEELINGS[self.key][1]


def repeats(starts: tuple[str, ...], feel: Mapping[str, tuple[tuple[str, ...], int]]) -> list[Again]:
    """Lo que se repite. Solo cuentan las reglas cerca de las cuales anotaste algo: un día sin anotar no dice nada."""
    around = []
    for start in (date.fromisoformat(d) for d in starts):
        near = {k: feel[d][0] for k in range(-BEFORE, AFTER + 1) if (d := (start + timedelta(days=k)).isoformat()) in feel}
        if near:
            around.append(near)
    around = around[-CYCLES:]
    out = []
    for key in FEELINGS:
        days = [[k for k, what in near.items() if key in what] for near in around]
        days = [x for x in days if x]
        if len(days) >= TIMES:
            out.append(Again(key, round(median(min(x) for x in days)), round(median(max(x) for x in days)), len(days), len(around)))
    return sorted(out, key=lambda x: (-x.times, x.first))


def pulse(starts: tuple[str, ...], wellness: Mapping[str, Any]) -> tuple[float, int] | None:
    """(cuántos latidos sube tu pulso en reposo antes de la regla, en cuántos ciclos se vio). 0,0 si no se ve un cambio claro; None si faltan ciclos.
    Compara la última semana de cada ciclo con sus días 2 al 8: lo más alto y lo más bajo (Jasinski y cols., 2024)."""
    def level(first: date, last: date) -> float | None:
        found = [w.resting_hr for k in range((last - first).days + 1) if (w := wellness.get((first + timedelta(days=k)).isoformat())) is not None and w.resting_hr]
        return mean(found) if len(found) >= NIGHTS else None

    ups = []
    days = [date.fromisoformat(d) for d in starts]
    for a, b in zip(days, days[1:]):
        if SHORTEST <= (b - a).days <= LONGEST:
            low, high = level(a + timedelta(days=1), a + timedelta(days=7)), level(b - timedelta(days=7), b - timedelta(days=1))
            if low is not None and high is not None:
                ups.append(high - low)
    if len(ups) < PULSE_CYCLES:
        return None
    clear = mean(ups) >= PULSE_BPM and sum(x > 0 for x in ups) >= len(ups) * 2 / 3
    return (mean(ups) if clear else 0.0), len(ups)
