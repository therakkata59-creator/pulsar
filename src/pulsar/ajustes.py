# Escrito por Matías Hernán
"""Cómo va tu plan de carrera y cuándo conviene cambiarlo.

``follow`` mira qué sesiones ya hiciste: cuenta igual si la corriste otro día de la misma semana. ``proposal`` propone un cambio
solo cuando hace falta, de a uno, y siempre con su razón; tú decides. En el estudio en que se basa (Nuuttila y cols., 2022), el plan
ajustado a la recuperación mejoró el doble que el fijo, y aun así solo 1 de cada 10 decisiones fue bajar la carga. Los motivos, en orden:

* ``cuerpo``: hoy toca algo exigente y tu cuerpo amaneció sin recuperarse (tu VFC bajo su rango o varias señales a la vez). Se corre
  suave y lo exigente pasa a otro día, si cabe.
* ``pausa``: llevas una semana o más sin correr, o hiciste bastante menos que lo planeado. Retomar donde iba el plan sería un salto:
  se vuelve a armar desde lo que corres hoy.
* ``saltada``: ayer o anteayer no hiciste una sesión clave (larga o con ritmo). Pasa a un día suave de los próximos 4, si cabe sin quedar
  al lado de otra exigente ni en la última semana; si no cabe, no se insiste: una sesión menos no cambia tu carrera.
* ``carga``: tu fatiga lleva días muy por encima de tu forma. La semana que viene baja un 25% y queda sin sesiones fuertes.
* ``ritmos``: corres mejor o peor que lo que suponía el plan. Basta una carrera o un tramo claramente mejor, dos sesiones rápidas
  seguidas que te quedaron cortas, o dos de tres en que no llegaste (ejecucion.py las mide). También basta una sola en que no llegaste, si además
  pedía más de lo que hoy se calcula para ti (``demand``). Cambian los ritmos, no los kilómetros. En un plan que trajiste de Garmin cada tipo de
  sesión tiene su propio ritmo: cambian solo las del tipo que no salió, y las demás quedan como estaban.
* ``mas``: hiciste todo, corriste más que lo pedido y tu cuerpo está bien. Suben un poco los kilómetros suaves.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from . import carrera, clima, ejecucion, insights, senales
from .analysis import ActivityMetrics, Analysis
from .carrera import Plan, Session
from .formats import fmt, fmt_short, join_words

NEAR = 0.4  # una salida de otro día cumple la sesión si tuvo al menos esta parte de sus kilómetros
EARLY = 0.7
PAUSE_DAYS, PAUSE_MISSED = 7, 2
CHECK_DAYS, FEW = 14, 0.55  # en dos semanas hiciste menos que esta parte de lo planeado
HEAVY_DAYS, LIGHTER = 3, 0.75
EXTRA_DAYS, EXTRA, KEPT = 14, 1.15, 0.85  # en dos semanas: desde aquí corriste más de lo que pedía tu plan, y desde aquí lo cumpliste
PACE_DAYS, PACE_RUNS, FASTER, SLOWER = 14, 4, 0.025, 0.03
QUICK_DAYS, RECORD = 2, 0.02  # un tramo o una carrera mejor que lo previsto se aprovecha al tiro
SESSION_DAYS, DAMP, MOST_STEP = 7, 0.7, 0.06  # dos sesiones seguidas mejores (o dos de tres peores) mueven los ritmos, sin pasarse
HARD_ASK, UNFINISHED = 0.02, 0.97  # desde cuánto pedir más que lo tuyo ya es exigente, y cuánto vale, a lo más, una sesión sin terminar
MOST_BELOW = 0.06  # y tampoco bajan de esto bajo lo que hoy corres: más lento que eso, una sesión rápida ya no entrena lo suyo
SNAP_S = 5  # los ritmos de un plan que trajiste quedan en segundos redondos, como los originales
PLENTY, MORE = 1.1, 1.08
PATIENCE_DAYS, PATIENCE = 10, 2  # si tu VFC lleva semanas baja, no se repite en cada sesión
LONG_AHEAD, LONG_LESS = 6, 1.0  # con cuántos días se avisa que la próxima larga quedó grande, y desde cuántos km vale la pena cambiarla
WAIT_DAYS = 21  # con el plan recién rehecho y sin salidas nuevas, no se insiste
MISSED_DAYS, MOVE_DAYS = 2, 4  # una sesión clave saltada hace hasta 2 días se pasa a un día suave de los 4 siguientes
LAST_DAYS = 10  # ya no se rehace nada: en la recta final solo cuenta llegar descansado
EASY = ("suave", "rectas", "caminata")


@dataclass(frozen=True)
class Followed:
    session: Session
    state: str  # hecha | otro-dia | hoy | pendiente | sin-hacer
    run: ActivityMetrics | None = None
    check: ejecucion.Check | None = None  # cómo te salió
    excused: bool = False  # no la hiciste, y ese día Pulsar pedía bajar: hacer caso no es saltársela

    @property
    def done(self) -> bool:
        return self.run is not None

    @property
    def owed(self) -> float:
        """Los kilómetros que pedía de verdad ese día."""
        if self.excused:
            return 0.0
        eased = self.run is not None and self.check is not None and self.check.story == ejecucion.CARED
        return min(self.session.km, km_of(self.run)) if eased and self.run is not None else self.session.km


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
    for s in plan.sessions:  # Garmin anota qué entrenamiento seguiste: eso manda, aunque lo hicieras otro día
        exact = [r for r in free.get(s.week, []) if s.garmin and r.workout_id and r.workout_id == s.garmin.get("id")]
        if exact:
            found[s.id] = exact[0]
            free[s.week].remove(exact[0])
    for s in plan.sessions:
        if s.id in found:
            continue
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
        out.append(Followed(s, state, run, _check(s, run, a) if run else None, state == "sin-hacer" and s.kind != "descanso" and said_easy(a, s, s.date)))
    return out


def said_easy(a: Analysis, s: Session, day: date) -> bool:
    """¿Ese día Pulsar pedía bajar esa sesión? Lo mismo que mira ``_body``: varias señales a la vez, para cualquiera; tu cuerpo sin recuperarse, para las exigentes."""
    if any((found := senales.check(a, day - timedelta(days=k))) is not None and found.alert for k in range(senales.RECENT_DAYS)):
        return True
    rec = insights.recovery_on(a, day) if s.hard else None
    return rec is not None and rec.level == "baja"


def plan_ceiling(steps: Any) -> int | None:
    """El pulso más alto que pedía una sesión suave del plan."""
    if isinstance(steps, Mapping):
        fc = steps.get("fc")
        found = [int(fc[1])] if isinstance(fc, (list, tuple)) and len(fc) == 2 else []
        found += [x for x in (plan_ceiling(steps.get("pasos")),) if x]
        return max(found, default=None)
    if isinstance(steps, (list, tuple)):
        return max((x for x in map(plan_ceiling, steps) if x), default=None)
    return None


_seen: dict[tuple[Any, ...], ejecucion.Check | None] = {}  # medir una sesión toma un rato y se pide varias veces por página


def _odd_heat(run: ActivityMetrics, a: Analysis) -> float:
    """Cuánto te frenó, en un tramo rápido, el calor que hizo de más ese día. Se mira contra el de tus salidas de esas semanas: si todas son con calor,
    lo que hay que corregir es el ritmo del plan y no el día."""
    if run.weather is None:
        return 0.0
    usual = carrera.usual_excess(a, day=date.fromisoformat(run.date))
    return round(max(0.0, clima.effort_loss(run.weather) - clima.EFFORT * (usual or 0.0) / 100), 4)


def _check(s: Session, run: ActivityMetrics, a: Analysis) -> ejecucion.Check | None:
    if s.kind in ("carrera", "descanso"):
        return None
    ease, top, beat = insights.ease(a, run), plan_ceiling(s.steps) or carrera.easy_hr(a)[1], carrera.threshold_hr(a)
    track = a.tracks.get(run.activity_id, ())
    heat = _odd_heat(run, a)
    key = (run.activity_id, run.date, run.distance_m, run.ef_adj, run.weather, heat, len(track), round(sum((x[2] or 0) + (x[1] or 0) for x in track), 1), s.id, s.km, json.dumps(s.steps), ease, top, beat)
    if key not in _seen:
        if len(_seen) > 600:
            _seen.clear()
        _seen[key] = replace(ejecucion.check(s.kind, s.km, s.steps, run, track, easy_top=top, threshold=beat, ease=ease), heat=heat)
    found = _seen[key]
    if found.level in ("corta", "costo") and found.story != "apuro" and said_easy(a, s, date.fromisoformat(run.date)):
        return ejecucion.cared()
    return found


# ------------------------------------------------------------------ propuestas


@dataclass(frozen=True)
class Change:
    date: date
    before: str
    after: str


@dataclass(frozen=True)
class Proposal:
    id: str
    kind: str  # cuerpo | pausa | saltada | carga | larga | ritmos | mas
    title: str
    reason: str
    changes: tuple[Change, ...]
    plan: Plan  # cómo quedaría
    alt: Plan | None = None  # otra forma de resolverlo, si la hay
    alt_label: str = ""
    slower: bool = False  # baja los ritmos
    button: str = ""  # lo que dice el botón para aceptarlo desde «Cómo te fue»
    note: str = ""  # y qué va a cambiar, en una línea


def carry(old: Plan, sessions: Sequence[Session], today: date, **changes: Any) -> Plan:
    """El plan con sesiones nuevas desde hoy. Lo que ya estaba en tu Garmin pasa a la sesión nueva de ese día (se actualiza, no se
    duplica); lo que sobra se anota para borrarlo."""
    keep = [s for s in old.sessions if s.date < today]
    sent = {s.date: s.garmin for s in old.sessions if s.date >= today and s.garmin}
    fresh = []
    for s in sessions:
        linked = sent.pop(s.date, None) if s.kind != "descanso" else None
        fresh.append(replace(s, garmin=linked))
    mine, theirs = ([g for g in sent.values() if bool(g.get("ajeno")) is x] for x in (False, True))
    return replace(old, sessions=tuple(sorted([*keep, *fresh], key=lambda s: s.date)), drop=(*old.drop, *(int(g["id"]) for g in mine)),
                   lift=(*old.lift, *(int(g["agenda"]) for g in theirs if g.get("agenda"))),
                   parked=(*old.parked, *((int(g["id"]), str(g["fecha"])) for g in theirs)), **changes)


def _size(km: float) -> tuple[float, str]:
    size = max(round(km * 2) / 2, 3.0)
    return size, f"{fmt(size, 0 if size % 1 == 0 else 1)} km"


def _easy(s: Session, a: Analysis, km: float, note: str, kind: str = "suave") -> Session:
    """Esa sesión, pero suave y de ese largo."""
    size, text = _size(km)
    fit = carrera.fitness(a)
    speed = fit.easy_speed if fit else 2.2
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
        moved = replace(now, id=f"{later.date.isoformat()}-{now.kind}", date=later.date, week=later.week, note="Viene de otro día: ese día tu cuerpo pedía ir suave.")
        changes.append(Change(later.date, later.name, moved.name))
        reason += " La dejo para un día en que la puedas aprovechar."
    elif now.hard:
        reason += " Esta vez no la muevo a otro día: quedaría pegada a otra exigente, y una sesión menos no cambia tu carrera."
    fresh = [new if s is now else moved if moved is not None and s is later else s for s in sessions]
    title = "Hoy conviene descansar" if new.kind == "descanso" else "Hoy conviene ir suave"
    return Proposal(f"cuerpo-{today.isoformat()}", "cuerpo", title, reason, tuple(changes), carry(plan, fresh, today))


def goes_on(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> bool:
    """Tu VFC sigue baja, pero ya van varias veces en pocos días y no hay otra señal: el plan sigue, y el consejo del día no puede decir lo contrario."""
    today, rec = a.today.date, insights.recovery(a)
    now = next((f.session for f in seen if f.state == "hoy"), None)
    return (now is not None and now.hard and rec is not None and rec.level == "baja" and rec.day == today and len(rec.flags) == 1
            and _told(plan, today) >= PATIENCE and f"cuerpo-{today.isoformat()}" not in plan.answers and senales.alert(a) is None)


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
    if plan.unwell:  # los días en que no te sentías bien no cuentan como pausa: ya se ajustaron
        last = max(last, date.fromisoformat(plan.unwell["hasta"]))
    gap = (today - last).days
    missed = [f for f in seen if f.state == "sin-hacer" and f.session.date > last and f.session.kind != "descanso"]
    since = today - timedelta(days=CHECK_DAYS)
    asked = sum(f.owed for f in seen if since <= f.session.date < today)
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
    if plan.origin == "garmin":
        return _ease_back(plan, a, fit, start, title, reason)
    monday = insights.monday(start).isoformat()
    sessions, phases, ten_goal = carrera.build(plan.goal, fit, carrera.easy_hr(a), start, legs=carrera.leg_days(a), first_week=number,
                                               done_km=sum(km_of(r) for r in runs if r.date >= monday))
    old = [s for s in plan.sessions if s.date >= start]
    kept = [s for s in plan.sessions if today <= s.date < start]
    week, before = (sum(s.km for s in x if s.week == number + 1) for x in (sessions, old))
    if week and before > week * 1.1:
        reason += f" Te propongo {fmt(week, 0)} km la próxima semana en vez de {fmt(before, 0)}, y volver a subir desde ahí."
    new = carry(plan, [*kept, *sessions], today, phases=(*plan.phases[:number - 1], *phases), ten_start=fit.ten_s, ten_goal=ten_goal, paced=today)
    gentle = _gentle(plan, a, fit, start)
    reason += (" También puedes volver con dos semanas más livianas, todo suave, y seguir el plan como estaba." if gentle else "")
    return Proposal(f"pausa-{_fortnight(today)}", "pausa", title, reason + _goal_note(plan, a, fit), _changed(old, sessions), new,
                    gentle, "Volver suave y seguir el plan" if gentle else "")


def _gentle(plan: Plan, a: Analysis, fit: carrera.Fitness, start: date) -> Plan | None:
    """La otra salida después de una pausa: el plan como estaba, con dos semanas para volver (60% y 80%, todo suave)."""
    coming = [s for s in plan.sessions if s.date >= a.today.date]

    def lighter(s: Session) -> Session:
        share = next((x for days, x in BACK if 0 <= (s.date - start).days < days), None)
        if share is None or s.kind in ("carrera", "activacion", "descanso", "caminata"):
            return s
        return _easy(s, a, s.km * share, "Vuelves de unos días con menos kilómetros.", "largo" if s.kind == "largo" else "suave")

    fresh = [lighter(s) for s in coming]
    return carry(plan, fresh, a.today.date, paced=a.today.date, ten_start=fit.ten_s) if _changed(coming, fresh) else None


BACK = ((7, 0.6), (14, 0.8))  # al retomar un plan que trajiste: la primera semana al 60%, la segunda al 80%


def _ease_back(plan: Plan, a: Analysis, fit: carrera.Fitness, start: date, title: str, reason: str) -> Proposal | None:
    """Un plan que hizo otra persona no se rehace: se vuelve a él en dos semanas, primero suave y más corto."""
    coming = [s for s in plan.sessions if s.date >= a.today.date]

    def lighter(s: Session) -> Session:
        share = next((x for days, x in BACK if 0 <= (s.date - start).days < days), None)
        if share is None or s.kind in ("carrera", "activacion", "descanso", "caminata"):
            return s
        return _easy(s, a, s.km * share, "Vuelves de unos días con menos kilómetros.", "largo" if s.kind == "largo" else "suave")

    fresh = [lighter(s) for s in coming]
    changes = _changed(coming, fresh)
    if not changes:
        return None
    reason += " Te propongo dos semanas para volver: la primera con un 60% de los kilómetros y la segunda con un 80%, todo suave. Después sigue el plan que trajiste, tal cual."
    return Proposal(f"pausa-{_fortnight(a.today.date)}", "pausa", title, reason + _goal_note(plan, a, fit), changes,
                    carry(plan, fresh, a.today.date, paced=a.today.date, ten_start=fit.ten_s))


def _missed(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    """Ayer o anteayer no hiciste una sesión clave: se propone hacerla en un día suave de los próximos."""
    today, start = a.today.date, _start(a)
    gone = [f for f in seen if f.state == "sin-hacer" and f.session.hard and f.session.kind != "carrera" and 1 <= (today - f.session.date).days <= MISSED_DAYS]
    lost = [f.session for f in gone]
    if not lost or (plan.goal.date - today).days <= LAST_DAYS or _heavy(plan, a, seen) is not None:
        return None
    s = lost[-1]  # la más reciente: si hubo dos, la otra ya quedó atrás
    done = {f.session.id for f in seen if f.done}
    coming = [f.session for f in seen if f.session.date >= today]
    hard = [x.date for x in coming if x.hard and x.id not in done]
    spot = next((x for x in coming if x.id not in done and x.kind in EASY and start <= x.date and (x.date - s.date).days <= MOVE_DAYS
                 and x.date < plan.goal.date - timedelta(days=6) and all(abs((x.date - d).days) >= 2 for d in hard)), None)
    if spot is None:
        return None
    moved = replace(s, id=f"{spot.date.isoformat()}-{s.kind}", date=spot.date, week=spot.week, garmin=None,
                    note=f"Viene del {fmt_short(s.date, today)}: ese día no alcanzaste a hacerla.")
    fresh = [moved if x is spot else x for x in coming]
    why = "y ese día tu cuerpo pedía bajar" if gone[-1].excused else "y no la hiciste"
    reason = (f"El {fmt_short(s.date, today)} tocaba {s.name.lower()} {why}. Es de las sesiones que más te preparan, así que te propongo "
              f"hacerla el {fmt_short(spot.date, today)} en vez del rodaje suave.")
    return Proposal(f"saltada-{s.id}", "saltada", f"Recupera tu {carrera.NAMES[s.kind].lower()}", reason,
                    (Change(spot.date, spot.name, moved.name),), carry(plan, fresh, today))


def _fortnight_km(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> tuple[float, float, int]:
    """(kilómetros que corriste, los que pedía tu plan, en cuántos días) de las últimas dos semanas. La salida de hoy cuenta recién cuando la corres."""
    today = a.today.date
    first = max(today - timedelta(days=EXTRA_DAYS - 1), plan.start)
    ran = sum(km_of(r) for r in insights.runs(a) if first.isoformat() <= r.date <= today.isoformat())
    asked = sum(f.owed for f in seen if first <= f.session.date <= today and (f.done or f.session.date < today))
    return ran, asked, (today - first).days + 1


def over(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> str:
    """«corriste 49 km en dos semanas y tu plan pedía 41», si hiciste de más; "" si no."""
    ran, asked, days = _fortnight_km(plan, a, seen)
    if not asked or ran < asked * EXTRA:
        return ""
    return f"corriste {fmt(ran, 0)} km {'en dos semanas' if days > 10 else 'estos días'} y tu plan pedía {fmt(asked, 0)}"


def kept(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> bool | None:
    """¿Corriste, más o menos, lo que pedía tu plan estas dos semanas? None si recién parte y todavía no pide nada."""
    ran, asked, _ = _fortnight_km(plan, a, seen)
    return ran >= asked * KEPT if asked else None


def _strain(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> str:
    """Por qué la carga de estos días es demasiada para ti. "" si es la que pide tu plan y la llevas bien: esa ya estaba contemplada."""
    if said := over(plan, a, seen):
        return said
    rec = insights.recovery(a)
    if body := [f for f in (rec.flags if rec else ()) if "VFC" in f or "pulso" in f]:
        return join_words(body)
    last = next(iter(_measured(plan, seen)[-1:]), None)
    if last is not None and last.run is not None and _missed_it(last) and (a.today.date - date.fromisoformat(last.run.date)).days <= SESSION_DAYS:
        return "tu última sesión rápida te costó"
    return ""


def _heavy(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    """Días seguidos con la fatiga muy por encima de tu forma, y no solo por hacer lo que pide el plan: una semana más liviana."""
    today = a.today.date
    if (plan.goal.date - today).days <= LAST_DAYS or any(d.fatigue != "sobrecarga" for d in a.days[-HEAVY_DAYS:]) or not (strain := _strain(plan, a, seen)):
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
    reason = (f"Llevas {HEAVY_DAYS} días con la fatiga muy por encima de tu forma, y {strain}. Una semana con un 25% menos, y sin sesiones rápidas, te deja "
              "asimilar lo entrenado: es ahí cuando mejoras.")
    return Proposal(f"carga-{_fortnight(today)}", "carga", "Esta semana conviene aflojar", reason,
                    _changed(ahead, [s for s in fresh if start <= s.date < end]), carry(plan, fresh, today))


def _shorter(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    """La próxima larga quedó grande para lo que alcanzaste a correr este mes (te saltaste alguna, o la hiciste más corta): se acorta, y las que siguen crecen
    desde ahí. Sin esto, el plan pide un salto y después Pulsar avisa que te pasaste."""
    today, limit, fit = a.today.date, insights.run_limit(a), carrera.fitness(a)
    s = next((f.session for f in seen if f.state in ("hoy", "pendiente") and f.session.kind == "largo"), None)
    if s is None or limit is None or fit is None or not today <= s.date <= today + timedelta(days=LONG_AHEAD) or (s.date == today and carrera.ran_today(a)):
        return None
    most = carrera.half_down(limit.limit_km)
    if s.km - most < LONG_LESS:
        return None
    if plan.origin == "garmin" and not any(f.session.kind == "largo" and 0 < (today - f.session.date).days <= insights.SPIKE_WINDOW
                                           and (f.run is None or km_of(f.run) < f.session.km * KEPT) for f in seen):
        return None  # así subía el plan que trajiste: eso ya está dicho en «Cómo veo este plan»
    coming, done, fresh = [x for x in plan.sessions if x.date >= today], [limit.longest_km], []
    for x in coming:
        if x.kind == "largo":
            km = min(x.km, carrera.half_down(insights.next_long(max(done[-4:]))))
            x = _resized(x, a, km) if x.km - km >= 0.5 else x
            done.append(x.km)
        fresh.append(x)
    new = next(x for x in fresh if x.date == s.date)
    reason = (f"El {fmt_short(s.date, today)} tocan {_km(s.km)} y tu salida más larga de este último mes fue de {_km(round(limit.longest_km, 1))} ({fmt_short(date.fromisoformat(limit.longest_date), today)}). "
              f"Para subir de a poco te propongo {_km(new.km)}; las largas que siguen crecen desde ahí.")
    return Proposal(f"larga-{s.date.isoformat()}", "larga", "Acortemos tu próxima larga", reason, _changed(coming, fresh, 3), carry(plan, fresh, today))


def _km(value: float) -> str:
    return f"{fmt(value, 0 if value % 1 == 0 else 1)} km"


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


def _record(plan: Plan, a: Analysis, expected: float) -> tuple[float, str] | None:
    """Un tramo o una carrera, desde que se calcularon los ritmos, claramente mejor que lo que suponía el plan."""
    runs = [r for r in _runs(plan, a) if r.date > plan.paced.isoformat()]
    best = next(iter(carrera.efforts(runs, a.today.date, carrera.weekly_km(a))), None)
    if best is None or best[0] > expected * (1 - RECORD):
        return None
    ten, run, metres, seconds = best
    km = metres / 1000
    return ten, f"corriste {fmt(km, 0 if km % 1 == 0 else 1)} km en {insights.clock(seconds)} el {fmt_short(date.fromisoformat(run.date), a.today.date)}"


def _asked_since(plan: Plan) -> date:
    """Desde cuándo rigen los ritmos que pide. Un plan que trajiste de Garmin ya los pedía antes de que lo sumaras a Pulsar."""
    if plan.paced > plan.created:  # cambiaron ese día: lo que corriste antes de cambiarlos era con los otros
        return plan.paced + timedelta(days=1)
    return plan.start if plan.origin == "garmin" else plan.paced


def _open_from(plan: Plan, a: Analysis, seen: Sequence[Followed] | None = None) -> date:
    """Desde qué día se le puede cambiar el ritmo a una sesión. Si ya corriste la de hoy, desde mañana: lo que pedía es con lo que se midió."""
    today = a.today.date
    done = any(f.done and f.session.date == today for f in (follow(plan, a) if seen is None else seen))
    return today + timedelta(days=1) if done else today


def _measured(plan: Plan, seen: Sequence[Followed]) -> list[Followed]:
    """Tus sesiones rápidas medidas desde que rigen esos ritmos, de la más antigua a la más nueva."""
    since = _asked_since(plan).isoformat()
    return sorted((f for f in seen if f.check and f.check.ratio and f.run and f.run.date >= since), key=lambda f: f.run.date if f.run else "")


def _missed_it(f: Followed) -> bool:
    return f.check is not None and f.check.level in ("costo", "corta") and f.check.story != "apuro"


def _fell_short(f: Followed) -> bool:
    """¿No alcanzó por el ritmo que pedía? Si te apuraste más de lo pedido, o lo explica el calor de ese día, el ritmo estaba bien."""
    return _missed_it(f) and f.check is not None and not f.check.excused


def _by_sessions(plan: Plan, seen: Sequence[Followed]) -> tuple[float, str, frozenset[str]] | None:
    """(cuánto cambiar tus ritmos, por qué, en qué sesiones pasó) según cómo te salieron las últimas con ritmo. 1,02: un 2% más rápido."""
    done = _measured(plan, seen)
    last = done[-3:]
    up = [f for f in done[-2:] if f.check and f.check.level == "mejor"]
    down = [f for f in last if _fell_short(f)]

    def mean_ratio(found: Sequence[Followed]) -> float:
        ratios = [min(f.check.fair, UNFINISHED) if f.check.missing else f.check.fair for f in found if f.check and f.check.fair]
        return sum(ratios) / len(ratios)

    if len(up) == 2:
        return (1 + min(mean_ratio(up) - 1, MOST_STEP) * DAMP, f"tus últimas dos sesiones rápidas te salieron un {fmt((mean_ratio(up) - 1) * 100, 0)}% más rápidas que lo pedido",
                frozenset(f.session.kind for f in up))
    if len(down) >= 2 and down[-1] is last[-1]:
        return (1 - min(1 - mean_ratio(down), MOST_STEP) * DAMP, f"en {len(down)} de tus últimas {len(last)} sesiones rápidas no llegaste a lo pedido",
                frozenset(f.session.kind for f in down))
    return None


@dataclass(frozen=True)
class Demand:
    """Lo que pedía una sesión rápida contra lo que hoy se calcula para ti."""

    mine: float  # m/s: tu ritmo para tramos así
    factor: float  # por cuánto conviene multiplicar lo pedido; 1 si no pedía de más
    eased: tuple[float, float]  # m/s: el rango pedido, ya más suave
    below: float = 0.0  # cuánto más lento que lo tuyo iba lo pedido (0,03: un 3%)

    @property
    def high(self) -> bool:
        return self.factor < 1


def own_speed(kind: str, seconds: float, ten: float) -> float | None:
    """A qué velocidad conviene hacer un tramo de ese tipo y duración, según tus 10 km. None donde no hay una referencia: en los cambios cortos o en el ritmo de tu carrera."""
    if kind == "umbral":
        return carrera.threshold_speed(ten)
    return carrera.speed(ten, 3 if seconds <= 150 else 5 if seconds <= 420 else 10) if kind == "series" else None


def demand(a: Analysis, f: Followed) -> Demand | None:
    """¿Pedía más de lo que hoy puedes? None si no se puede saber."""
    fit, c = carrera.fitness(a), f.check
    if fit is None or fit.new or c is None or not c.reps:
        return None
    mine = own_speed(f.session.kind, sorted(r.seconds for r in c.reps)[len(c.reps) // 2], fit.ten_s)
    if mine is None:
        return None
    low, high = c.reps[0].asked
    gap = 1 - mine / ((low + high) / 2)
    factor = 1 - min(gap, MOST_STEP) * DAMP if gap >= HARD_ASK else 1.0
    return Demand(mine, factor, (snap(low * factor), snap(high * factor)), max(-gap, 0.0))


def snap(v: float) -> float:
    return 1000 / (round(1000 / v / SNAP_S) * SNAP_S)


KIND_WORDS = {"series": "series", "umbral": "sesiones de umbral", "cambios": "sesiones de cambios", "ritmo": "sesiones a ritmo de carrera"}


def _alone(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> tuple[Followed, Demand] | None:
    """Tu última sesión rápida, si no llegaste y además pedía más de lo que hoy se calcula para ti: con eso basta."""
    f = next(iter(_measured(plan, seen)[-1:]), None)
    if f is None or f.run is None or not _fell_short(f) or (a.today.date - date.fromisoformat(f.run.date)).days > SESSION_DAYS:
        return None
    found = demand(a, f)
    return (f, found) if found is not None and found.high else None


def _drift(plan: Plan, a: Analysis, seen: Sequence[Followed], fit: carrera.Fitness, expected: float) -> float:
    """Cuánto se alejó tu forma de la que contaba el plan (0,03: un 3% más lenta). Cuenta lo que cambió entre las dos fechas, medido igual en ambas, y nunca
    más que la distancia con lo que hoy se te muestra. Y si tu última sesión rápida salió como pedía, los ritmos no son mucho: eso pesa más que la cuenta."""
    today = a.today.date
    then, now = carrera.form(a, plan.paced), carrera.form(a, today)
    if not then or not now:
        return 0.0
    moved, said = now / then * plan.ten_start / expected - 1, fit.ten_s / expected - 1
    if moved * said <= 0:
        return 0.0
    last = next(iter(_measured(plan, seen)[-1:]), None)
    if said > 0 and last is not None and last.run is not None and not _missed_it(last) and (today - date.fromisoformat(last.run.date)).days <= WAIT_DAYS:
        return 0.0
    return min(moved, said, key=abs)


def _paces(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    """Corres mejor o peor que lo que suponía el plan: por un tramo o una carrera, por cómo te salen las sesiones o por tu forma."""
    today, days = a.today.date, (a.today.date - plan.paced).days
    if (plan.goal.date - today).days <= LAST_DAYS or days < QUICK_DAYS:
        return None
    fit = carrera.fitness(a)
    if fit is None:
        return None
    expected, brought = plan.ten_on(today), plan.origin == "garmin"
    record = _record(plan, a, expected)
    sessions = _by_sessions(plan, seen) if (today - _asked_since(plan)).days >= SESSION_DAYS else None
    alone = _alone(plan, a, seen) if record is None and (sessions is None or sessions[0] > 0.99) else None
    since = _open_from(plan, a, seen)
    if alone is not None:
        return _one_slower(plan, a, *alone, since)
    runs = sum(1 for r in _runs(plan, a) if r.date >= plan.paced.isoformat())
    shape = _drift(plan, a, seen, fit, expected) if days >= PACE_DAYS and runs >= PACE_RUNS and fit.solid else 0.0
    if record is not None:
        ten, because = record[0], record[1] if "10 km en" in record[1] else f"{record[1]}: equivale a 10 km en {insights.clock(record[0])}"
    elif sessions is not None and abs(1 - sessions[0]) >= 0.01:
        ten, because = expected / sessions[0], sessions[1]
        if brought and sessions[0] < 1:
            factors = dict.fromkeys(sessions[2], sessions[0])
            for f in _measured(plan, seen)[-3:]:  # y donde además pedía de más, lo que haga falta
                if _fell_short(f) and (own := demand(a, f)) is not None:
                    factors[f.session.kind] = min(factors[f.session.kind], own.factor)
                    if own.below >= MOST_BELOW:  # ya van bastante más lentas que lo tuyo: el ritmo no era el problema
                        del factors[f.session.kind]
                        break
            if not factors:
                return None
            return _slower_kinds(plan, today, since, factors, f"ritmos-{plan.paced.isoformat()}-{days // SESSION_DAYS}", because)
    elif (shape <= -FASTER or shape >= SLOWER) and abs(shape) > carrera.RATE_SURE * carrera.form_noise(a, plan.paced, today):  # lo que se mueve sola no es motivo
        ten, because = fit.ten_s, f"por tu ritmo y tu pulso de estas semanas, hoy correrías 10 km en {fit.said}"
    else:
        return None
    if ten > expected and fit.solid:
        ten = min(ten, fit.ten_s * (1 + MOST_BELOW))
        if ten < expected * 1.01:
            return None
    better = ten < expected
    rec = insights.recovery(a)
    if better and (a.today.fatigue == "sobrecarga" or (rec is not None and rec.level == "baja")):
        return None
    if better and any(_missed_it(f) and f.run and (today - date.fromisoformat(f.run.date)).days <= SESSION_DAYS for f in _measured(plan, seen)[-1:]):
        return None  # acabas de no llegar a los de ahora: no es momento de subirlos
    before = [s for s in plan.sessions if s.date >= since]
    if not any(s.kind in ("umbral", "series", "cambios") for s in before):
        return None
    changed = retime(plan, today, ten, "pulsar", because, since)
    after = [s for s in changed.sessions if s.date >= since]
    said = f"{because[:1].upper()}{because[1:]}. El plan contaba con {insights.clock(expected)} en 10 km."
    if better:
        title = "Vas mejor que el plan: subamos los ritmos"
        reason = f"{said} Tus próximas sesiones rápidas van más rápido; los kilómetros no cambian."
        o = carrera.outlook(replace(fit, ten_s=min(fit.ten_s, ten)), plan.goal.km, carrera.weeks_to(plan.goal.date, today), len(plan.goal.days))
        likely = carrera.nice(o.likely, plan.goal.km)
        if plan.goal.target and likely < plan.goal.target * 0.985:
            reason += f" Ya podrías apuntar a {insights.clock(likely)}: si quieres, cambia tu meta en «Cambiar mi plan»."
    else:
        title = "Bajemos un poco los ritmos"
        reason = f"{said} Con ritmos a tu medida de hoy, tus sesiones rápidas te van a servir más y te van a cansar menos.{_goal_note(plan, a, fit)}"
    return Proposal(f"ritmos-{plan.paced.isoformat()}-{days // SESSION_DAYS}", "ritmos", title, reason, _new_paces(before, after), changed, slower=not better,
                    button="" if better else "Bajar un poco mis ritmos", note="" if better else SLOWER_NOTE)


SLOWER_NOTE = "Tus tramos rápidos quedan un poco más lentos. Los kilómetros no cambian."


def _one_slower(plan: Plan, a: Analysis, f: Followed, asked: Demand, since: date) -> Proposal | None:
    """Una sesión que no salió y pedía de más: las próximas, un poco más lentas."""
    assert f.run is not None and f.check is not None
    today, what = a.today.date, KIND_WORDS[f.session.kind]
    low, high = f.check.reps[0].asked
    because = (f"el {fmt_short(date.fromisoformat(f.run.date), today)} no llegaste a lo que pedían tus {what}: "
               f"iban a {insights.pace((low + high) / 2)} y hoy calculo {insights.pace(asked.mine)} para ti")
    key = f"ritmos-{f.run.date}-{f.session.kind}"
    if plan.origin == "garmin":
        return _slower_kinds(plan, today, since, {f.session.kind: asked.factor}, key, because)
    before = [s for s in plan.sessions if s.date >= since]
    changed = retime(plan, today, plan.ten_on(today) / asked.factor, "pulsar", because, since)
    changes = _new_paces(before, [s for s in changed.sessions if s.date >= since])
    if not changes:
        return None
    return Proposal(key, "ritmos", "Bajemos un poco los ritmos", f"{because[:1].upper()}{because[1:]}. Con ritmos a tu medida de hoy te van a servir más y te van a cansar menos. "
                    "Los kilómetros no cambian.", changes, changed, slower=True, button="Bajar un poco mis ritmos", note=SLOWER_NOTE)


def _slower_kinds(plan: Plan, today: date, since: date, factors: Mapping[str, float], key: str, because: str) -> Proposal | None:
    """En un plan que trajiste, solo los tipos de sesión que no salieron, cada uno por su factor. Queda anotado cómo estaban, para poder deshacerlo."""
    kinds = set(factors)

    def slow(steps: Sequence[dict[str, Any]], factor: float) -> tuple[dict[str, Any], ...]:
        return tuple({**p, "pasos": list(slow(p["pasos"], factor))} if "x" in p else {**p, "v": [round(snap(v * factor), 3) for v in p["v"]]} if "v" in p else p for p in steps)

    before = [s for s in plan.sessions if s.date >= since]
    after = [replace(s, steps=slow(s.steps, factors[s.kind])) if s.kind in kinds else s for s in before]
    changes, moved = _new_paces(before, after), [s for s, new in zip(before, after) if new is not s]
    pairs = next(((x[0], y[0]) for s, new in zip(before, after) if new is not s and (x := ejecucion.fast_parts(s.steps)) and (y := ejecucion.fast_parts(new.steps))), None)
    if not changes or pairs is None:
        return None
    old_pace, new_pace = (round(2000 / (p[1] + p[2])) for p in pairs)
    entry = {"fecha": today.isoformat(), "antes": old_pace, "despues": new_pace, "quien": "pulsar", "por": because, "tipos": sorted(kinds),
             "previo": [plan.ten_start, plan.ten_goal, plan.paced.isoformat()], "pasos": {s.id: list(s.steps) for s in moved}}
    new = replace(carry(plan, after, since), ten_start=plan.ten_on(today), paced=today, pace_log=(*plan.pace_log, entry)[-PACE_LOG:])
    what = join_words([KIND_WORDS.get(k, "salidas") for k in sorted(kinds)])
    return Proposal(key, "ritmos", f"Bajemos un poco tus {what}", f"{because[:1].upper()}{because[1:]}. Las próximas van un poco más lentas; los kilómetros y el resto del plan no cambian.",
                    changes, new, slower=True, button=f"Bajar el ritmo de mis próximas {what}",
                    note=f"Quedan unos {new_pace - old_pace} s por km más lentas. Los kilómetros y lo demás no cambian.")


def _with_paces(plan: Plan, since: date, ten_start: float, ten_goal: float, paced: date) -> Plan:
    """El plan con otros 10 km de referencia: las sesiones rápidas que faltan cambian de ritmo; los kilómetros, no. Con un tiempo
    elegido como meta, tu ritmo de carrera tampoco cambia."""
    own = plan.goal.target is not None
    new = replace(plan, ten_start=ten_start, ten_goal=ten_goal, paced=paced)

    def again(s: Session) -> Session:
        fast = s.kind in ("umbral", "series", "cambios") or (not own and s.kind in ("ritmo", "largo", "activacion", "carrera"))
        return replace(s, steps=_scale(s.steps, plan.ten_on(s.date) / new.ten_on(s.date))) if fast else s

    return carry(new, [again(s) for s in plan.sessions if s.date >= since], since)


def retime(plan: Plan, today: date, ten: float, who: str, why: str, since: date | None = None) -> Plan:
    """Tus ritmos, desde hoy (o desde ``since``), como si corrieras 10 km en ``ten`` segundos. Queda anotado para poder deshacerlo."""
    own = plan.goal.target is not None
    entry = {"fecha": today.isoformat(), "antes": round(plan.ten_on(today)), "despues": round(ten), "quien": who, "por": why,
             "previo": [plan.ten_start, plan.ten_goal, plan.paced.isoformat()]}
    new = _with_paces(plan, since or today, ten, min(plan.ten_goal, ten) if own else ten * 0.97, today)
    return replace(new, pace_log=(*plan.pace_log, entry)[-PACE_LOG:])


PACE_LOG = 12  # cambios de ritmo que se recuerdan
NUDGE_MOST = 60  # segundos que se pueden mover de una vez, a mano
NUDGE_SPAN = 0.08  # y no más de esto lejos de lo que hoy dice el plan


def nudge(plan: Plan, a: Analysis, seconds: Any) -> tuple[Plan, str]:
    """Tú corriges tus ritmos: unos segundos más rápido o más lento en tus 10 km de referencia."""
    try:
        step = int(seconds)
    except (TypeError, ValueError):
        step = 0
    if not step or abs(step) > NUDGE_MOST:
        raise carrera.BadGoal(f"Elige entre 1 y {NUDGE_MOST} segundos.")
    today = a.today.date
    if today >= plan.goal.date:
        raise carrera.BadGoal("Tu plan ya terminó.")
    now = plan.ten_on(today)
    ten = now + step
    if abs(ten / plan.ten_start - 1) > NUDGE_SPAN and abs(ten / now - 1) > abs(now / plan.ten_start - 1):
        raise carrera.BadGoal("Es un cambio muy grande de una vez. Corre unas sesiones y deja que Pulsar lo ajuste con tus datos.")
    new = retime(plan, today, ten, "tú", "lo cambiaste tú", _open_from(plan, a))
    word = "más rápidos" if step < 0 else "más lentos"
    return new, f"Listo: ritmos {word}, como si hoy corrieras 10 km en {insights.clock(round(ten))}."


def undo_pace(plan: Plan, a: Analysis) -> tuple[Plan, str]:
    """Deshace el último cambio de ritmos: las sesiones que faltan vuelven a como estaban."""
    if not plan.pace_log:
        raise carrera.BadGoal("No hay cambios de ritmo para deshacer.")
    last = plan.pace_log[-1]
    start, goal, paced = last["previo"]
    today, since = a.today.date, _open_from(plan, a)
    if last.get("tipos"):  # solo cambiaron algunas sesiones: vuelven a sus pasos de antes
        kept = last.get("pasos") or {}
        fresh = [replace(s, steps=tuple(kept[s.id])) if s.id in kept else s for s in plan.sessions if s.date >= since]
        back = replace(carry(plan, fresh, since), ten_start=float(start), ten_goal=float(goal), paced=date.fromisoformat(paced))
    else:
        back = _with_paces(plan, since, float(start), float(goal), date.fromisoformat(paced))
    return replace(back, pace_log=plan.pace_log[:-1]), f"Listo: tus ritmos volvieron a como estaban antes del {fmt_short(date.fromisoformat(last['fecha']), today)}."


@dataclass(frozen=True)
class PaceStatus:
    key: str  # bien | delante | cuesta | variable | juntando
    word: str
    text: str
    items: tuple[Followed, ...]  # tus últimas sesiones rápidas medidas, de la más antigua a la más nueva


PACE_SHOWN = 5
PACE_WORDS = {"bien": "En tu ritmo", "delante": "Vas por delante", "cuesta": "Te están costando", "variable": "Variable", "juntando": "Juntando datos"}


def pace_status(seen: Sequence[Followed], today: date | None = None) -> PaceStatus:
    """Cómo vienen tus sesiones rápidas contra lo pedido: solo para mirar; los cambios los propone ``_paces``."""
    items = tuple(sorted((f for f in seen if f.check and f.check.ratio and f.run and f.session.kind in ("umbral", "series", "cambios", "ritmo")),
                         key=lambda f: f.run.date if f.run else ""))[-PACE_SHOWN:]
    if len(items) < 2:
        key, text = "juntando", "Con dos o tres sesiones rápidas medidas te digo cómo vas."
    else:
        ratios = [f.check.fair for f in items if f.check and f.check.fair]
        avg, spread = sum(ratios) / len(ratios), max(ratios) - min(ratios)
        ahead = sum(1 for f in items if f.check and f.check.level == "mejor")
        hard = sum(1 for f in items if f.check and f.check.level in ("costo", "corta") and not f.check.excused)
        known = all(f.run and f.run.weather for f in items)  # el calor de más ya no se cuenta: si se sabe el clima, no es eso
        if ahead * 2 > len(items) or avg >= 1.02:
            key, text = "delante", f"En promedio fuiste un {fmt((avg - 1) * 100, 0)}% más rápido que lo pedido. Si se mantiene, Pulsar te propone subir los ritmos."
        elif hard * 2 > len(items) or avg <= 0.98:
            key, text = "cuesta", f"En promedio fuiste un {fmt((1 - avg) * 100, 0)}% más lento que lo pedido. Si sigue así, Pulsar te propone bajarlos."
        elif spread > 0.06:
            key, text = "variable", "Unas te salen rápidas y otras lentas: pueden ser los cerros o el cansancio. Por ahora no cambio nada." if known else \
                "Unas te salen rápidas y otras lentas: puede ser el calor, los cerros o el cansancio. Por ahora no cambio nada."
        else:
            key, text = "bien", "Vas haciendo lo que pide el plan: los ritmos están bien para ti."
        if hot := next((f.run for f in reversed(items) if f.check and f.check.excused and f.run and f.run.weather), None):
            text += f" La del {fmt_short(date.fromisoformat(hot.date), today or date.fromisoformat(hot.date))} no cuenta para bajarlos: hacía {fmt(hot.weather.temp, 0)} °C."
    return PaceStatus(key, PACE_WORDS[key], text, items)


def _new_paces(before: Sequence[Session], after: Sequence[Session], limit: int = 3) -> tuple[Change, ...]:
    """Las próximas sesiones rápidas, con el ritmo de antes y el nuevo."""
    out = []
    for old, new in zip(before, after):
        a, b = (next(iter(ejecucion.fast_parts(s.steps)), None) for s in (old, new))
        if a and b and a != b and len(out) < limit:
            x, y = (insights.pace((p[1] + p[2]) / 2) for p in (a, b))
            out.append(Change(old.date, f"{old.name} a {x}", f"{new.name} a {y}"))
    return tuple(out)


def _more(plan: Plan, a: Analysis, seen: Sequence[Followed]) -> Proposal | None:
    """Haces todo el plan, te sobran piernas y tu cuerpo está bien: un poco más de kilómetros."""
    today, since = a.today.date, a.today.date - timedelta(days=CHECK_DAYS)
    fit, rec = carrera.fitness(a), insights.recovery(a)
    last = [f for f in seen if since <= f.session.date < today and f.session.kind != "descanso"]
    asked, made = sum(f.session.km for f in last), sum(km_of(r) for r in _runs(plan, a) if since <= date.fromisoformat(r.date) < today)
    if ((today - plan.paced).days < CHECK_DAYS or len(last) < 4 or not all(f.done for f in last) or made < asked * PLENTY or fit is None
            or rec is None or rec.level != "bien" or a.today.fatigue in ("cargado", "sobrecarga")):
        return None
    coming, done, longest = [s for s in plan.sessions if s.date >= today], [fit.longest_km], 0.0
    fresh = []
    for s in coming:
        phase = plan.phases[min(s.week, plan.weeks) - 1]
        if phase in ("puesta", "carrera") or s.kind not in ("suave", "rectas", "largo") or s.date == today or not s.steps or "m" not in s.steps[0]:
            fresh.append(s)
            continue
        km = s.km * MORE
        if s.kind == "largo":
            longest = max(done[-4:])
            km = carrera.half_down(min(km, insights.next_long(longest), carrera.long_cap(plan.goal.km, fit.easy_speed)))
            done.append(max(km, s.km))
        fresh.append(_longer(s, max(km, s.km), fit.easy_speed))
    changes = _changed(coming, fresh, 3)
    if len(changes) < 2:
        return None
    return Proposal(f"mas-{_fortnight(today)}", "mas", "Puedes con un poco más",
                    f"En dos semanas hiciste todas tus sesiones y corriste {fmt(made, 0)} km, más que los {fmt(asked, 0)} del plan, y tu cuerpo se recupera bien. Te propongo sumar "
                    f"cerca de un {fmt((MORE - 1) * 100, 0)}% a tus salidas suaves y largas. Las rápidas no cambian.", changes, carry(plan, fresh, today, paced=today, ten_start=plan.ten_on(today)))


def _longer(s: Session, km: float, speed: float) -> Session:
    """La misma salida, con más kilómetros suaves."""
    return s if _size(km)[0] <= s.km else _stretched(s, km, speed)


def _stretched(s: Session, km: float, speed: float) -> Session:
    """La misma salida, de ese largo: cambia la parte suave del principio, no lo que va a ritmo."""
    size, text = _size(km)
    extra = round((size - s.km) * 1000)
    steps = ({**s.steps[0], "m": s.steps[0]["m"] + extra}, *s.steps[1:])
    tail = s.name.split(" km", 1)[1] if " km" in s.name else ""
    return replace(s, km=size, steps=steps, seconds=s.seconds + round(extra / speed / 60) * 60, name=f"{carrera.NAMES[s.kind]} {text}{tail}")


SHORTER_NOTE = "Más corta: tu salida más larga del mes quedó por debajo de lo que suponía el plan."
WARM_M = 3000  # metros suaves que tienen que quedar antes de un final a ritmo; si no caben, la larga va toda suave


def _resized(s: Session, a: Analysis, km: float) -> Session:
    """Una larga más corta. Conserva su final a ritmo si todavía queda antes un buen trozo suave."""
    first, fit = (s.steps[0] if s.steps else {}), carrera.fitness(a)
    if "v" in first or "m" not in first or first["m"] - (s.km - km) * 1000 < WARM_M:
        return _easy(s, a, km, SHORTER_NOTE, "largo")
    return replace(_stretched(s, km, fit.easy_speed if fit else 2.2), note=SHORTER_NOTE)


CARED_DAYS = 21  # tras cuidar una zona al correr (trote.py), cuánto se espera antes de proponer más kilómetros


def _cared(a: Analysis) -> bool | None:
    """¿Cuidas una zona al correr? None: ya no, pero hace poco."""
    if a.run_ache.get("actual"):
        return True
    since = (a.today.date - timedelta(days=CARED_DAYS)).isoformat()
    return None if any(str(x.get("fin") or "") >= since for x in a.run_ache.get("hechas") or [] if isinstance(x, dict)) else False


def proposal(plan: Plan | None, a: Analysis) -> Proposal | None:
    """El cambio que conviene hoy, si de verdad hace falta y todavía no lo respondiste."""
    if plan is None or a.today.date >= plan.goal.date or calming(plan, a.today.date) or _cared(a):
        return None
    seen = follow(plan, a)
    for look in (lambda: _body(plan, a, seen), lambda: _pause(plan, a, seen), lambda: _heavy(plan, a, seen), lambda: _missed(plan, a, seen), lambda: _shorter(plan, a, seen), lambda: _paces(plan, a, seen),
                 lambda: _more(plan, a, seen) if _cared(a) is False else None):
        found = look()
        if found is not None and found.id not in plan.answers:
            return found
    return None


GONE = "Ese cambio ya no hace falta: tus datos se actualizaron. Vuelve a mirar tu plan."


def answer(plan: Plan, a: Analysis, proposal_id: str, accept: bool | str) -> Plan:
    """Aplica el cambio, su otra forma («suave») o lo descarta. BadGoal si ya no corresponde."""
    found = proposal(plan, a)
    if found is None or found.id != proposal_id or (accept == "suave" and found.alt is None):
        raise carrera.BadGoal(GONE)
    chosen = found.alt if accept == "suave" else found.plan if accept else plan
    return replace(chosen, answers={**plan.answers, found.id: "suave" if accept == "suave" else "si" if accept else "no"})


# ------------------------------------------------------------------ «No me siento bien»
# Tú dices qué tienes, por cuántos días, cuánto bajar y cómo volver. Mientras dura (y en la vuelta) Pulsar no propone otros cambios.

UNWELL_DAYS = (3, 14)
REASONS = {  # motivo -> (nivel, vuelta) que se sugieren
    "cansancio": ("suave", "normal"), "resfrio": ("corto", "normal"), "enfermo": ("nada", "lenta"), "molestia": ("suave", "lenta")}
REASON_WORDS = {"cansancio": "cansancio", "resfrio": "un resfrío", "enfermo": "estar enfermo", "molestia": "una molestia"}
LEVEL_WORDS = {"facil": "sin sesiones rápidas", "suave": "solo suave y más corto", "corto": "solo trotes suaves y cortos", "nada": "sin correr"}
RETURNS = {"lenta": ((7, 0.6), (14, 0.8)), "normal": ((7, 0.8),), "rapida": ()}  # después: días y parte de los kilómetros, todo suave
RETURN_WORDS = {"lenta": "dos semanas de vuelta (60% y 80%)", "normal": "una semana de vuelta (80%)", "rapida": "sin vuelta: sigue el plan"}
SHORT_KM = 6.0


def calming(plan: Plan, today: date) -> bool:
    """¿Estás en los días de malestar o en la vuelta?"""
    return bool(plan.unwell) and today <= date.fromisoformat(plan.unwell["calma"])


def unwell_now(plan: Plan, today: date) -> bool:
    """¿Estás en los días de malestar? La vuelta ya no cuenta."""
    return bool(plan.unwell) and today <= date.fromisoformat(plan.unwell["hasta"])


def _lower(s: Session, a: Analysis, level: str, ache: bool, note: str) -> Session:
    if level == "nada":
        return _rest(s, note)
    if level == "corto":
        return _easy(s, a, min(s.km * 0.6, SHORT_KM), note)
    if level == "facil":
        return _easy(s, a, s.km * 0.9, note, "largo" if s.kind == "largo" else "suave") if s.hard else s
    share = (0.7 if ache else 0.85) if s.kind == "largo" else 0.8 if s.hard or ache else 0.9  # «suave»
    return _easy(s, a, s.km * share, note, "largo" if s.kind == "largo" else "suave")


def _back(s: Session, a: Analysis, start: date, steps: tuple[tuple[int, float], ...]) -> Session:
    share = next((x for days, x in steps if 0 <= (s.date - start).days < days), None)
    if share is None or s.kind in ("carrera", "activacion", "descanso", "caminata"):
        return s
    return _easy(s, a, s.km * share, BACK_NOTE, "largo" if s.kind == "largo" else "suave")


def unwell(plan: Plan, a: Analysis, data: Any) -> tuple[Plan, str]:
    """Baja el plan por unos días y prepara la vuelta. Las sesiones de antes quedan guardadas para volver a ellas."""
    if not isinstance(data, dict):
        raise carrera.BadGoal("No se entendió. Vuelve a intentar.")
    reason = data.get("motivo") if data.get("motivo") in REASONS else "cansancio"
    level = data.get("nivel") if data.get("nivel") in LEVEL_WORDS else REASONS[reason][0]
    way = data.get("vuelta") if data.get("vuelta") in RETURNS else REASONS[reason][1]
    try:
        days = int(data.get("dias") or 0)
    except (TypeError, ValueError):
        days = 0
    if not UNWELL_DAYS[0] <= days <= UNWELL_DAYS[1]:
        raise carrera.BadGoal(f"Elige entre {UNWELL_DAYS[0]} y {UNWELL_DAYS[1]} días. Si es más, quita el plan y arma otro cuando vuelvas.")
    today = a.today.date
    if today >= plan.goal.date:
        raise carrera.BadGoal("Tu plan ya terminó.")
    base = _restored(plan, today)
    end = today + timedelta(days=days - 1)
    calm = end + timedelta(days=max((d for d, _ in RETURNS[way]), default=0))
    done = {f.session.id for f in follow(base, a) if f.done}
    note = f"Por {REASON_WORDS[reason]}: {LEVEL_WORDS[level]}."
    coming = [s for s in base.sessions if s.date >= today]
    fresh = []
    for s in coming:
        if s.id in done or s.kind in ("carrera", "activacion", "descanso"):
            fresh.append(s)
        elif s.date <= end:
            fresh.append(_lower(s, a, level, reason == "molestia", note))
        else:
            fresh.append(_back(s, a, end + timedelta(days=1), RETURNS[way]))
    held = tuple(s for s, new in zip(coming, fresh) if new is not s)
    info = {"motivo": reason, "nivel": level, "vuelta": way, "desde": today.isoformat(), "hasta": end.isoformat(), "calma": calm.isoformat()}
    new = carry(base, fresh, today, unwell=info, held=held)
    said = f"Listo: hasta el {fmt_short(end, today)}, {LEVEL_WORDS[level]}; después, {RETURN_WORDS[way]}."
    if plan.goal.date <= calm:
        said += " Tu carrera cae en estos días: si no te sientes bien ese día, no la corras a fondo."
    return new, said


def _restored(plan: Plan, today: date) -> Plan:
    """El plan con las sesiones de antes del último «No me siento bien», de hoy en adelante."""
    if not plan.held:
        return plan
    now = {s.date: s for s in plan.sessions}
    # lo que está en tu Garmin es la versión ajustada: la de antes toma su vínculo, para que el reloj se ponga al día
    back = {s.date: replace(s, garmin=now[s.date].garmin) for s in plan.held
            if s.date >= today and s.date in now and _by_unwell(now[s.date])}  # lo que moviste después a mano, queda como lo dejaste
    sessions = [x for x in plan.sessions if x.date < today or x.date not in back] + list(back.values())
    return replace(plan, sessions=tuple(sorted(sessions, key=lambda x: x.date)), held=(), unwell={})


BACK_NOTE = "Vuelves de unos días sin sentirte bien."


def _by_unwell(s: Session) -> bool:
    return s.note.startswith("Por ") or s.note == BACK_NOTE


def recovered(plan: Plan, a: Analysis) -> tuple[Plan, str]:
    """«Ya estoy bien»: lo de hoy queda como estaba (nadie pasa de un trote corto a unas series el mismo día) y desde mañana, la vuelta que elegiste y tu plan de antes."""
    today = a.today.date
    if not unwell_now(plan, today):
        raise carrera.BadGoal("Tu plan ya no está ajustado por malestar.")
    way = plan.unwell["vuelta"]
    base = _restored(plan, today)
    done = {f.session.id for f in follow(base, a) if f.done}
    coming = [s for s in base.sessions if s.date >= today]
    kept = {s.date: s for s in plan.sessions if s.date == today and _by_unwell(s)}
    fresh = [s if s.id in done else replace(kept[s.date], note=BACK_NOTE) if s.date in kept else _back(s, a, today, RETURNS[way]) for s in coming]
    held = tuple(s for s, new in zip(coming, fresh) if new is not s)
    calm = today + timedelta(days=max((d for d, _ in RETURNS[way]), default=0) - 1)
    info = {**plan.unwell, "hasta": (today - timedelta(days=1)).isoformat(), "calma": max(calm, today - timedelta(days=1)).isoformat()}
    said = ("Qué bueno. " + ("Lo de hoy queda como estaba. " if kept else "")
            + (f"Vuelves de a poco: {RETURN_WORDS[way]}." if RETURNS[way] else "Desde mañana sigue tu plan de antes." if kept else "Sigue tu plan de antes."))
    return carry(base, fresh, today, unwell=info, held=held), said


# ------------------------------------------------------------------ lo que cambias tú

MOVE_REACH = 7  # una sesión se puede mover hasta una semana antes o después


def _open(plan: Plan, a: Analysis, session_id: str) -> Session:
    s = next((x for x in plan.sessions if x.id == session_id), None)
    done = {f.session.id for f in follow(plan, a) if f.done}
    if s is None or s.id in done or s.date < a.today.date or s.kind == "descanso":
        raise carrera.BadGoal("Esa sesión ya cambió o ya pasó. Vuelve a mirar tu plan.")
    if s.kind == "carrera":
        raise carrera.BadGoal("La carrera no se mueve: si cambió la fecha, arma el plan de nuevo con «Cambiar mi plan».")
    return s


def move_days(plan: Plan, a: Analysis, s: Session) -> list[date]:
    """Los días a los que se puede mover: desde hoy (o mañana, si ya corriste), hasta una semana antes o después, sin otra salida
    ese día, antes de la carrera y, si es exigente, fuera de los últimos días."""
    start, taken = _start(a), {x.date for x in plan.sessions if x.kind != "descanso" and x.id != s.id}
    last = plan.goal.date - timedelta(days=carrera.CALM_DAYS + 1 if s.hard else 1)
    days = (s.date + timedelta(days=k) for k in range(-MOVE_REACH, MOVE_REACH + 1))
    return [d for d in days if start <= d <= last and d != s.date and d not in taken]


def move(plan: Plan, a: Analysis, session_id: str, day: date) -> tuple[Plan, str]:
    """Tu sesión, en otro día. Lo que no conviene se dice, pero se hace: tú decides."""
    s = _open(plan, a, session_id)
    if day not in move_days(plan, a, s):
        raise carrera.BadGoal("Ese día no se puede: ya tiene otra salida, ya pasó, está muy lejos o es muy cerca de la carrera.")
    moved = replace(s, id=f"{day.isoformat()}-{s.kind}", date=day, week=plan.week_of(day))
    sessions = tuple(sorted([moved if x is s else x for x in plan.sessions if not (x.date == day and x.kind == "descanso")], key=lambda x: x.date))
    warn = []
    if s.hard:
        near = next((x for x in sessions if x.hard and x is not moved and abs((x.date - day).days) == 1), None)
        if near is not None:
            warn.append(f"Queda pegada a {near.name.lower()} del {fmt_short(near.date, a.today.date)}: dos días exigentes seguidos cansan más de lo que suman.")
        if (day - timedelta(days=1)).weekday() in carrera.leg_days(a):
            warn.append("Es el día después de tu pierna en el gimnasio: puede costarte más.")
    said = f"Listo: {s.name} quedó para el {fmt_short(day, a.today.date)}."
    return replace(plan, sessions=sessions), " ".join([said, *warn])


def easy_spot(plan: Plan, a: Analysis, s: Session) -> Session | None:
    """La salida suave de los días que siguen donde cabe una sesión clave, sin que quede pegada a otra ni cerca de la carrera."""
    if not s.hard:
        return None
    coming = [x for x in plan.sessions if x.date >= a.today.date]
    done = {f.session.id for f in follow(plan, a) if f.done}
    hard = [x.date for x in coming if x.hard and x is not s and x.id not in done]
    return next((x for x in coming if x.id not in done and x.kind in EASY and _start(a) <= x.date and 1 <= (x.date - s.date).days <= MOVE_DAYS
                 and x.date < plan.goal.date - timedelta(days=6) and all(abs((x.date - d).days) >= 2 for d in hard)), None)


GENTLE, GENTLE_HARD, GENTLE_KM, SHORT_ENOUGH = 0.6, 0.5, 6.0, 3.5  # reglas de Pulsar: una suave queda en el 60%; una clave que no cabe después, en la mitad
GENTLER = "Más suave: lo pediste tú."


def can_ease(s: Session) -> bool:
    return s.hard or s.kind in ("suave", "rectas") and s.km > SHORT_ENOUGH


def _plain(s: Session) -> str:
    return s.name.replace("Rodaje", "Trote").lower()


def gentle(plan: Plan, a: Analysis, session_id: str) -> tuple[Plan, str]:
    """«Hoy me siento mal, pero puedo salir»: una sesión clave se cambia por la próxima suave donde quepa; si no cabe, o ya era suave, queda más corta."""
    s, today = _open(plan, a, session_id), a.today.date
    if not can_ease(s):
        raise carrera.BadGoal("Esa salida ya es corta y suave. Si no te sientes bien, toca «Hoy no puedo».")
    spot, when = easy_spot(plan, a, s), "hoy" if s.date == today else f"el {fmt_short(s.date, today)}"
    if spot is None:
        calm = _easy(s, a, min(s.km * GENTLE_HARD, GENTLE_KM) if s.hard else s.km * GENTLE, GENTLER)
        fresh = [calm if x is s else x for x in plan.sessions if x.date >= today]
        return carry(plan, fresh, today), f"Listo: {when}, {_plain(calm)}." + (" La otra no cabía en los próximos días: una menos no cambia tu carrera." if s.hard else "")
    calm = _easy(s, a, spot.km, GENTLER)  # los mismos kilómetros de ese día, siempre sin aceleraciones
    moved = replace(s, id=f"{spot.date.isoformat()}-{s.kind}", date=spot.date, week=spot.week, garmin=None, note=f"Viene del {fmt_short(s.date, today)}: la cambiaste tú.")
    fresh = [calm if x is s else moved if x is spot else x for x in plan.sessions if x.date >= today]
    return carry(plan, fresh, today), f"Listo: {when}, {_plain(calm)}. {s.name} pasa al {fmt_short(spot.date, today)}."


def skip(plan: Plan, a: Analysis, session_id: str) -> tuple[Plan, str]:
    """«No puedo hacerla»: si es clave, pasa a un día suave cercano; si no cabe o es suave, se saca."""
    s, today = _open(plan, a, session_id), a.today.date
    coming, spot = [x for x in plan.sessions if x.date >= today], easy_spot(plan, a, s)
    note = "La sacaste del plan."
    fresh = []
    for x in coming:
        if x is s:
            fresh.append(_rest(x, note))
        elif spot is not None and x is spot:
            fresh.append(replace(s, id=f"{x.date.isoformat()}-{s.kind}", date=x.date, week=x.week, garmin=None,
                                 note=f"Viene del {fmt_short(s.date, today)}: ese día no podías."))
        else:
            fresh.append(x)
    if spot is not None:
        said = f"La pasé al {fmt_short(spot.date, today)}, en vez de {spot.name.lower()}."
    elif s.hard:
        said = "No cabe en los próximos días sin quedar pegada a otra exigente, así que la saqué. Una sesión menos no cambia tu carrera."
    else:
        said = "La saqué: no hace falta recuperarla."
    return carry(plan, fresh, today), said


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
