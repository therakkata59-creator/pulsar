# Escrito por Matías Hernán
"""Lo que necesita la página para entrenar sin servidor: tus rutinas serie por serie, lo que hiciste la última vez y todos los ejercicios.

Va una sola vez en la página, como datos (web/entreno.js y web/graficos.js los usan): para llevar el entrenamiento, para buscar un
ejercicio y para la tabla donde marcas cuáles se te pueden recomendar en cada gimnasio."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from . import catalogo, gym, molestia, partes, pesos, programa, progresion, rutinas
from .analysis import Analysis

GEAR = {"barbell": "Barra", "plate": "Discos", "dumbbell": "Mancuernas", "machine": "Máquina", "cable": "Polea", "smith": "Smith", "kettlebell": "Pesa rusa",
        "band": "Banda", "none": "Peso corporal"}
MARKS = {"normal": "n", "warmup": "w", "dropset": "d", "failure": "f"}
HEVY_KIND = {"peso": "weight_reps", "asistido": "bodyweight_assisted_reps", "reps": "bodyweight_reps", "tiempo": "duration", "distancia": "distance_duration"}
RECENT = 40  # los entrenamientos hechos en Pulsar que se muestran


def _key(name: str) -> str:
    return gym.plain(name) or name


def _done(s: gym.GymSet) -> list[Any]:
    """Una serie que hiciste: [tipo, kg, repeticiones, segundos, metros, RPE]."""
    return [MARKS.get(s.set_type, "n"), s.weight_kg, s.reps, s.duration_s, s.distance_m, s.rpe]


def history(a: Analysis) -> tuple[dict[str, dict[str, list[list[Any]]]], dict[str, dict[str, list[float]]], dict[str, dict[str, int]]]:
    """De cada ejercicio, en cada gimnasio: las series de la última vez, tu mejor marca (kilos y 1RM estimado) y cuántas sesiones llevas."""
    labels = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in a.gym))
    last: dict[str, dict[str, list[list[Any]]]] = {}
    best: dict[str, dict[str, list[float]]] = {}
    count: dict[str, dict[str, int]] = {}
    for w in sorted(a.gym, key=lambda w: w.start):
        place = gym.plain(labels.get(" ".join(w.title.split()), ""))
        here: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            here.setdefault(_key(s.exercise), []).append(s)
        for key, sets in here.items():
            last.setdefault(key, {})[place] = [_done(s) for s in sets]
            if any(s.working for s in sets):
                count.setdefault(place, {})[key] = count.get(place, {}).get(key, 0) + 1
            for s in sets:
                if s.working and s.weight_kg and s.reps:
                    top = best.setdefault(key, {}).setdefault(place, [0.0, 0.0])
                    top[0], top[1] = max(top[0], s.weight_kg), max(top[1], round(progresion.estimate(s.weight_kg, s.reps) or 0.0, 1))
    return last, best, count


def rows(a: Analysis, found: Sequence[programa.Option]) -> list[list[Any]]:
    """Todos los ejercicios: [clave, nombre, grupo, equipo, imagen, identificador, tipo, músculo, cuánto cansa, lo que dice un estudio,
    qué parte trabaja, sus partes]."""
    images = gym.pictures(a.gym)
    return [[x.key, x.name, "cardio" if x.muscle == "cardio" else gym.group_of(x.muscle), GEAR.get(x.equipment, "Otro"), gym.safe_image(x.image) or images.get(x.key, ""),
             x.template, HEVY_KIND.get(x.kind, "weight_reps"), x.muscle, x.fatigue if x.kind != "distancia" and x.muscle != "cardio" else 0,
             catalogo.proven(x.name, x.muscle), partes.label(x.name, x.muscle), list(partes.of(x.name, x.muscle))] for x in found]


def _exercise(x: progresion.Advice, template: str, image: str, warm: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    top = x.weight or 0.0
    near = [w for w in getattr(x.step, "rungs", ()) if top * 0.35 <= w <= top * 1.4 + 3 * x.step]  # los que podrías llegar a poner
    grid = list(getattr(x.step, "weights", ())) or near or float(x.step)  # el salto o los pesos que hay
    sets: list[list[Any]] = [["w", s["weight_kg"], s["reps"], s["reps"], s["duration_seconds"]] for s in warm]
    sets += [[MARKS.get(s.kind, "n"), s.weight, *(s.reps or (None, None)), s.seconds] for s in x.series]
    return {"k": _key(x.exercise), "n": x.exercise, "t": template, "kind": HEVY_KIND.get(x.kind, "weight_reps"), "m": x.muscle, "im": image, "r": x.rest or (60 if x.kind == "tiempo" else 0),
            "why": x.why, "rpe": x.effort, "s": sets, "st": grid if x.kind == "peso" and x.weight else None, "ld": x.sides}


def suggested(a: Analysis, x: programa.Suggested, pictures: Mapping[str, str]) -> dict[str, Any]:
    ids = rutinas.templates(a.gym)
    found = []
    for e in x.plan.exercises:
        if e.action == "pausa":
            continue
        key = _key(e.exercise)
        warm = [rutinas._set("warmup", w, (r, r)) for w, r in programa.warmup_sets(e, x.warmups.get(key, 0))]
        found.append(_exercise(e, x.templates.get(key) or ids.get(key, ""), x.pictures.get(key) or pictures.get(key, ""), warm))
    return {"t": x.plan.title, "n": x.name, "g": x.place, "i": x.index, "ex": found}


def own(a: Analysis, p: progresion.RoutinePlan, place: str, pictures: Mapping[str, str]) -> dict[str, Any]:
    """Una rutina tuya: lo que recomienda Pulsar hoy y, donde estaba, lo que Pulsar no ajusta (el cardio), como la última vez."""
    done = [w for w in a.gym if progresion.routine_key(w.title) == p.key]
    sets: dict[str, list[gym.GymSet]] = {}
    for s in max(done, key=lambda w: w.start).sets if done else ():
        sets.setdefault(_key(s.exercise), []).append(s)
    advice = {_key(x.exercise): x for x in p.exercises if not x.skipped}
    names = {s.template_id: s for w in a.gym for s in w.sets if s.template_id}
    ids = {k: t for k, (_, t, _) in gym.ADDED.items()} | {_key(s.exercise): t for t, s in names.items()}
    found = []
    order = rutinas._ordered(list(sets), p, [], False)
    warm = rutinas.warmups([advice[k] for k in order if k in advice], a.gym, p.key)
    for key in order:
        if (x := advice.get(key)) and x.action == "pausa":  # por una molestia: hoy no va
            continue
        if x:
            found.append(_exercise(x, ids.get(key, ""), pictures.get(key, ""), warm.get(key, [])))
        elif key in sets:
            s = sets[key][0]
            kind = s.kind or HEVY_KIND.get(progresion._kind(sets[key], s.exercise) or "distancia", "weight_reps")
            found.append({"k": key, "n": s.exercise, "t": ids.get(key, ""), "kind": kind, "m": s.muscle, "im": pictures.get(key, ""), "r": 0, "why": "", "rpe": "",
                          "s": [[MARKS.get(y.set_type, "n"), y.weight_kg, y.reps, y.reps, y.duration_s, y.distance_m] for y in sets[key]]})
    return {"t": p.title, "n": gym.without_place(p.title, place), "g": gym.plain(place), "i": None, "ex": found}


def data(a: Analysis, every: Sequence[programa.Program], found: Sequence[programa.Suggested], routines: Sequence[progresion.RoutinePlan],
         where: Mapping[str, str], now: programa.Now | None = None) -> dict[str, Any]:
    """Todo junto. ``x``: los ejercicios; ``g``: tus gimnasios, con lo vetado y el equipo; ``r``: tus rutinas; ``u``: la última vez."""
    last, best, count = history(a)
    options = programa.every_exercise(a.exercise_list, a.gym)
    pictures = gym.pictures(a.gym)
    mine = {p.place: p for p in every or programa.saved(a)}
    places = {**{gym.plain(x): x for x in programa.places_of(a.gym)}, **{k: p.settings.place for k, p in mine.items()}} or {"": ""}
    gyms = {}
    for key, label in places.items():
        no = programa.refused(a, key)
        gear = mine[key].settings.equipment if key in mine else tuple(programa.EQUIPMENT)
        gyms[key] = {"l": label, "s": count.get(key, {}), "v": sorted(x.key for x in options if {x.key, x.template} & no),
                     "e": ["Peso corporal", "Otro", *(GEAR[k] for g in gear for k in programa.EQUIPMENT[g][1])]}
    plan = every[0] if every else None
    return {
        "x": rows(a, options), "g": gyms, "m": {**gym.GROUP_LABELS, "cardio": "Cardio"}, "pt": {k: [list(x) for x in v] for k, v in partes.PARTS.items()},
        "r": {**{p.key: own(a, p, where.get(p.key, ""), pictures) for p in routines}, **{x.plan.key: suggested(a, x, pictures) for x in found}},
        "u": last, "b": best, "w": {"d": dict(a.loads.dumbbells), "c": dict(a.loads.pulleys), "e": {k: dict(v) for k, v in a.loads.exercises.items()},
                                    "p": {x.key: 2 if pesos.ONE_ARM.search(x.key) else 1 for x in options if pesos.family(x.key, x.equipment) == "poleas"},
                                    "k": pesos.known(a.gym, a.loads, a.same_gear, a.today.date), "a": pesos.asked(a.gym, a.loads)}, "p": {"rev": plan.rev, "orden": list(plan.order), "n": list(plan.names), "sigue": now.index if now else plan.order[0]} if plan else None,
        "ac": molestia.data(a, [*((x.plan.key, x.plan.title, x.plan.exercises, {**pictures, **x.pictures}) for x in found),
                                *((p.key, p.title, [e for e in p.exercises if not e.skipped], pictures) for p in routines)]),
        "h": [[x.workout_id, x.title, x.start.isoformat(), x.sets, int(x.sent), int(x.ready)] for x in a.own_workouts[:RECENT]],
        "hp": sum(1 for x in a.own_workouts if not x.sent and x.ready)}
