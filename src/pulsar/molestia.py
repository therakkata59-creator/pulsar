# Escrito por Matías Hernán
"""«Tengo una molestia»: seguir entrenando mientras una zona se recupera, y volver a tu peso de a poco.

Dices dónde te molesta, de qué lado y cuánto, de 0 a 10. Los ejercicios que cargan esa zona bajan de peso y los demás siguen igual, en Pulsar y en
la rutina que va a Hevy. Después de cada sesión dices cuánto molestó y, a la mañana siguiente, cómo amaneció. Con eso se sube, se queda o se baja un paso:

* Sube: dos sesiones seguidas con 3 o menos, sin amanecer peor.
* Se queda: 4 o 5, o todavía no son dos.
* Baja: 6 o más, o amaneciste peor. Bajo el primer paso, la zona descansa hasta que moleste 5 o menos.

Entrenar con algo de dolor, vigilándolo, sale de los estudios (Silbernagel y cols., 2007; Tran y cols., 2025). Los pasos de 50 a 100%, no: son una regla
de Pulsar, y así se dice en «Cómo se calcula». No es un diagnóstico, y siempre decides tú: cada ejercicio se puede dejar igual o pausar, y el paso se cambia a mano.

Mientras cuidas la zona, lo que levantas ahí no cuenta para tu fuerza (``mark`` lo señala y progresion.history lo salta): bajar a propósito no es perderla,
y al volver se parte de tu peso de antes.

Las zonas, las respuestas y la regla para subir o bajar sirven igual al correr: trote.py las usa con sus propios pasos, de trote y caminata.
Un resfrío también se dice aquí, pero es de todo el cuerpo y tiene sus propias reglas: resfrio.py.
Si lo que duele hace meses es el tendón de la rodilla, los pasos son otros: el plan de 4 etapas de tendon.py.
En la rodilla se dice además en qué punto duele, y de ahí sale qué baja, hasta dónde doblarla y qué sumar: rodilla.py.
"""

from __future__ import annotations

import html
import json
import math
import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from . import db, gym, progresion, resfrio, rodilla, tendon
from .formats import WEEKDAYS, fmt_short
from .memoria import once

if TYPE_CHECKING:
    from .analysis import Analysis

KEY = "molestia_gimnasio"  # en la tabla meta
BAD = "No se entendió. Recarga la página."
STEPS = (0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)  # paso -> parte de tu peso; 0: esa zona descansa
LAST = len(STEPS) - 1
EASY, MOST = 3, 5  # hasta aquí se sube; hasta aquí se entrena
GOOD = 2  # sesiones buenas seguidas para subir un paso
ASK_DAYS, MORNING_DAYS = 4, 2  # hasta cuántos días después se pregunta por la sesión y por la mañana
LIGHT = 0.95  # bajo esta parte de lo que levantabas, la sesión fue más liviana
JUMP = 1.25  # si nunca lo hiciste sin cuidarte, no se sube más que esto de una vez
CALM_RPE = 7.0  # el esfuerzo que se pide al cuidar una zona: con él se leen esas series si no anotaste el RPE
SLOW_DAYS = 14  # sin avanzar en este tiempo, conviene consultar
KEEP, ENTRIES = 10, 150
BACK_DAYS = 28  # lo que se siguen recordando los ejercicios que pausaste
SIDES = ("izquierda", "derecha", "ambas")
HOWS = ("poco", "golpe")
CARE, SAME, OFF = "cuidar", "igual", "pausa"
MORNINGS = {"mejor": "Mejor", "igual": "Igual", "peor": "Peor"}
SIGNS = "está hinchada, no puedes apoyar el peso o mover la zona, sentiste un crujido, se traba o tienes hormigueo o adormecimiento"

_LEGS = ("squat", "sentadilla", "lunge", "zancada", "estocada", "leg press", "press piernas", "prensa pierna", "step up", "hack")
_HINGE = ("deadlift", "peso muerto", "good morning", "buenos dias", "hip thrust", "kettlebell swing")
_JUMPS = ("jump", "salto")


@dataclass(frozen=True)
class Zone:
    label: str
    the: str  # «la rodilla»
    many: str  # «rodillas»; vacío si no tiene lados
    limb: str  # «la pierna»: con la que se entrena el lado sano
    muscles: frozenset[str]  # los de Hevy: si es el principal de un ejercicio, ese ejercicio carga la zona
    words: tuple[str, ...]  # otros que también la cargan, por su nombre
    spots: tuple[tuple[str, int, int], ...]  # dónde queda en la silueta (cuerpo.py): vista, a cuánto del centro y altura
    groups: tuple[str, ...] = ()  # los músculos a los que no se les piden más series mientras tanto
    easy: int = EASY  # hasta aquí se sube de paso
    most: int = MOST  # hasta aquí se entrena
    calm: int = 1  # si descansa, cuántos días seguidos sin molestar para volver


def _zone(label: str, the: str, many: str, limb: str, muscles: str, words: Iterable[str], *spots: tuple[str, int, int], groups: tuple[str, ...] | None = None) -> Zone:
    found = frozenset(muscles.split())
    return Zone(label, the, many, limb, found, tuple(words), spots, tuple(sorted({gym.group_of(m) for m in found} - {"otros"})) if groups is None else groups)


ZONES: dict[str, Zone] = {
    "cuello": _zone("Cuello", "el cuello", "", "", "neck traps", ("overhead press", "shoulder press", "press hombro", "military", "militar", "tras nuca", "behind neck"),
                    ("f", 0, 52), ("b", 0, 52), groups=()),
    "hombro": _zone("Hombro", "el hombro", "hombros", "el brazo", "shoulders chest", ("dip", "fondo", "push up", "pullover", "upright row", "remo menton", "snatch"), ("f", 46, 84), ("b", 46, 84)),
    "codo": _zone("Codo", "el codo", "codos", "el brazo", "biceps triceps forearms", ("chin up", "pull up", "dominada", "dip", "fondo", "push up", "close grip bench"), ("f", 60, 146), ("b", 60, 146)),
    "muneca": _zone("Muñeca o mano", "la muñeca", "muñecas", "el brazo", "forearms", ("barbell curl", "curl barra", "push up", "bench press barbell", "press banca barra", "overhead press barbell", "clean", "snatch", "front squat"),
                    ("f", 74, 206), ("b", 74, 206)),
    "espalda": _zone("Espalda alta", "la espalda alta", "", "", "upper_back lats traps", ("deadlift", "peso muerto", "pull up", "chin up", "dominada"), ("b", 0, 108)),
    "lumbar": _zone("Espalda baja", "la espalda baja", "", "", "lower_back",
                    (*_HINGE, "bent over row", "remo inclinado", "remo barra", "remo en t", "t bar", "squat barbell", "sentadilla barra", "squat smith", "sentadilla smith", "back extension", "extension espalda",
                     "hiperextension", "russian twist", "giro ruso", "sit up"), ("b", 0, 174), groups=()),
    "cadera": _zone("Cadera o ingle", "la cadera", "caderas", "la pierna", "glutes adductors abductors", (*_LEGS, *_HINGE, "leg raise", "elevacion piernas"), ("f", 27, 198), ("b", 30, 204)),
    "muslo": _zone("Muslo, por delante", "el muslo", "muslos", "la pierna", "quadriceps", _LEGS, ("f", 26, 240)),
    "isquios": _zone("Muslo, por detrás", "el muslo", "muslos", "la pierna", "hamstrings", (*_HINGE, "back extension", "extension espalda", "hiperextension", "lunge", "zancada", "estocada"), ("b", 25, 246)),
    "rodilla": _zone("Rodilla", "la rodilla", "rodillas", "la pierna", "quadriceps", (*_LEGS, *_JUMPS), ("f", 23, 291), ("b", 23, 291)),
    "pantorrilla": _zone("Pantorrilla o talón", "la pantorrilla", "pantorrillas", "la pierna", "calves", _JUMPS, ("f", 25, 332), ("b", 25, 332)),
    "tobillo": _zone("Tobillo o pie", "el tobillo", "tobillos", "la pierna", "calves", ("squat", "sentadilla", "lunge", "zancada", "estocada", "step up", *_JUMPS), ("f", 24, 384), ("b", 24, 384)),
}

# Solo al correr (trote.py). En la canilla puede haber una lesión del hueso, y ahí no se corre con dolor: se vuelve tras 5 días sin él y sin que
# aparezca (Warden y cols., 2021). El 1 de 10 es el margen que deja Pulsar.
RUN_ONLY = {"canilla": replace(_zone("Canilla", "la canilla", "canillas", "la pierna", "", (), ("f", 25, 332), groups=()), easy=1, most=3, calm=5)}


@lru_cache(maxsize=64)
def _with_spots(z: Zone, spots: tuple[str, ...]) -> Zone:
    """La rodilla, con lo que además la carga en los puntos donde duele."""
    more = [rodilla.SPOTS[k] for k in spots]
    muscles = {m for s in more for m in s.muscles}
    return replace(z, muscles=z.muscles | muscles, words=(*z.words, *(w for s in more for w in s.words)), groups=tuple(sorted({*z.groups, *(gym.group_of(m) for m in muscles)}))) if more else z


@lru_cache(maxsize=8192)
def loads(zone: str, exercise: str, muscle: str, spots: tuple[str, ...] = ()) -> bool:
    """¿Ese ejercicio carga la zona? Es una guía por músculo y por nombre: en la página se puede cambiar. ``spots``: en qué puntos duele la rodilla."""
    z, key = _with_spots(ZONES[zone], spots), gym.plain(exercise)
    if muscle == "cardio":
        return False
    return muscle in z.muscles or any(all(re.search(rf"\b{re.escape(part)}", key) for part in w.split()) for w in z.words)


# ------------------------------------------------------------------ lo que dijiste


@dataclass(frozen=True)
class Entry:
    """Lo que respondiste un día: por una sesión, por la zona en reposo o el paso que elegiste a mano."""

    day: date
    pain: int | None = None
    morning: str = ""
    resting: bool = False  # sin entrenar la zona: solo cuánto molesta ese día
    step: int | None = None
    test: int | None = None  # cuánto molestó la sentadilla a una pierna, para pasar de etapa (tendon.py)


@dataclass(frozen=True)
class Ache:
    zone: str
    side: str  # izquierda | derecha | ambas | «» si la zona no tiene lados
    start: date
    since: str  # cuándo partió tu último entrenamiento de antes: los que vienen después ya van con cuidado
    level: int
    how: str
    log: tuple[Entry, ...] = ()
    changes: Mapping[str, str] | None = None  # ejercicio -> cuidar | igual | pausa: lo que decidiste tú
    healthy: bool = False  # dos series más, solo con el lado sano
    end: date | None = None
    until: str = ""  # cuándo partió el último entrenamiento antes de cerrarla: los que vienen después ya van con tu peso
    plan: str = ""  # «tendon»: sigue las 4 etapas de tendon.py en vez de los 6 pasos
    jumps: bool = True  # si el plan incluye saltos
    spots: tuple[str, ...] = ()  # en qué puntos de la rodilla (rodilla.py)

    @property
    def info(self) -> Zone:
        return _with_spots(ZONES.get(self.zone) or RUN_ONLY[self.zone], self.spots)

    @property
    def rest_until(self) -> int:
        """Cuánto puede molestar para dejar de descansar."""
        z = self.info
        return z.most if z.calm == 1 else z.easy

    @property
    def plural(self) -> bool:
        return self.side == "ambas"

    @property
    def name(self) -> str:
        """«la rodilla izquierda», «los dos hombros»."""
        z, woman = self.info, self.info.the.startswith("la ")
        if not z.many or not self.side:
            return z.the
        if self.plural:
            return f"{'las' if woman else 'los'} dos {z.many}"
        return f"{z.the} {self.side if woman else self.side[:-1] + 'o'}"

    @property
    def other(self) -> str:
        """El lado sano: «la pierna derecha». Vacío si no hay uno."""
        if self.side not in SIDES[:2] or not self.info.limb:
            return ""
        side = SIDES[1 - SIDES.index(self.side)]
        return f"{self.info.limb} {side if self.info.limb.startswith('la ') else side[:-1] + 'o'}"

    @property
    def first(self) -> int:
        """El paso del que se parte: mientras más molesta, más abajo; si fue un golpe o un tirón, uno menos."""
        if self.plan:
            return tendon.first(self.level)
        if self.level > self.info.most:
            return 0
        return 1 if self.level > self.info.easy else 2 if self.how == "golpe" else 3

    @property
    def last(self) -> int:
        """El último paso: con tu peso de siempre."""
        return tendon.LAST if self.plan else LAST

    def busy(self, today: date) -> bool:
        """¿Todavía no vuelves a tu peso de siempre?"""
        return self.walk(today)[0] < self.last

    def walk(self, today: date, log: Sequence[Entry] | None = None) -> tuple[int, int]:
        """(en qué paso vas, cuántas sesiones buenas seguidas llevas ahí). La de hoy sube recién cuando se sabe cómo amaneciste."""
        if self.plan:
            at = tendon.follow(self, today, log)
            return at.step, at.good
        step, good, z = self.first, 0, self.info
        calm: date | None = None  # desde cuándo no molesta, mientras descansa
        for e in self.log if log is None else log:
            if e.step is not None:
                step, good, calm = e.step, 0, None
            elif e.resting:
                calm = None if e.pain is None or e.pain > self.rest_until else calm or e.day
                if step == 0 and calm is not None and (e.day - calm).days >= z.calm - 1:
                    step, good = 1, 0
            elif (e.pain or 0) > z.most or e.morning == "peor":
                step, good, calm = max(step - 1, 0), 0, None
            elif (e.pain or 0) > z.easy:
                good = 0
            elif e.morning or e.day < today:
                good += 1
                if good >= GOOD and step < LAST:
                    step, good = min(step + 1, LAST), 0
        return step, good

    def part(self, step: int) -> float:
        """Con qué parte de tu peso se entrena en ese paso."""
        return tendon.RUNGS[step].part if self.plan else STEPS[step]

    def share(self, step: int, exercise: str) -> float:
        """Lo mismo, para un ejercicio: con dolor por fuera de la rodilla, lo de dos piernas baja menos."""
        return self.part(step) if self.plan else rodilla.share(self.spots, exercise, step, STEPS)

    def step_on(self, day: date) -> int:
        """El paso con que entrenaste ese día: el de antes de lo que respondiste por esa sesión."""
        return self.walk(day, [e for e in self.log if e.day < day or e.resting and e.day == day])[0]

    def done(self, today: date) -> bool:
        """Ya hiciste dos sesiones buenas con tu peso de siempre."""
        if self.plan:
            return tendon.done(self, today)
        step, good = self.walk(today)
        return step == LAST and good >= GOOD

    def slow(self, today: date) -> bool:
        """¿Más de dos semanas respondiendo y sin subir?"""
        if self.plan:
            return tendon.slow(self, today)
        return (today - self.start).days >= SLOW_DAYS and sum(e.pain is not None for e in self.log) >= GOOD and self.walk(today)[0] <= max(self.first, 1)

    def how_is(self, exercise: str, muscle: str) -> str:
        """Qué se hace con un ejercicio: lo que decidiste o, si no dijiste nada, cuidarlo si carga la zona. Vacío: no tiene que ver."""
        said = (self.changes or {}).get(_key(exercise), "")
        return said or (CARE if loads(self.zone, exercise, muscle, self.spots) else "")


def _entry(value: Any, last: int = LAST) -> Entry | None:
    try:
        day, pain, step, test = date.fromisoformat(str(value["dia"])), value.get("dolor"), value.get("paso"), value.get("prueba")
        if any(x is not None and (isinstance(x, bool) or not isinstance(x, int) or not 0 <= x <= top) for x, top in ((pain, 10), (step, last), (test, 10))) or pain is None and step is None and test is None:
            return None
        return Entry(day, pain, value["manana"] if value.get("manana") in MORNINGS else "", value.get("reposo") is True, step, test)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def read(value: Any, zones: Mapping[str, Zone] = ZONES) -> Ache | None:
    """Una molestia guardada. None si se dañó."""
    try:
        zone, side = value["zona"], value.get("lado") or ""
        if zone not in zones or side not in (*SIDES, "") or value.get("como") not in HOWS:
            return None
        changes = {str(k): v for k, v in (value.get("cambios") or {}).items() if v in (CARE, SAME, OFF)}
        spots = rodilla.read(value.get("punto")) if zone == rodilla.ZONE else ()
        end, plan = value.get("fin"), value.get("plan") if value.get("plan") == tendon.NAME and zone == tendon.ZONE and rodilla.tendon(spots) else ""
        return Ache(zone, side if zones[zone].many else "", date.fromisoformat(value["inicio"]), str(value.get("desde") or ""), min(max(int(value["nivel"]), 0), 10), value["como"],
                    tuple(sorted((e for x in value.get("registros") or [] if (e := _entry(x, tendon.LAST if plan else LAST))), key=lambda e: e.day)), changes, value.get("sano") is True and not plan,
                    date.fromisoformat(end) if end else None, str(value.get("hasta") or ""), plan, value.get("saltos") is not False, spots)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def current(a: Analysis) -> Ache | None:
    return read(a.ache.get("actual")) if a.ache.get("actual") else None


def _every(saved: Mapping[str, Any]) -> list[Ache]:
    past = saved.get("hechas")
    return [x for v in (*(past if isinstance(past, list) else []), saved.get("actual")) if v and (x := read(v))]


def during(a: Analysis, start: date, end: date) -> list[Ache]:
    """Las zonas que cuidabas en esos días."""
    return [x for x in _every(a.ache) if x.start <= end and (x.end is None or x.end >= start)]


def groups(a: Analysis) -> frozenset[str]:
    """Los músculos a los que no se les piden más series mientras los cuidas."""
    x = current(a)
    return frozenset(x.info.groups) if x and x.busy(a.today.date) else frozenset()


def saved(conn: sqlite3.Connection, key: str = KEY) -> dict[str, Any]:
    try:
        value = json.loads(db.get_meta(conn, key) or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


# ------------------------------------------------------------------ guardar


def save(conn: sqlite3.Connection, value: Any, today: date) -> str:
    """Un cambio y qué decir. ValueError, con un mensaje para mostrar, si no se puede."""
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    now = saved(conn)
    if "resfrio" in value:
        fresh, said = resfrio.change(now, value["resfrio"], today, _latest(conn))
        _store(conn, fresh)
        return said
    cold = resfrio.kept(now)
    past = [x for x in now.get("hechas") or [] if read(x)] if isinstance(now.get("hechas"), list) else []
    if "empezar" in value:
        if read(now.get("actual")):
            raise ValueError("Ya estás cuidando una zona. Ciérrala antes de empezar con otra.")
        made = begin(value["empezar"], today, _latest(conn))
        if value["empezar"].get("plan") == tendon.NAME:
            made = _with_plan(made)
        _store(conn, {**cold, "actual": made, "hechas": past[-KEEP:]})
        return _started(read(made))
    going, x = now.get("actual"), read(now.get("actual"))
    if x is None:
        raise ValueError("Esa molestia ya está cerrada. Recarga la página.")
    if "punto" in value and "plan" not in value:
        _spots(x.zone, value["punto"])
        if not x.plan or rodilla.tendon(value["punto"]):
            _store(conn, {**cold, "actual": {**going, "punto": value["punto"]}, "hechas": past[-KEEP:]})
            return SPOT_SAID
        value = {**value, "plan": ""}  # ya no es el tendón: las etapas no van
    if "plan" in value:  # se guarda lo que llevabas y se parte de nuevo, con las otras reglas
        if value["plan"] not in (tendon.NAME, ""):
            raise ValueError(BAD)
        spots = _spots(x.zone, value["punto"]) if "punto" in value else {"punto": list(x.spots)} if x.spots else {}
        told = next((e.pain for e in reversed(x.log) if e.pain is not None), x.level)
        made = {"zona": x.zone, "lado": x.side, "inicio": today.isoformat(), "desde": _latest(conn), "nivel": told, "como": x.how, "registros": [], "cambios": dict(x.changes or {}), **spots}
        made = _with_plan(made) if value["plan"] else made
        _store(conn, {**cold, "actual": made, "hechas": [*past, {**going, "fin": today.isoformat(), "hasta": _latest(conn)}][-KEEP:]})
        return _started(read(made))
    fresh, said = _change(dict(going), x, value, today)
    x = read(fresh)
    if value.get("fin") is True or ("dolor" in value or "manana" in value) and x.done(today):
        fresh |= {"fin": today.isoformat(), "hasta": _latest(conn)}
        _store(conn, {**cold, "hechas": [*past, fresh][-KEEP:]})
        return f"Listo: con {x.name} vuelves a tu peso de siempre."
    _store(conn, {**cold, "actual": fresh, "hechas": past[-KEEP:]})
    before, after = read(going).walk(today)[0], x.walk(today)[0]
    if x.plan:
        if "prueba" in value and after == before:
            return "Anotado. La repites en una semana: por ahora sigues en esta etapa."
        return tendon.moved(before, after) if after != before and "paso" not in value and "saltos" not in value else said
    if after != before and "paso" not in value:
        return ("Mejor descansa la zona hasta que moleste 5 o menos." if after == 0 else f"{'Subes' if after > before else 'Bajas'} al paso {after}: {_pct(after)} de tu peso.")
    return said


def _with_plan(made: Mapping[str, Any]) -> dict[str, Any]:
    if made["zona"] != tendon.ZONE or made["como"] != HOWS[0] or not rodilla.tendon(made.get("punto") or ()):
        raise ValueError("El plan por etapas es para un tendón de la rodilla que duele hace tiempo, no para un golpe.")
    return {**made, "plan": tendon.NAME}


SPOT_SAID = "Listo: ajusté tu rutina a donde duele."


def _spots(zone: str, value: Any) -> dict[str, list[str]]:
    """En qué puntos de la rodilla duele, para guardarlo."""
    if zone != rodilla.ZONE or not rodilla.valid(value):
        raise ValueError(BAD)
    return {"punto": list(rodilla.read(value))}


def _started(x: Ache) -> str:
    if x.first == 0:
        return f"Listo: descansas {x.name}."
    return f"Listo: {x.name} {'parten' if x.plural else 'parte'} en la etapa {tendon.RUNGS[x.first].stage} de 4, con {tendon.said(tendon.RUNGS[x.first])}." if x.plan else f"Listo: cuido {x.name}."


def _store(conn: sqlite3.Connection, value: Mapping[str, Any], key: str = KEY) -> None:
    with conn:
        db.set_meta(conn, key, json.dumps(value, ensure_ascii=False))


def _latest(conn: sqlite3.Connection) -> str:
    return max((w.start.isoformat() for w in gym.load_workouts(conn)), default="")


def _level(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 10:
        raise ValueError(BAD)
    return value


def begin(value: Any, today: date, latest: str, zones: Mapping[str, Zone] = ZONES) -> dict[str, Any]:
    """Una molestia nueva. ``latest``: cuándo partió tu último entrenamiento, que todavía fue sin cuidarte."""
    if not isinstance(value, Mapping) or value.get("zona") not in zones or value.get("como") not in HOWS:
        raise ValueError(BAD)
    side = value.get("lado") if zones[value["zona"]].many else ""
    if side not in SIDES and zones[value["zona"]].many:
        raise ValueError("Falta decir de qué lado.")
    return {"zona": value["zona"], "lado": side, "inicio": today.isoformat(), "desde": latest, "nivel": _level(value.get("dolor")), "como": value["como"], "registros": [], **(_spots(value["zona"], value["punto"]) if "punto" in value else {})}


def _change(fresh: dict[str, Any], x: Ache, value: Mapping[str, Any], today: date) -> tuple[dict[str, Any], str]:
    if value.get("fin") is True:
        return fresh, ""
    if isinstance(value.get("sano"), bool):
        return {**fresh, "sano": value["sano"]}, "Listo: sumé 2 series con el lado sano." if value["sano"] else "Listo: las quité."
    if x.plan and isinstance(value.get("saltos"), bool):
        return {**fresh, "saltos": value["saltos"]}, "Listo: vuelven los saltos." if value["saltos"] else "Listo: el plan sigue sin saltos."
    if isinstance(value.get("cambio"), Mapping):
        key, how = value["cambio"].get("ejercicio"), value["cambio"].get("como")
        if not isinstance(key, str) or not 0 < len(key) <= 200 or how not in (CARE, SAME, OFF):
            raise ValueError(BAD)
        return {**fresh, "cambios": {**dict(list((fresh.get("cambios") or {}).items())[-99:]), key: how}}, {CARE: "Listo: ese va lento." if x.plan else "Listo: ese baja de peso.", SAME: "Listo: ese queda como siempre.", OFF: "Listo: ese queda en pausa."}[how]
    return heard(fresh, x, value, today, lambda step: f"con el {_pct(step)} de tu peso")


def _step_named(x: Ache, step: int, named: Callable[[int], str]) -> str:
    if step == 0:
        return "Listo: la zona descansa."
    return f"Listo: vas en la etapa {tendon.RUNGS[step].stage}, {tendon.said(tendon.RUNGS[step])}." if x.plan else f"Listo: vas en el paso {step}, {named(step)}."


def heard(fresh: dict[str, Any], x: Ache, value: Mapping[str, Any], today: date, named: Callable[[int], str]) -> tuple[dict[str, Any], str]:
    """Lo que respondiste (cuánto molestó, cómo amaneció, cuánto molesta hoy) o el paso que elegiste. ``named``: cómo se dice un paso."""
    log = [dict(e) for e in fresh.get("registros") or [] if _entry(e, x.last)]
    if "paso" in value:
        step = _level(value["paso"])
        if not 0 <= step <= x.last:
            raise ValueError(BAD)
        return {**fresh, "registros": _put(log, {"dia": today.isoformat(), "paso": step})}, _step_named(x, step, named)
    if "prueba" in value and x.plan:
        if not tendon.follow(x, today, [e for e in x.log if e.test is None or e.day != today]).due:  # el mismo día se puede corregir
            raise ValueError("Todavía no toca la prueba. Recarga la página.")
        return {**fresh, "registros": _put(log, {"dia": today.isoformat(), "prueba": _level(value["prueba"])})}, ""
    if "hoy" in value:
        return {**fresh, "registros": _put(log, {"dia": today.isoformat(), "dolor": _level(value["hoy"]), "reposo": True})}, "Anotado. Te vuelvo a preguntar mañana."
    for kind in ("dolor", "manana"):
        if isinstance(value.get(kind), Mapping):
            try:
                day = date.fromisoformat(str(value[kind].get("dia")))
            except ValueError:
                raise ValueError(BAD) from None
            if not x.start <= day <= today + timedelta(days=1):  # el teléfono puede ir un rato adelante del servidor
                raise ValueError(BAD)
            old = next((e for e in log if e["dia"] == day.isoformat() and "dolor" in e and not e.get("reposo")), None)
            if kind == "dolor":
                return {**fresh, "registros": _put(log, {**(old or {"dia": day.isoformat()}), "dolor": _level(value[kind].get("nivel"))})}, "Anotado."
            if old is None or value[kind].get("como") not in MORNINGS:
                raise ValueError(BAD)
            return {**fresh, "registros": _put(log, {**old, "manana": value[kind]["como"]})}, "Anotado."
    raise ValueError(BAD)


def _put(log: list[dict[str, Any]], entry: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Una respuesta por día y por tipo: la última reemplaza a la anterior."""
    def kind(e: Mapping[str, Any]) -> tuple[Any, ...]:
        return e["dia"], "paso" in e, "prueba" in e, e.get("reposo") is True

    if "dolor" in entry and any(kind(e) == kind(entry) for e in log):  # corregir no la mueve: si después cambiaste de paso a mano, eso sigue mandando
        return [dict(entry) if kind(e) == kind(entry) else e for e in log]
    return sorted([*(e for e in log if kind(e) != kind(entry)), dict(entry)], key=lambda e: e["dia"])[-ENTRIES:]


# ------------------------------------------------------------------ tus entrenamientos y tu rutina


def _key(name: str) -> str:
    return gym.plain(name) or name


def _by_exercise(w: gym.GymWorkout) -> dict[str, list[gym.GymSet]]:
    found: dict[str, list[gym.GymSet]] = {}
    for s in w.sets:
        if s.working:
            found.setdefault(_key(s.exercise), []).append(s)
    return found


def _places(workouts: Iterable[gym.GymWorkout]) -> dict[str, str]:
    titles = {w.title: " ".join(w.title.split()) for w in workouts}
    known = gym.places(titles.values())
    return {t: known.get(clean, "") for t, clean in titles.items()}


def _top(sets: Sequence[gym.GymSet]) -> float | None:
    """El peso más alto de un ejercicio ese día. None si no se mide en kilos levantados: con ayuda, más peso es más fácil."""
    return max((s.weight_kg for s in sets if s.weight_kg), default=None) if progresion._kind(sets, sets[0].exercise) == "peso" else None


def mark(workouts: Sequence[gym.GymWorkout], value: Mapping[str, Any]) -> list[gym.GymWorkout]:
    """Señala las series que hiciste más livianas por cuidar una zona o por un resfrío: no dicen nada de tu fuerza. Si igual levantaste lo de siempre, esa sesión cuenta."""
    aches, colds = _every(value), resfrio.every(value)
    if not aches and not colds:
        return list(workouts)
    out, places = [], _places(workouts)
    usual: dict[tuple[str, str], float] = {}  # lo que levantabas ahí la última vez sin cuidarte
    for w in workouts:
        day, light = date.fromisoformat(w.date), set()
        here = [x for x in aches if w.start.isoformat() > x.since and x.start <= day + timedelta(days=1) and (x.end is None or w.start.isoformat() <= x.until) and (x.plan or x.step_on(day) < LAST)]
        ill = any(x.during(w.start.isoformat(), day) for x in colds)
        done = _by_exercise(w)
        slowly = {k for x in here if x.plan for k in _slow_ones(x, x.step_on(day), [(k, s[0].exercise, s[0].muscle, progresion._kind(s, s[0].exercise)) for k, s in done.items()])}  # con el plan de tendón, lo lento nunca es tu fuerza
        for key, sets in done.items():
            top, before = _top(sets), usual.get((key, places[w.title]))
            if key in slowly or (ill and sets[0].muscle != "cardio" or any(x.how_is(sets[0].exercise, sets[0].muscle) in (CARE, OFF) for x in here)) and (top is None or before is None or top < before * LIGHT):
                light.add(key)
            elif top:
                usual[key, places[w.title]] = top
        out.append(replace(w, sets=tuple(replace(s, cared=True) if s.working and _key(s.exercise) in light else s for s in w.sets)) if light else w)
    return out


def _slow_ones(x: Ache, step: int, found: Iterable[tuple[str, str, str, str]]) -> frozenset[str]:
    """Con el plan de tendón, los que van lentos de una sesión. ``found``: (clave, nombre, músculo, tipo) de cada ejercicio."""
    return tendon.pick([(k, muscle, kind) for k, name, muscle, kind in found if x.how_is(name, muscle) == CARE and muscle != "calves"], tendon.RUNGS[step], x.changes) if step else frozenset()


def remember(a: Analysis, day: date | None = None) -> frozenset[str]:
    """Los ejercicios que siguen siendo de tu rutina aunque lleves semanas sin hacerlos: los que cargan la zona que cuidas o que cuidaste hace poco (hoy, o ese día)."""
    day = day or a.today.date
    found = [x for x in _every(a.ache) if x.start <= day + timedelta(days=1) and (x.end is None or (day - x.end).days <= BACK_DAYS)]
    return frozenset(_key(s.exercise) for x in found for w in a.gym if w.start.isoformat() <= x.since for s in w.sets if s.working and x.how_is(s.exercise, s.muscle) in (CARE, OFF))


def minded(a: Analysis, w: gym.GymWorkout, exercise: str, muscle: str) -> bool:
    """¿Estabas cuidando ese ejercicio ese día, por una molestia o un resfrío? Aunque el peso ya fuera casi el tuyo."""
    day, start = date.fromisoformat(w.date), w.start.isoformat()
    return (any(x.during(start, day) for x in resfrio.every(a.ache)) or
            any(start > x.since and (x.end is None or start <= x.until) and x.how_is(exercise, muscle) in (CARE, OFF) for x in during(a, day, day)))


def why_light(a: Analysis, w: gym.GymWorkout) -> str:
    """Por qué no se compara un ejercicio que hiciste cuidándote."""
    planned = any(x.plan and w.start.isoformat() > x.since and (x.end is None or w.start.isoformat() <= x.until) for x in _every(a.ache))
    return "Del plan para tu rodilla" if planned else "Más liviano, para cuidarte"


def _pct(step: int) -> str:
    return f"{round(STEPS[step] * 100)}%"


def _range(reps: tuple[int, int], part: float) -> tuple[int, int]:
    """Con poco peso, más repeticiones; cerca del tuyo, tu rango."""
    low, high = reps
    if part <= 0.6:
        return max(low, 15), max(low, 15) + 5
    return (max(low, 12), max(low, 12) + 3) if part <= 0.7 else (low, high)


def _less(weight: float, base: float, step: float) -> float:
    """El peso que existe justo por debajo de ese. Nunca más que el tuyo ni cero."""
    found = progresion.snap(weight, base, step, "down")
    return min(found if found > 0 else round(weight * 2) / 2 or weight, base)


def _grown(done: float, best: float, then: float, part: float, reps: int, step: float) -> float:
    """El peso de un ejercicio que solo has hecho cuidándote: no se sabe cuánto levantas ahí, así que sale de lo que hiciste (``done``). Sigue el paso en que
    vas, sin subir más de un 25% de una vez y sin pasar nunca de lo que esas series dicen que puedes (``best``: tu 1RM estimado ahí)."""
    can = progresion.weight_for(best, reps + 1, 3.0 if part <= 0.7 else progresion.TARGET_RIR)
    weight = min(done * part / then, done * JUMP, can)
    found = progresion.snap(weight, done, step, "down")
    return found if found > 0 else round(weight * 2) / 2 or weight


def _one_side(x: progresion.Advice) -> bool:
    """¿Se puede hacer con un solo lado? Los de una articulación, en máquina, polea o mancuerna."""
    return (x.kind == "peso" and bool(x.weight) and bool(x.reps) and not progresion.compound(x.exercise, x.muscle)
            and progresion.equipment(x.exercise) in ("machine", "cable", "dumbbell") and x.muscle not in ("abdominals", "lower_back", "neck"))


@once()
def _past(workouts: Sequence[gym.GymWorkout]) -> tuple[Mapping[tuple[str, str], str], Mapping[tuple[str, str], float], Mapping[tuple[str, str], float]]:
    """De cada ejercicio: (en qué gimnasio lo hiciste cuidándote, por día; tu peso de siempre en cada gimnasio; el 1RM estimado más alto de lo que
    hiciste cuidándote en cada uno)."""
    places, light, usual = _places(workouts), {}, {}
    shown: dict[tuple[str, str], float] = {}
    for w in workouts:
        for key, sets in _by_exercise(w).items():
            if sets[0].cared:
                light[key, w.date] = places[w.title]
                shown[key, places[w.title]] = max(shown.get((key, places[w.title]), 0.0), progresion.session_best(sets, CALM_RPE) or 0.0)
            elif top := _top(sets):
                usual[key, places[w.title]] = top
    return MappingProxyType(light), MappingProxyType(usual), MappingProxyType(shown)


def adapt(a: Analysis, advice: Sequence[progresion.Advice]) -> tuple[progresion.Advice, ...]:
    """Los ejercicios de una sesión con la zona cuidada: los que no la cargan no se tocan. Con un resfrío bajan todos; si coinciden, manda el que baja más."""
    x, cold, today = current(a), resfrio.current(a), a.today.date
    ill = cold.step(today) if cold else 0  # 0: hoy no entrenas, y tu rutina te espera como está
    if x is None and not ill:
        return tuple(advice)
    step = x.walk(today)[0] if x else LAST
    rung = tendon.RUNGS[step] if x is not None and x.plan and step else None
    slowly = _slow_ones(x, step, [(_key(e.exercise), e.exercise, e.muscle, e.kind) for e in advice]) if rung else frozenset()
    light, usual, shown = _past(a.gym)
    out, extra = [], x is not None and x.healthy and bool(x.other) and step < x.last
    for e in advice:
        how, down = x.how_is(e.exercise, e.muscle) if x else "", bool(ill) and e.muscle != "cardio"
        if rung and how == CARE and e.muscle == "calves":  # empujar con el pie en la prensa casi no dobla la rodilla
            how = ""
        spared = how in ("", SAME)
        if spared and not down:
            out.append(e)
            continue
        key, part = _key(e.exercise), 1.0 if spared else x.share(step, e.exercise) or STEPS[1] if not x.plan else 1.0
        if rung and how == CARE:
            part = rung.part if key in slowly else rung.others
            if not part:
                out.append(replace(_plus(a, x, rung, "jump squat"), added=False) if rung.jumps and key == _key(_named(a, "jump squat")) else _paused(e, x, how, None, later=True))
                continue
            part = min(part, resfrio.STEPS[ill]) if down else part
        down = down and not (rung and how == CARE) and (spared or how == CARE and step > 0 and resfrio.STEPS[ill] < part)
        part = resfrio.STEPS[ill] if down else part
        base, grown = e.weight / e.scale if e.weight and e.scale else e.weight, None
        if base and (place := light.get((key, e.last_day.isoformat()))) is not None:  # en esta rutina solo lo has hecho cuidándote: tu peso es el de antes
            then = [p for p in (x.share(x.step_on(e.last_day), e.exercise) if x else 0, resfrio.STEPS[cold.on(e.last_day)] if cold and e.last_day >= cold.start else 0) if p]
            if mine := usual.get((key, place)):
                base = mine
            elif e.kind == "peso" and e.reps and shown.get((key, place)):  # ni en ese gimnasio lo has hecho sin cuidarte
                goal = rung.reps if rung and key in slowly else (e.reps if down else _range(e.reps, part))[0]
                grown = _grown(base, shown[key, place], min(then, default=1.0), part, goal, e.step)
                base = max(min(base / min(then, default=1.0), progresion.weight_for(shown[key, place], e.reps[0] + 1)), grown)
        if down:
            out.append(_tired(e, cold, ill, base, today, grown))
            continue
        if rung and how == CARE:
            weight = grown or _less(base * part, base, e.step) if base and e.kind == "peso" else None
            if key in slowly:
                out.append(tendon.slowly(_calm(e, x), replace(rung, part=part), weight, base, x.spots))
            else:
                how_much = UNTESTED if grown else f"tu rutina de siempre, {'con tu peso' if part == 1 else f'al {part:.0%} de tu peso'}."
                out.append(_lighter(e, x, part, f"Etapa 4 de 4: {how_much}", base, False, grown))
            continue
        side = extra and how == CARE and _one_side(e)
        extra = extra and not side  # en uno basta
        out.append(_paused(e, x, how, base if side else None) if how == OFF or step == 0 else _lighter(e, x, part, f"Paso {step} de {LAST}: {UNTESTED}" if grown else _step_said(e, step, part), base, bool(side), grown))
    if rung:
        return tuple(_added(a, x, rung, out, slowly))
    return tuple(_with_hip(a, x, out)) if x is not None and step and not ill and rodilla.hip(x.spots) else tuple(out)


def _with_hip(a: Analysis, x: Ache, found: list[progresion.Advice]) -> list[progresion.Advice]:
    """Si duele alrededor de la rótula o por fuera, suma un ejercicio de cadera a la sesión que carga la rodilla, después del último que la carga. Si ya tienes uno, no hace falta."""
    at = max((i for i, e in enumerate(found) if e.care == x.name and x.how_is(e.exercise, e.muscle) == CARE), default=None)
    if at is None or any(e.muscle == "abductors" for e in found):
        return found
    return [*found[:at + 1], rodilla.hip_added(hip_name(a), x.name, a.today.date), *found[at + 1:]]


def hip_shown(a: Analysis) -> list[str]:
    """Su nombre y su imagen de Hevy, para sugerirlo."""
    name = hip_name(a)
    return [rodilla.HIP_LABEL if name == gym.ADDED[rodilla.HIP][0] else name, gym.safe_image(gym.pictures(a.gym).get(_key(name), "") or gym.ADDED[rodilla.HIP][2])]


def hip_name(a: Analysis) -> str:
    """El ejercicio de cadera que sueles hacer o, si no haces ninguno, el de la máquina."""
    return next((s.exercise for w in reversed(a.gym) for s in w.sets if s.muscle == "abductors" and s.working), "") or _named(a, rodilla.HIP)


def _added(a: Analysis, x: Ache, rung: tendon.Rung, found: list[progresion.Advice], slowly: frozenset[str]) -> list[progresion.Advice]:
    """Suma lo que el plan de tendón agrega a una sesión que carga la rodilla, justo antes del primero que la carga."""
    at = next((i for i, e in enumerate(found) if e.care == x.name and x.how_is(e.exercise, e.muscle) == CARE), None)
    key = tendon.extra(rung, slowly, at is not None)
    if not key or _key(_named(a, key)) in {_key(e.exercise) for e in found}:
        return found
    return [*found[:at], _plus(a, x, rung, key), *found[at:]]


def _named(a: Analysis, key: str) -> str:
    """Cómo se llama uno de los que suma el plan: si ya lo hiciste, como lo escribe tu Hevy."""
    name, template, _ = gym.ADDED[key]
    return next((s.exercise for w in reversed(a.gym) for s in w.sets if s.template_id == template), name)


def _plus(a: Analysis, x: Ache, rung: tendon.Rung, key: str) -> progresion.Advice:
    return tendon.added(rung, _named(a, key), key, x.name, a.today.date)


def _step_said(e: progresion.Advice, step: int, part: float) -> str:
    return f"De vuelta a tu peso de siempre: paso {LAST} de {LAST}." if step == LAST else f"Paso {step} de {LAST}: {round(part * 100)}% de {'tu peso' if e.kind == 'peso' else 'lo que haces siempre'}."


def _calm(e: progresion.Advice, x: Ache) -> progresion.Advice:
    """Lo que es igual en todo ejercicio que se cuida."""
    return replace(e, care=x.name, last=_said(e), skipped=False, stuck=False, status=None, free=False, scale=1.0)


def _said(e: progresion.Advice, before: str = "antes de cuidarte") -> str:
    return f"{e.last} ({before})" if e.last and e.sessions else e.last


def _side_sets(e: progresion.Advice, base: float, n: int) -> tuple[progresion.SetPlan, ...]:
    weight = base / 2 if e.sides == 2 else _less(base / 2, base, e.step)
    return tuple(progresion.SetPlan("normal", weight, e.reps) for _ in range(n))


UNTESTED = "aquí solo lo has hecho cuidándote, así que el peso sale de lo que hiciste la última vez."


def _paused(e: progresion.Advice, x: Ache, how: str, base: float | None, later: bool = False) -> progresion.Advice:
    """``later``: no es que descanse la zona, sino que ese ejercicio vuelve en otra etapa del plan de tendón."""
    calm = _calm(e, x)
    if base:  # la zona descansa, pero el otro lado sigue
        series = _side_sets(e, base, 3)
        low, high = e.reps or (0, 0)
        return replace(calm, action="cuida", weight=series[0].weight, series=series, sets=3, scale=(series[0].weight or base) / base, plan=f"{gym.kg(series[0].weight or 0)} kg · 3 × {low}–{high}, solo con {x.other}",
                       effort="RPE 8 · sin llegar al fallo", why=f"Solo con {x.other}, mientras el otro lado descansa.", notes=())
    why = "Lo dejaste en pausa. Se cambia en «Tu rutina»." if how == OFF else "Espera a la etapa 4 del plan y vuelve de a poco." if later else f"Vuelve cuando {x.name} {'molesten' if x.plural else 'moleste'} {MOST} o menos."
    return replace(calm, action="pausa", plan="En pausa", weight=None, sets=0, series=(), effort="Hoy no lo hagas", why=why, notes=(), rest=0)


def _tired(e: progresion.Advice, x: resfrio.Cold, step: int, base: float | None, today: date, grown: float | None = None) -> progresion.Advice:
    """Un ejercicio con un resfrío: menos peso, tus mismas repeticiones y una serie menos. ``grown``: el peso, si solo lo has hecho cuidándote."""
    part, normal = resfrio.STEPS[step], [s for s in e.series if s.kind == "normal"]
    if len(normal) > 2:
        normal = normal[:-1]
    n = len(normal) or e.sets
    calm = replace(e, action="cuida", care=resfrio.NAME, why=f"{'Vuelves de un resfrío' if x.back(today) else 'Con un resfrío'}: {resfrio.pct(step)} de {'tu peso' if e.kind == 'peso' else 'lo que haces siempre'}.",
                   last=_said(e, "antes del resfrío"), skipped=False, stuck=False, status=None, free=False, effort="RPE 6–7 · lejos del fallo",
                   notes=("Si te mareas, te falta el aire o te sientes peor, para y descansa.",))
    if e.kind == "peso" and base and e.reps:
        weight = grown or _less(base * part, base, e.step)
        series = tuple(progresion.SetPlan("normal", weight, e.reps) for _ in range(n))
        calm = replace(calm, why=f"{'Vuelves de un resfrío' if x.back(today) else 'Con un resfrío'}: {UNTESTED}") if grown else calm
        return replace(calm, weight=weight, scale=weight / base, series=series, sets=n, plan=progresion._plan_text("peso", weight, [e.reps] * n, (), False))
    if e.kind == "peso":
        return replace(calm, why="Primera vez: parte con un peso que casi no se sienta.", plan=e.plan)
    return _shorter(calm, normal, part)


def _shorter(calm: progresion.Advice, normal: Sequence[progresion.SetPlan], part: float) -> progresion.Advice:
    """Sin peso que bajar: menos segundos o menos repeticiones."""
    if calm.kind == "tiempo":
        series = tuple(replace(s, seconds=max(round((s.seconds or 0) * part / 5) * 5, 5)) for s in normal)
        return replace(calm, series=series, sets=len(series) or calm.sets, plan=progresion._clock_targets([s.seconds or 0 for s in series]) if series else calm.plan)
    series = tuple(replace(s, reps=tuple(max(math.ceil(r * part), 1) for r in s.reps) if s.reps else None) for s in normal)
    goals = [s.reps for s in series if s.reps]
    return replace(calm, series=series, sets=len(series) or calm.sets, plan=progresion._plan_text(calm.kind, calm.weight, goals, (), False) if goals else calm.plan, scale=1.0)


def _lighter(e: progresion.Advice, x: Ache, part: float, why: str, base: float | None, side: bool, grown: float | None = None) -> progresion.Advice:
    """``part``: de tu peso. ``why``: en qué paso vas. ``grown``: el peso, si solo lo has hecho cuidándote."""
    normal = [s for s in e.series if s.kind == "normal"]
    n = len(normal) or e.sets
    calm = replace(e, action="cuida", care=x.name, why=why, last=_said(e), skipped=False, stuck=False, status=None, free=False,
                   notes=(*rodilla.notes(x.spots, e.exercise, e.muscle, part), f"Si molesta más de {MOST} de 10, para ahí y sigue con el próximo."),
                   effort="RPE 6–7 · lejos del fallo" if part <= 0.7 else "RPE 7–8 · sin llegar al fallo")
    if e.kind == "peso" and base and e.reps:
        weight, reps = grown or _less(base * part, base, e.step), _range(e.reps, part)
        series = tuple(progresion.SetPlan("normal", weight, reps) for _ in range(n))
        plan = progresion._plan_text("peso", weight, [reps] * n, (), False)
        if side:
            more = _side_sets(e, base, 2)
            series += more
            plan += f" + 2 solo con {x.other}"
            calm = replace(calm, notes=(f"Las 2 últimas, solo con {x.other} y {gym.kg(more[0].weight or 0)} kg.", *calm.notes))
        return replace(calm, weight=weight, scale=weight / base, series=series, sets=len(series), reps=e.reps, plan=plan)
    if e.kind == "peso":  # todavía no se sabe cuánto levantas ahí
        return replace(calm, why="Primera vez: parte con un peso que casi no se sienta.", plan=e.plan)
    return _shorter(calm, normal, part)


def care(a: Analysis, p: progresion.RoutinePlan) -> progresion.RoutinePlan:
    """Una rutina tuya, con la zona cuidada o con un resfrío."""
    fresh = adapt(a, _own(a, p.exercises))
    return replace(p, exercises=fresh) if fresh != p.exercises else p


def _own(a: Analysis, found: Sequence[progresion.Advice]) -> Sequence[progresion.Advice]:
    """Tu rutina sin lo que solo hiciste por el plan de tendón: los saltos y la pared entran y salen con sus etapas, no se quedan."""
    if not any(x.plan for x in _every(a.ache)):
        return found
    ids, theirs, yours = {t for _, t, _ in gym.ADDED.values()}, set(), set()
    for w in a.gym:
        for s in w.sets:
            if s.working and s.template_id in ids:
                (theirs if s.cared else yours).add(_key(s.exercise))
    return [e for e in found if _key(e.exercise) not in theirs - yours]


# ------------------------------------------------------------------ lo que se pregunta


def question(a: Analysis, x: Ache) -> tuple[str, date] | None:
    """(qué falta saber, de qué día): «sesion», «manana», «prueba» para pasar de etapa u «hoy» si la zona descansa. Solo lo último: lo que no respondes no se acumula."""
    today = a.today.date
    if x.walk(today)[0] == 0:
        return None if any(e.resting and e.day == today for e in x.log) else ("hoy", today)
    found = about(x, today, sessions(a, x))
    return found or (("prueba", today) if x.plan and tendon.follow(x, today).due else None)


def sessions(a: Analysis, x: Ache) -> dict[date, str]:
    """Los días que entrenaste esa zona desde que la cuidas, y con qué rutina."""
    return {date.fromisoformat(w.date): re.sub(r"^Pulsar |\s*\([^()]*\)$", "", " ".join(w.title.split())) for w in a.gym
            if w.start.isoformat() > x.since and any(s.working and x.how_is(s.exercise, s.muscle) == CARE for s in w.sets)}


def about(x: Ache, today: date, days: Iterable[date]) -> tuple[str, date] | None:
    """Qué falta saber del último de esos días de entrenamiento."""
    day = max(days, default=None)
    if day is None:
        return None
    told = next((e for e in x.log if e.day == day and e.pain is not None and not e.resting), None)
    ago = (today - day).days
    if told is None:
        return ("sesion", day) if ago <= ASK_DAYS else None
    return ("manana", day) if not told.morning and 1 <= ago <= MORNING_DAYS else None


# ------------------------------------------------------------------ cómo se ve


ICON = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M8.5 4.8 19.2 15.5a2.6 2.6 0 0 1-3.7 3.7L4.8 8.5a2.6 2.6 0 0 1 3.7-3.7ZM12 9.5 9.5 12M14.5 12 12 14.5'/></svg>"


OFFER = "<span>Tengo una molestia<small>Una zona que molesta o un resfrío</small></span>"


def because(care: str) -> str:
    """Por qué baja un ejercicio, en pocas palabras."""
    return "Por el resfrío" if care == resfrio.NAME else f"Cuidando {care}"


def _set(value: Mapping[str, Any]) -> str:
    return f"data-gym-set='{html.escape(json.dumps({'molestia': value}, ensure_ascii=False, separators=(',', ':')), quote=True)}'"


def tone(n: int, z: Zone) -> str:
    return "ok" if n <= z.easy else "mid" if n <= z.most else "bad"


def _scale(put: Callable[[int], str], tone_of: Callable[[int], str], now: int | None = None) -> str:
    """``now``: lo que ya habías anotado."""
    pressed = (lambda n: "" if now is None else f" aria-pressed='{'true' if n == now else 'false'}'")
    return "<div class='mo-scale'>" + "".join(f"<button type='button' data-l='{tone_of(n)}' aria-label='{n} de 10'{pressed(n)} {put(n)}>{n}</button>" for n in range(11)) + "</div>"


def _tone_of(x: Ache) -> Callable[[int], str]:
    return lambda n: "ok" if x.plan and n <= tendon.MOST else tone(n, x.info)


# ------------------------------------------------------------------ lo que anotaste: siempre a la vista y se puede corregir

SHOWN = 4  # sesiones a la vista en la hoja; las de antes, al abrirlas


def _pain_said(n: int) -> str:
    return "no dolió nada" if n == 0 else "molestó muy poco" if n <= 2 else "molestó un poco" if n <= 5 else "molestó bastante" if n <= 7 else "molestó mucho"


def _when(day: date, today: date) -> str:
    ago = (today - day).days
    return "Hoy" if ago == 0 else "Ayer" if ago == 1 else f"{WEEKDAYS[day.weekday()].capitalize()} {fmt_short(day, today)}"


def entry_row(x: Ache, day: date, title: str, today: date, put: Callable[[Mapping[str, Any]], str] = _set, *, named: bool = False, opened: bool = False) -> str:
    """Lo que anotaste por una sesión (o que falta anotarlo). Al tocarlo se abre la escala para ponerlo o corregirlo, y al tocarlo de nuevo se cierra.
    ``named``: dice qué zona es, si se ve lejos de la tarjeta que la cuida."""
    e = next((e for e in x.log if e.day == day and e.pain is not None and not e.resting), None)
    pain = e.pain if e else None
    said = "Falta anotar cuánto molestó" if pain is None else f"{pain} de 10, {_pain_said(pain)}"
    if named:
        name = x.name.removeprefix("la ").removeprefix("el ").removeprefix("los ").removeprefix("las ")
        said = f"{name[0].upper()}{name[1:]}: {said[0].lower()}{said[1:]}"
    small = " · ".join(filter(None, [_when(day, today), html.escape(title), f"amaneció {MORNINGS[e.morning].lower()}" if e and e.morning else ""]))
    inside = _scale(lambda n: put({"dolor": {"dia": day.isoformat(), "nivel": n}}), _tone_of(x), pain) + "<p><span>Nada</span><span>Lo peor</span></p>"
    if e and day < today:
        inside += "<b>¿Y a la mañana siguiente?</b><div class='mo-how'>" + "".join(
            f"<button type='button' aria-pressed='{'true' if k == e.morning else 'false'}' {put({'manana': {'dia': day.isoformat(), 'como': k}})}>{v}</button>" for k, v in MORNINGS.items()) + "</div>"
    level = "none" if pain is None else _tone_of(x)(pain)
    return (f"<details class='mo-told' data-mo-day='{day.isoformat()}'{' open' if opened else ''}><summary><em data-l='{level}'>{'?' if pain is None else pain}</em><span><b>{html.escape(said)}</b><small>{small}</small></span>"
            f"<i>{'Anotar' if pain is None else 'Corregir'}</i></summary><div class='mo-fix'>{inside}</div></details>")


def last_row(x: Ache, days: Mapping[date, str], found: tuple[str, date] | None, today: date, put: Callable[[Mapping[str, Any]], str] = _set) -> str:
    """Lo último que anotaste, bajo la tarjeta que cuida la zona. Si justo se está preguntando por esa sesión, nada."""
    told = [e.day for e in x.log if e.pain is not None and not e.resting]
    if not told or found and found[0] == "sesion":
        return ""
    return entry_row(x, max(told), days.get(max(told), ""), today, put)


def by_day(x: Ache | None, days: Mapping[date, str], today: date, put: Callable[[Mapping[str, Any]], str] = _set) -> dict[str, str]:
    """Para «Cómo te fue»: el renglón de cada sesión, por día. La de hoy sin anotar viene abierta."""
    if x is None:
        return {}
    told = {e.day for e in x.log if e.pain is not None and not e.resting}
    return {d.isoformat(): entry_row(x, d, days.get(d, ""), today, put, named=True, opened=d == today and d not in told) for d in {*days, *told} if d >= x.start}


def history(x: Ache, days: Mapping[date, str], today: date, put: Callable[[Mapping[str, Any]], str] = _set) -> str:
    """Todo lo que anotaste desde que cuidas la zona, lo más nuevo primero, con los pasos que cambiaste a mano."""
    rows: list[tuple[date, int, str]] = [(d, 0, entry_row(x, d, days.get(d, ""), today, put)) for d in {*days, *(e.day for e in x.log if e.pain is not None and not e.resting)} if d >= x.start]
    for e in x.log:
        if e.step is not None:
            to = "esa zona descansa" if e.step == 0 else f"la etapa {tendon.RUNGS[e.step].stage}" if x.plan else f"el paso {e.step}"
            rows.append((e.day, 1, f"<p class='mo-moved'>{_when(e.day, today)}: elegiste {to if e.step else 'que ' + to.replace('descansa', 'descanse')}.</p>"))
        elif e.test is not None or e.resting:
            rows.append((e.day, 2, f"<p class='mo-moved'>{_when(e.day, today)}: {'la prueba' if e.test is not None else 'en reposo'} molestó {e.test if e.test is not None else e.pain} de 10.</p>"))
    made = [r for *_, r in sorted(rows, key=lambda r: (-r[0].toordinal(), r[1]))]
    if not made:
        return "<p class='mo-said'>Después de tu próxima sesión con esa zona, aquí anotas cuánto molestó.</p>"
    more = f"<details class='mo-before'><summary>Ver lo de antes</summary>{''.join(made[SHOWN:])}</details>" if len(made) > SHOWN else ""
    return "".join(made[:SHOWN]) + more


def ask(x: Ache, found: tuple[str, date] | None, today: date, put: Callable[[Mapping[str, Any]], str] = _set, doing: str = "al entrenar") -> str:
    """Lo que falta saber, con sus botones. ``put``: el atributo con que se guarda cada respuesta."""
    if found is None:
        return ""
    kind, day = found
    if kind == "manana":
        asked = f"¿Cómo {'amanecieron' if x.plural else 'amaneció'} {x.name}?"
        return (f"<div class='mo-ask'><b>{asked}</b><div class='mo-how'>"
                + "".join(f"<button type='button' {put({'manana': {'dia': day.isoformat(), 'como': k}})}>{v}</button>" for k, v in MORNINGS.items()) + "</div></div>")
    if kind == "prueba":
        scale = _scale(lambda n: put({"prueba": n}), lambda n: "ok" if n <= tendon.EASY else "bad")
        return (f"<div class='mo-ask'><div class='mo-test'><span class='ex-face'><img class='ex-pic' src='{html.escape(tendon.TEST_IMAGE, quote=True)}' alt='' width='60' height='60' loading='lazy' referrerpolicy='no-referrer'></span><p><b>{tendon.TEST}</b>"
                f"Con {'cada pierna: anota la que más moleste' if x.plural else 'la pierna que molesta'}, agarrándote de algo. No hace falta bajar tanto como en la foto. ¿Cuánto molesta?</p></div>{scale}<p><span>3 o menos: pasas de etapa</span><span>Lo peor</span></p></div>")
    ago = (today - day).days
    when = "hoy" if ago == 0 else "ayer" if ago == 1 else f"el {WEEKDAYS[day.weekday()]}"
    verb = ("molestan" if x.plural else "molesta") if kind == "hoy" else "molestaron" if x.plural else "molestó"
    scale = _scale(lambda n: put({"hoy": n} if kind == "hoy" else {"dolor": {"dia": day.isoformat(), "nivel": n}}), _tone_of(x))
    return f"<div class='mo-ask'><b>¿Cuánto te {verb} {when}{'' if kind == 'hoy' else f' {doing}'}?</b>{scale}<p><span>Nada</span><span>Lo peor</span></p></div>"


def strip(a: Analysis) -> str:
    """Dentro de la tarjeta de tu próxima rutina: el botón para empezar o, si ya cuidas una zona, en qué paso vas y lo que falta saber."""
    x, cold, today = current(a), resfrio.current(a), a.today.date
    ill = resfrio.strip(cold, today, _set) if cold else ""
    if x is None:
        return ill or f"<button type='button' class='mo-in' data-ache-open>{ICON}{OFFER}</button>"
    step, _ = x.walk(today)
    where = f"{rodilla.label(x.spots)} · " if x.spots else ""
    if x.plan and step:
        at = tendon.follow(x, today)
        said = f"Etapa {at.rung.stage} de 4 · {tendon.said(at.rung)}"
    else:
        said = "En pausa hasta que moleste menos" if step == 0 else "Ya estás en tu peso de siempre" if step == LAST else f"Paso {step} de {LAST} · {_pct(step)} de tu peso"
    said = where + (said[0].lower() + said[1:] if where else said)
    found = question(a, x)
    return f"{ill}<div class='mo'>{header(x, step, said)}{where_ask(x)}{ask(x, found, today)}{last_row(x, sessions(a, x), found, today)}{(tendon.LONG if x.plan else SLOW) if x.slow(today) else ''}</div>"


def where_ask(x: Ache, where: str = "") -> str:
    """Si todavía no dijiste en qué punto de la rodilla: se dice en la hoja, tocando el dibujo."""
    return f"<button type='button' class='mo-where-in' data-ache-open{f'={where}' if where else ''}>Toca en qué punto de la rodilla duele</button>" if x.zone == rodilla.ZONE and not x.spots else ""


def brief(x: Ache, today: date) -> str:
    """Cómo va hoy, en pocas palabras: «70% del peso», «peso lento, 4 × 12»."""
    step = x.walk(today)[0]
    return "esa zona descansa" if not step else tendon.said(tendon.RUNGS[step]) if x.plan else f"{_pct(step)} del peso"


SLOW = "<p class='mo-slow'>Lleva más de 2 semanas sin mejorar: conviene que la vea un kinesiólogo o médico.</p>"


def header(x: Ache, step: int, said: str, where: str = "") -> str:
    """«Cuidando la rodilla izquierda», en qué paso vas y la barra: al tocarlo se abre la hoja."""
    now, whole = (tendon.RUNGS[step].stage, 4) if x.plan else (step, LAST)
    bar = "".join(f"<i{' class=on' if n <= now else ''}></i>" for n in range(1, whole + 1))
    return (f"<button type='button' class='mo-top' data-ache-open{f'={where}' if where else ''}>{ICON}<span><b>Cuidando {html.escape(x.name)}</b><small>{said}</small>"
            f"<span class='mo-bar'{' data-four' if x.plan else ''} aria-hidden='true'>{bar}</span></span></button>")


def data(a: Analysis, routines: Iterable[tuple[str, str, Sequence[progresion.Advice], Mapping[str, str]]]) -> dict[str, Any]:
    """Lo que necesita la hoja (web/molestia.js). ``routines``: (clave, nombre, ejercicios, imágenes)."""
    out: dict[str, Any] = {"z": {k: {"n": z.label, "s": int(bool(z.many)), "p": [list(p) for p in z.spots]} for k, z in ZONES.items()}, "st": [round(p * 100) for p in STEPS], "sig": SIGNS,
                           "cold": resfrio.data(resfrio.current(a), a.today.date), "k": rodilla.data()}
    x, today = current(a), a.today.date
    known, pics, routines = {}, dict[str, str](), list(routines)
    for _, _, exercises, pictures in routines:
        for e in exercises:
            if not e.added:
                known.setdefault(_key(e.exercise), (e.exercise, e.muscle))
                pics.setdefault(_key(e.exercise), gym.safe_image(pictures.get(_key(e.exercise), "")))
    if x is None or x.zone == rodilla.ZONE:  # al tocar un punto se ve de inmediato cuáles de los tuyos lo cargan
        out["kx"] = [[known[k][0], pics[k], where] for k, where in rodilla.loaded(known, loads).items()]
        out["hip"] = hip_shown(a)
    if x is None:
        return out
    step, good = x.walk(today)
    rows, knee = {}, {}
    for key, title, exercises, pictures in routines:
        found = []
        for e in exercises:
            name = _key(e.exercise)
            if e.added:  # lo suma el plan: no hay nada que elegir
                found.append([name, e.exercise, gym.safe_image(pictures.get(name, "")), e.plan, "", "", 1, 1])
                continue
            if x.plan and x.how_is(e.exercise, e.muscle) in (CARE, OFF) and loads(x.zone, e.exercise, e.muscle, x.spots) and e.muscle != "calves":
                knee.setdefault(name, (e.exercise, e.muscle, e.kind, gym.safe_image(pictures.get(name, ""))))
            before = f"{gym.kg(e.weight / e.scale)} kg" if e.weight and e.scale and abs(e.scale - 1) > 0.001 and e.care else ""
            found.append([name, e.exercise, gym.safe_image(pictures.get(name, "")), e.plan, before, _mode(x, e), int(loads(x.zone, e.exercise, e.muscle, x.spots)), 0, *([1] if x.plan and e.action != "cuida" else [])])
        rows[key] = {"n": title, "e": found}
    out["now"] = {"n": x.name, "step": step, "good": good, "other": x.other, "sano": x.healthy, "slow": x.slow(today), "leg": int(x.info.limb == "la pierna"), "r": rows,
                  "log": history(x, sessions(a, x), today), "days": by_day(x, sessions(a, x), today)}
    if x.zone == rodilla.ZONE:
        out["now"] |= {"knee": 1, "side": x.side, "how": x.how, **rodilla.advice(x.spots, tendon.limit(tendon.RUNGS[step], x.spots) if x.plan else rodilla.bend(x.spots, x.part(step)))}
    if x.plan:
        out["now"] |= {"plan": tendon.data(x, today, list(knee.values())), "other": ""}
    elif x.zone == tendon.ZONE and x.how == HOWS[0] and x.spots and rodilla.tendon(x.spots):
        out["now"]["can"] = 1  # podría seguir el plan por etapas
    return out


def _mode(x: Ache, e: progresion.Advice) -> str:
    """Qué se hace hoy con un ejercicio: con el plan de tendón, los que no van lentos esperan."""
    how = x.how_is(e.exercise, e.muscle)
    return OFF if x.plan and e.action == "pausa" else "" if x.plan and how == CARE and not e.care else how
