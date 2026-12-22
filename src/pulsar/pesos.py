# Escrito por Matías Hernán
"""Cómo anotas el peso de cada ejercicio y qué pesos existen. Lo dices tú, uno por uno.

* **Unilateral.** Si haces un lado a la vez, o usas dos mancuernas, el peso que se anota es la suma de los dos lados: 16 kg en cada mano son
  32. Así las repeticiones son las de un lado y los cálculos no se confunden. Las mancuernas tienen una sola respuesta para todas, que un
  ejercicio puede contradecir.
* **Pesos intermedios.** Los que se ponen aparte de la tira de discos (2,3 o 5 kilos): se suman a cualquier disco.
* **Saltos.** Cuánto sube cada máquina, barra o par de mancuernas en cada gimnasio, o la lista de pesos que hay si no van parejos. Se dice
  por lado cuando el ejercicio es de dos lados. Sin respuesta, el salto se aprende de lo que has hecho (``progresion.steps``). Lo que dices es
  un punto de partida: si después anotas otro peso, manda lo que anotaste (``progresion.fit``).

Lo que ya tenías anotado de otra manera (un solo lado, o el doble de repeticiones) se lleva a la suma de los dos lados solo para calcular
y mostrar: en Hevy y en la base queda tal como lo escribiste. Dices cómo contaste la última vez y desde ahí se revisa hacia atrás: si en una
sesión el peso es cerca de la mitad que en la siguiente y las repeticiones cerca del doble, esa se anotó con el doble de repeticiones."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from statistics import median
from typing import Any

from . import db, gym, progresion

KEY = "pesos_ejercicios"  # en la tabla meta
BEFORE = ("peso", "reps", "uno")  # cómo lo anotabas: la suma, el doble de repeticiones, o un solo lado
DUMBBELL = "dumbbell"
MAX_EXTRAS, MOST_EXTRA = 8, 20.0  # los pesos intermedios de una máquina
MAX_ITEMS, MAX_GYMS, MAX_TEXT, MAX_LIST, MOST_KG = 500, 20, 200, 60, 500.0
SINCE = "2026-12-22"  # desde cuándo se corrigen los saltos que se dijeron antes de que se guardara la fecha
BAD = "No se entendieron tus pesos. Vuelve a intentar."
HALF, SAME, TWICE = (0.42, 0.6), (0.6, 1.5), (1.6, 2.6)  # cuánto es «cerca de la mitad», «lo mismo» y «cerca del doble»


@dataclass(frozen=True)
class Loads:
    """Lo que respondiste."""

    dumbbells: Mapping[str, Any] = field(default_factory=dict)  # {"lados": 2, "saltos": {gimnasio: 2.0}}
    exercises: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # ejercicio -> {"lados", "antes", "hasta", "saltos"}

    def __bool__(self) -> bool:
        return bool(self.dumbbells or self.exercises)

    def sides(self, key: str, equip: str) -> int:
        """2 si el peso anotado es la suma de los dos lados."""
        said = self.exercises.get(key, {}).get("lados")
        return int(said or (self.dumbbells.get("lados") if equip == DUMBBELL else 0) or 1)

    def grid(self, key: str, equip: str, places: Iterable[str]) -> progresion.Grid | None:
        """Los pesos que hay en esos gimnasios, tal como se anotan (los dos lados juntos si es de dos). None: no lo has dicho."""
        sides = self.sides(key, equip)
        for source in (self.exercises.get(key, {}), *([self.dumbbells] if equip == DUMBBELL else [])):
            for place in places:
                if value := (source.get("saltos") or {}).get(place):
                    made = progresion.Grid.of([x * sides for x in value]) if isinstance(value, list) else progresion.Grid(value * sides)
                    made.top = bool((source.get("tope") or {}).get(place))
                    made.since = (source.get("desde") or {}).get(place) or SINCE
                    return made
        return None

    def extras(self, key: str, places: Iterable[str]) -> tuple[tuple[float, ...] | None, str]:
        """(los pesos intermedios que dijiste, de un lado, y cuándo): los que van aparte de la tira de discos. None: no lo has dicho."""
        said = self.exercises.get(key, {})
        for place in places:
            if (found := (said.get("extras") or {}).get(place)) is not None:
                return tuple(found), (said.get("desde") or {}).get(place) or SINCE
        return None, ""


# ------------------------------------------------------------------ guardar y leer


def _step(value: Any) -> float | list[float] | None:
    """Un salto (2.5), la lista de pesos que hay ([5, 12, 19]) o None para que se aprenda solo."""
    def number(x: Any) -> float:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 < x <= MOST_KG:
            raise ValueError("Ese peso no parece correcto. Escribe kilos, como 2,5.")
        return round(float(x), 2)

    if value is None:
        return None
    if isinstance(value, list):
        if len(value) > MAX_LIST:
            raise ValueError(BAD)
        found = sorted({number(x) for x in value})
        if len(found) < 2:
            raise ValueError("Escribe al menos dos pesos, separados por espacios.")
        return found
    return number(value)


def _entry(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    out: dict[str, Any] = {}
    if (sides := value.get("lados")) is not None:
        if sides not in (1, 2) or isinstance(sides, bool):
            raise ValueError(BAD)
        out["lados"] = sides
    if (before := value.get("antes")) is not None:
        if before not in BEFORE:
            raise ValueError(BAD)
        out["antes"] = before
    steps = value.get("saltos")
    if steps is not None:
        if not isinstance(steps, Mapping) or len(steps) > MAX_GYMS or not all(isinstance(k, str) and len(k) <= MAX_TEXT for k in steps):
            raise ValueError(BAD)
        out["saltos"] = {gym.plain(k): _step(v) for k, v in steps.items()}
    tops = value.get("tope")
    if tops is not None:
        if not isinstance(tops, Mapping) or len(tops) > MAX_GYMS or not all(isinstance(k, str) and len(k) <= MAX_TEXT and isinstance(v, bool) for k, v in tops.items()):
            raise ValueError(BAD)
        out["tope"] = {gym.plain(k): v for k, v in tops.items()}
    extras = value.get("extras")
    if extras is not None:
        if not isinstance(extras, Mapping) or len(extras) > MAX_GYMS or not all(isinstance(k, str) and len(k) <= MAX_TEXT and isinstance(v, list) and len(v) <= MAX_EXTRAS
                                                                                for k, v in extras.items()):
            raise ValueError(BAD)
        found = {gym.plain(k): sorted({_step(x) for x in v}) for k, v in extras.items()}
        if any(x > MOST_EXTRA for v in found.values() for x in v):
            raise ValueError("Un peso intermedio es chico, como 2,3 o 5 kilos. Los más grandes van en los discos.")
        out["extras"] = found
    return out


def _joined(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    """Lo nuevo sobre lo de antes; un salto en None se olvida."""
    steps = {k: v for k, v in {**(old.get("saltos") or {}), **(new.get("saltos") or {})}.items() if v is not None}
    today = date.today().isoformat()
    extras = {**(old.get("extras") or {}), **(new.get("extras") or {})}
    since = {k: v for k, v in {**(old.get("desde") or {}), **dict.fromkeys([*(new.get("saltos") or {}), *(new.get("extras") or {})], today)}.items()
             if k in steps or k in extras}
    tops = {k: True for k, v in {**(old.get("tope") or {}), **(new.get("tope") or {})}.items() if v and isinstance(steps.get(k), list)}
    out = {**old, **new, "saltos": steps, "desde": since, "tope": tops, "extras": extras}
    if not steps:
        out.pop("saltos")
    if not extras:
        out.pop("extras")
    if not since:
        out.pop("desde")
    if not tops:
        out.pop("tope")
    if out.get("lados") != 2:
        out.pop("antes", None)
        out.pop("hasta", None)
    return out


def read(conn: sqlite3.Connection) -> Loads:
    try:
        saved = json.loads(db.get_meta(conn, KEY) or "{}")
        dumbbells, exercises = dict(saved.get("mancuernas") or {}), {str(k): dict(v) for k, v in (saved.get("ejercicios") or {}).items()}
        new = gym.renamed(conn) if exercises else {}  # lo dijiste con el nombre anterior del ejercicio: sigue valiendo
        return Loads(dumbbells, {**{new[k]: v for k, v in exercises.items() if k in new}, **{k: v for k, v in exercises.items() if k not in new}})
    except (ValueError, AttributeError, TypeError):
        return Loads()


def save(conn: sqlite3.Connection, value: Any) -> str:
    """Suma a lo de antes lo que mandó la página: {"mancuernas": {...}, "ejercicios": {ejercicio: {...}}}. ValueError si no tiene sentido."""
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    items = value.get("ejercicios") or {}
    if not isinstance(items, Mapping) or len(items) > MAX_ITEMS or not (items or value.get("mancuernas")):
        raise ValueError(BAD)
    now = read(conn)
    dumbbells, exercises = dict(now.dumbbells), {k: dict(v) for k, v in now.exercises.items()}
    if value.get("mancuernas"):
        dumbbells = _joined(dumbbells, {k: v for k, v in _entry(value["mancuernas"]).items() if k != "antes"})
    latest: dict[str, str] = {}
    if items:
        for w in gym.load_workouts(conn):
            for s in w.sets:
                key = gym.plain(s.exercise) or s.exercise
                latest[key] = max(latest.get(key, ""), w.start.isoformat())
    for name, entry in items.items():
        if not isinstance(name, str) or not name or len(name) > MAX_TEXT:
            raise ValueError(BAD)
        key = gym.plain(name) or name
        old = exercises.get(key, {})
        made = _joined(old, _entry(entry))
        if made.get("lados") == 2 and "antes" in made and "hasta" not in made:
            made["hasta"] = latest.get(key, "")  # lo que hagas desde ahora ya va con la suma
        exercises[key] = made
    exercises = {k: v for k, v in exercises.items() if v}
    if len(exercises) > MAX_ITEMS:
        raise ValueError(BAD)
    with conn:
        db.set_meta(conn, KEY, json.dumps({"mancuernas": dumbbells, "ejercicios": exercises}, ensure_ascii=False))
    return "Guardado. Los pesos de tus rutinas ya lo tienen en cuenta."


# ------------------------------------------------------------------ lo que ya tenías anotado


def _level(sets: Sequence[gym.GymSet]) -> tuple[float, float] | None:
    """(peso de trabajo, repeticiones) de una sesión."""
    weight = progresion.main_weight([s for s in sets if s.working])
    reps = [s.reps for s in progresion.at_weight((s for s in sets if s.working), weight) if s.reps]
    return (weight, float(median(reps))) if weight and reps else None


def _within(value: float, edges: tuple[float, float]) -> bool:
    return edges[0] <= value <= edges[1]


def _like(level: tuple[float, float], near: tuple[float, float]) -> str:
    """Cómo se anotó una sesión, comparada con la vecina que ya está bien."""
    weight, reps = level[0] / near[0], level[1] / near[1]
    if _within(weight, HALF):
        return "reps" if _within(reps, TWICE) else "uno" if _within(reps, SAME) else "peso"
    return "peso"


def _turned(level: tuple[float, float], how: str) -> tuple[float, float]:
    return (level[0] * (1 if how == "peso" else 2), level[1] / (2 if how == "reps" else 1))


def _set(s: gym.GymSet, how: str) -> gym.GymSet:
    return replace(s, weight_kg=round(s.weight_kg * 2, 2) if s.weight_kg else s.weight_kg,
                   reps=float(max(int(s.reps / 2 + 0.5), 1)) if how == "reps" and s.reps else s.reps)


def normal(workouts: Sequence[gym.GymWorkout], loads: Loads) -> list[gym.GymWorkout]:
    """Tus entrenamientos con el peso de los dos lados en los ejercicios que marcaste. Los demás no se tocan."""
    if not any(x.get("lados") == 2 for x in (loads.dumbbells, *loads.exercises.values())):
        return list(workouts)
    places = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in workouts))
    groups: dict[tuple[str, str], list[tuple[int, tuple[float, float]]]] = defaultdict(list)  # (ejercicio, gimnasio) -> sesiones
    for i, w in enumerate(workouts):
        here: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            here.setdefault(gym.plain(s.exercise) or s.exercise, []).append(s)
        title = " ".join(w.title.split())
        for key, sets in here.items():
            equip = progresion.equipment(sets[0].exercise, next((s.equipment for s in sets if s.equipment), None))
            if loads.sides(key, equip) == 2 and (level := _level(sets)):
                groups[key, places.get(title, "")].append((i, level))
    how: dict[tuple[int, str], str] = {}
    for (key, _), found in groups.items():
        found.sort(key=lambda x: workouts[x[0]].start)
        said = loads.exercises.get(key, {})
        until = said.get("hasta")
        old = [x for x in found if until is None or workouts[x[0]].start.isoformat() <= until]
        new = found[len(old):]
        near = None
        for at, (i, level) in enumerate(reversed(old)):
            mode = said.get("antes", "peso") if near is None or not at else _like(level, near)
            how[i, key], near = mode, _turned(level, mode)
        near = _turned(old[-1][1], how[old[-1][0], key]) if old else None
        for i, level in new:
            mode = _like(level, near) if near else "peso"
            how[i, key], near = mode, _turned(level, mode)
    out = []
    for i, w in enumerate(workouts):
        sets = tuple(_set(s, mode) if (mode := how.get((i, gym.plain(s.exercise) or s.exercise), "peso")) != "peso" else s for s in w.sets)
        out.append(replace(w, sets=sets) if sets != w.sets else w)
    return out


# ------------------------------------------------------------------ para mostrar


@dataclass(frozen=True)
class Row:
    key: str
    exercise: str
    equipment: str
    sides: int
    said: str  # «Unilateral · salta 5 kg por lado»


def known(workouts: Sequence[gym.GymWorkout], loads: Loads, same: progresion.Same | None, today: date,
          days: int = progresion.ROUTINE_DAYS) -> dict[str, dict[str, list[list[float]]]]:
    """Los pesos de cada máquina en cada gimnasio, de un lado: [los discos que has usado o dijiste, los que faltan según la
    cuenta, los pesos intermedios]. Es lo que se corrige en la hoja del ejercicio."""
    h = progresion.history(workouts, same)
    out: dict[str, dict[str, list[list[float]]]] = {}
    for key, routines in h.exercises.items():
        for routine in routines:
            place = gym.plain(h.gyms.get(routine, ""))
            hist = h.machine(key, routine)
            if place in out.get(key, {}) or (today - hist[-1].day).days > days:
                continue
            sets = [s for x in hist for s in x.sets]
            equip = progresion.equipment(h.names[key], next((s.equipment for s in reversed(sets) if s.equipment), None))
            lifted = [s.weight_kg or 0.0 for s in progresion.straight(sets)]
            if equip not in ("machine", "cable") or not lifted or progresion._kind(sets, h.names[key]) != "peso":
                continue
            sides = loads.sides(key, equip)
            own = loads.grid(key, equip, [place])
            extras, since = loads.extras(key, [place])
            grid = progresion.real(own, hist, equip, sides=sides, extras=extras, since=since)[0]
            low, high = min(lifted) / sides - grid / sides * 1.1, max(lifted) / sides + grid / sides * 2.1
            guess = [w for w in grid.more if own and own.weights or low <= w <= high]
            out.setdefault(key, {})[place] = [list(grid.sure[-MAX_LIST:]), guess if len(guess) <= MAX_LIST else [], list(grid.extras)]
    return out


def step_text(value: Any, sides: int) -> str:
    if isinstance(value, list):
        return f"{len(value)} pesos anotados"
    return f"salta {gym.kg(value)} kg{' por lado' if sides == 2 else ''}"


def rows(workouts: Sequence[gym.GymWorkout], loads: Loads, today: Any, days: int = progresion.ROUTINE_DAYS) -> list[Row]:
    """Los ejercicios con peso de los últimos 6 meses, primero los que más haces."""
    count: dict[str, int] = {}
    sample: dict[str, list[gym.GymSet]] = {}
    for w in sorted(workouts, key=lambda w: w.start, reverse=True):
        if (today - w.start.date()).days > days:
            break
        for key in dict.fromkeys(gym.plain(s.exercise) or s.exercise for s in w.sets if s.working):
            count[key] = count.get(key, 0) + 1
            sample.setdefault(key, [s for s in w.sets if (gym.plain(s.exercise) or s.exercise) == key])
    out = []
    for key in sorted(count, key=lambda k: (-count[k], k)):
        sets = sample[key]
        if progresion._kind(sets, sets[0].exercise) not in ("peso", "asistido"):
            continue
        equip = progresion.equipment(sets[0].exercise, next((s.equipment for s in sets if s.equipment), None))
        sides, steps = loads.sides(key, equip), loads.exercises.get(key, {}).get("saltos") or {}
        parts = [*(["Las dos mancuernas" if equip == DUMBBELL else "Unilateral"] if sides == 2 else []),
                 *([step_text(next(iter(steps.values())), sides)] if len(steps) == 1 else [f"saltos en {len(steps)} gimnasios"] if steps else [])]
        said = " · ".join(parts)
        out.append(Row(key, sets[0].exercise, equip, sides, said[:1].upper() + said[1:]))
    return out
