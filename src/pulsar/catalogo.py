# Escrito por Matías Hernán
"""Los ejercicios de Pulsar y lo que se sabe de cada uno.

Quien conecta su llave de Hevy usa la lista completa de Hevy. Quien no, usa esta, escrita para Pulsar: alcanza para armar rutinas y
anotarlas aquí mismo (registro.py). Los ejercicios que creas tú se suman a la que uses.

Además, cuánto cansa cada ejercicio (``fatigue``) y cuáles rindieron más en estudios que los compararon (``proven``):

* Alto: mueven mucho peso con barra libre y cargan la espalda o todo el cuerpo (peso muerto, sentadilla, remo inclinado).
* Medio: los demás de varias articulaciones con peso libre, y los de pierna en máquina.
* Bajo: los de una articulación y los de torso en máquina o polea, donde no hay que sostener ni equilibrar el peso.

Es una guía por tipo de ejercicio, no una medición tuya. Con máquinas se gana tanto músculo como con peso libre (Haugen y cols., 2023):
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

# músculo | equipo | nombre | secundarios | tipo (p: peso, c: peso corporal, a: asistido, t: tiempo, d: distancia)
_TEXT = """
chest|barbell|Press de banca con barra|triceps,shoulders|p
chest|dumbbell|Press de banca con mancuernas|triceps,shoulders|p
chest|machine|Press de pecho en máquina|triceps,shoulders|p
chest|dumbbell|Press de banca inclinado con mancuernas|triceps,shoulders|p
chest|barbell|Press de banca inclinado con barra|triceps,shoulders|p
chest|machine|Press de pecho inclinado en máquina|triceps,shoulders|p
chest|smith|Press de banca en Smith|triceps,shoulders|p
chest|smith|Press de banca inclinado en Smith|triceps,shoulders|p
chest|none|Flexiones de brazos|triceps,shoulders|c
chest|none|Fondos para pecho|triceps,shoulders|c
chest|machine|Aperturas en máquina||p
chest|cable|Cruce de poleas||p
chest|cable|Aperturas en polea baja||p
chest|dumbbell|Aperturas con mancuernas||p
chest|band|Aperturas con banda elástica||p
lats|cable|Jalón al pecho en polea|biceps,upper_back|p
lats|none|Dominadas|biceps,upper_back|c
lats|machine|Dominadas asistidas|biceps,upper_back|a
lats|cable|Jalón al pecho agarre neutro en polea|biceps,upper_back|p
lats|none|Dominadas supinas|biceps,upper_back|c
lats|machine|Jalón al pecho en máquina|biceps,upper_back|p
lats|cable|Pullover en polea alta||p
lats|dumbbell|Pullover con mancuerna||p
lats|band|Jalón con banda elástica|biceps|p
upper_back|cable|Remo sentado en polea|lats,biceps|p
upper_back|machine|Remo en máquina con apoyo|lats,biceps|p
upper_back|dumbbell|Remo con mancuerna a una mano|lats,biceps|p
upper_back|dumbbell|Remo con mancuernas en banco inclinado|lats,biceps|p
upper_back|barbell|Remo inclinado con barra|lats,biceps,lower_back|p
upper_back|barbell|Remo en barra T|lats,biceps,lower_back|p
upper_back|none|Remo invertido|lats,biceps|c
traps|dumbbell|Encogimientos con mancuernas||p
traps|barbell|Encogimientos con barra||p
lower_back|none|Extensión lumbar en banco|glutes,hamstrings|c
hamstrings|barbell|Peso muerto convencional|glutes,lower_back|p
shoulders|dumbbell|Press de hombros con mancuernas|triceps|p
shoulders|machine|Press de hombros en máquina|triceps|p
shoulders|barbell|Press militar con barra|triceps|p
shoulders|dumbbell|Press Arnold|triceps|p
shoulders|dumbbell|Elevaciones laterales con mancuernas||p
shoulders|cable|Elevaciones laterales en polea||p
shoulders|machine|Elevaciones laterales en máquina||p
shoulders|machine|Pájaros en máquina||p
shoulders|dumbbell|Pájaros con mancuernas||p
shoulders|cable|Face pull en polea||p
shoulders|dumbbell|Elevaciones frontales con mancuernas||p
quadriceps|machine|Prensa de piernas|glutes|p
quadriceps|machine|Sentadilla hack en máquina|glutes|p
quadriceps|barbell|Sentadilla con barra|glutes,lower_back|p
quadriceps|dumbbell|Sentadilla búlgara con mancuernas|glutes|p
quadriceps|smith|Sentadilla en Smith|glutes|p
quadriceps|dumbbell|Sentadilla copa con mancuerna|glutes|p
quadriceps|barbell|Sentadilla frontal con barra|glutes,lower_back|p
quadriceps|dumbbell|Zancadas con mancuernas|glutes|p
quadriceps|none|Sentadilla con peso corporal|glutes|c
quadriceps|kettlebell|Sentadilla copa con pesa rusa|glutes|p
quadriceps|machine|Extensiones de pierna en máquina||p
hamstrings|dumbbell|Peso muerto rumano con mancuernas|glutes,lower_back|p
hamstrings|barbell|Peso muerto rumano con barra|glutes,lower_back|p
hamstrings|barbell|Buenos días con barra|glutes,lower_back|p
hamstrings|machine|Curl femoral sentado||p
hamstrings|machine|Curl femoral acostado||p
hamstrings|none|Curl nórdico||c
glutes|barbell|Hip thrust con barra|hamstrings|p
glutes|machine|Hip thrust en máquina|hamstrings|p
glutes|smith|Hip thrust en Smith|hamstrings|p
glutes|none|Puente de glúteos|hamstrings|c
glutes|machine|Patada de glúteo en máquina||p
glutes|cable|Patada de glúteo en polea||p
abductors|machine|Abducción de cadera en máquina||p
adductors|machine|Aducción de cadera en máquina||p
biceps|dumbbell|Curl de bíceps con mancuernas||p
biceps|dumbbell|Curl inclinado con mancuernas||p
biceps|barbell|Curl de bíceps con barra Z||p
biceps|cable|Curl de bíceps en polea||p
biceps|machine|Curl predicador en máquina||p
biceps|dumbbell|Curl martillo con mancuernas|forearms|p
biceps|band|Curl con banda elástica||p
triceps|cable|Extensión de tríceps sobre la cabeza en polea||p
triceps|cable|Extensión de tríceps en polea||p
triceps|cable|Extensión de tríceps con cuerda en polea||p
triceps|dumbbell|Extensión de tríceps sobre la cabeza con mancuerna||p
triceps|barbell|Press francés con barra Z||p
triceps|none|Fondos en paralelas|chest,shoulders|c
triceps|band|Extensión de tríceps con banda||p
forearms|dumbbell|Curl de muñeca con mancuernas||p
forearms|dumbbell|Paseo del granjero|traps|t
calves|machine|Elevación de talones de pie en máquina||p
calves|machine|Elevación de talones en prensa||p
calves|smith|Elevación de talones de pie en Smith||p
calves|machine|Elevación de talones sentado||p
calves|none|Elevación de talones a una pierna||c
abdominals|cable|Crunch en polea||p
abdominals|machine|Crunch en máquina||p
abdominals|none|Elevación de piernas colgado||c
abdominals|none|Elevación de rodillas colgado||c
abdominals|none|Crunch en el suelo||c
abdominals|none|Rueda abdominal||c
abdominals|none|Plancha||t
abdominals|none|Plancha lateral||t
full_body|kettlebell|Swing con pesa rusa|glutes,hamstrings|p
cardio|machine|Cinta de correr||d
cardio|machine|Bicicleta estática||d
cardio|machine|Elíptica||d
cardio|machine|Remo ergómetro||d
cardio|machine|Escaladora||t
cardio|none|Saltar la cuerda||t
"""
_KINDS = {"p": "weight_reps", "c": "bodyweight_reps", "a": "bodyweight_assisted_reps", "t": "duration", "d": "distance_duration"}
KINDS = frozenset({"weight_reps", "reps_only", "bodyweight_reps", "bodyweight_assisted_reps", "duration", "weight_duration", "distance_duration",
                   "short_distance_weight"})


def _plain(name: str) -> str:
    from . import gym  # gym usa esta lista: se importa aquí para que ninguno espere al otro

    return gym.plain(name)


def slug(name: str) -> str:
    return OWN + _plain(name).replace(" ", "-")[:60]


@lru_cache(maxsize=1)
def rows() -> tuple[dict[str, Any], ...]:
    """La lista propia, con la misma forma que la de Hevy (analysis.exercise_rows)."""
    out = []
    for line in _TEXT.strip().splitlines():
        muscle, gear, name, also, kind = line.split("|")
        out.append({"template_id": slug(name), "title": name, "kind": _KINDS[kind], "muscle": muscle, "equipment": gear, "is_custom": 0, "url": "",
                    "secondary": json.dumps([m for m in also.split(",") if m])})
    return tuple(out)


@lru_cache(maxsize=1)
def by_id() -> Mapping[str, dict[str, Any]]:
    return {r["template_id"]: r for r in rows()}


_HEAVY = re.compile(r"\b(deadlift|peso muerto|good morning|buenos dias|squat|sentadilla|bent over row|remo inclinado|pendlay|clean|snatch|thruster|jerk|"
                    r"cargada|arranque|t bar|barra t|rack pull)\b")
_EASY_SQUAT = re.compile(r"\b(hack|goblet|copa|bulgarian|bulgara|split|belt|pendulum|peso corporal|bodyweight|single leg|una pierna)\b")
LEGS = frozenset({"quadriceps", "hamstrings", "glutes", "lower_back", "full_body"})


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
    (r"standing calf|talones de pie|pantorrillas? de pie|calf press|talones en prensa", "calves", "Con la rodilla estirada crecieron más las pantorrillas que sentado."),
)


def proven(name: str, muscle: str) -> str:
    key = _plain(name)
    return next((said for words, m, said in _PROVEN if m == muscle and re.search(words, key)), "")
