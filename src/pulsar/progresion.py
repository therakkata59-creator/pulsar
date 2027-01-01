# Escrito por Matías Hernán
"""Tu próxima sesión en el gimnasio: peso, repeticiones y series de cada ejercicio de una rutina.

Cada rutina (el nombre del entrenamiento en Hevy) se sigue por separado: en otro gimnasio las máquinas pesan
distinto, así que un mismo ejercicio tiene su propia historia en cada rutina. De cada ejercicio se mira todo lo
que has hecho en esa rutina, no solo la última vez:

* tu rango de repeticiones: el que muestran tus subidas de peso (cuántas hacías justo antes de subir y cuántas
  justo después) o, si todavía no has subido, las que sueles hacer;
* tus saltos de peso en esa máquina, barra o mancuernas;
* tu 1RM estimado de cada sesión con el RPE que anotas, ``peso × (1 + (repeticiones + en reserva) / 30)``
  (Epley, con las repeticiones en reserva de la escala RPE de Helms y cols., 2016), su tendencia, tus
  estancamientos y tu mejor serie;
* las semanas sin hacerlo y lo que hiciste del mismo ejercicio en tus otras rutinas (otros gimnasios);
* las series duras por semana de cada músculo (cuántas lleva hoy cada ejercicio lo decide dosis.py) y cómo amaneciste hoy
  según tu reloj.

La regla de base es la doble progresión, la misma de Hevy: con el mismo peso sumas repeticiones hasta llegar al
tope de tu rango en todas las series; entonces subes el peso (de 2 a 10%, ACSM 2009) y vuelves a la parte baja. La meta
es una sola y va igual en la página y en Hevy: ese tope en todas las series. Si en alguna quedaste lejos la última vez,
esa serie muestra un rango («9–12»): al menos una más que esa vez, con la meta a la vista.
Las series terminan a 1–2 repeticiones del fallo (RPE 8–9): acercarse al fallo hace crecer más (Robinson y
cols., 2024), pero llegar a él no suma más que quedarse a 1–2 (Refalo y cols., 2024). Por eso la última serie puede llegar al
fallo solo en los ejercicios de una articulación (Helms y cols., 2015), y si en uno grande la última vez llegaste, hoy basta
con repetir esas repeticiones sin llegar.

Nada de esto se explica en la tarjeta: ahí van el peso, las series, las repeticiones, el esfuerzo y el descanso. El porqué
está en «Cómo se calcula».
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cached_property
from statistics import mean, median
from typing import Any

from . import dosis, gym, partes
from .formats import fmt, join_words
from .memoria import once

TARGET_RIR = 2.0  # repeticiones en reserva con las que se calculan los pesos: RPE 8
MAX_RISE = 0.10  # lo más que se sube de una vez (ACSM 2009: de 2 a 10%; la guía de 2026 ya no fija un porcentaje)
NEW_RANGE_RISE = 0.20  # lo más que se sube al pasar a menos repeticiones: con series largas, el 1RM estimado se pasa de optimista
MAX_DROP = 0.15  # lo más que se baja de una vez
BIG_STEP = 0.12  # un salto de peso mayor a esto (mancuernas livianas) conviene ganarlo con repeticiones
HOLD_MAX = 90  # segundos por serie en los ejercicios por tiempo: de ahí en adelante, algo más difícil, como al pasar de 20 repeticiones (criterio propio)
EXTRA_REPS = 4  # repeticiones sobre tu rango que se suman antes de dar un salto grande (Plotkin y cols., 2022)
RETRY_REPS = 2  # y antes de volver a un peso que hace poco no te resultó (ACSM 2009: subir cuando haces 1 o 2 más de lo pedido)
MADE = "pulsar "  # así parten las rutinas que arma Pulsar (programa.PREFIX)
BREAK_DAYS = 21  # sin hacer el ejercicio en ninguna rutina ni entrenar de seguido ese músculo: se retoma más liviano
KEPT_SETS = 3  # series directas por semana con que un músculo no pierde la fuerza: con 3, todas el mismo día, se mantuvo 32 semanas (Bickel y cols., 2011)
SETTLED = date(2027, 1, 2)  # desde cuándo rige; lo que se pidió antes se juzga con la regla de ese día
STALL = 3  # sesiones sin mejorar tu 1RM estimado para hablar de estancamiento
STALL_GAIN = 1.01  # mejorar menos de un 1% no cuenta
DROP_ALERT = 0.95  # un 5% bajo lo que venías haciendo: puede que vengas bajando
LIGHTER = 0.95  # con un peso así de menor que el de la última vez que se midió, y sin llegar cerca del fallo, la sesión fue liviana: no mide tu fuerza
LIGHT_RPE = 9.0  # desde este esfuerzo una serie sí mide, aunque sea con menos peso
LIKE_REPS = 6  # series que difieren en más repeticiones no se comparan: con las muy largas el 1RM estimado se pasa de optimista
RETURN_DAYS = 42  # hasta cuánto después se vuelve al peso de antes de bajar
NOISE = 3.5  # %: lo que cambia tu 1RM estimado de una sesión a otra aunque tengas la misma fuerza. Medido en 1.472 pares de sesiones de verdad; en pruebas de
# 1RM, la variación típica es de 4,2% (Grgic y cols., 2020). ``NOISE_DAY``: la parte que es del día y toca a todos los ejercicios
NOISE_DAY = 2.0
NOISE_SEEN = 6  # cuántas sesiones pesa ese número, hasta que las tuyas digan otro
SURE_UP, SURE_DOWN = 1.0, 2.0  # cuántas veces su error tiene que cambiar algo para decir que sube, o que baja. Decir que bajas sin que sea así sale más caro
MAX_ERROR, MAX_ERROR_LIFT = 4.0, 6.0  # % en 6 semanas: con más error todavía no se sabe cómo va un músculo, o un ejercicio
WINDOW = timedelta(days=84)  # 12 semanas para la tendencia y el estancamiento
ELSEWHERE_DAYS = 10  # desde esta pausa en una rutina cuenta lo que hiciste del ejercicio en las otras
ELSEWHERE_UP, ELSEWHERE_DOWN = 2.5, 5.0  # % que tiene que cambiar en tus otras rutinas para mover el peso, y siempre más que su error
ROUTINE_DAYS = 180  # rutinas hechas en los últimos 6 meses
MAX_ROUTINES = 16
MAX_SETS = 5
NEAR = 0.25  # dos saltos se parecen si difieren en menos de esto
FAR = 3  # subir más de estos saltos de una vez no dice cuánto salta la máquina
EXTRA = 2.3  # el peso extra de 5 lb que muchas máquinas suman a su disco: 43 pasa a 45,3
SMALLEST = 0.03  # en una máquina, un salto más chico que esto no es un disco: son dos formas de anotar lo mismo, o un peso extra
PLATE = 4.5  # pero 10 libras o más siempre es un disco, aunque muevas 200 kg
POUNDS = tuple(lb * 0.45359237 for lb in (10, 15, 20))  # discos en libras que la máquina muestra en kilos: 36, 41, 45, 50, 54
TIDY = 0.35  # a cuántos kilos de un peso que ya hiciste se usa ese
VOLUME_HIGH = 20.0  # series duras por semana y músculo (Hevy; Pelland y cols., 2026); la meta, en gym.target
GROWTH_REPS = 6  # en los de una articulación, con menos repeticiones contar series dice peor cuánto se crece (Baz-Valle y cols., 2021); el corte es una regla propia
REPS_CAP = 30  # con más repeticiones ya no se estima bien el 1RM (y para crecer no hace falta)
STEP = {"barbell": 2.5, "smith": 2.5, "dumbbell": 2.0, "kettlebell": 4.0, "machine": 5.0, "cable": 5.0,
        "plate": 5.0, "assisted": 5.0}
DEFAULT_STEP = 2.5

# El equipo de un ejercicio por su nombre (Hevy lo pone entre paréntesis: «Bench Press (Barbell)»).
EQUIPMENT_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("smith", ("smith", "multipower")),
    ("cable", ("cable", "polea", "crossover")),
    ("barbell", ("barbell", "barra", "ez bar", "trap bar", "landmine")),
    ("dumbbell", ("dumbbell", "mancuerna")),
    ("kettlebell", ("kettlebell", "pesa rusa")),
    ("machine", ("machine", "maquina", "pec deck", "leg press", "prensa", "hack squat", "leg extension",
                 "extension de pierna", "extensiones de pierna", "leg curl", "curl femoral", "selector")),
    ("plate", ("plate", "disco")),
    ("band", ("band", "banda", "elastic")),
)
_EQUIPMENT_RULES = tuple((kind, re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")"))
                         for kind, words in EQUIPMENT_WORDS)
HEVY_EQUIPMENT = {"barbell": "barbell", "dumbbell": "dumbbell", "kettlebell": "kettlebell", "machine": "machine",
                  "plate": "plate", "resistance_band": "band", "none": "none", "suspension": "none"}
ASSISTED = re.compile(r"\b(?:assist|asistid)")

TAGS = {  # acción -> (etiqueta, sentido)
    "sube": ("▲ Sube", "up"), "repite": ("= Mismo peso", "same"), "aguanta": ("= Hoy no subas", "same"),
    "baja": ("▼ Baja", "down"), "retoma": ("↺ Retoma", "down"), "menos_ayuda": ("▲ Menos ayuda", "up"),
    "mas_ayuda": ("▼ Más ayuda", "down"), "reps": ("▲ Suma repeticiones", "up"), "tiempo": ("▲ +5 s", "up"),
    "descarga": ("Descarga", "same"),
    "cuida": ("▼ Más liviano", "care"), "pausa": ("En pausa", "care"),  # por una molestia (molestia.py)
    "lento": ("Lento", "care"), "quieto": ("Sin mover", "care"), "salto": ("Saltos", "care"),  # el plan de tendón (tendon.py)
    "cadera": ("Se suma", "care"),  # si duele alrededor o por fuera de la rodilla (rodilla.py)
    "fuerza": ("Fuerza", "force"),  # el del foco (fuerza.py)
    "nuevo": ("★ Nuevo", "up"),  # solo en las rutinas que sugiere Pulsar (programa.py)
}


# ------------------------------------------------------------------ cuentas

Same = Mapping[str, Mapping[str, Sequence[str]]]  # ejercicio -> {"gyms", "same"} (iguales.py)


def routine_key(title: str) -> str:
    """La rutina de un entrenamiento: su nombre, sin tildes ni mayúsculas («Pecho · Smart» = «pecho smart»)."""
    return gym.plain(title) or "sin nombre"


def equipment(name: str, from_hevy: str | None = None) -> str:
    """barbell, dumbbell, machine, cable, smith, kettlebell, plate, band, none u other."""
    plain = gym.plain(name)
    for kind, rule in _EQUIPMENT_RULES:
        if rule.search(plain):
            return kind
    return HEVY_EQUIPMENT.get(from_hevy or "", "other")


def rir(s: gym.GymSet, usual_rpe: float) -> float:
    """Repeticiones que te quedaban: 10 − RPE; 0 al fallo o en un drop set; sin RPE, las de tu RPE habitual."""
    if s.set_type in ("failure", "dropset"):
        return 0.0
    return max(10.0 - (s.rpe if s.rpe is not None else usual_rpe), 0.0)


def estimate(weight: float, reps: float, reserve: float = 0.0) -> float | None:
    """1RM estimado: peso × (1 + (repeticiones + en reserva) / 30). None con más de 30 repeticiones posibles."""
    total = reps + reserve
    if weight <= 0 or reps < 1 or total > REPS_CAP:
        return None
    return weight if total <= 1 else weight * (1 + total / 30)


def weight_for(e1rm: float, reps: float, reserve: float = TARGET_RIR) -> float:
    """El peso con el que harías esas repeticiones dejando ``reserve`` en reserva."""
    total = reps + reserve
    return e1rm if total <= 1 else e1rm / (1 + total / 30)


def reps_at(e1rm: float, weight: float, reserve: float = TARGET_RIR) -> float:
    """Las repeticiones que harías con ese peso dejando ``reserve`` en reserva."""
    return max(30 * (e1rm / weight - 1) - reserve, 0.0) if weight > 0 else 0.0


class Grid(float):
    """Un salto de peso que dijiste tú (pesos.py). ``weights``: los pesos que hay, si no van parejos."""

    weights: tuple[float, ...] = ()
    top: bool = False  # el último de la lista es lo máximo de la máquina
    since: str = ""  # cuándo lo dijiste (AAAA-MM-DD): lo que anotas desde ahí lo corrige
    shared: bool = False  # es la de todas las mancuernas o todas las poleas del gimnasio, no una propia
    sure: tuple[float, ...] = ()  # de un lado: los discos que dijiste o has usado, los que seguirían y los pesos intermedios
    more: tuple[float, ...] = ()
    extras: tuple[float, ...] = ()

    @classmethod
    def of(cls, weights: Iterable[float]) -> Grid:
        found = tuple(sorted(round(w, 2) for w in weights))
        made = cls(min(b - a for a, b in zip(found, found[1:])))
        made.weights = found
        return made


class Learned(float):
    """Un salto aprendido de lo que has hecho. ``seen``: los pesos que has usado ahí, tal como los anotaste."""

    seen: tuple[float, ...] = ()

    @classmethod
    def of(cls, step: float, seen: Iterable[float]) -> Learned:
        made = cls(step)
        made.seen = tuple(sorted(set(seen)))
        return made


class Fitted(float):
    """Un salto ajustado con los pesos que de verdad anotaste en esa máquina. ``rungs``: los pesos que hay, los que has hecho y, entre medio y
    más allá, los que faltan según el salto. ``links``: (desde ese peso, 1 si subiste o -1 si bajaste) -> al que pasaste la última vez."""

    rungs: tuple[float, ...] = ()
    links: Mapping[tuple[float, int], float] = {}
    fine: bool = False  # dijiste los pesos intermedios: se sube de a uno de esos
    sure: tuple[float, ...] = ()  # lo mismo que en Grid
    more: tuple[float, ...] = ()
    extras: tuple[float, ...] = ()


def _loaded(seen: Sequence[float], extras: Sequence[float] | None) -> dict[float, float]:
    """{peso con un intermedio puesto: su disco}, de un lado. 45,3 es el disco de 43 más 2,3. ``extras``: los que dijiste; None, se busca el de 2,3."""
    found: dict[float, float] = {}
    if not any(abs(w - round(w)) < 0.01 for w in seen):
        return found
    for w in seen:
        for e in (EXTRA,) if extras is None else extras:
            base = round(w - e, 2)
            if w <= 10 or abs(w - round(w)) < 0.01 or w in found:
                continue
            if abs(base - round(base)) < 0.01:
                found[w] = float(round(base))
            elif extras and (near := next((x for x in seen if x != w and abs(x - base) <= 0.15), None)):
                found[w] = near
    return found


def _apart(weights: Iterable[float], kept: Iterable[float]) -> list[float]:
    """``kept`` y, de ``weights``, los que no son casi iguales a uno de esos."""
    out = list(dict.fromkeys(round(w, 2) for w in kept))
    for w in weights:
        if all(abs(w - x) > TIDY for x in out):
            out.append(round(w, 2))
    return sorted(out)


def listed(own: Grid, later: Iterable[float], *, sides: int = 1, extras: Sequence[float] | None = None) -> Grid:
    """Tu lista de discos, con los pesos intermedios sobre cualquiera, lo que hayas anotado después y, si no dijiste que ahí termina, lo que seguiría."""
    mine = _apart((w / sides for w in later), (w / sides for w in own.weights))
    loaded = _loaded(mine, extras)
    plates = _apart(loaded.values(), (w for w in mine if w not in loaded))
    plus = tuple(extras) if extras is not None else (EXTRA,) if loaded else ()
    more: list[float] = []
    if not own.top and len(plates) > 1:
        gaps = sorted(b - a for a, b in list(zip(plates, plates[1:]))[-3:])
        gap = gaps[(len(gaps) - 1) // 2]
        more = [_tidy(round(plates[-1] + k * gap, 2), plates[-1], gap) for k in range(1, 5)]
    made = Grid.of(w * sides for w in _apart((round(w + e, 2) for w in [*plates, *more] for e in plus), [*mine, *plates, *more]))
    made.top, made.since, made.sure, made.more, made.extras = own.top, own.since, tuple(plates), tuple(more), plus
    return made


def _moves(sessions: Sequence[Session], since: str, assisted: bool) -> list[tuple[float, float]]:
    """(peso de antes, el que pusiste) cada vez que lo cambiaste."""
    found = []
    for before, after in zip(sessions, sessions[1:]):
        w0, w1 = main_weight(before.sets, assisted=assisted), main_weight(after.sets, assisted=assisted)
        if w0 and w1 and after.day.isoformat() >= since and abs(w1 - w0) > TIDY:
            found.append((round(w0, 2), round(w1, 2)))
    return found


def _pounds(whole: Sequence[float], step: float) -> float | None:
    """El disco en libras que explica unos saltos disparejos (6 y 7 kilos son 15 lb), si calza con todos los pesos que has hecho."""
    if len(whole) < 4 or all(abs((w - whole[0]) / step - round((w - whole[0]) / step)) * step <= TIDY for w in whole):
        return None
    fits = [p for p in POUNDS if abs(p - step) <= 1 and all(abs(w - round(w / p) * p) <= 0.8 for w in whole)]
    return min(fits, key=lambda p: abs(p - step), default=None)


def fit(step: float, sessions: Sequence[Session], *, sides: int = 1, assisted: bool = False, since: str = "", said: bool = False,
        machine: Sequence[Session] = (), extras: Sequence[float] | None = None) -> Fitted:
    """El salto, corregido con lo que has anotado. ``machine``: lo hecho ahí también en otras rutinas (``History.machine``).

    * Un peso que ya hiciste existe: se usa ese y no el que daría la cuenta.
    * Si de 84 pasaste a 90, la próxima vez que toque subir desde 84 el que sigue es 90. Si pasó dos veces y nunca has hecho uno entre medio, ahí no
      hay más pesos. Una sola vez no lo prueba: pudiste querer subir más.
    * Si dijiste el salto (``said``) y las últimas veces subiste otra cosa, parecida entre sí, cambia el salto entero.
    * Un peso intermedio (los que dijiste, ``extras``, o el mismo poquito sobre dos discos distintos) se puede poner sobre cualquiera."""
    moves = [(a, b) for a, b in _moves(sessions, since, assisted) if abs(b - a) <= FAR * step + TIDY]
    rises = [(a, b) for a, b in moves if (a > b) == assisted]
    if said and len(rises) >= 2:
        recent = sorted(abs(b - a) for a, b in rises[-3:])
        middle = recent[(len(recent) - 1) // 2]
        if recent[-1] - recent[0] <= NEAR * recent[-1] and abs(middle - step) > max(NEAR * step, TIDY):
            step = middle
    seen: list[float] = []  # un lado
    for w in dict.fromkeys(round(s.weight_kg or 0.0, 2) / sides for x in reversed(machine or sessions) for s in straight(x.sets)):
        if all(abs(w - other) > TIDY for other in seen):  # 70 y 70,3 son el mismo disco: vale como lo anotaste la última vez
            seen.append(w)
    under_ = _loaded(seen, extras)
    seen += [w for w in dict.fromkeys(under_.values()) if all(abs(w - x) > TIDY for x in seen)]  # si hiciste 45,3, el disco de 43 existe
    seen.sort()
    one = step / sides
    if under_:  # los discos por un lado y el peso extra por otro
        discs = [w for w in seen if w not in under_]
        plate = min((b - a for a, b in zip(discs, discs[1:]) if b - a > EXTRA * 1.5), default=one)
        if not said:
            one, step = plate, plate * sides
        elif one <= EXTRA * 1.5 < plate:  # dijiste el peso extra: se sube de a ese, entre los discos que hay
            one, step = plate, EXTRA * sides
    pairs = [(a, round(b - a, 2)) for a, b in zip(seen, seen[1:]) if 0.5 <= b - a < one * 0.5]
    if extras is not None:
        plus, tops = tuple(extras), set(under_)
    else:
        extra = EXTRA if under_ and one > EXTRA * 1.5 else next((e for _, e in pairs if len({a for a, x in pairs if abs(x - e) <= 0.15}) >= 2), None)
        plus, tops = (extra,) if extra else (), {a + e for a, e in pairs if extra and abs(e - extra) <= 0.15}  # discos con el peso extra puesto
        tops |= set(under_) if extra else set()
    plates = [w for w in seen if w not in tops] or [one]
    pound = _pounds([w for w in plates if abs(w - round(w)) < 0.01], one)

    def between(low: float, high: float) -> list[float]:
        if pound:
            made = [float(round(k * pound)) for k in range(1, int(high / pound) + 2)]
        else:
            made = [_tidy(round(low + k * one, 2), low, one) for k in range(1, min(int((high - low) / one) + 2, 400))]
        return [w for w in made if low + one * 0.5 < w < high - one * 0.5]

    skipped = [(min(a, b) / sides, max(a, b) / sides) for a, b in rises]
    rungs = [_tidy(round(plates[0] - k * one, 2), plates[0], one) for k in range(1, 400) if plates[0] - k * one >= one * 0.5]
    for a, b in zip(plates, plates[1:]):
        jumped = sum(abs(a - x) <= TIDY and abs(b - y) <= TIDY for x, y in skipped) >= 2
        rungs += [] if jumped else between(a, b)
    rungs += between(plates[-1], plates[-1] * 2 + one * 6) + plates
    more = sorted(set(rungs) - set(plates))
    rungs += [round(w + e, 2) for w in rungs for e in plus]
    found = sorted({round(w, 2) for w in rungs if all(abs(w - x) > TIDY for x in seen)} | {round(w, 2) for w in seen})
    made = Fitted(step)
    made.rungs = tuple(round(w * sides, 2) for w in found)
    made.fine, made.sure, made.more, made.extras = bool(extras), tuple(plates), tuple(more), plus
    made.links = {(a, 1 if b > a else -1): b for a, b in moves if not any(min(a, b) + TIDY < w * sides < max(a, b) - TIDY for w in seen)}  # el que hiciste entre medio existe
    return made


def _rung(weight: float, step: Fitted, way: int) -> float:
    """El peso de al lado: el que está a cerca de un salto o, si ahí no hay, el que sigue."""
    beyond = [w for w in step.rungs if (w - weight) * way > step * 0.5]
    near = [w for w in beyond if (w - weight) * way < step * 1.5]
    found = min(near or beyond, key=lambda w: abs(abs(w - weight) - step), default=weight)
    said = next((b for (a, w), b in step.links.items() if w == way and abs(a - weight) <= TIDY), None)
    if said is not None:
        return said
    if step.fine:
        return min((w for w in step.rungs if (w - weight) * way > 0.5), key=lambda w: abs(w - weight), default=weight)
    if way > 0 and weight and (found - weight) / weight > BIG_STEP:  # con un peso extra el salto grande se parte en dos
        return max((w for w in step.rungs if weight + 0.5 <= w < found), default=found)
    return found


def _tidy(weight: float, anchor: float, step: float) -> float:
    """Un peso que se pueda poner. En las máquinas en libras el salto aprendido sale con decimales (2,27 kg) y al sumarlo varias veces
    da pesos que no hay: se usa uno que ya hayas hecho o, si no, el medio kilo más cercano."""
    if abs(weight - anchor) < 0.01:
        return weight
    near = min((w for w in getattr(step, "seen", ()) if abs(w - weight) <= TIDY), key=lambda w: abs(w - weight), default=None)
    if near is not None:
        return near
    even = any(abs(step / part - round(step / part)) < 0.01 for part in (0.5, 1.25))
    return weight if even else round(weight * 2) / 2


def _same(step: float) -> float:
    """Cuánto puede separarse lo que anotaste de un peso de tu lista y seguir siendo ese mismo: 29,4 y 29,6 son la misma pesa."""
    return max(min(TIDY, step / 4), 0.01)


def above(weight: float, step: float) -> float:
    """El peso que sigue. El mismo, si ya es el más alto que hay."""
    if isinstance(step, Fitted):
        return _rung(weight, step, 1)
    if weights := getattr(step, "weights", ()):
        return next((w for w in weights if w > weight + _same(step)), weight)
    return _tidy(round(weight + step, 2), weight, step)


def under(weight: float, step: float) -> float:
    """El peso anterior. El mismo, si ya es el más bajo que hay."""
    if isinstance(step, Fitted):
        return _rung(weight, step, -1)
    if weights := getattr(step, "weights", ()):
        return next((w for w in reversed(weights) if w < weight - _same(step)), weight)
    return _tidy(round(weight - step, 2), weight, step) if weight - step > 0 else weight


def snap(target: float, anchor: float, step: float, mode: str = "nearest") -> float:
    """Lleva un peso a los que de verdad existen: ``anchor`` ± saltos de ``step``, o los de tu lista."""
    weights = tuple(sorted({*step.rungs, anchor})) if isinstance(step, Fitted) else getattr(step, "weights", ())
    if weights:
        if mode == "down":
            return max((w for w in weights if w <= target + 1e-9), default=weights[0])
        if mode == "up":
            return min((w for w in weights if w >= target - 1e-9), default=weights[-1])
        return min(weights, key=lambda w: (abs(w - target), w))
    k = (target - anchor) / step
    k = math.floor(k + 1e-9) if mode == "down" else math.ceil(k - 1e-9) if mode == "up" else round(k)
    return _tidy(round(anchor + k * step, 2), anchor, step)


def straight(sets: Iterable[gym.GymSet]) -> list[gym.GymSet]:
    """Series con peso y repeticiones, sin drop sets."""
    return [s for s in sets if s.set_type != "dropset" and s.weight_kg and s.weight_kg > 0 and s.reps]


def main_weight(sets: Iterable[gym.GymSet], *, assisted: bool = False) -> float | None:
    """El peso de trabajo: el de la mayoría de las series o, si cambian todas (una pirámide), el más pesado."""
    work = straight(sets)
    if not work:
        return None
    counts = Counter(round(s.weight_kg or 0.0, 2) for s in work)
    common = [w for w, n in counts.items() if n >= math.ceil(len(work) / 2)] or list(counts)
    return min(common) if assisted else max(common)


def at_weight(sets: Iterable[gym.GymSet], weight: float | None) -> list[gym.GymSet]:
    return [s for s in straight(sets) if weight is not None and abs((s.weight_kg or 0.0) - weight) < 0.01]


def session_best(sets: Iterable[gym.GymSet], usual_rpe: float) -> float | None:
    values = [e for s in straight(sets) if (e := estimate(s.weight_kg or 0.0, s.reps or 0.0, rir(s, usual_rpe)))]
    return max(values) if values else None


def session_level(x: Session, usual_rpe: float) -> float | None:
    """Lo mismo, para comparar sesiones entre sí: si de noche rindes menos, se descuenta (rendir.py)."""
    best = session_best(x.sets, usual_rpe)
    return best * (1 + x.handicap) if best else None


def is_light(now: Session, before: Session, usual_rpe: float) -> bool:
    """¿Bastante menos peso que ``before`` y sin acercarse al fallo? Así es una baja para recuperar: paraste porque llegaste a la meta y no porque no pudieras
    más, así que no dice que perdiste fuerza. Si aun así rendiste lo mismo o más, no fue liviana."""
    w0, w1 = main_weight(before.sets), main_weight(now.sets)
    if (session_level(now, usual_rpe) or 0.0) >= (session_level(before, usual_rpe) or math.inf):
        return False
    return bool(w0 and w1 and w1 <= w0 * LIGHTER) and not any(s.set_type == "failure" or (s.rpe or 0) >= LIGHT_RPE for s in straight(now.sets))


def lights(sessions: Sequence[Session], usual_rpe: float) -> list[bool]:
    """Cuáles fueron livianas, contra la última que sí midió tu fuerza. Siguen siéndolo hasta que vuelves a tu peso, te acercas al fallo, rindes como antes o
    llevas tanto tiempo ahí que ese ya es tu peso."""
    found: list[bool] = []
    before: Session | None = None
    for x in sessions:
        found.append(before is not None and (x.day - before.day).days <= RETURN_DAYS and is_light(x, before, usual_rpe))
        before = before if found[-1] else x
    return found


def lowered(sessions: Sequence[Session]) -> date:
    """La última vez que bajaste de peso. Desde ahí se cuenta de nuevo si vienes bajando: la caída de antes ya tuvo su respuesta y, si al volver sigues igual de
    abajo, ese es tu nivel de ahora. Sin esto se pediría bajar otra vez a quien recién hizo caso."""
    weights = [(x.day, w) for x in sessions if (w := main_weight(x.sets))]
    return max((d for (_, w0), (d, w1) in zip(weights, weights[1:]) if w1 < w0 * 0.99), default=date.min)


def rises(sessions: Sequence[Session], *, assisted: bool = False) -> list[tuple[Session, Session]]:
    """(antes, después) de cada vez que subiste de peso de verdad. Volver a tu peso después de una sesión liviana o de una pausa no es subir."""
    found, light = [], lights(sessions, gym.DEFAULT_RPE) if not assisted else [False] * len(sessions)
    for i, (before, after) in enumerate(zip(sessions, sessions[1:])):
        w0, w1 = main_weight(before.sets, assisted=assisted), main_weight(after.sets, assisted=assisted)
        if w0 is None or w1 is None or abs(w1 - w0) < 0.01 or (w1 < w0) != assisted or light[i]:
            continue
        if i and (before.day - sessions[i - 1].day).days >= BREAK_DAYS:
            continue
        found.append((before, after))
    return found


def marks(sessions: Sequence[Session], usual_rpe: float, since: date = date.min) -> list[tuple[date, float]]:
    """Tu fuerza en cada sesión que se puede comparar con las de ahora: sin las livianas ni las de muchas más, o muchas menos, repeticiones."""
    found = []
    for x, light in zip(sessions, lights(sessions, usual_rpe)):
        level = session_level(x, usual_rpe) if x.day >= since and not light else None
        if level:
            top = max(straight(x.sets), key=lambda s: estimate(s.weight_kg or 0.0, s.reps or 0.0, rir(s, usual_rpe)) or 0.0)
            found.append((x.day, level, top.reps or 0.0))
    if not found:
        return []
    now = median(r for _, _, r in found[-STALL:])
    return [(d, v) for d, v, r in found if abs(r - now) <= LIKE_REPS]


# ------------------------------------------------------------------ historial


@dataclass(frozen=True)
class Session:
    """Un ejercicio en un entrenamiento: sus series efectivas (sin calentamiento), en orden."""

    day: date
    routine: str
    sets: tuple[gym.GymSet, ...]
    order: int = 0  # su lugar entre todos tus entrenamientos
    handicap: float = 0.0  # lo que se le suma por la hora (GymWorkout.handicap)


@dataclass
class History:
    titles: dict[str, str] = field(default_factory=dict)  # rutina -> su nombre más reciente
    names: dict[str, str] = field(default_factory=dict)  # ejercicio -> su nombre más reciente
    workouts: dict[str, list[gym.GymWorkout]] = field(default_factory=lambda: defaultdict(list))
    exercises: dict[str, dict[str, list[Session]]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(list)))  # ejercicio -> rutina -> sesiones
    order: dict[str, list[list[str]]] = field(default_factory=lambda: defaultdict(list))  # rutina -> ejercicios
    gyms: dict[str, str] = field(default_factory=dict)  # rutina -> su gimnasio, si el nombre lo dice
    same: Same = field(default_factory=dict)  # lo que respondiste en «¿Es el mismo en tus gimnasios?»
    eased: dict[str, date] = field(default_factory=dict)  # ejercicio -> la última vez que lo hiciste más liviano por cuidarte
    real: Sequence[gym.GymWorkout] = ()  # lo de ``workouts`` y también las semanas de descarga: no miden tu fuerza, pero ahí no paraste
    out: Collection[date] = ()  # los lunes de esas semanas

    @cached_property
    def _direct(self) -> tuple[dict[str, date], dict[str, list[tuple[date, int]]]]:
        """(ejercicio -> la última vez que lo hiciste con tu peso; músculo, o su parte -> los días que lo entrenaste directo y cuántas series, en orden)."""
        last: dict[str, date] = {}
        found: dict[str, Counter[date]] = defaultdict(Counter)
        for w in self.real:
            day = date.fromisoformat(w.date)
            for (name, muscle), n in Counter((s.exercise, s.muscle) for s in w.sets if s.working and not s.cared).items():
                key = gym.plain(name) or name
                last[key] = max(last.get(key, day), day)
                for area in partes.areas(name, muscle):
                    found[area][day] += n
        return last, {area: sorted(days.items()) for area, days in found.items()}

    def last(self, exercise: str) -> date:
        """La última vez que lo hiciste con tu peso, en cualquier rutina y también en una semana de descarga."""
        return self._direct[0].get(exercise) or max(x.day for per in self.exercises[exercise].values() for x in per)

    def kept(self, exercise: str, muscle: str, since: date, today: date) -> bool:
        """¿Seguiste entrenando lo mismo desde ese día? Sin parar 3 semanas y con ``KEPT_SETS`` series por semana o más, sin contar las de descarga. Ahí dejar un
        ejercicio no es haber parado: la fuerza baja al dejar de entrenar (Bosquet y cols., 2013), no al cambiar de máquina."""
        rest = sum(max((min(monday + timedelta(days=7), today) - max(monday, since)).days, 0) for monday in self.out)

        def steady(days: Sequence[tuple[date, int]]) -> bool:
            done = [since, *(d for d, _ in days), today]
            sets = sum(n for d, n in days if d - timedelta(days=d.weekday()) not in self.out)
            return sets * 7 >= KEPT_SETS * ((today - since).days - rest) and max((b - a).days for a, b in zip(done, done[1:])) < BREAK_DAYS
        return any(steady([(d, n) for d, n in self._direct[1].get(area, ()) if since <= d < today]) for area in partes.areas(self.names[exercise], muscle))

    def shared(self, exercise: str, routine: str) -> list[str]:
        """Las rutinas que comparten historial en este ejercicio: las de los gimnasios donde dijiste que es igual. Si no has dicho nada, solo esa; y si es una
        de las que arma Pulsar, también las otras que armó para ese gimnasio: es la misma máquina con la misma meta, así que va una sola cuenta."""
        group, here = set((self.same.get(exercise) or {}).get("same", ())), gym.plain(self.gyms.get(routine, ""))
        if here in group:
            return [r for r in self.exercises[exercise] if gym.plain(self.gyms.get(r, "")) in group]
        if routine.startswith(MADE):
            return [r for r in self.exercises[exercise] if r.startswith(MADE) and gym.plain(self.gyms.get(r, "")) == here] or [routine]
        return [routine]

    def sessions(self, exercise: str, routine: str) -> list[Session]:
        """Las sesiones comparables con las de esa rutina, en orden."""
        return sorted((x for r in self.shared(exercise, routine) for x in self.exercises[exercise][r]), key=lambda x: x.order)

    def machine(self, exercise: str, routine: str) -> list[Session]:
        """Todo lo hecho en esa misma máquina: también en las otras rutinas de ese gimnasio. Dice qué pesos hay, no cómo te va."""
        here, own = gym.plain(self.gyms.get(routine, "")), set(self.shared(exercise, routine))
        return sorted((x for r, found in self.exercises[exercise].items() if r in own or (here and gym.plain(self.gyms.get(r, "")) == here) for x in found),
                      key=lambda x: x.order)

    def place(self, exercise: str, routine: str) -> str:
        """Dónde se hace: el gimnasio, los gimnasios donde es igual o, si el nombre no dice ninguno, la rutina."""
        labels = sorted({self.gyms[r] for r in self.shared(exercise, routine) if r in self.gyms})
        return join_words(labels) if labels else "tu plan" if routine.startswith(MADE) else self.titles.get(routine, routine)

    def by_gym(self, exercise: str) -> dict[str, list[Session]]:
        """Las sesiones de un ejercicio en cada gimnasio, en orden (juntos, los que marcaste iguales). Una rutina que no dice su gimnasio va por su lado: no se
        sabe si esa máquina es la misma."""
        found: dict[str, list[Session]] = defaultdict(list)
        for routine, sessions in self.exercises[exercise].items():
            found[self.place(exercise, routine) if routine in self.gyms or routine.startswith(MADE) else routine] += sessions
        return {key: sorted(sessions, key=lambda x: x.order) for key, sessions in found.items()}


def history(workouts: Iterable[gym.GymWorkout], same: Same | None = None) -> History:
    h = History(same=same or {})
    light: dict[tuple[str, str], list[Session]] = defaultdict(list)  # las que hiciste cuidando una zona: solo valen si no hay otras
    for order, w in enumerate(sorted(workouts, key=lambda w: w.start)):
        routine = routine_key(w.title)
        h.titles[routine] = " ".join(w.title.split()) or "Sin nombre"
        h.workouts[routine].append(w)
        grouped: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            if s.working:  # sin calentamiento ni cardio
                key = gym.plain(s.exercise) or s.exercise
                h.names[key] = s.exercise
                grouped.setdefault(key, []).append(s)
        day = date.fromisoformat(w.date)
        for key, sets in grouped.items():
            session = Session(day, routine, tuple(sets), order, w.handicap)
            (light[key, routine] if any(s.cared for s in sets) else h.exercises[key][routine]).append(session)
        h.order[routine].append(list(grouped))
    known = gym.places(h.titles.values())
    h.gyms = {routine: known[title] for routine, title in h.titles.items() if title in known}
    h.real = [w for per in h.workouts.values() for w in per]
    h.eased = {key: max(x.day for (k, _), done in light.items() if k == key for x in done) for key, _ in light}
    bare = [(key, routine) for key, routine in light if not any(h.exercises[key].get(r) for r in h.shared(key, routine))]
    for key, routine in bare:
        h.exercises[key][routine] = light[key, routine]
    return h


def _main_reps(session: Session, kind: str) -> list[int]:
    if kind in ("peso", "asistido"):
        weight = main_weight(session.sets, assisted=kind == "asistido")
        return [int(s.reps or 0) for s in at_weight(session.sets, weight)]
    return [int(s.reps) for s in session.sets if s.reps and s.set_type != "dropset"]


def _around(reps: Sequence[int]) -> tuple[int, int]:
    """El rango alrededor de las repeticiones que haces: ± 2, o ± 3 si son muchas."""
    center = median(reps)
    width = 4 if center <= 12 else 6
    low = max(round(center - width / 2), 1)
    return low, min(low + width, REPS_CAP)


def _climbed(low: int, high: int, reps: Sequence[int]) -> tuple[int, int]:
    """El rango que sigue después de llegar al tope en todas las series: 2 repeticiones más arriba."""
    top = min(max(high, min(reps)) + 2, REPS_CAP)
    return min(low + top - high, REPS_CAP), top


def _bare_range(sessions: Sequence[Session]) -> tuple[int, int]:
    """Sin peso no hay kilos que subir, así que sube el rango: se queda donde está hasta que llegas al tope en todas las series. Parte de nuevo, desde lo que
    haces ahora, después de una pausa larga o si llevas varias sesiones enteras por debajo."""
    low = high = 0
    before: date | None = None
    under: list[int] = []
    count = 0
    for x in sessions:
        reps = _main_reps(x, "reps")
        if not reps:
            continue
        if before is None or (x.day - before).days >= BREAK_DAYS:
            (low, high), under, count = _around(reps), [], 0
        else:
            if min(reps) >= high:
                low, high = _climbed(low, high, reps)
            under, count = ([*under, *reps], count + 1) if max(reps) < low else ([], 0)
            if count >= STALL:
                (low, high), under, count = _around(under), [], 0
        before = x.day
    return (low, high) if high else (8, 12)


def rep_range(sessions: Sequence[Session], kind: str = "peso") -> tuple[int, int, bool]:
    """Tu rango de repeticiones: (mínimo, máximo, aprendido de tus subidas de peso).

    Cada vez que subiste de peso, las repeticiones que hacías justo antes marcan el tope de tu rango y las que
    hiciste justo después, la parte baja. Con dos subidas o más se usa eso; si no, las que sueles hacer ± 2. La subida
    que recién hiciste, y la que tuviste que deshacer, no bajan esa parte: que un peso te quede grande no cambia tu rango.
    """
    if kind == "reps":
        return (*_bare_range(sessions), False)
    lows: list[float] = []
    highs: list[float] = []
    if kind in ("peso", "asistido"):
        assisted = kind == "asistido"
        weights = {x.order: main_weight(x.sets, assisted=assisted) for x in sessions}
        for before, after in rises(sessions, assisted=assisted):
            r0, r1, now = _main_reps(before, kind), _main_reps(after, kind), weights[after.order] or 0.0
            if r0 and r1:
                highs.append(median(r0))
                then = next((v for x in sessions if x.order > after.order and (v := weights[x.order]) and abs(v - now) >= 0.01), now)
                if after is not sessions[-1] and (then <= now if assisted else then >= now):
                    lows.append(median(r1))
    if len(highs) >= 2 and lows:
        low, high = round(median(lows)), min(round(median(highs)), REPS_CAP)
        if high - low < 2:
            low = max(high - 2, 1)
        if 2 <= high - low <= 10:
            return low, high, True
    reps = [r for x in sessions[-6:] for r in _main_reps(x, kind)]
    return (*_around(reps), False) if reps else (8, 12, False)


def missed(reps: Sequence[float], enough: float) -> bool:
    """Quedarse corto: más de la mitad de las series por debajo de lo que tocaba."""
    return sum(1 for r in reps if r < enough) * 2 > len(reps)


def landing(e1rm: float, weight: float, low: int) -> int:
    """Al subir a ese peso harás menos repeticiones: desde cuántas está bien. La base de tu rango o, si el salto no da para tanto, una menos de las que se
    anuncian; nunca menos de 6."""
    return min(low, max(round(reps_at(e1rm, weight)) - 1, GROWTH_REPS))


def least(sessions: Sequence[Session], i: int, low: int, usual_rpe: float) -> int:
    """Desde cuántas repeticiones se da por bueno el peso de la sesión ``i``: la base de tu rango, salvo que con ese peso vengas de subir. Ahí llegar a lo que se te
    anunció no es quedarse corto, y tampoco motivo para volver atrás."""
    now = main_weight(sessions[i].sets) or 0.0
    before = next((x for x in reversed(sessions[:i]) if abs((main_weight(x.sets) or 0.0) - now) >= 0.01), None)
    if before is None or not 0 < (was := main_weight(before.sets) or 0.0) < now or missed(_main_reps(before, "peso"), low):
        return low
    return landing(session_best(at_weight(before.sets, was), usual_rpe) or was * 2, now, low)  # con más de 30 repeticiones no se estima: es al menos el doble


def chase(w: float, nxt: float, low: int, high: int, fell_short: bool = False) -> int:
    """Con cuántas repeticiones se sube. Casi siempre, al tope de tu rango. Unas más si el salto es grande y a ese tope todavía no te alcanza, o si hace poco el
    peso que sigue te quedó grande (``fell_short``); y si el salto es enorme, las que falten para hacer 7 con él."""
    big = nxt > w > 0 and (nxt - w) / w > BIG_STEP
    full = estimate(w, high, TARGET_RIR) if big else None
    if not (fell_short or full and reps_at(full, nxt) < low - 1):
        return high
    if not big:
        return high + RETRY_REPS
    return max(high + EXTRA_REPS, min(math.ceil(reps_at(nxt * (1 + (min(low, GROWTH_REPS + 1) + TARGET_RIR) / 30), w) - 0.01), REPS_CAP - 2))


def far_above(reps: Sequence[int], roof: int) -> bool:
    """Bastante más que las repeticiones con que tocaba subir: ya se te dijo, y prefieres quedarte ahí."""
    return median(reps) > roof + 2


def strayed(last: Sequence[Sequence[int]], low: int, enough: Sequence[int]) -> bool:
    """Varias seguidas lejos de esa meta, por debajo: ni lo que se te anunció al subir (``enough``, de cada una), ni cerca de ella. Si vas sumando repeticiones
    todavía vas camino a ella: no se mueve."""
    rising = any(missed(b, e) and sum(b[:min(len(a), len(b))]) > sum(a[:min(len(a), len(b))]) for a, b, e in zip(last, last[1:], enough[1:]))
    return not rising and all(missed(r, max(e, low - EXTRA_REPS)) for r, e in zip(last, enough))


def settled(sessions: Sequence[Session], kind: str, usual_rpe: float = 10 - TARGET_RIR,
            up: Callable[[float], float] | None = None) -> tuple[tuple[int, int, bool], tuple[int, int, bool]]:
    """(tu meta con el peso de ahora, la que tendrá el que sigue). La de ahora sale de lo que habías hecho al empezar con ese peso (sin peso, hasta la vez anterior):
    así no se mueve mientras la persigues, ni se te juzga con otra que la que se te pidió. Bajar el peso no la baja: es para volver a llegar a ella. Si llevas
    varias seguidas lejos, la tuya ahora es la de esas, y se queda. ``up``: el peso que sigue a uno, porque lo que se te pide antes de un salto grande no es una costumbre."""
    if kind == "reps":
        return rep_range(sessions[:-1] or sessions, kind), rep_range(sessions, kind)
    weights = [main_weight(x.sets, assisted=kind == "asistido") if kind in ("peso", "asistido") else None for x in sessions]
    done = [_main_reps(x, kind) for x in sessions]
    start = first = 0  # desde cuál cuenta tu historial, y la primera con ese peso
    now = rep_range(sessions[:1], kind)
    for k, w in enumerate(weights):
        if k and w is not None and abs((was := weights[k - 1] or 0.0) - w) >= 0.01:
            first = k
            if not was or (w < was) == (kind == "asistido"):  # más peso, o menos ayuda
                now = rep_range(sessions[start:k + 1], kind)
            continue
        last = [r for r in done[k - STALL + 1:k + 1] if r] if k - first >= STALL - 1 else []
        if not last:
            continue
        low, high = now[:2]
        if all(far_above(r, high) for r in last):
            out = kind != "peso" or up is None or not w or all(far_above(r, chase(w, up(w), low, high)) for r in last)
        else:
            out = all(missed(r, low) for r in last) and strayed(last, low, [least(sessions, first, low, usual_rpe) if kind == "peso" else low] * len(last))
        if out:
            start = k - STALL + 1
            now = rep_range(sessions[start:k + 1], kind)
    return now, rep_range(sessions[start:], kind)


def steps(sessions: Sequence[Session], equip: str, *, assisted: bool = False, sides: int = 1) -> tuple[float, float]:
    """(el salto más chico que usas en ese ejercicio, el que sueles dar al subir). ``sides``: 2 si se anotan los dos lados juntos."""
    weights = sorted({round((s.weight_kg or 0.0) * 4) / 4 for x in sessions for s in straight(x.sets)})
    least = 0.5
    if equip in ("machine", "cable") and not assisted and sessions:
        least = max(least, min(SMALLEST * (main_weight(sessions[-1].sets) or 0.0), PLATE))
    diffs = [round(b - a, 2) for a, b in zip(weights, weights[1:]) if b - a >= least]
    default = STEP["assisted"] if assisted else STEP.get(equip, DEFAULT_STEP) * sides
    if len(weights) >= 3 and diffs:
        counts = Counter(diffs)
        grid = min(counts, key=lambda d: (-counts[d], d))
    elif diffs and diffs[0] < default:
        grid = diffs[0]
    else:
        grid = default
    jumps = [abs((main_weight(after.sets, assisted=assisted) or 0.0) - (main_weight(before.sets, assisted=assisted) or 0.0))
             for before, after in rises(sessions, assisted=assisted)]
    usual = median(jumps) if len(jumps) >= 2 else grid
    seen = {s.weight_kg or 0.0 for x in sessions for s in straight(x.sets)}
    return Learned.of(grid, seen), Learned.of(max(usual, grid), seen)


def real(own: Grid | None, hist: Sequence[Session], equip: str, *, sides: int = 1, assisted: bool = False,
         machine: Sequence[Session] = (), extras: Sequence[float] | None = None, since: str = "") -> tuple[float, float]:
    """(los pesos que hay en esa máquina, lo que sueles subir): lo que dijiste (``own``), corregido con lo que has anotado. ``extras``: los pesos
    intermedios que dijiste, de un lado, y ``since``, cuándo."""
    if own and own.weights:
        later = {round(s.weight_kg or 0.0, 2) for x in machine or hist if x.day.isoformat() >= own.since for s in straight(x.sets)}
        full = listed(own, later, sides=sides, extras=extras)
        return full, full
    if own:
        fitted = fit(own, hist, sides=sides, assisted=assisted, since=own.since, said=True, machine=machine, extras=extras)
        return fitted, fitted
    if equip not in ("machine", "cable") or assisted:
        return steps(hist, equip, assisted=assisted, sides=sides)
    now = main_weight(hist[-1].sets) or 0.0  # qué pesos hay lo dice todo lo hecho en esa máquina, cerca del de ahora (con la mitad o el doble pudo ser otra)
    near = [x for x in machine if now / 2 < (main_weight(x.sets) or 0.0) < now * 2]
    grid, jump = steps(near or hist, equip, sides=sides)[0], steps(hist, equip, sides=sides)[1]
    fitted = fit(grid, hist, sides=sides, machine=machine, extras=extras, since=since if extras else "")
    return fitted, fitted if jump <= fitted * 1.5 else jump


def given(loads: Any, ex: str, equip: str, places: Sequence[str], machine: Sequence[Session]) -> tuple[Grid | None, tuple[float, ...] | None, str]:
    """(los pesos que dijiste para ese ejercicio, los intermedios y cuándo). Los de todas las poleas o mancuernas no valen donde ya levantas más que
    el último de la lista: ese ejercicio lo haces en otra máquina, y bajarte el peso sería un error."""
    own = loads.grid(ex, equip, places)
    extras, since = loads.extras(ex, places, equip)
    if own is not None and own.shared and own.weights and machine:
        most = main_weight(machine[-1].sets) or 0.0
        if most > own.weights[-1] + max((extras or (0.0,)), default=0.0) * loads.sides(ex, equip) + TIDY:
            return None, *loads.extras(ex, places)
    return own, extras, since


UP, SAME, DOWN = "sube", "igual", "baja"


@dataclass(frozen=True)
class Drift:
    """Cuánto cambió tu fuerza en 6 semanas y qué tan seguro es. Un día nunca es igual a otro: solo sube o baja lo que cambia más que eso."""

    rate: float  # % cada 6 semanas
    error: float  # %: lo que podría salir solo porque los días varían
    days: tuple[date, ...] = ()

    @property
    def change(self) -> float:
        """% en 6 semanas o, si llevas menos, en lo que llevas: nunca más de lo que se midió."""
        return self.rate * min((self.days[-1] - self.days[0]).days / (TREND_WEEKS * 7), 1.0) if self.days else self.rate

    @property
    def way(self) -> str:
        if self.rate >= max(STRENGTH_STEP, self.error * SURE_UP):
            return UP
        return DOWN if self.rate <= -max(STRENGTH_STEP, self.error * SURE_DOWN) else SAME


def _spread(days: Iterable[float]) -> float:
    found = list(days)
    return sum((d - mean(found)) ** 2 for d in found) if found else 0.0


def drift(*routines: Sequence[tuple[date, float]]) -> Drift | None:
    """Una recta robusta (Theil-Sen) sobre tus sesiones, con su error.

    Con varias rutinas, cada sesión se compara solo con otras de su misma rutina (en otro gimnasio el peso no se compara) y
    se juntan los cambios, en %, nunca los kilos."""
    slopes: list[float] = []
    kept: list[list[tuple[float, float]]] = []
    for points in routines:
        level = median(v for _, v in points) if points else 0.0
        if len(points) < 3 or (points[-1][0] - points[0][0]).days < 14 or not level:
            continue
        own = [(float((d - points[0][0]).days), v / level * 100) for d, v in points]
        kept.append(own)
        slopes += [(v1 - v0) / (d1 - d0) for i, (d0, v0) in enumerate(own) for d1, v1 in own[i + 1:] if d1 != d0]
    if not slopes:
        return None
    way, off, free = median(slopes), 0.0, -1
    for own in kept:
        day, level = mean(d for d, _ in own), mean(v for _, v in own)
        off += sum((v - level - way * (d - day)) ** 2 for d, v in own)
        free += len(own) - 1
    noise = (NOISE_SEEN * NOISE ** 2 + off) / (NOISE_SEEN + free)
    days = tuple(sorted({d for points in routines for d, _ in points}))
    return Drift(way * TREND_WEEKS * 7, math.sqrt(noise / sum(_spread(d for d, _ in own) for own in kept)) * TREND_WEEKS * 7, days)


def joined(found: Sequence[Drift]) -> Drift | None:
    """Varios ejercicios juntos: el del medio, y pesa más el que tiene más sesiones. Su error suma el del día: si dormiste mal, bajan todos a la vez."""
    if len(found) < 2:
        return found[0] if found else None
    parts = sorted((x.rate, 1 / x.error ** 2) for x in found)
    total, seen, middle = sum(w for _, w in parts), 0.0, []
    for change, w in parts:
        middle.append(((seen + w / 2) / total, change))
        seen += w
    at = next((i for i, (p, _) in enumerate(middle) if p >= 0.5), len(middle) - 1)
    (p0, c0), (p1, c1) = middle[max(at - 1, 0)], middle[at]
    change = c0 + (c1 - c0) * (0.5 - p0) / (p1 - p0) if p1 > p0 and p0 <= 0.5 <= p1 else c1
    days = tuple(sorted({d for x in found for d in x.days}))
    own = (1 - (NOISE_DAY / NOISE) ** 2) / total * (1.25 ** 2 if len(found) > 2 else 1)
    day = (NOISE_DAY * TREND_WEEKS * 7) ** 2 / (_spread(d.toordinal() for d in days) or 1.0)
    return Drift(change, math.sqrt(own + day), days)


def trend(*routines: Sequence[tuple[date, float]]) -> float | None:
    """Cuánto cambia tu 1RM estimado en 6 semanas, en %."""
    found = drift(*routines)
    return found.change if found else None


def stall(points: Sequence[tuple[date, float]]) -> tuple[str, float] | None:
    """(«estancado» o «bajando», cambio en %) de tus últimas 3 sesiones contra las de antes de tu última pausa larga, o ninguna.

    «Bajando» pide dos cosas: que tus últimas 3 vayan, en el medio, un 5% bajo las 6 anteriores y que toda la recta baje con claridad. Un día muy bueno que
    quedó atrás, o uno malo, no alcanza."""
    pause = max((i for i in range(1, len(points)) if (points[i][0] - points[i - 1][0]).days >= BREAK_DAYS), default=0)
    points = points[pause:]
    if len(points) < STALL + 2:
        return None
    way, last = drift(points), [v for _, v in points[-STALL:]]
    if len(points) >= STALL * 2 and way and way.way == DOWN:
        change = (median(last) / median(v for _, v in points[-STALL * 3:-STALL]) - 1) * 100
        if change <= (DROP_ALERT - 1) * 100:
            return "bajando", change
    best = max(v for _, v in points[:-STALL])
    if max(last) < best * STALL_GAIN and not (way and way.way == UP):
        return "estancado", (max(last) / best - 1) * 100
    return None


def outdid(sessions: Sequence[Session], kind: str) -> bool:
    """¿Alguna de tus últimas 3 sesiones fue la mejor hasta ese día con ese mismo peso? Una repetición más, sumando todas las series, ya es mejorar aunque tu
    serie más alta sea la de siempre: muchas veces es la misma porque paraste al llegar a la meta. Se comparan las series que las dos sesiones tienen. También
    lo es sumar más que nunca entre todas, con una cantidad de series que ya habías hecho: contra un día de menos series, las primeras siempre salen más frescas."""
    now = main_weight(sessions[-1].sets) if kind == "peso" and sessions else None
    same: list[list[int]] = []
    for i, x in enumerate(sessions):
        reps = _main_reps(x, kind)
        if not reps or (now is not None and abs((main_weight(x.sets) or 0.0) - now) >= 0.01):
            continue
        if same and i >= len(sessions) - STALL and (all(sum(reps[:len(r)]) > sum(r[:len(reps)]) for r in same) or
                                                    sum(reps) > max(map(sum, same)) and any(len(r) >= len(reps) for r in same)):
            return True
        same.append(reps)
    return False


def reps_stall(sessions: Sequence[Session]) -> bool:
    """Sin peso: en tus últimas 3 sesiones no hiciste más repeticiones que antes."""
    return sum(bool(_main_reps(x, "reps")) for x in sessions) >= STALL + 2 and not outdid(sessions, "reps")


def elsewhere(per_routine: dict[str, list[Session]], routine: str, since: date, usual_rpe: float,
              titles: dict[str, str]) -> tuple[float, str] | None:
    """Cuánto cambió tu 1RM estimado de este ejercicio en tus otras rutinas desde ``since``: (razón, rutina). None si no cambió más que lo que varía un día. Se
    compara con cómo ibas por esas fechas (lo que habías subido antes ya estaba en lo último que hiciste aquí) y con tus últimas tres de antes (una mala racha no
    es tu nivel): vale el cambio más chico de los dos."""
    found = []
    edge = since + timedelta(days=3)
    for other, sessions in per_routine.items():
        if other == routine:
            continue
        points = marks(sessions, usual_rpe)
        before = [v for d, v in points if d <= edge]
        after = [v for d, v in points if d > edge]
        if before and after:
            now, near = after[-STALL:], [v for d, v in points if since - timedelta(days=STRENGTH_RECENT) <= d <= edge]
            then = (near or before[-1:])[-STALL:]
            error = NOISE * math.sqrt(1 / len(now) + 1 / len(then))
            ratio = min((median(now) / median(x) for x in (then, before[-STALL:])), key=lambda r: abs(r - 1))
            if (ratio - 1) * 100 >= max(ELSEWHERE_UP, error * SURE_UP) or (1 - ratio) * 100 >= max(ELSEWHERE_DOWN, error * SURE_DOWN):
                found.append((ratio, len(after), titles.get(other, other)))
            else:
                found.append((1.0, len(after), titles.get(other, other)))
    if not found:
        return None
    ratio = median(r for r, _, _ in found)
    return (ratio, max(found, key=lambda f: f[1])[2]) if abs(ratio - 1) > 0.001 else None


# ------------------------------------------------------------------ ¿estás más fuerte?

TREND_WEEKS = 6  # el cambio de tu fuerza se cuenta en 6 semanas, el mismo período que los demás gráficos de «Hoy»
STRENGTH_RECENT = 28  # un ejercicio cuenta si lo hiciste en las últimas 4 semanas
STRENGTH_MIN = 3  # ejercicios medibles para responder
STRENGTH_STEP = 1.5  # % en 6 semanas que ya cuenta como cambio


@dataclass(frozen=True)
class Strength:
    """Cómo va tu fuerza: el cambio de tu 1RM estimado en 6 semanas, con todos tus ejercicios con peso."""

    change: float  # %, el ejercicio del medio: pesan más los que tienen más sesiones
    way: str  # sube | igual | baja
    lifts: tuple[LiftTrend, ...]  # del que más sube al que más baja
    rate: float = 0.0  # % cada 6 semanas: para sumar semana a semana, aunque lleves menos

    @property
    def known(self) -> int:
        """Los ejercicios con sesiones suficientes para saber cómo van por sí solos."""
        return sum(1 for x in self.lifts if x.known)

    @property
    def up(self) -> int:
        return sum(1 for x in self.lifts if x.way == UP)

    @property
    def down(self) -> int:
        return sum(1 for x in self.lifts if x.way == DOWN)


@dataclass(frozen=True)
class LiftAt:
    """Un ejercicio en un gimnasio, en las últimas 12 semanas."""

    place: str  # el gimnasio o, si el nombre de la rutina no lo dice, la rutina
    sessions: int
    last: date
    best: gym.GymSet  # tu mejor serie de las últimas 4 semanas que lo hiciste ahí
    drift: Drift | None  # cómo va ahí tu 1RM estimado (None: faltan sesiones)


@dataclass(frozen=True)
class LiftTrend:
    exercise: str
    group: str  # su grupo muscular principal
    drift: Drift | None  # cómo va tu 1RM estimado, con todos tus gimnasios (None: faltan sesiones)
    sessions: int
    places: tuple[LiftAt, ...] = ()  # primero donde lo hiciste hace menos

    @property
    def known(self) -> bool:
        return self.drift is not None and self.drift.error <= MAX_ERROR_LIFT

    @property
    def change(self) -> float | None:
        """% en 6 semanas; None si faltan sesiones para saberlo."""
        return self.drift.change if self.drift and self.known else None

    @property
    def way(self) -> str:
        return self.drift.way if self.drift and self.known else SAME


@once()
def lifts(workouts: Sequence[gym.GymWorkout], today: date, same: Same | None = None) -> list[LiftTrend]:
    """Cada ejercicio con peso de las últimas 12 semanas: cómo va en cada gimnasio y en total. Si entre medio pasaste 3 semanas o más sin entrenar, desde que
    volviste: lo que se pierde en una pausa no es que vengas bajando."""
    h = history((w for w in workouts if w.date <= today.isoformat()), same)
    days = sorted({date.fromisoformat(w.date) for w in workouts if w.date <= today.isoformat()})
    since = max([today - WINDOW, *(b for a, b in zip(days, days[1:]) if (b - a).days >= BREAK_DAYS)])
    usual = gym.typical_rpe(workouts)
    found = []
    for ex, routines in h.exercises.items():
        series: dict[str, list[list[tuple[date, float]]]] = defaultdict(list)  # gimnasio -> rutinas -> (día, 1RM)
        done: dict[str, list[Session]] = defaultdict(list)
        joined: set[str] = set()
        for routine in list(routines):
            if routine in joined:
                continue
            joined.update(h.shared(ex, routine))
            sessions = h.sessions(ex, routine)
            recent = [x for x in sessions if x.day >= today - WINDOW]
            if not recent or _kind([s for x in recent for s in x.sets], h.names[ex]) != "peso":
                continue
            place = h.place(ex, routine)
            done[place] += recent
            points = marks(sessions, usual, since)
            if points and (today - points[-1][0]).days <= STRENGTH_RECENT:
                series[place].append(points)
        places = []
        for place, sessions in done.items():
            last = max(x.day for x in sessions)
            tops = [(v, s.weight_kg or 0.0, s) for x in sessions if (last - x.day).days < STRENGTH_RECENT for s in x.sets
                    if (v := estimate(s.weight_kg or 0.0, s.reps or 0))]
            if tops:
                places.append(LiftAt(place, len(sessions), last, max(tops, key=lambda p: p[:2])[2], drift(*series[place])))
        if places:
            muscle = next(iter(routines.values()))[-1].sets[0].muscle
            found.append(LiftTrend(h.names[ex], gym.group_of(muscle), drift(*(p for at in series.values() for p in at)),
                                   sum(p.sessions for p in places), tuple(sorted(places, key=lambda p: p.last, reverse=True))))
    return found


def lift_trends(workouts: Sequence[gym.GymWorkout], today: date, same: Same | None = None) -> list[LiftTrend]:
    """Los ejercicios con alguna idea de cómo van. Los que tienen pocas sesiones pesan poco en su músculo y solos no dicen nada (``LiftTrend.known``)."""
    return [x for x in lifts(workouts, today, same) if x.drift is not None]


def strength(workouts: Sequence[gym.GymWorkout], today: date, same: Same | None = None) -> Strength | None:
    """Cómo va tu fuerza en general, con todos tus ejercicios con peso. None si todavía no se puede saber."""
    found = lift_trends(workouts, today, same)
    every = joined([x.drift for x in found if x.drift])
    if len(found) < STRENGTH_MIN or every is None or every.error > MAX_ERROR:
        return None
    return Strength(every.change, every.way, tuple(sorted(found, key=lambda x: -(x.drift.change if x.drift else 0.0))), every.rate)


# ------------------------------------------------------------------ recomendaciones


@dataclass(frozen=True)
class Readiness:
    """Cómo amaneciste para entrenar, según tu reloj."""

    level: str  # bien | atencion | baja
    reason: str = ""  # en palabras: «dormiste 5 h 10 y tu VFC está bajo tu rango normal»


def worn(ready: Readiness | None) -> str:
    """Por qué hoy conviene menos; vacío si amaneciste bien."""
    return ready.reason or "amaneciste sin recuperarte" if ready is not None and ready.level == "baja" else ""


def readiness(recovery_level: str | None, flags: Sequence[str], fatigue: str | None) -> Readiness | None:
    """Junta tu recuperación (VFC, pulso en reposo, sueño) y tu fatiga acumulada."""
    if recovery_level is None and fatigue is None:
        return None
    reasons = list(flags)
    if fatigue == "sobrecarga":
        reasons.append("vienes con mucha carga acumulada")
    elif fatigue == "cargado":
        reasons.append("vienes con carga acumulada")
    if recovery_level == "baja" or fatigue == "sobrecarga":
        level = "baja"
    elif recovery_level == "atencion" or reasons:
        level = "atencion"
    else:
        level = "bien"
    reason = reasons[0] if len(reasons) == 1 else ", ".join(reasons[:-1]) + " y " + reasons[-1] if reasons else ""
    return Readiness(level, reason)


@dataclass(frozen=True)
class SetPlan:
    """Una serie de tu próxima sesión, lista para Hevy."""

    kind: str  # normal | dropset
    weight: float | None = None
    reps: tuple[int, int] | None = None  # (12, 12) o un rango (8, 12)
    seconds: int | None = None


@dataclass(frozen=True)
class Spare:
    """Por cuál cambiar un ejercicio si su máquina, su polea o su barra está ocupada (programa._with_spares)."""

    exercise: str
    plan: str  # «18 kg · 3 × 8–12»
    each: str = ""  # «9 kg en cada mano»
    image: str = ""
    known: bool = True  # ya lo haces en ese gimnasio: va con tu peso
    last: bool = False  # cierra la sesión: no queda otro que adelantar

    @property
    def what(self) -> str:
        """Lo que toca en él."""
        return f"{self.plan}{f' ({self.each})' if self.each else ''}" if self.known else f"{self.plan}, con un peso que te deje unas 2 repeticiones guardadas"

    @property
    def lead(self) -> str:
        return "Cámbiala por" if self.last else "Haz el que sigue y vuelve, o cámbiala por"


@dataclass(frozen=True)
class Advice:
    """Lo que toca en un ejercicio de la rutina."""

    exercise: str
    group: str  # grupo muscular de Pulsar (pecho, espalda...)
    kind: str  # peso | asistido | reps | tiempo
    action: str  # sube | repite | aguanta | baja | retoma | menos_ayuda | mas_ayuda | reps | tiempo
    plan: str  # «85 kg · 3 × 8–12»
    effort: str  # «RPE 8–9 · sin llegar al fallo»
    why: str
    notes: tuple[str, ...]
    last: str  # «80×12 @8 · 80×12 @8 · 80×11 @9»
    last_day: date
    sessions: int  # veces que lo hiciste en esta rutina
    weight: float | None  # peso de trabajo recomendado
    sets: int
    reps: tuple[int, int] | None  # tu rango
    learned: bool  # rango aprendido de tus subidas de peso
    e1rm: float | None  # tu 1RM estimado de la última sesión
    change: float | None  # % en 6 semanas (None: faltan sesiones para saberlo)
    status: str | None  # estancado | bajando
    best: str  # tu mejor serie en esta rutina: «85 kg × 8»
    best_now: bool  # la última sesión fue tu mejor marca
    # cada sesión: el día, cómo te fue (1RM estimado, repeticiones o segundos: solo para dibujar) y tu mejor serie, tal como la hiciste
    spark: tuple[tuple[date, float, str], ...]
    skipped: bool = False  # la última vez no lo hiciste
    last_at: str = ""  # dónde fue la última vez, si fue en otro gimnasio donde es igual
    shared: str = ""  # los gimnasios que comparten historial: «Centro y Norte»
    rest: int = 0  # segundos de descanso entre series (0: no aplica)
    series: tuple[SetPlan, ...] = ()  # lo mismo que ``plan``, serie por serie
    muscle: str = ""  # su músculo principal en Hevy
    also: tuple[str, ...] = ()  # los secundarios
    free: bool = False  # se le pueden sumar series (dosis.py)
    stuck: bool = False  # estancado y sin otra cosa que ajustar
    measured: tuple[tuple[date, float], ...] = ()  # tu 1RM estimado en cada sesión que mide tu fuerza: sin las livianas
    scale: float = 1.0  # el peso de hoy contra el de la última vez: así se ajusta también el calentamiento
    step: float = DEFAULT_STEP  # el salto de peso de esa máquina, barra o mancuernas
    before: tuple[str, ...] = ()  # la última vez, serie por serie: «80×12 @8»
    sides: int = 1  # 2: el peso es la suma de los dos lados (pesos.py)
    hands: bool = False  # con mancuernas
    care: str = ""  # la zona por la que baja o se pausa: «la rodilla izquierda» (molestia.py)
    force: str = ""  # es el del foco de fuerza: pesado | medio | suave | prueba | espera (fuerza.py)
    added: bool = False  # no es de tu rutina: lo suma el plan de tendón (tendon.py)
    way: str = ""  # cómo va en 6 semanas: sube | igual | baja (vacío: faltan sesiones)
    spare: Spare | None = None  # por cuál cambiarlo si está ocupado

    @property
    def each(self) -> str:
        """Cuánto va en cada lado: «16 kg en cada mano»."""
        if self.sides != 2 or not self.weight:
            return ""
        return f"{gym.kg(self.weight / 2)} kg {'en cada mano' if self.hands else 'por lado'}"

    @property
    def tag(self) -> str:
        return TAGS[self.action][0]

    @property
    def direction(self) -> str:
        return TAGS[self.action][1]


@dataclass(frozen=True)
class RoutinePlan:
    key: str
    title: str
    sessions: int
    last: date
    every: float | None  # cada cuántos días la sueles hacer
    minutes: float | None  # cuánto suele durar
    exercises: tuple[Advice, ...]
    muscles: tuple[tuple[str, float, float], ...]  # (grupo, series que lleva esta sesión, series por semana)
    load: tuple[tuple[str, float], ...] = ()  # lo mismo por músculo de Hevy: (dorsales, 8)


@dataclass
class Context:
    today: date
    history: History
    usual_rpe: float
    weekly: dict[str, float]
    often: dict[str, float]  # grupo -> días por semana
    ready: Readiness | None
    at: dict[tuple[str, int], dict[str, str]] = field(default_factory=dict)  # lo que ya se buscó en ``known_at``
    more: dict[tuple[str, str, int], Advice | None] = field(default_factory=dict)  # y en ``extra``
    loads: Any = None  # cómo anotas cada peso y cuánto salta (pesos.Loads)
    goals: Mapping[str, float] | None = None  # la meta semanal de cada músculo (avance.goals)
    careful: Collection[str] = ()  # los ejercicios de una zona que cuidas o que cuidaste hace poco (molestia.remember)


def context(workouts: Sequence[gym.GymWorkout], today: date, ready: Readiness | None = None, same: Same | None = None,
            loads: Any = None, goals: Mapping[str, float] | None = None, out: Collection[date] = (), real: Sequence[gym.GymWorkout] = (), careful: Collection[str] = ()) -> Context:
    """``out``: los lunes de las semanas que no están en ``workouts`` a propósito (las de descarga): no cuentan como semanas sin entrenar. ``real``: lo mismo, con ellas."""
    h = history(workouts, same)
    h.real, h.out = real or h.real, out
    return Context(today, h, gym.typical_rpe(workouts), gym.weekly_group_sets(workouts, today, out=out),
                    gym.often(workouts, today, out=out), ready, loads=loads, goals=goals, careful=careful)


def _kind(sets: Sequence[gym.GymSet], name: str) -> str | None:
    """Cómo progresa: «peso», «asistido» (menos peso es más difícil), «reps» (peso corporal) o «tiempo»."""
    template = next((s.kind for s in sets if s.kind), None)
    weighted = sum(1 for s in sets if s.weight_kg and s.weight_kg > 0 and s.reps)
    reps_only = sum(1 for s in sets if not (s.weight_kg and s.weight_kg > 0) and s.reps)
    timed = sum(1 for s in sets if s.duration_s and not s.reps and not s.distance_m)
    if weighted and (template == "bodyweight_assisted_reps" or ASSISTED.search(gym.plain(name))):
        return "asistido"
    if weighted and weighted >= reps_only:
        return "peso"
    if reps_only:
        return "reps"
    if timed and template not in ("distance_duration",):
        return "tiempo"
    return None


def _reps_text(targets: Sequence[tuple[int, int]]) -> str:
    if len(set(targets)) == 1:
        low, high = targets[0]
        return f"{len(targets)} × {low}" if low == high else f"{len(targets)} × {low}–{high}"
    return ", ".join(str(low) if low == high else f"{low}–{high}" for low, high in targets)


def _goals(reps: Sequence[int], reserves: Sequence[float], top: int, *, keep: bool = False,
           spare: bool = False, again: bool = False) -> list[tuple[int, int]]:
    """La meta de cada serie: ``top`` en todas. Si a una todavía no le alcanza (ni con una más que la última vez ni con las
    que te quedaban en reserva), va como rango: desde una más que esa vez hasta la meta. ``keep``: no bajar de lo que hiciste.
    ``spare``: en las series que llegaron al fallo basta con repetir lo de esa vez, para no tener que volver a él. ``again``: en todas, porque hace semanas que no
    lo haces y el primer día basta con igualar."""
    out = []
    for r, left in zip(reps, reserves):
        goal = max(top, r) if keep else top
        step = 0 if again or spare and left < 1 else 1
        reach = r + max(left + 0.5, 1.0) * step  # una más que la última vez, o las que ya te quedaban en reserva
        out.append((goal, goal) if reach >= goal else (r + step, goal))
    return out


def _clock_targets(seconds: Sequence[float]) -> str:
    if len(set(seconds)) == 1:
        return f"{len(seconds)} × {gym.clock(seconds[0])}"
    return ", ".join(gym.clock(s) for s in seconds)


def _plan_text(kind: str, weight: float | None, targets: Sequence[tuple[int, int]],
               extras: Sequence[tuple[float, int]], dropset: bool) -> str:
    reps = _reps_text(targets)
    if kind == "peso":
        text = f"{gym.kg(weight or 0.0)} kg · {reps}"
    elif kind == "asistido":
        text = f"Ayuda de {gym.kg(weight or 0.0)} kg · {reps}" if weight else f"Sin ayuda · {reps}"
    else:
        text = f"{reps} repeticiones"
    if extras:
        text += " + " + ", ".join(f"{gym.kg(w)} kg × {r}" for w, r in extras)
    return text + (" + drop set" if dropset else "")


def week_text(group: str, weekly: float, goals: Mapping[str, float] | None = None) -> str:
    """«tu pecho va en 7 de 10 por semana»."""
    label = gym.GROUP_LABELS.get(group, "ese músculo").lower()
    many = group in gym.PLURAL
    return f"{'tus' if many else 'tu'} {label} {'van' if many else 'va'} en {round(weekly)} de {round(dosis.goal_of(group, goals))} por semana"


def _weeks(days: int) -> str:
    return f"{days // 7} semanas" if days >= 14 else f"{days} días"


def _pct(value: float) -> str:
    return fmt(abs(value), 0) + "%"


def compound(name: str, muscle: str) -> bool:
    """¿Mueve varias articulaciones? (una sentadilla sí; una extensión de pierna no)."""
    return bool(gym.guess_secondary(name, muscle))


def rest(name: str, muscle: str, reps: Sequence[tuple[int, int]]) -> int:
    """Cuántos segundos descansar entre series de un ejercicio.

    3 minutos dieron más fuerza que 1, y más músculo adelante del muslo (Schoenfeld y cols., 2016) y con pesos altos de 3 a 5 permiten más
    repeticiones por serie (de Salles y cols., 2009; Rahimi, 2005). En los de una articulación alcanza con 1 a 2 (ACSM)."""
    if not compound(name, muscle):
        return 120
    return 240 if reps and max(high for _, high in reps) <= 6 else 180


def _effort(action: str, multi: bool) -> str:
    if action == "retoma":
        return "RPE 7–8 · sin apurarte"
    if action == "aguanta":
        return "RPE 8 · sin forzar"
    if multi:
        return "RPE 8–9 · sin llegar al fallo"
    return "RPE 8–9 · la última puede ir al fallo"


def ladder(ctx: Context, ex: str, routine: str, hist: Sequence[Session], equip: str, *, assisted: bool = False,
           place: str = "") -> tuple[Grid | None, tuple[float, ...] | None, float, float]:
    """(el salto que dijiste para ese gimnasio o, si es igual en otros, para esos; los pesos intermedios; los que hay ahí; lo que sueles subir)."""
    own, small, since = None, None, ""
    if ctx.loads:
        homes = [*([gym.plain(place)] if place else []), *(gym.plain(ctx.history.gyms.get(r, "")) for r in dict.fromkeys([routine, *ctx.history.shared(ex, routine)]))]
        own, small, since = given(ctx.loads, ex, equip, homes, ctx.history.machine(ex, routine))
    sides = ctx.loads.sides(ex, equip) if ctx.loads else 1
    return own, small, *real(own, hist, equip, sides=sides, assisted=assisted, machine=ctx.history.machine(ex, routine), extras=small, since=since)


def heavier(ctx: Context, ex: str, routine: str, place: str = "") -> Callable[[float], float]:
    """El peso que sigue a uno en esa máquina."""
    hist = ctx.history.sessions(ex, routine)
    equip = equipment(ctx.history.names[ex], next((s.equipment for x in reversed(hist[-3:]) for s in x.sets if s.equipment), None))
    grid = ladder(ctx, ex, routine, hist, equip, place=place)[2]
    return lambda w: above(w, grid)


def _advise(ex: str, routine: str, ctx: Context, *, skipped: bool = False, change: int = 0, told: bool = False,
            sets: int | None = None, aim: tuple[int, int] | None = None, place: str = "") -> Advice | None:
    """``change``: las series que se le suman o se le quitan (dosis.py); ``told``: otro ejercicio ya dijo cómo va ese músculo.
    ``sets``: cuántas exactamente, si el ejercicio no es de esa rutina. ``aim``: el rango de repeticiones que pide tu meta, en
    vez del que sueles hacer (programa.py). ``place``: el gimnasio donde se va a hacer: sus saltos mandan, aunque el historial sea de otro."""
    hist = ctx.history.sessions(ex, routine)
    shared = ctx.history.shared(ex, routine)
    name = ctx.history.names[ex]
    recent = [s for x in hist[-3:] for s in x.sets]
    kind = _kind(recent, name)
    if kind is None:
        return None
    last = hist[-1]
    muscle = Counter(s.muscle for s in recent).most_common(1)[0][0]
    group = gym.group_of(muscle)
    equip = equipment(name, next((s.equipment for s in recent if s.equipment), None))
    multi = compound(name, muscle)
    since = ctx.history.last(ex)
    away = (ctx.today - since).days
    weekly = ctx.weekly.get(group, 0.0)
    ready = ctx.ready.level if ctx.ready else "bien"
    notes: list[str] = []
    eased_since = ctx.history.eased.get(ex, since) > since  # desde entonces lo haces más liviano por cuidarte
    resumed = away >= BREAK_DAYS and ctx.today >= SETTLED and not eased_since and ex not in ctx.careful and ctx.history.kept(ex, muscle, since, ctx.today)
    paused = away >= BREAK_DAYS and not resumed
    gone = f"Llevas {_weeks(away)} {'haciéndolo más liviano' if eased_since else 'sin hacerlo'}"
    slow = "Vuelve de a poco" if eased_since else "Con la pausa la fuerza baja de a poco"
    if resumed:
        notes.append(f"Llevas {_weeks(away)} sin hacerlo, pero has seguido entrenando ese músculo: sigues donde ibas.")
    counts = [len(_main_reps(x, kind)) for x in hist[-4:]] if kind != "tiempo" else []
    usual_sets = min(round(median(counts)), MAX_SETS) if counts else 0  # si la última vez hiciste menos, se completan
    dropset = any(s.set_type == "dropset" for s in last.sets)
    usual = ctx.usual_rpe
    points = marks(hist, usual, ctx.today - WINDOW)
    eased = lights(hist, usual)
    light = eased[-1]  # la última vez bajaste el peso: ahora toca volver
    earlier = [x.day for per in ctx.history.exercises[ex].values() for x in per if x.order < last.order]
    back = bool(earlier) and (last.day - max(earlier)).days >= BREAK_DAYS  # la última vez volvías de una pausa: tampoco mide
    all_points = [(x.day, b) for x in hist if (b := session_best(x.sets, usual))]

    loaded = kind in ("peso", "asistido")
    raw, small, grid, jump = ladder(ctx, ex, routine, hist, equip, assisted=kind == "asistido", place=place) if loaded else (None, None, DEFAULT_STEP, DEFAULT_STEP)
    own = grid if raw else None
    if aim and loaded:
        low, high, learned, base, top_ = *aim, False, *aim
    else:
        (low, high, learned), (base, top_, _) = settled(hist, kind, usual, (lambda x: above(x, grid)) if kind == "peso" else None)  # tu meta, y la de un peso nuevo
        if not multi and loaded:
            low, high = (GROWTH_REPS, max(high, GROWTH_REPS + 4)) if low < GROWTH_REPS else (low, high)
            base, top_ = (GROWTH_REPS, max(top_, GROWTH_REPS + 4)) if base < GROWTH_REPS else (base, top_)
    enough = least(hist, len(hist) - 1, low, usual) if kind == "peso" else low  # desde cuántas está bien con este peso
    status = stall([p for p in points if p[0] >= lowered(hist)]) if kind == "peso" and not back else None
    if status and status[0] == "estancado" and outdid([x for x in hist if x.day >= ctx.today - WINDOW], kind):
        status = None
    if kind == "reps" and reps_stall([x for x in hist if x.day >= ctx.today - WINDOW]):
        status = ("estancado", 0.0)
    weight: float | None = None
    extras: list[tuple[float, int]] = []
    climbing = False  # va bajo su rango, pero con más repeticiones que la vez anterior
    stuck = False  # estancado y sin otra cosa que ajustar: conviene una serie más, si cabe
    changed = False  # la última vez cambiaste el peso: tu 1RM estimado todavía no dice si te estancaste
    eased_set = False  # hoy va una serie menos porque vienes bajando: no se completa con las de siempre
    scale, sides = 1.0, ctx.loads.sides(ex, equip) if ctx.loads else 1

    if loaded:
        assisted = kind == "asistido"
        w = main_weight(last.sets, assisted=assisted) or 0.0
        main = at_weight(last.sets, w)
        if not main:
            return None
        reps = [int(s.reps or 0) for s in main]
        others = [s for s in straight(last.sets) if s not in main]
        reserves = [rir(s, usual) for s in main]
        logged = all(s.rpe is not None for s in main)
        e1 = session_best(main, usual) if not assisted else None
        prev = next((x for x, soft in zip(reversed(hist[:-1]), reversed(eased[:-1])) if not soft), None) if light else hist[-2] if len(hist) > 1 else None
        w0 = main_weight(prev.sets, assisted=assisted) if prev else None
        prev_reps = _main_reps(prev, kind) if prev else []
        below = missed(reps, enough)
        fresh_range = not any(low - 2 <= median(r) <= high + 2 for x in hist[-4:-1] if (r := _main_reps(x, kind)))  # nunca has trabajado en ese rango
        heavy = bool(reps) and max(reps) <= (low - 3 if enough == low else min(enough - 2, low - 3))  # ni la mejor serie se acercó: el peso es demasiado
        both, same = min(len(reps), len(prev_reps)), w0 is not None and abs(w0 - w) < 0.01
        more_reps = sum(reps[:both]) > sum(prev_reps[:both])
        prev_below = (w0 is not None and bool(prev_reps) and missed(prev_reps, enough if same else low)
                      and (same or (w0 > w if assisted else w0 < w) and not more_reps))  # con menos peso tampoco llegabas
        climbing = prev_below and same and more_reps
        just_changed = changed = w0 is not None and abs(w0 - w) >= 0.01
        all_top = bool(reps) and all(r >= high for r in reps)
        easy = logged and bool(reps) and median(reserves) >= 3.5 and min(reps) >= low
        targets = _goals(reps, reserves, high, spare=multi, again=resumed)
        n = len(reps)
        series = "la serie" if n == 1 else f"las {n} series"

        nxt, prv = above(w, grid), under(w, grid)  # los pesos de al lado
        exist = grid.rungs if isinstance(grid, Fitted) else getattr(grid, "weights", ())
        lowest = exist[0] if exist else grid
        most = max(snap(w * (1 + MAX_RISE), w, grid, "down"), nxt)  # lo más que se sube de una vez

        # con cuántas se sube: se dice desde el principio, y la meta que se ve es la que decide
        turn = next((x for x in reversed(hist[:-1]) if abs((main_weight(x.sets, assisted=assisted) or 0.0) - w) >= 0.01), None)  # con otro peso, la última vez
        began = hist[hist.index(turn) + 1].day if turn else hist[0].day  # desde cuándo vas con este: lo que recordabas ahí se recuerda hasta que lo cambies
        tried = next((i for i in range(len(hist) - 2, -1, -1) if ((began - hist[i].day).days <= RETURN_DAYS or hist[i] is turn)
                      and abs((main_weight(hist[i].sets) or 0.0) - nxt) <= TIDY and _main_reps(hist[i], kind)), None) if nxt > w and not assisted else None
        fell_short = tried is not None and missed(_main_reps(hist[tried], kind), least(hist, tried, low, usual))
        needs = high if assisted else chase(w, nxt, low, high, fell_short)
        wait = needs > high and bool(reps) and min(reps) < needs and not (e1 and reps_at(e1, nxt) >= low + (2 if fell_short else -1))  # salvo que de verdad te sobren

        def harder(by: float) -> float:
            if own:
                return (prv if prv < w else 0.0) if assisted else nxt
            if isinstance(grid, Fitted):  # al peso de verdad que esté más cerca de lo que sueles subir
                return nxt if isinstance(by, Fitted) else max(snap(w + by, w, grid), nxt)
            return max(under(w, by), 0.0) if assisted and w > by else 0.0 if assisted else above(w, by)

        if paused:
            factor = 0.95 if away < 42 else 0.90 if away < 90 else 0.85
            weight = snap(w / factor if assisted else w * factor, w, grid, "up" if assisted else "down")
            if not assisted and weight >= w:
                weight = prv
            action = "retoma"
            targets = [(low, high)] * n
            # ese peso ya te dejaba fuera de tu rango: con menos repeticiones, la próxima vez habría que bajarlo
            strayed = bool(aim) and not any(low - 2 <= median(r) <= high + 2 for x in hist[-3:] if (r := _main_reps(x, kind)))
            if not assisted and not strayed and weight < w * (1 - MAX_DROP) and min(reps) - 2 >= min(low, GROWTH_REPS):  # bajar un salto sería demasiado: menos repeticiones
                weight = w
                targets = [(max(r - 2, 1), max(r - 2, 1)) for r in reps]
                why = f"{gone}: haz {gym.kg(w)} kg con un par de repeticiones menos que la última vez. {slow}."
            else:
                why = (f"{gone}: parte con {'una ayuda de ' if assisted else ''}{gym.kg(weight)} kg. {slow}: si te {'sobra' if assisted else 'sobran repeticiones'}, "
                       f"la próxima {'bajas la ayuda' if assisted else 'subes'}.")
        elif aim and e1 and fresh_range and enough == low and not low - 2 <= median(reps) <= high + 2 and (fresh := max(snap(weight_for(e1, low + 1), w, grid, "down"), lowest)) != w:
            weight, action = fresh, "sube" if fresh > w else "baja"  # otro rango: el peso sale de tu 1RM estimado
            targets = [(low, high)] * n
            before = f"Venías haciendo {(done := round(median(reps)))} {'repetición' if done == 1 else 'repeticiones'} con {gym.kg(w)} kg."
            if weight > w * (1 + NEW_RANGE_RISE) and (capped := max(snap(w * (1 + NEW_RANGE_RISE), w, grid, "down"), nxt)) < weight:
                weight = capped
                why = f"{before} Para {low}–{high}, parte con {gym.kg(weight)} kg: si te sobran repeticiones, la próxima subes más."
            else:
                why = f"{before} Para {low}–{high}, según tu historial, te tocan {gym.kg(weight)} kg."
        elif (light and prev and w0 and not assisted and min(reps) >= low and median(prev_reps or [0]) >= least(hist, hist.index(prev), low, usual) and (last.day - prev.day).days <= RETURN_DAYS
              and nxt > w):
            spare = logged and median(reserves) >= TARGET_RIR
            weight = w0 if spare or nxt >= w0 else min(max(snap((w + w0) / 2, w, grid), nxt), w0)
            action = "sube"
            targets = [(low, high)] * n
            why = (f"Cumpliste con {gym.kg(w)} kg, tu peso liviano: vuelve a {gym.kg(w0)} kg, el de antes de bajar." if weight >= w0 else
                   f"Cumpliste con {gym.kg(w)} kg, tu peso liviano: sube a {gym.kg(weight)} kg y desde ahí vuelves a los {gym.kg(w0)}.")
        elif (all_top or easy) and not wait:
            if assisted:
                weight = harder(grid)
                action = "menos_ayuda"
                why = f"Llegaste a {high}, el tope de tu rango, en {series}: baja la ayuda."
                targets = [(base, top_)] * n
            else:
                ceiling = nxt if fell_short else most  # nunca se salta un peso que no te resultó
                target = weight_for(e1, base + 1) if e1 else w + jump
                weight = min(max(snap(target, w, grid, "down"), nxt), ceiling)
                expected = reps_at(e1, weight) if e1 else None
                if nxt <= w:  # no hay más peso en ese gimnasio
                    weight, action = w, "repite"
                    top = max(high, min(reps)) + 2
                    targets = _goals(reps, reserves, top, spare=multi, again=resumed)
                    why = f"{gym.kg(w)} kg es lo más pesado que hay: ahora suma repeticiones, hasta {top}."
                else:
                    action = "sube"
                    targets = [(landing(e1 or w * 2, weight, base), top_)] * n
                    reason = (f"Llegaste a {min(reps)}{', el tope de tu rango,' if min(reps) == high else ''} en {series} con {gym.kg(w)} kg" if all_top
                              else f"Con {gym.kg(w)} kg te sobraron unas {fmt(median(reserves), 0)} repeticiones "
                              "por serie")
                    hint = (f" Con {gym.kg(weight)} kg deberías hacer unas {max(round(min(expected, top_)), 1)}."
                            if expected is not None else "")
                    why = f"{reason}: toca subir.{hint}"
        elif below and not climbing and not back and (prev_below or heavy):
            if assisted:
                weight = nxt
                action = "mas_ayuda"
            else:
                target = weight_for(e1, low + 1) if e1 else prv
                floor_ = min(snap(w * (1 - MAX_DROP), w, grid, "up"), prv if heavy and exist and prv >= target else w)  # si ni te acercaste, el anterior aunque quede algo lejos
                weight = max(min(snap(target, w, grid, "down"), prv if exist else w - grid), floor_, lowest)
                action = "baja"
            targets = [(low, high)] * n
            if not assisted and weight >= w:  # el anterior queda demasiado lejos, o no hay
                weight = w
                action, targets = "repite", _goals(reps, reserves, enough, keep=True, spare=multi, again=resumed)
            twice = "Dos sesiones seguidas" if prev_below else "Quedaste"
            why = (f"{twice} bajo {enough} repeticiones{f' con {gym.kg(w)} kg' if same or not prev_below else ''}: "
                   f"{'sube la ayuda' if assisted else 'baja'} a {gym.kg(weight)} kg y vuelve a subir desde ahí.")
            if action == "repite":
                why = f"{twice} bajo {enough} repeticiones con {gym.kg(w)} kg, y " + (
                    f"el anterior, {gym.kg(prv)} kg, es mucho menos: " if prv < w else "no hay uno más liviano: ") + f"repítelo hasta llegar a {enough}."
        else:
            weight = w
            action = "repite"
            if below:  # todavía bajo tu rango: primero se trata de llegar a la parte baja
                targets = _goals(reps, reserves, enough, keep=True, spare=multi, again=resumed)
            if below and back:
                why = f"Volviste después de una pausa: repite {gym.kg(w)} kg y busca {enough} o más en todas las series."
            elif below and just_changed:
                harder_ = (w < (w0 or 0.0)) == assisted
                why = f"Recién {('bajaste' if harder_ else 'subiste') + ' la ayuda' if assisted else 'subiste' if harder_ else 'bajaste'} a {gym.kg(w)} kg: repítelo hasta " \
                      f"llegar a {enough} o más en todas las series. Si no sumas ninguna repetición, la próxima {'sube un poco' if assisted else 'baja'}."
            elif below and climbing:
                more = sum(reps[:both]) - sum(prev_reps[:both])
                why = (f"Vas subiendo: {more} {'repetición' if more == 1 else 'repeticiones'} más que la vez anterior con "
                       f"{gym.kg(w)} kg. Repítelo hasta llegar a {enough} en todas las series.")
            elif below:
                why = f"Quedaste bajo {enough} con {gym.kg(w)} kg: repítelo una vez más antes de bajar."
            else:
                targets = _goals(reps, reserves, needs, spare=multi, again=resumed)
                each = "todas las series" if n > 1 else "la serie"
                done = f"La última vez hiciste {join_words([str(r) for r in reps])}." + (
                    " Si en alguna no llegas, haz al menos el número menor." if any(a != b for a, b in targets) else "")
                if needs > high:
                    why = (f"La última vez con {gym.kg(nxt)} kg quedaste bajo {low}: con {gym.kg(w)} kg suma hasta {needs} en {each} antes de volver a subir. " if fell_short else
                           f"El salto a {gym.kg(nxt)} kg es grande (+{_pct((nxt - w) / w * 100)}): con {gym.kg(w)} kg suma hasta {needs} en {each} antes de subir. ") + done
                else:
                    why = f"Meta: {high} en {each}. {done} " + (
                        "Cuando lo logres, baja la ayuda." if assisted else f"{gym.kg(w)} kg es lo más pesado que hay ahí: después sigues sumando repeticiones." if nxt <= w
                        else f"Cuando lo logres, sube a {gym.kg(nxt)} kg{', o a más si te sobran' if most > nxt and not fell_short else ''}.")

        # lo que hiciste del mismo ejercicio en otros gimnasios desde la última vez aquí
        if not assisted and action in ("sube", "repite") and (ctx.today - last.day).days >= ELSEWHERE_DAYS:
            others_ = {r: x for r, x in ctx.history.exercises[ex].items() if r == routine or r not in shared}
            found = elsewhere(others_, routine, last.day, usual, ctx.history.titles)
            if found and found[0] > 1:
                ratio, other = found
                candidate = min(snap(w * min(ratio, 1 + MAX_RISE), w, grid, "down"),
                                max(snap(w * (1 + MAX_RISE), w, grid, "down"), nxt))
                if candidate > (weight or w):
                    weight, action = candidate, "sube"
                    targets = [(landing((e1 or w * 2) * ratio, candidate, base), top_)] * n
                    why = (f"Desde la última vez aquí, en «{other}» tu 1RM estimado subió un {_pct((ratio - 1) * 100)}"
                           f": ya puedes con {gym.kg(weight)} kg.")
            elif found and found[0] < 1 and action == "sube":
                ratio, other = found
                weight, action = w, "repite"
                targets = [(r, r) for r in reps]
                why = (f"En «{other}» tu fuerza bajó un {_pct((1 - ratio) * 100)} desde la última vez aquí: hoy "
                       f"repite {gym.kg(w)} kg.")

        # tu fuerza en este ejercicio, sesión a sesión
        if status and status[0] == "bajando" and action == "repite" and not (assisted or climbing or light or all_top):  # nunca dos bajas seguidas, ni si cumpliste
            lighter = max(snap(w * 0.9, w, grid, "down"), lowest)
            lighter = lighter if lighter < w else prv
            tired_ = f"Tu 1RM estimado bajó un {_pct(status[1])} en tus últimas {STALL} sesiones: suele ser cansancio acumulado. "
            if w * (1 - MAX_DROP) <= lighter < w:
                weight, action = lighter, "baja"
                targets = [(low, high)] * n
                why = f"{tired_}Baja a {gym.kg(weight)} kg esta vez y vuelve a subir."
            elif n > 2:  # el peso anterior queda demasiado lejos: se descansa con una serie menos
                targets = targets[:-1]
                eased_set = True
                why = f"{tired_}Esta vez, el mismo peso con una serie menos."

        # cómo amaneciste
        if ctx.ready and ready == "baja":
            if action in ("sube", "menos_ayuda"):
                planned = weight
                weight, action = w, "aguanta"
                targets = [(r, r) for r in reps]
                why = (f"Tocaba {'bajar la ayuda' if assisted else f'subir a {gym.kg(planned or w)} kg'}, pero hoy "
                       f"{ctx.ready.reason}: repite {gym.kg(w)} kg y sube la próxima vez.")
            elif action == "repite":
                targets = [(r, r) for r in reps]
                notes.append(f"Hoy {ctx.ready.reason}: no busques repeticiones extra.")
        elif ctx.ready and ready == "atencion" and action == "sube":
            notes.append(f"Si la primera serie con {gym.kg(weight or w)} kg se siente muy pesada, vuelve a "
                         f"{gym.kg(w)} kg.")

        if weight and isinstance(grid, Grid) and grid.weights and all(abs(weight - x) > 0.01 for x in grid.weights):
            wanted, near = weight, snap(weight, w, grid)  # lo último que anotaste no está en tu lista de pesos
            weight = near if abs(near - wanted) <= wanted * 0.03 else snap(wanted, w, grid, "up" if assisted else "down")
            notes.insert(0, f"{gym.kg(wanted)} kg no está entre los pesos que me dijiste: usa {gym.kg(weight)} kg.")
        if raw and not raw.weights and not small and action == "sube" and weight == nxt and abs(abs(nxt - w) - raw) > TIDY:
            notes.append(f"Aquí de {gym.kg(w)} pasas a {gym.kg(nxt)} kg, según los pesos que has anotado.")
        scale = (weight or w) / w if w else 1.0
        extras = [(snap((s.weight_kg or 0.0) * scale, s.weight_kg or 0.0, grid), int(s.reps or 0)) for s in others]
        if not targets:
            return None
    elif kind == "reps":
        reps = _main_reps(last, kind)
        if not reps:
            return None
        if paused:
            action, targets = "retoma", [(max(r - 2, 1), max(r - 2, 1)) for r in reps]
            why = f"{gone}: parte con un par de repeticiones menos que la última vez."
        elif ctx.ready and ready == "baja":
            action, targets = "aguanta", [(r, r) for r in reps]
            why = f"Hoy {ctx.ready.reason}: repite lo de la última vez."
        else:  # la misma doble progresión: al tope del rango en todas las series y, recién ahí, un rango más alto
            reserves = [rir(s, usual) for s in last.sets if s.reps and s.set_type != "dropset"]
            action, done = "reps", min(reps) >= high
            if done:
                low, high = _climbed(low, high, reps)
            targets = _goals(reps, reserves, high, keep=True, spare=multi, again=resumed)
            series = "todas las series" if len(reps) > 1 else "la serie"
            why = (f"Llegaste al tope de tu rango en {series}: ahora la meta es {high}." if done else
                   f"Meta: {high} en {series}. La última vez hiciste {join_words([str(r) for r in reps])}.")
            if min(reps) >= 20:
                notes.append("Ya llegas a 20 por serie: agrégale peso o pasa a una variante más difícil para seguir "
                             "creciendo con menos repeticiones.")
    else:  # tiempo
        seconds = [s.duration_s for s in last.sets if s.duration_s]
        if not seconds:
            return None
        if paused or (ctx.ready and ready == "baja"):
            action = "retoma" if paused else "aguanta"
            clocks = [float(s) for s in seconds]
            why = "Repite los tiempos de la última vez."
        else:
            action, clocks, why = "tiempo", [max(s, min(math.ceil((s + 5) / 5) * 5, HOLD_MAX)) for s in seconds], "Suma 5 segundos por serie."
            if min(seconds) >= HOLD_MAX:
                action, why = "aguanta", "Repite los tiempos de la última vez."
                notes.append(f"Ya aguantas {gym.clock(min(seconds))} por serie: en vez de más tiempo, pasa a una variante más difícil.")
        targets = [(0, 0)] * len(clocks)
        low = high = 0

    if len(targets) < usual_sets and not eased_set:  # la última vez hiciste menos series de las que sueles
        targets = [*targets, *[targets[-1]] * (usual_sets - len(targets))]

    # cuántas series: las de la última vez, más o menos lo que pide la semana de ese músculo (dosis.py)
    free = kind != "tiempo" and not skipped and not eased_set and action not in ("retoma", "baja", "mas_ayuda", "aguanta") and len(targets) <= usual_sets
    if sets is not None and targets:
        targets = [*targets[:sets], *[targets[-1]] * (sets - len(targets))]
        extras, dropset = [], False
    if change < 0:
        targets = targets[:change]
        notes.append(f"Una serie menos: en esta sesión ya hay de sobra para {gym.muscle_label(muscle)}.")
    elif change > 0:
        targets = [*targets, *[targets[-1]] * change]
    if kind != "tiempo" and action not in ("retoma", "baja", "mas_ayuda", "aguanta"):
        more = "Dos series más" if change > 1 else "Una serie más"
        if status and status[0] == "estancado" and action in ("repite", "reps") and not (changed or climbing):
            recent_rpe = [s.rpe for x in hist[-STALL:] for s in x.sets if s.rpe is not None]
            if change > 0:
                notes.append(f"{more}: llevas {STALL} sesiones sin mejorar.")
            elif len(recent_rpe) >= 3 and median(recent_rpe) < 7.5:
                notes.append(f"Llevas {STALL} sesiones sin mejorar: termina las series más cerca del fallo "
                             f"(RPE 8–9); vienes en RPE {fmt(median(recent_rpe), 1)}.")
            elif (ready != "bien" or weekly > VOLUME_HIGH) and len(targets) > 2 and not change:
                targets = targets[:-1]
                notes.append(f"Llevas {STALL} sesiones sin mejorar y vienes con mucha carga: quita 1 serie por 1 o "
                             "2 semanas.")
            else:
                stuck = True
                alt = "10–15" if high <= 10 else "6–10"
                notes.append(f"Llevas {STALL} sesiones sin mejorar: " + (
                    "agrégale algo de peso o prueba unas semanas con una variante más difícil." if kind == "reps" and high > 12 else
                    "prueba unas semanas con una variante más fácil, para hacer más repeticiones, o con otro ejercicio parecido." if kind == "reps" else
                    f"prueba unas semanas con otro rango ({alt}) o con una variante del ejercicio."))
        elif change > 0:
            notes.append(f"{more}." if told else f"{more}: {week_text(group, weekly, ctx.goals)}.")

    if kind == "tiempo":
        plan = _clock_targets(clocks[:len(targets)])
    else:
        plan = _plan_text(kind, weight, targets, extras, dropset)
    if kind == "tiempo":
        series = [SetPlan("normal", s.weight_kg or None, None, int(t))
                  for s, t in zip([*last.sets, *[last.sets[-1]] * len(clocks)], clocks)]
    else:
        load_kg = weight if kind in ("peso", "asistido") else None
        series = [SetPlan("normal", load_kg, t) for t in targets]
        series += [SetPlan("normal", w, (r, r)) for w, r in extras if r]
        if dropset:  # los drop sets, como la última vez y en la misma proporción
            before = main_weight(last.sets, assisted=kind == "asistido") if load_kg else None
            ratio = load_kg / before if load_kg and before else 1.0
            for s in last.sets:
                if s.set_type == "dropset" and s.reps:
                    w = s.weight_kg or None
                    series.append(SetPlan("dropset", snap(w * ratio, w, grid, "nearest") if w and load_kg else w,
                                          (int(s.reps), int(s.reps))))
    if skipped:
        notes.insert(0, "La última vez no lo hiciste.")

    spark_points = []
    for x in hist:
        if kind == "peso":
            tops = [(e, s) for s in straight(x.sets) if (e := estimate(s.weight_kg or 0.0, s.reps or 0.0, rir(s, usual)))]
        else:
            tops = [(float((s.duration_s if kind == "tiempo" else s.reps) or 0), s) for s in x.sets]
        if tops:
            value, top = max(tops, key=lambda p: p[0])
            said = (f"{gym.kg(top.weight_kg or 0.0)} kg × {fmt(top.reps, 0)}" if kind == "peso" else
                    gym.clock(value) if kind == "tiempo" else f"{fmt(value, 0)} repeticiones")
            spark_points.append((x.day, value, said))
    seen = drift(points) if kind == "peso" else None
    seen = seen if seen and seen.error <= MAX_ERROR_LIFT else None
    best_value, best_text, best_now = None, "", False
    if kind == "peso":
        ranked = [(e, s, i) for i, x in enumerate(hist) for s in straight(x.sets)
                  if (e := estimate(s.weight_kg or 0.0, s.reps or 0.0, rir(s, usual)))]
        if ranked:
            best_value, top, where = max(ranked, key=lambda r: r[0])
            # si otra serie tuvo ese peso o más con esas repeticiones o más, tu récord es esa, aunque te costara más
            top, where = max(((s, i) for i, x in enumerate(hist) for s in straight(x.sets)
                              if (s.weight_kg or 0.0) >= (top.weight_kg or 0.0) and (s.reps or 0.0) >= (top.reps or 0.0)),
                             key=lambda r: (r[0].weight_kg or 0.0, r[0].reps or 0.0, -r[1]))
            best_text = f"{gym.kg(top.weight_kg or 0.0)} kg × {fmt(top.reps, 0)}"
            earlier = [e for e, _, i in ranked if i < len(hist) - 1]
            best_now = where == len(hist) - 1 and bool(earlier) and best_value > max(earlier) * 1.005
    return Advice(
        exercise=name, group=group, kind=kind, action=action, plan=plan, effort=_effort(action, multi),
        why=why, notes=tuple(notes), last=gym.sets_text(last.sets), last_day=last.day, sessions=len(hist),
        weight=weight, sets=len(targets), reps=((base, top_) if action in ("sube", "menos_ayuda") and (low, high) not in targets else (low, high)) if low else None, learned=learned,
        e1rm=all_points[-1][1] if kind == "peso" and all_points and all_points[-1][0] == last.day else None,
        change=seen.change if seen else None, way=seen.way if seen else "",
        status=status[0] if status and not (changed and status[0] == "estancado") else None,
        best=best_text, best_now=best_now, spark=tuple(spark_points[-12:]), skipped=skipped, measured=tuple(marks(hist, usual)) if kind == "peso" else (),
        rest=rest(name, muscle, targets) if kind != "tiempo" and len(targets) > 1 else 0,
        series=tuple(series), last_at=there if (there := ctx.history.gyms.get(last.routine, "")) != ctx.history.gyms.get(routine, "") else "",
        shared=ctx.history.place(ex, routine) if len(shared) > 1 else "",
        muscle=muscle, also=tuple(next((s.secondary for s in reversed(recent) if s.muscle == muscle), ())), free=free, stuck=stuck,
        scale=scale if kind == "peso" else 1.0, step=grid, before=tuple(t for s in last.sets if (t := gym.set_text(s))),
        sides=sides if kind == "peso" else 1, hands=equip == "dumbbell",
    )


LIGHT = 0.9  # en una semana de descarga: cerca de un 10% menos de peso


def lighten(x: Advice) -> Advice:
    """El mismo ejercicio en una semana de descarga: la mitad de las series, algo menos de peso y lejos del fallo."""
    if x.skipped or not x.series:
        return x
    n = max(math.ceil(len([s for s in x.series if s.kind == "normal"]) / 2), 1)
    weight = snap(x.weight * LIGHT, x.weight, x.step, "down") if x.kind == "peso" and x.weight else x.weight
    weight = weight if weight and weight > 0 else x.weight
    series = tuple(replace(s, weight=weight if x.kind == "peso" else s.weight) for s in x.series if s.kind == "normal")[:n]
    plan = (_clock_targets([s.seconds or 0 for s in series]) if x.kind == "tiempo" else
            _plan_text(x.kind, weight, [s.reps or (0, 0) for s in series], (), False) if x.weight or x.kind == "reps" else
            _reps_text([s.reps or (0, 0) for s in series]))
    return replace(x, action="descarga", plan=plan, series=series, sets=n, weight=weight, effort="RPE 6 · lejos del fallo", stuck=False,
                   scale=x.scale * (weight / x.weight if weight and x.weight else 1.0),
                   why="Semana de descarga: menos series y menos peso para soltar el cansancio. La próxima semana vuelves a lo normal.", notes=())


def _exercises_of(order: Sequence[Sequence[str]], keep: Collection[str] = ()) -> list[tuple[str, bool]]:
    """Los ejercicios de la rutina: los de la última vez, en su orden, y los que sueles hacer y esa vez no. ``keep``: los que siguen siendo de
    la rutina aunque lleves varias sesiones sin hacerlos (los que pausaste por una molestia)."""
    last = list(order[-1])
    before = order[-4:-1]
    usual = [k for k in dict.fromkeys(k for s in before for k in s)
             if k not in last and sum(1 for s in before if k in s) >= 2]
    usual += [k for k in dict.fromkeys(k for s in order[-13:-1] for k in s) if k in keep and k not in last and k not in usual]
    return [(k, False) for k in last] + [(k, True) for k in usual]


def item(x: Advice) -> dosis.Item:
    return dosis.Item(gym.plain(x.exercise) or x.exercise, x.muscle, x.also, len(x.series), x.free, x.stuck)


def _first(advice: Sequence[Advice], weekly: Mapping[str, float], goals: Mapping[str, float] | None = None) -> list[Advice]:
    """Adelanta el músculo que va muy bajo en su semana, si iba después de uno que ya llegó a su meta."""
    found = dosis.ahead([x.group for x in advice if not x.skipped], weekly, goals)
    if not found or not dosis.goal_of(found[0], goals):  # un músculo que no te interesa no se adelanta
        return list(advice)
    late, done = found
    moved = [x for x in advice if x.group == late and not x.skipped]
    moved[0] = replace(moved[0], notes=(f"Va antes: {week_text(late, weekly.get(late, 0.0), goals)}.", *moved[0].notes))
    keys = {x.exercise for x in moved}
    rest_ = [x for x in advice if x.exercise not in keys]
    at = next(i for i, x in enumerate(rest_) if x.group == done)
    return [*rest_[:at], *moved, *rest_[at:]]


def known(ctx: Context, routine: str) -> dict[str, str]:
    """Los ejercicios que has hecho en ese gimnasio en los últimos 6 meses -> la rutina donde los hiciste la última vez.

    Solo los de ese gimnasio: en otro no se sabe si está la máquina ni cuánto pesa. Si tienes varios gimnasios y el nombre de
    la rutina no dice cuál, no hay cómo saberlo."""
    h = ctx.history
    if h.gyms and routine not in h.gyms:
        return {}
    return known_at(ctx, h.gyms.get(routine, ""))


def known_at(ctx: Context, place: str, days: int = ROUTINE_DAYS) -> dict[str, str]:
    """Lo mismo, por el nombre del gimnasio («» si tus rutinas no dicen ninguno)."""
    h, place = ctx.history, gym.plain(place)
    if (place, days) in ctx.at:
        return ctx.at[place, days]
    here = {r for r in h.workouts if gym.plain(h.gyms.get(r, "")) == place}
    found = {}
    for ex, per in h.exercises.items():
        there = [(x[-1].order, r) for r, x in per.items()
                 if x and r in here and (ctx.today - x[-1].day).days <= days]
        if there:
            found[ex] = max(there)[1]
    ctx.at[place, days] = found
    return found


def extra(ctx: Context, routine: str, ex: str, sets: int) -> Advice | None:
    """Un ejercicio que no es de esa rutina, pero que ya haces en ese gimnasio: con el peso que te toca y esas series."""
    source = known(ctx, routine).get(ex)
    if not source:
        return None
    key = (ex, source, sets)
    if key not in ctx.more:
        ctx.more[key] = _advise(ex, source, ctx, sets=sets)
    return ctx.more[key]


def _minutes(done: Sequence[gym.GymWorkout], advice: Sequence[Advice]) -> float:
    """Lo que suele durar, más o menos lo que cambian las series de hoy."""
    usual = median(sum(1 for s in w.sets if s.working) for w in done)
    return float(median(w.minutes for w in done)) + (sum(len(x.series) for x in advice if not x.skipped) - usual) * gym.MINUTES_PER_SET


def plans(workouts: Sequence[gym.GymWorkout], today: date, ready: Readiness | None = None, *,
          only: str | None = None, same: Same | None = None, goals: Mapping[str, float] | None = None,
          loads: Any = None, keep: Collection[str] = (), aims: Mapping[str, tuple[int, int]] | None = None,
          out: Collection[date] = (), real: Sequence[gym.GymWorkout] = (), careful: Collection[str] = ()) -> list[RoutinePlan]:
    """Tu próxima sesión de cada rutina que hiciste en los últimos 6 meses, de la más reciente a la más antigua.

    ``only``: solo esa rutina. ``goals``: la meta semanal de cada músculo según cómo va (avance.py). ``aims``: el rango de un ejercicio,
    si no es el de tus últimas sesiones (fuerza.py). ``out``: las semanas que no están en ``workouts`` a propósito; ``real``, con ellas (context)."""
    aims = aims or {}
    ctx = context(workouts, today, ready, same, loads, goals, out, real, careful)
    h = ctx.history
    made = []
    for routine, done in h.workouts.items():
        if only is not None and routine != only:
            continue
        last_day = date.fromisoformat(done[-1].date)
        if (today - last_day).days > ROUTINE_DAYS or not h.order[routine]:
            continue
        found = [(ex, skipped, x) for ex, skipped in _exercises_of(h.order[routine], keep)
                 if (x := _advise(ex, routine, ctx, skipped=skipped, aim=aims.get(ex)))]
        if not found:
            continue
        change = dosis.changes([item(x) for _, skipped, x in found if not skipped], ctx.weekly, ctx.often, rested=not (ready and ready.level == "baja"),
                               goals=goals)
        advice: list[Advice] = []
        raised: set[str] = set()
        for ex, skipped, x in found:
            if n := change.get(item(x).key, 0):
                x = _advise(ex, routine, ctx, skipped=skipped, change=n, told=x.group in raised, aim=aims.get(ex)) or x
                raised.update([x.group] if n > 0 else [])
            advice.append(x)
        advice = _first(advice, ctx.weekly, goals)
        days = sorted({date.fromisoformat(w.date) for w in done if (today - date.fromisoformat(w.date)).days
                       <= ROUTINE_DAYS})
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        trained, by_muscle = dosis.totals([item(x) for x in advice if not x.skipped])
        muscles = tuple(sorted(((g, v, ctx.weekly.get(g, 0.0)) for g, v in trained.items() if g != "otros"),
                               key=lambda m: -m[1]))
        made.append(RoutinePlan(
            key=routine, title=h.titles[routine], sessions=len(done), last=last_day,
            every=float(median(gaps)) if len(gaps) >= 2 else None,
            minutes=_minutes(done[-5:], advice), exercises=tuple(advice), muscles=muscles,
            load=tuple(sorted(by_muscle.items(), key=lambda m: -m[1]))))
    made.sort(key=lambda p: p.last, reverse=True)
    return made[:MAX_ROUTINES]
