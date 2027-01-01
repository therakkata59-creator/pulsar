# Escrito por Matías Hernán
"""Rutinas que sugiere Pulsar, para quien las quiera. Viene apagado: tú decides quién arma tu entrenamiento.

* «Las armo yo»: tus rutinas son tuyas y Pulsar solo las ajusta por dentro (progresion.py, dosis.py).
* «Que las sugiera Pulsar»: dices cuántos días entrenas, tu meta, tu nivel, cuánto tiempo tienes y con qué equipo, y Pulsar
  propone las rutinas con sus ejercicios. Puedes cambiar cualquier ejercicio, hacer otra rutina o volver a las tuyas.

Si entrenas en varios gimnasios, las rutinas son las mismas en todos, con los pesos de cada uno: lo que levantas en uno nunca se mezcla con lo
de otro. Un ejercicio cambia solo donde no se puede hacer, porque falta el equipo o porque lo vetaste ahí. Si prefieres que cada gimnasio tenga
los suyos, se elige. El orden de la semana es uno solo: si hiciste Torso A en uno, en cualquiera te toca Pierna A. Lo que toca lo decides tú:
puedes omitir un entrenamiento, elegir otro o reordenarlos.

Se puede pasar de un modo al otro cuando quieras: el plan queda guardado, con tus cambios, y al volver sigue en la semana donde lo
dejaste. Solo se pierde si lo borras.

Un ejercicio vetado no se vuelve a proponer, en un gimnasio («aquí no está esa máquina») o en ninguno («no me gusta»).

Cada día es una lista de huecos («un compuesto de pecho», «uno de una articulación para bíceps»). Primero van los músculos que quieres
potenciar, porque lo que se hace primero se hace con más fuerza y más repeticiones; después, los compuestos:

* División: la que reparte cada músculo en al menos dos días siempre que se pueda (Schoenfeld y cols., 2016).
* Ejercicios: primero los que ya haces en ese gimnasio, porque ahí se sabe cuánto peso te toca; los nuevos salen de la lista de
  Hevy, si calzan con tu equipo y con lo que quieres cuidar. Se mantienen, o cambian cada 6 semanas o cada semana: tú eliges.
* Partes: cumplir las series de un músculo no basta si todas son de la misma zona. Entre los ejercicios de la semana se busca que cada parte
  tenga el suyo: las cabezas del bíceps y del tríceps, los tres hombros, etc. (partes.py).
* Cansancio: con la misma meta, gana el que cansa menos (catalogo.py), y en una sesión no se juntan dos de los que más cansan.
* Series: de 2 a 4 por ejercicio, repartidas para que cada músculo se acerque a su meta semanal sin pasarse de tu tiempo. La meta sube o
  baja según cómo va la fuerza de ese músculo, y es cero en los que dijiste que no te interesan (avance.py).
* Descarga: si la pides, o cada cierto tiempo, una semana con la mitad de las series y menos peso.
* Correr mejor: piernas con pesos altos (4 a 6 repeticiones en los compuestos), más pantorrillas y el torso con menos series, para
  mantenerlo. Tu plan de carrera ya evita las sesiones rápidas el día después de pierna.
* Repeticiones: las de tu meta. Para ganar músculo se respeta tu rango si ya lo tienes: sirve casi cualquiera de 6 a 30.
* Peso, esfuerzo y descanso: los mismos de progresion.py, con tu historial, tu RPE y cómo amaneciste.

Los ejercicios posibles de cada hueco se guardan al crear el programa. Con eso, qué toca cada semana se calcula siempre igual y
no cambia a mitad de camino. Todo va en la tabla ``meta`` del perfil (``analysis.PROGRAM_KEY``).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from . import avance, catalogo, db, dosis, fuerza, gym, insights, molestia, musculos, partes, progresion, prueba
from .analysis import PROGRAM_KEY, Analysis, exercise_rows, saved_program
from .formats import join_words
from .memoria import once

BAD = "No se entendieron tus respuestas. Vuelve a intentar."
NO_POOL = ("No encontré ejercicios con ese equipo. Marca más equipo o conecta tu llave de Hevy, que trae la lista completa de "
           "ejercicios.")
GOALS = {"musculo": "Ganar músculo", "fuerza": "Ganar fuerza", "grasa": "Perder grasa", "correr": "Correr mejor"}
LEVELS = {"principiante": "Principiante (menos de 1 año)", "intermedio": "Intermedio (1 a 3 años)", "avanzado": "Avanzado (más de 3 años)"}
MINUTES = {40: "40 minutos", 60: "60 minutos", 70: "70 minutos", 80: "80 minutos"}
SPLITS = {"completo": "Cuerpo completo", "torso-pierna": "Torso y pierna", "empuje-tiron-pierna": "Empuje, tirón y pierna",
          "mixta": "Empuje, tirón, pierna y torso"}
BY_DAYS = {1: ("completo",), 2: ("completo", "torso-pierna"), 3: ("completo", "empuje-tiron-pierna"),
           4: ("torso-pierna", "completo"), 5: ("mixta", "completo"), 6: ("empuje-tiron-pierna", "torso-pierna")}
CHANGE = {"seis": "Cada 6 semanas", "fijo": "Nunca", "semana": "Cada semana"}
RESTS = {"recomendado": "El recomendado (2 a 4 min)", "corto": "Más corto, para ahorrar tiempo", "largo": "Más largo"}
SAME = {"si": "Los mismos, siempre que se pueda", "no": "Los de cada gimnasio"}
DELOAD = {"no": "Solo cuando yo la pida", "4": "Cada 4 semanas", "6": "Cada 6 semanas", "8": "Cada 8 semanas"}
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
MADE = progresion.MADE
COMPOUND, SINGLE = "c", "i"
REPS = {"musculo": {COMPOUND: (8, 12), SINGLE: (12, 15)}, "fuerza": {COMPOUND: (4, 6), SINGLE: (10, 12)},
        "grasa": {COMPOUND: (8, 12), SINGLE: (12, 15)}, "correr": {COMPOUND: (4, 6), SINGLE: (8, 12)}}
# «Correr mejor»: las piernas con pesos altos y el torso solo para mantenerlo, así el gimnasio no le quita frescura a tus salidas
RUNNER = {"pantorrillas": 1.25, "pecho": 0.6, "espalda": 0.6, "hombros": 0.6, "biceps": 0.6, "triceps": 0.6}
STRAIGHT = ("fuerza", "correr")  # las metas que usan siempre su rango de repeticiones, no el tuyo
OWN_RANGE = (6, 20)  # para ganar músculo, tu rango de siempre vale si cae aquí (Lopez y cols., 2021)
SETTLED = progresion.SETTLED  # desde aquí la meta de cada ejercicio no se mueve sola; en un plan de antes, sigue la que ya te había dado
SLOTS = {40: 4, 60: 6, 70: 7, 80: 8}
MIN_SETS, MAX_SETS = 2, 4
BLOCK_WEEKS = 6
KEEP, ROTATE = 6, 3  # ejercicios posibles que se guardan por hueco, y entre cuántos se va rotando
KNOWN_SESSIONS = 2
SET_S, SETUP_S = 45, 60  # lo que dura una serie y cambiar de ejercicio
SPARE_S = 90  # lo que se deja libre al repartir las series, por cada una de las primeras de los ejercicios grandes; después solo se suma
TOLERANCE = 1.08  # cuánto se puede pasar del tiempo que dijiste
WARMUPS = ((0.4, 8), (0.6, 5))  # (parte del peso de trabajo, repeticiones)
LAST_WARMUP = (0.8, 2)  # una más, antes de la serie pesada del foco de fuerza
FIRST_WARMUPS = 2  # las del primer ejercicio de cada músculo
KINDS = frozenset({"weight_reps", "bodyweight_reps", "reps_only", "bodyweight_assisted_reps"})  # los que se proponen solos
VERSION = 5  # 2: las mismas rutinas en todos tus gimnasios. 3: potenciar un músculo ya no deja a otro sin su único ejercicio del día. 4: abductores. 5: trapecios
LIGHT = {"minutos", "descanso", "descarga"}  # cambiar esto no hace partir tus semanas de cero
PARTS = ("v", "inicio", "ajustes", "musculos", "gimnasios", "descargas", "orden", "sigue", "dentro", "pausa", "antes")
REMEMBER = 3  # cuántos planes anteriores se recuerdan, por si vuelves a las mismas respuestas
NAMES = {"quad": "quadriceps", "ham": "hamstrings", "glu": "glutes", "cal": "calves", "add": "adductors", "abd": "abductors", "che": "chest", "lat": "lats",
         "up": "upper_back", "sho": "shoulders", "bic": "biceps", "tri": "triceps", "abs": "abdominals", "tra": "traps"}
NEAR = {"glutes": ("abductors",), "lats": ("upper_back",), "upper_back": ("lats", "traps"), "adductors": ("abductors", "glutes"),
        "abductors": ("adductors",)}
FOCUS = {"trapecios": ("traps", SINGLE), "pecho": ("chest", SINGLE), "espalda": ("lats", COMPOUND), "hombros": ("shoulders", SINGLE), "biceps": ("biceps", SINGLE),
         "triceps": ("triceps", SINGLE), "cuadriceps": ("quadriceps", SINGLE), "isquios": ("hamstrings", SINGLE),
         "gluteos": ("glutes", COMPOUND), "pantorrillas": ("calves", SINGLE), "abdomen": ("abdominals", SINGLE),
         "antebrazos": ("forearms", SINGLE), "abductores": ("abductors", SINGLE), "aductores": ("adductors", SINGLE)}
WITH = {"trapecios": "espalda", "antebrazos": "espalda", "abductores": "cuadriceps", "aductores": "cuadriceps"}  # los chicos, si los quieres potenciar, van el día de estos
SMALL_SETS = 8.0  # y llegan hasta estas series por semana, contando las ½: una decisión de Pulsar, no de un estudio
MAX_GYMS, MAX_NAME = 4, 40
EVERYWHERE = "*"  # un veto que vale en todos tus gimnasios
FOCUS_AT = 3  # el lugar de los músculos que potencias: entran incluso en las sesiones de 40 minutos
HARDEST = {"fuerza": 2}  # cuántos ejercicios de los que más cansan caben en una sesión (si no se dice, 1)
HOLD_S = (20, 40)  # segundos de un ejercicio que se aguanta, la primera vez

# Los huecos de cada día, del más al menos importante: con menos tiempo se usan los primeros.
FULL = ("quad.c che.c lat.c ham.i sho.i tri.i abs.i bic.i", "ham.c sho.c up.c quad.i bic.i cal.i che.i abs.i",
        "quad.c up.c che.c ham.i tri.i sho.i cal.i bic.i", "glu.c lat.c sho.c quad.i che.i abs.i bic.i cal.i",
        "ham.c che.c up.c sho.i quad.i tri.i cal.i abs.i")
UPPER = ("che.c lat.c sho.c up.c tri.i bic.i che.i sho.i", "up.c che.c lat.c sho.i bic.i tri.i che.i sho.c",
         "lat.c sho.c che.c up.c bic.i tri.i sho.i che.i")
LEG_DAY = "quad.c ham.c quad.i cal.i abs.i ham.i glu.c add.i"  # si hay un solo día de pierna en la semana
# Con dos o más, lo que se suma va a otros músculos en vez de repetir los mismos: abductores un día y aductores el otro.
LOWER = ("quad.c ham.c quad.i cal.i abs.i abd.i glu.c add.i ham.i", "ham.c quad.c ham.i cal.i glu.c quad.i add.i abs.i glu.i",
         "glu.c quad.c ham.i cal.i abs.i quad.i abd.i ham.c add.i")
PUSH = ("che.c sho.c tri.i che.i sho.i tri.i che.c sho.i", "sho.c che.c che.i tri.i sho.i tri.i che.c sho.i")
# Los encogimientos («tra.i») no ocupan un hueco: se suman un día de tirón si todavía alcanza el tiempo (_slots).
PULL = ("tra.i lat.c up.c bic.i sho.i bic.i abs.i lat.c up.c", "up.c lat.c sho.i bic.i bic.i abs.i up.c lat.c")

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
    ("abductors", SINGLE): ("hip abduction machine",),
    ("traps", SINGLE): ("shrug dumbbell", "shrug barbell", "shrug machine", "shrug cable", "shrug smith machine"),
    ("forearms", SINGLE): ("seated palms up wrist curl",),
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
    focus: tuple[str, ...] = ()  # los músculos que quieres potenciar
    place: str = ""  # el gimnasio, con el nombre que lleva al final de tus rutinas
    change: str = "seis"
    rest: str = "recomendado"
    news: str = "mezclar"
    equipment: tuple[str, ...] = tuple(EQUIPMENT)
    care: tuple[str, ...] = ()
    skip: tuple[str, ...] = ()  # los que no te interesan
    same: str = "si"  # los mismos ejercicios en todos tus gimnasios
    deload: str = "no"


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


def muscle_choice(more: Any, no: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(los músculos que quieres potenciar, los que no te interesan). Si uno está en las dos listas, no te interesa."""
    more = [more] if isinstance(more, str) and more else more or []
    skip = _many(no or [], avance.CHOICE)
    if len(set(skip) & set(avance.MAIN)) > len(avance.MAIN) - 2:
        raise ValueError("Deja al menos dos músculos para entrenar.")
    return tuple(x for x in _many(more, avance.CHOICE) if x not in skip), skip


def settings(value: Mapping[str, Any], places: Sequence[str]) -> list[Settings]:
    """Lo que mandó la página, revisado: lo mismo para todos tus gimnasios, salvo el equipo de cada uno. ValueError (con un mensaje
    para mostrar) si no tiene sentido."""
    days = _pick(value.get("dias"), BY_DAYS, int)
    split = str(value.get("division") or "")
    care = _many(value.get("cuidar") or [], CARE)
    more, no = muscle_choice(value.get("foco"), value.get("sin"))
    same, deload = _pick(value.get("iguales") or "si", SAME), _pick(value.get("descarga") or "no", DELOAD)
    return [Settings(days, _pick(value.get("meta"), GOALS), _pick(value.get("nivel"), LEVELS), _pick(value.get("minutos"), MINUTES, int),
                     split if split in BY_DAYS[days] else BY_DAYS[days][0], more, name,
                     _pick(value.get("cambio"), CHANGE), _pick(value.get("descanso"), RESTS), _pick(value.get("nuevos"), NEWS),
                     gear, care, no, same, deload) for name, gear in _gyms(value.get("gimnasios"), places)]


def _days(s: Settings) -> list[tuple[str, str]]:
    """(nombre, huecos) de cada día del programa."""
    letters = "ABCDE"
    if s.split == "completo":
        return [("Cuerpo completo" + (f" {letters[i]}" if s.days > 1 else ""), FULL[i]) for i in range(s.days)]
    if s.split == "torso-pierna":
        return [(f"{name} {letters[i]}" if s.days > 2 else name, part[i]) for i in range(s.days // 2)
                for name, part in (("Torso", UPPER), ("Pierna", LOWER if s.days > 3 else (LEG_DAY,)))]
    if s.split == "mixta":
        return [("Empuje", PUSH[0]), ("Tirón", PULL[0]), ("Pierna A", LOWER[0]), ("Torso", UPPER[1]), ("Pierna B", LOWER[1])]
    return [(f"{name} {letters[i]}" if s.days > 3 else name, part[i]) for i in range(s.days // 3)
            for name, part in (("Empuje", PUSH), ("Tirón", PULL), ("Pierna", LOWER if s.days > 5 else (LEG_DAY,)))]


def _slots(s: Settings, text: str) -> list[tuple[str, str]]:
    """(músculo, compuesto o de una articulación) de los huecos que caben en tu tiempo. Primero lo que quieres potenciar y, dentro de
    eso y de lo demás, los compuestos. Lo que no te interesa deja su lugar a lo que sigue. Si por lo que potencias otro músculo se
    queda sin su ejercicio del día, se suma uno más cuando alcanza el tiempo; si no alcanza, sale uno que se repite. Los encogimientos van
    al final y solo si caben: nunca le quitan el lugar a otro."""
    group = gym.group_of
    found = [(NAMES[muscle], kind) for muscle, kind in (x.split(".") for x in text.split())]
    last = [x for x in found if x[0] == "traps" and "trapecios" not in (*s.skip, *s.focus)]
    found = [x for x in found if x[0] != "traps"]

    def fits(chosen: Iterable[tuple[str, str]]) -> bool:
        return sum((MIN_SETS + (kind != COMPOUND)) * (SET_S + _pace(kind, s)) + SETUP_S for _, kind in chosen) <= s.minutes * 60 * TOLERANCE

    day = {group(m) for m, _ in found}
    found = [x for x in found if group(x[0]) not in s.skip]
    room = SLOTS[s.minutes]
    usual = found[:room]
    small = {k for k in s.focus if WITH.get(k) in day}
    found = [x for x in found if group(x[0]) not in small]  # un ejercicio al día les basta: sube de lugar, no se repite
    for at, key in enumerate(k for k in s.focus if k in day or k in small):
        found.insert(min(FOCUS_AT, len(found)) + at, FOCUS[key])
    if len(found) < 4:  # casi todo lo de ese día no te interesa: se completa con el resto del cuerpo
        more = [(NAMES[muscle], kind) for x in FULL for muscle, kind in (y.split(".") for y in x.split())]
        found += [x for x in more if group(x[0]) not in s.skip][:4 - len(found)]
    now = {m for m, _ in found[:room]}
    if lost := next((x for x in usual if x[0] not in now), None):
        if fits((*found[:room], lost)):
            found, room = [*found[:room], lost], room + 1
        elif twin := [i for i, x in enumerate(found[:room]) if x in found[:i] and group(x[0]) not in s.focus]:
            found = [*(x for i, x in enumerate(found[:room]) if i != twin[-1]), lost]
    found = found[:room]
    if last and fits((*found, *last)):
        found += last
    return sorted(found, key=lambda x: (group(x[0]) not in s.focus, x[1] != COMPOUND))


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

    @property
    def fatigue(self) -> int:
        return catalogo.fatigue(self.name, self.muscle, self.equipment, compound=self.category == COMPOUND)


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
    return _done_at(progresion.context(workouts, today), place)


def _done_at(ctx: progresion.Context, place: str) -> list[Option]:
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


_KIND = {"weight_reps": "peso", "bodyweight_assisted_reps": "asistido", "duration": "tiempo", "weight_duration": "tiempo",
         "distance_duration": "distancia", "short_distance_weight": "distancia"}


def _parse(rows: Iterable[Mapping[str, Any]], kinds: frozenset[str] = KINDS) -> list[Option]:
    found = []
    for r in rows:
        if r["kind"] not in kinds or not r["title"] or not r["muscle"]:
            continue
        try:
            also = tuple(str(m) for m in json.loads(r["secondary"] or "[]"))
        except ValueError:
            also = ()
        found.append(Option(gym.plain(r["title"]), r["title"], r["muscle"], also, progresion.equipment(r["title"], r["equipment"]),
                            _KIND.get(r["kind"], "reps"), r["template_id"], r["url"] or ""))
    return found


def every_exercise(rows: Iterable[Mapping[str, Any]], workouts: Sequence[gym.GymWorkout]) -> list[Option]:
    """Todos los ejercicios: la lista completa, los que creaste tú y los que has hecho. Los que ya haces van con el nombre que les das."""
    names = {s.template_id: s.exercise for w in workouts for s in w.sets if s.template_id}
    found: dict[str, Option] = {}
    for x in _parse(rows, catalogo.KINDS):
        name = names.get(x.template, x.name)
        x = replace(x, key=gym.plain(name) or x.key, name=name)
        found.setdefault(x.key, x)
    for s in (s for w in workouts for s in w.sets):  # lo importado de un archivo no trae identificador
        key = gym.plain(s.exercise) or s.exercise
        if key not in found:
            kind = progresion._kind([s], s.exercise) or "distancia"
            found[key] = Option(key, s.exercise, s.muscle, s.secondary, progresion.equipment(s.exercise, s.equipment), kind, s.template_id or "", s.image or "")
    return list(found.values())


def _new(catalogue: Sequence[Option], muscle: str, kind: str, whole: Sequence[Option] = ()) -> list[Option]:
    """Los de la lista que sirven para ese hueco: los conocidos, en su orden, o, si no hay ninguno, cualquier otro del mismo tipo. ``whole``: la lista
    completa, para saber cuál es cada uno de los conocidos: si vetaste las dominadas, no va en su lugar una variante de ellas."""
    alike = [x for x in catalogue if x.muscle == muscle and x.category == kind and not catalogo.odd(x.name)]
    own = [x for x in alike if x.template.startswith(catalogo.OWN)]
    if own:
        return own  # la lista de Pulsar ya viene en orden
    found, can = [], {x.key for x in catalogue}
    for words in KNOWN_GOOD.get((muscle, kind), ()):
        fits = [x for x in whole or catalogue if set(words.split()) <= set(x.key.split())]
        if fits and (best := min(fits, key=lambda x: (len(x.key.split()), x.key))).key in can:
            found.append(best)
    return list(dict.fromkeys(found)) or sorted(alike, key=lambda x: (len(x.key.split()), x.key))


def _fresh(catalogue: Sequence[Option], muscle: str, kind: str, s: Settings, whole: Sequence[Option] = ()) -> list[Option]:
    """Los nuevos de un hueco. Si la meta no es fuerza, van antes los que rindieron más en los estudios y al final los que más cansan; al
    principio, además, los que no son con barra: se aprenden más rápido."""
    found = _new(catalogue, muscle, kind, whole)
    if s.goal != "fuerza":
        found.sort(key=lambda x: (not catalogo.proven(x.name, x.muscle), x.fatigue == catalogo.HIGH))
    if s.level == "principiante":
        found.sort(key=lambda x: x.equipment == "barbell")
    return list(dict.fromkeys(found))


def _options(muscle: str, kind: str, yours: Sequence[Option], catalogue: Sequence[Option], s: Settings,
             refused: frozenset[str] = frozenset(), keep: int = KEEP) -> list[Option]:
    """Los ejercicios posibles de un hueco: los tuyos y, entremedio o al final, los nuevos. Si no hay ninguno de ese tipo, sirve
    otro del mismo músculo o de uno vecino."""
    mine = [x for x in yours if _allowed(x, s, refused)]
    had = {x.template for x in mine if x.template} | {x.key for x in mine}
    fresh = [x for x in catalogue if x.template not in had and x.key not in had and _allowed(x, s, refused)]
    for muscles, kinds in (((muscle,), (kind,)), ((muscle,), (COMPOUND, SINGLE)), (NEAR.get(muscle, ()), (kind,))):
        old = [x for x in mine if x.muscle in muscles and x.category in kinds]
        new = [x for m in muscles for k in kinds for x in _fresh(fresh, m, k, s, catalogue)]
        if not old and not new:
            continue
        if s.news == "faltan":
            return partes.varied(old or new, keep)
        if kind == COMPOUND:  # en los grandes conviene seguir con lo que ya dominas
            return partes.varied([*old[:KEEP - 2], *new, *old[KEEP - 2:]], keep)
        mixed = [x for pair in zip(old, new) for x in pair]
        return partes.varied([*mixed, *old[len(new):], *new[len(old):]], keep)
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


def _pools(workouts: Sequence[gym.GymWorkout], every: Sequence[Settings], today: date) -> list[list[Option]]:
    """Los ejercicios que ya haces, para cada gimnasio. Si quieres los mismos en todos, cuentan los de todos juntos."""
    mine = [_yours(workouts, s.place, today) for s in every]
    if every[0].same == "no" or len(every) == 1:
        return mine
    total: dict[str, Option] = {}
    for x in (x for found in mine for x in found):
        total[x.key] = replace(total.get(x.key, x), sessions=x.sessions + (total[x.key].sessions if x.key in total else 0))
    return [sorted(total.values(), key=lambda x: (-x.sessions, x.key))] * len(every)


def _shared(found: list[list[Option]]) -> list[list[Option]]:
    """Primero los que se pueden hacer en todos los gimnasios, en el mismo orden; después, los de cada uno."""
    has = [{x.key for x in options} for options in found if options]
    both = set.intersection(*has) if has else set()
    ahead = partes.varied([x for x in next((o for o in found if o), []) if x.key in both], KEEP)
    return [partes.varied([*ahead, *[x for x in options if x.key not in both]], KEEP) if options else [] for options in found]


def create(conn: sqlite3.Connection, every: Sequence[Settings], today: date, bans: Sequence[Mapping[str, str]] = ()) -> dict[str, Any]:
    """Las rutinas de cada gimnasio, con los ejercicios posibles de cada hueco. Los huecos son los mismos en todos."""
    workouts, catalogue = gym.load_workouts(conn), _catalogue(conn)
    s = every[0]
    pools, there = _pools(workouts, every, today), [{x.key: x.sessions for x in _yours(workouts, g.place, today)} for g in every]
    refused = [_refused(bans, g.place) for g in every]
    gyms: list[dict[str, Any]] = [{"nombre": g.place, "equipo": list(g.equipment), "rutinas": [], "cambios": {}, "relevos": {}} for g in every]
    for name, text in _days(s):
        holes: list[list[dict[str, Any]]] = [[] for _ in every]
        for muscle, kind in _slots(s, text):
            found = [_options(muscle, kind, pool, catalogue, g, no, KEEP if s.same == "no" else 40) for pool, g, no in zip(pools, every, refused)]
            if not any(found):
                continue
            for at, options in enumerate(found if s.same == "no" else _shared(found)):
                holes[at].append({"musculo": muscle, "tipo": kind, "opciones": [_as_json(replace(x, sessions=there[at].get(x.key, 0))) for x in options]})
        for g, entry, slots in zip(every, gyms, holes):
            if sum(bool(x["opciones"]) for x in slots) < 2:
                raise ValueError(NO_POOL if len(every) == 1 else f"En {g.place}: {NO_POOL[0].lower()}{NO_POOL[1:]}")
            title = f"{PREFIX} {name}" + (f" ({g.place})" if g.place else "")
            entry["rutinas"].append({"titulo": title, "nombre": name, "huecos": slots})
    return {"v": VERSION, "rev": 1, "modo": "pulsar", "inicio": today.isoformat(), "ajustes": {
        "dias": s.days, "meta": s.goal, "nivel": s.level, "minutos": s.minutes, "division": s.split,
        "cambio": s.change, "descanso": s.rest, "nuevos": s.news, "cuidar": list(s.care), "iguales": s.same, "descarga": s.deload},
        "musculos": {"mas": list(s.focus), "no": list(s.skip)}, "gimnasios": gyms, "vetados": [dict(b) for b in bans]}


def _sign(raw: Mapping[str, Any]) -> str:
    """Lo que respondiste para armar un plan, para reconocerlo si vuelves a responder lo mismo."""
    return json.dumps([raw.get("ajustes"), raw.get("musculos"), sorted((x["nombre"], sorted(x["equipo"])) for x in raw["gimnasios"])], sort_keys=True, ensure_ascii=False)


def _memory(now: Mapping[str, Any], before: Sequence[Program], today: date) -> dict[str, Any]:
    """El plan que dejas, resumido: en cada hueco, el ejercicio que tenía, y en qué semana ibas. Si vuelves a esas respuestas, sigue tal como estaba."""
    gyms = []
    for entry, p in zip(now["gimnasios"], before):
        chosen = {x.key: _as_json(x.chosen) for r in p.routines for x in r}
        gyms.append({"nombre": entry["nombre"], "cambios": {k: v for k, v in entry["cambios"].items() if chosen.get(k, {}).get("k") == v}, "rutinas": [
            {"nombre": day["nombre"], "huecos": [{"musculo": x["musculo"], "tipo": x["tipo"], "opciones": [chosen[k]] if (k := f"{d}-{n}") in chosen else []}
                                                 for n, x in enumerate(day["huecos"])]} for d, day in enumerate(entry["rutinas"])]})
    return {"firma": _sign(now), "gimnasios": gyms, "dentro": now.get("dentro") or {}, "inicio": now["inicio"], "pausa": _paused(now, today), "dejado": today.isoformat()}


def rebuild(conn: sqlite3.Connection, now: Mapping[str, Any], every: Sequence[Settings], today: date, *, restart: bool, same: bool = False) -> dict[str, Any]:
    """Arma el plan de nuevo sin perder lo tuyo: los vetados, el orden y, en cada hueco del mismo músculo, el ejercicio que tenía, si todavía
    calza con tus respuestas. Si vuelves a unas que ya usaste, lo que falte sale de ese plan. ``restart``: las semanas parten de cero, salvo que
    solo cambies tus minutos o descansos, o que vuelvas a un plan de antes: sigue en la semana donde lo dejaste. ``same``: no cambiaste nada tú,
    así que cada ejercicio de hoy sigue."""
    fresh = create(conn, every, today, _as_bans(now))
    fresh["rev"] = int(now.get("rev") or 0) + 1
    fresh["descargas"] = [x.isoformat() for x in sorted(avance.deload_weeks(now, today))]
    before = _programs(now, today)
    past = [x for x in now.get("antes") or [] if isinstance(x, Mapping)] if before else []
    back = next((x for x in past if x.get("firma") == _sign(fresh)), None)
    if before and list(before[0].names) == [d["nombre"] for d in fresh["gimnasios"][0]["rutinas"]]:
        fresh.update({k: now[k] for k in ("orden", "sigue") if k in now})
    if not restart:
        fresh.update({k: now[k] for k in ("inicio", "pausa", "detenido", "modo") if k in now})
    elif before and all(now["ajustes"].get(k) == v for k, v in fresh["ajustes"].items() if k not in LIGHT):
        fresh.update(inicio=now["inicio"], pausa=_paused(now, today))
    elif back and back.get("inicio") and back.get("dejado"):
        fresh.update(inicio=back["inicio"], pausa=_paused({"pausa": back.get("pausa"), "detenido": back["dejado"]}, today))
    old = {gym.plain(x["nombre"]): x for x in now.get("gimnasios") or []} if before else {}
    picks = {gym.plain(p.place): {x.key: x.chosen.key for r in p.routines for x in r} for p in before}
    turns = dict(zip((COMPOUND, SINGLE), _turns(every[0].change, _weeks_in(fresh, today))))
    legacy = int(now.get("v") or 1) < 2  # antes de la 2, cada gimnasio tenía sus propios ejercicios
    apart = every[0].same == "si" and (now.get("ajustes") or {}).get("iguales") == "no"  # eran distintos y ahora los quieres iguales
    first = next(iter(old), None) if every[0].same == "si" else None  # un gimnasio nuevo parte con los del primero
    again = {gym.plain(x["nombre"]): x for x in back["gimnasios"]} if back else {}
    kept: dict[str, dict[str, Any]] = {}  # hueco -> el ejercicio que elegiste a mano, en cualquiera de tus gimnasios
    moved: dict[int, dict[int, int]] = {}  # rutina -> dónde quedó cada hueco, para no perder el orden que les diste

    def keep(entry: dict[str, Any], slot: str, option: dict[str, Any], mine: bool) -> None:
        options = _hole(entry, slot)["opciones"]
        if not any(x["k"] == option["k"] for x in options):
            options[KEEP - 1:] = [option]
        if mine:
            entry["cambios"][slot] = option["k"]
            kept.setdefault(slot, option)
        else:
            entry["relevos"][slot] = {"k": option["k"], "t": turns[_hole(entry, slot)["tipo"]], "p": 1}

    for g, entry in zip(every, fresh["gimnasios"]):
        place, no = gym.plain(entry["nombre"]), _refused(fresh["vetados"], g.place)
        new = place not in old
        was, had = old.get(first if new else place), again.get(place)
        at_first = first if new else place
        for d, day in enumerate(entry["rutinas"]):
            seen: set[int] = set()  # los huecos que ya tienen su par en el plan de antes: aunque uno sea tuyo y el de al lado no, cada uno sigue en su lugar
            taken: set[int] = set()
            used: set[str] = set()
            for n, hole in enumerate(was["rutinas"][d]["huecos"] if was and d < len(was["rutinas"]) and was["rutinas"][d]["nombre"] == day["nombre"] else ()):
                at = next((i for i, x in enumerate(day["huecos"]) if i not in seen and (x["musculo"], x["tipo"]) == (hole["musculo"], hole["tipo"])), None)
                seen.update([] if at is None else [at])
                mine = None if new else was["cambios"].get(f"{d}-{n}")
                key = mine or ("" if legacy or apart else picks.get(at_first, {}).get(f"{d}-{n}", ""))
                option = next((x for x in hole["opciones"] if x["k"] == key), None)
                if at is None or option is None:
                    continue
                if not mine and not same and not _allowed(_from_json(option), g, no):
                    continue
                taken.add(at)
                used.add(key)
                moved.setdefault(d, {}).setdefault(n, at)
                keep(entry, f"{d}-{at}", option, bool(mine))
            for n, hole in enumerate(had["rutinas"][d]["huecos"] if had and d < len(had["rutinas"]) else ()):
                if n in taken or n >= len(day["huecos"]) or day["huecos"][n]["musculo"] != hole["musculo"] or not hole["opciones"]:
                    continue
                option = hole["opciones"][0]
                if option["k"] not in used and _allowed(_from_json(option), g, no):
                    used.add(option["k"])
                    keep(entry, f"{d}-{n}", option, had["cambios"].get(f"{d}-{n}") == option["k"])
    if inside := {**(back.get("dentro") or {} if back else {}), **{
            str(d): [f"{d}-{at[n]}" for x in order if (n := int(x.split("-")[1])) in at]
            for d, at in moved.items() if (order := (now.get("dentro") or {}).get(str(d)))
            and not (back and len(fresh["gimnasios"][0]["rutinas"][d]["huecos"]) > len(at) and str(d) in (back.get("dentro") or {}))}}:
        fresh["dentro"] = inside
    if before:
        try:
            left = _memory(now, before, today)
            fresh["antes"] = [left, *(x for x in past if x.get("firma") not in (left["firma"], _sign(fresh)))][:REMEMBER] if left["firma"] != _sign(fresh) else past
        except (KeyError, TypeError, AttributeError):
            pass  # un plan antiguo sin todas sus partes: no hay nada que recordar
    if legacy and every[0].same == "si":  # antes cada gimnasio tenía los suyos: lo que elegiste en uno vale también en los demás
        for g, entry in zip(every, fresh["gimnasios"]):
            no = _refused(fresh["vetados"], g.place)
            for slot, option in kept.items():
                hole = _hole(entry, slot)
                if slot in entry["cambios"] or not hole or not _allowed(replace(_from_json(option), sessions=1), g, no):
                    continue
                if not any(x["k"] == option["k"] for x in hole["opciones"]):
                    hole["opciones"][KEEP - 1:] = [{**option, "v": 0}]
                entry["cambios"][slot] = option["k"]
    return fresh


def upgrade(conn: sqlite3.Connection, today: date | None = None) -> bool:
    """Un plan armado por una versión anterior se pone al día: las mismas rutinas en todos tus gimnasios. True si cambió algo."""
    now = saved_program(conn)
    if not now or not now.get("gimnasios") or now.get("v") == VERSION:
        return False
    today = today or date.today()
    try:
        every = [p.settings for p in _programs(now, today)]
        fresh = rebuild(conn, now, every, today, restart=False, same=int(now.get("v") or 1) >= 2) if every else None
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        fresh = None  # dañado, o ya no hay con qué armarlo: queda como estaba
    if fresh is None:
        return False
    _store(conn, fresh)
    return True


def _store(conn: sqlite3.Connection, value: Mapping[str, Any]) -> None:
    with conn:
        db.set_meta(conn, PROGRAM_KEY, json.dumps(value, ensure_ascii=False))


def _hole(entry: Mapping[str, Any], slot: str) -> dict[str, Any]:
    found = re.fullmatch(r"(\d{1,2})-(\d{1,2})", slot)
    try:
        return entry["rutinas"][int(found[1])]["huecos"][int(found[2])] if found else {}
    except IndexError:
        return {}


def _after_bans(conn: sqlite3.Connection, gyms: Mapping[str, dict[str, Any]], bans: Sequence[Mapping[str, str]], before: Sequence[Program],
                today: date) -> None:
    """Saca de las rutinas lo que vetaste y pone otro en su lugar; todo lo demás queda como estaba. Con los mismos ejercicios en todos
    tus gimnasios, el reemplazo también es el mismo."""
    workouts, catalogue = gym.load_workouts(conn), _catalogue(conn)
    every = [p.settings for p in before]
    pools, same = _pools(workouts, every, today), every[0].same == "si"
    turns = dict(zip((COMPOUND, SINGLE), _turns(every[0].change, before[0].week - 1)))
    used = {x.chosen.key for p in before for r in p.routines for x in r}
    for d in range(len(before[0].titles)):
        for n in range(max(len(g["rutinas"][d]["huecos"]) for g in gyms.values())):
            slot, lists = f"{d}-{n}", []
            for p, pool in zip(before, pools):
                entry, no = gyms[p.place], _refused(bans, p.place)
                hole = _hole(entry, slot)
                if not hole:
                    continue
                options = [_from_json(x) for x in hole["opciones"]]
                left = [x for x in options if not {x.key, x.template} & no]
                now = next((x.chosen for r in p.routines for x in r if x.key == slot), None)
                if len(left) < len(options):
                    have = {x.key for x in left}
                    left += [x for x in _options(hole["musculo"], hole["tipo"], pool, catalogue, p.settings, no, 40) if x.key not in have]
                if entry["cambios"].get(slot) and not any(x.key == entry["cambios"][slot] for x in left):
                    del entry["cambios"][slot]
                stays = now is not None and any(x.key == now.key for x in left)
                lists.append((entry, hole, left, now, stays, {x.chosen.key for x in p.routines[d]}))
            gone = [x for x in lists if not x[4] and x[2]]
            if same and gone:  # el que se va en uno se va en todos, salvo donde lo elegiste tú
                gone = [x for x in lists if x[2] and slot not in x[0]["cambios"]]
            both = set.intersection(*({x.key for x in left} for _, _, left, *_ in gone)) if same and gone else set()
            for entry, hole, left, now, stays, day in lists:
                turn = turns[hole["tipo"]]
                if not any(entry is x[0] for x in gone):
                    if now and stays and slot not in entry["cambios"]:
                        entry.setdefault("relevos", {})[slot] = {"k": now.key, "t": turn, "p": 1}
                    hole["opciones"] = [_as_json(x) for x in sorted(left, key=lambda x: not (now and x.key == now.key))[:KEEP]] if now and stays else [
                        _as_json(x) for x in left[:KEEP]]
                    continue
                order = [x for x in left if x.key in both] or left
                fresh = next((x for x in order if x.key not in used), None) or next((x for x in order if x.key not in day), None) or order[0]
                entry.setdefault("relevos", {})[slot] = {"k": fresh.key, "t": turn}
                hole["opciones"] = [_as_json(x) for x in [fresh, *[y for y in left if y.key != fresh.key]][:KEEP]]
            used |= {x[0]["relevos"][slot]["k"] for x in gone if slot in x[0].get("relevos", {})}


def _edit(conn: sqlite3.Connection, now: dict[str, Any], value: Mapping[str, Any], today: date) -> dict[str, Any]:
    """Los ejercicios que cambiaste, vetaste o volviste a permitir, y el orden de tus entrenamientos."""
    gone = ValueError("Ese ejercicio ya no está entre los posibles. Recarga la página.")
    gyms = {gym.plain(x["nombre"]): x for x in now.get("gimnasios") or []}
    bans = _as_bans(now)
    was, before, workouts = list(bans), _programs(now, today), gym.load_workouts(conn)
    full = {x.key: x for x in every_exercise(exercise_rows(conn), workouts)}
    known = {x["k"]: _from_json(x) for g in gyms.values() for day in g["rutinas"] for slot in day["huecos"] for x in slot["opciones"]}
    everything = {**known, **full}
    places = {**{gym.plain(x): x for x in places_of(workouts)}, **{k: g["nombre"] for k, g in gyms.items()}} or {"": ""}

    def asked(name: str) -> list[tuple[str, str]]:
        found = value.get(name) or []
        if not isinstance(found, list) or not all(isinstance(x, Mapping) and isinstance(x.get("k"), str) and isinstance(x.get("donde"), str) for x in found):
            raise ValueError(BAD)
        return [(x["k"], x["donde"]) for x in found]

    def chosen(name: str) -> list[tuple[str, str, str]]:
        found = value.get(name) or {}
        if not isinstance(found, Mapping):
            raise ValueError(BAD)
        if any(place not in gyms or not isinstance(slots, Mapping) for place, slots in found.items()):
            raise gone
        return [(place, str(slot), str(key)) for place, slots in found.items() for slot, key in slots.items()]

    def put(place: str, hole: dict[str, Any], x: Option) -> None:
        x = next((y for y in _yours(workouts, gyms[place]["nombre"], today) if y.key == x.key), replace(x, sessions=0))
        hole["opciones"] = [*[o for o in hole["opciones"] if o["k"] != x.key][:KEEP - 1], _as_json(x)]

    if value.get("libres") or value.get("cambios"):  # cambiar uno no mueve los demás
        turns = dict(zip((COMPOUND, SINGLE), _turns(before[0].settings.change, before[0].week - 1))) if before else {}
        for p in before:
            for x in (x for r in p.routines for x in r if x.key not in gyms[p.place]["cambios"]):
                gyms[p.place].setdefault("relevos", {})[x.key] = {"k": x.chosen.key, "t": turns[x.kind], "p": 1}
    for place, slot, key in chosen("libres"):  # los que buscaste en la lista completa: manda tu elección, calce o no con el equipo
        hole, x = _hole(gyms[place], slot), full.get(key)
        if not hole or x is None:
            raise gone
        if x.kind == "distancia":
            raise ValueError(f"{x.name} se mide en distancia: súmalo el día que entrenes, con «Agregar ejercicio».")
        put(place, hole, x)
        gyms[place]["cambios"][slot] = key
        lifted = [b for b in bans if b["donde"] in (EVERYWHERE, place) and {b["k"], b["id"]} & {v for v in (x.key, x.template) if v}]
        bans = [b for b in bans if b not in lifted]  # elegirlo aquí levanta el veto aquí; en los demás gimnasios sigue
        bans += [{**b, "donde": other} for b in lifted if b["donde"] == EVERYWHERE for other in gyms if other != place]
    for place, slot, key in chosen("cambios"):
        hole = _hole(gyms[place], slot)
        if not hole or key not in everything:
            raise gone
        if not any(x["k"] == key for x in hole["opciones"]):  # lo elegiste en otro gimnasio: aquí entra si se puede hacer
            p, x = next((p for p in before if p.place == place), None), everything[key]
            if p is None or x.muscle not in (hole["musculo"], *NEAR.get(hole["musculo"], ())) or not _allowed(x, p.settings, _refused(bans, place)):
                raise ValueError(f"{x.name} no se puede hacer en {gyms[place]['nombre']}: no calza con su equipo o lo vetaste ahí.")
            put(place, hole, x)
        gyms[place]["cambios"][slot] = key
    for key, where in asked("permitir"):
        bans = [b for b in bans if not (b["k"] == key and b["donde"] == where)]

    def ban(found: list[dict[str, str]], key: str, where: str) -> list[dict[str, str]]:
        if key not in everything or where != EVERYWHERE and where not in places:
            raise gone
        x = everything[key]
        fresh = {"k": key, "n": x.name, "m": x.muscle, "id": x.template, "i": x.image, "donde": where}
        return [b for b in found if b["k"] != key or where != EVERYWHERE and b["donde"] != where] + [fresh]  # en todos incluye a cada uno

    for key, where in asked("vetar"):
        bans = ban(bans, key, where)
    table = value.get("tabla") or {}  # la lista completa: de cada ejercicio que tocaste, en qué gimnasios queda vetado
    if not isinstance(table, Mapping) or not all(isinstance(x, list) and all(isinstance(g, str) for g in x) for x in table.values()):
        raise ValueError(BAD)
    for key, where in table.items():
        ids = {v for v in (key, everything[key].template if key in everything else "") if v}
        bans = [b for b in bans if not ids & {b["k"], b["id"]}]
        for place in [EVERYWHERE] if where and set(where) >= set(places) else where:
            bans = ban(bans, key, place)
    fresh = {**now, "vetados": bans, "rev": int(now.get("rev") or 0) + 1}
    if gyms:
        if before and any(b not in was for b in bans):
            _after_bans(conn, gyms, bans, before, today)
        fresh["gimnasios"] = list(gyms.values())
        _order(fresh, value, len(before[0].names) if before else 0)
    if value.get("descarga") in ("ya", "quitar"):
        monday = insights.monday(today).isoformat()
        rest = [x for x in fresh.get("descargas") or [] if x != monday]
        fresh["descargas"] = [*rest, monday] if value["descarga"] == "ya" else rest
    return fresh


def _order(fresh: dict[str, Any], value: Mapping[str, Any], days: int) -> None:
    """El orden de la semana (``orden``), el que haces ahora (``sigue``) y el de los ejercicios de una rutina (``dentro``)."""
    def whole(x: Any) -> bool:
        return isinstance(x, int) and not isinstance(x, bool)

    if "orden" in value:
        order = value["orden"]
        if not isinstance(order, list) or not all(whole(x) for x in order) or sorted(order) != list(range(days)):
            raise ValueError(BAD)
        fresh["orden"] = order
    if "sigue" in value:
        # con la hora en que lo tocaste: si no había internet, pudo llegar después del entrenamiento que hiciste
        picked = value["sigue"] if isinstance(value["sigue"], Mapping) else {"dia": value["sigue"]}
        now = datetime.now().replace(microsecond=0)
        try:
            since = min(datetime.fromisoformat(str(picked["desde"])).replace(tzinfo=None), now) if picked.get("desde") else now
        except ValueError:
            raise ValueError(BAD) from None
        if not whole(picked.get("dia")) or not 0 <= picked["dia"] < days:
            raise ValueError(BAD)
        fresh["sigue"] = {"dia": picked["dia"], "desde": since.isoformat()}
    inside = value.get("dentro") or {}
    if not isinstance(inside, Mapping) or not all(str(k).isdigit() and int(k) < days and isinstance(v, list) and all(isinstance(x, str) for x in v)
                                                  for k, v in inside.items()):
        raise ValueError(BAD)
    if inside:
        fresh["dentro"] = {**(fresh.get("dentro") or {}), **{str(k): v[:20] for k, v in inside.items()}}


def save(conn: sqlite3.Connection, value: Any, today: date | None = None) -> str:
    """Guarda lo que mandó la página y devuelve qué decir. ``modo``: «mio» vuelve a tus rutinas (el plan queda guardado);
    «pulsar» lo retoma o, con ``ajustes``, arma uno nuevo. ``editar``: ejercicios que cambias, vetas o vuelves a permitir, y el orden de tus
    entrenamientos. ``musculos``: los que quieres potenciar y los que no te interesan. ``borrar``: olvida el plan, pero no lo que vetaste."""
    today = today or date.today()
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    now = saved_program(conn) or {}
    if isinstance(value.get("editar"), Mapping):
        edit = value["editar"]
        try:
            if not _programs(now, today) and not (edit and set(edit) <= {"tabla", "descarga"}):
                raise ValueError("Ese programa ya no está. Recarga la página.")
            fresh, said = _edit(conn, {"modo": "mio", **now}, edit, today), _said(edit)
        except (KeyError, TypeError, AttributeError):
            raise ValueError("Ese programa ya no está. Recarga la página.") from None
    elif isinstance(value.get("musculos"), Mapping):
        more, no = muscle_choice(value["musculos"].get("mas"), value["musculos"].get("no"))
        fresh = {"modo": "mio", **now, "musculos": {"mas": list(more), "no": list(no)}}
        every = [replace(p.settings, focus=more, skip=no) for p in _programs(now, today)]
        if every:
            fresh = rebuild(conn, {**fresh, "musculos": now.get("musculos")}, every, today, restart=False)
        said = ("Listo: " + (f"potencio {_names(more)}" if more else "los entreno parejo")
                + (f" y dejo de buscarle series a {_names(no)}" if no else "") + ".")
    elif isinstance(value.get("volver"), Mapping):  # un plan tuyo guardado de antes, tal como estaba; tus vetos siguen siendo los de ahora
        plan, bans = {k: v for k, v in value["volver"].items() if k in PARTS}, _as_bans(now)
        if not (before := _programs(plan, today)):
            raise ValueError("Ese plan ya no se puede abrir.")
        if any(b not in _as_bans(value["volver"]) for b in bans):
            _after_bans(conn, {gym.plain(g["nombre"]): g for g in plan["gimnasios"]}, bans, before, today)
        fresh = {**plan, "modo": "pulsar", "vetados": bans, "rev": int(now.get("rev") or 0) + 1}
        said = "Listo: volviste a tu plan de antes, con los mismos ejercicios."
    elif value.get("borrar") is True:
        fresh = {"modo": "mio", "vetados": _as_bans(now), **{k: now[k] for k in ("musculos", "descargas") if k in now}}
        said = "Listo: tu plan se borró. Tus rutinas y tu historial siguen igual."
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
        asked = dict(value["ajustes"])
        if "foco" not in asked and "sin" not in asked:
            asked["foco"], asked["sin"] = (list(x) for x in avance.muscles(now))
        every = settings(asked, places_of(gym.load_workouts(conn)))
        fresh = rebuild(conn, now, every, today, restart=True)
        n, names = len(fresh["gimnasios"][0]["rutinas"]), [g["nombre"] for g in fresh["gimnasios"]]
        said = f"Listo: {n} rutina{'s' if n != 1 else ''} por semana" + (
            "." if len(names) == 1 else f", las mismas en {join_words(names)}." if every[0].same == "si" else f", con su propio set en {join_words(names)}.")
    else:
        raise ValueError(BAD)
    _store(conn, fresh)
    return said


def _names(groups: Iterable[str]) -> str:
    return join_words([gym.GROUP_LABELS[g].lower() for g in groups])


def _said(edit: Mapping[str, Any]) -> str:
    if edit.get("descarga") == "ya":
        return "Listo: esta es tu semana de descarga. La próxima vuelves a lo normal."
    if edit.get("descarga") == "quitar":
        return "Listo: esta semana entrenas normal."
    if set(edit) == {"tabla"} and isinstance(edit["tabla"], Mapping):
        n = len(edit["tabla"])
        return f"Listo: {n} ejercicio{'s' if n != 1 else ''} al día."
    if edit and set(edit) <= {"sigue", "orden"}:
        return "Listo: tus entrenamientos van en el orden que pediste."
    return "Listo: tus rutinas quedaron como las pediste."


# ------------------------------------------------------------------ lo que toca


@dataclass(frozen=True)
class Slot:
    key: str  # «0-3»: la rutina y el hueco
    muscle: str  # el músculo que pide el hueco
    kind: str
    chosen: Option
    options: tuple[Option, ...]
    yours: bool  # lo elegiste tú
    force: str = ""  # el del foco de fuerza: pesado | medio (fuerza.py)
    sets: int = 0  # las series, si van fijas
    instead: str = ""  # el ejercicio que sale mientras dura el foco

    @property
    def work(self) -> str:
        """Cómo se entrena: si lo elegiste tú, según lo que es el ejercicio y no según lo que pedía el hueco."""
        return COMPOUND if self.force else self.chosen.category if self.yours else self.kind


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
    order: tuple[int, ...] = ()  # en qué orden haces tus entrenamientos
    pinned: tuple[int, datetime] | None = None  # el que elegiste hacer ahora, y cuándo lo dijiste
    deload: bool = False  # esta semana es de descarga
    deload_on: date | None = None  # el lunes de la próxima, si va cada cierto tiempo
    rev: int = 0  # cuántas veces se ha guardado: la página sabe así si lo que muestra ya es lo último
    aims: Mapping[str, avance.Aim] = field(default_factory=dict)  # la meta semanal de cada músculo, según cómo va

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(progresion.routine_key(t) for t in self.titles)

    @property
    def place(self) -> str:
        """El gimnasio, sin tildes ni mayúsculas: así se nombra en la página y en lo guardado."""
        return gym.plain(self.settings.place)

    def goal(self, group: str) -> float:
        """La meta semanal de un músculo. 0: dijiste que no te interesa."""
        s = self.settings
        if group in s.skip:
            return 0.0
        if group in avance.SMALL:
            return SMALL_SETS
        runner = RUNNER.get(group, 1.0) if s.goal == "correr" and group not in s.focus else 1.0
        if group in self.aims:
            return self.aims[group].sets * runner
        return base_sets(group, s.level) * (avance.FOCUS_MORE if group in s.focus else 1) * runner


def is_on(a: Analysis) -> bool:
    return bool(programs(a))


def is_suggested(a: Analysis, routine: str) -> bool:
    """¿Esa rutina la armó Pulsar? (aunque sea de un programa anterior)."""
    return is_on(a) and routine.startswith(MADE)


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


def _weeks_in(raw: Mapping[str, Any], today: date) -> int:
    """Cuántas semanas completas llevas en el plan."""
    start = date.fromisoformat(str(raw["inicio"]))
    return max((insights.monday(today) - insights.monday(start)).days // 7 - _paused(raw, today), 0)


def _choices(entry: Mapping[str, Any], slot: str) -> list[Option]:
    """Los ejercicios posibles de un hueco, tal como se guardaron. Los raros (catalogo.odd) solo si ya los haces o los elegiste tú."""
    hole, mine = _hole(entry, slot), str(entry["cambios"].get(slot) or "")
    return [x for x in map(_from_json, hole["opciones"]) if x.sessions or x.key == mine or not catalogo.odd(x.name)] if hole else []


def _cover(found: list[dict[str, tuple[Option, bool]]], entries: Sequence[Mapping[str, Any]], fixed: set[tuple[int, str]], same: bool, limit: int) -> None:
    """Si una parte de un músculo se quedó sin ejercicio en la semana, cambia uno que repite por otro que la trabaje. No toca los que
    elegiste tú ni los que ya venían de antes (``fixed``), y nunca deja sin ejercicio a otra parte."""
    options = [{slot: _choices(e, slot) for slot in now} for e, now in zip(entries, found)]

    def gain(g: int, slot: str, x: Option) -> float:
        """Lo que mejora ese gimnasio con el cambio. 0: le da lo mismo. -1: ahí no se puede (lo elegiste tú, quedaría repetido...)."""
        now, group = found[g], gym.group_of(x.muscle)
        old = now.get(slot, (None, False))[0]
        if old is not None and old.key == x.key:
            return 0.0  # ya está en ese hueco: no hay nada que cambiar
        if old is None or (g, slot) in fixed or gym.group_of(old.muscle) != group or any(x.key == y.key for y, _ in now.values()):
            return -1.0
        day = [y for k, (y, _) in now.items() if k.split("-")[0] == slot.split("-")[0] and k != slot]
        if x.fatigue == catalogo.HIGH > old.fatigue and sum(y.fatigue == catalogo.HIGH for y in day) >= limit:
            return -1.0
        others = [partes.of(y.name, y.muscle) for k, (y, _) in now.items() if k != slot and gym.group_of(y.muscle) == group]
        return partes.worth(group, [*others, partes.of(x.name, x.muscle)]) - partes.worth(group, [*others, partes.of(old.name, old.muscle)])

    def swap(gs: Sequence[int]) -> bool:
        ways = []
        for slot in found[gs[0]]:
            for x in options[gs[0]][slot]:
                there = [next((y for y in options[g].get(slot, ()) if y.key == x.key), None) for g in gs]
                gains = [gain(g, slot, y) if y else -1.0 for g, y in zip(gs, there)]
                if min(gains) >= 0 and max(gains) > 0:
                    d, n = map(int, slot.split("-"))
                    old = found[gs[0]][slot][0]
                    twins = sum(partes.of(y.name, y.muscle) == partes.of(old.name, old.muscle) and gym.group_of(y.muscle) == gym.group_of(old.muscle)
                                for k, (y, _) in found[gs[0]].items() if k != slot)  # sale primero el que más se repite
                    ways.append(((sum(gains), twins, sum(y.sessions for y in there), -sum(found[g][slot][0].sessions for g in gs), d, n), slot, there))
        if not ways:
            return False
        _, slot, there = max(ways, key=lambda w: w[0])
        for g, y in zip(gs, there):
            if found[g][slot][0].key != y.key:  # donde ya estaba, queda como está (también la marca de que lo elegiste)
                found[g][slot] = (y, False)
        return True

    every = list(range(len(found)))
    for gs in ([every] if same and len(every) > 1 else []) + [[g] for g in every]:  # primero, uno que sirva en todos tus gimnasios
        for _ in range(12):
            if not swap(gs):
                break


def _picks(raw: Mapping[str, Any], every: Sequence[Settings], turns: Mapping[str, int]) -> list[dict[str, tuple[Option, bool]]]:
    """Gimnasio por gimnasio: hueco -> (el ejercicio de esta semana, si lo elegiste tú). Se decide para todos a la vez, para que sean los
    mismos donde se pueda."""
    entries = raw["gimnasios"]
    same, limit = every[0].same == "si", HARDEST.get(every[0].goal, 1)
    mine = [{str(k): str(v) for k, v in e["cambios"].items()} for e in entries]
    used = [set(x.values()) for x in mine]
    if same:
        used = [set().union(*used)] * len(entries)  # uno solo para todos
    yours = set().union(*used)
    stay = [{str(k): str(r.get("k")) for k, r in (e.get("relevos") or {}).items() if r.get("p") and (h := _hole(e, str(k))) and r.get("t") == turns[h["tipo"]]}
            for e in entries]  # los que siguen de antes: un hueco nuevo no se los quita
    found: list[dict[str, tuple[Option, bool]]] = [{} for _ in entries]
    here: list[set[str]] = []
    hard: list[int] = []
    fixed: set[tuple[int, str]] = set()

    def take(g: int, slot: str, x: Option, yours: bool) -> None:
        found[g][slot] = (x, yours)
        here[g].add(x.key)
        used[g].add(x.key)
        hard[g] += x.fatigue == catalogo.HIGH

    def best(options: Sequence[Option], gs: Sequence[int], slot: str, turn: int) -> Option | None:
        turn %= min(ROTATE, len(options))
        order = [*options[turn:], *options[:turn]]
        day = slot.split("-")[0] + "-"
        busy = set().union(*(here[g] for g in gs))
        later = set().union(*({v for k, v in mine[g].items() if k.startswith(day) and k != slot} for g in gs))  # los que elegiste para otro hueco
        # los chicos se repiten: casi siempre hay una sola máquina para cada uno
        taken = set() if gym.group_of(options[0].muscle) in avance.SMALL else set().union(*(used[g] | {v for k, v in stay[g].items() if k != slot} for g in gs))
        room = all(hard[g] < limit for g in gs)
        tests = (lambda x: x.key not in busy | taken and (room or x.fatigue < catalogo.HIGH), lambda x: x.key not in busy | taken,
                 lambda x: x.key not in busy | later)
        return next((x for test in tests for x in order if test(x)), None)

    for d in range(max(len(e["rutinas"]) for e in entries)):
        here[:], hard[:] = [set() for _ in entries], [0] * len(entries)
        for n in range(max((len(e["rutinas"][d]["huecos"]) for e in entries if d < len(e["rutinas"])), default=0)):
            slot, waiting, taken = f"{d}-{n}", [], set().union(*used)
            for g, e in enumerate(entries):
                hole, options = _hole(e, slot), _choices(e, slot)
                if not options:
                    continue  # vetaste todos los que había, o aquí no hay con qué
                kind, by_key = str(hole["tipo"]), {x.key: x for x in options}
                relief = (e.get("relevos") or {}).get(slot) or {}
                if mine[g].get(slot) in by_key and mine[g][slot] not in here[g]:
                    take(g, slot, by_key[mine[g][slot]], True)
                    fixed.add((g, slot))
                elif relief.get("k") in by_key and relief.get("t") == turns[kind] and relief["k"] not in here[g] | (yours if relief.get("p") else taken if same else set()):
                    take(g, slot, by_key[relief["k"]], False)
                    if relief.get("p"):  # ya se eligió mirando las partes: cambiar uno a mano no mueve los demás
                        fixed.add((g, slot))
                else:
                    waiting.append((g, turns[kind], options))
            if same and len(waiting) > 1:
                both = set.intersection(*({x.key for x in options} for _, _, options in waiting))
                shared = [x for x in waiting[0][2] if x.key in both]
                pick = best(shared, [g for g, _, _ in waiting], slot, waiting[0][1]) if shared else None
                if pick:
                    for g, _, options in waiting:
                        take(g, slot, next(x for x in options if x.key == pick.key), False)
                    continue
            for g, turn, options in waiting:
                if pick := best(options, [g], slot, turn):
                    take(g, slot, pick, False)
    _cover(found, entries, fixed, same, limit)
    return found


def _ordered(slots: Sequence[Slot], wanted: Any) -> tuple[Slot, ...]:
    """Los ejercicios de una rutina en el orden que elegiste; los que no dijiste van al final."""
    at = {k: i for i, k in enumerate(wanted)} if isinstance(wanted, list) else {}
    return tuple(sorted(slots, key=lambda x: at.get(x.key, len(at)))) if at else tuple(slots)


def _pinned(raw: Mapping[str, Any], days: int) -> tuple[int, datetime] | None:
    try:
        day, since = int(raw["sigue"]["dia"]), datetime.fromisoformat(str(raw["sigue"]["desde"]))
    except (KeyError, TypeError, ValueError):
        return None
    return (day, since) if 0 <= day < days else None


def _programs(raw: Any, today: date) -> list[Program]:
    """Las rutinas de cada gimnasio, con los ejercicios de esta semana. Vacío si no hay plan o está dañado."""
    entries = raw.get("gimnasios") if isinstance(raw, Mapping) else None
    if not isinstance(entries, list) or not entries:
        return []
    out = []
    try:
        chosen = raw["ajustes"]
        more, no = avance.muscles(raw)
        legacy = "si" if len(entries) > 1 else "no"
        every = [Settings(chosen["dias"], chosen["meta"], chosen["nivel"], chosen["minutos"], chosen["division"], more, str(e["nombre"]),
                          chosen["cambio"], chosen["descanso"], chosen["nuevos"], tuple(e["equipo"]), tuple(chosen["cuidar"]), no,
                          str(chosen.get("iguales") or legacy), str(chosen.get("descarga") or "no")) for e in entries]
        start, week, paused = date.fromisoformat(raw["inicio"]), _weeks_in(raw, today), _paused(raw, today)
        picks = _picks(raw, every, dict(zip((COMPOUND, SINGLE), _turns(every[0].change, week))))
        first = insights.monday(start) + timedelta(days=7 * paused)
        step, rest = {"seis": BLOCK_WEEKS, "semana": 1}.get(every[0].change), avance.DELOADS.get(every[0].deload, 0)
        changes = first + timedelta(days=7 * step * (week // step + 1)) if step else None
        next_rest = first + timedelta(days=7 * ((week // rest + 1) * rest - 1)) if rest else None
        light = insights.monday(today) in avance.deload_weeks(raw, today)
        inside = raw["dentro"] if isinstance(raw.get("dentro"), Mapping) else {}
        order = raw.get("orden")
        for s, entry, found in zip(every, entries, picks):
            routines = []
            for d, day in enumerate(entry["rutinas"]):
                slots = [Slot(k, str(hole["musculo"]), str(hole["tipo"]), found[k][0], tuple(_choices(entry, k)), found[k][1])
                         for n, hole in enumerate(day["huecos"]) if (k := f"{d}-{n}") in found]
                routines.append(_ordered(slots, inside.get(str(d))))
            names, titles = zip(*((str(day["nombre"]), str(day["titulo"])) for day in entry["rutinas"]))
            natural = list(range(len(names)))
            out.append(Program(s, start, names, titles, tuple(routines), week + 1, changes,
                               tuple(order if isinstance(order, list) and sorted(order) == natural else natural), _pinned(raw, len(names)), light, next_rest,
                               int(raw.get("rev") or 0)))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return []
    return out


@once()
def saved(a: Analysis) -> list[Program]:
    """Tu plan, un set de rutinas por gimnasio, aunque ahora estés haciendo las tuyas. Vacío si nunca lo armaste o lo borraste."""
    found = _programs(a.program, a.today.date)
    if not found:
        return []
    aims = avance.aims(a, {g: base_sets(g, found[0].settings.level) for g in avance.MAIN})
    return [replace(p, aims=aims) for p in found]


@once()
def programs(a: Analysis) -> list[Program]:
    """Lo mismo, pero solo si las rutinas las sugiere Pulsar, y con tu foco de fuerza puesto. Vacío si las armas tú."""
    found = saved(a) if a.program and a.program.get("modo") == "pulsar" else []
    x = fuerza.going(a) if found else None
    return with_focus(found, x.focus, a.program) if x else found


# ------------------------------------------------------------------ el foco de fuerza (fuerza.py): dónde va y qué sale


def _hinge(x: Option) -> bool:
    """El peso muerto es de glúteos en Hevy y el rumano, de isquios: en tu rutina ocupan el mismo lugar."""
    return bool(re.search(r"\b(deadlift|peso muerto)\b", x.key))


def _is(x: Option, lift: Option) -> bool:
    return x.key == lift.key or bool(lift.template) and x.template == lift.template


def _place_for(day: Sequence[Slot], lift: Option, *, near: bool = False) -> int | None:
    """Qué ejercicio de ese día deja su lugar: el mismo, si ya está; si no, uno que trabaje lo mismo, primero los grandes. None: ese día no le toca.
    ``near``: no vale sacar uno chico que trabaja otra parte (un vuelo posterior por un press de hombros)."""
    parts, groups = set(partes.of(lift.name, lift.muscle)), {gym.group_of(lift.muscle), *(("isquios", "gluteos") if _hinge(lift) else ())}

    def rank(x: Option) -> int:
        if _is(x, lift):
            return 0
        alike = bool(parts & set(partes.of(x.name, x.muscle))) or _hinge(x) and _hinge(lift)
        big = x.category == COMPOUND or _hinge(x)
        return 1 if alike and big else 2 if alike else 3 if big else 4

    found = [(rank(x.chosen), x.yours, i) for i, x in enumerate(day) if gym.group_of(x.chosen.muscle) in groups or _is(x.chosen, lift)]
    return min(found)[2] if found and (min(found)[0] < 4 or not near) else None


def _can_go(p: Program, lift: Option) -> set[int]:
    """Los días en que cabe sin desarmar la rutina. Si no hay ninguno así, los que tengan algo de ese músculo."""
    return {d for d, day in enumerate(p.routines) if _place_for(day, lift, near=True) is not None} or {d for d, day in enumerate(p.routines) if _place_for(day, lift) is not None}


def _focus_days(found: Sequence[Program], lift: Option, days: int) -> dict[int, str]:
    """El día pesado y los medios, iguales en todos tus gimnasios: el pesado donde ya lo haces y los otros, lo más lejos posible."""
    can = [_can_go(p, lift) for p in found]
    free = set.intersection(*can) or set.union(*can) if can else set()
    if not free:
        return {}
    order = [d for d in found[0].order if d in free]
    has = {d: sum(any(_is(x.chosen, lift) for x in p.routines[d]) for p in found) for d in order}
    out = [max(order, key=lambda d: (has[d], -order.index(d)))]
    turn = found[0].order

    def apart(d: int) -> int:
        return min(min(n := abs(turn.index(d) - turn.index(o)), len(turn) - n) for o in out)

    while len(out) < min(days, len(order)):
        out.append(max((d for d in order if d not in out), key=lambda d: (apart(d), has[d], -order.index(d))))
    return {d: fuerza.HEAVY if i == 0 else fuerza.MEDIUM for i, d in enumerate(out)}


def _lift(f: fuerza.Focus) -> Option:
    return Option(f.key, f.name, f.muscle, f.also, f.equipment, "peso", f.template, f.image)


def with_focus(found: Sequence[Program], f: fuerza.Focus, raw: Any) -> list[Program]:
    """Tus rutinas con el foco: ese ejercicio va primero, y el que hacía lo mismo sale mientras tanto. Lo guardado no cambia: al terminar, todo vuelve solo.
    En un gimnasio sin ese equipo, o donde lo vetaste, la rutina queda como siempre."""
    lift = _lift(f)
    able = [_allowed(lift, p.settings, _refused(_as_bans(raw), p.place)) for p in found]
    here = [p for p, ok in zip(found, able) if ok]
    saved_days = {d: f.where[k] for p in here for d, k in enumerate(p.keys) if k in f.where and _place_for(p.routines[d], lift) is not None}
    days = saved_days if fuerza.HEAVY in saved_days.values() else _focus_days(here, lift, f.days)
    return [replace(p, routines=tuple(_focused(day, lift, days.get(d, "")) for d, day in enumerate(p.routines))) if ok else p for p, ok in zip(found, able)]


def _focused(day: tuple[Slot, ...], lift: Option, kind: str) -> tuple[Slot, ...]:
    if not kind:  # otro día: si también tocaba ahí, va su alternativa
        return tuple(replace(x, chosen=other) if _is(x.chosen, lift) and (other := _other(x, day, lift)) else x for x in day)
    at = _place_for(day, lift)
    if at is None:
        return day
    was = day[at]
    fresh = replace(was, muscle=lift.muscle, kind=COMPOUND, chosen=was.chosen if _is(was.chosen, lift) else lift, options=(lift,), yours=False, force=kind, sets=fuerza.SETS,
                    instead="" if _is(was.chosen, lift) else was.chosen.name)
    return fresh, *(x for i, x in enumerate(day) if i != at and not _is(x.chosen, lift))


def _other(x: Slot, day: Sequence[Slot], lift: Option) -> Option | None:
    here = {y.chosen.key for y in day}
    return next((o for o in x.options if o.key not in here and not _is(o, lift)), None)


def focus_options(a: Analysis, fit: Sequence[Option]) -> list[tuple[Option, int]]:
    """(ejercicio, en cuántos días de tu semana cabe, hasta 3) de los que se pueden hacer en alguno de tus gimnasios."""
    found, out = saved(a), []
    no = [_refused(_as_bans(a.program), p.place) for p in found]
    for x in fit:
        days = [len(_can_go(p, x)) for p, refused_ in zip(found, no) if _allowed(replace(x, sessions=0), p.settings, refused_)]
        if days and max(days):
            out.append((x, min(max(days), 3)))
    return out


def focus_routines(raw: Any, workouts: Sequence[gym.GymWorkout], lift: Option, days: int, today: date) -> tuple[dict[str, str], str]:
    """Al empezar un foco: (rutina -> pesado o medio, el nombre del día pesado). ValueError, con un mensaje, si en ninguno de tus gimnasios se puede."""
    found = _programs(raw, today)
    here = [p for p in found if _allowed(replace(lift, sessions=0), p.settings, _refused(_as_bans(raw), p.place))]
    if found and not here:
        raise ValueError(f"{lift.name} no calza con tu equipo o lo vetaste. Cámbialo en Ajustes o elige otro.")
    picked = _focus_days(here, lift, days)
    where = {p.keys[d]: kind for p in here for d, kind in picked.items()}
    return where, next((here[0].names[d] for d, kind in picked.items() if kind == fuerza.HEAVY), "")


@dataclass(frozen=True)
class Twin:
    """El mismo hueco en otro de tus gimnasios, para cambiarlo también ahí."""

    place: str
    label: str
    slot: str
    now: str  # el ejercicio que tiene hoy
    can: tuple[str, ...]  # de las opciones de este, las que allá se pueden hacer


def twins(a: Analysis, every: Sequence[Program], here: Program, slot: Slot) -> list[Twin]:
    """El mismo hueco en tus otros gimnasios: ahí va también el cambio, salvo que digas que no."""
    found = []
    for p in (p for p in every if p.place != here.place):
        twin = next((x for r in p.routines for x in r if x.key == slot.key), None)
        if twin is None:
            continue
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


def base_sets(group: str, level: str) -> float:
    """La meta semanal de un músculo según tu nivel. Lo que más rinde son las primeras 5 a 10 (Pelland y cols., 2026) y desde
    unas 10 se crece más que con menos (Schoenfeld y cols., 2017): esa es la de quien lleva de 1 a 3 años. Con más, 14: 12 a 20 es lo que recomienda una revisión
    en gente entrenada (Baz-Valle y cols., 2022), y mantener unas 12 en promedio bastó para crecer (Barsuhn y cols., 2025)."""
    return {"principiante": 8.0, "avanzado": 14.0}.get(level, float(gym.target(group)))


def _paced(seconds: int, s: Settings) -> int:
    if s.rest == "corto":
        return {240: 180, 180: 120}.get(seconds, 90)
    return min(seconds + 60, 300) if s.rest == "largo" else seconds


def _pace(kind: str, s: Settings) -> int:
    """El descanso de un hueco, cuando todavía no se sabe qué ejercicio lleva."""
    return _paced(120 if kind != COMPOUND else 240 if REPS[s.goal][COMPOUND][1] <= 6 else 180, s)


def rest_for(x: Option, reps: tuple[int, int], s: Settings) -> int:
    """El descanso de progresion.py o, si lo pediste, uno más corto o más largo."""
    return _paced(progresion.rest(x.name, x.muscle, [reps]), s)


def _rest(x: Slot, reps: tuple[int, int], s: Settings) -> int:
    return fuerza.REST.get(s.rest, 240) if x.force else rest_for(x.chosen, reps, s)


def _seconds(day: Sequence[Slot], counts: Sequence[int], s: Settings) -> float:
    """Cuánto dura una sesión. Solo cuentan las series efectivas: el calentamiento va aparte."""
    rests = [_rest(x, REPS[s.goal][x.work], s) for x in day]
    return sum(n * (SET_S + r) + SETUP_S for n, r in zip(counts, rests))


def warmups(day: Sequence[Slot]) -> list[int]:
    """Series de calentamiento de cada ejercicio: dos en el primero con peso de cada músculo; los que siguen ya llegan calientes."""
    found, seen = [], set()
    for x in day:
        group = gym.group_of(x.chosen.muscle)
        first = x.chosen.kind == "peso" and group not in seen
        found.append(FIRST_WARMUPS if first else 0)
        seen.update([group] if first else [])
    return found


def _spare(day: Sequence[Slot]) -> int:
    """El tiempo que el primer reparto deja libre: dos partes por el primer ejercicio grande y una por el segundo."""
    big = [x.chosen.kind == "peso" for x in day if x.work == COMPOUND][:2]
    return SPARE_S * sum(n for n, heavy in zip((2, 1), big) if heavy)


def _totals(day: Sequence[Slot], counts: Sequence[int]) -> tuple[dict[str, float], dict[str, float]]:
    return dosis.totals([dosis.Item(x.chosen.key, x.chosen.muscle, x.chosen.also, n) for x, n in zip(day, counts)])


def weekly(p: Program, counts: Sequence[Sequence[int]]) -> dict[str, float]:
    """Las series de cada músculo en una semana completa: 1 al principal y ½ a los secundarios."""
    found: dict[str, float] = {}
    for day, sets in zip(p.routines, counts):
        for group, value in _totals(day, sets)[0].items():
            found[group] = found.get(group, 0.0) + value
    return found


def given(found: Sequence[Program]) -> dict[str, float]:
    """Las series de cada músculo que trae una semana completa de tu plan. Con varios gimnasios, el promedio."""
    every = [weekly(p, allocate(p)) for p in found]
    return {k: sum(x.get(k, 0.0) for x in every) / len(every) for k in dict.fromkeys(k for x in every for k in x)}


def allocate(p: Program) -> list[list[int]]:
    """Las series de cada ejercicio, rutina por rutina (_allocated)."""
    added = [next((i for i, x in enumerate(day) if x.muscle == "traps" and not x.sets), None) if "trapecios" not in p.settings.focus else None for day in p.routines]
    counts = [list(day) for day in _allocated(replace(p, routines=tuple(tuple(x for i, x in enumerate(day) if i != at) for day, at in zip(p.routines, added))))]
    for day, sets, at in zip(p.routines, counts, added):
        if at is None:
            continue
        for n in range(MIN_SETS + (p.settings.level != "principiante"), MIN_SETS - 1, -1):  # se suman a lo que ya había: a nadie le quitan una serie
            tried = [*sets[:at], n, *sets[at:]]
            if _seconds(day, tried, p.settings) <= p.settings.minutes * 60 * TOLERANCE or n == MIN_SETS:
                sets[:] = tried
                break
    return counts


@once(keep=16)
def _allocated(p: Program) -> list[list[int]]:
    """Cuántas series lleva cada ejercicio, de 2 a 4, para que la semana se acerque a la meta de cada músculo y cada sesión quepa en
    tu tiempo. Si un músculo va sobrado y otro corto en el mismo día, la serie se cambia de lugar. Al final, el tiempo que quedó libre solo
    suma: el calentamiento nunca le quita una serie a un ejercicio."""
    s, limit = p.settings, p.settings.minutes * 60 * TOLERANCE
    top = MAX_SETS - 1 if s.level == "principiante" else MAX_SETS
    counts = [[x.sets or MIN_SETS + (s.level != "principiante") for x in day] for day in p.routines]  # las del foco de fuerza van fijas

    known: dict[tuple[tuple[int, ...], ...], dict[str, float]] = {}  # con las mismas series se pregunta por cada ejercicio: se suma una vez

    def part(group: str) -> float:
        if group not in dosis.MAIN and group not in s.focus or not p.goal(group):
            return 9.0
        if (now := tuple(map(tuple, counts))) not in known:
            known[now] = weekly(p, counts)
        return known[now].get(group, 0.0) / p.goal(group)

    def group(d: int, i: int) -> str:
        return gym.group_of(p.routines[d][i].chosen.muscle)

    def zone(d: int, i: int) -> float:
        """Las series que lleva en la semana la parte menos trabajada de las que toca ese ejercicio."""
        def share(e: int, k: int, zone: str) -> int:
            x = p.routines[e][k].chosen
            return counts[e][k] if group(e, k) == group(d, i) and zone in partes.of(x.name, x.muscle) else 0

        x = p.routines[d][i].chosen
        return min((sum(share(e, k, z) for e, day in enumerate(p.routines) for k in range(len(day))) for z in partes.of(x.name, x.muscle)), default=99)

    def more(d: int, i: int) -> bool:
        """¿Le sobra una serie que se le pueda quitar?"""
        return counts[d][i] > MIN_SETS and not p.routines[d][i].sets

    for d, day in enumerate(p.routines):  # primero, que quepa: se quita donde menos falta hace
        while _seconds(day, counts[d], s) + _spare(day) > limit and any(more(d, i) for i in range(len(day))):
            i = max((i for i in range(len(day)) if more(d, i)), key=lambda i: (part(group(d, i)), day[i].kind != COMPOUND, i))
            counts[d][i] -= 1

    def fits(d: int, i: int, less: int | None = None, spare: bool = True) -> bool:
        tried = [n + (k == i) - (k == less) for k, n in enumerate(counts[d])]
        muscle = p.routines[d][i].chosen.muscle
        return not p.routines[d][i].sets and tried[i] <= top and _seconds(p.routines[d], tried, s) + spare * _spare(p.routines[d]) <= limit and _totals(p.routines[d], tried)[1].get(muscle, 0.0) <= gym.SESSION_MAX

    for _ in range(80):
        places = [(part(group(d, i)), counts[d][i], zone(d, i), d, i) for d, day in enumerate(p.routines) for i in range(len(day))]
        done = False
        for value, _, _, d, i in sorted(places):
            if value >= 0.97:
                break
            if fits(d, i):
                counts[d][i] += 1
                done = True
                break
            spare = [k for k in range(len(counts[d])) if k != i and more(d, k) and group(d, k) != group(d, i)
                     and part(group(d, k)) - 1 / (p.goal(group(d, k)) or 1) >= max(value + 0.1, 0.9)]
            swap = next((k for k in sorted(spare, key=lambda k: -part(group(d, k))) if fits(d, i, k)), None)
            if swap is not None:
                counts[d][swap] -= 1
                counts[d][i] += 1
                done = True
                break
        if not done:
            break
    for key in dosis.MAIN:  # desde unas 20 por semana, otra serie casi no suma: mejor una sesión más corta
        while weekly(p, counts).get(key, 0.0) > max(dosis.WEEK_MAX, p.goal(key)):
            places = [(counts[d][i], d, i) for d, day in enumerate(p.routines) for i in range(len(day)) if group(d, i) == key and more(d, i)]
            if not places:
                break
            _, d, i = max(places)
            counts[d][i] -= 1
    for _ in range(80):  # el tiempo que quedó libre, para el músculo más corto
        places = [(value, counts[d][i], zone(d, i), d, i) for d, day in enumerate(p.routines) for i in range(len(day))
                  if (value := part(group(d, i))) < 0.97 and fits(d, i, spare=False)]
        if not places:
            break
        *_, d, i = min(places)
        counts[d][i] += 1
    for _ in range(20):  # dentro de un músculo, que una parte no lleve el triple que otra: la serie pasa de un ejercicio al otro
        ways = [(zone(d, k) - zone(d, i), d, k, i) for d, day in enumerate(p.routines) for k in range(len(day)) for i in range(len(day))
                if k != i and more(d, k) and group(d, k) == group(d, i) and zone(d, k) >= 3 * zone(d, i) and fits(d, i, k, spare=False)]
        if not ways:
            break
        _, d, k, i = max(ways)
        counts[d][k] -= 1
        counts[d][i] += 1
    return counts


def _reps(work: str, kind: str, p: Program, h: progresion.History, key: str, source: str, kept: tuple[int, int] | None = None,
          usual_rpe: float = 10 - progresion.TARGET_RIR, up: Callable[[], Callable[[float], float]] | None = None) -> tuple[int, int]:
    """El rango de tu meta. Si buscas músculo y ya tienes el tuyo, el tuyo: crecer, se crece con casi cualquiera. El tuyo es el que hacías ahí por tu cuenta: de las
    rutinas de Pulsar no se aprende, porque esas repeticiones las pidió él y la meta se movería sola. Después solo cambia si llevas varias sesiones lejos de ella,
    y las que se te pidieron (pocas al subir de peso, muchas antes de un salto grande) no cuentan como estar lejos.
    ``kept``: el de antes de un foco de fuerza. ``up``: cómo saber qué peso sigue a otro en esa máquina."""
    plain = REPS[p.settings.goal][work]
    if p.settings.goal in STRAIGHT:
        return plain
    if kept and OWN_RANGE[0] <= kept[0] and kept[1] <= OWN_RANGE[1]:
        return kept
    here, alike = gym.plain(p.settings.place), set(h.shared(key, source))
    done = sorted(((x, r) for r, found in h.exercises[key].items() if r in alike or gym.plain(h.gyms.get(r, "")) == here for x in found), key=lambda y: y[0].order)


    def around(sessions: Sequence[progresion.Session]) -> tuple[int, int]:
        """El tuyo: lo que sueles hacer ± 2. Si calza con el de tu meta, ese; y también si cae donde ya no se crece igual."""
        reps = [r for x in sessions[-6:] for r in progresion._main_reps(x, kind)]
        if len(sessions) < progresion.STALL or not reps or plain[0] < (usual := median(reps)) <= plain[1]:
            return plain
        low = round(usual - (2 if usual <= 12 else 3))
        high = low + (4 if usual <= 12 else 6)
        return (low, high) if OWN_RANGE[0] <= low and high <= OWN_RANGE[1] else plain

    if p.start < SETTLED and done and done[0][0].day < SETTLED:
        since = next((i for i, (x, _) in enumerate(done) if x.day >= SETTLED), len(done))
        low, high = around([x for x in h.sessions(key, done[since - 1][1]) if x.day < SETTLED])
    else:
        since = next((i for i, (_, r) in enumerate(done) if r.startswith(MADE)), len(done))
        low, high = around([x for x, _ in done[:since]])
    everything = [x for x, _ in done]

    def roof(x: progresion.Session) -> int:
        """Con cuántas repeticiones se le pedía subir."""
        w = progresion.main_weight(x.sets) if up and kind == "peso" else None
        return progresion.chase(w, up()(w), low, high) if up and w else high

    later = [(i, x) for i, x in enumerate(everything) if i >= since and progresion._main_reps(x, kind)]
    for i in range(progresion.STALL, len(later) + 1):
        near = later[i - progresion.STALL:i]
        three, kilos = [progresion._main_reps(x, kind) for _, x in near], [progresion.main_weight(x.sets) or 0.0 for _, x in near]
        above = kilos == sorted(kilos, reverse=True) and all(progresion.far_above(r, high) for r in three)
        below = kilos == sorted(kilos) and all(progresion.missed(r, low - 2) for r in three)  # si bajaste de peso porque tocaba, no te quedaste ahí
        if above and all(progresion.far_above(r, roof(x)) for r, (_, x) in zip(three, near)) or below and progresion.strayed(
                three, low, [min(low - 2, progresion.least(everything, n, low, usual_rpe) if kind == "peso" else low) for n, _ in near]):
            low, high = around([x for _, x in near])
    return low, high


def _first_time(x: Slot, reps: tuple[int, int], sets: int, today: date) -> progresion.Advice:
    """Un ejercicio que todavía no has hecho en ese gimnasio: el peso lo encuentras tú la primera vez."""
    name, muscle = x.chosen.name, x.chosen.muscle
    multi = progresion.compound(name, muscle)
    if x.chosen.kind == "tiempo":
        series = tuple(progresion.SetPlan("normal", None, None, HOLD_S[0]) for _ in range(sets))
        return progresion.Advice(
            exercise=name, group=gym.group_of(muscle), kind="tiempo", action="nuevo", plan=f"{sets} × {gym.clock(HOLD_S[0])}",
            effort="RPE 7–8 · sin perder la postura", why=f"Primera vez: aguanta de {HOLD_S[0]} a {HOLD_S[1]} segundos sin perder la postura.", notes=(), last="",
            last_day=today, sessions=0, weight=None, sets=sets, reps=None, learned=False, e1rm=None, change=None, status=None, best="", best_now=False,
            spark=(), series=series, muscle=muscle, also=x.chosen.also)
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


@once()
def _aliases(workouts: Sequence[gym.GymWorkout]) -> dict[str, str]:
    """Identificador de Hevy -> el nombre con que lo anotas: Hevy puede traducirlo."""
    return {s.template_id: gym.plain(s.exercise) or s.exercise for w in workouts for s in w.sets if s.template_id}


@once()
def suggestions(a: Analysis, ready: progresion.Readiness | None = None) -> list[Suggested]:
    """Tus rutinas sugeridas, gimnasio por gimnasio y en el orden del programa, con el peso, las series y el descanso de hoy."""
    found = programs(a)
    if not found:
        return []
    ctx = avance.context(a, ready)
    return [x for p in found for x in _suggest(a, p, ctx)]


def _suggest(a: Analysis, p: Program, ctx: progresion.Context) -> list[Suggested]:
    today, s = ctx.today, p.settings
    there, names, counts = progresion.known_at(ctx, s.place, days=10_000), _aliases(a.gym), allocate(p)
    tired = progresion.worn(ctx.ready)
    pictures, kept = gym.pictures(a.gym), fuerza.usual(a)
    out, mates = [], _done_at(ctx, s.place)
    no = refused(a, p.place)

    def due(x: Slot, n: int, routine: str = "") -> progresion.Advice:
        """Lo que toca hoy en un ejercicio, con ``n`` series."""
        mine = names.get(x.chosen.template, x.chosen.key)
        source, found = there.get(mine), None
        if source:
            reps = _reps(x.work, x.chosen.kind, p, ctx.history, mine, source, kept.get(mine), ctx.usual_rpe,
                         lambda: progresion.heavier(ctx, mine, source, s.place))
            found = progresion._advise(mine, source, ctx, sets=n, aim=reps, place=s.place)
            if found and source != routine and not found.shared:
                found = replace(found, shared=f"«{ctx.history.titles.get(source, source)}»")  # de dónde sale su historial
        found = found or _first_time(x, REPS[s.goal][x.work], n, today)
        found = replace(found, rest=rest_for(x.chosen, found.reps or REPS[s.goal][x.work], s), stuck=False)
        return progresion.lighten(found) if p.deload else found

    for at, (title, key, day, sets) in enumerate(zip(p.titles, p.keys, p.routines, counts)):
        advice, warm, ids, seen = [], {}, {}, {}
        ready, planned = warmups(day), {}
        for i, (x, n) in enumerate(zip(day, sets)):
            n = max(n - 1, MIN_SETS) if tired else n  # amaneciste mal: una serie menos
            if x.force:
                mine = names.get(x.chosen.template, x.chosen.key)
                advice.append(it := _forced(a, p, ctx, x, mine, there.get(mine), key, tired))
                name = gym.plain(it.exercise) or it.exercise
                warm[name], ids[name] = ready[i] + (it.force in (fuerza.HEAVY, fuerza.TEST)), x.chosen.template
                if image := pictures.get(name) or gym.safe_image(x.chosen.image):
                    seen[name] = image
                continue
            found = due(x, n, key)
            name = gym.plain(found.exercise) or found.exercise
            planned[name] = (x, n)
            warm[name], ids[name] = ready[i], x.chosen.template
            if image := pictures.get(name) or gym.safe_image(x.chosen.image):
                seen[name] = image
            advice.append(found)
        advice = list(molestia.adapt(a, prueba.mark(a, advice)))
        _warm_next(advice, warm)
        advice = _with_spares(a, p, advice, planned, day, [x for x in mates if _allowed(x, s, no)], no, due, pictures)
        mine = [x for x in advice if not x.added]  # los de tus lugares, sin lo que suma el plan de tendón
        trained, by_muscle = dosis.totals([progresion.item(x) for x in mine])
        done = ctx.history.workouts.get(key, [])
        muscles = tuple(sorted(((g, v, ctx.weekly.get(g, 0.0)) for g, v in trained.items() if g != "otros"), key=lambda m: -m[1]))
        last = date.fromisoformat(done[-1].date) if done else None
        out.append(Suggested(progresion.RoutinePlan(
            key=key, title=title, sessions=len(done), last=last or today, every=None,
            minutes=_seconds(day, [x.sets for x in mine], s) / 60, exercises=tuple(advice), muscles=muscles,
            load=tuple(sorted(by_muscle.items(), key=lambda m: -m[1]))), p.place, at, p.names[at], day, warm, ids, seen, len(done), last))
    return out


TAKEN = ("machine", "cable", "barbell", "smith")  # lo que puede estar ocupado: mancuernas casi siempre quedan
_PULLEY = re.compile(r"\b(cables?|poleas?|pushdowns?|pressdowns?|pulldowns?|jalon|cuerda|rope|crossovers?|cruzados|face pulls?|tiron a la cara)\b")  # Hevy llama «máquina» a varias


def _gear(x: Option) -> str:
    return "cable" if x.equipment in ("machine", "cable") and _PULLEY.search(x.key) else x.equipment


def _mates(x: Option, mates: Sequence[Option], options: Sequence[Option]) -> list[Option]:
    """Por cuáles cambiar un ejercicio sin que cambie lo que trabaja, del mejor al peor: la misma parte del músculo y el mismo tipo, con otro
    equipo u otra máquina. Van antes los que ya haces ahí, que tienen tu peso, y entre ellos los que trabajan justo lo mismo y los que no son otra máquina."""
    group, zone, known = gym.group_of(x.muscle), set(partes.of(x.name, x.muscle)), {y.key for y in mates}

    def fits(y: Option) -> bool:
        alike = bool(zone & set(partes.of(y.name, y.muscle))) if group in partes.PARTS else y.muscle == x.muscle
        return (alike and y.key != x.key and gym.group_of(y.muscle) == group and y.category == x.category and (_gear(y) != _gear(x) or _gear(x) == "machine")
                and (y.fatigue < catalogo.HIGH or x.fatigue == catalogo.HIGH) and (y.key in known or y.kind == "peso" and y.equipment != "other") and not catalogo.odd(y.name))

    found = {y.key: y for y in [*options, *mates] if fits(y)}
    return sorted(found.values(), key=lambda y: (y.key not in known, zone != set(partes.of(y.name, y.muscle)), _gear(y) == _gear(x), y.equipment in TAKEN, y.fatigue))


def _with_spares(a: Analysis, p: Program, advice: Sequence[progresion.Advice], planned: Mapping[str, tuple[Slot, int]], day: Sequence[Slot], mates: Sequence[Option],
                 no: frozenset[str], due: Callable[[Slot, int], progresion.Advice], pictures: Mapping[str, str]) -> list[progresion.Advice]:
    """Cada ejercicio de máquina, polea o barra, con otro para cuando esté ocupada. Ninguno se repite en la sesión, y de lo que estás cuidando no se
    propone nada: para cada zona ya se dice qué hacer."""
    out, used, homes = [], {x.chosen.key for x in day}, {x.chosen.key: x for r in p.routines for x in r}
    last = max((i for i, e in enumerate(advice) if e.action != "pausa"), default=-1)
    for i, e in enumerate(advice):
        x, n = planned.get(gym.plain(e.exercise) or e.exercise, (None, 0))
        if x is None or e.care or e.action == "pausa" or x.chosen.equipment not in TAKEN:
            out.append(e)
            continue
        for y in _mates(x.chosen, mates, [o for o in x.options if not {o.key, o.template} & no]):
            if y.key in used:
                continue
            home = homes.get(y.key)
            found = due(replace(home or x, chosen=y, yours=home.yours if home else True, force=""), n)
            if any(z.care or z.action == "pausa" for z in molestia.adapt(a, [found])):
                continue
            used.add(y.key)
            image = pictures.get(gym.plain(found.exercise) or found.exercise) or gym.safe_image(y.image)
            e = replace(e, spare=progresion.Spare(found.exercise, found.plan, found.each, image, bool(found.sessions), i == last))
            break
        out.append(e)
    return out


def asked(a: Analysis, w: gym.GymWorkout, place: str, ready: progresion.Readiness | None = None) -> Callable[[str, int], progresion.Advice | None]:
    """Lo que tocaba en una rutina que armó Pulsar, con tu historial de antes de esa sesión: (ejercicio, cuántas series hiciste) -> lo que salía."""
    p = next((p for p in programs(a) if gym.plain(p.settings.place) == gym.plain(place)), None)
    if p is None:
        return lambda key, sets: None
    day, s, kept, names = date.fromisoformat(w.date), p.settings, fuerza.usual(a), _aliases(a.gym)
    ctx = progresion.context([x for x in avance.without_deloads(a) if x.start < w.start], day, ready, a.same_gear, a.loads, avance.goals(a), avance.deload_weeks(a.program, day),
                             [x for x in fuerza.without_light(a) if x.start < w.start], molestia.remember(a, day))
    there, slots = progresion.known_at(ctx, s.place, days=10_000), {names.get(x.chosen.template, x.chosen.key): x for r in p.routines for x in r}

    def one(key: str, sets: int) -> progresion.Advice | None:
        if (source := there.get(key)) is None:
            return None
        last, x = ctx.history.sessions(key, source)[-1].sets, slots.get(key)
        work = x.work if x else COMPOUND if progresion.compound(ctx.history.names[key], last[0].muscle) else SINGLE  # ese ejercicio ya no está en tu plan
        reps = _reps(work, progresion._kind(last, ctx.history.names[key]) or "peso", p, ctx.history, key, source, kept.get(key), ctx.usual_rpe,
                     lambda: progresion.heavier(ctx, key, source, s.place))
        return progresion._advise(key, source, ctx, sets=sets, aim=reps, place=s.place)
    return one


def _warm_next(advice: Sequence[progresion.Advice], warm: dict[str, int]) -> None:
    """Si el primero de un músculo queda en pausa por una molestia, su calentamiento pasa al que sigue."""
    for i, x in enumerate(advice):
        key = gym.plain(x.exercise) or x.exercise
        if x.action != "pausa" or not warm.get(key):
            continue
        after = next((gym.plain(y.exercise) or y.exercise for y in advice[i + 1:] if y.group == x.group and y.kind == "peso" and y.action != "pausa"), None)
        if after and not warm.get(after):
            warm[after], warm[key] = warm[key], 0


def pairs(x: Suggested) -> list[tuple[Slot | None, progresion.Advice]]:
    """Cada ejercicio con su lugar en el programa. Lo que suma el plan de tendón (tendon.py) no tiene uno."""
    slots = iter(x.slots)
    return [(None if e.added else next(slots), e) for e in x.plan.exercises]


def _forced(a: Analysis, p: Program, ctx: progresion.Context, x: Slot, mine: str, source: str | None, routine: str, tired: str) -> progresion.Advice:
    """El ejercicio del foco de fuerza, con lo que toca hoy en ese gimnasio."""
    f, h, reps = fuerza.now(a), ctx.history, REPS["fuerza"][COMPOUND]
    away = source is None and x.chosen.equipment in fuerza.FREE_WEIGHT  # una barra pesa lo mismo en todas partes: sirve para partir
    if away:
        source = max((r for r, found in h.exercises.get(mine, {}).items() if found), key=lambda r: h.exercises[mine][r][-1].order, default=None)
    base = progresion._advise(mine, source, ctx, sets=x.sets, aim=reps, place=p.settings.place) if source else None
    if base is None or base.kind != "peso":
        need = f.focus.reps(f.week) if x.force == fuerza.HEAVY else fuerza.MEDIUM_REPS
        return fuerza.fresh(f, _first_time(x, (need, need), x.sets, ctx.today), x.force, x.chosen.equipment, p.settings.rest)
    if source != routine and not base.shared:
        base = replace(base, shared=f"«{h.titles.get(source, source)}»")
    return fuerza.advise(f, base, x.force, fuerza.home_of(a, f.focus, p.settings.place, routine), h.sessions(mine, source)[-1], equipment=x.chosen.equipment, usual=ctx.usual_rpe,
                         today=ctx.today, trained=ctx.weekly.get(base.group, 0.0), tired=tired, deload=p.deload, rest=p.settings.rest, elsewhere=away)


@dataclass(frozen=True)
class Now:
    """Por dónde vas en el programa, sumando todos tus gimnasios."""

    place: str  # el gimnasio donde entrenaste la última vez: el que se muestra primero
    index: int  # el día que sigue
    why: str
    week: dict[int, tuple[date, str]]  # lo que ya hiciste esta semana: día del programa -> (cuándo, en qué gimnasio)
    order: tuple[int, ...] = ()  # los días, desde el que sigue


def now(found: Sequence[Suggested], a: Analysis, rest: musculos.Advice | None) -> Now | None:
    """El día que sigue, sin importar en qué gimnasio hiciste los anteriores: el que elegiste tú o, si no elegiste, el siguiente de tu
    orden. Si sus músculos grandes todavía se recuperan, pasa al que ya pueda hacerse; el que elegiste tú no se cambia."""
    every = programs(a)
    if not every or not found:
        return None
    labels = {p.place: p.settings.place for p in every}
    days = {x.plan.key: x for x in found}
    # cuándo terminó, y no cuándo partió: si lo elegiste y empezaste de inmediato, guardar tu elección demoró más que partir
    done = [(max(w.start, w.end or w.start), date.fromisoformat(w.date), days[key]) for w in sorted(a.gym, key=lambda w: w.start)
            if (key := progresion.routine_key(w.title)) in days and w.date >= every[0].start.isoformat()]
    at_gym = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in a.gym))
    last = next((place for w in sorted(a.gym, key=lambda w: w.start, reverse=True)
                 if (place := gym.plain(at_gym.get(" ".join(w.title.split()), ""))) in labels), every[0].place)
    here = {x.index: x for x in found if x.place == last}
    turn = [i for i in every[0].order if i in here]
    since = turn.index(done[-1][2].index) + 1 if done and done[-1][2].index in turn else 0
    waiting = {m.key for m in rest.waiting} if rest and not rest.pause else set()

    def free(x: Suggested) -> bool:
        main = [gym.group_of(slot.chosen.muscle) for slot in x.slots if slot.work == COMPOUND]
        return sum(g in waiting for g in main) * 2 < max(len(main), 1)

    monday = insights.monday(a.today.date)
    week = {x.index: (when, labels[x.place]) for _, when, x in done if when >= monday}
    pinned = every[0].pinned
    if pinned and pinned[0] in here and not (done and done[-1][0] > pinned[1]):
        at = turn.index(pinned[0])
        tired = sorted({gym.group_of(s.chosen.muscle) for s in here[pinned[0]].slots} & waiting, key=list(gym.GROUP_LABELS).index)
        return Now(last, pinned[0], "Es la que elegiste." + (f" Ojo: {_names(tired)} todavía se recupera{'n' if len(tired) > 1 else ''}."
                                                             if not free(here[pinned[0]]) else ""), week, tuple([*turn[at:], *turn[:at]]))
    order = [here[turn[(since + k) % len(turn)]] for k in range(len(turn))]
    best = next((x for x in order if free(x)), order[0])
    why = (f"Va antes que «{order[0].name}»: esos músculos todavía se recuperan." if best is not order[0] else
           "Es la que sigue en tu programa." if done else "Es la primera de tu programa.")
    return Now(last, best.index, why, week, tuple([best.index, *(x.index for x in order if x is not best)]))


@dataclass(frozen=True)
class Detail:
    """A dónde va cada serie de un músculo en la semana."""

    parts: tuple[tuple[str, int, tuple[tuple[str, str, int], ...]], ...]  # (parte, series, (ejercicio, rutina, series) de cada uno)
    aside: float  # las que suma de paso, con ejercicios de otros músculos
    missing: tuple[str, ...]  # las partes sin ningún ejercicio


def detail(p: Program, counts: Sequence[Sequence[int]], group: str) -> Detail:
    found: dict[tuple[str, ...], list[tuple[str, str, int]]] = {}
    for name, day, sets in zip(p.names, p.routines, counts):
        for x, n in zip(day, sets):
            if gym.group_of(x.chosen.muscle) == group:
                found.setdefault(partes.of(x.chosen.name, x.chosen.muscle), []).append((x.chosen.name, name, n))
    order = [key for key, _ in partes.PARTS.get(group, ())]
    have = {part for key in found for part in key}
    rows = tuple((partes.said(group, key) or ("Otros" if have else ""), sum(n for *_, n in found[key]), tuple(found[key]))
                 for key in sorted(found, key=lambda k: (not k, -len(k), [order.index(x) for x in k])))
    return Detail(rows, weekly(p, counts).get(group, 0.0) - sum(n for _, n, _ in rows),
                  tuple(partes.names(group, [x for x in order if x not in have])) if have else ())


def short(p: Program, counts: Sequence[Sequence[int]]) -> list[tuple[str, float, float]]:
    """(músculo, series por semana, su meta) de cada músculo que trabaja el programa, en el orden de siempre."""
    sets = weekly(p, counts)
    return [(g, sets.get(g, 0.0), p.goal(g)) for g in musculos.MAIN if sets.get(g)]


def advice_for(p: Program, counts: Sequence[Sequence[int]]) -> str:
    """Lo que conviene saber si el tiempo no alcanza para todo."""
    low = [g for g, value, goal in short(p, counts) if value < goal * 0.7]
    s = p.settings
    if len(low) < 2:
        return ""
    ways = [*(["decir qué músculos no te interesan"] if not s.skip else []), *(["más días"] if s.days < 4 else []), *(["sesiones más largas"] if s.minutes < 80 else []),
            *(["descansos más cortos"] if s.rest != "corto" else [])]
    if not ways:
        return ""
    last = " o ".join([", ".join(ways[:-1]), ways[-1]]) if len(ways) > 1 else ways[0]
    return f"Con este tiempo no alcanza para la meta de todos los músculos. Para acercarte más: {last}."


def warmup_sets(x: progresion.Advice, count: int) -> list[tuple[float | None, int]]:
    """(peso, repeticiones) de las series de calentamiento: 40 y 60% del peso de trabajo, en pesos que existan. Sin peso todavía (un
    ejercicio nuevo), el peso lo pones tú."""
    if count < 1:
        return []
    ladder = (*WARMUPS, LAST_WARMUP)[-count:] if x.force in (fuerza.HEAVY, fuerza.TEST) else WARMUPS[-count:]
    if not x.weight:
        return [(None, reps) for _, reps in ladder] if x.kind == "peso" else []
    found = []
    for part, reps in ladder:
        weight = progresion.snap(x.weight * part, x.weight, x.step)
        if 0 < weight < x.weight:
            found.append((weight, reps))
    return found
