# Escrito por Matías Hernán
"""Tus sesiones en el reloj: cada una queda como entrenamiento en tu cuenta de Garmin, puesta en su día del calendario.

El reloj las recibe la próxima vez que se sincroniza con Garmin Connect y te guía paso a paso. Cada sesión recuerda el número que le
dio Garmin: si cambia, se actualiza la misma, sin duplicarla. Pulsar solo escribe o borra los entrenamientos que él creó. Los que trajiste
de tu calendario (traer.py) son tuyos: si una de esas sesiones cambia, el original sale del calendario, sin borrarse, y en su lugar va uno de
Pulsar. Al quitar el plan, los originales vuelven a su día.

El formato es el que usa la propia página de Garmin: lo suave va por pulso (de tanto a tanto) y lo rápido, por ritmo.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from . import carrera
from .carrera import Plan, Session

if TYPE_CHECKING:  # en el teléfono (movil.py) no existe, ni hace falta
    from .garmin import GarminApi

SPORT = {"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1}
KINDS = {  # paso -> (número, nombre y orden que le da Garmin)
    "calentamiento": (1, "warmup", 1), "vuelta": (2, "cooldown", 2), "rodaje": (3, "interval", 3), "rapido": (3, "interval", 3),
    "recta": (3, "interval", 3), "suave": (4, "recovery", 4), "caminar": (4, "recovery", 4),
}
NOTES = {"recta": "Rápido y suelto, sin ir a fondo", "caminar": "Camina", "suave": "Trote muy suave o caminando"}
SIGNATURE = "Plan de Pulsar · Elaborado por Matías Hernán"
DAY = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
MISSING = object()


def _step(p: dict[str, Any], order: int, group: int | None) -> dict[str, Any]:
    number, key, show = KINDS[p["k"]]
    by_km = "m" in p
    step: dict[str, Any] = {
        "type": "ExecutableStepDTO", "stepOrder": order, "childStepId": group, "description": NOTES.get(p["k"]),
        "stepType": {"stepTypeId": number, "stepTypeKey": key, "displayOrder": show},
        "endCondition": {"conditionTypeId": 3 if by_km else 2, "conditionTypeKey": "distance" if by_km else "time",
                         "displayOrder": 3 if by_km else 2, "displayable": True},
        "endConditionValue": float(p["m"] if by_km else p["s"]),
        "targetType": {"workoutTargetTypeId": 1, "workoutTargetTypeKey": "no.target", "displayOrder": 1},
    }
    if "fc" in p:
        step["targetType"] = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone", "displayOrder": 4}
        step["targetValueOne"], step["targetValueTwo"] = (float(x) for x in p["fc"])
    elif "v" in p:  # Garmin guarda primero el extremo rápido
        step["targetType"] = {"workoutTargetTypeId": 6, "workoutTargetTypeKey": "pace.zone", "displayOrder": 6}
        step["targetValueOne"], step["targetValueTwo"] = float(p["v"][1]), float(p["v"][0])
    return step


def _steps(steps: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    order = group = 0
    for p in steps:
        order += 1
        if "x" not in p:
            out.append(_step(p, order, None))
            continue
        group += 1
        inside, head = [], order
        for q in p["pasos"]:
            order += 1
            inside.append(_step(q, order, group))
        out.append({
            "type": "RepeatGroupDTO", "stepOrder": head, "childStepId": group, "numberOfIterations": p["x"], "smartRepeat": False,
            "workoutSteps": inside, "stepType": {"stepTypeId": 6, "stepTypeKey": "repeat", "displayOrder": 6},
            "endCondition": {"conditionTypeId": 7, "conditionTypeKey": "iterations", "displayOrder": 7, "displayable": False},
            "endConditionValue": float(p["x"]),
        })
    return out


def title(s: Session) -> str:
    """«S03 Jue · Umbral 3 × 6 min»: así se ordenan solas en el reloj."""
    return f"S{s.week:02d} {DAY[s.date.weekday()]} · {s.name}"[:80]


def payload(plan: Plan, s: Session) -> dict[str, Any]:
    return {
        "workoutName": title(s), "description": f"{carrera.WHY.get(s.kind, '')}\n\n{plan.goal.name}. {SIGNATURE}".strip(), "sportType": SPORT,
        "estimatedDurationInSecs": s.seconds, "estimatedDistanceInMeters": round(s.km * 1000),
        "workoutSegments": [{"segmentOrder": 1, "sportType": SPORT, "workoutSteps": _steps(s.steps)}],
    }


def signature(plan: Plan, s: Session) -> str:
    """Para saber si lo que está en tu reloj es lo mismo que dice el plan."""
    text = json.dumps([s.date.isoformat(), payload(plan, s)], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def state(plan: Plan, s: Session) -> str:
    """"" (no está) | listo | viejo (cambió después de mandarla)."""
    if not s.garmin:
        return ""
    return "listo" if s.garmin.get("firma") == signature(plan, s) else "viejo"


AUTO_DAYS = 14  # «Mandar solas al reloj»: lo que se manda por adelantado


def coming(plan: Plan, today: date, done: Iterable[str] = ()) -> list[Session]:
    """Con «Mandar solas al reloj» encendido: lo de las próximas 2 semanas que todavía no está al día en tu Garmin."""
    if not plan.auto:
        return []
    return [s for s in sendable(plan, today, done) if s.date < today + timedelta(days=AUTO_DAYS) and state(plan, s) != "listo"]


def sendable(plan: Plan, today: date, done: Iterable[str] = ()) -> list[Session]:
    """Las sesiones que se pueden mandar: de hoy en adelante y sin hacer."""
    done = set(done)
    return [s for s in plan.sessions if s.date >= today and s.steps and s.id not in done]


@dataclass(frozen=True)
class Sent:
    plan: Plan
    new: int = 0
    updated: int = 0
    removed: int = 0

    @property
    def total(self) -> int:
        return self.new + self.updated


Saver = Callable[[Plan], None]


def _number(answer: Any, *keys: str) -> int | None:
    for key in keys:
        if isinstance(answer, dict) and isinstance(answer.get(key), int):
            return int(answer[key])
    return None


def _swap(plan: Plan, s: Session) -> Plan:
    return replace(plan, sessions=tuple(s if x.id == s.id else x for x in plan.sessions))


def clean(api: GarminApi, plan: Plan, save: Saver) -> tuple[Plan, int]:
    """Borra de tu cuenta los entrenamientos de Pulsar que ya no están en el plan y saca del calendario los originales que sobran."""
    count = 0
    for number in plan.lift:
        api.call("unschedule_workout", number)
        plan = replace(plan, lift=tuple(x for x in plan.lift if x != number))
        save(plan)
    for number in plan.drop:
        api.call("delete_workout", number)  # borrarlo también lo saca del calendario; si ya no estaba, da lo mismo
        plan = replace(plan, drop=tuple(x for x in plan.drop if x != number))
        save(plan)
        count += 1
    return plan, count


def send(api: GarminApi, plan: Plan, sessions: Iterable[Session], save: Saver, *,
         progress: Callable[[int, int], None] | None = None) -> Sent:
    """Manda esas sesiones. Se guarda después de cada paso: si algo se corta, al reintentar sigue donde quedó y nada se duplica."""
    plan, removed = clean(api, plan, save)
    waiting = [s for s in sessions if state(plan, s) != "listo"]
    new = updated = 0
    for n, s in enumerate(waiting):
        if progress:
            progress(n, len(waiting))
        body, link = payload(plan, s), dict(s.garmin or {})
        if link.get("ajeno"):  # es un original tuyo: no se reescribe, se reemplaza en el calendario
            if link.get("agenda"):
                api.call("unschedule_workout", link["agenda"])
            s = replace(s, garmin=None)
            plan = replace(_swap(plan, s), parked=(*plan.parked, (int(link["id"]), str(link["fecha"]))))
            save(plan)
            link = {}
        if link.get("id") and api.call("update_workout", link["id"], body, missing=MISSING) is MISSING:
            link = {}  # lo borraste en Garmin: se crea de nuevo
        fresh = not link.get("id")
        if fresh:
            number = _number(api.call("upload_workout", body), "workoutId")
            if number is None:
                raise RuntimeError("Garmin no devolvió el número del entrenamiento")
            link = {"id": number}
            plan = _swap(plan, replace(s, garmin=dict(link)))  # queda anotado aunque falle lo que sigue
            save(plan)
        day = s.date.isoformat()
        if link.get("fecha") != day:
            if link.get("agenda"):
                api.call("unschedule_workout", link["agenda"])
            link["agenda"] = _number(api.call("schedule_workout", link["id"], day), "workoutScheduleId", "scheduleId", "id")
            link["fecha"] = day
        link["firma"] = signature(plan, s)
        plan = _swap(plan, replace(s, garmin=link))
        save(plan)
        new, updated = new + fresh, updated + (not fresh)
    return Sent(plan, new, updated, removed)


def remove(api: GarminApi, plan: Plan, today: date, save: Saver) -> tuple[Plan, int]:
    """Saca de tu cuenta lo que queda del plan, de hoy en adelante, y devuelve tus originales a su día. Lo que ya pasó no se toca."""
    plan = forget(plan, today)
    save(plan)
    plan, count = clean(api, plan, save)
    for number, day in plan.parked:
        if day >= today.isoformat():
            api.call("schedule_workout", number, day)
        plan = replace(plan, parked=tuple(x for x in plan.parked if x != (number, day)))
        save(plan)
    return plan, count


def forget(plan: Plan, today: date) -> Plan:
    """Anota para borrar lo que quedaba por hacer. Tus originales se quedan donde están."""
    ahead = [s.id for s in plan.sessions if s.date >= today and s.garmin]
    numbers = [int(s.garmin["id"]) for s in plan.sessions if s.id in ahead and s.garmin and not s.garmin.get("ajeno")]
    return replace(plan, drop=(*plan.drop, *numbers), sessions=tuple(replace(s, garmin=None) if s.id in ahead else s for s in plan.sessions))
