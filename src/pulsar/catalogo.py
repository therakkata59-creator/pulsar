# Escrito por Matías Hernán
"""Los ejercicios de Pulsar y lo que se sabe de cada uno.

Quien conecta su llave de Hevy usa la lista completa de Hevy. Quien no, usa esta, escrita para Pulsar: alcanza para armar rutinas y
anotarlas aquí mismo (registro.py). Los ejercicios que creas tú se suman a la que uses.

Además, cuánto cansa cada ejercicio (``fatigue``) y cuáles rindieron más en estudios que los compararon (``proven``):

* Alto: mueven mucho peso con barra libre y cargan la espalda o todo el cuerpo (peso muerto, sentadilla, remo inclinado).
* Medio: los demás de varias articulaciones con peso libre, y los de pierna en máquina.
* Bajo: los de una articulación y los de torso en máquina o polea, donde no hay que sostener ni equilibrar el peso.

Es una guía por tipo de ejercicio, no una medición tuya. Con máquinas no se ha visto menos músculo que con peso libre (Haugen y cols., 2023):
por eso, si la meta es músculo, entre dos que rinden igual gana el que cansa menos.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import lru_cache
from typing import Any

OWN = "pulsar-"  # así parten los identificadores de los ejercicios que no son de Hevy
LOW, MEDIUM, HIGH = 1, 2, 3
FATIGUE = {LOW: "Cansa poco", MEDIUM: "Cansa medio", HIGH: "Cansa mucho"}

# músculo | equipo | nombre | secundarios | tipo (p: peso, c: peso corporal, a: asistido, t: tiempo, d: distancia) | cómo se llama en Hevy, para usar su figura
_TEXT = """
chest|barbell|Press de banca con barra|triceps,shoulders|p|Bench Press (Barbell)
chest|dumbbell|Press de banca con mancuernas|triceps,shoulders|p|Bench Press (Dumbbell)
chest|machine|Press de pecho en máquina|triceps,shoulders|p|Chest Press (Machine)
chest|dumbbell|Press de banca inclinado con mancuernas|triceps,shoulders|p|Incline Bench Press (Dumbbell)
chest|barbell|Press de banca inclinado con barra|triceps,shoulders|p|Incline Bench Press (Barbell)
chest|machine|Press de pecho inclinado en máquina|triceps,shoulders|p|Incline Chest Press (Machine)
chest|smith|Press de banca en Smith|triceps,shoulders|p|Bench Press (Smith Machine)
chest|smith|Press de banca inclinado en Smith|triceps,shoulders|p|Incline Bench Press (Smith Machine)
chest|none|Flexiones de brazos|triceps,shoulders|c|Push Up
chest|none|Fondos para pecho|triceps,shoulders|c|Chest Dip
chest|machine|Aperturas en máquina||p|Chest Fly (Machine);Butterfly (Pec Deck)
chest|cable|Cruce de poleas||p|Cable Fly Crossovers
chest|cable|Aperturas en polea baja||p|Low Cable Fly Crossovers
chest|dumbbell|Aperturas con mancuernas||p|Chest Fly (Dumbbell)
chest|band|Aperturas con banda elástica||p|Chest Fly (Band)
lats|cable|Jalón al pecho en polea|biceps,upper_back|p|Lat Pulldown (Cable)
lats|none|Dominadas|biceps,upper_back|c|Pull Up
lats|machine|Dominadas asistidas|biceps,upper_back|a|Pull Up (Assisted);Pull Up
lats|cable|Jalón al pecho agarre neutro en polea|biceps,upper_back|p|Lat Pulldown - Close Grip (Cable)
lats|none|Dominadas supinas|biceps,upper_back|c|Chin Up
lats|machine|Jalón al pecho en máquina|biceps,upper_back|p|Lat Pulldown (Machine)
lats|cable|Pullover en polea alta||p|Straight Arm Lat Pulldown (Cable);Rope Straight Arm Pulldown
lats|dumbbell|Pullover con mancuerna||p|Pullover (Dumbbell)
lats|band|Jalón con banda elástica|biceps|p|Lat Pulldown (Band)
upper_back|cable|Remo sentado en polea|lats,biceps|p|Seated Cable Row - V Grip (Cable)
upper_back|machine|Remo en máquina con apoyo|lats,biceps|p|Seated Row (Machine);Iso-Lateral Row (Machine)
upper_back|dumbbell|Remo con mancuerna a una mano|lats,biceps|p|Dumbbell Row
upper_back|dumbbell|Remo con mancuernas en banco inclinado|lats,biceps|p|Chest Supported Incline Row (Dumbbell)
upper_back|barbell|Remo inclinado con barra|lats,biceps,lower_back|p|Bent Over Row (Barbell)
upper_back|barbell|Remo en barra T|lats,biceps,lower_back|p|T Bar Row
upper_back|none|Remo invertido|lats,biceps|c|Inverted Row
traps|dumbbell|Encogimientos con mancuernas||p|Shrug (Dumbbell)
traps|barbell|Encogimientos con barra||p|Shrug (Barbell)
lower_back|none|Extensión lumbar en banco|glutes,hamstrings|c|Back Extension (Hyperextension)
hamstrings|barbell|Peso muerto convencional|glutes,lower_back|p|Deadlift (Barbell)
shoulders|dumbbell|Press de hombros con mancuernas|triceps|p|Shoulder Press (Dumbbell)
shoulders|machine|Press de hombros en máquina|triceps|p|Seated Shoulder Press (Machine);Shoulder Press (Machine Plates)
shoulders|barbell|Press militar con barra|triceps|p|Overhead Press (Barbell);Standing Military Press (Barbell)
shoulders|dumbbell|Press Arnold|triceps|p|Arnold Press (Dumbbell)
shoulders|dumbbell|Elevaciones laterales con mancuernas||p|Lateral Raise (Dumbbell)
shoulders|cable|Elevaciones laterales en polea||p|Lateral Raise (Cable)
shoulders|machine|Elevaciones laterales en máquina||p|Lateral Raise (Machine)
shoulders|machine|Pájaros en máquina||p|Rear Delt Reverse Fly (Machine)
shoulders|dumbbell|Pájaros con mancuernas||p|Rear Delt Reverse Fly (Dumbbell)
shoulders|cable|Face pull en polea||p|Face Pull
shoulders|dumbbell|Elevaciones frontales con mancuernas||p|Front Raise (Dumbbell)
quadriceps|machine|Prensa de piernas|glutes|p|Leg Press (Machine)
quadriceps|machine|Sentadilla hack en máquina|glutes|p|Hack Squat (Machine);Hack Squat
quadriceps|barbell|Sentadilla con barra|glutes,lower_back|p|Squat (Barbell)
quadriceps|dumbbell|Sentadilla búlgara con mancuernas|glutes|p|Bulgarian Split Squat (Dumbbell);Bulgarian Split Squat
quadriceps|smith|Sentadilla en Smith|glutes|p|Squat (Smith Machine)
quadriceps|dumbbell|Sentadilla copa con mancuerna|glutes|p|Goblet Squat
quadriceps|barbell|Sentadilla frontal con barra|glutes,lower_back|p|Front Squat
quadriceps|dumbbell|Zancadas con mancuernas|glutes|p|Lunge (Dumbbell)
quadriceps|none|Sentadilla con peso corporal|glutes|c|Squat (Bodyweight)
quadriceps|kettlebell|Sentadilla copa con pesa rusa|glutes|p|Kettlebell Goblet Squat
quadriceps|machine|Extensiones de pierna en máquina||p|Leg Extension (Machine)
hamstrings|dumbbell|Peso muerto rumano con mancuernas|glutes,lower_back|p|Romanian Deadlift (Dumbbell)
hamstrings|barbell|Peso muerto rumano con barra|glutes,lower_back|p|Romanian Deadlift (Barbell)
hamstrings|barbell|Buenos días con barra|glutes,lower_back|p|Good Morning (Barbell)
hamstrings|machine|Curl femoral sentado||p|Seated Leg Curl (Machine)
hamstrings|machine|Curl femoral acostado||p|Lying Leg Curl (Machine)
hamstrings|none|Curl nórdico||c|Nordic Hamstrings Curls
glutes|barbell|Hip thrust con barra|hamstrings|p|Hip Thrust (Barbell)
glutes|machine|Hip thrust en máquina|hamstrings|p|Hip Thrust (Machine)
glutes|smith|Hip thrust en Smith|hamstrings|p|Hip Thrust (Smith Machine)
glutes|none|Puente de glúteos|hamstrings|c|Glute Bridge
glutes|machine|Patada de glúteo en máquina||p|Glute Kickback (Machine);Rear Kick (Machine)
glutes|cable|Patada de glúteo en polea||p|Standing Cable Glute Kickbacks
abductors|machine|Abducción de cadera en máquina||p|Hip Abduction (Machine)
adductors|machine|Aducción de cadera en máquina||p|Hip Adduction (Machine)
biceps|dumbbell|Curl de bíceps con mancuernas||p|Bicep Curl (Dumbbell)
biceps|dumbbell|Curl inclinado con mancuernas||p|Seated Incline Curl (Dumbbell)
biceps|barbell|Curl de bíceps con barra Z||p|EZ Bar Biceps Curl
biceps|cable|Curl de bíceps en polea||p|Bicep Curl (Cable)
biceps|machine|Curl predicador en máquina||p|Preacher Curl (Machine)
biceps|dumbbell|Curl martillo con mancuernas|forearms|p|Hammer Curl (Dumbbell)
biceps|band|Curl con banda elástica||p|Hammer Curl (Band)
triceps|cable|Extensión de tríceps sobre la cabeza en polea||p|Overhead Triceps Extension (Cable)
triceps|cable|Extensión de tríceps en polea||p|Triceps Pushdown;Triceps Pressdown
triceps|cable|Extensión de tríceps con cuerda en polea||p|Triceps Rope Pushdown
triceps|dumbbell|Extensión de tríceps sobre la cabeza con mancuerna||p|Triceps Extension (Dumbbell)
triceps|barbell|Press francés con barra Z||p|Skullcrusher (Barbell)
triceps|none|Fondos en paralelas|chest,shoulders|c|Triceps Dip
triceps|band|Extensión de tríceps con banda||p|Triceps Pushdown;Triceps Pressdown
forearms|dumbbell|Curl de muñeca con mancuernas||p|Seated Palms Up Wrist Curl
forearms|dumbbell|Paseo del granjero|traps|t|Farmers Walk
calves|machine|Elevación de talones de pie en máquina||p|Standing Calf Raise (Machine)
calves|machine|Elevación de talones en prensa||p|Calf Press (Machine)
calves|smith|Elevación de talones de pie en Smith||p|Standing Calf Raise (Smith)
calves|machine|Elevación de talones sentado||p|Seated Calf Raise
calves|none|Elevación de talones a una pierna||c|Single Leg Standing Calf Raise
abdominals|cable|Crunch en polea||p|Cable Crunch
abdominals|machine|Crunch en máquina||p|Crunch (Machine)
abdominals|none|Elevación de piernas colgado||c|Hanging Leg Raise
abdominals|none|Elevación de rodillas colgado||c|Hanging Knee Raise
abdominals|none|Crunch en el suelo||c|Crunch
abdominals|none|Rueda abdominal||c|Ab Wheel
abdominals|none|Plancha||t|Plank
abdominals|none|Plancha lateral||t|Side Plank
full_body|kettlebell|Swing con pesa rusa|glutes,hamstrings|p|Kettlebell Swing
cardio|machine|Cinta de correr||d|Treadmill
cardio|machine|Bicicleta estática||d|Spinning;Cycling
cardio|machine|Elíptica||d|Elliptical Trainer
cardio|machine|Remo ergómetro||d|Rowing Machine
cardio|machine|Escaladora||t|Stair Machine;Stair Machine (Steps);Stair Machine (Floors)
cardio|none|Saltar la cuerda||t|Jump Rope
"""
_KINDS = {"p": "weight_reps", "c": "bodyweight_reps", "a": "bodyweight_assisted_reps", "t": "duration", "d": "distance_duration"}
KINDS = frozenset({"weight_reps", "reps_only", "bodyweight_reps", "bodyweight_assisted_reps", "duration", "weight_duration", "distance_duration",
                   "short_distance_weight"})


def _plain(name: str) -> str:
    from . import gym  # gym usa esta lista: se importa aquí para que ninguno espere al otro

    return gym.plain(name)


def slug(name: str) -> str:
    return OWN + _plain(name).replace(" ", "-")[:60]


FIGURES = "figuras/"  # los dibujos, junto a la página (web/figuras, con su licencia)


def picture(template: str) -> str:
    """El dibujo de un ejercicio de esta lista."""
    return f"{FIGURES}{template[len(OWN):]}.png"


@lru_cache(maxsize=1)
def rows() -> tuple[dict[str, Any], ...]:
    """La lista propia, con la misma forma que la de Hevy (analysis.exercise_rows)."""
    out = []
    for line in _TEXT.strip().splitlines():
        muscle, gear, name, also, kind, _ = line.split("|")
        out.append({"template_id": slug(name), "title": name, "kind": _KINDS[kind], "muscle": muscle, "equipment": gear, "is_custom": 0, "url": picture(slug(name)),
                    "secondary": json.dumps([m for m in also.split(",") if m])})
    return tuple(out)


@lru_cache(maxsize=1)
def by_id() -> Mapping[str, dict[str, Any]]:
    return {r["template_id"]: r for r in rows()}


_HEAVY = re.compile(r"\b(deadlift|peso muerto|good morning|buenos dias|squat|sentadilla|bent over row|remo inclinado|pendlay|clean|snatch|thruster|jerk|"
                    r"cargada|arranque|t bar|barra t|rack pull)\b")
_EASY_SQUAT = re.compile(r"\b(hack|goblet|copa|bulgarian|bulgara|split|belt|pendulum|peso corporal|bodyweight|single leg|una pierna)\b")
LEGS = frozenset({"quadriceps", "hamstrings", "glutes", "lower_back", "full_body"})


@lru_cache(maxsize=1)
def in_hevy() -> Mapping[str, tuple[str, ...]]:
    """Identificador -> los nombres con que Hevy puede tener ese ejercicio, del más al menos exacto."""
    lines = (line.split("|") for line in _TEXT.strip().splitlines())
    return {slug(x[2]): tuple(_plain(n) for n in x[5].split(";")) for x in lines}


@lru_cache(maxsize=1)
def pictures() -> Mapping[str, str]:
    """Identificador -> su dibujo."""
    return {k: r["url"] for k, r in by_id().items()}


def fatigue(name: str, muscle: str, equipment: str, *, compound: bool) -> int:
    """Cuánto cansa todo el cuerpo una serie dura, del 1 al 3."""
    key = _plain(name)
    if _HEAVY.search(key) and not _EASY_SQUAT.search(key) and equipment in ("barbell", "plate", "other"):
        return HIGH
    if not compound:
        return LOW
    if equipment in ("machine", "cable", "smith", "band") and muscle not in LEGS:
        return LOW
    return MEDIUM


# (palabras del nombre, músculo, qué se vio): solo los que ganaron en una comparación directa.
_PROVEN: tuple[tuple[str, str, str], ...] = (
    (r"seated leg curl|curl femoral sentado|curl de pierna sentado", "hamstrings", "Sentado hizo crecer más los isquiotibiales que acostado."),
    (r"overhead triceps|triceps extension overhead|triceps sobre la cabeza|extension de triceps por encima", "triceps",
     "Sobre la cabeza hizo crecer más el tríceps que con los brazos abajo."),
    (r"standing calf|talones de pie|pantorrillas? de pie|calf press|calf extension|(press|extension) de pantorrillas?|talones en prensa", "calves", "Con la rodilla estirada crecieron más las pantorrillas que sentado."),
)


# Con impulso, a saltos o de equilibrio: la carga que le llega al músculo no se controla, así que no sirven para ir subiendo de a poco.
_ODD = re.compile(r"\b(kipping|renegad\w+|clap|jump\w*|saltos?|salto al|plyo\w*|pliometric\w*|push press|handstand|pino|pistol|one arm push ups?|flexion(es)? a una mano|"
                  r"shoulder taps?|halo|muscle ups?|scapular|escapulares|around the world|ring|anillas)\b")


@lru_cache(maxsize=4096)
def odd(name: str) -> bool:
    """¿Es de los que Pulsar no propone? Siguen en la lista completa: si lo eliges tú, va."""
    return bool(_ODD.search(_plain(name)))


def proven(name: str, muscle: str) -> str:
    key = _plain(name)
    return next((said for words, m, said in _PROVEN if m == muscle and re.search(words, key)), "")
