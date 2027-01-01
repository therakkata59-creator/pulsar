# Escrito por Matías Hernán
"""«Mandar a Hevy»: tu próxima sesión como una rutina lista en tu app de Hevy.

Solo corre cuando lo pides. La rutina va en una carpeta aparte, «Pulsar», con el mismo nombre que la tuya: así
los entrenamientos que hagas con ella quedan en la misma historia y Pulsar sigue tu progreso sin cortes. La
próxima vez se reemplaza esa misma rutina, en vez de juntar copias. Las rutinas que hiciste tú nunca se tocan;
si está la original, se copian de ella las superseries y tus notas. Las notas que escribas en la de
la carpeta «Pulsar» también se conservan.

El descanso es el que conviene en cada ejercicio. Si en tu rutina tenías uno más largo, se queda el tuyo; y si lo cambias en la
carpeta «Pulsar», se respeta. Los ejercicios sugeridos que marcas en la página (sugerencias.py) van al final de las pesas.

El piloto automático (piloto.py) deja además la que sigue en otra carpeta, «Hoy», con una sola rutina por gimnasio que se va reescribiendo: así se
encuentra de una mirada. Ahí solo se tocan las que llevan notas de Pulsar, y lo que cambies en ellas pasa a la de la carpeta «Pulsar».

Cada ejercicio lleva el peso y las repeticiones que recomienda progresion.py, y una nota con lo que conviene tener a
la vista al entrenar: la meta, por qué, el esfuerzo y lo que hiciste la última vez. Los calentamientos son los tuyos, y cambian
en la misma proporción que el peso de trabajo; lo que Pulsar no recomienda (el cardio) va como la última vez. Necesita la llave de Hevy (Hevy Pro): con el archivo
importado no se sabe a qué ejercicio de Hevy corresponde cada nombre.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

from . import analysis, avance, catalogo, gym, hevy, insights, musculos, programa, progresion, senales, sugerencias
from .analysis import Analysis
from .formats import fmt_date, fmt_short
from .memoria import once

FOLDER = "Pulsar"
TODAY = "Hoy"  # la carpeta con solo la que sigue
SIGN = "Pulsar"  # así parten sus notas: en el próximo envío se cambian esas y se conservan las tuyas
NO_KEY = "Para mandarla hace falta tu llave de Hevy (botón «Hevy»). Con el archivo importado no se puede."
GONE = "Esa rutina ya no está entre tus próximas sesiones. Recarga la página y vuelve a elegirla."
NOTHING = "Hevy no reconoce los ejercicios de esta rutina. Actualiza Pulsar y vuelve a intentar."


@once()
def readiness(a: Analysis) -> progresion.Readiness | None:
    """Cómo amaneciste, si el dato es de hoy o de ayer."""
    rec = insights.recovery(a)
    fresh = rec is not None and (a.today.date - rec.day).days <= 1
    if senales.alert(a) is not None:
        return progresion.readiness("baja", ("varias señales de tu cuerpo cambiaron a la vez",), a.today.fatigue)
    return progresion.readiness(rec.level if rec and fresh else None, rec.flags if rec and fresh else (),
                                a.today.fatigue)


def from_hevy(template: str | None) -> bool:
    """¿Es un ejercicio de Hevy? Los de la lista de Pulsar (catalogo.py) no se pueden mandar."""
    return bool(template) and not template.startswith(catalogo.OWN)


@once()
def templates(workouts: Sequence[gym.GymWorkout]) -> dict[str, str]:
    """Ejercicio -> su identificador en Hevy, el de la última vez que lo hiciste."""
    return {k: template for k, (_, template, _) in gym.ADDED.items()} | {gym.plain(s.exercise) or s.exercise: s.template_id
            for w in sorted(workouts, key=lambda w: w.start) for s in w.sets if from_hevy(s.template_id)}


def can_send(workouts: Sequence[gym.GymWorkout]) -> bool:
    return any(from_hevy(s.template_id) for w in workouts for s in w.sets)


def _set(kind: str, weight: float | None, reps: tuple[int, int] | None = None, seconds: float | None = None,
         meters: float | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "type": kind, "weight_kg": round(weight, 2) if weight is not None else None,
        "reps": reps[0] if reps and reps[0] == reps[1] else None,
        "distance_meters": round(meters) if meters else None, "duration_seconds": round(seconds) if seconds else None,
        "custom_metric": None,
    }
    if reps and reps[0] != reps[1]:
        item["rep_range"] = {"start": reps[0], "end": reps[1]}
    return item


def _warmup(s: gym.GymSet, x: progresion.Advice) -> dict[str, Any]:
    """Tu calentamiento de siempre, en la misma proporción: si el peso de trabajo cambia, el de calentar también."""
    if not s.weight_kg or not x.weight or abs(x.scale - 1) < 0.001:
        return _as_done(s)
    weight = progresion.snap(s.weight_kg * x.scale, s.weight_kg, x.step)
    return _as_done(replace(s, weight_kg=weight if 0 < weight < x.weight else s.weight_kg))


def warmups(plan: Sequence[progresion.Advice], workouts: Sequence[gym.GymWorkout], routine: str) -> dict[str, list[dict[str, Any]]]:
    """El calentamiento de cada ejercicio de una rutina tuya, en el orden en que van. El primero con peso de cada músculo lleva dos series:
    las tuyas, si ya haces dos o más, o las que calcula Pulsar. En los demás queda lo que sueles hacer."""
    last: dict[str, list[gym.GymSet]] = {}
    for w in sorted((w for w in workouts if progresion.routine_key(w.title) == routine), key=lambda w: w.start):
        done: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            done.setdefault(gym.plain(s.exercise) or s.exercise, []).append(s)
        last.update({key: [s for s in sets if s.set_type == "warmup"] for key, sets in done.items()})
    found, seen = {}, set()
    for x in plan:
        key = gym.plain(x.exercise) or x.exercise
        found[key] = [_warmup(s, x) for s in last.get(key, [])]
        if x.skipped or x.kind != "peso" or x.action == "pausa" or x.group in seen:
            continue
        seen.add(x.group)
        if len(found[key]) < programa.FIRST_WARMUPS:
            found[key] = [_set("warmup", w, (r, r)) for w, r in programa.warmup_sets(x, programa.FIRST_WARMUPS)] or found[key]
    return found


def _as_done(s: gym.GymSet) -> dict[str, Any]:
    reps = int(s.reps) if s.reps else 0
    return _set(s.set_type, s.weight_kg, (reps, reps) if reps else None, s.duration_s, s.distance_m)


def _notes(exercise: Mapping[str, Any]) -> list[str]:
    """Las notas que le pusiste a un ejercicio de tu rutina (``notes`` es el formato antiguo)."""
    pinned = [str(n.get("content") or "").strip() for n in exercise.get("pinned_notes") or [] if isinstance(n, Mapping)]
    return [n for n in pinned if n] or ([str(exercise["notes"]).strip()] if exercise.get("notes") else [])


def note(x: progresion.Advice, today: date, rest: tuple[int, bool] | None = None) -> str:
    """Lo que conviene tener a la vista en Hevy al hacer el ejercicio, de lo más a lo menos importante."""
    seconds, own = rest or (x.rest, False)
    rest = f" Descansa {_time(seconds)} entre series{f', {OWN_REST}' if own else ''}." if seconds else ""
    lines = [f"{SIGN} · {x.plan}", f"Son {x.each}." if x.each else "", x.why, *x.notes, f"Esfuerzo: {x.effort.replace(' · ', ', ')}.{rest}",
             f"Última vez ({fmt_short(x.last_day, today)}): {x.last}" if x.sessions else "",
             f"¿Ocupada? {x.spare.lead} {x.spare.exercise}: {x.spare.what}." if x.spare else ""]
    return "\n".join(line for line in lines if line)


OWN_REST = "como lo pusiste tú"
_SAID_REST = re.compile(r"Descansa (?:(\d+) min(?:utos?)?(?: (\d+) s)?|(\d+) s)")


def _time(seconds: int) -> str:
    """«45 s», «1 minuto», «2 min 30 s», «3 minutos»."""
    minutes, left = divmod(seconds, 60)
    if not minutes:
        return f"{left} s"
    return f"{minutes} min {left} s" if left else f"{minutes} {'minuto' if minutes == 1 else 'minutos'}"


def _rest(x: progresion.Advice, yours: Mapping[str, Any], sent: Mapping[str, Any]) -> tuple[int, bool]:
    """(segundos de descanso, si lo pusiste tú). Va el que conviene, salvo que en tu rutina tengas uno más largo o lo hayas
    cambiado en la de la carpeta «Pulsar» (su nota dice cuánto se mandó la última vez). En una superserie, el tuyo."""
    mine, now = int(yours.get("rest_seconds") or 0), int(sent.get("rest_seconds") or 0)
    if yours.get("superset_id") is not None or sent.get("superset_id") is not None:
        return (now or mine or x.rest), bool(now or mine)
    notes = " ".join(n for n in _notes(sent) if n.startswith(SIGN))
    said = _SAID_REST.search(notes)
    told = int(said[1] or 0) * 60 + int(said[2] or said[3] or 0) if said else 0
    if now and (OWN_REST in notes or now not in (mine, told)):
        return now, True
    return (mine, True) if mine > x.rest else (x.rest, False)


def _ordered(last: Sequence[str], plan: progresion.RoutinePlan, more: Sequence[str], keep: bool) -> list[str]:
    """Los ejercicios en el orden en que van: los de la última vez (con el músculo que se adelanta, si lo hay), los que te
    saltaste y los que sumaste; el cardio se queda donde estaba, y lo nuevo va antes si cierra la sesión."""
    planned = [gym.plain(x.exercise) or x.exercise for x in plan.exercises]
    inside = [k for k in last if k in planned]
    moved = iter(inside if keep else [k for k in planned if k in inside])
    order = [next(moved) if k in planned else k for k in last]
    at = max((i + 1 for i, k in enumerate(order) if k in planned), default=len(order))
    order = list(dict.fromkeys([*order[:at], *planned, *more, *order[at:]]))
    for x, after in zip(plan.exercises, plan.exercises[1:]):
        if x.added:  # lo suma el plan de tendón: justo antes del que le sigue
            key = gym.plain(x.exercise) or x.exercise
            order.remove(key)
            order.insert(order.index(gym.plain(after.exercise) or after.exercise), key)
    return order


def _by_template(routine: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    return {str(x.get("exercise_template_id")): x for x in (routine or {}).get("exercises") or [] if isinstance(x, Mapping)}


def build(plan: progresion.RoutinePlan, workouts: Sequence[gym.GymWorkout], today: date,
          original: Mapping[str, Any] | None = None,
          ours: Mapping[str, Any] | None = None,
          more: Sequence[progresion.Advice] = ()) -> tuple[list[dict[str, Any]], list[str]]:
    """Los ejercicios de la rutina, como los pide Hevy, y los que no se pudieron incluir."""
    ids = templates(workouts)
    mine = sorted((w for w in workouts if progresion.routine_key(w.title) == plan.key), key=lambda w: w.start)
    advice = {gym.plain(x.exercise) or x.exercise: x for x in [*plan.exercises, *more]}
    last: dict[str, list[gym.GymSet]] = {}
    for w in mine:
        done: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            done.setdefault(gym.plain(s.exercise) or s.exercise, []).append(s)
        last = done
    yours, sent = _by_template(original), _by_template(ours)
    exercises, missing = [], []
    paired = any(e.get("superset_id") is not None for e in [*yours.values(), *sent.values()])  # con superseries no se mueve nada
    order = _ordered(list(last), plan, [gym.plain(x.exercise) or x.exercise for x in more], paired)
    warm = warmups([advice[k] for k in order if k in advice], workouts, plan.key)
    for key in order:
        x, sets = advice.get(key), last.get(key, [])
        if x and x.action == "pausa":  # lo que cuidas no va
            continue
        name, template = x.exercise if x else sets[0].exercise, ids.get(key)
        if not template:
            missing.append(name)
            continue
        if x:
            series = [*warm.get(key, []), *(_set(s.kind, s.weight, s.reps, s.seconds) for s in x.series)]
        else:
            series = [_as_done(s) for s in sets]
        own = yours.get(template) or sent.get(template) or {}
        mine_notes = [n for n in (*_notes(yours.get(template, {})), *_notes(sent.get(template, {}))) if not n.startswith(SIGN)]
        rest = _rest(x, yours.get(template, {}), sent.get(template, {})) if x else (own.get("rest_seconds"), True)
        notes = [*([note(x, today, rest)] if x else []), *dict.fromkeys(mine_notes)]
        exercises.append({
            "exercise_template_id": template, "superset_id": own.get("superset_id"),
            "rest_seconds": rest[0] or None,
            "pinned_notes": [{"content": n} for n in notes], "sets": series,
        })
    shared = Counter(e["superset_id"] for e in exercises)
    for e in exercises:  # una superserie de un solo ejercicio no es una superserie
        if e["superset_id"] is not None and shared[e["superset_id"]] < 2:
            e["superset_id"] = None
    return exercises, missing


def build_suggested(found: programa.Suggested, workouts: Sequence[gym.GymWorkout], today: date,
                    ours: Mapping[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    """Lo mismo, para una rutina sugerida por Pulsar: sus ejercicios, en su orden y con su calentamiento. Un ejercicio nuevo va sin
    peso: lo pones tú la primera vez. Se conservan tus notas y el descanso que hayas cambiado en Hevy."""
    ids, sent = templates(workouts), _by_template(ours)
    exercises, missing = [], []
    for x in found.plan.exercises:
        if x.action == "pausa":
            continue
        key = gym.plain(x.exercise) or x.exercise
        template = found.templates.get(key) or ids.get(key)
        if not template:
            missing.append(x.exercise)
            continue
        before = sent.get(template, {})
        rest = _rest(x, {}, before)
        series = [_set("warmup", w, (r, r)) for w, r in programa.warmup_sets(x, found.warmups.get(key, 0))]
        exercises.append({
            "exercise_template_id": template, "superset_id": None, "rest_seconds": rest[0] or None,
            "pinned_notes": [{"content": n} for n in (note(x, today, rest), *(n for n in _notes(before) if not n.startswith(SIGN)))],
            "sets": series + [_set(s.kind, s.weight, s.reps, s.seconds) for s in x.series]})
    return exercises, missing


@dataclass(frozen=True)
class Sent:
    title: str
    exercises: int
    updated: bool  # ya estaba en la carpeta «Pulsar» y se reemplazó
    missing: tuple[str, ...]
    added: tuple[str, ...] = ()  # los sugeridos que marcaste
    routine: Mapping[str, Any] = field(default_factory=dict)  # lo que se mandó

    @property
    def message(self) -> str:
        what = "Se actualizó" if self.updated else "Quedó"
        text = (f"{what} «{self.title}» en Hevy, en la carpeta «{FOLDER}», con {self.exercises} "
                f"ejercicio{'s' if self.exercises != 1 else ''}.")
        if self.added:
            text += f" Sumaste: {', '.join(self.added)}."
        if self.missing:
            text += f" No se pudo incluir: {', '.join(self.missing)}."
        return text


def _is_ours(routine: Mapping[str, Any]) -> bool:
    """¿La dejó Pulsar? Por su nombre o por sus notas."""
    return progresion.routine_key(str(routine.get("title") or "")).startswith(gym.plain(programa.PREFIX) + " ") or any(n.startswith(SIGN) for x in routine.get("exercises") or [] if isinstance(x, Mapping) for n in _notes(x))


def _place(title: str) -> str:
    return gym.plain(gym.places([title]).get(title, ""))


def _yours(routine: Mapping[str, Any]) -> dict[str, tuple[int, list[str]]]:
    """Lo que puedes haber cambiado en Hevy y conviene conservar: el descanso y tus notas de cada ejercicio."""
    return {k: (int(x.get("rest_seconds") or 0), [n for n in _notes(x) if not n.startswith(SIGN)]) for k, x in _by_template(routine).items()}


def send_today(api: hevy.HevyApi, a: Analysis, key: str, place: str, places: Sequence[str]) -> None:
    """La que sigue en un gimnasio: en la carpeta «Pulsar», como siempre, y en «Hoy», donde reemplaza a la que hiciste. ``places``: todos tus
    gimnasios de ahora; el lugar de uno que ya no usas se aprovecha."""
    folders = {str(f.get("title") or "").strip().lower(): f["id"] for f in reversed(list(api.folders())) if f.get("id") is not None}
    everything = list(api.routines())
    today, known = folders.get(TODAY.lower()), {gym.plain(p) for p in places}
    here = [r for r in everything if today is not None and r.get("folder_id") == today and r.get("id") and _is_ours(r)]
    slot = next((r for r in here if _place(str(r.get("title") or "")) == gym.plain(place)), None) or next(
        (r for r in here if _place(str(r.get("title") or "")) not in known), None)
    if slot and (old := progresion.routine_key(str(slot.get("title") or ""))) != key:  # la que hiciste: si le cambiaste algo, pasa a la suya antes de reescribirla
        kept = next((r for r in everything if r.get("folder_id") == folders.get(FOLDER.lower()) and progresion.routine_key(str(r.get("title") or "")) == old), None)
        mine, there = _yours(slot), _yours(kept or {})
        if kept and any(k in there and there[k] != v for k, v in mine.items()):
            try:
                send(api, a, old)
            except HevyGone:
                pass  # ya no es de tu plan: no hay dónde guardarlo
    routine = send(api, a, key).routine
    if today is None:
        today = api.create_folder(TODAY)
    routine = {**routine, "folder_id": today}
    if not (slot and api.update_routine(str(slot["id"]), routine)):
        api.create_routine(routine)


class HevyGone(hevy.HevyError):
    """La rutina ya no está en tu plan."""


def send(api: hevy.HevyApi, a: Analysis, key: str, add: Sequence[str] = ()) -> Sent:
    """Deja en Hevy la próxima sesión de una rutina, con los ejercicios sugeridos que marcaste (``add``). HevyError (con un
    mensaje para mostrar) si no se puede."""
    ready = readiness(a)
    suggested = next((x for x in programa.suggestions(a, ready) if x.plan.key == key), None)
    plan = suggested.plan if suggested else next((p for p in avance.plans(a, ready) if p.key == key), None)
    if plan is None:
        raise HevyGone(GONE)
    more = sugerencias.chosen(plan, avance.context(a, ready), a, musculos.advice(a), add) if add and not suggested else []
    folders = {str(f.get("title") or "").strip().lower(): f["id"] for f in reversed(list(api.folders())) if f.get("id") is not None}
    folder, today = folders.get(FOLDER.lower()), folders.get(TODAY.lower())
    ours: dict[str, Any] | None = None
    latest: dict[str, Any] | None = None  # la copia de «Hoy»: con ella entrenas, así que lo que cambiaste está ahí
    original: dict[str, Any] | None = None
    for routine in api.routines():
        if progresion.routine_key(str(routine.get("title") or "")) != plan.key:
            continue
        if folder is not None and routine.get("folder_id") == folder:
            ours = ours or routine
        elif today is not None and routine.get("folder_id") == today and _is_ours(routine):
            latest = latest or routine
        elif original is None or str(routine.get("updated_at") or "") > str(original.get("updated_at") or ""):
            original = routine
    exercises, missing = (build_suggested(suggested, a.gym, a.today.date, latest or ours) if suggested else
                          build(plan, a.gym, a.today.date, original, latest or ours, more))
    if not exercises:
        raise hevy.HevyError(NOTHING)
    if folder is None:
        folder = api.create_folder(FOLDER)
    routine = {"title": plan.title, "folder_id": folder,
               "notes": f"Tu próxima sesión según Pulsar, del {fmt_date(a.today.date)}. Si una serie muestra un rango, "
                        "como 9–12, haz al menos el primer número: la meta es el segundo. Se reemplaza cada vez que la "
                        "mandas de nuevo.",
               "exercises": exercises}
    updated = bool(ours and ours.get("id") and api.update_routine(str(ours["id"]), routine))
    if not updated:
        api.create_routine(routine)
    return Sent(plan.title, len(exercises), updated, tuple(missing), tuple(x.exercise for x in more if x.exercise not in missing), routine)


ALL = "*"  # «*centro»: todas las sugeridas de ese gimnasio


def send_all(api: hevy.HevyApi, a: Analysis, place: str) -> str:
    """Deja en Hevy todas las rutinas de tu plan en ese gimnasio y devuelve qué decir."""
    keys = [x.plan.key for x in programa.suggestions(a, readiness(a)) if x.place == place]
    if not keys:
        raise hevy.HevyError(GONE)
    done: list[Sent] = []
    for key in keys:
        try:
            done.append(send(api, a, key))
        except hevy.HevyError as exc:
            if not done:
                raise
            return f"Quedaron {len(done)} de {len(keys)} rutinas en Hevy. La siguiente falló: {exc}"
    missing = list(dict.fromkeys(m for x in done for m in x.missing))
    return (f"Quedaron {len(done)} rutinas en Hevy, en la carpeta «{FOLDER}»." + (f" No se pudo incluir: {', '.join(missing)}." if missing else ""))


def send_from(conn: Any, token_dir: Path, key: str, add: Sequence[str] = (), *, transport: hevy.Transport = hevy.urllib_transport,
              sleep: Callable[[float], None] = time.sleep) -> str:
    """Lo mismo, desde la base del perfil y con su llave guardada. Devuelve qué decir."""
    secret = hevy.read_key(token_dir)
    if secret is None:
        raise hevy.HevyError(NO_KEY)
    a = analysis.analyze(conn)
    if a is None or not a.gym:
        raise hevy.HevyError(GONE)
    api = hevy.HevyApi(secret, transport=transport, sleep=sleep)
    return send_all(api, a, key[len(ALL):]) if key.startswith(ALL) else send(api, a, key, add).message
