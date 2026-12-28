# Escrito por Matías Hernán
"""Cómo anotas el peso de cada ejercicio y qué pesos existen. Lo dices tú, uno por uno.

* **Unilateral.** Si haces un lado a la vez, o usas dos mancuernas, el peso que se anota es la suma de los dos lados: 16 kg en cada mano son
  32. Así las repeticiones son las de un lado y los cálculos no se confunden. Las mancuernas tienen una sola respuesta para todas, que un
  ejercicio puede contradecir.
* **Pesos intermedios.** Los que se ponen aparte de la tira de discos (2,3 o 5 kilos): se suman a cualquier disco.
* **Mancuernas y poleas.** En un gimnasio, las mancuernas son las mismas para todos los ejercicios, y la torre de poleas también: sus pesos se dicen
  una vez y valen para todos (``family``). Un ejercicio con pesos propios manda sobre eso. Las máquinas con cable, como el jalón al pecho o el
  remo sentado, traen su propia tira de discos y quedan aparte.
* **Saltos.** Cuánto sube cada máquina, barra o par de mancuernas en cada gimnasio, o la lista de pesos que hay si no van parejos. Se dice
  por lado cuando el ejercicio es de dos lados. Sin respuesta, el salto se aprende de lo que has hecho (``progresion.steps``). Lo que dices es
  un punto de partida: si después anotas otro peso, manda lo que anotaste (``progresion.fit``).

Lo que ya tenías anotado de otra manera (un solo lado, o el doble de repeticiones) se lleva a la suma de los dos lados solo para calcular
y mostrar: en Hevy y en la base queda tal como lo escribiste. Dices cómo contaste la última vez y desde ahí se revisa hacia atrás: si en una
sesión el peso es cerca de la mitad que en la siguiente y las repeticiones cerca del doble, esa se anotó con el doble de repeticiones. Esa
respuesta se guarda por gimnasio y se puede cambiar después (``asked`` dice por cuál sesión se pregunta)."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from statistics import median
from typing import Any

from . import db, gym, progresion

KEY = "pesos_ejercicios"  # en la tabla meta
BEFORE = ("peso", "reps", "uno", "todo")  # cómo lo anotabas: la suma, un lado con las repeticiones de los dos, un solo lado, o todo sumado
ONE_SIDE, BOTH_REPS = ("reps", "uno"), ("reps", "todo")  # en cuáles el peso era el de un lado, y en cuáles las repeticiones eran las de los dos
DUMBBELL = "dumbbell"
MAX_EXTRAS, MOST_EXTRA = 8, 20.0  # los pesos intermedios de una máquina
MAX_ITEMS, MAX_GYMS, MAX_TEXT, MAX_LIST, MOST_KG = 500, 20, 200, 60, 500.0
SINCE = "2026-12-22"  # desde cuándo se corrigen los saltos que se dijeron antes de que se guardara la fecha
BAD = "No se entendieron tus pesos. Vuelve a intentar."
FAMILIES = ("mancuernas", "poleas")
OWN_STACK = re.compile(r"jalon al pecho|remo sentado|remo bajo|(?:lat|front|wide grip|close grip) pulldown|seated (?:cable )?row|low row")  # traen su propia tira de discos
PULLEY = re.compile(r"\bpoleas?\b|\bcables?\b|crossover|push ?down|jalon de triceps|brazos rectos|straight arm|face ?pull|pallof")
ONE_ARM = re.compile(r"\bun(?:a)? (?:brazo|mano)\b|\b(?:single|one) arm\b|unilateral")
HALF, SAME, TWICE = (0.42, 0.6), (0.6, 1.5), (1.6, 2.6)  # cuánto es «cerca de la mitad», «lo mismo» y «cerca del doble»


def family(key: str, equip: str) -> str:
    """Con qué ejercicios comparte los pesos: «mancuernas», «poleas» (la torre, no las máquinas con cable) o ninguno («»)."""
    if equip == DUMBBELL:
        return "mancuernas"
    if equip not in ("cable", "machine", "other") or not (equip == "cable" or PULLEY.search(key)):
        return ""
    return "poleas" if re.search(r"straight arm|brazos rectos", key) or not OWN_STACK.search(key) else ""


@dataclass(frozen=True)
class Loads:
    """Lo que respondiste."""

    dumbbells: Mapping[str, Any] = field(default_factory=dict)  # {"lados": 2, "saltos": {gimnasio: 2.0}}
    exercises: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)  # ejercicio -> {"lados", "antes", "hasta", "saltos"}
    pulleys: Mapping[str, Any] = field(default_factory=dict)  # la torre de poleas: {"lados": 2 (los de un brazo), "saltos": {gimnasio: [1.1, 3.4]}, "extras", "tope"}

    def __bool__(self) -> bool:
        return bool(self.dumbbells or self.exercises or self.pulleys)

    def shared(self, key: str, equip: str) -> Mapping[str, Any]:
        """Lo que dijiste para todas las mancuernas o todas las poleas, si es una de esas."""
        return {"mancuernas": self.dumbbells, "poleas": self.pulleys}.get(family(key, equip), {})

    def sides(self, key: str, equip: str) -> int:
        """2 si el peso anotado es la suma de los dos lados."""
        return int(self.exercises.get(key, {}).get("lados") or self.usual_sides(key, equip))

    def usual_sides(self, key: str, equip: str) -> int:
        """Lo mismo, sin mirar lo que dijiste de ese ejercicio: lo de todas las mancuernas o, si es de un brazo, lo de las poleas."""
        kind = family(key, equip)
        return int((self.dumbbells.get("lados") if kind == "mancuernas" else self.pulleys.get("lados") if kind and ONE_ARM.search(key) else 0) or 1)

    def grid(self, key: str, equip: str, places: Iterable[str]) -> progresion.Grid | None:
        """Los pesos que hay en esos gimnasios, tal como se anotan (los dos lados juntos si es de dos). None: no lo has dicho."""
        sides = self.sides(key, equip)
        sources = (self.exercises.get(key, {}), self.shared(key, equip))
        for place in places:
            for source in sources:
                if value := (source.get("saltos") or {}).get(place):
                    made = progresion.Grid.of([x * sides for x in value]) if isinstance(value, list) else progresion.Grid(value * sides)
                    made.top = bool((source.get("tope") or {}).get(place))
                    made.since = (source.get("desde") or {}).get(place) or SINCE
                    made.shared = source is sources[1]
                    return made
        return None

    def extras(self, key: str, places: Iterable[str], equip: str = "") -> tuple[tuple[float, ...] | None, str]:
        """(los pesos intermedios que dijiste, de un lado, y cuándo): los que van aparte de la tira de discos. None: no lo has dicho."""
        said = self.exercises.get(key, {})
        for place in places:
            for source in (said, *([] if (said.get("saltos") or {}).get(place) else [self.shared(key, equip)])):  # con pesos propios, los de todas no van
                if (found := (source.get("extras") or {}).get(place)) is not None:
                    return tuple(found), (source.get("desde") or {}).get(place) or SINCE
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
    if (each := value.get("antes_en")) is not None:
        if not isinstance(each, Mapping) or len(each) > MAX_GYMS or not all(isinstance(k, str) and len(k) <= MAX_TEXT and v in BEFORE for k, v in each.items()):
            raise ValueError(BAD)
        out["antes_en"] = {gym.plain(k): v for k, v in each.items()}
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
        if not isinstance(extras, Mapping) or len(extras) > MAX_GYMS or not all(
                isinstance(k, str) and len(k) <= MAX_TEXT and (v is None or isinstance(v, list) and len(v) <= MAX_EXTRAS) for k, v in extras.items()):
            raise ValueError(BAD)
        found = {gym.plain(k): None if v is None else sorted({_step(x) for x in v}) for k, v in extras.items()}
        if any(x > MOST_EXTRA for v in found.values() for x in v or ()):
            raise ValueError("Un peso intermedio es chico, como 2,3 o 5 kilos. Los más grandes van en los discos.")
        out["extras"] = found
    return out


def _joined(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    """Lo nuevo sobre lo de antes; un salto o unos intermedios en None se olvidan."""
    steps = {k: v for k, v in {**(old.get("saltos") or {}), **(new.get("saltos") or {})}.items() if v is not None}
    today = date.today().isoformat()
    extras = {k: v for k, v in {**(old.get("extras") or {}), **(new.get("extras") or {})}.items() if v is not None}
    since = {k: v for k, v in {**(old.get("desde") or {}), **dict.fromkeys([*(new.get("saltos") or {}), *(new.get("extras") or {})], today)}.items()
             if k in steps or k in extras}
    tops = {k: True for k, v in {**(old.get("tope") or {}), **(new.get("tope") or {})}.items() if v and isinstance(steps.get(k), list)}
    out = {**old, **new, "saltos": steps, "desde": since, "tope": tops, "extras": extras}
    if each := {**(old.get("antes_en") or {}), **(new.get("antes_en") or {})}:
        out["antes_en"] = each
    if not steps:
        out.pop("saltos")
    if not extras:
        out.pop("extras")
    if not since:
        out.pop("desde")
    if not tops:
        out.pop("tope")
    if out.get("lados") != 2:
        for part in ("antes", "antes_en", "hasta"):
            out.pop(part, None)
    return out


def _near(value: float, weights: Iterable[float]) -> bool:
    return any(abs(value - w) <= progresion.TIDY for w in weights)


def _spread(dumbbells: Mapping[str, Any], exercises: Mapping[str, Mapping[str, Any]]) -> Loads:
    """Lo que ya habías dicho ejercicio por ejercicio, antes de que las mancuernas y las poleas compartieran sus pesos: tus listas pasan a ser las
    de todas, y los que decían lo mismo las siguen. Los que tienen otros pesos quedan como estaban.

    De las mancuernas de un gimnasio se juntan todas las listas (el estante es uno); de las poleas vale la última que escribiste."""
    shared = {"mancuernas": dict(dumbbells), "poleas": {}}
    own = {k: dict(v) for k, v in exercises.items()}
    for name, all_ in shared.items():
        mine = {k: v for k, v in own.items() if family(k, progresion.equipment(k)) == name}
        if name == "mancuernas" and "lados" not in all_:
            said = [v["lados"] for v in mine.values() if "lados" in v]
            if len(said) > 1 and set(said) == {2}:  # en todas las que respondiste anotas las dos sumadas
                all_["lados"] = 2
        if name == "poleas" and {v.get("lados") for k, v in mine.items() if ONE_ARM.search(k)} == {2}:
            all_["lados"] = 2
        for place in dict.fromkeys(p for v in mine.values() for p, step in (v.get("saltos") or {}).items() if isinstance(step, list)):
            if (all_.get("saltos") or {}).get(place):
                continue
            lists = sorted((v for v in mine.values() if isinstance((v.get("saltos") or {}).get(place), list)),
                           key=lambda v: ((v.get("desde") or {}).get(place, ""), len(v["saltos"][place])), reverse=True)
            weights: list[float] = []
            for v in lists if name == "mancuernas" else lists[:1]:
                weights += [w for w in v["saltos"][place] if not _near(w, weights)]
            weights.sort()
            ends = [v for v in lists if _near(v["saltos"][place][-1], weights[-1:])]
            _put(all_, "saltos", place, weights)
            _put(all_, "desde", place, (lists[0].get("desde") or {}).get(place) or SINCE)
            if any((v.get("tope") or {}).get(place) for v in ends):
                _put(all_, "tope", place, True)
            extras = next((v["extras"][place] for v in lists if place in (v.get("extras") or {})), None)
            if extras is not None:
                _put(all_, "extras", place, extras)
            gaps = [b - a for a, b in zip(weights, weights[1:])]
            for v in mine.values():
                step = (v.get("saltos") or {}).get(place)
                same = all(_near(w, weights) for w in step) if isinstance(step, list) else step and all(abs(g - step) <= 0.05 for g in gaps)
                if same and (v.get("extras") or {}).get(place, extras) == extras:
                    for part in ("saltos", "tope", "extras", "desde"):
                        left = {p: x for p, x in (v.get(part) or {}).items() if p != place}
                        v.pop(part, None)
                        if left:
                            v[part] = left
    return Loads(shared["mancuernas"], {k: v for k, v in own.items() if v}, shared["poleas"])


def _put(entry: dict[str, Any], part: str, place: str, value: Any) -> None:
    entry[part] = {**(entry.get(part) or {}), place: value}


def read(conn: sqlite3.Connection) -> Loads:
    try:
        saved = json.loads(db.get_meta(conn, KEY) or "{}")
        dumbbells, exercises = dict(saved.get("mancuernas") or {}), {str(k): dict(v) for k, v in (saved.get("ejercicios") or {}).items()}
        new = gym.renamed(conn) if exercises else {}  # lo dijiste con el nombre anterior del ejercicio: sigue valiendo
        exercises = {**{new[k]: v for k, v in exercises.items() if k in new}, **{k: v for k, v in exercises.items() if k not in new}}
        return Loads(dumbbells, exercises, dict(saved["poleas"] or {})) if "poleas" in saved else _spread(dumbbells, exercises)
    except (ValueError, AttributeError, TypeError):
        return Loads()


def save(conn: sqlite3.Connection, value: Any) -> str:
    """Suma a lo de antes lo que mandó la página: {"mancuernas": {...}, "poleas": {...}, "ejercicios": {ejercicio: {...}}}. ValueError si no tiene sentido."""
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    items = value.get("ejercicios") or {}
    if not isinstance(items, Mapping) or len(items) > MAX_ITEMS or not (items or any(value.get(x) for x in FAMILIES)):
        raise ValueError(BAD)
    now = read(conn)
    dumbbells, exercises = dict(now.dumbbells), {k: dict(v) for k, v in now.exercises.items()}
    if value.get("mancuernas"):
        dumbbells = _joined(dumbbells, {k: v for k, v in _entry(value["mancuernas"]).items() if k != "antes"})
    pulleys = dict(now.pulleys)
    if value.get("poleas"):
        pulleys = _joined(pulleys, {k: v for k, v in _entry(value["poleas"]).items() if k != "antes"})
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
        if made.get("lados") == 2 and ("antes" in made or "antes_en" in made) and "hasta" not in made:
            made["hasta"] = latest.get(key, "")  # lo que hagas desde ahora ya va con la suma
        exercises[key] = made
    exercises = {k: v for k, v in exercises.items() if v}
    if len(exercises) > MAX_ITEMS:
        raise ValueError(BAD)
    with conn:
        db.set_meta(conn, KEY, json.dumps({"mancuernas": dumbbells, "poleas": pulleys, "ejercicios": exercises}, ensure_ascii=False))
    return "Guardado. Los pesos de tus rutinas ya lo tienen en cuenta."


# ------------------------------------------------------------------ lo que ya tenías anotado


def _level(sets: Sequence[gym.GymSet]) -> tuple[float, float] | None:
    """(peso de trabajo, repeticiones) de una sesión."""
    weight = progresion.main_weight([s for s in sets if s.working])
    reps = [s.reps for s in progresion.at_weight((s for s in sets if s.working), weight) if s.reps]
    return (weight, float(median(reps))) if weight and reps else None


def _within(value: float, edges: tuple[float, float]) -> bool:
    return edges[0] <= value <= edges[1]


def _power(level: tuple[float, float]) -> float:
    return level[0] * (1 + level[1] / 30)


def _like(level: tuple[float, float], near: tuple[float, float], written: tuple[float, float] | None = None, how: str = "peso") -> str:
    """Cómo se anotó una sesión, comparada con la vecina que ya está bien. ``written`` y ``how``: esa vecina tal como se anotó, y de qué manera."""
    weight, reps = level[0] / near[0], level[1] / near[1]
    if _within(weight, HALF):
        if _within(reps, SAME) and how == "reps":  # con más peso que la vecina, 16 repeticiones pueden ser 8 y 8: lo que más se parece a lo que venías haciendo
            return min(("uno", "reps"), key=lambda x: abs(math.log(_power(_turned(level, x)) / _power(near))))
        return "reps" if _within(reps, TWICE) else "uno" if _within(reps, SAME) else "peso"
    if written and how in BOTH_REPS and _within(level[1] / written[1], SAME) and _within(reps, TWICE):  # seguías contando las repeticiones de los dos lados
        raw = level[0] / written[0]
        if _within(raw, SAME):
            return how  # anotado igual, con algo más o algo menos de peso
        if how == "reps" and _within(raw, TWICE):
            return "todo"  # ahí el peso iba sumado
    return "peso"


def _turned(level: tuple[float, float], how: str) -> tuple[float, float]:
    return (level[0] * (2 if how in ONE_SIDE else 1), level[1] / (2 if how in BOTH_REPS else 1))


def _set(s: gym.GymSet, how: str) -> gym.GymSet:
    return replace(s, weight_kg=round(s.weight_kg * 2, 2) if how in ONE_SIDE and s.weight_kg else s.weight_kg,
                   reps=float(max(int(s.reps / 2 + 0.5), 1)) if how in BOTH_REPS and s.reps else s.reps, wrote=(s.weight_kg, s.reps, how))


def _first(said: Mapping[str, Any], place: str, last: tuple[float, float], before: tuple[float, float] | None) -> str:
    """Cómo se anotó la última sesión de antes en un gimnasio: lo que dijiste de él o, si respondiste mirando otro, lo mismo. Salvo que ahí ya
    se vea el cambio: con el doble de peso y la mitad de repeticiones que la sesión previa, esa ya iba sumada."""
    if place in (each := said.get("antes_en") or {}):
        return each[place]
    how = said.get("antes", "peso")
    return "peso" if how != "peso" and before and _like(before, last) == how else how


def normal(workouts: Sequence[gym.GymWorkout], loads: Loads) -> list[gym.GymWorkout]:
    """Tus entrenamientos con el peso de los dos lados en los ejercicios que marcaste. Los demás no se tocan."""
    if not any(x.get("lados") == 2 for x in (loads.dumbbells, loads.pulleys, *loads.exercises.values())):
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
                groups[key, gym.plain(places.get(title, ""))].append((i, level))
    how: dict[tuple[int, str], str] = {}
    for (key, place), found in groups.items():
        found.sort(key=lambda x: workouts[x[0]].start)
        said = loads.exercises.get(key, {})
        until = said.get("hasta")
        old = [x for x in found if until is None or workouts[x[0]].start.isoformat() <= until]
        new = found[len(old):]
        near, written, mode = None, None, "peso"
        for at, (i, level) in enumerate(reversed(old)):
            mode = _like(level, near, written, mode) if at and near else _first(said, place, level, old[-2][1] if len(old) > 1 else None)
            how[i, key], near, written = mode, _turned(level, mode), level
        near = _turned(old[-1][1], how[old[-1][0], key]) if old else None
        for i, level in new:
            mode = _like(level, near) if near else "peso"
            how[i, key], near = mode, _turned(level, mode)
    out = []
    for i, w in enumerate(workouts):
        sets = tuple(_set(s, mode) if (mode := how.get((i, gym.plain(s.exercise) or s.exercise), "peso")) != "peso" else s for s in w.sets)
        out.append(replace(w, sets=sets) if sets != w.sets else w)
    return out


def asked(workouts: Sequence[gym.GymWorkout], loads: Loads) -> dict[str, dict[str, list[Any]]]:
    """{ejercicio: {gimnasio: [kilos, repeticiones, cómo se cuenta]}} de los que se anotan sumando los dos lados: la última sesión de antes de
    empezar a sumar, tal como la escribiste. Es lo que se vuelve a preguntar para corregirlo. ``workouts`` ya vienen con la suma (``normal``)."""
    if not any(x.get("lados") == 2 for x in (loads.dumbbells, loads.pulleys, *loads.exercises.values())):
        return {}
    places = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in workouts))
    out: dict[str, dict[str, list[Any]]] = {}
    for w in sorted(workouts, key=lambda w: w.start, reverse=True):
        place = gym.plain(places.get(" ".join(w.title.split()), ""))
        here: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            here.setdefault(gym.plain(s.exercise) or s.exercise, []).append(s)
        for key, sets in here.items():
            until = loads.exercises.get(key, {}).get("hasta")
            if place in out.get(key, {}) or until is not None and w.start.isoformat() > until:
                continue
            equip = progresion.equipment(sets[0].exercise, next((s.equipment for s in sets if s.equipment), None))
            if loads.sides(key, equip) == 2 and (level := _level([replace(s, weight_kg=s.wrote[0], reps=s.wrote[1]) if s.wrote else s for s in sets])):
                out.setdefault(key, {})[place] = [level[0], round(level[1]), next((s.wrote[2] for s in sets if s.wrote), "peso")]
    return out


# ------------------------------------------------------------------ para mostrar


@dataclass(frozen=True)
class Row:
    key: str
    exercise: str
    equipment: str
    sides: int
    said: str  # «Unilateral · salta 5 kg por lado»
    family: str = ""  # «mancuernas» o «poleas» (family)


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
            own, extras, since = progresion.given(loads, key, equip, [place], hist)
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
        sides, steps, kind = loads.sides(key, equip), loads.exercises.get(key, {}).get("saltos") or {}, family(key, equip)
        alone = "pesos propios" if kind and steps else f"con los pesos de todas las {kind}" if kind and loads.shared(key, equip).get("saltos") else ""
        parts = [*(["Las dos mancuernas" if equip == DUMBBELL else "Unilateral"] if sides == 2 else []),
                 *([alone] if alone else [step_text(next(iter(steps.values())), sides)] if len(steps) == 1 else [f"saltos en {len(steps)} gimnasios"] if steps else [])]
        said = " · ".join(parts)
        out.append(Row(key, sets[0].exercise, equip, sides, said[:1].upper() + said[1:], kind))
    return out
