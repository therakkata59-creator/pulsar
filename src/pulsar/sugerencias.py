# Escrito por Matías Hernán
"""Ejercicios que podrías sumar a la rutina que elegiste. Son opcionales: si no marcas ninguno, va tu rutina de siempre.

Aparecen solo cuando sirven: un músculo lleva menos series de las que necesita en la semana y la rutina no alcanza a cubrirlas
con lo que ya tiene. Agregarlo ahí le da, además, un segundo día en la semana, que es lo que más ayuda a ganar fuerza
(Pelland y cols., 2026). Tienen que calzar con la rutina (pierna con pierna, tren superior con tren superior; el abdomen, en
cualquiera) y el músculo tiene que haber descansado.

Solo se proponen ejercicios que ya haces en ese mismo gimnasio: así se sabe que la máquina está, cuánto peso te toca y qué
ejercicio es en Hevy. Van primero los de una articulación, que cansan menos y calzan bien al final de la sesión.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from . import avance, dosis, gym, molestia, musculos, programa, progresion, resfrio
from .analysis import Analysis

LOWER = frozenset({"cuadriceps", "isquios", "gluteos", "pantorrillas"})
UPPER = frozenset({"pecho", "espalda", "hombros", "biceps", "triceps"})
MOST = 2  # ejercicios que se sugieren en una rutina
SHARE = 0.7  # solo los músculos que hacen menos del 70% de su meta semanal
SETS = (2, 3)
PART = 0.4  # una rutina es «de pierna» si al menos el 40% de sus series directas lo son
SET_SECONDS = 45
KEYS = 6  # los que se aceptan en un envío


@dataclass(frozen=True)
class Idea:
    key: str  # el ejercicio (gym.plain)
    advice: progresion.Advice
    why: str  # «Cuádriceps: 6 de 10 series por semana»
    minutes: int  # lo que alarga la sesión


def _regions(plan: progresion.RoutinePlan) -> frozenset[str]:
    """Los músculos que calzan con esa rutina."""
    direct: dict[str, int] = {}
    for x in plan.exercises:
        if not x.skipped and x.group in dosis.MAIN:
            direct[x.group] = direct.get(x.group, 0) + x.sets
    total = sum(direct.values())
    fits = frozenset(g for part in (LOWER, UPPER) if total and sum(direct.get(g, 0) for g in part) >= PART * total for g in part)
    return fits | {"abdomen"} if fits else fits


def ideas(a: Analysis, plan: progresion.RoutinePlan, ctx: progresion.Context, found: musculos.Advice | None) -> list[Idea]:
    """Como mucho dos, de músculos distintos, del que más series necesita al que menos."""
    if ctx.ready and ctx.ready.level == "baja" or resfrio.current(a):
        return []  # hoy conviene hacer menos, no más
    mine = {gym.plain(x.exercise) or x.exercise for x in plan.exercises}
    today = dosis.totals([progresion.item(x) for x in plan.exercises])[0]  # también los que la última vez no hiciste
    waiting = {m.key for m in found.waiting} if found and not found.pause else set()
    no = programa.refused(a, ctx.history.gyms.get(plan.key, ""))  # los que vetaste no se proponen tampoco aquí
    there = [ex for ex in progresion.known(ctx, plan.key) if ex not in no]
    out: list[Idea] = []
    regions, goals, cared = _regions(plan), avance.goals(a), molestia.current(a)
    for group in sorted(regions - waiting - avance.skipped(a) - molestia.groups(a), key=lambda g: (ctx.weekly.get(g, 0.0) / dosis.goal_of(g, goals), g)):
        weekly, goal = ctx.weekly.get(group, 0.0), dosis.goal_of(group, goals)
        room = min(goal - weekly, dosis.share(group, ctx.often, goals) - today.get(group, 0.0))
        if weekly >= SHARE * goal or room < SETS[0]:
            continue
        options = []
        for ex in there:
            if ex in mine or cared and cared.how_is(ex, next(iter(ctx.history.exercises[ex].values()))[-1].sets[0].muscle):
                continue
            x = progresion.extra(ctx, plan.key, ex, SETS[1] if room >= SETS[1] else SETS[0])
            if x and x.group == group and x.kind in ("peso", "reps") and x.action != "retoma":  # uno que dejaste no vuelve solo
                options.append((progresion.compound(x.exercise, x.muscle), -x.sessions, ex, x))
        if options:
            _, _, ex, x = min(options, key=lambda o: o[:3])
            out.append(Idea(ex, x, f"{gym.GROUP_LABELS[group]}: {round(weekly)} de {round(goal)} series por semana",
                            max(round(x.sets * (x.rest + SET_SECONDS) / 60), 1)))
        if len(out) == MOST:
            break
    return out


def chosen(plan: progresion.RoutinePlan, ctx: progresion.Context, a: Analysis, found: musculos.Advice | None,
           keys: Iterable[str]) -> list[progresion.Advice]:
    """Los que marcaste, con su peso y sus series. Se recalculan: la página pudo quedar abierta desde ayer."""
    wanted = list(dict.fromkeys(str(k) for k in keys))[:KEYS]
    if not wanted:
        return []
    mine = {gym.plain(x.exercise) or x.exercise for x in plan.exercises}
    now = {i.key: i.advice for i in ideas(a, plan, ctx, found)}
    picked = [now.get(k) or progresion.extra(ctx, plan.key, k, SETS[1]) for k in wanted if k not in mine]
    return [x for x in picked if x is not None]


def keys(value: object) -> Sequence[str]:
    """Lo que llega de la página: una lista de nombres cortos, o nada."""
    return [k for k in value if isinstance(k, str) and 0 < len(k) <= 120][:KEYS] if isinstance(value, list) else []
