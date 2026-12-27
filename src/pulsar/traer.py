# Escrito por Matías Hernán
"""Entrenamientos que ya están en tu Garmin, hechos por otra persona o por otra app: verlos, elegirlos y usarlos como tu plan.

1. ``fetch`` lee tu calendario de Garmin (y tu lista de entrenamientos) y anota qué hay, sin cambiar nada. ``offers`` es lo que se muestra
   para elegir, por semana.
2. ``session`` convierte un entrenamiento de Garmin en una sesión de Pulsar, con sus pasos, ritmos y pulso.
3. ``adopt`` arma el plan con los que elegiste. Lo que ya corriste cuenta desde el principio: Garmin guarda en cada salida el número del
   entrenamiento que seguiste.
4. ``review`` lo mira como lo haría con uno propio: si los kilómetros suben de a poco, si la salida larga alcanza, si hay puesta a punto.

Los originales son tuyos: Pulsar nunca los borra ni los reescribe. Si aceptas un cambio, saca el original de ese día del calendario y pone
uno suyo en su lugar; al quitar el plan, los vuelve a poner (reloj.py).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from statistics import median
from typing import TYPE_CHECKING, Any

from . import carrera, db, gym, insights, reloj
from .analysis import OFFERS_KEY, Analysis
from .carrera import Goal, Plan, Session
from .formats import fmt, fmt_short

if TYPE_CHECKING:  # en el teléfono (movil.py) no existe, ni hace falta
    from .garmin import GarminApi

BACK_MONTHS, AHEAD_MONTHS, EMPTY_MONTHS = 2, 12, 3
EVERY_H = 20
PAGE, PAGES = 100, 4
OPEN_S = 300  # un paso que termina «cuando aprietes el botón» no dice cuánto dura
ENOUGH = 3  # con menos por delante, no vale la pena ofrecerlos como plan

# ------------------------------------------------------------------ leer de Garmin


def _running(x: Mapping[str, Any]) -> bool:
    key = x.get("sportTypeKey") or (x.get("sportType") or {}).get("sportTypeKey") or ""
    return "running" in str(key)


def _group(description: Any) -> str:
    """De qué plan es, según la primera línea de su descripción."""
    return " ".join(str(description or "").split("\n", 1)[0].split())[:80]


def _library(api: GarminApi) -> dict[int, dict[str, Any]]:
    found: dict[int, dict[str, Any]] = {}
    for page in range(PAGES):
        rows = api.call("get_workouts", page * PAGE, PAGE) or []
        for w in rows:
            if isinstance(w, dict) and w.get("workoutId") and _running(w) and reloj.SIGNATURE not in str(w.get("description") or ""):
                found[int(w["workoutId"])] = {"nombre": str(w.get("workoutName") or "Entrenamiento"), "grupo": _group(w.get("description")),
                                              "km": round((w.get("estimatedDistanceInMeters") or 0) / 1000, 1), "s": int(w.get("estimatedDurationInSecs") or 0)}
        if len(rows) < PAGE:
            break
    return found


def fetch(api: GarminApi, today: date, done: Mapping[int, str] | None = None) -> list[dict[str, Any]]:
    """Los entrenamientos de carrera de tu calendario, con su día. ``done``: los que ya hiciste (número -> día)."""
    library = _library(api)
    out: dict[tuple[int, str], dict[str, Any]] = {}

    def add(number: int, day: str, agenda: int | None, name: str = "") -> None:
        info = library.get(number)
        if info is None:
            return
        out[number, day] = {"id": number, "agenda": agenda, "fecha": day, **info, **({"nombre": name} if name and not info["nombre"] else {})}

    empty, month = 0, today.year * 12 + today.month - 1 - BACK_MONTHS
    for k in range(BACK_MONTHS + AHEAD_MONTHS + 1):
        year, m = divmod(month + k, 12)
        answer = api.call("get_scheduled_workouts", year, m + 1) or {}
        items = [x for x in answer.get("calendarItems") or [] if isinstance(x, dict) and x.get("itemType") == "workout" and x.get("workoutId") and x.get("date")]
        for x in items:
            add(int(x["workoutId"]), str(x["date"])[:10], x.get("id") if isinstance(x.get("id"), int) else None, str(x.get("title") or ""))
        empty = 0 if items or k <= BACK_MONTHS else empty + 1
        if empty >= EMPTY_MONTHS:
            break
    for number, day in (done or {}).items():  # al hacerlo, Garmin puede sacarlo del calendario
        if not any(n == number and abs((date.fromisoformat(d) - date.fromisoformat(day)).days) <= 6 for n, d in out):
            add(number, day, None)
    return sorted(out.values(), key=lambda x: (x["fecha"], x["id"]))


def done_numbers(conn: sqlite3.Connection, since: date) -> dict[int, str]:
    rows = conn.execute("SELECT date, json_extract(raw_json, '$.workoutId') AS w FROM activities WHERE date >= ? AND w IS NOT NULL ORDER BY date", (since.isoformat(),))
    return {int(r["w"]): r["date"] for r in rows}


def refresh(conn: sqlite3.Connection, api: GarminApi, today: date, *, force: bool = False, now: datetime | None = None) -> int | None:
    """Vuelve a leer tu calendario, a lo más una vez al día. Devuelve cuántos hay (None si no tocaba)."""
    now = now or datetime.now()
    try:
        saved = json.loads(db.get_meta(conn, OFFERS_KEY) or "{}")
        last = datetime.fromisoformat(saved["leido"])
    except (ValueError, KeyError, TypeError):
        last = None
    if not force and last is not None and (now - last).total_seconds() < EVERY_H * 3600:
        return None
    found = fetch(api, today, done_numbers(conn, today - timedelta(days=62)))
    with conn:
        db.set_meta(conn, OFFERS_KEY, json.dumps({"leido": now.isoformat(timespec="seconds"), "lista": found}, ensure_ascii=False, separators=(",", ":")))
    return len(found)


# ------------------------------------------------------------------ lo que se ofrece


def key_of(item: Mapping[str, Any]) -> str:
    return f"{item['id']}@{item['fecha']}"


PREFIX = re.compile(r"^\s*S(?:em(?:ana)?)?\s*\d{1,2}\s+[A-Za-zÁÉÍÓÚáéíóú]{2,9}\s*[·:\-–|]\s*")
RACE_WORDS = re.compile(r"\b(?:CARRERA|RACE)\b|🏁|(?i:race day|d[ií]a de (?:la )?carrera)")  # «Carrera 8 km» es como Garmin llama a cualquier salida a correr
TIME = re.compile(r"(?<!\d)(\d{1,2}):([0-5]\d)(?::([0-5]\d))?(?!\d)")


def clean(name: str) -> str:
    """«S06 Mié · Umbral 4x1,2 km» → «Umbral 4x1,2 km»."""
    return PREFIX.sub("", name).strip()[:80] or name.strip()[:80] or "Entrenamiento"


def race_hint(item: Mapping[str, Any]) -> dict[str, Any] | None:
    """Si ese entrenamiento es la carrera misma: su distancia y el tiempo que dice el nombre (de un rango, el más lento)."""
    name, plain = str(item["nombre"]), gym.plain(str(item["nombre"]))
    if not (RACE_WORDS.search(name) or re.search(r"\bmaraton\b", plain)) or re.search(r"\b(?:largo|ritmo|test|activacion|rodaje)\b", plain):
        return None
    km = (carrera.HALF if re.search(r"\b(?:media|medio|half|21k)\b", plain) else carrera.MARATHON if re.search(r"\b(?:maraton|42k)\b", plain) else item.get("km") or 0.0)
    km = next((k for k in (5.0, 10.0, carrera.HALF, carrera.MARATHON) if abs(k - km) < 0.35), km)
    if not carrera.MIN_KM <= km <= carrera.MAX_KM:
        return None
    times = [int(h) * 3600 + int(m) * 60 + int(s or 0) if km > 12 or s else int(h) * 60 + int(m) for h, m, s in TIME.findall(name)]
    times = [t for t in times if 120 <= t / km <= 1200]
    return {"km": km, "tiempo": max(times) if times else None, "nombre": re.sub(r"\(.*?\)|🏁|\bcarrera\b", "", clean(name), flags=re.I).strip(" ·-:").title() or carrera.race_name(km)}


def offers(a: Analysis) -> list[dict[str, Any]]:
    """Lo que hay para elegir, en orden, con su clave y si ya lo hiciste."""
    done = {x.workout_id for x in a.activities if x.workout_id}
    out = []
    for item in a.offers:
        try:
            out.append({**item, "clave": key_of(item), "hecho": item["id"] in done and item["fecha"] <= a.today.date.isoformat(), "carrera": race_hint(item)})
        except (KeyError, TypeError):
            continue
    return out


def waiting(a: Analysis) -> list[dict[str, Any]]:
    """Los que quedan por delante, si alcanzan para llamarlos un plan."""
    ahead = [x for x in offers(a) if x["fecha"] >= a.today.date.isoformat()]
    return ahead if len(ahead) >= ENOUGH else []


# ------------------------------------------------------------------ de Garmin a una sesión de Pulsar


def _length(step: Mapping[str, Any]) -> dict[str, Any]:
    kind, value = (step.get("endCondition") or {}).get("conditionTypeKey"), step.get("endConditionValue")
    if kind == "distance" and value:
        return {"m": round(float(value))}
    if kind == "time" and value:
        return {"s": round(float(value))}
    return {"s": OPEN_S}


def _zone(number: Any, floors: Sequence[float], top: float) -> list[int] | None:
    """Una zona de pulso de Garmin, en latidos."""
    if not isinstance(number, (int, float)) or not floors or not 1 <= int(number) <= len(floors):
        return None
    n = int(number)
    return [round(floors[n - 1]), round(floors[n] if n < len(floors) else top)]


def _step(step: Mapping[str, Any], floors: Sequence[float], top: float) -> dict[str, Any]:
    kind = (step.get("stepType") or {}).get("stepTypeKey") or "interval"
    target = (step.get("targetType") or {}).get("workoutTargetTypeKey") or ""
    one, two = step.get("targetValueOne"), step.get("targetValueTwo")
    out = _length(step)
    if target in ("pace.zone", "speed.zone") and one and two:
        low, high = sorted((float(one), float(two)))
        if 1.0 < low <= high < 8.0:
            return {"k": "rapido", **out, "v": [round(low, 3), round(high, 3)]}
    beats = ([round(min(one, two)), round(max(one, two))] if one and two else _zone(step.get("zoneNumber"), floors, top)) if target == "heart.rate.zone" else None
    k = {"warmup": "calentamiento", "cooldown": "vuelta", "recovery": "suave", "rest": "suave"}.get(kind, "rodaje")
    return {"k": k, **out, **({"fc": beats} if beats else {})}


def _fold(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tramos repetidos uno tras otro (rápido, suave, rápido, suave...) como una sola repetición."""
    out, i = [], 0
    while i < len(steps):
        times = 1
        pair = steps[i:i + 2]
        if len(pair) == 2 and "x" not in pair[0] and "x" not in pair[1] and "v" in pair[0] and "v" not in pair[1]:
            while steps[i + 2 * times:i + 2 * times + 2] == pair:
                times += 1
        if times > 1:
            out.append({"x": times, "pasos": pair})
            i += 2 * times
        else:
            out.append(steps[i])
            i += 1
    return out


def steps_of(workout: Mapping[str, Any], floors: Sequence[float], top: float) -> list[dict[str, Any]]:
    """Los pasos de un entrenamiento de Garmin."""

    def read(rows: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for x in sorted((r for r in rows or [] if isinstance(r, dict)), key=lambda r: r.get("stepOrder") or 0):
            if "Repeat" in str(x.get("type") or "") or x.get("numberOfIterations"):
                inside = [q for p in read(x.get("workoutSteps")) for q in (p["pasos"] * p["x"] if "x" in p else [p])]
                times = int(x.get("numberOfIterations") or 1)
                out += [{"x": times, "pasos": inside}] if inside and times > 1 else inside
            else:
                out.append(_step(x, floors, top))
        return out

    return _fold([p for segment in workout.get("workoutSegments") or [] for p in read(segment.get("workoutSteps"))])


WORDS = (  # la primera que calza con el nombre, sin tildes
    ("largo", ("largo", "long run", "fondo", "tirada larga")), ("activacion", ("activacion", "shakeout", "pre race", "openers")),
    ("umbral", ("umbral", "tempo", "threshold")), ("series", ("series", "interval", "intervalos", "millas", "repeticiones", "pasadas", "test")),
    ("cambios", ("fartlek", "cambios de ritmo")), ("ritmo", ("ritmo",)), ("rectas", ("progresivo", "progresivos", "rectas", "strides")),
    ("suave", ("rodaje", "suave", "recuperacion", "easy", "trote", "regenerativo")),
)


def kind_of(name: str, steps: Sequence[Mapping[str, Any]], km: float, threshold: float) -> str:
    """Qué tipo de sesión es: primero por su nombre; si no dice nada, por sus ritmos."""
    plain = gym.plain(clean(name))
    for kind, words in WORDS:
        if any(re.search(rf"\b{re.escape(w)}\b", plain) for w in words):
            return kind
    fast = [sum(q["v"]) / 2 for p in steps for q in (p["pasos"] if "x" in p else [p]) if "v" in q]
    if fast:
        return "series" if median(fast) > threshold * 1.03 else "umbral" if median(fast) > threshold * 0.96 else "ritmo"
    return "largo" if km >= 14 else "suave"


def session(item: Mapping[str, Any], workout: Mapping[str, Any], a: Analysis, fit: carrera.Fitness, goal: date, week: int) -> Session:
    top, floors = a.athlete.hr_max, a.athlete.zone_floors
    steps, day = steps_of(workout, floors, top), date.fromisoformat(item["fecha"])
    if not steps:
        steps = [carrera.easy_step(carrera.easy_hr(a), km=item.get("km") or 5.0)]
    km, seconds = carrera.measure(steps, fit.easy_speed)
    name = clean(str(item["nombre"]))
    kind = "carrera" if day == goal else kind_of(str(item["nombre"]), steps, km, carrera.threshold_speed(fit.ten_s))
    return Session(f"{day.isoformat()}-{kind}", day, kind, name, round(km, 1), max(round(seconds / 60) * 60, 60), tuple(steps), week,
                   {"id": int(item["id"]), "agenda": item.get("agenda"), "fecha": day.isoformat(), "ajeno": True})


# ------------------------------------------------------------------ el plan


def phases(kms: Sequence[float]) -> list[str]:
    """Qué es cada semana, por sus kilómetros: las que bajan antes de la carrera son la puesta a punto; las demás bajadas, semanas suaves."""
    count = len(kms)
    peak = max(range(count), key=lambda i: kms[i]) if count else 0
    out = []
    for i, km in enumerate(kms):
        if i == count - 1:
            out.append("carrera")
        elif i > peak and count - i <= 4 and km < kms[peak] * 0.85:
            out.append("puesta")
        elif i and km < max(kms[max(i - 3, 0):i]) * 0.82:
            out.append("suave")
        else:
            out.append("base" if i < count * 0.4 else "especifica")
    return out


def adopt(a: Analysis, goal: Goal, items: Sequence[Mapping[str, Any]], workouts: Mapping[int, Mapping[str, Any]]) -> Plan:
    """Tu plan con esos entrenamientos. Si dos caen el mismo día, queda el más largo."""
    fit = carrera.fitness(a)
    if fit is None:
        raise carrera.BadGoal("Todavía no hay ninguna salida a correr en tus datos. Sal a trotar con el reloj, actualiza Pulsar y vuelve a intentar.")
    chosen = [x for x in items if x["fecha"] <= goal.date.isoformat() and x["id"] in workouts]
    if not any(x["fecha"] >= a.today.date.isoformat() for x in chosen):
        raise carrera.BadGoal("Elige al menos un entrenamiento desde hoy en adelante y antes de la carrera.")
    start = insights.monday(min(date.fromisoformat(x["fecha"]) for x in chosen))
    by_day: dict[date, Session] = {}
    for x in chosen:
        day = date.fromisoformat(x["fecha"])
        s = session(x, workouts[x["id"]], a, fit, goal.date, (insights.monday(day) - start).days // 7 + 1)
        if day not in by_day or s.km > by_day[day].km:
            by_day[day] = s
    last = (insights.monday(goal.date) - start).days // 7 + 1
    target = goal.target or carrera.time_for(fit.ten_s * 0.97, goal.km, fit.weekly_km)
    if goal.date not in by_day:
        steps = (carrera.fast_step(goal.km * 1000 / target, km=goal.km, spread=0.02),)
        by_day[goal.date] = Session(f"{goal.date.isoformat()}-carrera", goal.date, "carrera", goal.name, goal.km, round(target / 60) * 60, steps, last)
    sessions = [by_day[d] for d in sorted(by_day)]
    weeks = [sum(s.km for s in sessions if s.week == n and s.kind != "carrera") for n in range(1, last + 1)]
    grown = max([*weeks, fit.weekly_km])
    ten_goal = min(carrera.ten_for(goal.target, goal.km, grown), fit.ten_s) if goal.target else fit.ten_s * 0.97
    plan = Plan(goal, a.today.date, start, tuple(phases(weeks)), tuple(sessions), fit.ten_s, ten_goal, a.today.date, origin="garmin")
    return replace(plan, sessions=tuple(replace(s, garmin={**s.garmin, "firma": reloj.signature(plan, s)}) if s.garmin else s for s in sessions))


def goal_days(items: Sequence[Mapping[str, Any]]) -> list[int]:
    """Los días de la semana en que caen, los más repetidos (de 2 a 6)."""
    count = Counter(date.fromisoformat(x["fecha"]).weekday() for x in items)
    days = [d for d, _ in count.most_common(carrera.MAX_DAYS)]
    return sorted(days if len(days) >= carrera.MIN_DAYS else {*days, 1, 6})


# ------------------------------------------------------------------ cómo lo veo


@dataclass(frozen=True)
class Opinion:
    good: bool
    text: str


JUMP, JUMP_KM, LONG_JUMP = carrera.WEEK_JUMP, 5.0, 1.15
MUCH_FAST, FULL_WEEK = 0.26, 20.0  # 92 planes de maratón piden de 18 a 24% a ritmo o más rápido (Knopp y cols., 2024); se mira en semanas de 20 km o más


def _fast_part(sessions: Sequence[Session], week: int) -> float:
    """Qué parte del tiempo de esa semana va a ritmo."""
    seen = [s for s in sessions if s.week == week]
    return sum(carrera.paced(s.steps) for s in seen) / max(sum(s.seconds for s in seen), 1)


def review(plan: Plan, a: Analysis) -> list[Opinion]:
    """Lo que está bien y lo que conviene mirar de un plan hecho por otra persona, mirando lo que queda."""
    today, goal = a.today.date, plan.goal
    sessions = [s for s in plan.sessions if s.kind not in ("carrera", "descanso")]
    ahead = [s for s in sessions if s.date >= today]
    if not ahead:
        return []
    out: list[Opinion] = []
    longest = max(sessions, key=lambda s: s.km)
    need = carrera.between(goal.km, carrera.NEED)
    if longest.km >= need * carrera.NEAR_NEED:
        out.append(Opinion(True, f"La salida más larga llega a {fmt(longest.km, 0)} km, el {fmt_short(longest.date, today)}: alcanza para esta distancia."))
    else:
        out.append(Opinion(False, f"La salida más larga es de {fmt(longest.km, 0)} km y conviene haber pasado de los {fmt(need, 0)}."))
    weeks = [sum(s.km for s in sessions if s.week == n) for n in range(1, plan.weeks + 1)]
    here = max(plan.week_of(today), 1)
    real = sum((r.distance_m or 0.0) / 1000 for r in insights.runs(a) if 0 <= (today - date.fromisoformat(r.date)).days < 28) / 4
    jump = next(((n, before, weeks[n - 1]) for n in range(here + 1, plan.weeks + 1)
                 if (before := max([*weeks[max(n - 4, 0):n - 1], real])) and weeks[n - 1] > before * JUMP and weeks[n - 1] - before >= JUMP_KM), None)
    if jump:
        out.append(Opinion(False, f"En la semana {jump[0]} los kilómetros saltan de {fmt(jump[1], 0)} a {fmt(jump[2], 0)}. Si llegas con cansancio, acorta las salidas suaves de esa semana."))
    else:
        out.append(Opinion(True, "Los kilómetros suben de a poco, sin saltos grandes."))
    done = [(date.fromisoformat(r.date), (r.distance_m or 0.0) / 1000) for r in insights.runs(a) if (today - date.fromisoformat(r.date)).days <= insights.SPIKE_WINDOW]
    for s in ahead:
        before = max([km for d, km in done if 0 < (s.date - d).days <= 35], default=0.0)
        if before >= 5 and s.km > before * LONG_JUMP and s.km - before >= 1.5:
            out.append(Opinion(False, f"El {fmt_short(s.date, today)} tocan {fmt(s.km, 0)} km, y lo más largo del mes anterior serían {fmt(before, 0)}: pasarse de un 10% de una vez se asocia a más lesiones."))
            break
        done.append((s.date, s.km))
    if plan.weeks >= 6:
        peak = max(weeks[:-1])
        last_full = weeks[-2]
        out.append(Opinion(True, "Baja los kilómetros antes de la carrera, para llegar con las piernas frescas.") if last_full <= peak * 0.8 else
                   Opinion(False, "La última semana antes de la carrera casi no baja los kilómetros: conviene llegar con una semana más liviana."))
    heavy = max(((share, n) for n in range(here, plan.weeks) if weeks[n - 1] >= FULL_WEEK and (share := _fast_part(sessions, n)) > MUCH_FAST), default=None)
    if heavy:
        out.append(Opinion(False, f"En la semana {heavy[1]}, cerca del {round(heavy[0] * 20) * 5}% del tiempo va a ritmo; lo habitual es alrededor del 20%. Si llegas con cansancio, corre la larga toda suave."))
    hard = [s for s in ahead if s.hard]
    close = next(((x, y) for x, y in zip(hard, hard[1:]) if (y.date - x.date).days == 1), None)
    if close:
        out.append(Opinion(False, f"El {fmt_short(close[0].date, today)} y el {fmt_short(close[1].date, today)} tocan dos sesiones exigentes seguidas."))
    paces = [sum(q["v"]) / 2 for s in ahead if s.kind == "ritmo" for p in s.steps for q in (p["pasos"] if "x" in p else [p]) if "v" in q]
    if goal.target and paces:
        asked, mine = goal.km * 1000 / goal.target, median(paces)
        if abs(mine / asked - 1) > 0.03:
            out.append(Opinion(False, f"Las sesiones a ritmo de carrera van a {insights.pace(mine)} y tu meta pide {insights.pace(asked)}."))
    return sorted(out, key=lambda x: x.good)[:5]
