# Escrito por Matías Hernán
"""Cómo va tu plan de carrera y cuándo conviene cambiarlo.

``follow`` mira qué sesiones ya hiciste: cuenta igual si la corriste otro día de la misma semana. ``proposal`` propone un cambio
solo cuando hace falta, de a uno, y siempre con su razón; tú decides. En el estudio en que se basa (Nuuttila y cols., 2022), el plan
ajustado a la recuperación mejoró el doble que el fijo, y aun así solo 1 de cada 10 decisiones fue bajar la carga. Los motivos, en orden:

* ``cuerpo``: hoy toca algo exigente y tu cuerpo amaneció sin recuperarse (tu VFC bajo su rango o varias señales a la vez). Se corre
  suave y lo exigente pasa a otro día, si cabe.
* ``pausa``: llevas una semana o más sin correr, o hiciste bastante menos que lo planeado. Retomar donde iba el plan sería un salto:
  se vuelve a armar desde lo que corres hoy.
* ``carga``: tu fatiga lleva días muy por encima de tu forma. La semana que viene baja un 25% y queda sin sesiones fuertes.
* ``ritmos``: corres mejor o peor que lo que suponía el plan. Cambian los ritmos, no los kilómetros.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from . import carrera, insights, senales
from .analysis import ActivityMetrics, Analysis
from .carrera import Plan, Session
from .formats import fmt, join_words

NEAR = 0.4  # una salida de otro día cumple la sesión si tuvo al menos esta parte de sus kilómetros
EARLY = 0.7
PAUSE_DAYS, PAUSE_MISSED = 7, 2
CHECK_DAYS, FEW = 14, 0.55  # en dos semanas hiciste menos que esta parte de lo planeado
HEAVY_DAYS, LIGHTER = 3, 0.75
PACE_DAYS, PACE_RUNS, FASTER, SLOWER = 14, 4, 0.025, 0.03
PATIENCE_DAYS, PATIENCE = 10, 2  # si tu VFC lleva semanas baja, no se repite en cada sesión
WAIT_DAYS = 21  # con el plan recién rehecho y sin salidas nuevas, no se insiste
LAST_DAYS = 10  # ya no se rehace nada: en la recta final solo cuenta llegar descansado
EASY = ("suave", "rectas", "caminata")


@dataclass(frozen=True)
class Followed:
    session: Session
    state: str  # hecha | otro-dia | hoy | pendiente | sin-hacer
    run: ActivityMetrics | None = None

    @property
    def done(self) -> bool:
        return self.run is not None


def km_of(run: ActivityMetrics) -> float:
    return (run.distance_m or 0.0) / 1000


def _runs(plan: Plan, a: Analysis) -> list[ActivityMetrics]:
    """Tus salidas desde que empezó el plan."""
    since = min((s.date for s in plan.sessions), default=plan.created).isoformat()
    return [r for r in insights.runs(a) if since <= r.date <= a.today.date.isoformat()]


def follow(plan: Plan, a: Analysis) -> list[Followed]:
    """Cada sesión con lo que pasó: primero la salida de ese mismo día; después, otra de la misma semana que se le parezca."""
    today = a.today.date
    free: dict[int, list[ActivityMetrics]] = {}
    for r in _runs(plan, a):
        free.setdefault(plan.week_of(date.fromisoformat(r.date)), []).append(r)
    found: dict[str, ActivityMetrics] = {}
    for s in plan.sessions:
        same = [r for r in free.get(s.week, []) if r.date == s.date.isoformat()]
        if same:
            found[s.id] = best = max(same, key=km_of)
            free[s.week].remove(best)
    near = sorted(((abs((date.fromisoformat(r.date) - s.date).days), abs(km_of(r) - s.km), s.id, r.activity_id, r)
                   for s in plan.sessions if s.id not in found and s.kind not in ("carrera", "descanso")
                   for r in free.get(s.week, []) if km_of(r) >= s.km * (EARLY if s.date > today else NEAR)), key=lambda x: x[:4])
    used = set()
    for _, _, session, activity, r in near:  # primero las que quedaron más cerca
        if session not in found and activity not in used:
            found[session] = r
            used.add(activity)
    out = []
    for s in plan.sessions:
        run = found.get(s.id)
        if run:
            state = "hecha" if run.date == s.date.isoformat() else "otro-dia"
        else:
            state = "hoy" if s.date == today else "pendiente" if s.date > today else "sin-hacer"
        out.append(Followed(s, state, run))
    return out


# ------------------------------------------------------------------ propuestas


@dataclass(frozen=True)
class Change:
    date: date
    before: str
    after: str


@dataclass(frozen=True)
class Proposal:
    id: str
    kind: str  # cuerpo | pausa | carga | ritmos
    title: str
    reason: str
    changes: tuple[Change, ...]
    plan: Plan  # cómo quedaría


def carry(old: Plan, sessions: Sequence[Session], today: date, **changes: Any) -> Plan:
    """El plan con sesiones nuevas desde hoy. Lo que ya estaba en tu Garmin pasa a la sesión nueva de ese día (se actualiza, no se
    duplica); lo que sobra se anota para borrarlo."""
    keep = [s for s in old.sessions if s.date < today]
    sent = {s.date: s.garmin for s in old.sessions if s.date >= today and s.garmin}
    fresh = []
    for s in sessions:
        linked = sent.pop(s.date, None) if s.kind != "descanso" else None
        fresh.append(replace(s, garmin=linked))
    drop = (*old.drop, *(int(g["id"]) for g in sent.values()))
    return replace(old, sessions=tuple(sorted([*keep, *fresh], key=lambda s: s.date)), drop=drop, **changes)


def _size(km: float) -> tuple[float, str]:
    size = max(round(km * 2) / 2, 3.0)
    return size, f"{fmt(size, 0 if size % 1 == 0 else 1)} km"


def _easy(s: Session, a: Analysis, km: float, note: str, kind: str = "suave") -> Session:
    """Esa sesión, pero suave y de ese largo."""
    size, text = _size(km)
    fit = carrera.fitness(a)
    speed = carrera.speed(fit.ten_s, 10) * carrera.EASY_SPEED if fit else 2.2
    return replace(s, id=f"{s.date.isoformat()}-{kind}", kind=kind, km=size, seconds=round(size * 1000 / speed / 60) * 60, note=note,
                   name=f"{carrera.NAMES[kind]} {text}", steps=(carrera.easy_step(carrera.easy_hr(a), km=size),))


def _rest(s: Session, note: str) -> Session:
    return replace(s, id=f"{s.date.isoformat()}-descanso", kind="descanso", km=0.0, seconds=0, note=note, name="Descanso", steps=(), garmin=None)


def _body(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    """Hoy toca algo y tu cuerpo no está para eso."""
    today = a.today.date
    now = next((f.session for f in seen if f.state == "hoy"), None)
    if now is None or now.kind in ("carrera", "activacion", "descanso"):
        return None
    odd, rec = senales.alert(a), insights.recovery(a)
    if odd is not None:
        reason = f"Varias señales de tu cuerpo cambiaron a la vez: {senales.reasons(odd)}."
        new = _rest(now, "Varias señales de tu cuerpo cambiaron a la vez.")
    elif now.hard and rec is not None and rec.level == "baja" and rec.day == today and (len(rec.flags) > 1 or _told(plan, today) < PATIENCE):
        said = join_words(list(rec.flags))
        said = said[:1].upper() + said[1:]
        reason = f"{said}: una sesión exigente hoy te cansaría más de lo que te mejora."
        new = _easy(now, a, min(now.km * 0.5, 6.0), f"{said}.")
    else:
        return None
    changes = [Change(today, now.name, new.name)]
    sessions = [f.session for f in seen if f.session.date >= today]
    done = {f.session.id for f in seen if f.done}
    later = _place(now, [s for s in sessions if s.id not in done], plan) if now.hard else None
    moved = None
    if later is not None:
        moved = replace(now, id=f"{later.date.isoformat()}-{now.kind}", date=later.date, note="Viene de otro día: ese día tu cuerpo pedía ir suave.")
        changes.append(Change(later.date, later.name, moved.name))
        reason += " La dejo para un día en que la puedas aprovechar."
    elif now.hard:
        reason += " Esta vez no la muevo a otro día: quedaría pegada a otra exigente, y una sesión menos no cambia tu carrera."
    fresh = [new if s is now else moved if moved is not None and s is later else s for s in sessions]
    title = "Hoy conviene descansar" if new.kind == "descanso" else "Hoy conviene ir suave"
    return Proposal(f"cuerpo-{today.isoformat()}", "cuerpo", title, reason, tuple(changes), carry(plan, fresh, today))


def _told(plan: Plan, today: date) -> int:
    """Cuántas veces en los últimos días ya se te propuso ir suave por cómo amaneciste."""
    since = (today - timedelta(days=PATIENCE_DAYS)).isoformat()
    return sum(1 for x in plan.answers if x.startswith("cuerpo-") and x[7:] >= since)


def _fortnight(day: date) -> int:
    return day.toordinal() // 14


def _place(now: Session, sessions: Sequence[Session], plan: Plan) -> Session | None:
    """Un día suave de los próximos 4 donde quepa, sin quedar al lado de otra sesión exigente ni cerca de la carrera."""
    hard = [s.date for s in sessions if s.hard and s is not now]
    for s in sessions:
        if (s.kind in EASY and 1 <= (s.date - now.date).days <= 4 and s.date < plan.goal.date - timedelta(days=6)
                and all(abs((s.date - d).days) >= 2 for d in hard)):
            return s
    return None


def _changed(before: Sequence[Session], after: Sequence[Session], limit: int = 4) -> tuple[Change, ...]:
    """Las primeras sesiones que cambian, día por día."""
    old, new = {s.date: s.name for s in before}, {s.date: s.name for s in after}
    days = [d for d in sorted({*old, *new}) if old.get(d) != new.get(d)]
    return tuple(Change(d, old.get(d, "Descanso"), new.get(d, "Descanso")) for d in days[:limit])


def _goal_note(plan: Plan, a: Analysis, fit: carrera.Fitness) -> str:
    """Si con lo de hoy tu meta quedó lejos, se dice."""
    goal = plan.goal
    if goal.target is None:
        return ""
    o = carrera.outlook(fit, goal.km, carrera.weeks_to(goal.date, a.today.date), len(goal.days))
    if carrera.verdict(goal.target, o) != "irreal":
        return ""
    return (f" Ojo con tu meta: hoy lo razonable sería {insights.clock(carrera.nice(o.likely, goal.km))}. El plan sigue apuntando a "
            f"{insights.clock(goal.target)}; si quieres, cámbiala en «Cambiar mi plan».")


def _start(a: Analysis) -> date:
    """Desde cuándo se puede cambiar: hoy o, si ya corriste, mañana."""
    return a.today.date + timedelta(days=1 if carrera.ran_today(a) else 0)


def _pause(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    today = a.today.date
    if (plan.goal.date - today).days <= LAST_DAYS:
        return None
    runs = _runs(plan, a)
    if plan.paced > plan.created and not any(r.date >= plan.paced.isoformat() for r in runs) and (today - plan.paced).days < WAIT_DAYS:
        return None
    last = max([plan.paced, *(date.fromisoformat(r.date) for r in runs)])
    gap = (today - last).days
    missed = [f for f in seen if f.state == "sin-hacer" and f.session.date > last and f.session.kind != "descanso"]
    since = today - timedelta(days=CHECK_DAYS)
    asked = sum(f.session.km for f in seen if since <= f.session.date < today)
    made = sum(km_of(r) for r in runs if since <= date.fromisoformat(r.date))
    if gap >= PAUSE_DAYS and len(missed) >= PAUSE_MISSED:
        title = "Retomemos de a poco"
        reason = f"Llevas {gap} días sin correr. Seguir donde iba el plan sería un salto, y en los saltos es donde más se lesiona la gente."
    elif (today - plan.paced).days >= CHECK_DAYS and asked >= 8 and made < asked * FEW:
        title = "Ajustemos el plan a lo que alcanzas a correr"
        reason = f"En las últimas dos semanas corriste {fmt(made, 0)} de los {fmt(asked, 0)} km del plan, y lo que viene supone que los hiciste todos."
    else:
        return None
    fit = carrera.fitness(a)
    if fit is None:
        return None
    start = _start(a)
    number = plan.week_of(start)
    monday = insights.monday(start).isoformat()
    sessions, phases, ten_goal = carrera.build(plan.goal, fit, carrera.easy_hr(a), start, legs=carrera.leg_days(a), first_week=number,
                                               done_km=sum(km_of(r) for r in runs if r.date >= monday))
    old = [s for s in plan.sessions if s.date >= start]
    kept = [s for s in plan.sessions if today <= s.date < start]
    week, before = (sum(s.km for s in x if s.week == number + 1) for x in (sessions, old))
    if week and before > week * 1.1:
        reason += f" Te propongo {fmt(week, 0)} km la próxima semana en vez de {fmt(before, 0)}, y volver a subir desde ahí."
    new = carry(plan, [*kept, *sessions], today, phases=(*plan.phases[:number - 1], *phases), ten_start=fit.ten_s, ten_goal=ten_goal, paced=today)
    return Proposal(f"pausa-{_fortnight(today)}", "pausa", title, reason + _goal_note(plan, a, fit), _changed(old, sessions), new)


def _heavy(plan: Plan, a: Analysis) -> Proposal | None:
    """Días seguidos con la fatiga muy por encima de tu forma: una semana más liviana."""
    today = a.today.date
    if (plan.goal.date - today).days <= LAST_DAYS or any(d.fatigue != "sobrecarga" for d in a.days[-HEAVY_DAYS:]):
        return None
    start = _start(a)
    end = start + timedelta(days=7)
    coming = [s for s in plan.sessions if s.date >= today]
    ahead = [s for s in coming if start <= s.date < end]
    phase = plan.phases[min(plan.week_of(start), plan.weeks) - 1]
    if not any(s.hard for s in ahead) or phase in ("suave", "puesta", "carrera"):
        return None
    note = "Venías con mucha carga acumulada."
    fresh = [_easy(s, a, s.km * LIGHTER, note, "largo" if s.kind == "largo" else "suave") if s in ahead and s.kind not in ("descanso", "caminata") else s
             for s in coming]
    reason = (f"Llevas {HEAVY_DAYS} días con la fatiga muy por encima de tu forma. Una semana con un 25% menos, y sin sesiones rápidas, te deja "
              "asimilar lo entrenado: es ahí cuando mejoras.")
    return Proposal(f"carga-{_fortnight(today)}", "carga", "Esta semana conviene aflojar", reason,
                    _changed(ahead, [s for s in fresh if start <= s.date < end]), carry(plan, fresh, today))


def _scale(steps: Sequence[dict[str, Any]], factor: float) -> tuple[dict[str, Any], ...]:
    """Los mismos pasos, con sus ritmos multiplicados."""
    out = []
    for p in steps:
        if "x" in p:
            p = {**p, "pasos": list(_scale(p["pasos"], factor))}
        elif "v" in p:
            p = {**p, "v": [round(v * factor, 3) for v in p["v"]]}
        out.append(p)
    return tuple(out)


def _paces(plan: Plan, a: Analysis) -> Proposal | None:
    """Corres mejor o peor que lo que suponía el plan."""
    today = a.today.date
    runs = [r for r in _runs(plan, a) if r.date >= plan.paced.isoformat()]
    if (today - plan.paced).days < PACE_DAYS or len(runs) < PACE_RUNS or (plan.goal.date - today).days <= LAST_DAYS:
        return None
    fit = carrera.fitness(a)
    if fit is None or not fit.solid:
        return None
    expected = plan.ten_on(today)
    change = fit.ten_s / expected - 1
    better = change <= -FASTER
    rec = insights.recovery(a)
    if not better and change < SLOWER or better and (a.today.fatigue == "sobrecarga" or (rec is not None and rec.level == "baja")):
        return None
    new = replace(plan, ten_start=fit.ten_s, ten_goal=min(plan.ten_goal, fit.ten_s), paced=today)
    own = plan.goal.target is not None  # con un tiempo elegido, tu ritmo de carrera no cambia

    def again(s: Session) -> Session:
        fast = s.kind in ("umbral", "series", "cambios") or (not own and s.kind in ("ritmo", "largo", "activacion", "carrera"))
        return replace(s, steps=_scale(s.steps, plan.ten_on(s.date) / new.ten_on(s.date))) if fast else s

    sessions = [again(s) for s in plan.sessions if s.date >= today]
    if not any(s.kind in ("umbral", "series", "cambios") for s in sessions):
        return None
    now, then = insights.clock(fit.ten_s), insights.clock(expected)
    if better:
        title = "Vas mejor que el plan: subamos los ritmos"
        reason = (f"Hoy correrías 10 km en {now}, y el plan contaba con {then}. Tus próximas sesiones rápidas van un {fmt(-change * 100, 0)}% más "
                  "rápido; los kilómetros no cambian.")
        o = carrera.outlook(fit, plan.goal.km, carrera.weeks_to(plan.goal.date, today), len(plan.goal.days))
        likely = carrera.nice(o.likely, plan.goal.km)
        if plan.goal.target and likely < plan.goal.target * 0.985:
            reason += f" Ya podrías apuntar a {insights.clock(likely)}: si quieres, cambia tu meta en «Cambiar mi plan»."
    else:
        title = "Bajemos un poco los ritmos"
        reason = (f"Hoy correrías 10 km en {now}, y el plan contaba con {then}. Con ritmos a tu medida de hoy, tus sesiones rápidas te van a servir "
                  f"más y te van a cansar menos.{_goal_note(plan, a, fit)}")
    return Proposal(f"ritmos-{plan.paced.isoformat()}-{(today - plan.paced).days // PACE_DAYS}", "ritmos", title, reason, (), carry(new, sessions, today))


def proposal(plan: Plan | None, a: Analysis) -> Proposal | None:
    """El cambio que conviene hoy, si de verdad hace falta y todavía no lo respondiste."""
    if plan is None or a.today.date >= plan.goal.date:
        return None
    seen = follow(plan, a)
    for found in (_body(plan, a, seen), _pause(plan, a, seen), _heavy(plan, a), _paces(plan, a)):
        if found is not None and found.id not in plan.answers:
            return found
    return None


GONE = "Ese cambio ya no hace falta: tus datos se actualizaron. Vuelve a mirar tu plan."


def answer(plan: Plan, a: Analysis, proposal_id: str, accept: bool) -> Plan:
    """Aplica el cambio o lo descarta. BadGoal si ya no corresponde."""
    found = proposal(plan, a)
    if found is None or found.id != proposal_id:
        raise carrera.BadGoal(GONE)
    return replace(found.plan if accept else plan, answers={**plan.answers, found.id: "si" if accept else "no"})


# ------------------------------------------------------------------ después de la carrera


@dataclass(frozen=True)
class Result:
    seconds: float
    km: float
    target: int | None


def result(plan: Plan, a: Analysis) -> Result | None:
    """Cómo te fue el día de la carrera, si el reloj la grabó."""
    found = [r for r in insights.runs(a) if r.date == plan.goal.date.isoformat() and km_of(r) >= plan.goal.km * 0.95 and r.duration_s]
    if not found:
        return None
    best = min(found, key=lambda r: abs(km_of(r) - plan.goal.km))
    return Result(best.duration_s or 0.0, km_of(best), plan.goal.target)
