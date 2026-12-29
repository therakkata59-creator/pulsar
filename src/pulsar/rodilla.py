# Escrito por Matías Hernán
"""Dónde duele la rodilla y qué cambia según el punto, dentro de «Tengo una molestia».

En el dibujo se toca el punto (web/rodilla.js) y de ahí salen cuatro cosas: qué suele ser, qué ejercicios bajan, hasta dónde doblarla y qué sumar.

* Justo sobre o bajo la rótula: suele ser un tendón. Si duele hace meses, van las 4 etapas de tendon.py. El de arriba se carga más mientras más se dobla la
  rodilla, así que parte doblándola poco (Sprague y cols., 2019: opinión de expertos, no hay ensayos).
* Alrededor o detrás de la rótula: la presión es mayor entre 60 y 90° y cuando la rodilla pasa la punta del pie (revisión de 37 estudios, 2022). Ejercicio de
  muslo o de cadera por 6 a 12 semanas (Ophey y cols., 2025).
* Por fuera: suele ser la cintilla. La fuerza de cadera es lo que más se repite en los estudios (revisión de 13 estudios, 2024).
* Por dentro: el ejercicio dio lo mismo que operar un menisco gastado (Kise y cols., 2016), pero desde aquí no se sabe qué es.
* Por atrás: muchas veces viene de otra cosa dentro de la rodilla (revisión del quiste de Baker, 2015): se cuida y se manda a consultar.

Cuánto baja cada ejercicio y en qué paso se dobla más son reglas de Pulsar, y así se dice en «Cómo se calcula». No es un diagnóstico.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from . import gym, progresion

ZONE = "rodilla"
HIP = "hip abduction machine"  # gym.ADDED: el que se suma si no haces ninguno de cadera
HIP_LABEL = "Abducción de cadera (máquina)"
HIP_SETS, HIP_REPS = 3, (12, 15)
LITTLE, SQUARE = 60, 90  # hasta cuántos grados se dobla
AHEAD = 2  # por fuera, lo de dos piernas va dos pasos más arriba

_BEND = ("squat", "sentadilla", "lunge", "zancada", "estocada", "leg press", "press de pierna", "prensa", "step up", "hack", "bulgar", "pistol", "sissy", "wall sit")
_STAND = ("squat", "sentadilla", "lunge", "zancada", "estocada", "step up", "bulgar", "pistol")
_ONE = ("lunge", "zancada", "estocada", "split", "bulgar", "pistol", "sissy", "step up", "una pierna", "single leg", "unilateral", "jump", "salto")


@dataclass(frozen=True)
class Spot:
    label: str
    may: str  # qué suele ser
    do: tuple[str, ...]  # qué hacer, además de lo que ya se ve (hasta dónde doblarla, la cadera, qué baja)
    run: str  # y al correr
    see: str = ""  # cuándo consultar, además de lo de siempre
    tendon: bool = False  # si duele hace meses, van las 4 etapas
    hip: bool = False  # suma fuerza de cadera
    muscles: tuple[str, ...] = ()  # otros músculos de Hevy que también la cargan ahí
    words: tuple[str, ...] = ()


_SLOWLY = "A un tendón le sirve más el peso que sube de a poco que el reposo"
_RUN = "Evita las bajadas y la velocidad: cargan más esa zona. Dar pasos más cortos y seguidos la carga menos."
_SNAP = "Consulta hoy mismo si de golpe no puedes estirar la pierna."

SPOTS: dict[str, Spot] = {
    "arriba": Spot("Justo sobre la rótula", "Suele ser el tendón del cuádriceps, el que une el muslo con la rótula.", (_SLOWLY, "Se carga más mientras más doblas la rodilla"), _RUN, _SNAP, tendon=True),
    "rotula": Spot("Alrededor o detrás de la rótula", "Suele ser la presión detrás de la rótula: molesta en las escaleras y en cuclillas.",
                   ("Que la rodilla no pase la punta del pie", "Prensa o Smith antes que estocadas: son más estables"), _RUN, "Si en 6 semanas no cambia, que la vea un kinesiólogo.", hip=True),
    "abajo": Spot("Justo bajo la rótula", "Suele ser el tendón de la rótula, el que la une con la canilla.", (_SLOWLY, "Correr y saltar lo cargan más que una sentadilla"), _RUN, _SNAP, tendon=True),
    "afuera": Spot("Por fuera", "Suele ser la cintilla, una banda que baja por fuera del muslo. Molesta sobre todo al correr y en bajada.",
                   ("Lo de una pierna baja más que lo de dos", "Que la rodilla no se te vaya hacia adentro"),
                   "Menos kilómetros, sin bajadas y sin cerros: es lo que más la irrita. Dar pasos más cortos y seguidos ayuda.", hip=True),
    "adentro": Spot("Por dentro", "Puede ser el menisco, un ligamento o los tendones de ese lado: desde aquí no se sabe cuál.",
                    ("Pie firme: sin girar la rodilla con el peso encima", "El curl de pierna y la aducción también bajan"), "Elige terreno parejo y sin giros bruscos.",
                    "Consulta pronto si se traba, se hincha o sientes que se te va.", muscles=("adductors",), words=("leg curl", "curl pierna", "curl femoral", "nordic")),
    "atras": Spot("Por atrás", "Muchas veces viene de otra cosa dentro de la rodilla: conviene que la vean.",
                  ("Muévela suave todos los días, sin forzarla", "Curl, peso muerto y pantorrilla también bajan"), "Elige terreno parejo y no estires la zancada.",
                  "Consulta hoy mismo si se hincha o duele la pantorrilla: puede ser un coágulo.", muscles=("hamstrings", "calves")),
}


def read(value: Any) -> tuple[str, ...]:
    """Los puntos guardados, en el orden del dibujo. Lo que no se entiende, se ignora."""
    return tuple(k for k in SPOTS if k in value) if isinstance(value, (list, tuple)) else ()


def valid(value: Any) -> bool:
    return isinstance(value, list) and 0 < len(value) <= len(SPOTS) and all(isinstance(k, str) and k in SPOTS for k in value)


def tendon(spots: Sequence[str]) -> bool:
    """¿Todo lo que duele es tendón? Solo así van las 4 etapas. Sin decir dónde, puede ser."""
    return all(SPOTS[k].tendon for k in spots)


def hip(spots: Iterable[str]) -> bool:
    return any(SPOTS[k].hip for k in spots)


def label(spots: Sequence[str]) -> str:
    """«Justo bajo la rótula»; con más de uno, «Justo sobre la rótula y por fuera»."""
    names = [SPOTS[k].label for k in spots]
    names = [names[0], *(n[0].lower() + n[1:] for n in names[1:])] if names else []
    return "" if not names else names[0] if len(names) == 1 else f"{', '.join(names[:-1])} y {names[-1]}"


def _has(key: str, words: Iterable[str]) -> bool:
    return any(w in key for w in words)


def share(spots: Sequence[str], exercise: str, step: int, steps: Sequence[float]) -> float:
    """Con qué parte de tu peso va un ejercicio en ese paso. Solo por fuera hay diferencia: ahí molesta más al apoyarse en una pierna."""
    if tuple(spots) != ("afuera",) or not step or _has(gym.plain(exercise), _ONE):
        return steps[step]
    return steps[min(step + AHEAD, len(steps) - 1)]


def bend(spots: Iterable[str], part: float) -> int:
    """Hasta cuántos grados doblarla con peso, según con qué parte de tu peso vas. 0: como siempre."""
    found = [0]
    for k in spots:
        if k in ("arriba", "rotula"):
            found.append(LITTLE if part < 0.8 else SQUARE if part < 1 else 0)
        elif k != "afuera":
            found.append(SQUARE if part < 1 else 0)
    return min((d for d in found if d), default=0)


def bend_said(degrees: int) -> str:
    return {LITTLE: f"Dobla la rodilla hasta unos {LITTLE}°, bastante menos que un ángulo recto.", SQUARE: f"No dobles la rodilla más de {SQUARE}°, un ángulo recto."}.get(degrees, "")


def notes(spots: Sequence[str], exercise: str, muscle: str, part: float) -> tuple[str, ...]:
    """Cómo hacer ese ejercicio si duele ahí. Una frase, dos como mucho: también van en Hevy."""
    key, out = gym.plain(exercise), []
    press = "press" in key or "prensa" in key
    if muscle in ("calves", "cardio") or not spots:
        return ()
    if _has(key, _BEND) or muscle == "quadriceps" and not press and _has(key, ("extension",)):
        front = _has(key, ("extension",))
        if limit := bend(spots, part):
            out.append("Parte con la rodilla menos doblada que siempre." if front and limit == LITTLE else "" if front else bend_said(limit))
        if "rotula" in spots and _has(key, _STAND):
            out.append("Que la rodilla no pase la punta del pie.")
        if "adentro" in spots and _has(key, _STAND):
            out.append("Pie firme: no gires la rodilla con el peso encima.")
        if "afuera" in spots and _has(key, _ONE):
            out.append("Que la rodilla no se te vaya hacia adentro.")
        if "atras" in spots:
            out.append("Al estirar, no la tranques.")
    elif {"adentro", "atras"} & set(spots) and "curl" in key:
        out.append("Dóblala solo hasta donde no moleste.")
    return tuple(n for n in out if n)[:2]


def hip_added(name: str, care: str, today: date) -> progresion.Advice:
    """El ejercicio de cadera que se suma a una sesión que carga la rodilla. En los estudios fueron de 2 a 3 series de 10 a 20."""
    low, high = HIP_REPS
    return progresion.Advice(
        exercise=name, group="abductores", kind="peso", action="cadera", plan=f"{HIP_SETS} × {low}–{high}", effort="RPE 7–8 · sin llegar al fallo",
        why="Una cadera más fuerte es parte de lo que se usa cuando duele ahí. No está en tu rutina: lo sumo yo.", notes=("Con un peso que te deje 2 o 3 repeticiones de sobra.",),
        last="", last_day=today, sessions=0, weight=None, sets=HIP_SETS, reps=HIP_REPS, learned=False, e1rm=None, change=None, status=None, best="", best_now=False, spark=(),
        series=tuple(progresion.SetPlan("normal", None, HIP_REPS) for _ in range(HIP_SETS)), muscle="abductors", rest=90, care=care, added=True)


def data(run: bool = False) -> dict[str, Any]:
    """Los puntos para web/rodilla.js. ``b``: hasta dónde se dobla al partir."""
    return {k: {"n": s.label, "may": s.may, "do": [s.run] if run else list(s.do), "see": s.see, "t": int(s.tendon), "hip": int(s.hip), "b": 0 if run else bend([k], 0.5)} for k, s in SPOTS.items()}


def advice(spots: Sequence[str], degrees: int) -> dict[str, Any]:
    """Lo mismo, ya con tu rodilla: los puntos y hasta dónde doblarla hoy."""
    return {"spot": list(spots), "bend": degrees}


def loaded(names: Mapping[str, tuple[str, str]], loads: Any) -> dict[str, str]:
    """Qué puntos carga cada ejercicio tuyo, para mostrarlos al tocar el dibujo. ``names``: clave -> (nombre, músculo)."""
    return {key: " ".join(found) for key, (name, muscle) in names.items() if (found := [k for k in SPOTS if loads(ZONE, name, muscle, (k,))])}
