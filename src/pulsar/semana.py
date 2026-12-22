# Escrito por Matías Hernán
"""El resumen de cada semana: qué mejoró, qué faltó, tus récords y un solo consejo.

Semanas de lunes a domingo, ya cerradas (el domingo, también la que termina hoy). Cada una se compara con el promedio de
tus 4 semanas anteriores, y solo se nombra lo que cambió lo suficiente para importar.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean

from . import avance, gym, horarios, insights, progresion, senales
from .analysis import Analysis, Wellness
from .formats import clock_words, duration, fmt, join_words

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
            old = max(((v, s) for x in before for s in x.sets if (v := gym.e1rm(s))), key=lambda p: p[0], default=None)
            new = max(((v, s) for x in now for s in x.sets if (v := gym.e1rm(s))), key=lambda p: p[0], default=None)
            if old is None or new is None or new[0] < old[0] * RECORD_GAIN:
                continue
            gain = new[0] / old[0]
            if key not in found or gain > found[key].gain:
                found[key] = Record(h.names[key], f"{_set(_most(now, new[1]))} (antes, {_set(_most(before, old[1]))})",
                                    place if place in known else "", gain)
    return sorted(found.values(), key=lambda r: -r.gain)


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


def _review(a: Analysis, h: progresion.History, start: date) -> Week:
    end = start + timedelta(days=6)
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
        if sessions <= sessions_usual * 0.6:
            missing.append(f"Entrenaste {_plural(sessions, 'vez', 'veces')}; tu promedio es {_number(sessions_usual)}."
                           if sessions else f"No entrenaste; tu promedio es {_number(sessions_usual)} veces.")
        elif sessions >= sessions_usual + 1:
            better.append(f"Entrenaste {sessions} veces; tu promedio es {_number(sessions_usual)}.")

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
        trend = progresion.strength(a.gym, end, a.same_gear)
        if trend is not None and trend.change >= progresion.STRENGTH_STEP:
            better.insert(0, f"Estás más fuerte: {fmt(trend.change, 1, signed=True)}% en 6 semanas.")
        elif trend is not None and trend.change <= -progresion.STRENGTH_STEP:
            missing.append(f"Tu fuerza bajó un {fmt(-trend.change, 1)}% en 6 semanas.")
        goals = {k: goal for k, goal in avance.goals(a).items() if k in BIG and goal}  # los que no te interesan no cuentan
        reached = [k for k, goal in goals.items() if groups.get(k, 0) >= goal - 0.5 and before.get(k, 99) < goal - 0.5]
        if reached:
            better.append(f"{join_words([gym.GROUP_LABELS[reached[0]], *map(_muscle, reached[1:])])} "
                          f"{'llegó' if len(reached) == 1 and reached[0] not in gym.PLURAL else 'llegaron'} a "
                          "su meta de series.")
        if hard or hard_usual:
            short = sorted(((k, groups.get(k, 0.0)) for k, goal in goals.items() if groups.get(k, 0.0) < goal - 0.5),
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
        if who.runner and last is not None and last.trend is not None and last.trend >= 0.1 and km >= 1:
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
                          sessions_usual=sessions_usual, short=short, trend=trend)
    return Week(start, end, end >= a.today.date, tuple(facts), tuple(better[:MAX_LINES]), tuple(missing[:MAX_LINES]),
                tuple(records[:MAX_RECORDS]), max(len(records) - MAX_RECORDS, 0), key, advice)


def _hours(h: float) -> str:
    hours, minutes = divmod(round(h * 60), 60)
    return f"{hours} h {minutes:02d}"


def _advice(a: Analysis, start: date, end: date, *, short_of_sleep: bool, worse_sleep: bool, total: float,
            total_usual: float | None, sessions: int, sessions_usual: float | None, short: Sequence[tuple[str, float]],
            trend: progresion.Strength | None) -> tuple[str, str]:
    """Una sola cosa, la que más te ayudaría: primero el cuerpo, después la carga, después los detalles."""
    last = a.day(min(end, a.today.date))
    if any((c := senales.check(a, end - timedelta(days=k))) is not None and c.alert for k in range(2)):
        return "cuerpo", ("Parte la semana suave: varias señales de tu cuerpo se salieron de lo tuyo a la vez. Vuelve a lo "
                          "normal cuando tu pulso en reposo y tu VFC vuelvan a su nivel.")
    if (total_usual and total >= total_usual * LOAD_JUMP and last is not None and last.ramp is not None
            and last.ramp > RAMP_HIGH):
        return "carga", (f"Esta semana hiciste un {fmt((total / total_usual - 1) * 100, 0)}% más de carga que tu promedio. "
                         "La próxima repite lo mismo, sin subir más: el cuerpo necesita unos días para asimilarlo.")
    regular = horarios.regularity(a, end)
    bed = f" Sueles dormirte cerca de {clock_words(regular.bed[1], 5)}." if regular else ""
    to_bed = "sueno", f"Acuéstate 30 minutos antes, todos los días de la semana.{bed} Es lo que más te ayudaría a recuperarte."
    if short_of_sleep and worse_sleep:
        return to_bed
    if sessions_usual and sessions_usual >= 2 and sessions <= sessions_usual * 0.6:
        return "constancia", (f"Vuelve a tus {fmt(sessions_usual, 0)} entrenamientos de siempre. Si fue una semana de "
                              "descanso a propósito, ignora este consejo.")
    if regular is not None and regular.irregular:
        return "horarios", horarios.advice(regular)
    if short:
        key, _ = short[0]
        return "series", (f"Suma 2 series de {_muscle(key)} en la sesión en que ya los trabajas."
                          if key in gym.PLURAL else f"Suma 2 series de {_muscle(key)} en la sesión en que ya entrenas esa zona.")
    if trend is not None and trend.change < progresion.STRENGTH_STEP:
        return "fuerza", ("Tu fuerza está estable: busca 1 repetición más por serie antes de subir el peso. «Tu próxima "
                          "sesión» ya te lo calcula.")
    if short_of_sleep:  # dormir corto como siempre: vale la pena decirlo, pero después de todo lo demás
        return to_bed
    return "seguir", "Vas bien: repite la próxima semana lo mismo que esta."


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
    h = progresion.history(a.gym, a.same_gear)
    found = [_review(a, h, s) for s in starts(a)]
    return [replace(w, repeated=w.advice_key not in ("seguir", "cuerpo") and i + 1 < len(found)
                    and found[i + 1].end == w.start - timedelta(days=1) and found[i + 1].advice_key == w.advice_key)
            for i, w in enumerate(found)]
