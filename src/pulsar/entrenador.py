# Escrito por Matías Hernán
"""Lo que pide la página sobre tu plan de carrera: crearlo, responder a un cambio, mandarlo al reloj o quitarlo.

Sirve igual para la app del PC y para el servidor del iPhone: las dos llaman a ``act`` con lo mismo. Nada llega a tu cuenta de Garmin
sin que lo pidas: solo se manda al tocar «Mandar al reloj» o «Mandar todas», y se corrige lo que ya habías mandado cuando aceptas un cambio.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from datetime import date, timedelta
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from garminconnect import GarminConnectAuthenticationError, GarminConnectConnectionError, GarminConnectTooManyRequestsError

from . import ajustes, analysis, carrera, clima, db, garmin, molestia, reloj, resfrio, traer, trote
from .carrera import BadGoal, Plan

log = logging.getLogger("pulsar.entrenador")

NO_PLAN = "Todavía no tienes un plan de carrera."
NO_DATA = "Todavía no hay datos de este perfil. Actualiza Pulsar y vuelve a intentar."
EXPIRED = "La sesión de Garmin venció. Vuelve a iniciar sesión en Pulsar y manda tus sesiones de nuevo."
LIMITED = "Garmin pidió una pausa. Lo que alcanzó a llegar quedó guardado: vuelve a intentar en unos minutos."
OFFLINE = "No se pudo hablar con Garmin. Lo que alcanzó a llegar quedó guardado: vuelve a intentar en un rato."
SYNC = "Sincroniza tu reloj con Garmin Connect para verlas."

Progress = Callable[[int, int], None]


class WatchError(RuntimeError):
    """No se pudo hablar con Garmin; el mensaje es para mostrar."""


def _many(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


class Coach:
    """El plan de un perfil, con su base abierta."""

    def __init__(self, conn: sqlite3.Connection, token_dir: Path, *, opener: Callable[[Path], Any] = garmin.open_session,
                 sleep: Callable[[float], None] = time.sleep, progress: Progress | None = None) -> None:
        self.conn, self.token_dir, self.opener, self.sleep, self.progress = conn, token_dir, opener, sleep, progress
        found = analysis.analyze(conn)
        if found is None:
            raise BadGoal(NO_DATA)
        self.a = found
        self.plan = carrera.load(found)

    def save(self, plan: Plan | None) -> None:
        carrera.save(self.conn, plan)
        self.plan = plan

    def api(self) -> garmin.GarminApi:
        return garmin.GarminApi(self.opener(self.token_dir), sleep=self.sleep, rate_limit_waits=(20, 60), log=lambda _text: None)

    def watch(self, work: Callable[[garmin.GarminApi], Any]) -> Any:
        """Hace ``work`` con Garmin. WatchError si no se puede."""
        try:
            return work(self.api())
        except (garmin.NotLoggedIn, GarminConnectAuthenticationError):
            raise WatchError(EXPIRED) from None
        except GarminConnectTooManyRequestsError:
            raise WatchError(LIMITED) from None
        except (GarminConnectConnectionError, OSError, RuntimeError) as exc:
            log.warning("No se pudo mandar el plan a Garmin: %s", type(exc).__name__)  # sin detalles: son tuyos
            raise WatchError(OFFLINE) from None

    def _pending(self, plan: Plan) -> bool:
        """¿Todavía no corres la carrera de ese plan? Solo entonces se le puede quitar la marca: una ya corrida queda en tus gráficos."""
        day, today = plan.goal.date, self.a.today.date
        return plan.goal.mode == "carrera" and (day > today or day == today and not carrera.ran_today(self.a))

    # ---- lo que se puede pedir

    def create(self, data: Mapping[str, Any]) -> str:
        today = self.a.today.date
        goal = carrera.read_goal(data, today)
        plan = carrera.create(self.a, goal)
        before = self.plan
        if before is not None:
            plan = replace(plan, drop=reloj.forget(before, today).drop)
            if before.goal.date != goal.date and self._pending(before):
                db.remove_race(self.conn, before.goal.date.isoformat())
        plan = trote.today_of(plan, self.a)  # si cuidas una zona al correr, el nuevo también
        self.save(plan)
        if goal.mode == "carrera":  # una prueba o un bloque para mantenerte no son una carrera en tus gráficos
            db.add_race(self.conn, goal.date.isoformat(), goal.name)
        runs = sum(1 for s in plan.sessions if s.kind != "carrera")
        until = {"carrera": "hasta la carrera", "rapido": "hasta tu prueba"}.get(goal.mode, "")
        text = f"Tu plan está listo: {_many(plan.weeks, 'semana', 'semanas')} y {_many(runs, 'sesión', 'sesiones')}{' ' + until if until else ''}."
        if plan.drop:
            try:
                self.watch(lambda api: reloj.clean(api, plan, self.save))
                text += " Las del plan anterior ya no están en tu Garmin: manda las nuevas cuando quieras."
            except WatchError as exc:
                text += f" Pero las del plan anterior siguen en tu Garmin. {exc}"
        return text

    def search(self) -> str:
        """Busca en tu calendario de Garmin entrenamientos ya hechos."""
        found = self.watch(lambda api: traer.refresh(self.conn, api, self.a.today.date, force=True))
        self.a = replace(self.a, offers=analysis._offers(self.conn))
        ahead = traer.waiting(self.a)
        if not ahead:
            return "No encontré un plan en tu calendario de Garmin: hacen falta al menos 3 entrenamientos de carrera por delante."
        return f"Encontré {_many(len(ahead), 'entrenamiento', 'entrenamientos')} por delante en tu calendario de Garmin ({found} con los que ya pasaron)."

    def bring(self, data: Mapping[str, Any]) -> str:
        """Arma tu plan con los entrenamientos de Garmin que elegiste."""
        today, before = self.a.today.date, self.plan
        wanted = {str(x) for x in data.get("entrenos") or []} if isinstance(data.get("entrenos"), list) else set()
        items = [x for x in self.a.offers if traer.key_of(x) in wanted]
        if not items:
            raise BadGoal("Elige al menos un entrenamiento.")
        goal = carrera.read_goal({**data, "dias": traer.goal_days(items), "largo": None, "modo": "carrera"}, today)  # un plan traído es para una carrera

        def work(api: garmin.GarminApi) -> tuple[list[dict[str, Any]], dict[int, Any]]:
            rows = items
            if before is not None:
                moved = bool(before.parked)
                reloj.remove(api, before, today, self.save)
                if moved:  # los originales volvieron al calendario con otro número
                    traer.refresh(self.conn, api, today, force=True)
                    rows = [x for x in analysis._offers(self.conn) if traer.key_of(x) in wanted]
            numbers, full = list(dict.fromkeys(int(x["id"]) for x in rows)), {}
            for n, number in enumerate(numbers):
                if self.progress:
                    self.progress(n, len(numbers))
                found = api.call("get_workout_by_id", number)
                if isinstance(found, dict):
                    full[number] = found
            return rows, full

        rows, full = self.watch(work)
        plan = traer.adopt(self.a, goal, rows, full)
        long = [s.date.weekday() for s in plan.sessions if s.kind == "largo"]
        plan = replace(plan, goal=replace(goal, long_day=max(set(long), key=long.count) if long else goal.days[-1]))
        if before is not None and before.goal.date != goal.date and self._pending(before):
            db.remove_race(self.conn, before.goal.date.isoformat())
        self.save(plan)
        db.add_race(self.conn, goal.date.isoformat(), goal.name)
        self.a = replace(self.a, race_plan=plan.to_dict())
        done = sum(1 for f in ajustes.follow(plan, self.a) if f.done)
        count = sum(1 for s in plan.sessions if s.garmin)
        text = f"Listo: {_many(count, 'entrenamiento', 'entrenamientos')} de tu Garmin {'es' if count == 1 else 'son'} ahora tu plan"
        text += f", y ya llevas {_many(done, 'hecho', 'hechos')}." if done else "."
        cared = trote.today_of(plan, self.a)
        if cared is plan:
            return text
        self.save(cared)  # si cuidas una zona al correr, tus próximas salidas también se adaptan
        return self._update(cared, text)

    def send(self, wanted: Any) -> str:
        plan = self._need()
        done = [f.session.id for f in ajustes.follow(plan, self.a) if f.done]
        ready = reloj.sendable(plan, self.a.today.date, done)
        if wanted is not None:
            wanted = {str(x) for x in wanted} if isinstance(wanted, list) else set()
            ready = [s for s in ready if s.id in wanted]
        if not ready:
            raise BadGoal("No queda nada por mandar." if wanted is None else "Esa sesión ya cambió o ya pasó. Vuelve a mirar tu plan.")
        sent = self.watch(lambda api: reloj.send(api, plan, ready, self.save, progress=self.progress))
        if not sent.total:
            return "Ya estaban todas en tu Garmin." if len(ready) > 1 else "Esa sesión ya estaba en tu Garmin."
        one = sent.total == 1
        where = f"{_many(sent.total, 'sesión quedó', 'sesiones quedaron')} en tu calendario de Garmin"
        return f"Listo: {where}. {SYNC.replace('verlas', 'verla') if one else SYNC}"

    def answer(self, proposal_id: str, accept: bool | str) -> str:
        plan = ajustes.answer(self._need(), self.a, proposal_id, accept)
        self.save(plan)
        if not accept:
            return "Tu plan sigue como estaba."
        return self._update(plan, "Plan ajustado.")

    def move(self, session_id: str, day: Any) -> str:
        try:
            when = date.fromisoformat(str(day))
        except ValueError:
            raise BadGoal("Elige un día.") from None
        return self.change(lambda plan: ajustes.move(plan, self.a, session_id, when))

    def skip(self, session_id: str) -> str:
        return self.change(lambda plan: ajustes.skip(plan, self.a, session_id))

    def gentle(self, session_id: str) -> str:
        return self.change(lambda plan: ajustes.gentle(plan, self.a, session_id))

    def change(self, work: Callable[[Plan], tuple[Plan, str]]) -> str:
        """Un cambio tuyo en el plan. Si cuidas una zona al correr, se hace sobre tus sesiones de antes y después se vuelven a adaptar."""
        plan, said = work(trote.base(self._need(), self.a))
        plan = trote.over(plan, self.a)
        self.save(plan)
        return self._update(plan, said)

    def ache(self, value: Any) -> str:
        """«Tengo una molestia», al correr: lo que respondiste y tus próximas salidas a la medida. Sirve también sin un plan."""
        if isinstance(value, Mapping) and "resfrio" in value:
            return self.cold(value["resfrio"])
        try:
            said = trote.save(self.conn, self.a, value)
        except ValueError as exc:
            raise BadGoal(str(exc)) from None
        self.a = replace(self.a, run_ache=molestia.saved(self.conn, trote.KEY))
        if self.plan is None or self.a.today.date > self.plan.goal.date:
            return said
        plan = trote.over(self.plan, self.a)
        if plan is self.plan:
            return said
        self.save(plan)
        return self._update(plan, said)

    def cold(self, value: Any) -> str:
        """Un resfrío: es uno solo para el gimnasio y para correr (resfrio.py). Con un plan, además, bajan tus salidas (ajustes.unwell)."""
        if not isinstance(value, Mapping):
            raise BadGoal(resfrio.BAD)
        today, said = self.a.today.date, ""
        strong = value.get("empezar") == "fuerte" or value.get("como") == "peor"
        if self.plan is not None and today < self.plan.goal.date:
            if strong or value.get("empezar") in resfrio.KINDS:
                said = self.change(lambda plan: ajustes.unwell(plan, self.a, {"dias": resfrio.USUAL_DAYS, **value, "motivo": "enfermo" if strong else "resfrio"}))
            elif (value.get("como") in ("sano", "fue") or value.get("fin") is True) and ajustes.unwell_now(self.plan, today):
                said = self.change(lambda plan: ajustes.recovered(plan, self.a))
        try:
            own = molestia.save(self.conn, {"resfrio": {"empezar": "fuerte"} if strong else value}, today)
        except ValueError as exc:
            if not said:
                raise BadGoal(str(exc)) from None
            return said  # el plan venía ajustado de antes, sin nada anotado para el gimnasio
        return said or own

    def auto(self, on: bool) -> str:
        """«Mandar solas al reloj»: encendido, las próximas 2 semanas quedan en tu Garmin y se ponen al día solas."""
        plan = replace(self._need(), auto=on)
        self.save(plan)
        if not on:
            return "Listo: desde ahora las mandas tú. Lo que ya está en tu Garmin se queda ahí."
        return self._update(plan, "Listo: las próximas 2 semanas van solas a tu reloj.")

    def _update(self, plan: Plan, said: str) -> str:
        """Lo que cambió y ya estaba en tu Garmin, también allá; y, con «Mandar solas al reloj», lo de las próximas 2 semanas."""
        done, today = [f.session.id for f in ajustes.follow(plan, self.a) if f.done] if plan.auto else [], self.a.today.date
        until = today + timedelta(days=reloj.AUTO_DAYS) if plan.cared else date.max  # cuidando una zona cambia seguido: basta con lo que viene
        old = list({s.id: s for s in [*(s for s in plan.sessions if today <= s.date < until and reloj.state(plan, s) == "viejo"),
                                      *reloj.coming(plan, self.a.today.date, done)]}.values())
        if not old and not plan.drop and not plan.lift:
            return said
        short = said.rstrip(".")  # «Plan ajustado» se dice igual que siempre
        try:
            self.watch(lambda api: reloj.send(api, plan, old, self.save, progress=self.progress))
        except WatchError as exc:
            return f"{short}, pero tu reloj todavía tiene lo anterior. {exc}" if said == "Plan ajustado." else f"{said} Tu reloj todavía tiene lo anterior. {exc}"
        return ("Plan ajustado, también en tu Garmin. Sincroniza tu reloj para que le llegue." if said == "Plan ajustado."
                else f"{said} También en tu Garmin: sincroniza tu reloj para que le llegue.")

    def remove(self) -> str:
        plan = self._need()
        ahead = reloj.forget(plan, self.a.today.date)
        if ahead.drop or ahead.parked or ahead.lift:
            self.watch(lambda api: reloj.remove(api, plan, self.a.today.date, self.save))  # si falla, el plan queda para reintentar
        self.save(None)
        # una carrera que todavía no corres deja de estar marcada: si no, vuelve a aparecer al armar otro plan. Una que ya pasó queda en tus gráficos.
        unmarked = self._pending(plan)
        if unmarked:
            db.remove_race(self.conn, plan.goal.date.isoformat())
        said = " La carrera dejó de estar marcada: si la vas a correr igual, márcala en «Carreras»." if unmarked else ""
        if plan.origin == "garmin":
            return "Plan quitado. Los entrenamientos que trajiste siguen en tu calendario de Garmin." + said
        return "Plan quitado" + (", también de tu Garmin." if ahead.drop else ".") + said

    def _need(self) -> Plan:
        if self.plan is None:
            raise BadGoal(NO_PLAN)
        return self.plan


def act(conn: sqlite3.Connection, token_dir: Path, data: Any, **options: Any) -> str:
    """Hace lo que pide la página y devuelve qué decirle. BadGoal o WatchError (con su mensaje) si no se puede."""
    if not isinstance(data, Mapping):
        raise BadGoal("No se entendió el pedido. Vuelve a intentar.")
    coach = Coach(conn, token_dir, **options)
    what = data.get("hacer")
    if what == "crear":
        return coach.create(data)
    if what == "buscar":
        return coach.search()
    if what == "traer":
        return coach.bring(data)
    if what == "enviar":
        return coach.send(data.get("sesiones"))
    if what == "responder":
        accept = data.get("acepta")
        return coach.answer(str(data.get("cambio") or ""), "suave" if accept == "suave" else bool(accept))
    if what == "mover":
        return coach.move(str(data.get("sesion") or ""), data.get("dia"))
    if what == "saltar":
        return coach.skip(str(data.get("sesion") or ""))
    if what == "suavizar":
        return coach.gentle(str(data.get("sesion") or ""))
    if what == "auto":
        return coach.auto(bool(data.get("activo")))
    if what == "clima":
        clima.switch(conn, bool(data.get("activo")))
        return "Listo: desde ahora se anota la temperatura de tus salidas." if data.get("activo") else "Listo: ya no se pregunta la temperatura de tus salidas."
    if what == "molestia":
        return coach.ache(data.get("molestia"))
    if what == "malestar" and data.get("motivo") in ("resfrio", "enfermo"):
        return coach.cold({**{k: v for k, v in data.items() if k in ("dias", "nivel", "vuelta")}, "empezar": "fuerte" if data["motivo"] == "enfermo" else "leve"})
    if what == "malestar":
        return coach.change(lambda plan: ajustes.unwell(plan, coach.a, dict(data)))
    if what == "ritmo":
        return coach.change(lambda plan: ajustes.nudge(plan, coach.a, data.get("segundos")))
    if what == "ritmo-deshacer":
        return coach.change(lambda plan: ajustes.undo_pace(plan, coach.a))
    if what == "recuperado":
        said = coach.change(lambda plan: ajustes.recovered(plan, coach.a))
        if resfrio.current(coach.a):
            molestia.save(conn, {"resfrio": {"como": "fue"}}, coach.a.today.date)
        return said
    if what == "quitar":
        return coach.remove()
    raise BadGoal("No se entendió el pedido. Vuelve a intentar.")


STAGES = {"buscar": "Buscando en tu Garmin", "traer": "Trayendo tus entrenamientos", "crear": "Armando tu plan", "enviar": "Mandando a tu Garmin", "responder": "Ajustando tu plan", "quitar": "Quitando el plan",
          "mover": "Cambiando de día", "saltar": "Ajustando tu plan", "suavizar": "Ajustando tu plan", "malestar": "Ajustando tu plan", "recuperado": "Ajustando tu plan",
          "ritmo": "Cambiando tus ritmos", "ritmo-deshacer": "Cambiando tus ritmos",
          "auto": "Mandando a tu Garmin", "molestia": "Ajustando tus salidas", "clima": "Guardando"}


def stage(data: Any) -> str:
    return STAGES.get(data.get("hacer") if isinstance(data, Mapping) else "", "Trabajando en tu plan")
