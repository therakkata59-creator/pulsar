# Escrito por Matías Hernán
"""Cómo te fue en cada entrenamiento: el gimnasio, las salidas a correr y el resto del cardio.

Cada revisión parte por lo que importa (un titular, una frase y hasta tres líneas: lo mejor, qué mejorar y la próxima vez)
y deja el resto para quien quiera mirarlo. Si no hay nada que valga la pena decir, esa línea no aparece.

* Gimnasio: cada ejercicio contra la vez anterior en la misma rutina, porque en otro gimnasio el peso no se compara. Con el
  mismo peso mandan las repeticiones; si el peso cambió, tu 1RM estimado. También se revisa si llegaste a lo que tocaba y
  si todas las series quedaron idénticas a las de la vez anterior: Hevy las copia al empezar y es fácil olvidar cambiarlas.
* Una sesión de tu plan de carrera: contra lo que pedía. Si no salió, qué pasó, por qué pudo ser y qué hacer (leccion.py).
* Correr: tu eficiencia de esa salida contra tu nivel de las semanas anteriores, el tiempo en cada zona contra lo que dice
  el nombre de la sesión («Rodaje», «Umbral»…), la distancia contra tu salida más larga del mes (Frandsen y cols., 2025) y
  cuánto se despegó tu pulso en los fondos. Poder conversar es una buena señal de ir suave: en los estudios, la prueba del
  habla coincide con el primer umbral (Bok y cols., 2022).
* Otro cardio: el tiempo en la zona que dice el nombre («Zona 2»).

Las razones de una sesión floja son pistas (sueño, VFC, carga, una pausa larga), nunca un diagnóstico.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from statistics import mean, median

from . import ajustes, avance, calor, carrera, ejecucion, fuerza, gym, insights, leccion, molestia, musculos, partes, programa, progresion, semana, trote
from .analysis import ActivityMetrics, Analysis, Split
from .formats import fmt, fmt_short, join_words

SHOWN = 12  # sesiones que se pueden revisar con las flechas
MIN_MINUTES = 10.0  # menos que esto (y sin series anotadas) no se revisa
NEW_WEIGHT = 0.01  # kg: diferencia con la que ya es otro peso
E1RM_UP, E1RM_DOWN = 1.0, -2.5  # % de cambio de tu 1RM estimado: mejor desde aquí, y lo más que puede bajar para que subir de peso también sea mejorar
LESS_REP, LESS_E1RM, LESS_TIME = 1.0, -3.5, -10.0  # menos: una repetición por serie, o lo mismo dicho en fuerza o en tiempo. Con una diferencia más chica, es lo que varía un día de otro
WORTH = -7.0  # % de fuerza: con menos que esto, un solo día no da para decirte qué mejorar
DAILY = ", lo normal de un día a otro"
LONG_GAP = 21  # días sin la rutina desde los que es normal volver con menos
FAILURE_MANY, FAILURE_SHARE = 6, 0.6
SIDES_KG, SIDES_REPS = 0.06, (0.4, 0.65)  # el doble de peso con cerca de la mitad de repeticiones: es otra forma de anotar los dos lados
SAME_WEIGHT = ("repite", "aguanta", "reps", "tiempo")
COST_SHARE = 1 / 3  # parte de los ejercicios que tiene que bajar para decir que la sesión costó más: uno solo es lo normal de cualquier día
COPIED_EXERCISES, COPIED_SETS = 3, 8  # desde aquí, que todo quede idéntico a la vez anterior no es casualidad
RPE_FAR, RPE_LOGGED = 7.0, 0.5
EF_HUGE = 8.0  # un salto así en una sola salida no es solo tu forma
EASY_OK, EASY_ALMOST = 0.70, 0.55  # parte del tiempo con pulso suave para que una salida suave haya sido suave
DRIFT_HIGH = 5.0
HEAT_SAID = 0.01  # desde cuánto te frenó el calor (1%) para nombrarlo al comparar tu pulso
ZONE_IN, ZONE_OVER = 0.60, 0.25
PLAN_EXTRA = 1.25
USUAL_DAYS = 28

EASY_WORDS = ("rodaje", "suave", "facil", "regenerativ", "recuperacion", "recovery", "easy", "trote", "base", "largo", "larga",
              "long", "zona 1", "zona 2", "z1", "z2")
HARD_WORDS = ("umbral", "threshold", "series", "interval", "progresiv", "tempo", "fartlek", "velocidad", "cuestas",
              "test", "vo2", "sprint", "repeticiones", "zona 4", "zona 5", "z4", "z5")
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
TAGS = {"mejor": "▲ Mejor", "igual": "= Igual", "menos": "▼ Menos", "nuevo": "Nuevo"}


@dataclass(frozen=True)
class Fact:
    label: str
    value: str
    note: str = ""  # con qué se compara: «la última vez: 18»


@dataclass(frozen=True)
class Move:
    """Un peso que cambia la próxima vez."""

    way: str  # sube | baja
    exercise: str
    weight: str  # «110 kg»


@dataclass(frozen=True)
class Exercise:
    """Un ejercicio de la sesión contra la vez anterior en esa rutina."""

    name: str
    tag: str  # mejor | igual | menos | nuevo
    change: str  # «2 repeticiones más con 80 kg»
    done: str
    before: str = ""
    before_day: date | None = None
    before_at: str = ""  # el gimnasio de esa vez, si fue en otro donde es igual
    before_in: str = ""  # la rutina de esa vez, si fue otra
    goal: str = ""  # lo que tocaba, según tu historial de antes
    reached: bool = False
    next: str = ""  # solo si es tu última vez en esa rutina
    gain: float = 0.0  # para ordenar: cuánto cambió, en %
    instead: str = ""  # el que tocaba y no hiciste, si este ocupó su lugar


@dataclass(frozen=True)
class Review:
    key: str  # la misma sesión tiene siempre la misma (para no avisarla dos veces)
    kind: str  # gimnasio | correr | cardio | fuerza
    day: date
    end: datetime
    title: str
    stats: tuple[Fact, ...]  # los tres números grandes; en ``note``, la unidad
    scale: int  # color del titular: 0 muy bien … 4 ojo
    headline: str
    text: str
    best: str = ""
    improve: str = ""
    next: str = ""
    facts: tuple[Fact, ...] = ()
    exercises: tuple[Exercise, ...] = ()
    skipped: tuple[str, ...] = ()
    muscles: tuple[tuple[str, float], ...] = ()
    zones: tuple[float, ...] | None = None
    splits: tuple[Split, ...] = ()
    rest: str = ""  # la parte de ``next`` que dice qué músculos dejar descansar
    record: Fact | None = None  # lo mismo que ``best``, si fue un récord: qué, cuánto y cuánto era antes
    moves: tuple[Move, ...] = ()  # los pesos que cambian la próxima vez
    tail: str = ""  # lo que ``next`` dice además de esos pesos
    lesson: leccion.Lesson | None = None  # si no salió lo que pedía tu plan: qué pasó, por qué y qué hacer
    air: calor.Air | None = None  # la temperatura que había al correr y qué significó
    asked: ejecucion.Check | None = None  # sus tramos a ritmo contra lo pedido, si los tenía
    asked_kind: str = ""  # qué sesión era: series, umbral…


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _minutes(seconds: float | None) -> str:
    total = round((seconds or 0) / 60)
    return f"{total} min" if total < 60 else f"{total // 60} h {total % 60:02d}"


def _long(seconds: float | None) -> Fact:
    """Cuánto duró, como número grande: «45 min» o «1:47 h»."""
    total = round((seconds or 0) / 60)
    return Fact("Duración", str(total), "min") if total < 60 else Fact("Duración", f"{total // 60}:{total % 60:02d}", "h")


def _record(what: str, said: str, more: int = 0) -> Fact:
    """«105 kg × 12 (antes, 105 kg × 10)» → 105 kg × 12, antes × 10."""
    now, _, before = said.partition(" (antes, ")
    before = before.rstrip(")").replace("\u00a0", " ")
    same = now.replace("\u00a0", " ").split(" × ")[0] + " × "
    before = f"× {before[len(same):]}" if " × " in before and before.startswith(same) else before
    return Fact(what + (f" y {_plural(more, 'récord', 'récords')} más" if more else ""), now, f"antes {before}" if before else "")


def ago(day: date, other: date) -> str:
    """Cuánto antes de ``day`` fue ``other``."""
    days = (day - other).days
    return "el mismo día" if days <= 0 else "el día anterior" if days == 1 else f"{days} días antes" if days < 21 \
        else f"{days // 7} semanas antes"


def day_label(day: date, today: date) -> str:
    """«Hoy», «Ayer» o «Martes 8 dic»."""
    days = (today - day).days
    return "Hoy" if days == 0 else "Ayer" if days == 1 else f"{DAYS[day.weekday()].capitalize()} {fmt_short(day, today)}"


def _as_of(a: Analysis, day: date) -> Analysis:
    """Los datos como se veían ese día, para mirar cómo amaneciste."""
    return replace(a, days=a.days[:max((day - a.days[0].date).days + 1, 1)])


def reasons(a: Analysis, day: date) -> list[str]:
    """Lo que pudo pesar ese día: poco sueño, señales de tu cuerpo o la carga que traías."""
    found = []
    rec = insights.recovery(_as_of(a, day)) if a.wellness else None
    if rec is not None and rec.day == day:
        found = [f.replace("está", "estaba", 1) for f in rec.flags]
    before = a.day(day - timedelta(days=1))
    if before is not None and before.fatigue in ("cargado", "sobrecarga"):
        found.append("venías con carga acumulada")
    return found


# ------------------------------------------------------------------ gimnasio


def _reps(sets: Sequence[gym.GymSet]) -> list[float]:
    return [s.reps or 0.0 for s in sets]


def _effort_change(now: Sequence[gym.GymSet], before: Sequence[gym.GymSet]) -> float:
    pairs = [(a.rpe, b.rpe) for a, b in zip(now, before) if a.rpe is not None and b.rpe is not None]
    return mean(a - b for a, b in pairs) if pairs else 0.0


def _count(diff: float, one: str, many: str) -> str:
    n = round(abs(diff))
    return f"{_plural(n, one, many)} {'más' if diff > 0 else 'menos'}"


def _as_now(before: progresion.Session, now: progresion.Session) -> progresion.Session:
    """La vez anterior, contada como esta. Si una vez anotaste el peso de un lado con las repeticiones de los dos (14 kg × 28) y la otra los
    dos lados juntos (28 kg × 14), es lo mismo: no es el doble de fuerza."""
    w0, w1 = progresion.main_weight(before.sets), progresion.main_weight(now.sets)
    if not w0 or not w1:
        return before
    old, new = (median(_reps(progresion.at_weight(x.sets, w)) or [0]) for x, w in ((before, w0), (now, w1)))
    if not old or not new:
        return before
    for double, half in ((w1 / w0, new / old), (w0 / w1, old / new)):
        if abs(double - 2) <= SIDES_KG and SIDES_REPS[0] <= half <= SIDES_REPS[1]:
            part = 2 if w1 > w0 else 0.5
            return replace(before, sets=tuple(replace(s, weight_kg=round(s.weight_kg * part, 2) if s.weight_kg else s.weight_kg,
                                                       reps=int(s.reps / part) if s.reps else s.reps) for s in before.sets))
    return before


def compare(now: progresion.Session, before: progresion.Session, kind: str, usual: float) -> tuple[str, str, float]:
    """(mejor, igual o menos; el cambio en palabras; cuánto, en %) de un ejercicio contra la vez anterior."""
    if kind == "peso":
        before = _as_now(before, now)
    if kind in ("peso", "asistido"):
        assisted = kind == "asistido"
        w0, w1 = (progresion.main_weight(x.sets, assisted=assisted) for x in (before, now))
        if w0 is None or w1 is None:
            return "igual", "Otra forma de hacerlo: no se puede comparar", 0.0
        old, new = progresion.at_weight(before.sets, w0), progresion.at_weight(now.sets, w1)
        if abs(w1 - w0) < NEW_WEIGHT:
            return _same_weight(new, old, f" con {gym.kg(w1)} kg" if not assisted else "")
        heavier = (w1 < w0) if assisted else (w1 > w0)
        step = f"{gym.kg(abs(w1 - w0))} kg {'menos' if w1 < w0 else 'más'}{' de ayuda' if assisted else ''}"
        if assisted:
            more = mean(_reps(new) or [0]) - mean(_reps(old) or [0])  # con más ayuda, y con bastantes más repeticiones: es otra forma de hacer lo mismo
            return ("mejor" if heavier else "igual" if more >= 2 else "menos"), _sentence(step) + (", con más repeticiones" if more >= 2 else ""), (w0 - w1) / max(w0, 1.0) * 100
        e0, e1 = progresion.session_level(before, usual), progresion.session_level(now, usual)
        change = (e1 / e0 - 1) * 100 if e0 and e1 else (w1 / w0 - 1) * 100
        if heavier:
            if change >= E1RM_DOWN:
                return "mejor", _sentence(step), max(change, 0.1)
            return "igual", f"{_sentence(step)}, con menos repeticiones: normal al subir", change
        if change >= E1RM_UP:
            return "mejor", f"{_sentence(step)}, con más repeticiones", change
        return ("igual" if change > LESS_E1RM else "menos"), _sentence(step), change
    if kind == "tiempo":
        old_s, new_s = ([s.duration_s or 0.0 for s in x.sets if s.duration_s] for x in (before, now))
        n = min(len(old_s), len(new_s))
        diff = sum(new_s[:n]) - sum(old_s[:n])
        if n and abs(diff) >= 3:
            part, said = diff / sum(old_s[:n]) * 100, _count(diff, "segundo", "segundos")
            return ("mejor", said, part) if diff > 0 else ("menos", said, part) if part <= LESS_TIME else ("igual", said + DAILY, part)
        return _more_sets(len(new_s) - len(old_s)) or ("igual", "Igual que la última vez", 0.0)
    return _same_weight([s for s in now.sets if s.reps], [s for s in before.sets if s.reps], "")


def _more_sets(extra: int) -> tuple[str, str, float] | None:
    if extra > 0:
        return "mejor", f"{_plural(extra, 'serie', 'series')} más", float(extra)
    return ("igual", f"{_plural(-extra, 'serie', 'series')} menos", 0.0) if extra < 0 else None


def _same_weight(new: Sequence[gym.GymSet], old: Sequence[gym.GymSet], where: str) -> tuple[str, str, float]:
    n = min(len(new), len(old))
    if not n:
        return "igual", "Otra forma de hacerlo: no se puede comparar", 0.0
    total = sum(_reps(old)[:n])
    diff = sum(_reps(new)[:n]) - total
    effort = _effort_change(new[:n], old[:n])
    share = diff / n / (30 + total / n) * 100  # en fuerza: con el mismo peso, una repetición vale cerca de 3% de tu 1RM
    if diff > 0:
        return "mejor", _count(diff, "repetición", "repeticiones") + where, share
    if diff == 0:
        if effort <= -1:
            return "mejor", f"Lo mismo{where}, con menos esfuerzo", 0.1
        return _more_sets(len(new) - len(old)) or ("igual", f"Igual que la última vez{where}", 0.0)
    said = _count(diff, "repetición", "repeticiones") + where
    if effort <= diff / n:  # si paraste antes, no es ir para atrás
        return "igual", said + ", pero con más margen", share
    return ("menos", said, share) if diff / n <= -LESS_REP else ("igual", said + DAILY, share)


def _reached(goal: progresion.Advice, now: progresion.Session) -> bool:
    """¿Hiciste lo que tocaba? Cada serie con su peso y, al menos, el mínimo de repeticiones (o de segundos)."""
    planned = [s for s in goal.series if s.kind == "normal"]
    done = [s for s in now.sets if s.set_type != "dropset"]
    if not planned or len(done) < len(planned):
        return False
    for p, s in zip(planned, done):
        if p.weight is not None:
            weight = s.weight_kg or 0.0
            if (weight > p.weight + NEW_WEIGHT) if goal.kind == "asistido" else (weight < p.weight - NEW_WEIGHT):
                return False
        if p.seconds is not None:
            if (s.duration_s or 0) < p.seconds - 1:
                return False
        elif p.reps is not None and (s.reps or 0) < p.reps[0]:
            return False
    return True


def _as_asked(kind: str, now: progresion.Session, before: progresion.Session, goal: progresion.Advice, change: str) -> str:
    """Hiciste menos, pero era lo que tocaba: cómo se dice. Vacío si no tocaba."""
    assisted = kind == "asistido"
    w0, w1 = (progresion.main_weight(x.sets, assisted=assisted) for x in (before, now))
    if w0 and w1 and goal.weight and (w0 < w1 <= goal.weight + NEW_WEIGHT if assisted else w0 > w1 >= goal.weight - NEW_WEIGHT):
        done = [s for s in now.sets if s.set_type != "dropset"]
        short = round(sum(max(p.reps[0] - (s.reps or 0), 0) for p, s in zip([p for p in goal.series if p.kind == "normal"], done) if p.reps))
        left = f", y {'faltó' if short == 1 else 'faltaron'} {_plural(short, 'repetición', 'repeticiones')}" if short else ""
        return f"{'Con más ayuda' if assisted else 'Más liviano'}, como tocaba{left}"
    return f"{change}, dentro de lo que tocaba" if _reached(goal, now) else ""


def _same_sets(now: progresion.Session, before: progresion.Session) -> bool:
    """¿Las mismas series, con el mismo peso, repeticiones y RPE (si anotaste los dos)?"""
    return len(now.sets) == len(before.sets) and all(
        (s.weight_kg, s.reps, s.duration_s) == (o.weight_kg, o.reps, o.duration_s) and (s.rpe is None or o.rpe is None or s.rpe == o.rpe)
        for s, o in zip(now.sets, before.sets))


def _muscle_names(keys: Sequence[str]) -> str:
    return musculos.names(gym.GROUP_LABELS[k] for k in keys)


def _until(day: date, today: date) -> str:
    return "mañana" if (day - today).days == 1 else f"el {DAYS[day.weekday()]}"


def _comparable(h: progresion.History, key: str, routine: str) -> list[progresion.Session]:
    """Las sesiones con que se compara un ejercicio: las de esa rutina y las de los gimnasios donde dijiste que es igual. Si es nuevo en la
    rutina (la armaste recién, o cambió de nombre), las de tus otras rutinas del mismo gimnasio. Los kilos de otro gimnasio nunca."""
    found = h.sessions(key, routine)
    if len(found) > 1 or routine not in h.gyms:  # si el nombre no dice el gimnasio, no se sabe si esas máquinas son las mismas
        return found
    here = gym.plain(h.gyms[routine])
    return sorted((x for r, sessions in h.exercises[key].items() if gym.plain(h.gyms.get(r, "")) == here for x in sessions), key=lambda x: x.order)


def _gym(a: Analysis, x: ActivityMetrics, w: gym.GymWorkout, *, upcoming: dict[str, progresion.RoutinePlan],
         newest: bool) -> Review:
    day, today = date.fromisoformat(w.date), a.today.date
    routine = progresion.routine_key(w.title)
    # sin las semanas de descarga: ni esa sesión liviana es tu vez anterior, ni volver a tus pesos después es haber mejorado
    past = [*(y for y in avance.without_deloads(a) if y.start < w.start), w]
    h = progresion.history(past, a.same_gear)
    usual = gym.typical_rpe(past)
    plan = upcoming.get(routine)
    plan = plan if plan is not None and plan.last == day else None
    coming = {gym.plain(e.exercise) or e.exercise: e for e in plan.exercises} if plan else {}
    suggested, light, ready = programa.is_suggested(a, routine), insights.monday(day) in avance.deload_weeks(a.program, day), _readiness(a, day)
    # lo que Pulsar te pidió ese día: hacer eso nunca es hacer menos. En una rutina que arma él, se busca solo para lo que bajó
    asked = None if light or suggested else avance.asked(a, w, ready)
    goals = {gym.plain(e.exercise) or e.exercise: e for e in asked.exercises} if asked else {}
    ask = programa.asked(a, w, h.gyms.get(routine, ""), ready) if suggested and not light else lambda key, sets: None
    previous = h.workouts[routine][-2] if len(h.workouts[routine]) > 1 else None
    every = [y for y in a.gym if y.start < w.start and progresion.routine_key(y.title) == routine]

    rows: list[Exercise] = []
    same: list[int] = []  # series idénticas a las de la vez anterior, por ejercicio
    for key in h.order[routine][-1]:
        if light_sets := [s for s in w.sets if s.cared and (gym.plain(s.exercise) or s.exercise) == key]:  # más liviano a propósito: no se compara
            same.append(0)
            rows.append(Exercise(h.names[key], "igual", molestia.why_light(a, w), gym.sets_text(light_sets), next=coming[key].plan if key in coming else ""))
            continue
        sessions = _comparable(h, key, routine)
        now, before = sessions[-1], sessions[-2] if len(sessions) > 1 else None
        if said := fuerza.review(a, w, key, before.day if before else None):  # el foco de fuerza: lo pesado se compara con lo pesado
            tag, change, gain, old = said
            then = next((y for y in h.exercises[key].get(old.routine, ()) if y.day == old.day), None) if old else None
            same.append(0)
            rows.append(Exercise(h.names[key], tag, change, gym.sets_text(now.sets), gym.sets_text(then.sets) if then else "", then.day if then else None,
                                 gain=gain, before_at=there if then and (there := h.gyms.get(then.routine, "")) != h.gyms.get(routine, "") else "",
                                 before_in=h.titles[then.routine] if then and then.routine != routine else "", next=coming[key].plan if key in coming else ""))
            continue
        kind = progresion._kind([s for y in sessions[-3:] for s in y.sets], h.names[key]) or "peso"
        done = gym.sets_text(now.sets)
        goal, after = goals.get(key), coming.get(key)
        extra = {"goal": goal.plan if goal and before else "", "reached": bool(goal and before and _reached(goal, now)),
                 "next": after.plan if after else ""}
        if before is None:
            rows.append(Exercise(h.names[key], "nuevo", "Primera vez en este gimnasio" if routine in h.gyms else "Primera vez en esta rutina", done, **extra))
            continue
        same.append(len(now.sets) if _same_sets(now, before) else 0)
        tag, change, gain = compare(now, before, kind, usual)
        if light and tag != "mejor" and (tag == "menos" or _lighter(kind, now, before)):
            tag, change = "igual", "Más liviano, como tocaba" if _lighter(kind, now, before) else f"{change}: es tu semana de descarga"
        elif tag == "menos" and molestia.minded(a, w, h.names[key], now.sets[0].muscle):
            tag, change = "igual", "Más liviano, para cuidarte" if _lighter(kind, now, before) else f"{change}: te estabas cuidando"
        elif (tag == "menos" or tag == "igual" and _lighter(kind, now, before)) and (due := goal or ask(key, len(now.sets))) and (said := _as_asked(kind, now, before, due, change)):
            tag, change = "igual", said
        elif tag == "menos" and kind == "peso" and progresion.lights(sessions, usual)[-1] and min(_reps(now.sets) or [0]) >= median(_reps(before.sets) or [0]):
            tag, change = "igual", "Más liviano, y cumpliste las repeticiones"  # una baja para recuperar no es ir para atrás
        rows.append(Exercise(h.names[key], tag, change, done, gym.sets_text(before.sets), before.day, gain=gain,
                             before_at=there if (there := h.gyms.get(before.routine, "")) != h.gyms.get(routine, "") else "",
                             before_in=h.titles[before.routine] if before.routine != routine else "", **extra))

    count = {tag: sum(1 for r in rows if r.tag == tag) for tag in TAGS}
    compared = len(rows) - count["nuevo"]
    gap = (day - date.fromisoformat(every[-1].date)).days if every else 0
    summary, eased = x.gym or gym.summarize(w), sum(r.change.startswith("Más liviano") for r in rows)
    old = gym.summarize(previous) if previous else None
    scale, headline, text = _gym_verdict(a, day, count, compared, gap, previous, today, h.gyms.get(routine, ""), eased)
    if light and compared and (eased or old and summary.working_sets < old.working_sets):  # si igual levantaste lo de siempre, se dice como cualquier día
        scale, headline, text = 1, "Semana de descarga", "Menos series y menos peso, como tocaba: así sueltas el cansancio."

    # lo mejor: un récord o, si no, lo que más subió
    names = {r.name for r in rows}
    beaten = [r for r in semana.strength_records(h, day, day) if r.exercise in names]
    records = [f"{r.exercise}: {r.sets}" for r in beaten]
    up = sorted((r for r in rows if r.tag == "mejor"), key=lambda r: -r.gain)
    if records:
        best = f"Récord en {records[0]}" + (f" y {_plural(len(records) - 1, 'récord', 'récords')} más" if len(records) > 1
                                             else "") + "."
    elif up:
        best = ". ".join(f"{r.name}: {_lower(r.change)}" for r in up[:2]) + "."
    else:
        best = ""
    copied = previous is not None and len(same) >= COPIED_EXERCISES and all(same) and sum(same) >= COPIED_SETS
    improve = ("Todas tus series quedaron idénticas a las de la vez anterior. Si Hevy las copió y no hiciste eso, corrígelas ahí: "
               "con ellas calculo tu próxima meta." if copied else
               _gym_improve(w, summary, rows, _short(pushed(a, w, light or gap >= LONG_GAP or ready is not None and ready.level == "baja"),
                                                     lambda key, sets: goals.get(key) or ask(key, sets)), suggested, _logs(past[:-1])))

    # la próxima vez: solo mientras esta sea tu última sesión de la rutina
    steps: list[str] = []
    tail: list[str] = []
    changes: tuple[Move, ...] = ()
    if plan:
        active = [e for e in plan.exercises if e.weight and not e.skipped]
        rises = _moves([e for e in active if e.action == "sube"])
        lowers = _moves([e for e in active if e.action == "baja"])
        helps = [e for e in active if e.action in ("menos_ayuda", "mas_ayuda")]
        changes = tuple(Move("sube" if e.action in ("sube", "mas_ayuda") else "baja", e.exercise,
                             f"{gym.kg(e.weight or 0)} kg{' de ayuda' if e in helps else ''}")
                        for action in ("sube", "baja", "menos_ayuda", "mas_ayuda") for e in active if e.action == action)
        repeats = any(e.action in ("repite", "aguanta") for e in active)
        if rises:
            steps.append(f"Sube {rises}.")
        if lowers:
            steps.append(f"Baja {lowers}.")
        if helps:
            steps.append(f"{helps[0].exercise}: cambia la ayuda a {gym.kg(helps[0].weight or 0)} kg.")
        if steps and repeats:
            tail.append("En el resto, repite los pesos.")
            steps += tail
        elif not steps and any(e.action == "descarga" for e in plan.exercises):
            steps.append("Va en tu semana de descarga: menos series y menos peso.")
        elif not steps and any(e.action in SAME_WEIGHT for e in plan.exercises):
            steps.append("Repite los pesos y busca llegar a tu meta de repeticiones.")
    elif light and insights.monday(day) == insights.monday(today):
        steps.append("La próxima semana vuelves a tus series y pesos de siempre.")
    sets = gym.group_sets([w], day, day)
    resting = _rest(a, sets, today) if newest else []
    steps += resting

    facts = [Fact("Duración", _minutes(x.duration_s), _usual_minutes(h.workouts[routine][:-1]))]
    facts.append(Fact("Series duras", str(summary.hard_sets), f"la última vez: {old.hard_sets}" if old else ""))
    if summary.effort is not None:
        facts.append(Fact("Esfuerzo medio", f"RPE {fmt(summary.effort)}",
                          f"{_plural(summary.failure, 'serie', 'series')} al fallo" if summary.failure else ""))
    if summary.volume_kg:
        facts.append(Fact("Kilos movidos", f"{fmt(summary.volume_kg, 0)}", f"la última vez: {fmt(old.volume_kg, 0)}"
                          if old and old.volume_kg else ""))
    facts += _load_fact(a, x, insights.is_strength) + _pulse_fact(x)
    stats = [_long(x.duration_s), Fact("Serie dura" if summary.hard_sets == 1 else "Series duras", str(summary.hard_sets))]
    if summary.effort is not None:
        stats.append(Fact("RPE", fmt(summary.effort)))
    elif summary.volume_kg:
        stats.append(Fact("Movidos", fmt(summary.volume_kg, 0), "kg"))
    done_keys = set(h.order[routine][-1])
    # si la rutina la arma Pulsar, solo lo que sigue en ella: lo que él cambió o puso en pausa no te lo saltaste tú
    still = list(dict.fromkeys(gym.plain(e.exercise) or e.exercise for e in upcoming[routine].exercises if e.action != "pausa")) if suggested and routine in upcoming else []
    left_out = [k for k, left in progresion._exercises_of(h.order[routine]) if left and k not in done_keys and (k in still or not suggested)]
    due = [k for k in still if k not in done_keys and any(k in s for s in h.order[routine][-4:-1])] if suggested else left_out  # uno que entró recién al plan no te tocaba
    swapped = _swapped(h, routine, due, still)  # el que hiciste en vez de uno que tocaba no deja a ese como faltante
    rows = [replace(r, instead=h.names[swapped[k]]) if (k := gym.plain(r.name) or r.name) in swapped else r for r in rows]
    skipped = tuple(h.names[k] for k in left_out if k not in swapped.values())
    end = datetime.fromisoformat(x.start) + timedelta(seconds=x.duration_s or 0) if x.start else w.start
    return Review(
        key=w.workout_id, kind="gimnasio", day=day, end=end, title=" ".join(w.title.split()) or "Gimnasio",
        stats=tuple(stats), scale=scale, headline=headline, text=text, best=best, improve=improve,
        next=" ".join(steps), facts=tuple(facts), exercises=tuple(rows), skipped=skipped, rest=" ".join(resting),
        record=_record(f"Récord en {beaten[0].exercise}", beaten[0].sets, len(beaten) - 1) if beaten else None,
        moves=changes, tail=" ".join(tail + resting),
        muscles=tuple(sorted(((k, v) for k, v in sets.items() if k != "otros"), key=lambda kv: -kv[1])),
        zones=None)


def _lighter(kind: str, now: progresion.Session, before: progresion.Session) -> bool:
    """¿Fue con menos peso (o más ayuda) que la vez anterior?"""
    assisted = kind == "asistido"
    w0, w1 = (progresion.main_weight(x.sets, assisted=assisted) for x in (before, now))
    return bool(kind in ("peso", "asistido") and w0 and w1) and (w1 > w0 + NEW_WEIGHT if assisted else w1 < w0 - NEW_WEIGHT)


def drained(a: Analysis, day: date) -> bool:
    """¿Amaneciste mal ese día? Ahí Pulsar pide aflojar."""
    return (ready := _readiness(a, day)) is not None and ready.level == "baja"


def pushed(a: Analysis, w: gym.GymWorkout, easy: bool) -> list[gym.GymSet]:
    """Las series en que tocaba acercarse al fallo. ``easy``: ese día no tocaba en ninguna (descarga, volver de una pausa, amanecer mal). Tampoco en lo que
    cuidas ni en el ejercicio de tu foco de fuerza, que lleva su propio esfuerzo."""
    focus = [x for x, first, last in fuerza.spans(a) if first <= w.date <= last]
    return [] if easy else [s for s in w.sets if s.working and not s.cared and not any(f.of(s) for f in focus)]


def _short(pushed: Sequence[gym.GymSet], due: Callable[[str, int], progresion.Advice | None]) -> list[gym.GymSet]:
    """De esas, las que paraste antes de llegar a la meta. Donde llegaste, paraste porque se te pidió: si te sobraban repeticiones, el peso era poco y sube solo."""
    told = [s.rpe for s in pushed if s.rpe is not None]
    if not told or mean(told) >= RPE_FAR:
        return list(pushed)
    by: dict[str, list[gym.GymSet]] = {}
    for s in pushed:
        by.setdefault(gym.plain(s.exercise) or s.exercise, []).append(s)
    left: list[gym.GymSet] = []
    for key, sets in by.items():
        goal = due(key, len(sets))
        asked = [p for p in goal.series if p.kind == "normal"] if goal else []
        for i, s in enumerate(sets):
            p = asked[i] if i < len(asked) else None
            there = p is not None and (p.reps is not None and (s.reps or 0) >= p.reps[1] > 0 or p.seconds is not None and (s.duration_s or 0) >= p.seconds)
            same = p is None or p.weight is None or ((s.weight_kg or 0) <= p.weight + NEW_WEIGHT if goal and goal.kind == "asistido" else (s.weight_kg or 0) >= p.weight - NEW_WEIGHT)
            if not (there and same):
                left.append(s)
    return left if len(left) * 2 >= len(pushed) else []


def _moves(found: Sequence[progresion.Advice]) -> str:
    """«Press de banca a 82,5 kg y Remo a 70 kg»; desde el tercero, solo cuántos más."""
    shown, more = [f"{e.exercise} a {gym.kg(e.weight or 0)} kg" for e in found[:2]], len(found) - 2
    if more > 0:
        return ", ".join(shown) + f" y {_plural(more, 'ejercicio', 'ejercicios')} más"
    return join_words(shown) if shown else ""


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


def _readiness(a: Analysis, day: date) -> progresion.Readiness | None:
    """Cómo amaneciste ese día, para saber si tocaba subir o aguantar."""
    rec = insights.recovery(_as_of(a, day)) if a.wellness else None
    before = a.day(day - timedelta(days=1))
    fresh = rec if rec is not None and rec.day == day else None
    return progresion.readiness(fresh.level if fresh else None, fresh.flags if fresh else (),
                                before.fatigue if before else None)


def _gym_verdict(a: Analysis, day: date, count: dict[str, int], compared: int, gap: int,
                 previous: gym.GymWorkout | None, today: date, place: str = "", eased: int = 0) -> tuple[int, str, str]:
    """``eased``: cuántos de los iguales fueron más livianos a propósito."""
    if not compared:
        return 2, "Primera vez con esta rutina", ("Quedó como punto de partida: la próxima vez verás en qué mejoraste.")
    up, same, down = count["mejor"], count["igual"], count["menos"]
    against = (f"que el {fmt_short(date.fromisoformat(previous.date), today)}, tu vez anterior" if previous
               else f"que la última vez que {'lo hiciste' if compared == 1 else 'los hiciste'}{f' en {place}' if place else ''}")
    if up:
        text = f"Hiciste más en {up} de {_plural(compared, 'ejercicio', 'ejercicios')} {against}"
        level = same - eased
        rest = ([f"{level} {'quedó igual' if level == 1 else 'quedaron igual'}"] if level else []) + (
            [f"{eased} {'fue más liviano' if eased == 1 else 'fueron más livianos'}"] if eased else []) + ([f"{down} {'bajó' if down == 1 else 'bajaron'}"] if down else [])
        text += f"; {join_words(rest)}." if rest else "."
    elif down:
        text = f"Hiciste menos en {down} de {_plural(compared, 'ejercicio', 'ejercicios')} {against}."
    else:
        text = f"Hiciste lo mismo {against}."
    if down > up and down >= max(compared * COST_SHARE, 2 if compared > 2 else 1):
        why = reasons(a, day)
        if gap >= LONG_GAP:
            text += f" Habían pasado {gap // 7} semanas: es normal volver con menos."
        elif why:
            text += f" Puede ser porque {join_words(why[:2])}."
        else:
            text += " Un día así es normal: lo que importa es cómo vas en varias sesiones."
        return 3, "Costó más que la última vez", text
    if up >= compared * 0.6:
        return 0, "Muy buena sesión", text
    if up > down:
        return 1, "Buena sesión", text
    return 2, "Te mantuviste", text


def _logs(before: Sequence[gym.GymWorkout]) -> bool:
    """¿Sueles anotar el RPE? Recién partiendo todavía no se sabe: entonces también sirve decírtelo."""
    return len(before) < 3 or sum(any(s.rpe is not None for s in y.sets) for y in before[-5:]) * 2 >= len(before[-5:])


def _gym_improve(w: gym.GymWorkout, summary: gym.Summary, rows: Sequence[Exercise], pushed: Sequence[gym.GymSet], suggested: bool, logs: bool = True) -> str:
    """Una sola cosa, la que más ayudaría. ``pushed``: las series en que tocaba acercarse al fallo. ``suggested``: la rutina la armó Pulsar, así que cuántas series
    lleva y en qué orden van no es algo que mejorar tú. ``logs``: sueles anotar el RPE; al que no, no se le repite cada vez."""
    packed = musculos.heavy(gym.session_sets(w))
    if packed and not suggested:
        muscle, n = packed[0]
        return (f"Fueron {fmt(n, 1 if n % 1 else 0)} series de {gym.muscle_label(muscle)} en un día. Pasadas unas "
                f"{fmt(musculos.SESSION_MAX, 0)}, las siguientes suman muy poco: deja algunas para otro día.")
    working = [s for s in w.sets if s.working]
    logged = [s for s in working if s.rpe is not None]
    if summary.failure >= FAILURE_MANY and summary.failure >= summary.working_sets * FAILURE_SHARE:
        return (f"Terminaste {summary.failure} de {summary.working_sets} series al fallo. Deja 1 o 2 repeticiones guardadas "
                "en casi todas: creces parecido y te recuperas antes.")
    told = [s.rpe for s in pushed if s.rpe is not None]
    if told and mean(told) < RPE_FAR and len(told) >= len(pushed) * RPE_LOGGED:
        return (f"Te quedaron varias repeticiones guardadas (RPE medio {fmt(mean(told))}). Acércate más al fallo: que te "
                "queden 1 o 2.")
    down = [r for r in rows if r.tag == "menos" and r.gain <= WORTH]
    if down:
        worst = min(down, key=lambda r: r.gain)
        return f"{worst.name}: {_lower(worst.change)}." + (" Si te importa ese ejercicio, hazlo antes en la sesión: la fuerza "
                                                           "sube más en los que van primero." if rows.index(worst) >= 3 and not suggested else "")
    if logs and len(logged) < len(working) * RPE_LOGGED:
        return "Anota el RPE de tus series en Hevy: con él calculo mejor cuándo subir el peso."
    return ""


def _swapped(h: progresion.History, routine: str, left: Sequence[str], still: Collection[str]) -> dict[str, str]:
    """{el que hiciste: el que tocaba}, cuando uno que no es de la rutina ocupó el lugar de otro del mismo músculo (la máquina estaba ocupada, por
    ejemplo). Uno que sueles hacer junto con el que faltó no lo reemplaza."""
    def works(key: str) -> tuple[str, set[str]]:
        muscle = next(x for per in h.exercises[key].values() for x in per).sets[0].muscle
        return gym.group_of(muscle), set(partes.of(h.names[key], muscle))

    found: dict[str, str] = {}
    for key in h.order[routine][-1]:
        group, zone = works(key)
        fits = [k for k in left if k not in found.values() and works(k)[0] == group and not any(key in s and k in s for s in h.order[routine][:-1])]
        if key not in still and group != "otros" and fits:
            found[key] = max(fits, key=lambda k: bool(zone & works(k)[1]))  # si faltaron dos, el que trabaja lo mismo
    return found


def _rest(a: Analysis, sets: dict[str, float], today: date) -> list[str]:
    """Hasta cuándo descansan los músculos que trabajaste."""
    waiting: dict[date, list[str]] = {}
    for key in musculos.MAIN:
        _, ready = musculos._last(a.gym, key)
        if key in sets and ready is not None and ready > today:
            waiting.setdefault(ready, []).append(key)
    if not waiting:
        return []
    parts = [f"{_lower(_muscle_names(keys))} hasta {_until(when, today)}" for when, keys in sorted(waiting.items())]
    return [f"Deja descansar {'; '.join(parts)}."]


def _usual_minutes(done: Sequence[gym.GymWorkout]) -> str:
    return f"sueles demorar {_minutes(median(w.minutes for w in done[-5:]) * 60)}" if len(done) >= 2 else ""


def _load_fact(a: Analysis, x: ActivityMetrics, same: object) -> list[Fact]:
    if not x.trimp:
        return []
    since = (date.fromisoformat(x.date) - timedelta(days=USUAL_DAYS)).isoformat()
    usual = [y.trimp for y in a.activities if since <= y.date < x.date and y.trimp and same(y)]  # type: ignore[operator]
    return [Fact("Carga", fmt(x.trimp, 0), f"tu promedio: {fmt(mean(usual), 0)}" if len(usual) >= 3 else "")]


def _pulse_fact(x: ActivityMetrics) -> list[Fact]:
    return [Fact("Pulso medio", f"{fmt(x.avg_hr, 0)} lpm", f"máximo: {fmt(x.max_hr, 0)}" if x.max_hr else "")] if x.avg_hr else []


# ------------------------------------------------------------------ correr


def intent(name: str) -> str:
    """Lo que dice el nombre de la sesión: «fuerte», «suave» o "" si no dice nada."""
    plain = gym.plain(name)
    if any(re.search(rf"\b{w}", plain) for w in HARD_WORDS) or re.search(r"\b\d+ ?x ?\d", plain):
        return "fuerte"
    return "suave" if any(re.search(rf"\b{w}\b" if len(w) <= 2 or w[-1].isdigit() else rf"\b{w}", plain)
                          for w in EASY_WORDS) else ""


def planned_km(name: str) -> float | None:
    """Los kilómetros que dice el nombre («Largo 9 km»), si no son repeticiones («3x1,5 km»)."""
    found = re.search(r"(?<![\dx×,.])(\d{1,2}(?:[.,]\d)?)\s*km\b", name, re.IGNORECASE)
    if not found or re.search(r"\d\s*[x×]\s*$", name[:found.start()]):
        return None
    return float(found.group(1).replace(",", "."))


def _share(zones: Sequence[float], first: int, last: int) -> float:
    total = sum(zones)
    return sum(zones[first - 1:last]) / total if total else 0.0


def moving_s(x: ActivityMetrics) -> float:
    """Los segundos que de verdad corriste: sin semáforos ni paradas. Si el reloj casi no midió velocidad, eso no son pausas."""
    still = sum(s.still for s in x.splits if s.still <= s.seconds * 0.7)
    return max((x.duration_s or 0.0) - still, 0.0)


def _ceiling(a: Analysis, zone: int) -> str:
    """Hasta qué pulso llega una zona, si Garmin tiene tus zonas: « (bajo 172 lpm)»."""
    floors = a.athlete.zone_floors
    return f" (bajo {fmt(floors[zone], 0)} lpm)" if floors and len(floors) > zone else ""


def soft_top(a: Analysis, x: ActivityMetrics, planned: ajustes.Followed | None = None) -> int:
    """Hasta qué pulso esa salida era suave: lo que pedía tu plan, el techo de la zona que dice su nombre o, si no, el mismo límite que usa el plan de
    carrera (sale de tu pulso de umbral; las zonas de Garmin cambian según cómo estén configuradas y las básicas lo dejan muy abajo). Es uno solo
    para «Cómo te fue» y para «Por km»."""
    zone, floors = target_zone(x.name), a.athlete.zone_floors
    if planned is not None and (asked := ajustes.plan_ceiling(planned.session.steps)):
        return asked
    return round(floors[zone]) - 1 if zone and zone <= 2 and len(floors) > zone else carrera.easy_hr(a)[1]


def _soft(a: Analysis, x: ActivityMetrics) -> float | None:
    """Qué parte del tiempo fuiste con pulso suave: segundo a segundo si tus zonas de Garmin cambian en ese mismo límite; si no, kilómetro a kilómetro."""
    top, floors = soft_top(a, x), a.athlete.zone_floors
    if x.zones_s and (len(floors) < 3 or abs(floors[2] - top) <= 5 or not any(s.hr for s in x.splits)):
        return _share(x.zones_s, 1, 2)
    timed = [(s.hr, s.seconds - s.still) for s in x.splits if s.hr]
    total = sum(t for _, t in timed)
    return sum(t for hr, t in timed if hr <= top + ejecucion.EASY_BEATS) / total if total else None


PLAN_HEAD = {"mejor": (0, "Mejor que lo que pedía tu plan"), "cumplida": (1, "Sesión del plan cumplida"), "costo": (3, "Te costó llegar a lo pedido"),
             "corta": (3, "La sesión quedó corta"), "fuerte": (3, "Más fuerte de lo que pedía tu plan")}  # si no salió, el titular lo pone leccion.py
FAST_KINDS = ("umbral", "series", "ritmo", "cambios")


def plan_runs(a: Analysis) -> tuple[dict[int, ajustes.Followed], ajustes.Followed | None]:
    """Las salidas que fueron sesiones de tu plan de carrera, medidas contra lo pedido (ejecucion.py), y la próxima que falta."""
    plan = carrera.load(a)
    if plan is None:
        return {}, None
    seen = ajustes.follow(plan, a)
    coming = next((f for f in seen if not f.done and f.session.date > a.today.date and f.session.kind != "descanso"), None)
    return {f.run.activity_id: f for f in seen if f.run is not None}, coming


def _run(a: Analysis, x: ActivityMetrics, spikes: dict[int, insights.Spike], *, newest: bool,
         planned: ajustes.Followed | None = None, coming: ajustes.Followed | None = None) -> Review:
    day, today = date.fromisoformat(x.date), a.today.date
    km = (x.distance_m or 0.0) / 1000
    speed = (x.distance_m or 0.0) / x.duration_s if x.duration_s else 0.0
    aim = "fuerte" if planned is not None and planned.session.kind in FAST_KINDS else intent(x.name)
    race = next((name for when, name, _ in a.races if when == x.date), None)
    ease = insights.ease(a, x)
    way = ease.way if ease else ""
    spike = spikes.get(x.activity_id)
    easy = _soft(a, x) if aim == "suave" else None
    hard_s = sum(x.zones_s[3:]) if x.zones_s else 0.0
    records = semana.running_records(_until_day(a, x), day, day)

    improve = ""
    if race is not None:
        scale, headline, text = 1, "Carrera terminada", f"{race}: {fmt(km)} km en {insights.clock(x.duration_s or 0)}."
    elif aim == "suave" and easy is not None:
        share = f"{fmt(easy * 100, 0)}%"
        if easy >= EASY_OK:
            scale, headline = 1, "Suave, como tocaba"
            text = f"El {share} del tiempo fue con pulso suave: así sumas base sin cansarte de más."
        else:
            almost = easy >= EASY_ALMOST
            scale, headline = (2, "Casi toda suave") if almost else (3, "Más fuerte de lo que tocaba")
            text = f"Era una sesión suave y el {fmt((1 - easy) * 100, 0)}% del tiempo fue sobre tu pulso suave."
            improve = f"Baja el ritmo hasta poder conversar sin cortarte (bajo {soft_top(a, x)} pulsaciones)."
    elif aim == "fuerte":
        scale, headline = 1, "Trabajo fuerte hecho"
        text = (f"Estuviste {_minutes(hard_s)} en zonas 4 y 5." if hard_s >= 60 else
                "Tu pulso casi no llegó a zona 4: en tramos cortos es normal, porque demora en subir. Guíate por el ritmo.")
    elif way == "mejor":
        scale, headline, text = 0, "Corriste mejor que lo habitual", ""
    elif way == "peor":
        scale, headline, text = 3, "Te costó más que lo habitual", ""
    elif ease is not None:
        scale, headline, text = 1, "Una salida en tu nivel", ("Descontando el calor, corriste como sueles." if x.heat >= HEAT_SAID else
                                                              "Corriste al ritmo que sueles, con el pulso que sueles.")
    else:
        scale, headline, text = 1, "Salida hecha", "Todavía no hay con qué comparar tu pulso y tu ritmo de ese día."
    care = trote.cared(a, x) if race is None else None
    if care is not None:  # con caminata a propósito: ni tu ritmo ni tu pulso dicen cómo estás
        scale, headline, text = 1, "Hecha con cuidado", f"Trote y caminata para cuidar {care.name}: lo que importa es cuánto molestó."
    check = planned.check if planned is not None and race is None else None
    if check is not None:  # era una sesión de tu plan: se mide contra lo que pedía, no contra su nombre
        (scale, headline), text, improve = PLAN_HEAD[check.level], check.text, ""
        headline = "Suave, como convenía" if check.story == ejecucion.CARED else headline

    air = x.weather

    # lo mejor
    best = ""
    failed = check is not None and care is None and bool(check.missing or check.level in ("costo", "corta", "fuerte"))
    if records:
        best = ". ".join(records[:2]) + "."
        if not failed:  # si la sesión no salió, eso va primero; el récord se ve igual, más abajo
            scale, headline = min(scale, 0), "Nuevo récord" if len(records) == 1 else "Nuevos récords"
    elif ease is not None and way == "mejor" and aim != "fuerte":
        best = (f"Con el mismo pulso corriste {ease.said}{', descontando el calor' if x.heat >= HEAT_SAID else ''}."
                + ((" Una parte puede ser el terreno." if air else " Una parte puede ser el terreno o el clima.") if ease.pct >= EF_HUGE else ""))
    elif x.decoupling is not None and x.decoupling < DRIFT_HIGH:
        best = "Aguantaste bien el largo: tu pulso casi no se despegó del ritmo en la segunda mitad."
    elif spike is not None and spike.pct > 0 and spike.level is None:
        best = f"Tu salida más larga del mes, sin pasarte: {fmt(km)} km."

    # qué mejorar: una sola cosa, primero lo que más riesgo trae
    plan = (planned.session.km if planned is not None and not planned.session.hard else None) if planned is not None else planned_km(x.name) if aim != "fuerte" else None
    over = plan is not None and km >= plan * PLAN_EXTRA
    if spike is not None and spike.level is not None:
        extra = f"un {fmt(spike.pct, 0)}% más que tu salida más larga del mes"
        wanted = planned is not None and not over  # era lo que pedía tu plan: no te pasaste tú
        improve = (f"La sesión era de {fmt(plan, 0 if plan == int(plan) else 1)} km e hiciste {fmt(km)}, {extra}." if over and plan else
                   f"Fueron {fmt(km)} km, {extra}.") + (" Tómate suaves los próximos dos o tres días." if wanted else " Pasarse de un 10% de una vez se asocia a más lesiones.")
        scale = max(scale, 2 if spike.level == "pequeño" or wanted else 3)
        if not records and race is None and scale < 3 and not wanted:
            headline = f"{headline}, pero larga de más" if aim == "suave" and easy is not None else "Más larga de la cuenta"
    elif not improve and x.decoupling is not None and x.decoupling >= DRIFT_HIGH:
        improve = f"En la segunda mitad tu pulso subió un {fmt(x.decoupling, 0)}% respecto al ritmo. " + (
            "Parte más lento o toma agua antes: el calor también lo sube." if air is None else
            f"Hacía {air.said}, y el calor también lo sube: en un día así, parte más lento y toma agua antes." if air.warm else "Parte más lento o toma agua antes.")
    elif not improve and ease is not None and way == "peor" and aim != "fuerte":
        why = reasons(a, day)
        improve = (f"Con el mismo pulso fuiste {ease.said}{', y eso ya sin contar el calor' if x.heat >= HEAT_SAID else ''}. Puede ser "
                   + (f"porque {join_words(why[:2])}." if why else "por viento o cansancio." if air else "por calor, viento o cansancio.")
                   + " Si se repite en varias salidas, te falta descanso.")
    elif not improve and over and plan:
        improve = (f"La sesión era de {fmt(plan, 0 if plan == int(plan) else 1)} km e hiciste {fmt(km)}. Si sigues un plan, "
                   "esos kilómetros de más también cansan.")

    following = ""
    if newest:
        limit = insights.run_limit(a)
        if coming is not None:
            following = f"Lo que sigue en tu plan: {coming.session.name}, {day_label(coming.session.date, today)}."
        elif (rest := carrera.raced(a)) is not None and rest[0] == day:
            following = f"Hasta el {fmt_short(rest[1], today)}, descanso o trotes suaves y cortos: nada rápido."
        elif (now := trote.current(a)) is not None:
            following = f"En tu próxima salida: {trote.told(s)[0]}." if (s := trote.suggested(a, now)) else ""
        elif limit is not None:
            following = f"En tu próxima salida no pases de {limit.said} km: {'un 10%' if limit.more == '+10%' else 'medio kilómetro'} sobre tu más larga del mes."

    lesson = None
    if failed and planned is not None:  # qué pasó, por qué pudo ser y qué hacer, como lo diría quien te entrena
        whole = carrera.load(a)
        extra = f"Respeta los kilómetros: eran {fmt(plan, 0 if plan == int(plan) else 1)} e hiciste {fmt(km)}" if over and plan else ""
        extra = extra.removesuffix(",0")
        lesson = leccion.look(a, planned, newest=newest, plan=whole, extra=extra, change=ajustes.proposal(whole, a) if newest else None)
    if lesson is not None:
        scale, headline = max(scale, 2), lesson.title
        improve = "" if improve.startswith("Con el mismo pulso") else improve  # eso ya lo dice la lección

    week_start = insights.monday(day).isoformat()
    week = [y for y in insights.runs(a) if week_start <= y.date <= x.date]
    facts = [Fact("Sesión del plan", planned.session.name, ajustes_state(planned))] if planned is not None else []
    facts += [Fact("Distancia", f"{fmt(km, 2)} km", f"esa semana llevabas {fmt(sum(y.distance_m or 0 for y in week) / 1000)} km"),
             Fact("Tiempo", insights.clock(x.duration_s or 0))]
    ran = (x.distance_m or 0.0) / moving_s(x) if moving_s(x) else speed  # el mismo ritmo de «Por km»
    if speed:
        note = ""
        if 1000 / speed - 1000 / ran >= 5:
            note = f"con las pausas: {insights.pace(speed)}"
        elif x.gap_speed and abs(1000 / x.gap_speed - 1000 / speed) >= 5:
            note = f"sin los cerros: {insights.pace(x.gap_speed)}"
        facts.append(Fact("Ritmo", insights.pace(ran), note))
    facts += _pulse_fact(x)
    if ease is not None:
        facts.append(Fact("Eficiencia", f"{fmt(ease.pct, 1, signed=True)}%", "contra tus salidas de un largo parecido" if ease.alike else "contra tu nivel de esas semanas"))
    if x.decoupling is not None:
        facts.append(Fact("Desacople", f"{fmt(x.decoupling)}%", "bajo 5% es bueno"))
    facts += _load_fact(a, x, insights.is_run)
    if x.elev_gain:
        facts.append(Fact("Subida", f"{fmt(x.elev_gain, 0)} m"))
    if air is not None:
        facts.append(Fact("Temperatura", air.said, air.note))
    if x.cadence and x.cadence > 100:
        facts.append(Fact("Cadencia", f"{fmt(x.cadence, 0)}", "pasos por minuto"))
    stats = [Fact("Distancia", fmt(km), "km"), Fact("Tiempo", insights.clock(x.duration_s or 0))]
    if speed:
        stats.append(Fact("Ritmo", insights.pace(ran).split()[0], "/km"))
    return Review(key=str(x.activity_id), kind="correr", day=day, end=_end(x), title=clean_name(x.name) or "Correr",
                  stats=tuple(stats), scale=scale, headline=headline, text=text, best=best, improve=improve,
                  next=following, facts=tuple(facts), zones=x.zones_s, splits=x.splits, lesson=lesson,
                  air=calor.air(a, x, ran, check, compared=care is None and "mismo pulso" not in f"{text} {best} {improve}"),  # ya dicho arriba: no se repite
                  asked=check if check is not None and check.reps else None,
                  asked_kind=planned.session.kind if planned is not None else "",
                  record=_record(*records[0].split(": ", 1), len(records) - 1) if records else None)  # type: ignore[arg-type]


def run_reviews(a: Analysis, runs: Sequence[ActivityMetrics]) -> dict[int, Review]:
    """Lo mismo que dice «Cómo te fue», para las salidas que se piden aunque ya no estén entre tus últimas sesiones."""
    if not runs:
        return {}
    spikes, (planned, coming) = insights.spikes(a), plan_runs(a)
    last = max(insights.runs(a), key=lambda x: (x.date, x.start), default=None)
    return {x.activity_id: _run(a, x, spikes, newest=last is not None and x.activity_id == last.activity_id,
                                planned=planned.get(x.activity_id), coming=coming) for x in runs}


def ajustes_state(f: ajustes.Followed) -> str:
    return "la hiciste otro día" if f.state == "otro-dia" else ""


def clean_name(name: str) -> str:
    """El nombre sin la ciudad que Garmin pone adelante («Madrid - Rodaje 6 km» → «Rodaje 6 km») ni emojis."""
    text = re.sub(r"^[^\W\d_][^\W\d_ ]*(?: [^\W\d_]+){0,2} - (?=\S)", "", name)
    text = "".join(c for c in text if ord(c) < 0x2190 or 0x2E80 <= ord(c) < 0xD800)
    return re.sub(r"\s+", " ", text).strip(" -·•‍")


def _until_day(a: Analysis, x: ActivityMetrics) -> Analysis:
    """Solo hasta esa sesión: otra salida del mismo día no le quita su récord."""
    return replace(a, activities=[y for y in a.activities if (y.date, y.start) <= (x.date, x.start)])


def _end(x: ActivityMetrics) -> datetime:
    return datetime.fromisoformat(x.start or x.date) + timedelta(seconds=x.duration_s or 0)


# ------------------------------------------------------------------ el resto


def target_zone(name: str) -> int | None:
    """La zona que pide el nombre de la sesión: «Zona 2 (45')» → 2."""
    found = re.search(r"\b(?:zona|z) ?([1-5])\b", gym.plain(name))
    return int(found.group(1)) if found else None


def is_cardio(x: ActivityMetrics) -> bool:
    """Cardio que no es una salida con distancia ni fuerza: escaladora, bici, la cinta sin kilómetros…"""
    return not insights.is_strength(x) and not (insights.is_run(x) and x.distance_m)


def _cardio(a: Analysis, x: ActivityMetrics) -> Review:
    day = date.fromisoformat(x.date)
    target = target_zone(x.name)
    improve = ""
    if x.zones_s and target:
        inside, over = _share(x.zones_s, target, target), _share(x.zones_s, target + 1, 5)
        share = f"{fmt(inside * 100, 0)}%"
        if over >= ZONE_OVER:
            scale, headline = 3, f"Te pasaste de la zona {target}"
            text = f"El {fmt(over * 100, 0)}% del tiempo fue más fuerte que zona {target}."
            improve = f"Baja la intensidad{_ceiling(a, target)}: en zona {target} cuenta el tiempo, no la velocidad." if target <= 2 \
                else f"Baja un poco la intensidad{_ceiling(a, target)}."
        elif inside >= ZONE_IN:
            scale, headline, text = 1, f"Zona {target}, como tocaba", f"El {share} del tiempo estuviste en zona {target}."
        else:
            scale, headline = 2, f"Quedaste bajo la zona {target}"
            text = f"Solo el {share} del tiempo estuviste en zona {target}."
            floors = a.athlete.zone_floors
            # Garmin puede tener otras zonas para este deporte: si tu pulso medio ya pasaba esa cifra, no es la de esta sesión y no se dice
            known = len(floors) >= target and (x.avg_hr is None or x.avg_hr < floors[target - 1])
            improve = "Sube un poco la intensidad" + (f": tu zona {target} parte en {fmt(floors[target - 1], 0)} lpm." if known else ".")
    elif x.zones_s:
        easy, hard = _share(x.zones_s, 1, 2), _share(x.zones_s, 4, 5)
        scale = 1
        headline = "Cardio suave" if easy >= 0.75 else "Cardio fuerte" if hard >= 0.4 else "Cardio moderado"
        text = (f"El {fmt(easy * 100, 0)}% del tiempo fue en zonas 1 y 2." if easy >= 0.5 else
                f"Estuviste {_minutes(sum(x.zones_s[3:]))} en zonas 4 y 5." if hard >= 0.4 else
                f"El {fmt(_share(x.zones_s, 3, 5) * 100, 0)}% del tiempo fue en zona 3 o más.")
    else:
        scale, headline, text = 2, "Cardio hecho", "Sin datos de pulso no puedo decir qué tan fuerte fue."
    facts = [Fact("Duración", _minutes(x.duration_s))]
    last = next((y for y in reversed(a.activities) if (y.date, y.start) < (x.date, x.start) and y.name == x.name
                 and y.type_key == x.type_key), None)
    if last is not None and last.avg_hr and x.avg_hr:
        facts.append(Fact("Pulso medio", f"{fmt(x.avg_hr, 0)} lpm", f"la vez anterior: {fmt(last.avg_hr, 0)}"))
    else:
        facts += _pulse_fact(x)
    if x.distance_m and x.distance_m >= 100:
        facts.append(Fact("Distancia", f"{fmt(x.distance_m / 1000, 2)} km"))
    if x.elev_gain:
        facts.append(Fact("Subida", f"{fmt(x.elev_gain, 0)} m"))
    facts += _load_fact(a, x, lambda y: not insights.is_run(y) and not insights.is_strength(y))
    start = insights.monday(day).isoformat()
    week = [y for y in a.activities if start <= y.date <= x.date and not insights.is_strength(y) and not insights.is_run(y)]
    facts.append(Fact("Cardio esa semana", _minutes(sum(y.duration_s or 0 for y in week)), _plural(len(week), "sesión", "sesiones")))
    stats = [_long(x.duration_s)] + ([Fact("Pulso medio", fmt(x.avg_hr, 0), "lpm")] if x.avg_hr else [])
    if x.zones_s and target:
        stats.append(Fact(f"En zona {target}", fmt(_share(x.zones_s, target, target) * 100, 0), "%"))
    elif x.distance_m and x.distance_m >= 100:
        stats.append(Fact("Distancia", fmt(x.distance_m / 1000), "km"))
    return Review(key=str(x.activity_id), kind="cardio", day=day, end=_end(x), title=clean_name(x.name) or "Cardio",
                  stats=tuple(stats), scale=scale, headline=headline, text=text, improve=improve,
                  facts=tuple(facts), zones=x.zones_s)


def _watch_strength(a: Analysis, x: ActivityMetrics) -> Review:
    """Fuerza sin series anotadas: el reloj solo sabe cuánto duró y tu pulso."""
    day = date.fromisoformat(x.date)
    since = (day - timedelta(days=USUAL_DAYS)).isoformat()
    usual = [y.duration_s for y in a.activities if since <= y.date < x.date and insights.is_strength(y) and y.duration_s]
    start = insights.monday(day).isoformat()
    n = sum(1 for y in a.activities if start <= y.date and (y.date, y.start) <= (x.date, x.start) and insights.is_strength(y))
    text = f"Es tu {_ordinal(n)} sesión de fuerza de la semana."
    text += (" Esta no aparece en Hevy: sin tus series, solo puedo contar el tiempo y el pulso." if a.gym else "")
    facts = [Fact("Duración", _minutes(x.duration_s), f"tu promedio: {_minutes(mean(usual))}" if len(usual) >= 3 else "")]
    facts += _pulse_fact(x) + _load_fact(a, x, insights.is_strength)
    return Review(key=str(x.activity_id), kind="fuerza", day=day, end=_end(x), title=clean_name(x.name) or "Fuerza",
                  stats=(_long(x.duration_s), *([Fact("Pulso medio", fmt(x.avg_hr, 0), "lpm")] if x.avg_hr else []),
                         Fact("De la semana", f"{n}ª")),
                  scale=1, headline="Fuerza hecha", text=text, facts=tuple(facts), zones=x.zones_s)


def _ordinal(n: int) -> str:
    names = ("primera", "segunda", "tercera", "cuarta", "quinta", "sexta", "séptima")
    return names[n - 1] if 1 <= n <= len(names) else f"{n}.ª"


def _rank(x: ActivityMetrics) -> int:
    """En un mismo día va primero lo que más tiene que contar: tus series o una salida a correr."""
    return 0 if x.gym is not None or insights.is_run(x) else 1 if not insights.is_strength(x) else 2


def reviews(a: Analysis, count: int = SHOWN) -> list[Review]:
    """Tus últimos entrenamientos revisados, del más nuevo al más antiguo."""
    real = [x for x in a.activities if x.gym is not None or (x.duration_s or 0) >= MIN_MINUTES * 60]
    real = [x for x in real if x.gym is None or x.gym.working_sets or (x.duration_s or 0) >= MIN_MINUTES * 60]
    real.sort(key=lambda x: (x.date, -_rank(x), x.start), reverse=True)
    shown = real[:count]
    if not shown:
        return []
    by_id = {w.workout_id: w for w in a.gym}
    upcoming = {p.key: p for p in avance.plans(a)} if any(x.gym for x in shown) else {}
    upcoming.update({x.plan.key: x.plan for x in programa.suggestions(a)} if upcoming else {})
    spikes = insights.spikes(a)
    last_gym = max((w.start for w in a.gym if w.working_sets), default=None)
    last_run = next((x.activity_id for x in real if insights.is_run(x)), None)
    planned, coming = plan_runs(a) if any(insights.is_run(x) for x in shown) else ({}, None)
    out = []
    for x in shown:
        w = by_id.get(x.gym.workout_id) if x.gym else None
        if w is not None and w.working_sets:
            out.append(_gym(a, x, w, upcoming=upcoming, newest=w.start == last_gym))
        elif insights.is_run(x) and x.distance_m:
            out.append(_run(a, x, spikes, newest=x.activity_id == last_run, planned=planned.get(x.activity_id), coming=coming))
        elif insights.is_strength(x) and x.gym is None:
            out.append(_watch_strength(a, x))
        else:
            out.append(_cardio(a, x))
    return out
