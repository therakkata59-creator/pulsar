# Escrito por Matías Hernán
"""Rutinas que sugiere Pulsar, para quien las quiera. Viene apagado: tú decides quién arma tu entrenamiento.

* «Las armo yo»: tus rutinas son tuyas y Pulsar solo las ajusta por dentro (progresion.py, dosis.py).
* «Que las sugiera Pulsar»: dices cuántos días entrenas, tu meta, tu nivel, cuánto tiempo tienes y con qué equipo, y Pulsar
  propone las rutinas con sus ejercicios. Puedes cambiar cualquier ejercicio, hacer otra rutina o volver a las tuyas.

Si entrenas en varios gimnasios, cada uno tiene su propio set de rutinas, con su equipo, sus máquinas y sus pesos: lo de uno nunca
se mezcla con lo de otro. El orden de la semana sí es uno solo: si hiciste Torso A en uno, en cualquiera te toca Pierna A.

Se puede pasar de un modo al otro cuando quieras: el plan queda guardado, con tus cambios, y al volver sigue en la semana donde lo
dejaste. Solo se pierde si lo borras.

Un ejercicio vetado no se vuelve a proponer, en un gimnasio («aquí no está esa máquina») o en ninguno («no me gusta»).

Cada día es una lista de huecos («un compuesto de pecho», «uno de una articulación para bíceps»), los compuestos primero:

* División: la que reparte cada músculo en al menos dos días siempre que se pueda (Schoenfeld y cols., 2016).
* Ejercicios: primero los que ya haces en ese gimnasio, porque ahí se sabe cuánto peso te toca; los nuevos salen de la lista de
  Hevy, si calzan con tu equipo y con lo que quieres cuidar. Se mantienen, o cambian cada 6 semanas o cada semana: tú eliges.
* Series: de 2 a 4 por ejercicio, repartidas para que cada músculo se acerque a su meta semanal sin pasarse de tu tiempo.
* Repeticiones: las de tu meta. Para ganar músculo se respeta tu rango si ya lo tienes: sirve casi cualquiera de 6 a 30.
* Peso, esfuerzo y descanso: los mismos de progresion.py, con tu historial, tu RPE y cómo amaneciste.

Los ejercicios posibles de cada hueco se guardan al crear el programa. Con eso, qué toca cada semana se calcula siempre igual y
no cambia a mitad de camino. Todo va en la tabla ``meta`` del perfil (``analysis.PROGRAM_KEY``).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from . import db, dosis, gym, insights, musculos, progresion
from .analysis import PROGRAM_KEY, Analysis, exercise_rows, saved_program
from .formats import join_words

BAD = "No se entendieron tus respuestas. Vuelve a intentar."
NO_POOL = ("No encontré ejercicios con ese equipo. Marca más equipo o conecta tu llave de Hevy, que trae la lista completa de "
           "ejercicios.")
GOALS = {"musculo": "Ganar músculo", "fuerza": "Ganar fuerza", "grasa": "Perder grasa"}
LEVELS = {"principiante": "Principiante (menos de 1 año)", "intermedio": "Intermedio (1 a 3 años)", "avanzado": "Avanzado (más de 3 años)"}
MINUTES = {40: "40 minutos", 60: "60 minutos", 80: "80 minutos"}
SPLITS = {"completo": "Cuerpo completo", "torso-pierna": "Torso y pierna", "empuje-tiron-pierna": "Empuje, tirón y pierna",
          "mixta": "Empuje, tirón, pierna y torso"}
BY_DAYS = {1: ("completo",), 2: ("completo", "torso-pierna"), 3: ("completo", "empuje-tiron-pierna"),
           4: ("torso-pierna", "completo"), 5: ("mixta", "completo"), 6: ("empuje-tiron-pierna", "torso-pierna")}
CHANGE = {"seis": "Cada 6 semanas", "fijo": "Nunca", "semana": "Cada semana"}
RESTS = {"recomendado": "El recomendado (2 a 4 min)", "corto": "Más corto, para ahorrar tiempo", "largo": "Más largo"}
NEWS = {"mezclar": "Mezclar con los que ya hago", "faltan": "Solo si me falta alguno"}
EQUIPMENT = {"barra": ("Barra y discos", ("barbell", "plate")), "mancuernas": ("Mancuernas", ("dumbbell",)),
             "maquinas": ("Máquinas y poleas", ("machine", "cable", "smith")), "kettlebell": ("Pesas rusas", ("kettlebell",)),
             "bandas": ("Bandas elásticas", ("band",))}
# Lo que más carga cada zona. Es una ayuda para elegir, no un consejo médico.
CARE: dict[str, tuple[str, tuple[str, ...]]] = {
    "hombros": ("Hombros", ("overhead press", "shoulder press", "military", "militar", "arnold", "press de hombro", "upright row",
                            "remo al menton", "dip", "fondo", "behind the neck", "tras nuca")),
    "lumbar": ("Espalda baja", ("deadlift", "peso muerto", "good morning", "buenos dias", "bent over row", "remo inclinado",
                                "remo con barra", "squat barbell", "sentadilla barra", "back extension", "t bar")),
    "rodillas": ("Rodillas", ("squat", "sentadilla", "lunge", "zancada", "estocada", "leg extension", "extension de pierna",
                              "extensiones de pierna", "step up", "hack", "sissy")),
    "codos": ("Codos y muñecas", ("skullcrusher", "rompecraneos", "french press", "press frances", "close grip", "curl barbell",
                                  "curl barra", "dip", "fondo", "push up")),
}

PREFIX = "Pulsar"  # así parten los nombres de sus rutinas: no se confunden con las tuyas
COMPOUND, SINGLE = "c", "i"
REPS = {"musculo": {COMPOUND: (8, 12), SINGLE: (12, 15)}, "fuerza": {COMPOUND: (4, 6), SINGLE: (10, 12)},
        "grasa": {COMPOUND: (8, 12), SINGLE: (12, 15)}}
OWN_RANGE = (6, 20)  # para ganar músculo, tu rango de siempre vale si cae aquí (Lopez y cols., 2021)
SLOTS = {40: 4, 60: 6, 80: 8}
MIN_SETS, MAX_SETS = 2, 4
BLOCK_WEEKS = 6
KEEP, ROTATE = 6, 3  # ejercicios posibles que se guardan por hueco, y entre cuántos se va rotando
KNOWN_SESSIONS = 2
SET_S, WARMUP_S, SETUP_S = 45, 60, 60  # lo que dura una serie, una de calentamiento y cambiar de ejercicio
TOLERANCE = 1.08  # cuánto se puede pasar del tiempo que dijiste
WARMUPS = ((0.4, 8), (0.6, 5))  # (parte del peso de trabajo, repeticiones)
KINDS = frozenset({"weight_reps", "bodyweight_reps", "reps_only", "bodyweight_assisted_reps"})
NAMES = {"quad": "quadriceps", "ham": "hamstrings", "glu": "glutes", "cal": "calves", "add": "adductors", "che": "chest", "lat": "lats",
         "up": "upper_back", "sho": "shoulders", "bic": "biceps", "tri": "triceps", "abs": "abdominals"}
NEAR = {"glutes": ("abductors",), "lats": ("upper_back",), "upper_back": ("lats", "traps"), "adductors": ("abductors", "glutes")}
FOCUS = {"pecho": ("chest", SINGLE), "espalda": ("lats", COMPOUND), "hombros": ("shoulders", SINGLE), "biceps": ("biceps", SINGLE),
         "triceps": ("triceps", SINGLE), "cuadriceps": ("quadriceps", SINGLE), "isquios": ("hamstrings", SINGLE),
         "gluteos": ("glutes", COMPOUND), "pantorrillas": ("calves", SINGLE), "abdomen": ("abdominals", SINGLE)}
MAX_GYMS, MAX_NAME = 4, 40
EVERYWHERE = "*"  # un veto que vale en todos tus gimnasios
FOCUS_AT = 3  # el lugar del músculo que priorizas: entra incluso en las sesiones de 40 minutos
FOCUS_MORE = 1.3

# Los huecos de cada día, del más al menos importante: con menos tiempo se usan los primeros.
FULL = ("quad.c che.c lat.c ham.i sho.i tri.i abs.i bic.i", "ham.c sho.c up.c quad.i bic.i cal.i che.i abs.i",
        "quad.c up.c che.c ham.i tri.i sho.i cal.i bic.i", "glu.c lat.c sho.c quad.i che.i abs.i bic.i cal.i",
        "ham.c che.c up.c sho.i quad.i tri.i cal.i abs.i")
UPPER = ("che.c lat.c sho.c up.c tri.i bic.i che.i sho.i", "up.c che.c lat.c sho.i bic.i tri.i che.i sho.c",
         "lat.c sho.c che.c up.c bic.i tri.i sho.i che.i")
LOWER = ("quad.c ham.c quad.i cal.i abs.i ham.i glu.c add.i", "ham.c quad.c ham.i cal.i glu.c quad.i abs.i glu.i",
         "glu.c quad.c ham.i cal.i abs.i quad.i ham.c add.i")
PUSH = ("che.c sho.c tri.i che.i sho.i tri.i che.c sho.i", "sho.c che.c che.i tri.i sho.i tri.i che.c sho.i")
PULL = ("lat.c up.c bic.i sho.i bic.i abs.i lat.c up.c", "up.c lat.c sho.i bic.i bic.i abs.i up.c lat.c")

# Ejercicios conocidos, en el orden en que se proponen si todavía no haces ninguno (los nombres son los de la lista de Hevy).
KNOWN_GOOD: dict[tuple[str, str], tuple[str, ...]] = {
    ("chest", COMPOUND): ("bench press barbell", "bench press dumbbell", "chest press machine", "incline bench press dumbbell",
                          "incline bench press barbell", "incline chest press machine", "bench press smith machine", "push up"),
    ("chest", SINGLE): ("chest fly machine", "butterfly pec deck", "cable fly crossovers", "chest fly dumbbell"),
    ("lats", COMPOUND): ("lat pulldown cable", "pull up", "lat pulldown machine", "chin up", "lat pulldown close grip"),
    ("lats", SINGLE): ("straight arm lat pulldown cable", "pullover dumbbell", "pullover machine"),
    ("upper_back", COMPOUND): ("seated cable row v grip", "seated row machine", "chest supported incline row dumbbell", "dumbbell row",
                               "bent over row barbell", "t bar row"),
    ("shoulders", COMPOUND): ("shoulder press dumbbell", "seated shoulder press machine", "overhead press barbell", "arnold press dumbbell"),
    ("shoulders", SINGLE): ("lateral raise dumbbell", "rear delt reverse fly machine", "lateral raise cable", "lateral raise machine",
                            "face pull", "rear delt reverse fly dumbbell"),
    ("quadriceps", COMPOUND): ("squat barbell", "leg press machine", "hack squat machine", "bulgarian split squat", "squat smith machine",
                               "goblet squat", "lunge dumbbell"),
    ("quadriceps", SINGLE): ("leg extension machine", "single leg extensions"),
    ("hamstrings", COMPOUND): ("romanian deadlift barbell", "romanian deadlift dumbbell", "straight leg deadlift", "good morning barbell"),
    ("hamstrings", SINGLE): ("seated leg curl machine", "lying leg curl machine", "standing leg curls"),
    ("glutes", COMPOUND): ("hip thrust barbell", "hip thrust machine", "hip thrust smith machine", "glute bridge"),
    ("glutes", SINGLE): ("hip abduction machine", "glute kickback machine"),
    ("adductors", SINGLE): ("hip adduction machine",),
    ("biceps", SINGLE): ("bicep curl dumbbell", "ez bar biceps curl", "seated incline curl dumbbell", "preacher curl machine",
                         "hammer curl dumbbell", "bicep curl cable", "bicep curl barbell"),
    ("triceps", SINGLE): ("triceps pushdown", "overhead triceps extension cable", "triceps rope pushdown", "skullcrusher barbell",
                          "triceps extension dumbbell"),
    ("calves", SINGLE): ("standing calf raise machine", "calf press machine", "seated calf raise", "standing calf raise smith"),
    ("abdominals", SINGLE): ("cable crunch", "crunch machine", "hanging leg raise", "hanging knee raise", "crunch"),
}


# ------------------------------------------------------------------ lo que eliges


@dataclass(frozen=True)
class Settings:
    """Lo que dijiste en la página."""

    days: int = 3
    goal: str = "musculo"
    level: str = "intermedio"
    minutes: int = 60
    split: str = "completo"
    focus: str = ""
    place: str = ""  # el gimnasio, con el nombre que lleva al final de tus rutinas
    change: str = "seis"
    rest: str = "recomendado"
    news: str = "mezclar"
    equipment: tuple[str, ...] = tuple(EQUIPMENT)
    care: tuple[str, ...] = ()


def _pick(value: Any, options: Iterable[Any], cast: type = str) -> Any:
    try:
        found = cast(value)
    except (TypeError, ValueError):
        raise ValueError(BAD) from None
    if found not in tuple(options):
        raise ValueError(BAD)
    return found


def _many(value: Any, options: Iterable[str]) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value) or not set(value) <= set(options):
        raise ValueError(BAD)
    return tuple(k for k in options if k in value)


def _gyms(value: Any, places: Sequence[str]) -> list[tuple[str, tuple[str, ...]]]:
    """(nombre, equipo) de cada gimnasio donde vas a usar el programa."""
    if not isinstance(value, list) or not all(isinstance(x, Mapping) for x in value):
        raise ValueError(BAD)
    known, found = {gym.plain(x): x for x in places}, {}
    for x in value[:MAX_GYMS + 1]:
        name = " ".join(str(x.get("nombre") or "").split())
        name = known.get(gym.plain(name), name)
        if len(name) > MAX_NAME or re.search(r"[()\[\]·|@<>]", name) or (name and not gym.places([f"{PREFIX} A ({name})"])):
            raise ValueError(f"«{name[:MAX_NAME]}» no sirve como nombre de gimnasio: usa solo letras y números.")
        if gym.plain(name) in found:
            raise ValueError("Hay dos gimnasios con el mismo nombre.")
        found[gym.plain(name)] = (name, _many(x.get("equipo"), EQUIPMENT))
    if not found:
        raise ValueError("Elige al menos un gimnasio.")
    if len(found) > MAX_GYMS:
        raise ValueError(f"Puedes tener hasta {MAX_GYMS} gimnasios en el programa.")
    if "" in found and (len(found) > 1 or known):
        raise ValueError("Ponle un nombre a cada gimnasio: así los pesos de uno no se mezclan con los de otro.")
    return list(found.values())


def settings(value: Mapping[str, Any], places: Sequence[str]) -> list[Settings]:
    """Lo que mandó la página, revisado: lo mismo para todos tus gimnasios, salvo el equipo de cada uno. ValueError (con un mensaje
    para mostrar) si no tiene sentido."""
    days = _pick(value.get("dias"), BY_DAYS, int)
    split = str(value.get("division") or "")
    care = _many(value.get("cuidar") or [], CARE)
    return [Settings(days, _pick(value.get("meta"), GOALS), _pick(value.get("nivel"), LEVELS), _pick(value.get("minutos"), MINUTES, int),
                     split if split in BY_DAYS[days] else BY_DAYS[days][0], _pick(value.get("foco") or "", ("", *FOCUS)), name,
                     _pick(value.get("cambio"), CHANGE), _pick(value.get("descanso"), RESTS), _pick(value.get("nuevos"), NEWS),
                     gear, care) for name, gear in _gyms(value.get("gimnasios"), places)]


def _days(s: Settings) -> list[tuple[str, str]]:
    """(nombre, huecos) de cada día del programa."""
    letters = "ABCDE"
    if s.split == "completo":
        return [("Cuerpo completo" + (f" {letters[i]}" if s.days > 1 else ""), FULL[i]) for i in range(s.days)]
    if s.split == "torso-pierna":
        return [(f"{name} {letters[i]}" if s.days > 2 else name, part[i]) for i in range(s.days // 2) for name, part in (("Torso", UPPER), ("Pierna", LOWER))]
    if s.split == "mixta":
        return [("Empuje", PUSH[0]), ("Tirón", PULL[0]), ("Pierna A", LOWER[0]), ("Torso", UPPER[1]), ("Pierna B", LOWER[1])]
    return [(f"{name} {letters[i]}" if s.days > 3 else name, part[i]) for i in range(s.days // 3)
            for name, part in (("Empuje", PUSH), ("Tirón", PULL), ("Pierna", LOWER))]


def _slots(s: Settings, text: str) -> list[tuple[str, str]]:
    """(músculo, compuesto o de una articulación) de los huecos que caben en tu tiempo; los compuestos, primero."""
    found = [(NAMES[muscle], kind) for muscle, kind in (x.split(".") for x in text.split())]
    if s.focus and any(gym.group_of(m) == s.focus for m, _ in found):
        found.insert(FOCUS_AT, FOCUS[s.focus])
    return sorted(found[:SLOTS[s.minutes]], key=lambda x: x[1] != COMPOUND)


# ------------------------------------------------------------------ los ejercicios posibles


@dataclass(frozen=True)
class Option:
    key: str  # el nombre sin tildes ni mayúsculas, como en progresion.py
    name: str
    muscle: str
    also: tuple[str, ...]
    equipment: str
    kind: str  # peso | asistido | reps
    template: str = ""  # su identificador en Hevy
    image: str = ""
    sessions: int = 0  # las que llevas en ese gimnasio al crear el programa

    @property
    def category(self) -> str:
        return COMPOUND if progresion.compound(self.name, self.muscle) else SINGLE


def _allowed(x: Option, s: Settings, refused: frozenset[str] = frozenset()) -> bool:
    """¿Calza con tu equipo, con las zonas que quieres cuidar y con lo que vetaste? El peso corporal siempre se puede."""
    if x.key in refused or x.template and x.template in refused:
        return False
    kinds = {kind for key in s.equipment for kind in EQUIPMENT[key][1]}
    words = [w for key in s.care for w in CARE[key][1]]
    return (x.equipment in kinds or x.equipment == "none" or x.sessions > 0 and x.equipment == "other") and not any(
        all(re.search(rf"\b{re.escape(part)}", x.key) for part in w.split()) for w in words)  # «leg extension» también es «extensions»


def _yours(workouts: Sequence[gym.GymWorkout], place: str, today: date) -> list[Option]:
    """Los ejercicios que ya haces en ese gimnasio, del que más al que menos."""
    ctx = progresion.context(workouts, today)
    h, found = ctx.history, []
    for key in progresion.known_at(ctx, place):
        done = [x for r, sessions in h.exercises[key].items() if gym.plain(h.gyms.get(r, "")) == gym.plain(place) for x in sessions]
        last = max(done, key=lambda x: x.order)
        kind = progresion._kind([s for x in done[-3:] for s in x.sets], h.names[key])
        one = last.sets[0]
        if kind in ("peso", "asistido", "reps") and len(done) >= KNOWN_SESSIONS:
            found.append(Option(key, h.names[key], one.muscle, one.secondary, progresion.equipment(h.names[key], one.equipment), kind,
                                one.template_id or "", one.image or "", len(done)))
    return sorted(found, key=lambda x: (-x.sessions, x.key))


def _catalogue(conn: sqlite3.Connection) -> list[Option]:
    """La lista de ejercicios de Hevy (llega con la llave), sin los que creaste tú."""
    return _parse(r for r in exercise_rows(conn) if not r["is_custom"])


def _parse(rows: Iterable[Mapping[str, Any]]) -> list[Option]:
    found = []
    for r in rows:
        if r["kind"] not in KINDS or not r["title"] or not r["muscle"]:
            continue
        try:
            also = tuple(str(m) for m in json.loads(r["secondary"] or "[]"))
        except ValueError:
            also = ()
        kind = {"weight_reps": "peso", "bodyweight_assisted_reps": "asistido"}.get(r["kind"], "reps")
        found.append(Option(gym.plain(r["title"]), r["title"], r["muscle"], also, progresion.equipment(r["title"], r["equipment"]), kind,
                            r["template_id"], r["url"] or ""))
    return found


def every_exercise(rows: Iterable[Mapping[str, Any]], workouts: Sequence[gym.GymWorkout]) -> list[Option]:
    """Todo lo que puedes elegir a mano: la lista de Hevy y los que creaste tú. Los que ya haces van con el nombre que les das."""
    names = {s.template_id: s.exercise for w in workouts for s in w.sets if s.template_id}
    found: dict[str, Option] = {}
    for x in _parse(rows):
        name = names.get(x.template, x.name)
        x = replace(x, key=gym.plain(name) or x.key, name=name)
        found.setdefault(x.key, x)
    return list(found.values())


def _new(catalogue: Sequence[Option], muscle: str, kind: str) -> list[Option]:
    """Los de la lista de Hevy que sirven para ese hueco: los conocidos, en su orden, y si ya no queda ninguno (porque los vetaste o
    no tienes con qué), cualquier otro del mismo tipo."""
    found = []
    for words in KNOWN_GOOD.get((muscle, kind), ()):
        fits = [x for x in catalogue if set(words.split()) <= set(x.key.split())]
        if fits:
            found.append(min(fits, key=lambda x: (len(x.key.split()), x.key)))
    return list(dict.fromkeys(found)) or sorted((x for x in catalogue if x.muscle == muscle and x.category == kind),
                                                key=lambda x: (len(x.key.split()), x.key))


def _fresh(catalogue: Sequence[Option], muscle: str, kind: str, s: Settings) -> list[Option]:
    """Los nuevos de un hueco. Al principio van antes los que no son con barra: se aprenden más rápido."""
    found = _new(catalogue, muscle, kind)
    if s.level == "principiante":
        found.sort(key=lambda x: x.equipment == "barbell")
    return list(dict.fromkeys(found))


def _options(muscle: str, kind: str, yours: Sequence[Option], catalogue: Sequence[Option], s: Settings,
             refused: frozenset[str] = frozenset()) -> list[Option]:
    """Los ejercicios posibles de un hueco: los tuyos y, entremedio o al final, los nuevos. Si no hay ninguno de ese tipo, sirve
    otro del mismo músculo o de uno vecino."""
    mine = [x for x in yours if _allowed(x, s, refused)]
    had = {x.template for x in mine if x.template} | {x.key for x in mine}
    fresh = [x for x in catalogue if x.template not in had and x.key not in had and _allowed(x, s, refused)]
    for muscles, kinds in (((muscle,), (kind,)), ((muscle,), (COMPOUND, SINGLE)), (NEAR.get(muscle, ()), (kind,))):
        old = [x for x in mine if x.muscle in muscles and x.category in kinds]
        new = [x for m in muscles for k in kinds for x in _fresh(fresh, m, k, s)]
        if not old and not new:
            continue
        if s.news == "faltan":
            return (old or new)[:KEEP]
        if kind == COMPOUND:  # en los grandes conviene seguir con lo que ya dominas
            return [*old[:KEEP - 2], *new][:KEEP]
        mixed = [x for pair in zip(old, new) for x in pair]
        return [*mixed, *old[len(new):], *new[len(old):]][:KEEP]
    return []


def _as_json(x: Option) -> dict[str, Any]:
    return {"k": x.key, "n": x.name, "m": x.muscle, "s": list(x.also), "e": x.equipment, "t": x.kind, "id": x.template, "i": x.image,
            "v": x.sessions}


def _from_json(x: Mapping[str, Any]) -> Option:
    return Option(str(x["k"]), str(x["n"]), str(x["m"]), tuple(str(m) for m in x["s"]), str(x["e"]), str(x["t"]), str(x["id"]),
                  str(x["i"]), int(x["v"]))


# ------------------------------------------------------------------ guardar


def places_of(workouts: Sequence[gym.GymWorkout]) -> list[str]:
    """Tus gimnasios, del que usaste hace menos al más antiguo."""
    names = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in workouts))
    return list(dict.fromkeys(names[t] for w in reversed(workouts) if (t := " ".join(w.title.split())) in names))


def default_equipment(workouts: Sequence[gym.GymWorkout], place: str) -> tuple[str, ...]:
    """El equipo que se ve en lo que ya haces ahí. Sin historial, todo menos las bandas y las pesas rusas."""
    today = date.fromisoformat(workouts[-1].date) if workouts else date.today()
    seen = {x.equipment for x in _yours(workouts, place, today)} if workouts else set()
    return tuple(k for k, (_, kinds) in EQUIPMENT.items() if seen & set(kinds)) or ("barra", "mancuernas", "maquinas")


def _as_bans(value: Any) -> list[dict[str, str]]:
    """Los ejercicios vetados que hay guardados, sin lo que no se entienda."""
    found = value.get("vetados") if isinstance(value, Mapping) else None
    return [{k: str(x.get(k) or "") for k in ("k", "n", "m", "id", "i", "donde")} for x in found or [] if isinstance(x, Mapping) and x.get("k")
            ] if isinstance(found, list) else []


def _refused(bans: Iterable[Mapping[str, str]], place: str) -> frozenset[str]:
    """Nombres e identificadores de lo vetado en ese gimnasio."""
    here = (EVERYWHERE, gym.plain(place))
    return frozenset(v for b in bans if b["donde"] in here for v in (b["k"], b["id"]) if v)


def create(conn: sqlite3.Connection, every: Sequence[Settings], today: date, bans: Sequence[Mapping[str, str]] = ()) -> dict[str, Any]:
    """Las rutinas de cada gimnasio, con los ejercicios posibles de cada hueco."""
    workouts, catalogue, gyms = gym.load_workouts(conn), _catalogue(conn), []
    for s in every:
        yours, refused, days = _yours(workouts, s.place, today), _refused(bans, s.place), []
        for name, text in _days(s):
            title = f"{PREFIX} {name}" + (f" ({s.place})" if s.place else "")
            slots = [{"musculo": m, "tipo": kind, "opciones": [_as_json(x) for x in found]} for m, kind in _slots(s, text)
                     if (found := _options(m, kind, yours, catalogue, s, refused))]
            if len(slots) < 2:
                raise ValueError(NO_POOL if len(every) == 1 else f"En {s.place}: {NO_POOL[0].lower()}{NO_POOL[1:]}")
            days.append({"titulo": title, "nombre": name, "huecos": slots})
        gyms.append({"nombre": s.place, "equipo": list(s.equipment), "rutinas": days, "cambios": {}})
    s = every[0]
    return {"modo": "pulsar", "inicio": today.isoformat(), "ajustes": {
        "dias": s.days, "meta": s.goal, "nivel": s.level, "minutos": s.minutes, "division": s.split, "foco": s.focus,
        "cambio": s.change, "descanso": s.rest, "nuevos": s.news, "cuidar": list(s.care)},
        "gimnasios": gyms, "vetados": [dict(b) for b in bans]}


def _replace(entry: dict[str, Any], p: Program, ban: Mapping[str, str], yours: Sequence[Option], catalogue: Sequence[Option],
             refused: frozenset[str]) -> None:
    """Saca un ejercicio vetado de las rutinas de un gimnasio. En su lugar entra otro que no esté en ninguna rutina, para que las demás
    no cambien."""
    names = {v for v in (ban["k"], ban["id"]) if v}
    now = {x.key: x.chosen for r in p.routines for x in r}
    used = {x.key for x in now.values()}
    turns = dict(zip((COMPOUND, SINGLE), _turns(p.settings.change, p.week - 1)))
    for d, day in enumerate(entry["rutinas"]):
        for n, slot in enumerate(day["huecos"]):
            options = [_from_json(x) for x in slot["opciones"]]
            left = [x for x in options if not names & {x.key, x.template}]
            if len(left) == len(options):
                continue
            have = {x.key for x in left}
            left += [x for x in _options(slot["musculo"], slot["tipo"], yours, catalogue, p.settings, refused) if x.key not in have]
            picked = now.get(f"{d}-{n}")
            if picked and names & {picked.key, picked.template} and left:
                today = {x.key for key, x in now.items() if key.startswith(f"{d}-")}
                fresh = next((x for x in left if x.key not in used), None) or next((x for x in left if x.key not in today), left[0])
                left.remove(fresh)
                left.insert(turns[slot["tipo"]] % min(ROTATE, len(left) + 1), fresh)
                used.add(fresh.key)
            slot["opciones"] = [_as_json(x) for x in left[:KEEP]]
    entry["cambios"] = {k: v for k, v in entry["cambios"].items() if v != ban["k"]}


def _edit(conn: sqlite3.Connection, now: dict[str, Any], value: Mapping[str, Any], today: date) -> dict[str, Any]:
    """Los ejercicios que cambiaste, vetaste o volviste a permitir."""
    gone = ValueError("Ese ejercicio ya no está entre los posibles. Recarga la página.")
    gyms = {gym.plain(x["nombre"]): x for x in now["gimnasios"]}
    bans = _as_bans(now)
    everything = {x["k"]: x for g in now["gimnasios"] for day in g["rutinas"] for slot in day["huecos"] for x in slot["opciones"]}

    def asked(name: str) -> list[tuple[str, str]]:
        found = value.get(name) or []
        if not isinstance(found, list) or not all(isinstance(x, Mapping) and isinstance(x.get("k"), str) and isinstance(x.get("donde"), str) for x in found):
            raise ValueError(BAD)
        return [(x["k"], x["donde"]) for x in found]

    workouts, catalogue = gym.load_workouts(conn), _catalogue(conn)
    changes = value.get("cambios") or {}
    if not isinstance(changes, Mapping):
        raise ValueError(BAD)
    def chosen(name: str) -> list[tuple[str, str, str]]:
        found = value.get(name) or {}
        if not isinstance(found, Mapping):
            raise ValueError(BAD)
        if any(place not in gyms or not isinstance(slots, Mapping) for place, slots in found.items()):
            raise gone
        return [(place, str(slot), str(key)) for place, slots in found.items() for slot, key in slots.items()]

    def hole_at(place: str, slot: str) -> dict[str, Any]:
        found = re.fullmatch(r"(\d{1,2})-(\d{1,2})", slot)
        try:
            return gyms[place]["rutinas"][int(found[1])]["huecos"][int(found[2])] if found else {}
        except IndexError:
            return {}

    free = chosen("libres")  # los que buscaste en la lista completa: manda tu elección, calce o no con el equipo
    full = {x.key: x for x in every_exercise(exercise_rows(conn), workouts)} if free else {}
    for place, slot, key in free:
        hole = hole_at(place, slot)
        if not hole or key not in full:
            raise gone
        x = full[key]
        x = next((y for y in _yours(workouts, gyms[place]["nombre"], today) if y.key == key), x)
        hole["opciones"] = [*[o for o in hole["opciones"] if o["k"] != key][:KEEP - 1], _as_json(x)]
        gyms[place]["cambios"][slot] = key
        lifted = [b for b in bans if b["donde"] in (EVERYWHERE, place) and {b["k"], b["id"]} & {v for v in (x.key, x.template) if v}]
        bans = [b for b in bans if b not in lifted]  # elegirlo aquí levanta el veto aquí; en los demás gimnasios sigue
        bans += [{**b, "donde": other} for b in lifted if b["donde"] == EVERYWHERE for other in gyms if other != place]
    for place, slots in changes.items():
        if place not in gyms or not isinstance(slots, Mapping):
            raise gone
        for slot, key in slots.items():
            found = re.fullmatch(r"(\d{1,2})-(\d{1,2})", str(slot))
            try:
                hole = gyms[place]["rutinas"][int(found[1])]["huecos"][int(found[2])] if found else None
            except IndexError:
                hole = None
            if hole is None or key not in everything:
                raise gone
            if not any(x["k"] == key for x in hole["opciones"]):  # lo elegiste en otro gimnasio: aquí entra si se puede hacer
                p = _program(now, gyms[place], today)
                x = _from_json(everything[key])
                x = next((y for y in _yours(workouts, p.settings.place, today) if y.key == key), replace(x, sessions=0)) if p else x
                if p is None or x.muscle not in (hole["musculo"], *NEAR.get(hole["musculo"], ())) or not _allowed(x, p.settings, _refused(bans, place)):
                    raise ValueError(f"{x.name} no se puede hacer en {gyms[place]['nombre']}: no calza con su equipo o lo vetaste ahí.")
                hole["opciones"] = [*hole["opciones"][:KEEP - 1], _as_json(x)]
            gyms[place]["cambios"][str(slot)] = key
    for key, where in asked("permitir"):
        back = [b for b in bans if b["k"] == key and b["donde"] == where]
        bans = [b for b in bans if b not in back]
    for key, where in asked("vetar"):
        if key not in everything or where != EVERYWHERE and where not in gyms:
            raise gone
        x = everything[key]
        ban = {"k": key, "n": x["n"], "m": x["m"], "id": x["id"], "i": x["i"], "donde": where}
        bans = [b for b in bans if b["k"] != key or where != EVERYWHERE and b["donde"] != where] + [ban]  # en todos incluye a cada uno
        for place, entry in gyms.items():
            if where in (EVERYWHERE, place) and (p := _program(now, entry, today)):
                _replace(entry, p, ban, _yours(workouts, p.settings.place, today), catalogue, _refused(bans, place))
    return {**now, "gimnasios": list(gyms.values()), "vetados": bans}


def save(conn: sqlite3.Connection, value: Any, today: date | None = None) -> str:
    """Guarda lo que mandó la página y devuelve qué decir. ``modo``: «mio» vuelve a tus rutinas (el plan queda guardado);
    «pulsar» lo retoma o, con ``ajustes``, arma uno nuevo. ``editar``: ejercicios que cambias, vetas o vuelves a permitir.
    ``borrar``: olvida el plan, pero no lo que vetaste."""
    today = today or date.today()
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    now = saved_program(conn) or {}
    if isinstance(value.get("editar"), Mapping):
        try:
            if not _programs(now, today):
                raise ValueError("Ese programa ya no está. Recarga la página.")
            fresh, said = _edit(conn, now, value["editar"], today), "Listo: tus rutinas quedaron como las pediste."
        except (KeyError, TypeError, AttributeError):
            raise ValueError("Ese programa ya no está. Recarga la página.") from None
    elif value.get("borrar") is True:
        fresh, said = {"modo": "mio", "vetados": _as_bans(now)}, "Listo: tu plan se borró. Tus rutinas y tu historial siguen igual."
    elif value.get("modo") == "mio":
        kept = bool(_programs(now, today))
        fresh = {**now, "modo": "mio", **({"detenido": today.isoformat()} if kept and now.get("modo") == "pulsar" else {})}
        said = "Listo: tus rutinas las armas tú y Pulsar las adapta." + (" Tu plan queda guardado." if kept else "")
    elif value.get("modo") == "pulsar" and "ajustes" not in value:
        if not _programs(now, today):
            raise ValueError("Ese plan ya no está. Responde las preguntas y te armo uno nuevo.")
        fresh = {**now, "modo": "pulsar", "pausa": _paused(now, today)}
        fresh.pop("detenido", None)
        said = "Listo: volviste a tu plan, donde lo dejaste."
    elif value.get("modo") == "pulsar" and isinstance(value.get("ajustes"), Mapping):
        fresh = create(conn, settings(value["ajustes"], places_of(gym.load_workouts(conn))), today, _as_bans(now))
        n, names = len(fresh["gimnasios"][0]["rutinas"]), [g["nombre"] for g in fresh["gimnasios"]]
        said = f"Listo: {n} rutina{'s' if n != 1 else ''} por semana" + (f", con su propio set en {join_words(names)}." if len(names) > 1 else ".")
    else:
        raise ValueError(BAD)
    with conn:
        db.set_meta(conn, PROGRAM_KEY, json.dumps(fresh, ensure_ascii=False))
    return said


# ------------------------------------------------------------------ lo que toca


@dataclass(frozen=True)
class Slot:
    key: str  # «0-3»: la rutina y el hueco
    muscle: str  # el músculo que pide el hueco
    kind: str
    chosen: Option
    options: tuple[Option, ...]
    yours: bool  # lo elegiste tú

    @property
    def work(self) -> str:
        """Cómo se entrena: si lo elegiste tú, según lo que es el ejercicio y no según lo que pedía el hueco."""
        return self.chosen.category if self.yours else self.kind


@dataclass(frozen=True)
class Program:
    """El set de rutinas de un gimnasio."""

    settings: Settings
    start: date
    names: tuple[str, ...]  # «Torso A»
    titles: tuple[str, ...]  # «Pulsar Torso A (Centro)»
    routines: tuple[tuple[Slot, ...], ...]
    week: int  # la semana del programa, desde 1
    changes_on: date | None  # cuándo cambian los ejercicios (None: nunca)

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(progresion.routine_key(t) for t in self.titles)

    @property
    def place(self) -> str:
        """El gimnasio, sin tildes ni mayúsculas: así se nombra en la página y en lo guardado."""
        return gym.plain(self.settings.place)


def is_on(a: Analysis) -> bool:
    return bool(programs(a))


def is_suggested(a: Analysis, routine: str) -> bool:
    """¿Esa rutina la armó Pulsar? (aunque sea de un programa anterior)."""
    return is_on(a) and routine.startswith(progresion.routine_key(PREFIX) + " ")


def _turns(change: str, week: int) -> tuple[int, int]:
    """Cuántas veces ya cambiaron los ejercicios (compuestos, de una articulación). Cada semana cambian los chicos; los grandes,
    cada tres, para alcanzar a progresar en ellos."""
    if change == "semana":
        return week // ROTATE, week
    return (week // BLOCK_WEEKS,) * 2 if change == "seis" else (0, 0)


def _paused(raw: Mapping[str, Any], today: date) -> int:
    """Las semanas que el plan estuvo guardado mientras hacías tus rutinas: no cuentan para cambiar de ejercicios."""
    weeks = max(int(raw.get("pausa") or 0), 0)
    if raw.get("detenido"):
        weeks += max((insights.monday(today) - insights.monday(date.fromisoformat(str(raw["detenido"])))).days // 7, 0)
    return weeks


def _program(raw: Mapping[str, Any], entry: Mapping[str, Any], today: date) -> Program | None:
    """Las rutinas de un gimnasio, con los ejercicios de esta semana."""
    try:
        saved = raw["ajustes"]
        s = Settings(saved["dias"], saved["meta"], saved["nivel"], saved["minutos"], saved["division"], saved["foco"], str(entry["nombre"]),
                     saved["cambio"], saved["descanso"], saved["nuevos"], tuple(entry["equipo"]), tuple(saved["cuidar"]))
        start = date.fromisoformat(raw["inicio"])
        paused = _paused(raw, today)
        week = max((insights.monday(today) - insights.monday(start)).days // 7 - paused, 0)
        turns = dict(zip((COMPOUND, SINGLE), _turns(s.change, week)))
        mine = {str(k): str(v) for k, v in entry["cambios"].items()}
        used: set[str] = set(mine.values())
        routines = []
        for d, day in enumerate(entry["rutinas"]):
            here: set[str] = set()
            slots = []
            for n, slot in enumerate(day["huecos"]):
                options = tuple(_from_json(x) for x in slot["opciones"])
                name, kind = f"{d}-{n}", str(slot["tipo"])
                if not options:
                    continue  # vetaste todos los que había
                kept = {v for k, v in mine.items() if k.startswith(f"{d}-") and k != name}  # los que elegiste para otro hueco de ese día
                picked = next((x for x in options if x.key == mine.get(name) and x.key not in here), None)
                if picked is None:
                    turn = turns[kind] % min(ROTATE, len(options))
                    order = [*options[turn:], *options[:turn]]
                    picked = next((x for x in order if x.key not in here | used), None) or next((x for x in order if x.key not in here | kept), None)
                if picked is None:
                    continue
                here.add(picked.key)
                used.add(picked.key)
                slots.append(Slot(name, str(slot["musculo"]), kind, picked, options, picked.key == mine.get(name)))
            routines.append(tuple(slots))
        names, titles = zip(*((str(day["nombre"]), str(day["titulo"])) for day in entry["rutinas"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    every = {"seis": BLOCK_WEEKS, "semana": 1}.get(s.change)
    changes = insights.monday(start) + timedelta(days=7 * (every * (week // every + 1) + paused)) if every else None
    return Program(s, start, names, titles, tuple(routines), week + 1, changes)


def _programs(raw: Any, today: date) -> list[Program]:
    entries = raw.get("gimnasios") if isinstance(raw, Mapping) else None
    return [p for x in entries if (p := _program(raw, x, today))] if isinstance(entries, list) else []


def saved(a: Analysis) -> list[Program]:
    """Tu plan, un set de rutinas por gimnasio, aunque ahora estés haciendo las tuyas. Vacío si nunca lo armaste o lo borraste."""
    return _programs(a.program, a.today.date)


def programs(a: Analysis) -> list[Program]:
    """Lo mismo, pero solo si las rutinas las sugiere Pulsar. Vacío si las armas tú."""
    return saved(a) if a.program and a.program.get("modo") == "pulsar" else []


@dataclass(frozen=True)
class Twin:
    """El mismo hueco en otro de tus gimnasios, para cambiarlo también ahí."""

    place: str
    label: str
    slot: str
    now: str  # el ejercicio que tiene hoy
    can: tuple[str, ...]  # de las opciones de este, las que allá se pueden hacer


def twins(a: Analysis, every: Sequence[Program], here: Program, slot: Slot) -> list[Twin]:
    """Dónde más valdría el cambio: el mismo día del programa y el mismo tipo de ejercicio para ese músculo."""
    day, found = int(slot.key.split("-")[0]), []
    alike = [x for x in here.routines[day] if (x.muscle, x.kind) == (slot.muscle, slot.kind)]
    for p in every:
        there = [x for x in p.routines[day] if (x.muscle, x.kind) == (slot.muscle, slot.kind)] if p.place != here.place and day < len(p.routines) else []
        if not there:
            continue
        twin = next((x for x in there if x.chosen.key == slot.chosen.key), there[min(alike.index(slot), len(there) - 1)])
        no, has = _refused(_as_bans(a.program), p.place), {x.key for x in twin.options}
        found.append(Twin(p.place, p.settings.place, twin.key, twin.chosen.key,
                          tuple(x.key for x in slot.options if x.key in has or _allowed(replace(x, sessions=0), p.settings, no))))
    return found


@dataclass(frozen=True)
class Ban:
    """Un ejercicio que no quieres que se recomiende."""

    key: str
    name: str
    group: str
    image: str
    where: str  # «*» o el gimnasio
    label: str  # «en ninguno» o «en Centro»


def bans(a: Analysis) -> list[Ban]:
    names = {gym.plain(p.settings.place): p.settings.place for p in programs(a)} | {gym.plain(x): x for x in places_of(a.gym)}
    return [Ban(b["k"], b["n"], gym.group_of(b["m"]), gym.safe_image(b["i"]), b["donde"],
                "en ninguno" if b["donde"] == EVERYWHERE else f"en {names.get(b['donde'], b['donde'])}" if b["donde"] else "")
            for b in _as_bans(a.program)]


def refused(a: Analysis, place: str) -> frozenset[str]:
    """Los ejercicios vetados en ese gimnasio, con el nombre que les das tú."""
    found, names = _refused(_as_bans(a.program), place), _aliases(a.gym)
    return found | {names[x] for x in found if x in names}


def goal_sets(group: str, s: Settings) -> float:
    """La meta semanal de un músculo según tu nivel. Con poco tiempo entrenando alcanza con menos; desde un año, 12 a 20 es lo más
    recomendado (Baz-Valle y cols., 2022), y lo que más rinde son las primeras 5 a 10 (Pelland y cols., 2026)."""
    base = {"principiante": 8.0, "avanzado": 14.0}.get(s.level, float(gym.target(group)))
    return base * (FOCUS_MORE if group == s.focus else 1)


def rest_for(x: Option, reps: tuple[int, int], s: Settings) -> int:
    """El descanso de progresion.py o, si lo pediste, uno más corto o más largo."""
    seconds = progresion.rest(x.name, x.muscle, [reps])
    if s.rest == "corto":
        return {240: 180, 180: 120}.get(seconds, 90)
    return min(seconds + 60, 300) if s.rest == "largo" else seconds


def _seconds(day: Sequence[Slot], counts: Sequence[int], s: Settings) -> float:
    """Cuánto dura una sesión, con sus calentamientos."""
    rests = [rest_for(x.chosen, REPS[s.goal][x.work], s) for x in day]
    return sum(n * (SET_S + r) + SETUP_S for n, r in zip(counts, rests)) + sum(warmups(i, x) for i, x in enumerate(day)) * (WARMUP_S + 30)


def warmups(place: int, x: Slot) -> int:
    """Series de calentamiento: dos en el primer ejercicio grande y una en el segundo. Solo con peso."""
    return max(2 - place, 0) if x.work == COMPOUND and x.chosen.kind == "peso" else 0


def _totals(day: Sequence[Slot], counts: Sequence[int]) -> tuple[dict[str, float], dict[str, float]]:
    return dosis.totals([dosis.Item(x.chosen.key, x.chosen.muscle, x.chosen.also, n) for x, n in zip(day, counts)])


def weekly(p: Program, counts: Sequence[Sequence[int]]) -> dict[str, float]:
    """Las series de cada músculo en una semana completa: 1 al principal y ½ a los secundarios."""
    found: dict[str, float] = {}
    for day, sets in zip(p.routines, counts):
        for group, value in _totals(day, sets)[0].items():
            found[group] = found.get(group, 0.0) + value
    return found


def allocate(p: Program) -> list[list[int]]:
    """Cuántas series lleva cada ejercicio, de 2 a 4, para que la semana se acerque a la meta de cada músculo y cada sesión quepa en
    tu tiempo. Si un músculo va sobrado y otro corto en el mismo día, la serie se cambia de lugar."""
    s, limit = p.settings, p.settings.minutes * 60 * TOLERANCE
    top = MAX_SETS - 1 if s.level == "principiante" else MAX_SETS
    counts = [[MIN_SETS + (s.level != "principiante")] * len(day) for day in p.routines]

    def part(group: str) -> float:
        return weekly(p, counts).get(group, 0.0) / goal_sets(group, s) if group in dosis.MAIN else 9.0

    def group(d: int, i: int) -> str:
        return gym.group_of(p.routines[d][i].chosen.muscle)

    for d, day in enumerate(p.routines):  # primero, que quepa: se quita donde menos falta hace
        while _seconds(day, counts[d], s) > limit and max(counts[d], default=0) > MIN_SETS:
            i = max((i for i in range(len(day)) if counts[d][i] > MIN_SETS), key=lambda i: (part(group(d, i)), day[i].kind != COMPOUND, i))
            counts[d][i] -= 1

    def fits(d: int, i: int, less: int | None = None) -> bool:
        tried = [n + (k == i) - (k == less) for k, n in enumerate(counts[d])]
        muscle = p.routines[d][i].chosen.muscle
        return tried[i] <= top and _seconds(p.routines[d], tried, s) <= limit and _totals(p.routines[d], tried)[1].get(muscle, 0.0) <= gym.SESSION_MAX

    for _ in range(80):
        places = [(part(group(d, i)), counts[d][i], d, i) for d, day in enumerate(p.routines) for i in range(len(day))]
        done = False
        for value, _, d, i in sorted(places):
            if value >= 0.97:
                break
            if fits(d, i):
                counts[d][i] += 1
                done = True
                break
            spare = [k for k in range(len(counts[d])) if k != i and counts[d][k] > MIN_SETS and group(d, k) != group(d, i)
                     and part(group(d, k)) - 1 / goal_sets(group(d, k), s) >= max(value + 0.1, 0.9)]
            swap = next((k for k in sorted(spare, key=lambda k: -part(group(d, k))) if fits(d, i, k)), None)
            if swap is not None:
                counts[d][swap] -= 1
                counts[d][i] += 1
                done = True
                break
        if not done:
            break
    for key in dosis.MAIN:  # desde unas 20 por semana, otra serie casi no suma: mejor una sesión más corta
        while weekly(p, counts).get(key, 0.0) > max(dosis.WEEK_MAX, goal_sets(key, s)):
            places = [(counts[d][i], d, i) for d, day in enumerate(p.routines) for i in range(len(day)) if group(d, i) == key and counts[d][i] > MIN_SETS]
            if not places:
                break
            _, d, i = max(places)
            counts[d][i] -= 1
    return counts


def _reps(x: Slot, s: Settings, sessions: Sequence[progresion.Session]) -> tuple[int, int]:
    """El rango de tu meta. Si buscas músculo y ya tienes el tuyo, el tuyo: crecer, se crece con casi cualquiera."""
    aim = REPS[s.goal][x.work]
    if s.goal != "fuerza" and len(sessions) >= 3:
        low, high, _ = progresion.rep_range(sessions, x.chosen.kind)
        if OWN_RANGE[0] <= low and high <= OWN_RANGE[1]:
            return low, high
    return aim


def _first_time(x: Slot, reps: tuple[int, int], sets: int, today: date) -> progresion.Advice:
    """Un ejercicio que todavía no has hecho en ese gimnasio: el peso lo encuentras tú la primera vez."""
    name, muscle = x.chosen.name, x.chosen.muscle
    multi = progresion.compound(name, muscle)
    series = tuple(progresion.SetPlan("normal", None, reps) for _ in range(sets))
    weighted = x.chosen.kind != "reps"
    plan = f"{sets} × {reps[0]}–{reps[1]}" + ("" if weighted else " repeticiones")
    why = (f"Primera vez en este gimnasio: elige un peso con el que llegues a {reps[0]}–{reps[1]} y sientas que te quedaban unas 2. "
           "Desde la próxima, el peso lo calculo yo." if weighted else f"Primera vez: busca {reps[0]}–{reps[1]} y quédate a unas 2 del fallo.")
    return progresion.Advice(
        exercise=name, group=gym.group_of(muscle), kind=x.chosen.kind, action="nuevo", plan=plan, effort=progresion._effort("repite", multi),
        why=why, notes=(), last="", last_day=today, sessions=0, weight=None, sets=sets, reps=reps, learned=False, e1rm=None, change=None,
        status=None, best="", best_now=False, spark=(), series=series, muscle=muscle, also=x.chosen.also)


@dataclass(frozen=True)
class Suggested:
    """Una rutina sugerida, lista para mostrar o mandar a Hevy."""

    plan: progresion.RoutinePlan
    place: str  # el gimnasio (Program.place)
    index: int  # qué día del programa es: el mismo en todos tus gimnasios
    name: str  # «Torso A»
    slots: tuple[Slot, ...]
    warmups: dict[str, int]  # ejercicio -> series de calentamiento
    templates: dict[str, str]  # ejercicio -> su identificador en Hevy
    pictures: dict[str, str]
    done: int  # cuántas veces la hiciste
    last: date | None


def _aliases(workouts: Sequence[gym.GymWorkout]) -> dict[str, str]:
    """Identificador de Hevy -> el nombre con que lo anotas: Hevy puede traducirlo."""
    return {s.template_id: gym.plain(s.exercise) or s.exercise for w in workouts for s in w.sets if s.template_id}


def suggestions(a: Analysis, ready: progresion.Readiness | None = None) -> list[Suggested]:
    """Tus rutinas sugeridas, gimnasio por gimnasio y en el orden del programa, con el peso, las series y el descanso de hoy."""
    found = programs(a)
    if not found:
        return []
    ctx = progresion.context(a.gym, a.today.date, ready, a.same_gear)
    return [x for p in found for x in _suggest(a, p, ctx)]


def _suggest(a: Analysis, p: Program, ctx: progresion.Context) -> list[Suggested]:
    today, s = ctx.today, p.settings
    there, names, counts = progresion.known_at(ctx, s.place, days=10_000), _aliases(a.gym), allocate(p)
    tired = ctx.ready is not None and ctx.ready.level == "baja"
    pictures = gym.pictures(a.gym)
    out = []
    for at, (title, key, day, sets) in enumerate(zip(p.titles, p.keys, p.routines, counts)):
        advice, warm, ids, seen = [], {}, {}, {}
        for i, (x, n) in enumerate(zip(day, sets)):
            mine = names.get(x.chosen.template, x.chosen.key)
            source = there.get(mine)
            n = max(n - 1, MIN_SETS) if tired else n  # amaneciste mal: una serie menos
            found = None
            if source:
                reps = _reps(x, s, ctx.history.sessions(mine, source))
                found = progresion._advise(mine, source, ctx, sets=n, aim=reps)
                if found and source != key and not found.shared:
                    found = replace(found, shared=f"«{ctx.history.titles.get(source, source)}»")  # de dónde sale su historial
            found = found or _first_time(x, REPS[s.goal][x.work], n, today)
            found = replace(found, rest=rest_for(x.chosen, found.reps or REPS[s.goal][x.work], s), stuck=False)
            name = gym.plain(found.exercise) or found.exercise
            warm[name], ids[name] = warmups(i, x), x.chosen.template
            if image := pictures.get(name) or gym.safe_image(x.chosen.image):
                seen[name] = image
            advice.append(found)
        trained, by_muscle = dosis.totals([progresion.item(x) for x in advice])
        done = ctx.history.workouts.get(key, [])
        muscles = tuple(sorted(((g, v, ctx.weekly.get(g, 0.0)) for g, v in trained.items() if g != "otros"), key=lambda m: -m[1]))
        last = date.fromisoformat(done[-1].date) if done else None
        out.append(Suggested(progresion.RoutinePlan(
            key=key, title=title, sessions=len(done), last=last or today, every=None,
            minutes=_seconds(day, [x.sets for x in advice], s) / 60, exercises=tuple(advice), muscles=muscles,
            load=tuple(sorted(by_muscle.items(), key=lambda m: -m[1]))), p.place, at, p.names[at], day, warm, ids, seen, len(done), last))
    return out


@dataclass(frozen=True)
class Now:
    """Por dónde vas en el programa, sumando todos tus gimnasios."""

    place: str  # el gimnasio donde entrenaste la última vez: el que se muestra primero
    index: int  # el día que sigue
    why: str
    week: dict[int, tuple[date, str]]  # lo que ya hiciste esta semana: día del programa -> (cuándo, en qué gimnasio)


def now(found: Sequence[Suggested], a: Analysis, rest: musculos.Advice | None) -> Now | None:
    """El día que sigue, sin importar en qué gimnasio hiciste los anteriores. Si sus músculos grandes todavía se recuperan, pasa al
    siguiente que ya pueda hacerse."""
    every = programs(a)
    if not every or not found:
        return None
    labels = {p.place: p.settings.place for p in every}
    days = {x.plan.key: x for x in found}
    done = [(date.fromisoformat(w.date), days[key]) for w in sorted(a.gym, key=lambda w: w.start)
            if (key := progresion.routine_key(w.title)) in days and w.date >= every[0].start.isoformat()]
    at_gym = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in a.gym))
    last = next((place for w in sorted(a.gym, key=lambda w: w.start, reverse=True)
                 if (place := gym.plain(at_gym.get(" ".join(w.title.split()), ""))) in labels), every[0].place)
    here = sorted((x for x in found if x.place == last), key=lambda x: x.index)
    since = done[-1][1].index + 1 if done else 0
    order = [here[(since + k) % len(here)] for k in range(len(here))]
    waiting = {m.key for m in rest.waiting} if rest and not rest.pause else set()

    def free(x: Suggested) -> bool:
        main = [gym.group_of(slot.chosen.muscle) for slot in x.slots if slot.work == COMPOUND]
        return sum(g in waiting for g in main) * 2 < max(len(main), 1)

    best = next((x for x in order if free(x)), order[0])
    why = (f"Va antes que «{order[0].name}»: esos músculos todavía se recuperan." if best is not order[0] else
           "Es la que sigue en tu programa." if done else "Es la primera de tu programa.")
    monday = insights.monday(a.today.date)
    return Now(last, best.index, why, {x.index: (when, labels[x.place]) for when, x in done if when >= monday})


def short(p: Program, counts: Sequence[Sequence[int]]) -> list[tuple[str, float, float]]:
    """(músculo, series por semana, su meta) de cada músculo que trabaja el programa, en el orden de siempre."""
    sets = weekly(p, counts)
    return [(g, sets.get(g, 0.0), goal_sets(g, p.settings)) for g in musculos.MAIN if sets.get(g)]


def advice_for(p: Program, counts: Sequence[Sequence[int]]) -> str:
    """Lo que conviene saber si el tiempo no alcanza para todo."""
    low = [g for g, value, goal in short(p, counts) if value < goal * 0.7]
    s = p.settings
    if len(low) < 2:
        return ""
    ways = [*(["más días"] if s.days < 4 else []), *(["sesiones más largas"] if s.minutes < 80 else []),
            *(["descansos más cortos"] if s.rest != "corto" else [])]
    if not ways:
        return ""
    last = " o ".join([", ".join(ways[:-1]), ways[-1]]) if len(ways) > 1 else ways[0]
    return f"Con este tiempo no alcanza para la meta de todos los músculos. Para acercarte más: {last}."


def warmup_sets(x: progresion.Advice, count: int) -> list[tuple[float, int]]:
    """(peso, repeticiones) de las series de calentamiento: 40 y 60% del peso de trabajo, en pesos que existan."""
    if not x.weight or count < 1:
        return []
    found = []
    for part, reps in WARMUPS[-count:]:
        weight = progresion.snap(x.weight * part, x.weight, x.step)
        if 0 < weight < x.weight:
            found.append((weight, reps))
    return found
