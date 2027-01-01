# Escrito por Matías Hernán
"""El resumen de cada semana: qué mejoró, qué faltó, tus récords y un solo consejo.

Semanas de lunes a domingo, ya cerradas (el domingo, también la que termina hoy). Cada una se compara con el promedio de
tus 4 semanas anteriores, y solo se nombra lo que cambió lo suficiente para importar.

Lo que hiciste se mira contra lo que Pulsar te pidió (``Asked``), y no solo contra tu promedio: si las rutinas las arma él, nunca te pide sumar series a
mano; si seguiste tu plan de carrera, correr menos esa semana era lo que tocaba; y en una semana de descarga, con un resfrío o con una zona en
reposo, hacer menos no es algo que faltó.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean

from . import ajustes, avance, carrera, gym, horarios, insights, molestia, programa, progresion, resfrio, senales
from .analysis import Analysis, Wellness
from .formats import clock_words, duration, fmt, fmt_short, join_words

WEEKS = 12  # cuántas se pueden revisar
USUAL_WEEKS = 4
MAX_LINES = 4
MAX_RECORDS = 3

SLEEP_STEP_H = 20 / 60  # cambios más chicos que estos no se nombran
HRV_STEP = 0.07
RHR_STEP = 2.0
MIN_NIGHTS = 4
MIN_SESSIONS = 4  # veces que ya hiciste un ejercicio en esa rutina para que superarte sea un récord
RECORD_GAIN = 1.005
MIN_RUNS = 5
LOAD_JUMP = 1.3  # carga de la semana contra tu promedio
RAMP_HIGH = 10.0  # % que sube el Fitness en 7 días
SHORT_OF_SLEEP_H = insights.SLEEP_SHORT_H

BIG = ("pecho", "espalda", "hombros", "cuadriceps", "isquios", "gluteos", "biceps", "triceps")
DISTANCES = {1000: "1 km", 1609: "1 milla", 5000: "5 km", 10000: "10 km", 21098: "media maratón", 42195: "maratón"}


@dataclass(frozen=True)
class Fact:
    label: str
    value: str
    usual: str  # «tu promedio: 4» o ""


@dataclass(frozen=True)
class Week:
    start: date
    end: date
    open: bool  # termina hoy: todavía puede cambiar
    facts: tuple[Fact, ...]
    better: tuple[str, ...]
    missing: tuple[str, ...]
    records: tuple[str, ...]
    more_records: int
    advice_key: str
    advice: str
    repeated: bool = False  # el mismo consejo de la semana anterior


@dataclass(frozen=True)
class Asked:
    """Lo que Pulsar te pidió esa semana."""

    pulsar: bool = False  # tus rutinas las arma Pulsar
    routines: tuple[int, int, tuple[str, ...]] | None = None  # (las que hiciste, las de tu plan, las que quedaron sin hacer); None: tu plan partió después
    runs: tuple[int, int] | None = None  # (las que hiciste, las de tu plan de carrera)
    eased: bool = False  # era tu semana de descarga, estabas resfriado o una zona descansaba
    cared: frozenset[str] = frozenset()  # los músculos que estabas cuidando
    raced: date | None = None  # esa semana corriste la carrera de tu plan: hasta cuándo te recuperas de ella

    @property
    def plan(self) -> bool:
        """¿Había un plan que decía cuánto hacer?"""
        return self.pulsar or self.runs is not None

    @property
    def met(self) -> bool:
        """¿Hiciste todo lo que traía?"""
        found = [x[:2] for x in (self.routines, self.runs) if x]
        return bool(found) and all(n >= of for n, of in found)


def asked(a: Analysis, start: date, end: date, followed: Sequence[ajustes.Followed]) -> Asked:
    plan, routines = programa.programs(a), None
    if plan and plan[0].start <= start:
        index = {key: i for p in plan for i, key in enumerate(p.keys)}
        mine = [index[key] for w in a.gym if start.isoformat() <= w.date <= end.isoformat() and (key := progresion.routine_key(w.title)) in index]
        routines = (len(mine), len(plan[0].names), tuple(n for i, n in enumerate(plan[0].names) if i not in mine)) if mine else None
    runs = [f for f in followed if start <= f.session.date <= end and f.session.km and not f.excused]
    aches = molestia.during(a, start, end)
    eased = (start in avance.deload_weeks(a.program, a.today.date) or resfrio.between(a.ache, start, end)
             or any(x.step_on(d) == 0 for x in aches for d in _days(max(start, x.start), min(end, x.end or end))))
    return Asked(bool(plan), routines, (sum(f.done for f in runs), len(runs)) if runs else None, eased, frozenset(g for x in aches for g in x.info.groups),
                 next((carrera.rested_on(f.session.date, f.session.km) for f in runs if f.done and f.session.kind == "carrera"), None))


def _days(start: date, end: date) -> list[date]:
    return [start + timedelta(days=k) for k in range((end - start).days + 1)]


def _avg(a: Analysis, start: date, end: date, read: Callable[[Wellness], float | None], least: int) -> float | None:
    values = [v for d in _days(start, end) if (w := a.wellness.get(d.isoformat())) and (v := read(w)) is not None]
    return mean(values) if len(values) >= least else None


def _count(a: Analysis, start: date, end: date, what: Callable[[object], bool] = lambda x: True) -> int:
    return sum(1 for x in a.activities if start.isoformat() <= x.date <= end.isoformat() and what(x))


def _km(a: Analysis, start: date, end: date) -> float:
    return sum(x.distance_m or 0.0 for x in a.activities
               if insights.is_run(x) and start.isoformat() <= x.date <= end.isoformat()) / 1000


def _load(a: Analysis, start: date, end: date) -> float:
    return sum(d.load for d in a.days if start <= d.date <= end)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _number(value: float) -> str:
    return fmt(value, 1 if value % 1 and value < 10 else 0)


def _muscle(key: str) -> str:
    return gym.GROUP_LABELS[key].lower()


# ------------------------------------------------------------------ récords


@dataclass(frozen=True)
class Record:
    """Un ejercicio en que tu mejor serie superó a todas las que habías hecho en ese gimnasio."""

    exercise: str
    sets: str  # «85 kg × 12 (antes, 80 kg × 12)»
    place: str  # el gimnasio, si el nombre de la rutina lo dice
    gain: float


def strength_records(h: progresion.History, start: date, end: date) -> list[Record]:
    """Tus récords de esos días, del mayor al menor. Cada gimnasio se compara solo consigo mismo."""
    found: dict[str, Record] = {}
    known = set(h.gyms.values())
    for key in h.exercises:
        for place, sessions in h.by_gym(key).items():
            before = [x for x in sessions if x.day < start]
            now = [x for x in sessions if start <= x.day <= end]
            if not now or len(before) < MIN_SESSIONS:
                continue
            if progresion._kind([s for x in sessions for s in x.sets], h.names[key]) != "peso":
                continue
            old = max(((v, s) for x in before for s in x.sets if (v := _at_least(s))), key=lambda p: p[0], default=None)
            new = max(((v, s) for x in now for s in x.sets if (v := gym.e1rm(s))), key=lambda p: p[0], default=None)
            if old is None or new is None or new[0] < old[0] * RECORD_GAIN or not any(gym.e1rm(s) for x in before for s in x.sets):
                continue  # si antes solo había series larguísimas y livianas, no hay con qué comparar
            gain = new[0] / old[0]
            if key not in found or gain > found[key].gain:
                found[key] = Record(h.names[key], f"{_set(_most(now, new[1]))} (antes, {_set(_most(before, old[1]))})",
                                    place if place in known else "", gain)
    return sorted(found.values(), key=lambda r: -r.gain)


def _at_least(s: gym.GymSet) -> float | None:
    """La fuerza que esa serie ya demostró. Una de más de 12 repeticiones no estima el 1RM, pero al menos hiciste 12: sin contarla, 77 kg × 12 salía como récord
    después de 77 kg × 15."""
    return gym.e1rm(s if (s.reps or 0) <= gym.E1RM_MAX_REPS else replace(s, reps=gym.E1RM_MAX_REPS))


def _most(sessions: Sequence[progresion.Session], best: gym.GymSet) -> gym.GymSet:
    """La serie con más repeticiones con ese peso: el 1RM se estima solo con series cortas, pero tú recuerdas la mejor."""
    return max((s for x in sessions for s in x.sets if s.weight_kg == best.weight_kg), key=lambda s: s.reps or 0)


def _set(s: gym.GymSet) -> str:
    return f"{gym.kg(s.weight_kg or 0)} kg × {fmt(s.reps, 0)}".replace(" ", "\u00a0")  # que no se corte entre líneas


def _clock(seconds: float) -> str:
    total = round(seconds)
    hours, rest = divmod(total, 3600)
    minutes, sec = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"


def running_records(a: Analysis, start: date, end: date) -> list[str]:
    """Tu salida más larga y tus mejores tiempos desde que Pulsar tiene tus datos."""
    runs = [x for x in a.activities if insights.is_run(x) and x.distance_m]
    before = [x for x in runs if x.date < start.isoformat()]
    now = [x for x in runs if start.isoformat() <= x.date <= end.isoformat()]
    if not now or len(before) < MIN_RUNS:
        return []
    out = []
    longest, old = max(x.distance_m or 0 for x in now), max(x.distance_m or 0 for x in before)
    if longest > old * 1.01:
        out.append(f"Tu salida más larga: {fmt(longest / 1000)} km (antes, {fmt(old / 1000)} km)")
    for meters, label in DISTANCES.items():
        times = [[t for x in group for m, t in x.best if round(m) == meters] for group in (before, now)]
        if len(times[0]) >= MIN_RUNS and times[1] and min(times[1]) < min(times[0]) - 1:
            out.append(f"Tus {label} más rápidos: {_clock(min(times[1]))} (antes, {_clock(min(times[0]))})"
                       if label[0].isdigit() else
                       f"Tu {label} más rápida: {_clock(min(times[1]))} (antes, {_clock(min(times[0]))})")
    return out


# ------------------------------------------------------------------ la semana


def _review(a: Analysis, h: progresion.History, start: date, followed: Sequence[ajustes.Followed] = ()) -> Week:
    end = start + timedelta(days=6)
    plan = asked(a, start, end, followed)
    first = a.days[0].date
    weeks = [start - timedelta(weeks=k) for k in range(1, USUAL_WEEKS + 1) if start - timedelta(weeks=k) >= first]
    prior_start, prior_end = (min(weeks), start - timedelta(days=1)) if len(weeks) >= 2 else (None, None)
    who = insights.focus(a)
    better: list[str] = []
    missing: list[str] = []
    facts: list[Fact] = []

    def usual(measure: Callable[[date, date], float]) -> float | None:
        return mean(measure(w, w + timedelta(days=6)) for w in weeks) if prior_start else None

    def fact(label: str, value: str, before: float | None, text: Callable[[float], str]) -> None:
        facts.append(Fact(label, value, f"promedio {text(before)}" if before is not None else ""))

    # entrenamiento
    sessions, sessions_usual = _count(a, start, end), usual(lambda s, e: _count(a, s, e))
    fact("Entrenamientos", str(sessions), sessions_usual, lambda v: fmt(v, 1 if v % 1 else 0))
    total, total_usual = _load(a, start, end), usual(lambda s, e: _load(a, s, e))
    if sessions_usual and sessions_usual >= 2:
        if sessions <= sessions_usual * 0.6 and not plan.eased and not plan.met:
            missing.append(f"Entrenaste {_plural(sessions, 'vez', 'veces')}; tu promedio es {_number(sessions_usual)}."
                           if sessions else f"No entrenaste; tu promedio es {_number(sessions_usual)} veces.")
        elif sessions >= sessions_usual + 1:
            better.append(f"Entrenaste {sessions} veces; tu promedio es {_number(sessions_usual)}.")
    if plan.runs and plan.runs[0] >= plan.runs[1]:
        better.append(f"Hiciste {_all(plan.runs[1], 'la salida', 'salidas')} de tu plan.")
    elif plan.runs and not plan.eased:
        missing.append(f"Hiciste {plan.runs[0]} de las {plan.runs[1]} salidas de tu plan.")

    # gimnasio
    groups: dict[str, float] = {}
    short: list[tuple[str, float]] = []
    trend = None
    if a.gym:
        hard, hard_usual = gym.hard_sets(a.gym, start, end), usual(lambda s, e: gym.hard_sets(a.gym, s, e))
        fact("Series duras", str(hard), hard_usual, lambda v: fmt(v, 0))
        groups = gym.group_sets(a.gym, start, end)
        before = ({k: v / len(weeks) for k, v in gym.group_sets(a.gym, prior_start, prior_end).items()}
                  if prior_start and prior_end else {})
        trend = avance.strength(a, end)
        if trend is not None and trend.way == progresion.UP:
            better.insert(0, f"Estás más fuerte: {fmt(trend.change, 1, signed=True)}% en 6 semanas.")
        elif trend is not None and trend.way == progresion.DOWN:
            missing.append(f"Tu fuerza bajó un {fmt(-trend.change, 1)}% en 6 semanas.")
        if plan.routines and plan.routines[0] >= plan.routines[1]:
            better.append(f"Hiciste {_all(plan.routines[1], 'la rutina', 'rutinas')} de tu plan.")
        elif plan.routines and not plan.eased:
            n, of, left = plan.routines
            missing.append(f"Hiciste {n} de las {of} rutinas de tu plan" + (f": {'faltó' if len(left) == 1 else 'faltaron'} {join_words(list(left))}." if len(left) <= of - n else "."))
        goals = {k: goal for k, goal in avance.goals(a).items() if k in BIG and goal}  # los que no te interesan no cuentan
        reached = [k for k, goal in goals.items() if groups.get(k, 0) >= goal - 0.5 and before.get(k, 99) < goal - 0.5]
        if reached:
            better.append(f"{join_words([gym.GROUP_LABELS[reached[0]], *map(_muscle, reached[1:])])} "
                          f"{'llegó' if len(reached) == 1 and reached[0] not in gym.PLURAL else 'llegaron'} a "
                          "su meta de series.")
        if (hard or hard_usual) and not plan.pulsar and not plan.eased:  # con las rutinas de Pulsar, las series ya van en ellas: lo que cabe en tu tiempo
            short = sorted(((k, groups.get(k, 0.0)) for k, goal in goals.items() if groups.get(k, 0.0) < goal - 0.5 and k not in plan.cared),
                           key=lambda p: p[1] / goals[p[0]])
        if short:
            names = [f"{_muscle(k)} ({_number(v)})" for k, v in short[:3]]
            rest = len(short) - len(names)
            listed = ", ".join(names) + f" y {rest} más" if rest else join_words(names)
            missing.append(f"Bajo su meta de series: {listed}.")

    # correr
    if who.runner or _km(a, start, end) >= 1:
        km, km_usual = _km(a, start, end), usual(lambda s, e: _km(a, s, e))
        fact("Corriendo", f"{_number(round(km, 1))} km", km_usual, lambda v: f"{_number(round(v, 1))} km")
        last = a.day(min(end, a.today.date))
        if who.runner and last is not None and insights.running_change(a, last) > 0 and km >= 1:
            better.append("Corres más rápido con el mismo pulso que hace unas semanas.")

    # sueño y recuperación
    slept = _avg(a, start, end, lambda w: w.sleep_h, MIN_NIGHTS)
    slept_usual = _avg(a, prior_start, prior_end, lambda w: w.sleep_h, 10) if prior_start and prior_end else None
    if slept is not None:
        fact("Sueño por noche", _hours(slept), slept_usual, _hours)
    lacking = _avg(a, start, end, lambda w: w.sleep_need_h - w.sleep_h if w.sleep_need_h and w.sleep_h else None, MIN_NIGHTS)
    short_of_sleep = lacking is not None and lacking >= SHORT_OF_SLEEP_H
    worse_sleep = short_of_sleep  # sin tu promedio, se compara con lo que Garmin dice que necesitas
    if slept is not None and slept_usual is not None:  # con él, solo es noticia si dormiste menos que de costumbre
        worse_sleep = slept_usual - slept >= SLEEP_STEP_H
        if worse_sleep:
            missing.insert(0, f"Dormiste {duration(slept_usual - slept)} menos por noche que tu promedio.")
        elif slept - slept_usual >= SLEEP_STEP_H:
            better.append(f"Dormiste {duration(slept - slept_usual)} más por noche que tu promedio.")
    elif worse_sleep:
        missing.insert(0, f"Te faltó dormir {duration(lacking or 0)} por noche.")
    if prior_start and prior_end:
        hrv, hrv_usual = _avg(a, start, end, lambda w: w.hrv, MIN_NIGHTS), _avg(a, prior_start, prior_end, lambda w: w.hrv, 10)
        rhr = _avg(a, start, end, lambda w: w.resting_hr, MIN_NIGHTS)
        rhr_usual = _avg(a, prior_start, prior_end, lambda w: w.resting_hr, 10)
        if hrv and hrv_usual and abs(hrv / hrv_usual - 1) >= HRV_STEP:
            up = hrv > hrv_usual
            (better if up else missing).append(
                f"Tu VFC {'subió' if up else 'bajó'} de {fmt(hrv_usual, 0)} a {fmt(hrv, 0)} ms"
                + (": buena señal de recuperación." if up else ": te recuperaste menos."))
        if rhr and rhr_usual and abs(rhr - rhr_usual) >= RHR_STEP:
            down = rhr < rhr_usual
            (better if down else missing).append(
                f"Tu pulso en reposo {'bajó' if down else 'subió'} de {fmt(rhr_usual, 0)} a {fmt(rhr, 0)} lpm.")

    several = len(set(h.gyms.values())) > 1  # con un solo gimnasio, nombrarlo sobra
    records = [f"{r.exercise}{f' en {r.place}' if several and r.place else ''}: {r.sets}" for r in strength_records(h, start, end)]
    records = running_records(a, start, end) + records
    key, advice = _advice(a, start, end, short_of_sleep=short_of_sleep, worse_sleep=worse_sleep, total=total, total_usual=total_usual, sessions=sessions,
                          sessions_usual=sessions_usual, short=short, trend=trend, plan=plan)
    return Week(start, end, end >= a.today.date, tuple(facts), tuple(better[:MAX_LINES]), tuple(missing[:MAX_LINES]),
                tuple(records[:MAX_RECORDS]), max(len(records) - MAX_RECORDS, 0), key, advice)


def _all(n: int, one: str, many: str) -> str:
    return f"las {n} {many}" if n > 1 else one


def _hours(h: float) -> str:
    hours, minutes = divmod(round(h * 60), 60)
    return f"{hours} h {minutes:02d}"


def _advice(a: Analysis, start: date, end: date, *, short_of_sleep: bool, worse_sleep: bool, total: float,
            total_usual: float | None, sessions: int, sessions_usual: float | None, short: Sequence[tuple[str, float]],
            trend: progresion.Strength | None, plan: Asked) -> tuple[str, str]:
    """Una sola cosa, la que más te ayudaría: primero el cuerpo, después la carga, después los detalles."""
    last = a.day(min(end, a.today.date))
    if any((c := senales.check(a, end - timedelta(days=k))) is not None and c.alert for k in range(2)):
        return "cuerpo", ("Parte la semana suave: varias señales de tu cuerpo se salieron de lo tuyo a la vez. Vuelve a lo "
                          "normal cuando tu pulso en reposo y tu VFC vuelvan a su nivel.")
    if plan.raced:
        return "carrera", f"Corriste tu carrera: hasta el {fmt_short(plan.raced, end)}, solo descanso o trotes suaves y cortos, nada rápido."
    if (total_usual and total >= total_usual * LOAD_JUMP and last is not None and last.ramp is not None
            and last.ramp > RAMP_HIGH):
        then = ("Parte la próxima con 2 o 3 días tranquilos y no subas más" if last.fatigue == "sobrecarga" and plan.runs is None else  # lo mismo que dice «Hoy»
                f"La próxima {'haz solo lo que trae tu plan, sin sumar nada' if plan.plan else 'repite lo mismo, sin subir más'}")
        return "carga", (f"Esta semana hiciste un {fmt((total / total_usual - 1) * 100, 0)}% más de carga que tu promedio. "
                         f"{then}: el cuerpo necesita unos días para asimilarlo.")
    regular = horarios.regularity(a, end)
    bed = f" Sueles dormirte cerca de {clock_words(regular.bed[1], 5)}." if regular else ""
    to_bed = "sueno", f"Acuéstate 30 minutos antes, todos los días de la semana.{bed} Es lo que más te ayudaría a recuperarte."
    if short_of_sleep and worse_sleep:
        return to_bed
    if plan.runs and plan.runs[1] - plan.runs[0] >= 2 and not plan.eased:
        return "plan", "No recuperes las salidas que faltaron: sigue con las que vienen en tu plan."
    if sessions_usual and sessions_usual >= 2 and sessions <= sessions_usual * 0.6 and not plan.eased and not plan.met:
        return "constancia", (f"Vuelve a tus {fmt(sessions_usual, 0)} entrenamientos de siempre. Si fue una semana de "
                              "descanso a propósito, ignora este consejo.")
    if regular is not None and regular.irregular:
        return "horarios", horarios.advice(regular)
    if short:
        key, _ = short[0]
        return "series", (f"A tus {_muscle(key)} les" if key in gym.PLURAL else f"A tu {_muscle(key)} le") + " faltan series. Si tu próxima sesión ya trae de más, haz esas; si no, suma 2."
    if plan.routines and plan.routines[1] - plan.routines[0] >= 2 and not plan.eased:
        return "series", f"Haz {_all(plan.routines[1], 'la rutina', 'rutinas')} de tu plan: con eso cada músculo recibe sus series, sin sumar nada a mano."
    if trend is not None and trend.way == progresion.DOWN and not plan.eased:
        return "fuerza", "Tu fuerza viene bajando, y suele ser cansancio: esta semana no sumes series y duerme un poco más."
    if trend is not None and trend.way == progresion.SAME and not plan.eased and not avance.resting(a):
        return "fuerza", "Tu fuerza se mantiene: busca una repetición más por serie antes de subir el peso. Tu próxima sesión ya lo trae calculado."
    if short_of_sleep:  # dormir corto como siempre: vale la pena decirlo, pero después de todo lo demás
        return to_bed
    return "seguir", f"Vas bien: la próxima semana {'haz lo que trae tu plan' if plan.plan else 'repite lo mismo que esta'}."


def last_data(a: Analysis) -> date:
    """El último día del que llegó algo: del reloj, de una actividad o de Hevy."""
    days = [day for day, w in a.wellness.items() if w.resting_hr is not None or w.sleep_h is not None]
    days += [x.date for x in a.activities] + [w.date for w in a.gym[-1:]]
    return date.fromisoformat(max(days)) if days else a.days[0].date


def starts(a: Analysis) -> list[date]:
    """Los lunes de las semanas que se pueden revisar, de la más nueva a la más antigua."""
    today = a.today.date
    known = last_data(a) + timedelta(days=1)  # sin actualizar, a la última semana le faltarían días: se deja fuera
    monday = insights.monday(today)
    newest = monday if today.weekday() == 6 else monday - timedelta(weeks=1)
    found = [newest - timedelta(weeks=k) for k in range(WEEKS)]
    return [s for s in found if s >= a.days[0].date and s + timedelta(days=6) <= known
            and (_count(a, s, s + timedelta(days=6)) or _avg(a, s, s + timedelta(days=6), lambda w: w.sleep_h, 1))]


def weeks(a: Analysis) -> list[Week]:
    """El resumen de tus últimas semanas, de la más nueva a la más antigua."""
    h, race = progresion.history(a.gym, a.same_gear), carrera.load(a)
    followed = ajustes.follow(race, a) if race else []
    found = [_review(a, h, s, followed) for s in starts(a)]
    return [replace(w, repeated=w.advice_key not in ("seguir", "cuerpo") and i + 1 < len(found)
                    and found[i + 1].end == w.start - timedelta(days=1) and found[i + 1].advice_key == w.advice_key)
            for i, w in enumerate(found)]
