# Escrito por Matías Hernán
"""Qué parte de su músculo trabaja más cada ejercicio, para que las rutinas de Pulsar no repitan siempre la misma.

Es una guía por tipo de ejercicio: ninguno aísla una cabeza. Un curl normal trabaja las dos del bíceps, y el inclinado o el predicador solo
cargan más una zona. Lo que se ha medido: el músculo no crece parejo (Zabaleta-Korta y cols., 2020), variar los ejercicios hizo crecer todas
las zonas medidas (Costa y cols., 2021) y el curl inclinado hizo crecer más la parte alta del brazo y el predicador, la baja (Kassiano y cols., 2025; solo el resumen).

Un ejercicio que no se reconoce no cuenta para ninguna parte: es preferible a adivinar.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from functools import lru_cache
from typing import Any

from . import gym

# grupo -> sus partes (identificador, cómo se dice)
PARTS: dict[str, tuple[tuple[str, str], ...]] = {
    "pecho": (("medio", "pecho medio y bajo"), ("alto", "pecho alto")),
    "espalda": (("dorsal", "dorsales"), ("media", "espalda media")),
    "hombros": (("lateral", "hombro lateral"), ("posterior", "hombro posterior"), ("anterior", "hombro anterior")),
    "biceps": (("larga", "cabeza larga"), ("corta", "cabeza corta"), ("braquial", "braquial")),
    "triceps": (("larga", "cabeza larga"), ("lateral", "cabezas lateral y medial")),
    "cuadriceps": (("vastos", "vastos"), ("recto", "recto femoral")),
    "isquios": (("cadera", "parte alta"), ("rodilla", "parte baja")),
    "pantorrillas": (("gemelos", "gemelos"), ("soleo", "sóleo")),
    "abdomen": (("recto", "recto abdominal"), ("oblicuos", "oblicuos")),
}
WEIGHT = {("abdomen", "recto"): 1.5}  # si solo cabe un ejercicio, primero este
APART = frozenset({"espalda", "hombros", "isquios"})  # aquí cada parte hace otro trabajo: un press no entrena el hombro de atrás, ni un curl de pierna la cadera

# grupo -> (palabras del nombre, partes), gana la primera que calza. Nombres en español e inglés, sin tildes ni signos.
_RULES: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "pecho": ((r"decline push up|flexion(es)? declinad[oa]s?", ("alto",)),  # con los pies arriba
              (r"push ups?|flexion(es)?", ("medio",)),
              (r"incline|inclinad[oa]s?|low cable|polea baja", ("alto",)),
              (r"press|fly|flys|aperturas?|crossovers?|cruzados|cruce|mariposa|butterfly|dips?|fondos?|squeeze|around the world", ("medio",))),
    "hombros": ((r"rear|reverse fly|posterior(es)?|pajaros?|face pull|tiron a la cara|pullaparts?|y raise", ("posterior",)),
                (r"lateral(es)?|upright row|remo al menton", ("lateral",)),
                (r"press|military|militar|arnold|front|frontal(es)?|handstand|pike|overhead", ("anterior",))),
    "biceps": ((r"zottman", ("larga", "corta", "braquial")),
               (r"hammer|martillo|reverse|invertido|pinwheel|rope|cuerda|plate curl", ("braquial",)),
               (r"inclin\w+|drag|behind the back|tras la espalda", ("larga",)),
               (r"preacher|predicador|concentra\w+|spider|arana|overhead", ("corta",)),
               (r"curl", ("larga", "corta"))),
    "triceps": ((r"overhead|sobre la cabeza|por encima|katana|frances|french|skullcrusher|rompecraneos", ("larga",)),
                (r"(triceps extension|extension de triceps) (de un brazo |a un brazo )?(dumbbell|barbell|mancuernas?|barra)", ("larga",)),
                (r"pushdown|pressdown|jalon|polea|poleas|kickback|patada|dips?|fondos?|cerrado|close grip|diamond|diamante|jm press|triceps press|"
                 r"extension de triceps (con|en) .*(polea|banda)|(triceps extension|extension de triceps) (cable|machine|maquina)", ("lateral",))),
    "cuadriceps": ((r"extension(es)?|sissy", ("recto",)),
                   (r"squats?|sentadillas?|press|prensa|lunges?|zancadas?|estocadas?|step up|hack|wall sit", ("vastos",))),
    "isquios": ((r"curls?|ham raise|nordic\w*", ("rodilla",)),
                (r"deadlift|peso muerto|good morning|buenos dias", ("cadera",))),
    "pantorrillas": ((r"seated|sentad[oa]", ("soleo",)),
                     (r"calf|calves|pantorrillas?|gemelos?|talones", ("gemelos",))),
    "abdomen": ((r"oblique|oblicuos?|flexion lateral|side|twist|rotation|rotacion|heel taps|pallof|landmine|lenadora|elbow to knee|bicycle|lateral", ("oblicuos",)),
                (r"crunch|abdominal|raise|elevacion|sit up|wheel|rueda|plank|plancha|toes? |v up|jack ?knife|hollow|dead bug|scissors|flutter|dragon\w*|l sit|spiderman", ("recto",))),
}
_BACK = {"lats": ("dorsal",), "upper_back": ("media",)}  # la espalda baja va aparte
_BOTH = re.compile(r"\b(meadows|low row|single arm cable row|remo en polea a una mano)\b")  # remos con el codo pegado: también dorsales


@lru_cache(maxsize=4096)
def of(name: str, muscle: str) -> tuple[str, ...]:
    """Las partes que más trabaja ese ejercicio. Vacío: no se sabe."""
    if muscle in _BACK:
        return ("dorsal", "media") if _BOTH.search(gym.plain(name)) else _BACK[muscle]
    key = gym.plain(name)
    return next((parts for words, parts in _RULES.get(gym.group_of(muscle), ()) if re.search(rf"\b(?:{words})", key + " ")), ())


def areas(name: str, muscle: str) -> tuple[str, ...]:
    """Lo que hay que seguir entrenando para no perder lo ganado en ese ejercicio: su músculo y, donde cada parte hace otro trabajo, esa parte. Vacío: no se sabe."""
    group = gym.group_of(muscle)
    if group == "otros":
        return ()
    return tuple(f"{group} {p}" for p in (of(name, muscle) if group in APART else ())) or (muscle,)


def names(group: str, parts: Iterable[str]) -> list[str]:
    parts = set(parts)
    return [label for key, label in PARTS.get(group, ()) if key in parts]


def label(name: str, muscle: str) -> str:
    """«Cabeza larga», para mostrar junto al ejercicio. Vacío si no se sabe."""
    return said(gym.group_of(muscle), of(name, muscle))


def said(group: str, found: Sequence[str]) -> str:
    words = names(group, found)
    if group == "biceps" and {"larga", "corta"} <= set(found):
        words = ["las dos cabezas", *words[2:]]
    text = " y ".join(words)
    return text[:1].upper() + text[1:]


def worth(group: str, chosen: Iterable[tuple[str, ...]]) -> float:
    """Cuántas partes distintas cubren esos ejercicios."""
    return sum(WEIGHT.get((group, part), 1.0) for part in dict.fromkeys(p for parts in chosen for p in parts))


def varied(options: Sequence[Any], keep: int) -> list[Any]:
    """Los primeros ``keep``; si con eso alguna parte se queda sin ejercicio y más abajo hay uno, ese entra en vez del último que se repite."""
    out = list(options[:keep])
    for x in options[keep:]:
        have = [p for y in out for p in of(y.name, y.muscle)]
        if set(of(x.name, x.muscle)) <= set(have):
            continue
        at = next((i for i in range(len(out) - 1, 0, -1) if all(have.count(p) > 1 for p in of(out[i].name, out[i].muscle))), None)
        if at is not None:
            out[at] = x
    return out
