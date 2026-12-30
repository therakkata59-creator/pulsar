# Escrito por Matías Hernán
"""«Tengo una molestia», al correr: tus próximas salidas pasan a trote y caminata, y vuelves a tu plan por pasos.

Las respuestas y la regla para subir, quedarse o bajar son las del gimnasio (molestia.py). Aquí están los pasos y lo que cambia en tu plan:

* 0: no trotas. Cuando moleste poco, vuelves al paso 1.
* 1 a 4: caminas 5 min y alternas trote con caminata. Los tramos de trote se alargan (2, 4, 6 y 9 min) y la salida dura de la mitad al 80% de la tuya.
* 5: seguido y suave, con el 90% de los kilómetros.
* 6: tu plan completo. Lo rápido vuelve aquí, al final.

Que primero vuelvan los minutos y después la velocidad, partiendo con trote y caminata, es lo que recomiendan quienes tratan esas lesiones (Warden y cols., 2021; George y cols., 2024).
Los minutos y porcentajes, no: son una regla de Pulsar, y así se dice en «Cómo se calcula».

Tu plan se cambia de verdad, para que el reloj te guíe. Las sesiones de antes quedan guardadas en ``Plan.cared``: cada vez se parte de ellas (``base``) y se
vuelven a adaptar (``over``), así que repetirlo da lo mismo. Se cuenta con que todo irá bien: por eso se ve cuándo vuelves, y si algo no va bien se corre solo.
Convive con «No me siento bien» (ajustes.py): primero va ese ajuste y encima, este. Un resfrío se dice en la misma hoja: con un plan baja tus salidas ese
ajuste y, sin un plan, se dice cuánto trotar (resfrio.py).
"""

from __future__ import annotations

import html
import json
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import median
from typing import Any

from . import ajustes, analysis, carrera, insights, molestia, resfrio, rodilla
from .analysis import Analysis
from .carrera import Plan, Session
from .formats import fmt, fmt_short
from .molestia import GOOD, LAST, Ache

KEY = "molestia_correr"  # en la tabla meta
ZONES = {k: replace(z, spots=tuple(s for s in z.spots if s[0] == "b")) if k == "pantorrilla" else z
         for k in ("lumbar", "cadera", "muslo", "isquios", "rodilla", "canilla", "pantorrilla", "tobillo") for z in [molestia.ZONES.get(k) or molestia.RUN_ONLY[k]]}
SIGNS = "duele en un punto del hueso, duele más mientras más corres, duele de noche, cojeas o hay hinchazón"
_UP = "Evita las subidas: cargan más esa zona. Dar pasos más cortos y seguidos la carga menos."
TIPS = {"rodilla": "Evita las bajadas y la velocidad: cargan más esa zona. Dar pasos más cortos y seguidos la carga menos.", "canilla": _UP, "pantorrilla": _UP, "tobillo": _UP,
        "cadera": "Dar pasos más cortos y seguidos carga menos esa zona. Elige terreno parejo."}
TIP = "Elige terreno parejo y deja la velocidad para el final."


@dataclass(frozen=True)
class Step:
    run: int  # minutos de trote
    walk: int  # y de caminata
    share: float  # cuánto dura, contra tu salida
    most: int  # veces, como mucho
    least: int = 3


STEPS = {1: Step(2, 2, 0.5, 6), 2: Step(4, 2, 0.6, 6), 3: Step(6, 1, 0.7, 7), 4: Step(9, 1, 0.8, 7, 2)}
FLAT, FLAT_SHARE = 5, 0.9  # seguido y suave
SHOWN = (0, 25, 40, 60, 75, 90, 100)  # el trote de cada paso contra el de tu salida, más o menos: el alto de las barras de la hoja
SHORT = ("", "2 y 2", "4 y 2", "6 y 1", "9 y 1", "Suave", "Todo")
WARM_S = 300  # caminando, antes de trotar
REST_DAYS = 3  # mientras descansa, estos días van sin correr; lo que sigue supone que ya puedes
USUAL_DAYS, USUAL_MIN, USUAL_MAX = 56, 20, 60  # sin un plan: tu salida típica, en minutos
FIXED = ("carrera", "activacion", "descanso")  # tu carrera y su víspera no se tocan: ahí decides tú


# ------------------------------------------------------------------ lo que dijiste


def read(value: Any) -> Ache | None:
    return molestia.read(value, ZONES)


def current(a: Analysis) -> Ache | None:
    return read(a.run_ache.get("actual")) if a.run_ache.get("actual") else None


def _every(saved: Mapping[str, Any]) -> list[Ache]:
    past = saved.get("hechas")
    return [x for v in (*(past if isinstance(past, list) else []), saved.get("actual")) if v and (x := read(v))]


def _step_of(saved: Mapping[str, Any], day: date, start: str) -> tuple[Ache, int] | None:
    """Con qué paso fue esa salida, si entonces cuidabas una zona."""
    for x in reversed(_every(saved)):
        if start > x.since and x.start <= day + timedelta(days=1) and (x.end is None or start <= x.until):
            return x, x.step_on(day)
    return None


def walked(saved: Mapping[str, Any], runs: Iterable[tuple[int, str, str]]) -> frozenset[int]:
    """Las salidas con trote y caminata: su ritmo contra su pulso no dice nada de tu forma. ``runs``: (número, día, cuándo partió)."""
    if not _every(saved):
        return frozenset()
    return frozenset(n for n, day, start in runs if (found := _step_of(saved, date.fromisoformat(day), start)) and found[1] < FLAT)


def cared(a: Analysis, x: analysis.ActivityMetrics) -> Ache | None:
    """La zona que cuidabas en esa salida, si fue con trote y caminata."""
    found = _step_of(a.run_ache, date.fromisoformat(x.date), x.start) if insights.is_run(x) else None
    return found[0] if found and found[1] < FLAT else None


def named(step: int) -> str:
    """«trotas 4 min y caminas 2»."""
    s = STEPS.get(step)
    return f"trotas {s.run} min y caminas {s.walk}" if s else "seguido y suave" if step == FLAT else "a tu ritmo de siempre"


def save(conn: sqlite3.Connection, a: Analysis, value: Any) -> str:
    """Un cambio y qué decir. ValueError, con un mensaje para mostrar, si no se puede."""
    if not isinstance(value, Mapping):
        raise ValueError(molestia.BAD)
    today, now = a.today.date, molestia.saved(conn, KEY)
    latest = max((r.start for r in a.activities if insights.is_run(r)), default="")
    past = [x for x in now.get("hechas") or [] if read(x)] if isinstance(now.get("hechas"), list) else []
    if "empezar" in value:
        if read(now.get("actual")):
            raise ValueError("Ya estás cuidando una zona. Ciérrala antes de empezar con otra.")
        made = molestia.begin(value["empezar"], today, latest, ZONES)
        molestia._store(conn, {"actual": made, "hechas": past[-molestia.KEEP:]}, KEY)
        x = read(made)
        if x.first == 0:
            return f"Listo: descansas {x.name} y dejas de trotar unos días."
        return f"Listo: cuido {x.name}. En tu próxima salida {named(x.first)}."
    going = now.get("actual")
    x = read(going)
    if x is None:
        raise ValueError("Esa molestia ya está cerrada. Recarga la página.")
    if "punto" in value:
        molestia._store(conn, {"actual": {**going, **molestia._spots(x.zone, value["punto"])}, "hechas": past[-molestia.KEEP:]}, KEY)
        return "Listo: anoté dónde duele."
    fresh, said = (dict(going), "") if value.get("fin") is True else molestia.heard(dict(going), x, value, today, named)
    x = read(fresh)
    if value.get("fin") is True or ("dolor" in value or "manana" in value) and x.done(today):
        molestia._store(conn, {"hechas": [*past, {**fresh, "fin": today.isoformat(), "hasta": latest}][-molestia.KEEP:]}, KEY)
        return f"Listo: con {x.name} vuelves a correr como siempre."
    molestia._store(conn, {"actual": fresh, "hechas": past[-molestia.KEEP:]}, KEY)
    before, after = read(going).walk(today)[0], x.walk(today)[0]
    if after != before and "paso" not in value:
        return f"Mejor no trotes hasta que moleste {x.rest_until} o menos." if after == 0 else f"{'Subes' if after > before else 'Bajas'} al paso {after}: {named(after)}."
    return said


# ------------------------------------------------------------------ una salida, según el paso


def _flat(steps: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [q for p in steps for q in (p["pasos"] if "x" in p else [p])]


def _speed(a: Analysis) -> float:
    fit = carrera.fitness(a)
    return fit.easy_speed if fit else 2.2


def _beat(a: Analysis, s: Session) -> tuple[int, int]:
    """El pulso suave que ya traía esa sesión: así no cambia cada día. Si no lo dice, el tuyo de hoy."""
    return next((tuple(p["fc"]) for p in _flat(s.steps) if p["k"] == "rodaje" and p.get("fc")), None) or carrera.easy_hr(a)


def _intervals(a: Analysis, s: Session, step: int, speed: float) -> Session:
    """Esa sesión, en trote y caminata."""
    how = STEPS[step]
    jogs = [p for p in _flat(s.steps) if p["k"] == "rodaje"]
    run = min(how.run, max((round(p["s"] / 60) for p in jogs if "s" in p), default=how.run)) if s.kind == "caminata" else how.run  # si tu plan ya era con caminata, no más que eso
    fits = int((s.seconds - WARM_S) / 60 / (run + how.walk))  # con la caminata del comienzo, sin durar más que la tuya
    times = min(max(min(round(s.seconds / 60 * how.share / (run + how.walk)), fits), how.least), how.most)
    steps = ({"k": "caminar", "s": WARM_S}, carrera.repeat(times, carrera.easy_step(_beat(a, s), s=run * 60), {"k": "caminar", "s": how.walk * 60}))
    km, seconds = carrera.measure(steps, speed)
    return replace(s, kind="caminata", km=max(carrera._half(km), 0.5), seconds=round(seconds), steps=steps, name=f"{carrera.NAMES['caminata']} {times} × {run} min")


def adapt(a: Analysis, s: Session, step: int, note: str, speed: float) -> Session:
    """Una sesión de tu plan, a la medida del paso. Conserva su identificador: es la misma, más liviana."""
    if step >= LAST or step == FLAT and s.kind == "caminata":
        return s
    if step == FLAT:
        calm = ajustes._easy(s, a, s.km * FLAT_SHARE, note, "largo" if s.kind == "largo" else "suave")
        return replace(calm, id=s.id, steps=(carrera.easy_step(_beat(a, s), km=calm.km),))
    return replace(_intervals(a, s, step, speed), note=note)


def _rest(s: Session, note: str) -> Session:
    return replace(ajustes._rest(s, note), id=s.id)


# ------------------------------------------------------------------ tu plan


def _done(plan: Plan, a: Analysis) -> set[str]:
    return {f.session.id for f in ajustes.follow(plan, a) if f.done}


def base(plan: Plan, a: Analysis) -> Plan:
    """El plan con las sesiones de antes de cuidarte, de hoy en adelante. Lo que ya corriste queda como lo hiciste."""
    if not plan.cared:
        return plan
    done, today = _done(plan, a), a.today.date
    before = {s.id: s for s in plan.cared if s.date >= today and s.id not in done}
    # lo que está en tu Garmin es la versión de ahora: la de antes toma su vínculo, para que el reloj se ponga al día
    return replace(plan, cared=(), sessions=tuple(replace(before[s.id], garmin=s.garmin) if s.id in before else s for s in plan.sessions))


def _up(step: int, good: int) -> tuple[int, int]:
    """Una salida buena más."""
    return (step + 1, 0) if good + 1 >= GOOD and step < LAST else (step, good + 1)


def over(plan: Plan, a: Analysis) -> Plan:
    """El plan con tus próximas salidas a la medida de la zona que cuidas. Sin ninguna, el de antes."""
    before = {s.id: s for s in plan.sessions}
    plan, x, today = base(plan, a), current(a), a.today.date
    if x is None or today > plan.goal.date:
        return plan
    sure = x.walk(today)[0]  # tu próxima salida va en el paso que ya se sabe; las demás suponen que todo irá bien
    step, good = x.walk(today + timedelta(days=1))
    if step and (asked := question(a, x)) and asked[0] == "sesion":
        step, good = _up(step, good)
    ran = [date.fromisoformat(r.date) for r in insights.runs(a)]
    last, done, speed = max(ran, default=date.min), _done(plan, a), _speed(a)
    wait = today + timedelta(days=max(REST_DAYS, x.info.calm)) if step == 0 else today
    coming, fresh = [s for s in plan.sessions if s.date >= today], []
    for s in coming:
        if s.id in done or s.kind in FIXED or step == LAST and good >= GOOD:
            fresh.append(s)
            continue
        if s.date < wait:
            fresh.append(_rest(s, f"Cuidando {x.name}: descansa."))
            continue
        step = step or 1
        now, sure = sure or step, 0
        if now < FLAT and (s.date - last).days <= 1:
            fresh.append(_rest(s, f"Cuidando {x.name}: un día sin correr entre salidas."))
            continue
        new, old = adapt(a, s, now, f"Cuidando {x.name}: paso {now} de {LAST}.", speed), before[s.id]
        if new is not s and (new.kind, new.steps) == (old.kind, old.steps):  # la misma de ayer: no se vuelve a mandar al reloj por un cálculo que cambió un poco
            new = replace(old, note=new.note)
        fresh.append(new)
        last, (step, good) = s.date, _up(step, good)
    held = tuple(replace(s, garmin=None) for s, new in zip(coming, fresh) if new is not s)
    return ajustes.carry(plan, fresh, today, cared=held) if held else plan


def back(plan: Plan) -> date | None:
    """Cuándo vuelve tu plan completo si todo va bien: la primera salida que ya no se adapta. None si no alcanza antes de la carrera."""
    if not plan.cared:
        return None
    last = max(s.date for s in plan.cared)
    return next((s.date for s in plan.sessions if s.date > last and s.kind not in FIXED), None)


def renew(conn: sqlite3.Connection, today: date) -> bool:
    """Al actualizar: si te saltaste una salida o cambió algo, lo que viene se corre. ¿Cambió el plan?"""
    if read(molestia.saved(conn, KEY).get("actual")) is None and not resfrio.every(molestia.saved(conn)):
        return False
    a = analysis.analyze(conn, today=today)
    plan = carrera.load(a) if a else None
    if a is None or plan is None or today > plan.goal.date:
        return False
    fresh = today_of(plan, a)
    if fresh.to_dict() == plan.to_dict():
        return False
    carrera.save(conn, fresh)
    return True


def today_of(plan: Plan, a: Analysis) -> Plan:
    """El plan según cómo estás hoy: tu resfrío y la zona que cuidas."""
    return over(_cold(plan, a), a)


def _cold(plan: Plan, a: Analysis) -> Plan:
    """El resfrío que anotaste en el gimnasio, o antes de tener este plan: baja tus salidas, y al pasar, vuelves."""
    x = next(reversed(resfrio.every(a.ache)), None)
    if x is None:
        return plan
    today, info = a.today.date, plan.unwell
    since = date.fromisoformat(info["desde"]) if info else date.min
    told = max([x.start, *(d for d, said in x.log if said == "peor")])  # la última vez que dijiste que te sentías mal
    if x.end is None and x.step(today) < resfrio.LAST and x.back(today) is None and since < told and today < plan.goal.date:
        return ajustes.unwell(base(plan, a), a, {"motivo": "resfrio" if x.step(today) else "enfermo", "dias": resfrio.USUAL_DAYS})[0]
    if ajustes.unwell_now(plan, today) and info["motivo"] in ("resfrio", "enfermo") and since >= x.start and (x.end or x.back(today) or date.min) >= since:
        return ajustes.recovered(base(plan, a), a)[0]
    return plan


def suggested(a: Analysis, x: Ache) -> Session | None:
    """Sin un plan: tu próxima salida, sobre la que sueles hacer. None si descansas o ya corres como siempre."""
    step, today = x.walk(a.today.date)[0], a.today.date
    if step in (0, LAST):
        return None
    usual = [r.duration_s for r in insights.runs(a) if r.duration_s and (today - date.fromisoformat(r.date)).days <= USUAL_DAYS and cared(a, r) is None]
    minutes, speed = min(max(round(median(usual) / 60) if usual else 30, USUAL_MIN), USUAL_MAX), _speed(a)
    usual_run = Session("", today, "suave", "", minutes * 60 * speed / 1000, minutes * 60, (), 0)
    return adapt(a, usual_run, step, "", speed)


# ------------------------------------------------------------------ cómo se ve


def question(a: Analysis, x: Ache) -> tuple[str, date] | None:
    """Lo que falta saber de tu última salida desde que te cuidas."""
    today = a.today.date
    if x.walk(today)[0] == 0:
        return None if any(e.resting and e.day == today for e in x.log) else ("hoy", today)
    return molestia.about(x, today, sessions(a, x))


def sessions(a: Analysis, x: Ache) -> dict[date, str]:
    """Los días que saliste a correr desde que te cuidas."""
    return {date.fromisoformat(r.date): "al correr" for r in insights.runs(a) if r.start > x.since}


def by_day(a: Analysis) -> dict[str, str]:
    """Lo que anotaste por cada salida, para «Cómo te fue»."""
    x = current(a)
    return molestia.by_day(x, sessions(a, x), a.today.date, _put) if x else {}


def _put(value: Mapping[str, Any]) -> str:
    return f"data-run-ache='{html.escape(json.dumps(value, ensure_ascii=False, separators=(',', ':')), quote=True)}'"


def told(s: Session) -> tuple[str, str]:
    """(«29 min, trote y caminata», «Caminas 5 min y después, 4 veces, trotas 4 min y caminas 2.»)."""
    minutes = round(s.seconds / 60)
    rep = next((p for p in s.steps if "x" in p), None)
    if s.kind == "caminata" and rep and [q["k"] for q in rep["pasos"]] == ["rodaje", "caminar"]:
        run, walk = (round(q["s"] / 60) for q in rep["pasos"])
        return f"{minutes} min, trote y caminata", f"Caminas {round(s.steps[0]['s'] / 60)} min y después, {rep['x']} veces: trotas {run} min y caminas {walk}."
    return f"{fmt(s.km, 0 if s.km % 1 == 0 else 1)} km suaves", "Seguido y conversando, sin nada rápido."


def _next(a: Analysis, x: Ache, step: int, good: int, plan: Plan | None, shape: Any, day_label: Any) -> str:
    """Tu próxima salida: cuándo, cuánto y cómo, con su dibujo."""
    today = a.today.date
    if step == 0:
        extra = f" y lleve {x.info.calm} días así" if x.info.calm > 1 else ""
        return f"<p class='mo-slow'>Vuelves a trotar cuando moleste {x.rest_until} o menos{extra}. Caminar sí, mientras no duela.</p>"
    if plan is None:
        s, when = suggested(a, x), "Tu próxima salida"
    else:
        done = _done(plan, a)
        s = next((s for s in plan.sessions if s.date >= today and s.id not in done and s.kind != "descanso"), None)
        when = day_label(s.date, today) if s else ""
        if s and s.id not in {c.id for c in plan.cared}:  # la que viene va como en tu plan
            s = None
    if s is None:
        return f"<p class='mo-slow'>{'Con 1 salida buena más' if good else 'Con 2 salidas buenas más'}, se cierra sola.</p>" if step == LAST else ""
    title, text = told(s)
    return f"<div class='mo-run'><b>{when}: {title}</b><p>{text}</p>{shape(s.steps)}</div>"


def strip(a: Analysis, plan: Plan | None, shape: Any, day_label: Any) -> str:
    """En Correr › Semana: el botón para empezar o, si ya cuidas una zona, en qué paso vas, tu próxima salida y lo que falta saber.
    ``shape`` y ``day_label``: el dibujo de una sesión y cómo se dice un día (carrera_vista.py)."""
    x, today = current(a), a.today.date
    cold = resfrio.current(a) if plan is None else None  # con un plan, lo dice «Plan ajustado por un resfrío»
    ill = resfrio.strip(cold, today, _put, run=True) if cold else ""
    info = f"data-run-ache-info='{html.escape(json.dumps(data(a, plan), ensure_ascii=False, separators=(',', ':')), quote=True)}'"
    if x is None:
        return f"<div class='mo-box' {info}>{ill or f"<button type='button' class='mo-in' data-ache-open='correr'>{molestia.ICON}{molestia.OFFER}</button>"}</div>"
    step, good = x.walk(today)
    said = "Sin trotar hasta que moleste menos" if step == 0 else "Ya corres como siempre" if step == LAST else f"Paso {step} de {LAST}"
    if x.spots:
        said = f"{rodilla.label(x.spots)} · {said[0].lower()}{said[1:]}"
    found = question(a, x)
    race = (f"<p class='mo-slow'>Tu carrera llega antes de que termine la vuelta: si ese día molesta más de {x.info.easy}, no la corras a fondo.</p>"
            if plan is not None and plan.goal.race and plan.cared and back(plan) is None else "")
    return (f"<div class='mo-box' {info}>{ill}<div class='mo mo-jog'>{molestia.header(x, step, said, 'correr')}{molestia.where_ask(x, 'correr')}{molestia.ask(x, found, today, _put, 'al correr')}{molestia.last_row(x, sessions(a, x), found, today, _put)}"
            f"{_next(a, x, step, good, plan, shape, day_label)}{race}{molestia.SLOW if x.slow(today) else ''}</div></div>")


def data(a: Analysis, plan: Plan | None) -> dict[str, Any]:
    """Lo que necesita la hoja (web/molestia.js)."""
    out: dict[str, Any] = {"z": {k: {"n": z.label, "s": int(bool(z.many)), "p": [list(p) for p in z.spots], "l": [z.easy, z.most]} for k, z in ZONES.items()},
                           "st": list(SHOWN), "w": list(SHORT), "say": ["", *(named(n) for n in range(1, LAST + 1))], "sig": SIGNS, "k": rodilla.data(run=True)}
    out["hip"] = molestia.hip_shown(a)
    x, today = current(a), a.today.date
    out["cold"] = _cold_data(a, plan)
    if x is None:
        return out
    step, good = x.walk(today)
    when = back(plan) if plan else None
    out["now"] = {"n": x.name, "step": step, "good": good, "slow": x.slow(today), "l": [x.info.easy, x.info.most], "calm": x.info.calm, "out": x.rest_until,
                  "tip": TIPS.get(x.zone, TIP), "back": fmt_short(when, today) if when else "", "log": molestia.history(x, sessions(a, x), today, _put)}
    if x.zone == rodilla.ZONE:
        out["now"] |= {"knee": 1, "side": x.side, "how": x.how, **rodilla.advice(x.spots, 0)}
        if x.spots:
            out["now"]["tip"] = " ".join(dict.fromkeys(rodilla.SPOTS[k].run for k in x.spots))
    return out


def _cold_data(a: Analysis, plan: Plan | None) -> dict[str, Any]:
    """El resfrío, para la hoja: con un plan, lo que dice el ajuste de tus salidas."""
    today = a.today.date
    if plan is None or today >= plan.goal.date:
        return resfrio.data(resfrio.current(a), today, run=True)
    out, info = {**resfrio.data(None, today), "plan": 1, "days": [*ajustes.UNWELL_DAYS, resfrio.USUAL_DAYS]}, plan.unwell
    if ajustes.unwell_now(plan, today) and info["motivo"] in ("resfrio", "enfermo"):
        after = f" Después, {ajustes.RETURN_WORDS[info['vuelta']]}." if ajustes.RETURNS[info["vuelta"]] else ""
        out["on"] = {"step": 0 if info["nivel"] == "nada" else 2, "say": f"Hasta el {fmt_short(date.fromisoformat(info['hasta']), today)}, {ajustes.LEVEL_WORDS[info['nivel']]}.{after}", "back": False}
    return out
