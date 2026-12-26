# Escrito por Matías Hernán
"""Cuántas series lleva hoy cada ejercicio de la rutina que elegiste, y cuál conviene adelantar.

La rutina la eliges tú; aquí solo se ajusta por dentro. Las reglas salen de los estudios que explica «Cómo se calcula»:

* Cada músculo tiene una meta semanal (avance.goals; sin eso, gym.target). Se reparte entre las veces que lo entrenas, así que su parte de una sesión
  es meta ÷ veces por semana, con tope de GOOD: con descansos largos, pasadas 6 a 8 series duras por sesión cada una suma
  menos (Krieger, Weightology) y desde unas 11 ya no es probable que otra se note (Remmert y cols., 2026).
* Se llega de a poco: hasta PER_MUSCLE series más por músculo y PER_SESSION en toda la sesión, en ejercicios que no pasen de
  EACH. De 2 a 4 series por ejercicio ya se consigue casi todo (Bernárdez-Vázquez y cols., 2022; Krieger).
* Si un ejercicio está estancado y al músculo no le faltan series, se prueba con una sola más. Es una prueba: en gente entrenada, sumar
  series no hizo crecer más que mantenerlas (Barsuhn y cols., 2025).
* Si un músculo pasa de 11 en una sesión y su semana ya está completa, se le quita una serie a algún ejercicio.
* Lo que va primero se hace mejor y gana más fuerza, sea un músculo grande o chico (Simão y cols., 2012): un músculo que va muy
  bajo en su semana se adelanta a otro que ya llegó. Para crecer el orden casi no importa, así que solo se mueve en ese caso.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from . import gym

GOOD = 10.0  # lo más que se busca por músculo en una sesión
EACH = 4  # hasta cuántas series se le suman a un ejercicio
PER_MUSCLE, PER_SESSION = 2, 4  # lo más que se suma de una vez
WEEK_MAX = 20.0  # series por semana desde las que sumar más casi no ayuda
LATE = 0.8  # un músculo se adelanta si hace menos del 80% de su meta semanal
MAIN = frozenset({"pecho", "espalda", "hombros", "biceps", "triceps", "cuadriceps", "isquios", "gluteos", "pantorrillas", "abdomen"})


@dataclass(frozen=True)
class Item:
    """Un ejercicio de la sesión, con las series que haría si nada cambia."""

    key: str
    muscle: str  # el principal, con los nombres de Hevy
    also: tuple[str, ...]  # los secundarios
    sets: int
    free: bool = True  # se le puede sumar: no baja, no vuelve de una pausa y la última vez no se le sumó
    stuck: bool = False  # lleva 3 sesiones sin mejorar y no hay otra cosa que ajustar

    @property
    def group(self) -> str:
        return gym.group_of(self.muscle)


def totals(items: Sequence[Item]) -> tuple[dict[str, float], dict[str, float]]:
    """(series por grupo, series por músculo de Hevy) de la sesión: 1 al principal y ½ a cada secundario."""
    groups: dict[str, float] = defaultdict(float)
    muscles: dict[str, float] = defaultdict(float)
    for x in items:
        muscles[x.muscle] += x.sets
        for m in dict.fromkeys(x.also):
            if m not in (x.muscle, "cardio"):
                muscles[m] += x.sets / 2
        groups[x.group] += x.sets
        for g in gym.helped(x.group, x.also):
            groups[g] += x.sets / 2
    return dict(groups), dict(muscles)


def goal_of(group: str, goals: Mapping[str, float] | None) -> float:
    """La meta semanal de un músculo: la que le toca según cómo va (avance.py) o, sin eso, la de siempre. 0: no te interesa."""
    return goals[group] if goals and group in goals else gym.target(group)


def share(group: str, often: Mapping[str, float], goals: Mapping[str, float] | None = None) -> float:
    """Cuántas series de ese músculo conviene hacer en una sesión, según cada cuánto lo entrenas."""
    return min(goal_of(group, goals) / max(often.get(group, 0.0), 1.0), GOOD)


def changes(items: Sequence[Item], weekly: Mapping[str, float], often: Mapping[str, float], *, rested: bool = True,
            goals: Mapping[str, float] | None = None) -> dict[str, int]:
    """Ejercicio -> series que se le suman o se le quitan. ``rested``: amaneciste bien para hacer algo más."""
    change: dict[str, int] = defaultdict(int)
    groups, muscles = totals(items)
    left = PER_SESSION

    def room(x: Item) -> bool:
        return x.free and x.sets + change[x.key] < EACH and muscles.get(x.muscle, 0.0) < gym.SESSION_MAX

    def add(x: Item) -> None:
        nonlocal left
        change[x.key] += 1
        left -= 1
        groups[x.group] += 1
        muscles[x.muscle] += 1

    if rested:
        short = [g for g in dict.fromkeys(x.group for x in items)
                 if g in MAIN and weekly.get(g, 0.0) < goal_of(g, goals) - 0.5]
        for g in sorted(short, key=lambda g: weekly.get(g, 0.0) / goal_of(g, goals)):
            for _ in range(PER_MUSCLE):
                options = [x for x in items if x.group == g and room(x)]
                if left <= 0 or not options or share(g, often, goals) - groups[g] < 0.5:
                    break
                # primero el que está estancado; luego, el que menos series lleva
                add(min(options, key=lambda x: (change[x.key], not x.stuck, x.sets)))
        for x in items:
            g = x.group
            if x.stuck and g in MAIN and goal_of(g, goals) > 0 and g not in short and not change[x.key] and left > 0 and room(x) \
                    and weekly.get(g, 0.0) < WEEK_MAX and not any(change[y.key] for y in items if y.group == g):
                add(x)

    for muscle, value in sorted(muscles.items(), key=lambda mv: -mv[1]):
        group = gym.group_of(muscle)
        if group not in MAIN or weekly.get(group, 0.0) < goal_of(group, goals):
            continue
        options = [(x.sets, i, x) for i, x in enumerate(items) if x.muscle == muscle and x.sets >= 3 and change[x.key] == 0]
        for _, _, x in sorted(options, key=lambda o: (-o[0], -o[1])):
            if value <= gym.SESSION_MAX + 0.5:
                break
            change[x.key] -= 1
            value -= 1
    return {key: n for key, n in change.items() if n}


def ahead(groups: Sequence[str], weekly: Mapping[str, float], goals: Mapping[str, float] | None = None) -> tuple[str, str] | None:
    """(el músculo que conviene adelantar, el que va antes y ya llega a su meta), mirando el orden de una sesión.

    ``groups``: el músculo de cada ejercicio, en orden. El que va antes tiene que llevar 2 ejercicios o más: unas lumbares en
    el día de pierna no son un día de espalda. El abdomen no se adelanta: cansarlo primero quita apoyo en los ejercicios grandes."""
    done: str | None = None
    found: list[tuple[float, str, str]] = []
    for key in (g for g in dict.fromkeys(groups) if g in MAIN):
        part = weekly.get(key, 0.0) / (goal_of(key, goals) or gym.target(key))
        if part >= 1:
            done = done or (key if list(groups).count(key) >= 2 else None)
        elif done and part < LATE and key != "abdomen":
            found.append((part, key, done))
    return min(found)[1:] if found else None
