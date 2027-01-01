# Escrito por Matías Hernán
"""«Foco de fuerza»: subir la fuerza en un ejercicio que eliges, sin dejar el resto de tu rutina.

Eliges uno grande (un press, un remo, una sentadilla, un peso muerto…), cuántos días por semana y cuántas semanas. Pulsar lo pone primero esos días:

* Día pesado: una serie de 5, 4 o 3 repeticiones a la que le sobran 2, y dos más livianas (Androulakis-Korakakis y cols., 2021). Cerca del 80% o más.
* Día medio: tres series de 6, más livianas. Repartir en dos días sube más que uno (Pelland y cols., 2026).
* A mitad de camino, una semana suave: menos series y menos peso, sin parar (parar una semana entera no ayudó: Coleman y cols., 2024).
* La semana de antes de la prueba, menos series; y la prueba, con 3 días o más sin hacer el ejercicio (Travis y cols., 2020).

El peso sale de lo que te costó la serie pesada de la última vez, no de un porcentaje fijo: 4% por cada repetición que faltó o por cada punto de RPE fuera
de lo pedido (Helms y cols., 2018). Si te sobraron 2, sube un salto. Los kilos de cada gimnasio van aparte.

El avance se dice con series que hiciste de verdad y con el cambio en %. Repetir una prueba de fuerza ya varía cerca de un 4% (Grgic y cols., 2020): menos
que eso puede ser solo un buen día.

Lo que viene se dibuja a un ritmo posible: cerca de 1% por semana, lo que sube el press de banca de gente entrenada en 8 semanas (Johnsen y van den Tillaar,
2021; Helms y cols., 2018), y la mitad si ya terminaste un foco de ese ejercicio. A la larga se sube mucho más lento: 1.896 personas que compiten levantando
pesos mejoraron entre 9 y 14% desde su primera competencia hasta la mejor, compitiendo 1,7 años en promedio (Latella y cols., 2022).

Una semana en la que no hiciste el ejercicio no cuenta: el plan te espera. Y si cuidas una zona que ese ejercicio carga (molestia.py), queda en pausa y tu
rutina vuelve a ser la de siempre. Dónde va cada día y qué ejercicio sale mientras tanto lo decide programa.py; cómo se ve, fuerza_vista.py.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING, Any

from . import db, gym, molestia, pesos, progresion
from .analysis import FOCUS_KEY, exercise_rows, same_answers, saved_json, saved_program
from .memoria import once

if TYPE_CHECKING:
    from .analysis import Analysis

BAD = "No se entendió. Recarga la página."
DAYS, WEEKS = (1, 2, 3), (6, 8, 12)
HEAVY, MEDIUM = "pesado", "medio"
LIGHT, NEAR, TEST, WAIT = "suave", "antes", "prueba", "espera"  # la semana suave, la de antes de la prueba, la prueba y los días previos sin hacerlo
REPS = {6: (5, 5, 5, 4, 3, 3), 8: (5, 5, 5, 5, 4, 4, 3, 3), 12: (5, 5, 5, 5, 4, 4, 4, 4, 3, 3, 3, 3)}  # las de la serie pesada, semana a semana
LIGHT_WEEKS = {6: (3,), 8: (4,), 12: (4, 8)}
SETS = 3
LEFT, MEDIUM_LEFT, TEST_LEFT = 2.0, 4.0, 1.0  # repeticiones que deben sobrar
MEDIUM_REPS = 6
BACK = 0.9  # las dos series livianas, contra la pesada
PER_POINT = 0.04  # lo que cambia el peso por cada repetición que faltó o punto de RPE fuera de lo pedido (Helms y cols., 2018)
EASY_LEFT = 3.0  # si sobran más, sube más de un salto
BIG_STEP = 0.06  # con un salto mayor a esto, se espera a que sobren 3, o más si ni así alcanza para las repeticiones de hoy
TIGHT = 0.5  # lo mínimo que debe sobrar al dar un salto grande
FROM_LONG = 0.95  # con series largas, la fuerza se calcula de más: se parte un poco más abajo
LONG = 8
TRAINED = 4.0  # series por semana de ese músculo, con las ½: con esto, llevar tiempo sin el ejercicio no es haber perdido la fuerza (progresion.KEPT_SETS cuenta solo las directas)
FREE_DAYS = 3  # sin el ejercicio, antes de la prueba
NOISE = 4.0  # % que puede ser solo un buen día
RISE, SLOW = 0.01, 0.005  # lo que se espera subir por semana; más lento si ya hiciste un foco de ese ejercicio o desde la semana 9
FAST_WEEKS = 8
AGAIN_DAYS = 365  # hasta cuándo cuenta el foco anterior
KEEP = 12  # los terminados que se recuerdan
REST = {"corto": 180, "largo": 300}  # segundos; si no lo pediste distinto, 240
FREE_WEIGHT = ("barbell", "dumbbell")

# Los que sirven: mueven varias articulaciones con un peso estable. En los de una sola, más días no dio más fuerza de forma clara (Grgic y cols., 2018, frecuencia).
_BIG = re.compile(r"\b(deadlift|peso muerto)\b")
_NOT = re.compile(r"\b(single|una pierna|a una mano|un brazo|one arm|one leg|lunges?|zancadas?|estocadas?|split|bulgar\w*|step up|sissy|squeeze|hex press|plate press|push press|renegade|gorilla|goblet|"
                  r"kneeling|curtsy|high pull|thruster|jump|salto|landmine|meadows|partial|pause|standing hip)\b")


def _same(s: gym.GymSet, key: str, template: str) -> bool:
    return bool(template and s.template_id == template) or (gym.plain(s.exercise) or s.exercise) == key


@dataclass(frozen=True)
class Focus:
    key: str  # el ejercicio, sin tildes ni mayúsculas
    name: str
    muscle: str
    also: tuple[str, ...]
    equipment: str
    template: str
    image: str
    days: int
    weeks: int
    start: date
    since: str  # cuándo partió tu último entrenamiento de antes: los que vienen después ya cuentan
    where: Mapping[str, str]  # rutina -> pesado | medio

    @property
    def light_weeks(self) -> tuple[int, ...]:
        return LIGHT_WEEKS[self.weeks]

    def reps(self, week: int) -> int:
        return REPS[self.weeks][min(max(week, 1), self.weeks) - 1]

    def stage(self, week: int) -> str:
        return TEST if week >= self.weeks else LIGHT if week in self.light_weeks else NEAR if week == self.weeks - 1 else ""

    def of(self, s: gym.GymSet) -> bool:
        """¿Es una serie de este ejercicio? Hevy puede traducir el nombre: el identificador es el mismo."""
        return _same(s, self.key, self.template)


@dataclass(frozen=True)
class Done:
    """Una sesión del ejercicio desde que elegiste el foco, por su serie más pesada."""

    day: date
    home: str  # el gimnasio, o «*» si dijiste que es igual en varios
    label: str  # cómo se dice: «Centro y Norte»
    routine: str
    kind: str  # pesado | medio
    week: int
    stage: str
    goal: int  # las repeticiones que tocaban
    weight: float
    reps: int
    left: float  # las que te sobraron
    logged: bool = True  # ¿lo anotaste? Sin RPE, se supone que salió como tocaba

    @property
    def e1rm(self) -> float:
        return progresion.estimate(self.weight, self.reps, self.left) or self.weight

    @property
    def said(self) -> str:
        return f"{gym.kg(self.weight)} kg × {self.reps}"

    @property
    def tells(self) -> bool:
        """¿Dice cómo va tu fuerza? Una serie medio liviana a propósito, no."""
        return self.kind == HEAVY and self.stage != LIGHT or self.stage == TEST


@dataclass(frozen=True)
class Now:
    """En qué va el foco."""

    focus: Focus
    done: tuple[Done, ...]
    week: int
    stage: str
    ended: date | None = None  # cuándo hiciste la prueba
    hold: str = ""  # la zona que cuidas y que este ejercicio carga: «la rodilla izquierda»
    again: bool = False  # ya terminaste otro foco de este mismo ejercicio hace menos de un año: se sube más lento


@dataclass(frozen=True)
class Gain:
    """Lo que cambió tu fuerza en un gimnasio, entre la primera serie pesada y la última."""

    label: str
    first: Done
    last: Done
    change: float  # %


# ------------------------------------------------------------------ qué ejercicios y cómo se guarda


def fits(name: str, muscle: str, equipment: str, kind: str) -> bool:
    """¿Sirve para un foco de fuerza?"""
    key = gym.plain(name)
    return kind == "peso" and equipment not in ("band", "kettlebell", "plate") and not _NOT.search(key) and (progresion.compound(name, muscle) or bool(_BIG.search(key)))


def read(value: Any) -> Focus | None:
    """Lo guardado. None si no hay o se dañó."""
    try:
        days, weeks = int(value["dias"]), int(value["semanas"])
        if days not in DAYS or weeks not in WEEKS:
            return None
        return Focus(str(value["k"]), str(value["n"]), str(value["m"]), tuple(str(x) for x in value["s"]), str(value["e"]), str(value["id"]), str(value["i"]), days, weeks,
                     date.fromisoformat(value["inicio"]), str(value["desde"]), {str(k): str(v) for k, v in value["rutinas"].items() if v in (HEAVY, MEDIUM)})
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def past(value: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Los que ya terminaste o dejaste, del más antiguo al más nuevo: lo que elegiste, más cómo te fue."""
    found = value.get("hechos")
    return [x for x in found if isinstance(x, dict) and read(x) and _is_day(x.get("fin")) and _told(x)] if isinstance(found, list) else []


def _is_day(value: Any) -> bool:
    try:
        return isinstance(value, str) and bool(date.fromisoformat(value))
    except ValueError:
        return False


def _told(x: Mapping[str, Any]) -> bool:
    """¿Se entiende cómo le fue? Sin nada anotado también: quizá lo dejaste antes de empezar."""
    if "cambio" not in x:
        return True
    pairs = [x.get("antes"), x.get("despues")]
    return isinstance(x["cambio"], int | float) and all(isinstance(p, list) and len(p) == 2 and all(isinstance(n, int | float) for n in p) for p in pairs)


def save(conn: sqlite3.Connection, value: Any, today: date) -> str:
    """``empezar``: {"ejercicio", "dias", "semanas"}. ``cerrar``: dejarlo o, si ya hiciste la prueba, volver a tu rutina normal."""
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    now = saved_json(conn, FOCUS_KEY)
    going, kept = read(now.get("actual")), past(now)
    if going is None and value.get("cerrar") is True:
        raise ValueError("Ese foco ya está cerrado. Recarga la página.")
    if going is not None:
        x = follow(going, _workouts(conn), same_answers(conn), today)
        if value.get("cerrar") is not True and x.ended is None:
            raise ValueError("Ya tienes un foco de fuerza. Déjalo antes de empezar otro: de a uno se sube más.")
        kept = [*kept, {**now["actual"], **_summary(x)}][-KEEP:]
    if value.get("cerrar") is True:
        _store(conn, {"hechos": kept})  # la rutina guardada nunca cambió: vuelve sola
        return "Listo: vuelves a tu rutina normal."
    made, first = _begin(conn, value.get("empezar"), today)
    _store(conn, {"actual": made, "hechos": kept})
    return f"Listo: foco en {made['n']} por {made['semanas']} semanas." + (f" El primer día pesado es {first}." if first else "")


def _store(conn: sqlite3.Connection, value: Mapping[str, Any]) -> None:
    with conn:
        db.set_meta(conn, FOCUS_KEY, json.dumps(value, ensure_ascii=False))


def _workouts(conn: sqlite3.Connection) -> list[gym.GymWorkout]:
    return molestia.mark(pesos.normal(gym.load_workouts(conn), pesos.read(conn)), molestia.saved(conn))


def _begin(conn: sqlite3.Connection, value: Any, today: date) -> tuple[dict[str, Any], str]:
    """(lo que se guarda, cómo se llama la rutina del primer día pesado)."""
    from . import programa  # programa usa este módulo: arriba se importarían en círculo
    if not isinstance(value, Mapping) or value.get("dias") not in DAYS or value.get("semanas") not in WEEKS or isinstance(value.get("dias"), bool):
        raise ValueError(BAD)
    workouts = _workouts(conn)
    lift = next((x for x in programa.every_exercise(exercise_rows(conn), workouts) if x.key == value.get("ejercicio")), None)
    if lift is None or not fits(lift.name, lift.muscle, lift.equipment, lift.kind):
        raise ValueError("Con ese ejercicio no se puede: elige uno grande y con peso.")
    raw = saved_program(conn) or {}
    if raw.get("modo") == "pulsar":
        where, first = programa.focus_routines(raw, workouts, lift, value["dias"], today)
    else:
        where, first = own_routines(progresion.plans(workouts, today), lift.key, value["dias"])
    if not where:
        raise ValueError("Ese ejercicio no calza con ninguna de tus rutinas.")
    made = {k: v for k, v in programa._as_json(lift).items() if k in ("k", "n", "m", "s", "e", "id", "i")}
    sessions = [x for per in progresion.history(workouts).exercises.get(lift.key, {}).values() for x in per]
    low, high, _ = progresion.rep_range(sorted(sessions, key=lambda x: x.order), "peso")  # para volver a tus repeticiones de siempre al terminar
    return {**made, "dias": value["dias"], "semanas": value["semanas"], "inicio": today.isoformat(), "desde": max((w.start.isoformat() for w in workouts), default=""), "rutinas": where,
            "rango": [low, high]}, first


def _with(plans: Sequence[progresion.RoutinePlan], key: str) -> dict[str, list[progresion.RoutinePlan]]:
    """Gimnasio -> tus rutinas de ahí que ya tienen el ejercicio."""
    homes = gym.places(p.title for p in plans)
    found: dict[str, list[progresion.RoutinePlan]] = {}
    for p in sorted(plans, key=lambda p: p.key):
        if any((gym.plain(x.exercise) or x.exercise) == key and x.kind == "peso" and not x.skipped for x in p.exercises):
            found.setdefault(homes.get(p.title, ""), []).append(p)
    return found


def own_days(plans: Sequence[progresion.RoutinePlan], key: str) -> int:
    """Cuántos días por semana puede ir, con tus rutinas: las de un mismo gimnasio que lo tienen, hasta 3."""
    return min(max((len(there) for there in _with(plans, key).values()), default=0), max(DAYS))


def own_routines(plans: Sequence[progresion.RoutinePlan], key: str, days: int) -> tuple[dict[str, str], str]:
    """Si las rutinas las armas tú: en cuáles va el foco, en cada gimnasio. Solo donde ya haces ese ejercicio."""
    found = _with(plans, key)
    where = {p.key: HEAVY if i == 0 else MEDIUM for there in found.values() for i, p in enumerate(there[:days])}
    first = next((p.title for there in found.values() for p in there[:1]), "")
    return where, first


# ------------------------------------------------------------------ en qué va


def _left(s: gym.GymSet, goal: int, planned: float = LEFT, before: Done | None = None) -> float:
    """Las que te sobraron. Sin RPE, se supone que lo hiciste como tocaba si llegaste a las repeticiones. ``before``: tu serie pesada anterior ahí. Si el peso
    es el mismo y las repeticiones son menos, te sobraron más: sin esto, con saltos grandes de peso, el plan se quedaría pegado y parecería que perdiste fuerza."""
    if s.set_type == "failure":
        return 0.0
    if s.rpe is not None:
        return max(10.0 - s.rpe, 0.0)
    if (s.reps or 0) < goal:
        return 0.0
    same = progresion.reps_at(before.e1rm, s.weight_kg or 0, 0) - (s.reps or 0) if before else 0.0
    return max(planned, min(round(same, 1), EASY_LEFT))


def _guess(sets: Sequence[gym.GymSet], top: gym.GymSet) -> str:
    """Pesado o medio, si la rutina cambió de nombre."""
    return HEAVY if (top.reps or 0) < MEDIUM_REPS or any((s.weight_kg or 0) < (top.weight_kg or 0) * 0.95 for s in sets) else MEDIUM


def follow(f: Focus, workouts: Sequence[gym.GymWorkout], same: progresion.Same, today: date, hold: str = "") -> Now:
    """Lo que has hecho desde que partiste y en qué semana vas. Una semana sin el ejercicio no cuenta."""
    known = gym.places(dict.fromkeys(" ".join(w.title.split()) for w in workouts))
    shared = set((same.get(f.key) or {}).get("same", ()))
    names = sorted({x for x in known.values() if gym.plain(x) in shared})
    found = []
    for w in sorted(workouts, key=lambda w: w.start):
        day = date.fromisoformat(w.date)
        if w.start.isoformat() <= f.since or day < f.start:
            continue
        sets = [s for s in w.sets if s.working and f.of(s)]
        if (work := progresion.straight(sets)) and not any(s.cared for s in sets):
            found.append((day, w, work))
    blocks = sorted({(day - f.start).days // 7 for day, _, _ in found})

    def week(day: date) -> int:
        return min(1 + sum(b < (day - f.start).days // 7 for b in blocks), f.weeks)

    done: list[Done] = []
    ended = None
    for day, w, work in found:
        title = " ".join(w.title.split())
        place, routine, n = known.get(title, ""), progresion.routine_key(title), week(day)
        top = max(work, key=lambda s: (s.weight_kg or 0, s.reps or 0))
        kind, stage = f.where.get(routine) or _guess(work, top), f.stage(n)
        if stage == TEST and done and (day - done[-1].day).days < FREE_DAYS:
            stage = NEAR  # todavía no llegabas descansado: esa no fue la prueba
        goal = f.reps(n) if kind == HEAVY or stage == TEST else MEDIUM_REPS
        alike = gym.plain(place) in shared
        home = "*" if alike else gym.plain(place) or routine
        before = next((d for d in reversed(done) if d.home == home and d.tells), None) if kind == HEAVY or stage == TEST else None
        done.append(Done(day, home, " y ".join(names) if alike else place, routine, kind, n, stage, goal, float(top.weight_kg or 0), int(top.reps or 0),
                         _left(top, goal, TEST_LEFT if stage == TEST else LEFT, before), top.rpe is not None or top.set_type == "failure"))
        if stage == TEST:
            ended = day
            break
    n = week(today)
    stage = f.stage(n)
    if stage == TEST and ended is None and done and (today - done[-1].day).days < FREE_DAYS:
        stage = WAIT
    return Now(f, tuple(done), n, stage, ended, hold)


@once()
def now(a: Analysis) -> Now | None:
    """El foco de ahora, también si ya hiciste la prueba y falta decir qué sigue. None si no tienes."""
    f = read(a.focus.get("actual")) if a.focus.get("actual") else None
    if f is None:
        return None
    x = molestia.current(a)
    hold = x.name if x and x.busy(a.today.date) and x.how_is(f.name, f.muscle) in (molestia.CARE, molestia.OFF) else ""
    again = any(p["k"] == f.key and p.get("listo") is True and (f.start - date.fromisoformat(p["fin"])).days <= AGAIN_DAYS for p in past(a.focus))
    return replace(follow(f, a.gym, a.same_gear, a.today.date, hold), again=again)


def going(a: Analysis) -> Now | None:
    """Lo mismo, pero solo si hoy cambia tu rutina: ni terminado ni en pausa."""
    x = now(a)
    return x if x is not None and x.ended is None and not x.hold else None


def gains(x: Now) -> list[Gain]:
    """Cuánto cambió tu fuerza en cada gimnasio, del que más usaste al que menos. Donde hiciste la prueba va primero."""
    homes: dict[str, list[Done]] = {}
    for d in x.done:
        if d.tells:
            homes.setdefault(d.home, []).append(d)
    found = [Gain(v[-1].label, v[0], v[-1], (v[-1].e1rm / v[0].e1rm - 1) * 100) for v in sorted(homes.values(), key=lambda v: (v[-1].stage != TEST, -len(v)))]
    return found


def _summary(x: Now) -> dict[str, Any]:
    """Cómo te fue en un foco terminado o que dejaste."""
    best = next(iter(gains(x)), None)
    out: dict[str, Any] = {"fin": (x.ended or (x.done[-1].day if x.done else x.focus.start)).isoformat(), "listo": x.ended is not None, "llegaste": x.week}
    if best and best.first is not best.last:
        out |= {"antes": [best.first.weight, best.first.reps], "despues": [best.last.weight, best.last.reps], "cambio": round(best.change, 1)}
    return out


@once()
def every(a: Analysis) -> list[Now]:
    """Todos tus focos, el de ahora al final."""
    found = []
    for x in past(a.focus):
        end = date.fromisoformat(x["fin"])
        found.append(follow(read(x), [w for w in a.gym if w.date <= x["fin"]], a.same_gear, end))
    return [*found, *([x] if (x := now(a)) else [])]


@once()
def spans(a: Analysis) -> tuple[tuple[Focus, str, str], ...]:
    """Cada foco con su primer y su último día: en ese tiempo, su ejercicio llevó su propio esfuerzo, casi siempre fácil a propósito."""
    return tuple((x.focus, x.done[0].day.isoformat(), x.done[-1].day.isoformat()) for x in every(a) if x.done)


@once()
def without_light(a: Analysis) -> tuple[gym.GymWorkout, ...]:
    """Tus entrenamientos, con las semanas suaves de un foco señaladas: ahí levantaste menos a propósito (progresion.history las salta)."""
    marks: dict[str, list[Focus]] = {}
    for x in every(a):
        for d in x.done:
            if d.stage == LIGHT:
                marks.setdefault(d.day.isoformat(), []).append(x.focus)
    if not marks:
        return tuple(a.gym)
    return tuple(replace(w, sets=tuple(replace(s, cared=True) if s.working and any(f.of(s) for f in marks[w.date]) else s for s in w.sets)) if w.date in marks else w for w in a.gym)


def usual(a: Analysis) -> dict[str, tuple[int, int]]:
    """Ejercicio -> tus repeticiones de siempre, las de antes del foco: al terminar se vuelve a ellas, hasta que tengas varias sesiones nuevas."""
    found = {}
    for x in (*past(a.focus), a.focus.get("actual")):
        if (f := read(x)) is None or not isinstance(x.get("rango"), list) or [type(n) for n in x["rango"]] != [int, int]:
            continue
        later = {w.date for w in a.gym if x.get("fin") and w.date > x["fin"] and any(s.working and f.of(s) for s in w.sets)}
        if len(later) < 6:
            found[f.key] = (x["rango"][0], x["rango"][1])
    return found


# ------------------------------------------------------------------ el peso que toca


def needed(last: Done, reps: int, step: float) -> int:
    """Cuántas deben sobrarte con el peso de la última vez para poder pasar al que sigue."""
    nxt = progresion.above(last.weight, step)
    return max(int(EASY_LEFT), math.ceil(30 * ((1 + (reps + TIGHT) / 30) * nxt / last.weight - 1) - last.reps - 1e-6))


def climb(last: Done, reps: int, left: float, step: float) -> tuple[float, str]:
    """(el peso de tu próxima serie pesada, «sube» | «igual» | «baja» | «salto»), según cómo te fue en la última. «salto»: el que sigue es mucho más pesado."""
    w, missed, spare = last.weight, max(last.goal - last.reps, 0), last.left + max(last.reps - last.goal, 0)
    even = w * (1 + (last.goal + LEFT) / 30) / (1 + (reps + left) / 30)  # el mismo esfuerzo, con las repeticiones de hoy
    if missed or spare < 1:
        cut = PER_POINT * (missed + max(1 - last.left, 0))
        found = progresion.snap(even * (1 - cut), w, step, "down")
        if missed and found >= w and reps == last.goal:
            found = progresion.under(w, step)
        found = max(found, progresion.snap(w * (1 - progresion.MAX_DROP), w, step, "up"))
        return found, "baja" if found < w else "igual"
    if spare < LEFT:
        found = progresion.snap(even, w, step)
        return found, "sube" if found > w else "igual"
    more, nxt = even * (1 + PER_POINT * max(spare - EASY_LEFT, 0)), progresion.above(w, step)
    found = max(progresion.snap(more, w, step), nxt)
    short = progresion.reps_at(last.e1rm, nxt, 0) < reps + TIGHT  # con ese peso no alcanzas a hacer las de hoy
    if nxt > w * (1 + BIG_STEP) and (short or found == nxt and more < (w + nxt) / 2 and spare < EASY_LEFT):
        return w, "salto"
    found = min(found, max(progresion.snap(w * (1 + progresion.MAX_RISE), w, step, "down"), nxt))
    return found, "sube" if found > w else "igual"


def _start(last: progresion.Session, usual: float, today: date, trained: float) -> float:
    """Tu fuerza de partida, según tu última sesión con otras repeticiones. Prudente: la primera serie dirá el resto."""
    best = max(progresion.straight(last.sets), key=lambda s: progresion.estimate(s.weight_kg or 0, s.reps or 0, progresion.rir(s, usual)) or 0)
    value = progresion.estimate(best.weight_kg or 0, best.reps or 0, progresion.rir(best, usual)) or float(best.weight_kg or 0)
    away = (today - last.day).days
    part = FROM_LONG if (best.reps or 0) > LONG else 1.0
    if away >= progresion.BREAK_DAYS and trained < TRAINED:
        part *= 0.95 if away < 42 else 0.90 if away < 90 else 0.85
    return value * part


def _thing(equipment: str) -> str:
    """Cómo se mueve: rápido al subir (González-Badillo y cols., 2014), con control al bajar."""
    return ("Sube la barra lo más rápido que puedas. Bájala con control." if equipment in ("barbell", "smith") else "Sube el peso lo más rápido que puedas. Bájalo con control.")


def _split(n: int, kg: float, reps: int) -> str:
    return f"{gym.kg(kg)} kg · {n} × {reps}"


def _plan(series: Sequence[progresion.SetPlan]) -> str:
    """«72,5 kg · 1 × 5 + 65 kg · 2 × 5»."""
    return " + ".join(_split(n, kg, reps) for n, kg, reps in groups(series))


def groups(series: Sequence[progresion.SetPlan]) -> list[tuple[int, float, int]]:
    """Las series iguales juntas: (cuántas, kilos, repeticiones)."""
    out: list[tuple[int, float, int]] = []
    for s in series:
        this = (float(s.weight or 0), (s.reps or (0, 0))[0])
        if out and out[-1][1:] == this:
            out[-1] = (out[-1][0] + 1, *this)
        else:
            out.append((1, *this))
    return out


SAYS = {HEAVY: "Fuerza · día pesado", MEDIUM: "Fuerza · día liviano", LIGHT: "Fuerza · semana suave", TEST: "Fuerza · la prueba", WAIT: "Hoy no va: la próxima es la prueba"}
WHY = {
    "sube": "La última vez hiciste {last}{left}: toca subir.", "igual": "La última vez hiciste {last} y te sobró poco: repite.",
    "baja": "La última vez hiciste {last} y fue demasiado: bajas un poco y vuelves a subir.",
    "salto": "El peso que sigue es bastante más: sube cuando te sobren {need}.", "lejos": "El peso que sigue es mucho más: por ahora quédate en este.",
}
FAR = 5  # si harían falta más de estas, no se dice cuántas


def advise(x: Now, e: progresion.Advice, kind: str, home: str, last: progresion.Session, *, equipment: str, usual: float, today: date, trained: float = 0.0, tired: str = "",
           deload: bool = False, rest: str = "", elsewhere: bool = False) -> progresion.Advice:
    """Lo que toca hoy en el ejercicio del foco. ``e``: lo que tocaría sin foco: de ahí salen tus saltos de peso y tu historial. ``home``: el gimnasio (Done.home).
    ``last``: tu última sesión de ese ejercicio. ``trained``: series por semana de ese músculo. ``tired``: por qué hoy conviene menos («dormiste 5 h»); vacío si amaneciste bien. ``elsewhere``: todavía no lo haces en este gimnasio."""
    f, stage, step = x.focus, LIGHT if deload and x.stage not in (TEST, WAIT) else x.stage, e.step
    used = (e.weight or 0) / e.scale if e.scale else e.weight or 0  # lo que pesó la última vez
    calm = replace(e, force=kind, action="fuerza", status=None, stuck=False, free=False, skipped=False, learned=False, sides=e.sides, rest=REST.get(rest, 240), notes=(_thing(equipment),))
    if stage == WAIT:
        return replace(calm, action="pausa", force=WAIT, plan="Hoy no va", weight=None, sets=0, series=(), rest=0, scale=1.0, effort="Hoy no lo hagas", notes=(),
                       why=f"La próxima vez es la prueba: llega con {FREE_DAYS} días sin hacerlo.")
    here = [d for d in x.done if d.home == home]
    heavy = next((d for d in reversed(here) if d.tells), None)
    reps, left = f.reps(x.week), TEST_LEFT if stage == TEST else LEFT
    away = (today - last.day).days
    if heavy is None or away >= progresion.BREAK_DAYS:
        power = _start(last, usual, today, trained if heavy is None else 0.0)
        top, way = progresion.snap(progresion.weight_for(power, reps, left), used or last.sets[0].weight_kg or 0, step), ""
        why = f"Llevas {away // 7} semanas sin hacerlo: parte con {gym.kg(top)} kg." if heavy else f"Parte con {gym.kg(top)} kg, según tus últimas series. Si te sobran más de 2, la próxima subes más."
    else:
        power = heavy.e1rm
        top, way = climb(heavy, reps, left, step)
        need = needed(heavy, reps, step) if way == "salto" else 0
        why = WHY["lejos" if need > FAR else way].format(need=need, last=heavy.said, left=f" y te {'sobró' if heavy.left <= 1 else 'sobraron'} {heavy.left:g}".replace(".", ",") if heavy.logged and heavy.left else "")
    notes = list(calm.notes)
    if elsewhere:
        notes.append("Sale de lo último que hiciste en otro gimnasio: si aquí se siente pesada, baja.")
    base = heavy.weight if heavy and way else top
    n = SETS - 1 if stage == NEAR or tired else SETS
    if stage == TEST:
        series, effort = (progresion.SetPlan("normal", top, (reps, reps)),), "RPE 9, que te sobre 1"
        why = f"La prueba: {reps} repeticiones con {gym.kg(top)} kg. Si la barra se frena, para ahí." if equipment in ("barbell", "smith") else f"La prueba: {reps} repeticiones con {gym.kg(top)} kg."
        kind = TEST
        if tired:
            notes.insert(0, f"Hoy {tired}: si puedes, déjala para otro día.")
    elif stage == LIGHT:
        light = progresion.snap(base * BACK, base, step, "down")
        series, effort = (progresion.SetPlan("normal", light, (reps if kind == HEAVY else MEDIUM_REPS,) * 2),) * (SETS - 1), "RPE 5–6, fácil a propósito"
        why, kind = "Semana suave: menos series y menos peso, para seguir subiendo después.", LIGHT
    elif kind == HEAVY:
        if tired and heavy and top > heavy.weight:
            top, why = heavy.weight, f"Hoy {tired}: repite el peso y haz una serie menos."
        elif tired and stage != NEAR:
            notes.insert(0, f"Hoy {tired}: una serie menos.")
        back = progresion.snap(top * BACK, top, step)
        series = (progresion.SetPlan("normal", top, (reps, reps)), *(progresion.SetPlan("normal", back, (reps, reps)),) * (n - 1))
        effort = "RPE 8 la primera, las otras RPE 6 o menos"
        if stage == NEAR:
            why = f"{why} Una serie menos: así llegas con fuerzas a la prueba."
    else:
        tried = next((d for d in reversed(here) if d.kind == MEDIUM and d.stage == ""), None)
        if tried and tried.left < LEFT and (heavy is None or tried.day >= heavy.day):  # la última vez no fue tan liviana
            power = min(power, tried.e1rm)
        weight = progresion.snap(progresion.weight_for(power, MEDIUM_REPS, MEDIUM_LEFT), top, step)
        series, effort = (progresion.SetPlan("normal", weight, (MEDIUM_REPS, MEDIUM_REPS)),) * n, "RPE 6, te sobran 4"
        why = "Más liviano a propósito: sumas práctica sin cansarte para el día pesado." + (" Una serie menos: así llegas con fuerzas a la prueba." if stage == NEAR else f" Hoy {tired}: una serie menos." if tired else "")
    first = series[0]
    return replace(calm, force=kind, series=series, sets=len(series), weight=first.weight, reps=first.reps, plan=_plan(series), effort=effort, why=why, notes=tuple(notes),
                   scale=(first.weight or used) / used if used else 1.0)


def fresh(x: Now, e: progresion.Advice, kind: str, equipment: str, rest: str = "") -> progresion.Advice:
    """La primera vez en ese gimnasio, sin ningún dato para calcular el peso: lo encuentras tú."""
    reps = f"{x.focus.reps(x.week)}" if kind == HEAVY else str(MEDIUM_REPS)
    why = (f"Primera vez: sube de a poco hasta un peso con el que hagas {reps} y te sobren 2. En las otras {SETS - 1}, un 10% menos." if kind == HEAVY
           else f"Primera vez: busca un peso con el que hagas {reps} y te sobren 4.")
    n = f"{SETS} × {reps}"
    return replace(e, force=kind, plan=n, effort="RPE 8 la primera, las otras RPE 6 o menos" if kind == HEAVY else "RPE 6, te sobran 4", why=why, notes=(_thing(equipment),), rest=REST.get(rest, 240), free=False, stuck=False)


def forecast(x: Now, home: str, step: float) -> list[tuple[int, float, int]]:
    """Lo que viene si subes al ritmo que se ha medido en gente entrenada: (semana, kilos, repeticiones) de la serie pesada, desde la próxima. En cada semana se
    calcula cuántas te sobrarían y el peso sale de la misma regla que usa tu sesión. Vacío si todavía no hay ninguna."""
    f, last = x.focus, next((d for d in reversed(x.done) if d.home == home and d.tells), None)
    if last is None or x.ended:
        return []
    out, power = [], last.e1rm
    for week in range(max(d.week for d in x.done) + 1, f.weeks + 1):
        stage, reps = f.stage(week), f.reps(week)
        power *= 1 + (SLOW if x.again or week > FAST_WEEKS else RISE)
        if stage == LIGHT:
            out.append((week, progresion.snap(last.weight * BACK, last.weight, step, "down"), reps))
            continue
        weight, _ = climb(last, reps, TEST_LEFT if stage == TEST else LEFT, step)
        if out:  # una semana justa se repite; bajar, solo si de verdad pasó
            weight = max(weight, last.weight)
        out.append((week, weight, reps))
        spare = round(max(progresion.reps_at(power, weight, 0) - reps, 0) * 2) / 2  # de a media, como el RPE
        last = replace(last, weight=weight, reps=reps, goal=reps, left=spare)
    return out


# ------------------------------------------------------------------ si las rutinas las armas tú


def own(a: Analysis, found: list[progresion.RoutinePlan], ready: progresion.Readiness | None = None, *, deload: bool = False) -> list[progresion.RoutinePlan]:
    """Tus rutinas con el foco: el ejercicio va primero, con lo que toca hoy. Si las sugiere Pulsar, eso lo hace programa.py."""
    x = going(a)
    if x is None or (a.program or {}).get("modo") == "pulsar":
        return found
    f, h, rpe = x.focus, progresion.history(without_light(a), a.same_gear), gym.typical_rpe(a.gym)
    where = f.where if any(p.key in f.where for p in found) else own_routines(found, f.key, f.days)[0]
    out = []
    for p in found:
        kind, e = where.get(p.key), next((e for e in p.exercises if (gym.plain(e.exercise) or e.exercise) == f.key and e.kind == "peso"), None)
        if kind and e and (last := h.sessions(f.key, p.key)):
            made = advise(x, e, kind, home_of(a, f, h.gyms.get(p.key, ""), p.key), last[-1], equipment=f.equipment, usual=rpe, today=a.today.date,
                          trained=gym.weekly_group_sets(a.gym, a.today.date).get(e.group, 0.0), tired=progresion.worn(ready), deload=deload)
            p = replace(p, exercises=(made, *(y for y in p.exercises if y is not e)))
        out.append(p)
    return out


def home_of(a: Analysis, f: Focus, place: str, routine: str) -> str:
    """Con qué nombre se guarda ese gimnasio en ``Done.home``."""
    return "*" if gym.plain(place) in set((a.same_gear.get(f.key) or {}).get("same", ())) else gym.plain(place) or routine


def review(a: Analysis, w: gym.GymWorkout, key: str, before: date | None) -> tuple[str, str, float, Done | None] | None:
    """«Cómo te fue» en el ejercicio del foco: (mejor | igual | menos | nuevo, qué cambió, cuánto en %, con qué se compara). Lo pesado, con lo pesado: el día medio y la
    semana suave son más livianos a propósito. ``before``: cuándo fue tu sesión anterior. None si esa sesión no es de un foco."""
    day, routine = date.fromisoformat(w.date), progresion.routine_key(w.title)
    for x in reversed(every(a)):
        if not any(s.working and x.focus.of(s) and (gym.plain(s.exercise) or s.exercise) == key for s in w.sets):
            continue
        at = next((i for i, d in enumerate(x.done) if d.day == day and d.routine == routine), None)
        if at is None:
            if before and x.done and x.done[0].day <= before <= x.done[-1].day < day:
                return "igual", "Vuelves a tus series de siempre", 0.0, None
            continue
        this = x.done[at]
        old = next((d for d in reversed(x.done[:at]) if d.home == this.home and (d.tells if this.tells else d.kind == this.kind and d.stage != LIGHT)), None)
        if this.stage == LIGHT:
            return "igual", "Semana suave, como tocaba", 0.0, None
        if old is None:
            return "nuevo", "Tu primer día pesado del foco" if this.tells else "Día liviano del foco", 0.0, None
        up, change = this.weight - old.weight, (this.e1rm / old.e1rm - 1) * 100
        if not this.tells:
            return ("mejor", f"{gym.kg(up)} kg más en tu día liviano", max(change, 0.1), old) if up > 0.01 else ("igual", "Día liviano, como tocaba", 0.0, old)
        where = "en la prueba" if this.stage == TEST else "en tu serie pesada"
        if up > 0.01 and change > -2:
            return "mejor", f"{gym.kg(up)} kg más {where}", max(change, 0.1), old
        if change >= 1:
            return "mejor", (f"{this.reps - old.reps} {'repetición' if this.reps - old.reps == 1 else 'repeticiones'} más {where}" if this.reps > old.reps else f"Lo mismo {where}, con menos esfuerzo"), change, old
        if change > -3 or up < 0 and this.reps >= this.goal and this.left >= 1:
            return "igual", "Más liviano, como tocaba" if up < -0.01 else f"Igual que la última vez {where}", change, old
        return "menos", f"{gym.kg(-up)} kg menos {where}" if up < -0.01 else f"Te costó más {where}", change, old
    return None
