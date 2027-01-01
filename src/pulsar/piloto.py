# Escrito por Matías Hernán
"""«Piloto automático»: tu próxima rutina, lista en Hevy sin que abras Pulsar.

Encendido, el servidor mira en cada vuelta (una por hora) qué sesión sigue y, si algo cambió desde la última vez (entrenaste, amaneciste cansado,
cambiaste un ejercicio), la deja en Hevy con sus pesos, series y descansos (rutinas.py): en la carpeta «Pulsar» y, para encontrarla rápido, en «Hoy», donde está solo la que sigue.
Si nada cambió, no se toca Hevy.
Parte apagado, y nunca toca las rutinas que hiciste tú.

Los pesos los pone solo. Cambiar un ejercicio, no: si uno lleva semanas sin subir, propone otro de la misma parte del músculo y decides tú.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median
from typing import Any

from . import avance, db, fuerza, gym, hevy, molestia, musculos, partes, plan_semanal, programa, progresion, prueba, rutinas, tendon
from .analysis import PILOT_KEY, Analysis, saved_json
from .formats import fmt, join_words

BAD = "No se entendió el cambio. Recarga la página."
RECENT, OLD = 28, (56, 120)  # días: las sesiones de ahora y aquellas contra las que se comparan
ENOUGH = 3  # sesiones en cada lado
GREW = 1.0  # % de fuerza: con menos, no subió
LEAVE = 42  # días que se deja tranquilo un ejercicio que decidiste mantener
SHOWN = 3  # ejercicios a la vista; los demás, con un toque
CALM = {"sube", "repite", "aguanta", "baja", "reps"}  # qué se compara: ni nuevo, ni volviendo de una pausa, ni en descarga


def choose(conn: sqlite3.Connection, value: Any, today: date | None = None) -> str:
    """Lo que eliges en Gimnasio, según de qué se trate: el piloto, la prueba de 4 semanas, el foco de fuerza, una molestia o tu programa. ValueError si no se puede."""
    today = today or date.today()
    if isinstance(value, Mapping) and "piloto" in value:
        return save(conn, value["piloto"], today)
    if isinstance(value, Mapping) and "prueba" in value:
        return prueba.save(conn, value["prueba"], today)
    if isinstance(value, Mapping) and "foco" in value:
        return fuerza.save(conn, value["foco"], today)
    if isinstance(value, Mapping) and "molestia" in value:
        return molestia.save(conn, value["molestia"], today)
    return programa.save(conn, value, today)


def save(conn: sqlite3.Connection, value: Any, today: date) -> str:
    """``encendido``: prenderlo o apagarlo. ``dejar``: seguir con un ejercicio que no sube («gimnasio|ejercicio»)."""
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    now = saved_json(conn, PILOT_KEY)
    if isinstance(value.get("encendido"), bool):
        now = {k: v for k, v in now.items() if k == "dejados"} | ({"encendido": True} if value["encendido"] else {})  # al prenderlo de nuevo se manda todo otra vez
        said = "Piloto encendido: en un momento dejo tu próxima rutina en Hevy." if value["encendido"] else "Piloto apagado: a Hevy mandas tú cuando quieras."
    elif isinstance(value.get("dejar"), str) and 0 < len(value["dejar"]) <= 200:
        kept = {k: d for k, d in (now.get("dejados") or {}).items() if _days(d, today) < LEAVE}
        now, said = {**now, "dejados": {**kept, value["dejar"]: today.isoformat()}}, "Listo: lo dejamos como está."
    else:
        raise ValueError(BAD)
    _store(conn, now)
    return said


def _store(conn: sqlite3.Connection, value: Mapping[str, Any]) -> None:
    with conn:
        db.set_meta(conn, PILOT_KEY, json.dumps(value, ensure_ascii=False))


def _days(text: Any, today: date) -> int:
    try:
        return (today - date.fromisoformat(str(text))).days
    except ValueError:
        return 10_000


def is_on(a: Analysis) -> bool:
    return a.pilot.get("encendido") is True


# ------------------------------------------------------------------ qué se manda


@dataclass(frozen=True)
class Next:
    """La sesión que sigue, en uno de tus gimnasios."""

    plan: progresion.RoutinePlan
    name: str
    place: str

    @property
    def print(self) -> str:
        """La huella de lo que se manda: si es la misma, no hay nada que hacer."""
        parts = [(x.exercise, x.plan, x.rest, x.why, x.notes, [(s.kind, s.weight, s.reps, s.seconds) for s in x.series],
                  (x.spare.exercise, x.spare.what, x.spare.last) if x.spare else ()) for x in self.plan.exercises]
        return hashlib.sha256(repr(parts).encode()).hexdigest()[:16]


def _there(pilot: Mapping[str, Any], x: Next) -> bool:
    """¿Ya está en Hevy, en su carpeta y en «Hoy», tal como va ahora?"""
    return ((pilot.get("mandadas") or {}).get(x.plan.key) or {}).get("huella") == x.print and (pilot.get("hoy") or {}).get(gym.plain(x.place)) == x.plan.key


def coming(a: Analysis, suggested: Sequence[programa.Suggested], now: programa.Now | None, own: Sequence[progresion.RoutinePlan] = ()) -> list[Next]:
    """La que sigue en tu programa, en cada gimnasio, o la próxima de tu semana si las rutinas las armas tú."""
    if suggested and now:
        return [Next(x.plan, x.name, x.place) for x in suggested if x.index == now.index]
    if not a.week_plan or not a.gym:
        return []
    ahead = next((d for d in plan_semanal.week(a).days if d.key and d.date >= a.today.date and d.state in ("hoy", "pendiente")), None)
    return [Next(p, p.title, "") for p in own if ahead and p.key == ahead.key]


def fly(conn: sqlite3.Connection, token_dir: Path, a: Analysis, *, transport: hevy.Transport = hevy.urllib_transport, sleep: Callable[[float], None]) -> dict[str, Any]:
    """Deja en Hevy lo que cambió y devuelve cómo quedó el piloto. Un problema se guarda para mostrarlo: nunca detiene la actualización."""
    state = dict(a.pilot)
    if not is_on(a):
        return state
    ready = rutinas.readiness(a)
    suggested = programa.suggestions(a, ready)
    now = programa.now(suggested, a, musculos.advice(a)) if suggested else None
    sent = {k: v for k, v in (state.get("mandadas") or {}).items() if isinstance(v, Mapping)}
    here = {k: v for k, v in (state.get("hoy") or {}).items() if isinstance(v, str)}
    ahead = coming(a, suggested, now, () if suggested else avance.plans(a, ready))
    todo = [x for x in ahead if not _there(state, x)]
    if not todo:
        return state
    problem = ""
    secret = hevy.read_key(token_dir)
    if secret is None:
        problem = "Falta tu llave de Hevy: conéctala con el botón «Hevy»."
    else:
        api = hevy.HevyApi(secret, transport=transport, sleep=sleep)
        for x in todo:
            try:
                rutinas.send_today(api, a, x.plan.key, x.place, [n.place for n in ahead])
            except hevy.HevyError as exc:
                problem = str(exc)
                break
            sent[x.plan.key] = {"huella": x.print, "dia": a.today.date.isoformat()}
            here[gym.plain(x.place)] = x.plan.key
    fresh = {**{k: v for k, v in state.items() if k != "problema"}, "mandadas": sent, "hoy": here, **({"problema": problem} if problem else {})}
    if fresh != state:
        _store(conn, fresh)
    return fresh


# ------------------------------------------------------------------ lo que decides tú


@dataclass(frozen=True)
class Stall:
    """Un ejercicio que no sube hace semanas y otro de la misma parte por el que se puede cambiar."""

    place: str
    exercise: str
    key: str
    slot: str
    weeks: int
    change: float  # % de fuerza entre entonces y ahora
    better: programa.Option
    part: str
    routine: str = ""
    less: bool = False  # bajó con claridad: más que lo que varía de un día a otro


def stalled(a: Analysis, suggested: Iterable[programa.Suggested], every: Sequence[programa.Program], first: int | None = None) -> dict[str, Stall]:
    """En cada gimnasio, el que menos ha subido; primero, los de la rutina que sigue. Vacío si todos suben o si no hay por cuál cambiarlos."""
    today, found = a.today.date, []
    left = a.pilot.get("dejados") or {}
    homes = {p.place: p for p in every}
    for x in suggested:
        here = homes.get(x.place)
        if here is None:
            continue
        used = {s.chosen.key for r in here.routines for s in r}
        for slot in x.slots:
            advice = next((e for e in x.plan.exercises if (gym.plain(e.exercise) or e.exercise) in (slot.chosen.key, x_name(x, slot))), None)
            if advice is None or advice.kind != "peso" or advice.action not in CALM or _days(left.get(f"{x.place}|{slot.chosen.key}"), today) < LEAVE:
                continue
            new = [v for d, v in advice.measured if (today - d).days <= RECENT]
            old = [(d, v) for d, v in advice.measured if OLD[0] <= (today - d).days <= OLD[1]]
            if min(len(new), len(old)) < ENOUGH or (change := (median(new) / median(v for _, v in old) - 1) * 100) >= GREW:
                continue
            part = partes.label(slot.chosen.name, slot.chosen.muscle)
            options = [o for o in slot.options if o.key not in used and o.kind == slot.chosen.kind and o.muscle == slot.chosen.muscle and partes.label(o.name, o.muscle) == part]
            if options:
                weeks = round(median((today - d).days for d, _ in old) / 7)
                less = -change >= progresion.SURE_DOWN * progresion.NOISE * math.sqrt(1 / len(new) + 1 / len(old))  # «menos» solo si es más que lo que varía un día
                like = slot.chosen.key.split()[0]  # si hay, uno que ya hiciste o el mismo movimiento con otro agarre o máquina: seguro está en tu gimnasio
                found.append((x.index == first, Stall(x.place, advice.exercise, slot.chosen.key, slot.key, weeks, change, max(options, key=lambda o: (o.sessions > 0, o.key.split()[0] == like, -o.fatigue, o.sessions)), part, x.name, less)))
    return {place: max((f for f in found if f[1].place == place), key=lambda f: (f[0], -f[1].change))[1] for place in dict.fromkeys(f[1].place for f in found)}


def x_name(x: programa.Suggested, slot: programa.Slot) -> str:
    """Con qué nombre lo anotas, si Hevy lo tradujo: el identificador es el mismo."""
    return next((k for k, v in x.templates.items() if v and v == slot.chosen.template), "")


# ------------------------------------------------------------------ cómo se ve


Face = Callable[[str], str]  # la dirección de una imagen -> cómo se dibuja


def _image(name: str, pictures: Mapping[str, str]) -> str:
    return gym.safe_image(pictures.get(gym.plain(name) or name))


def _set(value: Mapping[str, Any]) -> str:
    return f"data-gym-set='{html.escape(json.dumps(value, ensure_ascii=False, separators=(',', ':')), quote=True)}'"


def _why(x: progresion.Advice) -> tuple[str, str]:
    """(por qué, el peso de antes) en pocas palabras."""
    low, high = x.reps or (0, 0)
    before = f"{gym.kg(x.weight / x.scale)} kg" if x.weight and x.scale and abs(x.scale - 1) > 0.001 else ""
    if x.care and x.action == "cuida" and x.kind == "peso" and not x.weight:
        return "Primera vez: parte muy liviano", ""
    if said := tendon.brief(x):
        return said, before
    if x.action == "cadera":
        return "Fuerza de cadera, por tu rodilla", ""
    if x.care:
        return molestia.because(x.care), before or ("" if x.action == "pausa" else "Igual")
    if x.force:
        return fuerza.SAYS[x.force], ""
    if x.action == "nuevo":
        return "Primera vez: elige el peso" if x.kind in ("peso", "asistido") else "Primera vez: sin peso", ""
    if x.action == "sube":
        reached = re.match(r"Llegaste a \d+", x.why)
        return (f"Pasas a {low}–{high} repeticiones" if x.why.startswith("Venías") else reached[0] if reached else "Te sobraron repeticiones"), before
    if x.action in ("baja", "retoma", "descarga"):
        return {"baja": f"Para llegar a {low}–{high}", "retoma": "Vuelves de a poco", "descarga": "Semana de descarga"}[x.action], before
    if x.reps:
        did = [m[1] for t in x.before if (m := re.search(r"×(\d+)", t))]
        return (f"Hiciste {join_words(did)}; la meta es {high}" if 0 < len(did) <= 4 else f"Meta: {high} en cada serie"), "Igual"
    return "Igual que la última vez", "Igual"


def _amount(e: progresion.Advice, before: str) -> str:
    """El peso que toca y, chico, el de antes. En el del foco de fuerza, la serie pesada y las que siguen."""
    if e.force and e.weight:
        first, *more = fuerza.groups(e.series)
        rest = f"<s>y {more[0][0]} con {gym.kg(more[0][1])} kg</s>" if more else f"<s>{first[0]} series</s>" if first[0] > 1 else ""
        return f"<strong class='is-force'>{gym.kg(first[1])} kg × {first[2]}</strong>{rest}"
    return f"{f'<s>{before}</s>' if before else ''}<strong class='is-{e.direction}'>{html.escape(f'{gym.kg(e.weight)} kg' if e.weight else e.plan)}</strong>"


def _rows(x: Next, face: Face, pictures: Mapping[str, str]) -> str:
    """Los pesos que te tocan: primero lo que cambió y, de eso, lo que cuidas."""
    found = sorted(((e, *_why(e)) for e in x.plan.exercises if not e.skipped), key=lambda f: (not f[0].force, f[2] == "Igual", not f[0].care))
    items = [f"<li>{face(_image(e.exercise, pictures))}<div><b>{html.escape(e.exercise)}</b><small>{html.escape(said)}</small></div>"
             f"<p>{_amount(e, before)}</p></li>"
             for e, said, before in found]
    if not items:
        return ""
    more = f"<details class='pl-more'><summary>Ver los {len(items)}</summary><ul>{''.join(items[SHOWN:])}</ul></details>" if len(items) > SHOWN + 1 else ""
    return (f"<div class='pl-list'><h4>{'Lo que cambia' if any(before != 'Igual' for _, _, before in found) else 'Tus pesos'}</h4>"
            f"<ul>{''.join(items[:SHOWN] if more else items)}</ul>{more}</div>")


def _strip(title: str, small: str, on: bool, *, there: bool = False, bad: bool = False) -> str:
    """En qué va el piloto, con su interruptor."""
    mark = "<span class='pl-ok' aria-hidden='true'><svg viewBox='0 0 24 24'><path d='m5 12.5 4.5 4.5L19 7.5'/></svg></span>" if there else ""
    return (f"<div class='pl-top'>{mark}<div><b>{html.escape(title)}</b><small{' class=is-bad' if bad else ''}>{html.escape(small)}</small></div>"
            f"<button type='button' class='pl-switch' role='switch' aria-checked='{str(on).lower()}' aria-label='Piloto automático' {_set({'piloto': {'encendido': not on}})}></button></div>")


def inside(a: Analysis, x: Next, face: Face, pictures: Mapping[str, str], *, skip: bool) -> str:
    """Lo que va dentro de la tarjeta de tu próxima rutina: si ya está en Hevy, qué cambia y qué puedes hacer. Apagado se ve lo mismo, y la mandas tú."""
    on, key = is_on(a), html.escape(x.plan.key, quote=True)
    foot = (f"<div class='pl-do'><button type='button' data-train-start='{key}'>Entrenar en Pulsar</button>"
            f"{'<button type=button data-rt-skip>Omitir</button>' if skip else ''}</div>")
    if not on:
        send = (f"<button type='button' class='rt-go' data-action='hevy-send' data-routine='{key}' data-needs-hevy hidden><span class='label'>Mandar a Hevy</span></button>"
                "<p class='pl-sent' data-hevy-sent role='status' hidden></p>")
        return f"{_rows(x, face, pictures)}{send}{_strip('Piloto automático', 'La deja en tu Hevy sin abrir Pulsar', on)}{foot}"
    there = _there(a.pilot, x)
    problem = "" if there else str(a.pilot.get("problema") or "")
    title = "Ya está en tu Hevy" if there else "No pude mandarla a Hevy" if problem else "Va camino a tu Hevy"
    return f"{_strip(title, problem or ('En la carpeta «Hoy»' if there else 'Piloto automático'), on, there=there, bad=bool(problem))}{_rows(x, face, pictures)}{foot}"


def waiting(a: Analysis) -> str:
    """Encendido, pero sin saber qué rutina sigue."""
    return f"<section class='pl'>{_strip('Piloto automático', 'Planifica tu semana en Ajustes y sabré cuál sigue', True)}</section>" if is_on(a) else ""


def asks(stalls: Mapping[str, Stall], here: str, face: Face, pictures: Mapping[str, str]) -> str:
    """Los cambios de ejercicio que se te proponen, uno por gimnasio."""
    return "".join(_ask(s, face, pictures, s.place != here) for s in stalls.values())


def _ask(s: Stall, face: Face, pictures: Mapping[str, str], hidden: bool) -> str:
    said = f"Misma parte: {s.part[:1].lower()}{s.part[1:]}" if s.part else "Mismo músculo"
    leave = _set({"piloto": {"dejar": f"{s.place}|{s.key}"}})
    change = _set({"editar": {"cambios": {s.place: {s.slot: s.better.key}}}})
    return (f"<section class='pl pl-ask' data-note data-gym='{html.escape(s.place, quote=True)}'{' hidden' if hidden else ''}><h3>Esto lo decides tú</h3><p class='sub muted'>{html.escape(s.exercise)}{f', en {html.escape(s.routine)}' if s.routine else ''}: {f'{fmt(-s.change)}% menos en' if s.less else 'igual hace'} {s.weeks} semanas</p>"
            f"<div class='pl-swap'>{face(_image(s.exercise, pictures))}<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M5 12h14m-6-6 6 6-6 6'/></svg>{face(s.better.image)}<div><b>{html.escape(s.better.name)}</b>"
            f"<small>{html.escape(said)}</small></div></div><div class='pl-btns'><button type='button' {leave}>Dejarlo</button><button type='button' class='is-main' {change}>Cambiarlo</button></div></section>")
