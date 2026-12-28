# Escrito por Matías Hernán
"""Cómo se ve tu plan de carrera: la sesión de hoy (en Hoy), el plan semana a semana (en Correr o Cardio) y el formulario.

Cada sesión se muestra con su dibujo: el ancho es el tiempo y el alto, cuánto cuesta. Los textos largos quedan dentro de cada tarjeta.
Las acciones son de carrera.js, que se las pide a la app del PC o al servidor del iPhone."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from html import escape
from typing import Any

from . import ajustes, carrera, charts, corredor, futuro, hoy, huella, insights, leccion, mejor_hora, molestia, plan_semanal, reloj, resfrio, traer, trote
from .ajustes import Followed, Proposal
from .analysis import Analysis
from .carrera import Plan, Session
from .formats import WEEKDAYS, fmt, fmt_long, fmt_short, join_words

PHASES = {"base": "Base", "especifica": "Ritmo de carrera", "suave": "Semana suave", "puesta": "Puesta a punto", "carrera": "La carrera"}
PHASE_TEXT = {
    "base": "Kilómetros suaves y los primeros cambios de ritmo: el cimiento de todo lo que viene.",
    "especifica": "Las sesiones se parecen cada vez más a tu carrera.",
    "suave": "Menos kilómetros a propósito: en las semanas suaves tu cuerpo asimila lo entrenado.",
    "puesta": "Bajan los kilómetros y se mantiene el ritmo, para llegar con las piernas frescas sin perder forma.",
    "carrera": "Poco y suave. El trabajo ya está hecho: ahora toca llegar con ganas.",
}
STATES = {"hecha": "Hecha", "otro-dia": "Hecha otro día", "hoy": "Hoy", "pendiente": "", "sin-hacer": "Sin hacer"}
DAYS = ("L", "M", "X", "J", "V", "S", "D")
# El ícono de cada tipo de sesión: trazos simples en un cuadro de 24 (el color lo pone la hoja de estilos)
ICONS = {
    "suave": "M3 14c3-4 6-4 9 0s6 4 9 0", "rectas": "M4 7h11m-4-4 4 4-4 4M4 17h11m-4-4 4 4-4 4", "largo": "M6 21 10 3M18 21 14 3M12 6v2m0 4v2m0 4v2",
    "umbral": "M3 19h4l4-7h4l6-9", "series": "M5 19V12m5 7V8m5 11V12m5 7V5", "ritmo": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 5a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z",
    "cambios": "M3 17 8 9l4 6 4-8 5 10", "caminata": "M9 4a1.5 1.5 0 1 0 0 .1M8 21l2-7 3 2v5m-3-7 1-4 4 3h3", "activacion": "M13 2 5 14h6l-1 8 8-12h-6l1-8Z",
    "carrera": "M5 21V4m0 0h11l-2 4 2 4H5", "preparacion": "M5 21V4m0 0h11l-2 4 2 4H5M9 8h3", "descanso": "M20 14A8 8 0 1 1 10 4a7 7 0 0 0 10 10Z",
}


def icon(kind: str) -> str:
    path = ICONS.get(kind, ICONS["suave"])
    return (f"<span class='rc-ico' aria-hidden='true'><svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.1' "
            f"stroke-linecap='round' stroke-linejoin='round'><path d='{path}'/></svg></span>")


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


@dataclass(frozen=True)
class View:
    """Todo lo que se muestra del plan, calculado una sola vez."""

    plan: Plan
    seen: tuple[Followed, ...]
    change: Proposal | None
    today: date
    moves: Mapping[str, tuple[date, ...]] = field(default_factory=dict)  # a qué días se puede pasar cada sesión que falta
    gym: Mapping[date, tuple[str, bool]] = field(default_factory=dict)  # día -> (rutina de gimnasio, ya hecha)
    lessons: Mapping[str, leccion.Lesson] = field(default_factory=dict)  # las que no salieron: qué pasó y qué hacer
    hours: Mapping[str, mejor_hora.Hours] = field(default_factory=dict)  # las que vienen: a qué hora conviene salir

    @property
    def now(self) -> Followed | None:
        """La sesión de hoy, si todavía no la haces."""
        return next((f for f in self.seen if f.state == "hoy" and f.session.kind != "descanso"), None)

    @property
    def coming(self) -> Followed | None:
        return next((f for f in self.seen if f.state == "pendiente" and f.session.kind != "descanso"), None)

    @property
    def over(self) -> bool:
        return self.today > self.plan.goal.date


def view(a: Analysis) -> View | None:
    plan = carrera.load(a)
    if plan is None:
        return None
    seen = tuple(ajustes.follow(plan, a))
    moves = {f.session.id: tuple(ajustes.move_days(plan, a, f.session)) for f in seen
             if not f.done and f.session.date >= a.today.date and f.session.kind not in ("carrera", "descanso")}
    return View(plan, seen, ajustes.proposal(plan, a), a.today.date, moves, gym_days(a, plan), leccion.troubles(a, plan, seen),
                {f.session.id: x for f in seen if not f.done and (x := mejor_hora.for_session(a, f.session)) is not None})


def gym_days(a: Analysis, plan: Plan) -> dict[date, tuple[str, bool]]:
    """Tu gimnasio en el calendario del plan: lo que hiciste y, de hoy en adelante, lo de tu semana de gimnasio planificada."""
    first, last = plan.start, plan.goal.date
    out: dict[date, tuple[str, bool]] = {}
    for w in sorted(a.gym, key=lambda w: w.start):
        day = date.fromisoformat(w.date)
        if first <= day <= last:
            out[day] = (w.title, True)
    names = plan_semanal.titles(a.gym)
    day = max(a.today.date, first)
    while day <= last:
        key = a.week_plan.get(day.weekday())
        if day not in out and key in names:
            out[day] = (names[key], False)
        day += timedelta(days=1)
    return out


GYM_ICON = ("<span class='rc-ico rc-ico-gym' aria-hidden='true'><svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2.1' "
            "stroke-linecap='round' stroke-linejoin='round'><path d='M6 7v10M3 9v6M18 7v10M21 9v6M6 12h12'/></svg></span>")


# ------------------------------------------------------------------ una sesión


def _minutes(s: float) -> str:
    if s < 60:
        return f"{s:.0f} s"
    if s % 60:
        return f"{s / 60:.1f} min".replace(".", ",") if s % 30 == 0 else f"{s:.0f} s"
    hours, rest = divmod(round(s / 60), 60)
    return f"{hours} h {rest:02d}" if hours else f"{rest} min"


def _length(p: Mapping[str, Any]) -> str:
    if "s" in p:
        return _minutes(p["s"])
    return f"{fmt(p['m'], 0)} m" if p["m"] < 1000 else f"{fmt(p['m'] / 1000, 0 if p['m'] % 1000 == 0 else 1)} km"


def _pace(v: float) -> str:
    return insights.pace(v).removesuffix(" min/km")


def step_text(p: Mapping[str, Any]) -> str:
    """Un paso en palabras: «6 min a ritmo de 6:12 a 6:23 por km»."""
    size = _length(p)
    if "v" in p:
        return f"<b>{size}</b> entre {_pace(p['v'][1])} y {_pace(p['v'][0])} por km"
    beat = f", pulso entre {p['fc'][0]} y {p['fc'][1]}" if "fc" in p else ""
    words = {"calentamiento": "suaves, para entrar en calor", "vuelta": "suaves, para terminar", "rodaje": "suaves", "suave": "de trote muy suave",
             "caminar": "caminando", "recta": "rápido y suelto"}
    return f"<b>{size}</b> {words[p['k']]}{beat if p['k'] in ('rodaje', 'calentamiento') else ''}"


def steps_html(steps: Iterable[Mapping[str, Any]]) -> str:
    items = []
    for p in steps:
        if "x" in p:
            items.append(f"<li class='rc-rep'><span>{p['x']} veces</span><ul>{''.join(f'<li>{step_text(q)}</li>' for q in p['pasos'])}</ul></li>")
        else:
            items.append(f"<li>{step_text(p)}</li>")
    return f"<ol class='rc-steps'>{''.join(items)}</ol>"


LEVEL = {"calentamiento": 40, "vuelta": 34, "rodaje": 46, "suave": 22, "caminar": 14, "recta": 88, "rapido": 92}


def shape(steps: Sequence[Mapping[str, Any]]) -> str:
    """El dibujo de la sesión: cada paso, tan ancho como dura y tan alto como cuesta."""
    flat = [q for p in steps for q in (p["pasos"] * p["x"] if "x" in p else [p])]
    if len(flat) < 2:  # de un solo tirón: no hay nada que dibujar
        return ""
    blue, orange = (charts.resolve(t, "dark") for t in ("@ctl", "@atl"))  # con su color propio, por si la hoja de estilos es de antes
    bars = []
    for p in flat:
        seconds = p.get("s") or p["m"] / (sum(p["v"]) / 2 if "v" in p else 2.2)
        hard = p["k"] in ("rapido", "recta")
        css, color = ("rc-hard", orange) if hard else ("rc-walk", "var(--grid)") if p["k"] == "caminar" else ("rc-easy", blue)
        bars.append(f"<i class='{css}' style='flex-grow:{max(seconds, 25):.0f};height:{LEVEL[p['k']]}%;background:{color}'></i>")
    return f"<div class='rc-shape' aria-hidden='true'>{''.join(bars)}</div>"


def _size(s: Session) -> str:
    """«5,5 km · unos 41 min». Si el nombre ya dice los kilómetros, solo el tiempo."""
    km, time = f"{fmt(s.km, 0 if s.km % 1 == 0 else 1)} km", f"{'unos ' if s.kind != 'carrera' else ''}{_minutes(round(s.seconds / 60) * 60)}"
    return time[:1].upper() + time[1:] if km in s.name else f"{km} · {time}"


def plain_name(name: str) -> str:
    """«Rodaje suave» es jerga: en pantalla se dice «Trote suave». En tu reloj conserva el nombre con que se mandó."""
    return re.sub(r"\bRodaje\b", "Trote", name)


def _title(s: Session) -> str:
    """El nombre sin los kilómetros, que en Hoy van aparte y en grande."""
    name = re.sub(r"\s+\d+(?:[.,]\d+)?\s*km$", "", plain_name(s.name)) or s.name
    name = re.sub(r"(\d) × (\d+)(?: (min|km|m|s)\b)?", lambda m: m[0].replace(" ", "\u00a0"), name)  # «3 × 6 min» no se parte en dos líneas
    return "Salida larga" if name == "Largo" else name


def _watch(plan: Plan, f: Followed, today: date, in_app: bool) -> str:
    """El botón para mandar una sesión, o que ya está en el reloj."""
    s = f.session
    if not in_app or f.done or s.date < today or not s.steps:
        return ""
    state = reloj.state(plan, s)
    if state == "listo":
        return "<p class='rc-sent'>En tu Garmin</p>"
    text = "Actualizar en el reloj" if state == "viejo" else "Mandar al reloj"
    return f"<button type='button' class='pill rc-send' data-race-send='{_esc(s.id)}'><span class='label'>{text}</span></button>"


def _inside(v: View, f: Followed, in_app: bool) -> str:
    plan, today, s = v.plan, v.today, f.session
    done = ""
    if f.run is not None:
        km = ajustes.km_of(f.run)
        pace = f" a {insights.pace(f.run.distance_m / f.run.duration_s)}" if f.run.distance_m and f.run.duration_s else ""
        done = f"<p class='rc-done'>Corriste {fmt(km)} km{pace}, el {fmt_short(date.fromisoformat(f.run.date), today)}.</p>{_result(f)}{_learned(v.lessons.get(s.id))}"
    note = f"<p class='rc-note'>{_esc(s.note)}</p>" if s.note else ""
    why = f"<p class='rc-why'>{_esc(carrera.WHY[s.kind])}</p>" if s.kind in carrera.WHY else ""
    drawn = "class='hu'" in done  # si ya se ve lo que corriste, no se repite lo que pedía
    return f"{done}{note}{'' if drawn else shape(s.steps)}{steps_html(s.steps) if s.steps else ''}{why}{mejor_hora.piece(v.hours.get(s.id))}{_watch(plan, f, today, in_app)}{_mine(v, f, in_app)}"


def _mine(v: View, f: Followed, in_app: bool) -> str:
    """Cambiarla de día o decir que no puedes. Los días posibles van en la página: elegir uno es un solo toque."""
    s, today = f.session, v.today
    if not in_app or s.id not in v.moves:
        return ""
    days = v.moves[s.id]
    chips = "".join(f"<button type='button' class='pill' data-race-move='{_esc(s.id)}' data-race-day='{d.isoformat()}'><span class='label'>{_day(d, today)}</span></button>"
                    for d in days)
    move = (f"<details class='rc-move'><summary>Cambiar de día</summary><div class='rc-days'>{chips}</div><p class='fine'>Hasta una semana antes o después, "
            "en un día sin otra salida.</p></details>" if chips else "")
    word = "Hoy no puedo" if s.date == today else "No puedo hacerla"
    return (f"<div class='rc-mine'>{move}<button type='button' class='link rc-skip' data-race-skip='{_esc(s.id)}'><span class='label'>{word}</span></button></div>")



def _result(f: Followed) -> str:
    """Cómo te salió: la frase y, si había tramos a ritmo, cada uno contra lo pedido."""
    c = f.check
    if c is None:
        return ""
    trace = huella.measured(f.session.kind, f.session.steps, c)
    return f"<p class='rc-check rc-is-{c.level}'><b>{c.word}.</b> {_esc(c.text)}</p>{huella.big(trace) if trace else ''}"


def _learned(x: leccion.Lesson | None) -> str:
    """Si no salió: por qué pudo ser y qué hacer la próxima vez."""
    if x is None:
        return ""
    return (f"<div class='rc-learned'><p><b>Por qué pudo pasar</b>{_esc('. '.join(p.text for p in x.why))}.</p><p><b>La próxima vez</b>{_esc(x.tip.removeprefix('La próxima vez ')[:1].upper() + x.tip.removeprefix('La próxima vez ')[1:])}</p></div>")


# ------------------------------------------------------------------ los cambios


def change_box(v: View, in_app: bool, *, title: bool = True) -> str:
    """«Hoy conviene ir suave»: por qué, qué cambia y los dos botones."""
    p = v.change
    if p is None:
        return ""
    rows = "".join(f"<li><span>{_day(c.date, v.today)}</span><s>{_esc(plain_name(c.before))}</s><b>{_esc(plain_name(c.after))}</b></li>" for c in p.changes)
    dates = {c.date for c in p.changes}
    on_watch = any(s.garmin and (s.date in dates or p.kind == "ritmos") for s in v.plan.sessions if s.date >= v.today)
    yes = ("Rehacer desde hoy" if p.alt is not None else "Cambiar") + (" y actualizar el reloj" if on_watch else "")
    other = (f"<button type='button' class='pill' data-race-answer='{_esc(p.id)}' data-race-accept='suave'><span class='label'>{_esc(p.alt_label)}</span></button>"
             if p.alt is not None else "")
    buttons = (f"<div class='rc-choose'><button type='button' class='cta' data-race-answer='{_esc(p.id)}' data-race-accept='1'><span class='label'>{yes}"
               f"</span></button>{other}<button type='button' class='pill' data-race-answer='{_esc(p.id)}'><span class='label'>Dejarlo como está</span></button></div>"
               if in_app else "")
    head = f"<h3>{_esc(p.title)}</h3>" if title else ""
    return f"<div class='rc-change'>{head}<p>{_esc(p.reason)}</p>{f'<ul class=rc-diff>{rows}</ul>' if rows else ''}{buttons}</div>"


def _day(day: date, today: date) -> str:
    back = (day - today).days
    return "Hoy" if back == 0 else "Mañana" if back == 1 else f"{WEEKDAYS[day.weekday()][:3].capitalize()} {day.day}"


# ------------------------------------------------------------------ en Hoy


LESS = {"corto": "Más corto", "suave": "Más suave", "facil": "Sin tramos rápidos"}
BECAUSE = {"resfrio": "por tu resfrío", "cansancio": "por tu cansancio", "molestia": "por tu molestia", "enfermo": "mientras te recuperas"}


def _why(v: View, s: Session) -> str:
    """Por qué hoy no es lo que decía tu plan, en una línea."""
    info = v.plan.unwell
    if not s.note:
        return ""
    if s.note.startswith("Por ") and info.get("motivo") in BECAUSE:
        mark = {"molestia": molestia.ICON, "cansancio": hoy.MOON}.get(info["motivo"], resfrio.ICON)
        return hoy.line(mark, f"{LESS.get(info.get('nivel', ''), 'Más suave')} {BECAUSE[info['motivo']]}")
    if s.note == ajustes.BACK_NOTE:
        return hoy.line(resfrio.ICON, "Vuelves de a poco")
    return hoy.line(molestia.ICON if s.note.startswith("Cuidando ") else hoy.MOVED, s.note.removesuffix("."))


def _drawing(s: Session) -> str:
    """De un tirón, el pulso que tienes que mantener. Con tramos, la forma de la sesión."""
    step = s.steps[0] if len(s.steps) == 1 else {}
    return hoy.pulse(*step["fc"]) if "x" not in step and step.get("fc") else shape(s.steps)


def _buttons(v: View, s: Session) -> str:
    """Cambiarla de día o decir que hoy no puedes: dos botones iguales. Los días se abren debajo, y se cierran con el mismo toque."""
    if s.id not in v.moves:
        return ""
    chips = "".join(f"<button type='button' class='pill' data-race-move='{_esc(s.id)}' data-race-day='{d.isoformat()}'><span class='label'>{_day(d, v.today)}</span></button>"
                    for d in v.moves[s.id])
    move = "<button type='button' data-td-days aria-expanded='false' aria-controls='td-days'>Cambiar de día</button>" if chips else ""
    days = f"<div class='td-days' id='td-days' hidden><div class='rc-days'>{chips}</div><p class='fine'>Hasta una semana antes o después, en un día sin otra salida.</p></div>" if chips else ""
    return f"<div class='td-two'>{move}<button type='button' data-race-skip='{_esc(s.id)}'><span class='label'>Hoy no puedo</span></button></div>{days}"


def hero(v: View, in_app: bool, extra: str = "") -> str:
    """Lo primero de Hoy cuando el plan tiene algo para hoy. ``extra``: tu rutina de gimnasio, si también toca."""
    f = v.now
    if f is None or v.over:
        return ""
    s, day = f.session, hoy.today_word(v.today)
    if v.change is not None and v.change.kind == "cuerpo":
        return (f"<section class='card today td rc-today' aria-labelledby='hoy-titulo'><p class='eyebrow'>{day} te tocaba: {_esc(plain_name(s.name))}</p>"
                f"<h2 id='hoy-titulo'>{_esc(v.change.title)}</h2>{change_box(v, in_app, title=False)}{extra}</section>")
    race = s.kind == "carrera"
    title = ("Hoy es tu prueba" if v.plan.goal.mode == "rapido" else "Hoy es tu carrera") if race else _title(s)
    can, state = in_app and bool(s.steps), reloj.state(v.plan, s)
    sent = "<p class='rc-sent'>En tu reloj</p>" if can and state == "listo" else ""
    send = (f"<button type='button' class='cta' data-race-send='{_esc(s.id)}'><span class='label'>{'Actualizar en el reloj' if state == 'viejo' else 'Mandar al reloj'}</span></button>"
            if can and not sent else "")
    why, single = _why(v, s), len(s.steps) == 1 and "x" not in s.steps[0]
    # de un tirón, el dibujo ya lo dice todo; con tramos hacen falta los ritmos: a un toque
    steps = "" if single and s.steps[0].get("fc") or not s.steps else f"<details class='td-steps'><summary>Paso a paso</summary>{steps_html(s.steps)}</details>"
    return (f"<section class='card today td rc-today' aria-labelledby='hoy-titulo'><div class='td-run'><div><p class='eyebrow'>{_esc(s.name) if race else f'{day} te toca'}</p>"
            f"<h2 id='hoy-titulo'>{_esc(title)}</h2><p class='td-big'>{fmt(s.km, 0 if s.km % 1 == 0 else 1)} <small>km</small></p>"
            f"<p class='td-time'>{'' if race else 'unos '}{_minutes(round(s.seconds / 60) * 60)}</p></div>{_drawing(s)}</div>"
            f"{f'<div class=td-notes>{why}{sent}</div>' if why or sent else ''}{mejor_hora.today_line(v.hours.get(s.id))}{steps}{send}{_buttons(v, s) if in_app else ''}{extra}</section>")


def race_near(v: View, day: date) -> bool:
    """¿Ese día es tu carrera, su víspera o el día después? Ahí no se ofrecen pesas: llegas con las piernas frescas y después descansan."""
    goal = v.plan.goal
    days = [goal.date] if goal.race else []
    return any(abs((day - x).days) <= 1 for x in (*days, *([goal.tune[0]] if goal.tune else [])))


def rest(v: View, below: str = "") -> str:
    """Hoy tu plan no pide correr, y ya empezó: descansas."""
    if v.plan.goal.race and v.today == v.plan.goal.date + timedelta(days=1):
        return hoy.rest(v.today, "Ayer fue tu prueba" if v.plan.goal.mode == "rapido" else "Ayer fue tu carrera", below)
    ahead = v.coming
    if ahead is None or v.now is not None or v.over or v.today < v.plan.start:
        return ""
    s = ahead.session
    name, km = _title(s), f"{fmt(s.km, 0 if s.km % 1 == 0 else 1)} km"
    return hoy.rest(v.today, f"{_day(s.date, v.today)}: {name[:1].lower()}{name[1:]}, {km}" if s.kind != "carrera" else f"{_day(s.date, v.today)}: tu carrera", below)


def finished(v: View, told: str = "") -> str:
    """La sesión de hoy, ya hecha: cómo te salió contra lo que pedía el plan. ``told``: lo que ya dice la portada de «Cómo te fue», para no repetirlo."""
    f = next((f for f in v.seen if f.run is not None and f.run.date == v.today.isoformat()), None)
    if f is None or v.over or (told and f.check is not None and f.check.text == told):
        return ""
    return (f"<section class='card rc-finished'><p class='eyebrow'>Tu plan de carrera</p><h3>{_esc(plain_name(f.session.name))}</h3>"
            f"{_result(f) or '<p>Sesión hecha.</p>'}</section>")


def notice(v: View, in_app: bool) -> str:
    """Un cambio que no es de hoy: en su propia tarjeta, debajo."""
    if v.change is None or v.change.kind == "cuerpo":
        return ""
    return f"<section class='card rc-card-change'><p class='eyebrow'>Tu plan de carrera</p>{change_box(v, in_app)}</section>"


# ------------------------------------------------------------------ la tarjeta del plan


def _columns(v: View) -> str:
    """Los kilómetros de cada semana: lo planeado y, encima, lo hecho."""
    plan = v.plan
    asked = [0.0] * plan.weeks
    made = [0.0] * plan.weeks
    for f in v.seen:
        if f.session.kind != "carrera" and f.session.week <= plan.weeks:
            asked[f.session.week - 1] += f.session.km
            made[f.session.week - 1] += ajustes.km_of(f.run) if f.run else 0.0
    top = max([*asked, *made, 1.0])
    here = min(max(plan.week_of(v.today), 1), plan.weeks)
    blue = charts.resolve("@ctl", "dark")
    items = []
    for i, (want, did) in enumerate(zip(asked, made), 1):
        label = f"Semana {i}: {fmt(want, 0)} km" + (f", hiciste {fmt(did, 0)}" if i <= here and did else "")
        race = "<em>🏁</em>" if i == plan.weeks else ""
        items.append(f"<button type='button' data-rc-to='{i}' aria-label='{label}' class='rc-col rc-{plan.phases[i - 1]}{' is-now' if i == here else ''}'>{race}"
                     f"<span style='height:{max(want / top * 100, 3):.0f}%;border-color:{blue}'></span>"
                     + (f"<i style='height:{min(did / top * 100, 100):.0f}%;background:{blue}'></i>" if did else "") + "</button>")
    return (f"<div class='rc-chart'><div class='rc-cols'>{''.join(items)}</div><u style='top:0'>{fmt(top, 0)} km</u><u style='bottom:0'>0</u></div>"
            f"<p class='rc-ends'><span>{fmt_short(plan.start, v.today)}</span><span>{fmt_short(plan.goal.date, v.today)}</span></p>"
            "<p class='rc-key'><span><i></i>Planeado</span><span><i class='on'></i>Hecho</span></p>")


def _pulse(s: Session) -> str:
    """«pulso 137 a 169», si toda la sesión va a un solo pulso."""
    step = s.steps[0] if len(s.steps) == 1 else {}
    return f"pulso {step['fc'][0]} a {step['fc'][1]}" if "x" not in step and step.get("fc") else ""


def _bar(rows: Sequence[Followed], asked: float, made: float) -> str:
    """La semana en una barra: un tramo por salida, del largo de sus kilómetros y con el color de su tipo. Lleno, si ya la hiciste."""
    parts = "".join(f"<i class='rc-k-{f.session.kind}{' is-done' if f.done else ''}' style='flex-grow:{max(f.session.km, 1):.1f}'></i>" for f in rows)
    done = sum(1 for f in rows if f.done)
    return f"<div class='rw-bar' role='img' aria-label='{fmt(made, 0)} de {fmt(asked, 0)} km, {done} de {len(rows)} salidas'>{parts}</div>" if rows else ""


def _week(v: View, number: int, here: int, in_app: bool) -> str:
    """Una semana del plan: cuánto llevas y cada salida en una línea, con la de hoy destacada."""
    plan, start = v.plan, v.plan.start + timedelta(weeks=number - 1)
    rows = [f for f in v.seen if f.session.week == number]
    runs = sorted((f for f in rows if f.session.kind != "descanso"), key=lambda f: f.session.date)
    km = sum(f.session.km for f in runs if f.session.kind != "carrera")
    made = sum(ajustes.km_of(f.run) for f in runs if f.run)
    phase = plan.phases[number - 1]
    items: list[tuple[date, int, str]] = []
    for day, (title, done) in v.gym.items():
        if start <= day < start + timedelta(days=7):
            items.append((day, 1, f"<div class='rc-g{' is-done' if done else ''}'><span class='rc-day'>{WEEKDAYS[day.weekday()][:3].capitalize()}<b>{day.day}</b></span>{GYM_ICON}"
                                  f"<span class='rc-what'><b>Gimnasio · {_esc(title)}</b><small>{'Hecho' if done else 'Tu semana de gimnasio'}</small></span></div>"))
    sent = [reloj.state(plan, f.session) for f in runs if f.state in ("hoy", "pendiente")]
    traces = {f.session.id: huella.of(f) for f in runs}
    longest = max((t.seconds for t in traces.values() if t), default=0.0)
    for f in rows:
        s = f.session
        old = f.state in ("hoy", "pendiente") and reloj.state(plan, s) == "viejo"
        mark = (f.check.word if f.check else "") or STATES[f.state] or ("Cambió" if old else "")
        size = (("La sacaste tú" if s.note.startswith("La sacaste") else s.note.split(": ", 1)[0] if s.note.startswith("Cuidando ") else "Tu cuerpo lo necesitaba") if s.kind == "descanso" else _size(s))
        if f.run is not None and f.run.distance_m and f.run.duration_s:  # ya corrida: lo que hiciste, no lo que tocaba
            ran = round(ajustes.km_of(f.run), 1)
            size = f"{fmt(ran, 0 if ran % 1 == 0 else 1)} km a {_pace(f.run.distance_m / f.run.duration_s)}"
            size = f"Corriste {size}" if mark == "Hecha" else size
        elif f.state == "hoy" and (pulse := _pulse(s)):
            size += f" · {pulse}"
        # lo hecho se ve en la huella, que va llena: solo se escribe si hay algo más que decir
        word = "<i class='km-say'>Hecha. </i>" if mark == "Hecha" else f"<em>{mark}</em> · " if mark else ""
        size = size[:1].lower() + size[1:] if word and size.startswith("Unos ") else size
        trace = traces.get(s.id)
        items.append((s.date, 0, f"<details class='rc-s is-{f.state} rc-k-{s.kind}{f' rc-is-{f.check.level}' if f.check else ''}'><summary><span class='rc-day'>{WEEKDAYS[s.date.weekday()][:3].capitalize()}<b>{s.date.day}</b></span>"
                     f"<span class='rc-what'><b>{_esc(plain_name(s.name))}</b><small>{word}{_esc(size)}</small></span>{huella.small(trace, longest) if trace else icon(s.kind)}</summary>"
                     f"<div class='rc-in'>{_inside(v, f, in_app)}</div></details>"))
    end = start + timedelta(days=6)
    days = f"{start.day} al {fmt_short(end, v.today)}" if start.month == end.month else f"{fmt_short(start, v.today)} al {fmt_short(end, v.today)}"
    empty = "<p class='sub muted'>Sin sesiones esta semana.</p>"
    said = f"<b>{fmt(made, 0)}</b> de {fmt(km, 0)} km" if number <= here else f"<b>{fmt(km, 0)}</b> km"
    ready = "<span class='rc-sent'>En tu Garmin</span>" if in_app and sent and set(sent) == {"listo"} else ""  # se dice una vez, no en cada salida
    return (f"<div class='rc-week is-hu' data-rc-week='{number}'{'' if number == here else ' hidden'}><div class='rc-week-head'><h4>Semana {number} <small>de {plan.weeks}</small></h4><small>{days}</small></div>"
            f"<p class='rw-km'><span>{said}</span><i class='rc-phase rc-p-{phase}'>{PHASES[phase]}</i></p>{_bar(runs, km, made)}"
            f"<div class='rw-list'>{''.join(html for _, _, html in sorted(items, key=lambda x: x[:2])) or empty}</div>"
            f"<div class='rw-foot'>{ready}<p>{PHASE_TEXT[phase]}</p></div></div>")


def _road(v: View, a: Analysis) -> str:
    """Tu camino a la meta: en cuánto habrías corrido tu carrera cada semana, hasta hoy, y lo que falta."""
    goal, today = v.plan.goal, v.today
    fit = carrera.fitness(a)
    if fit is None or not goal.race:
        return ""
    points = [(d, carrera.time_for(ten, goal.km, fit.weekly_km)) for d, ten in carrera.history(a, 20) if d < today]
    now = carrera.time_for(fit.ten_s, goal.km, fit.weekly_km)
    points.append((today, now))
    o = carrera.outlook(fit, goal.km, max(carrera.weeks_to(goal.date, today), 0.2), len(goal.days))
    end = goal.target or carrera.nice(o.likely, goal.km)
    first = points[0][0]
    span = max((goal.date - first).days, 1)
    values = [t for _, t in points] + [end]
    fast, slow = min(values), max(values)
    room = max(slow - fast, now * 0.02)

    def at(day: date, t: float) -> tuple[float, float]:
        return (day - first).days / span * 100, 10 + (t - fast) / room * 78  # más arriba, más rápido

    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in (at(*p) for p in points))
    (x0, y0), (x1, y1) = at(today, now), at(goal.date, end)
    blue, orange = (charts.resolve(t, "dark") for t in ("@ctl", "@atl"))
    best = min(points, key=lambda p: p[1])
    tick = lambda t, y: f"<u style='top:{y:.0f}%'>{insights.clock(round(t / 30) * 30)}</u>"  # noqa: E731
    ticks = tick(now, y0) + (tick(end, y1) if abs(y1 - y0) > 13 else "") + (tick(slow, 88) if min(88 - y0, 88 - y1) > 13 else "")
    word = {True: "tu meta", False: "lo razonable"}[goal.target is not None]
    area = f"{line} {at(today, now)[0]:.1f},100 {at(*points[0])[0]:.1f},100"
    return (f"<div class='rc-road'><h4>Tu camino a la meta</h4><p class='sub muted'>En cuánto habrías corrido tu carrera cada semana. Más arriba, más rápido.</p>"
            f"<div class='rc-road-plot'><svg viewBox='0 0 100 100' preserveAspectRatio='none' aria-hidden='true'>"
            f"<defs><linearGradient id='rc-fill' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='{blue}' stop-opacity='.35'/><stop offset='1' stop-color='{blue}' stop-opacity='0'/></linearGradient></defs>"
            f"<polygon points='{area}' fill='url(#rc-fill)'/><polyline points='{line}' fill='none' stroke='{blue}' stroke-width='2.4' vector-effect='non-scaling-stroke' stroke-linejoin='round'/>"
            f"<line x1='{x0:.1f}' y1='{y0:.1f}' x2='{x1:.1f}' y2='{y1:.1f}' stroke='{orange}' stroke-width='2' stroke-dasharray='5 5' vector-effect='non-scaling-stroke'/></svg>"
            f"<i style='left:{x0:.1f}%;top:{y0:.1f}%;background:{blue}'></i><i class='rc-flag' style='left:{x1:.1f}%;top:{y1:.1f}%;background:{orange}'></i>{ticks}</div>"
            f"<p class='rc-ends'><span>{fmt_short(first, today)}</span><span>{fmt_short(goal.date, today)}</span></p>"
            f"<p class='rc-key'><span><i class='on'></i>Tú</span><span><i class='rc-dash'></i>Hasta {word}</span></p>"
            + (f"<p class='sub muted'>Tu mejor momento de estos meses fue cerca del {fmt_short(best[0], today)}: {insights.clock(round(best[1] / 30) * 30)}.</p>"
               if best[0] < today and best[1] < now * 0.99 else "") + "</div>")


def _basis(v: View, a: Analysis) -> str:
    """En qué se basa el plan: tus datos, con números."""
    fit, today = carrera.fitness(a), v.today
    if fit is None:
        return ""
    runs, lines, brought = insights.runs(a), [], v.plan.origin == "garmin"
    hard = next(iter(carrera.efforts(runs, today, fit.weekly_km)), None)
    if hard:
        _, run, metres, seconds = hard
        km = metres / 1000
        lines.append(("Tu mejor tramo reciente", f"{fmt(km, 0 if km % 1 == 0 else 1)} km en {insights.clock(seconds)}, el {fmt_short(date.fromisoformat(run.date), today)}"))
    if fit.rate is not None:
        pace = (f"mejoras un {fmt(fit.rate)}% por semana" if fit.rate >= 0.15 else f"bajaste un {fmt(-fit.rate)}% por semana ({'sin contar el calor' if a.heat.runs else 'el calor también lo baja'})" if fit.rate <= -0.15
                else "te mantienes parejo")
        lines.append(("Cómo vienes, en dos meses", pace[:1].upper() + pace[1:]))
    lines.append(("Lo que corres por semana", f"{fmt(fit.weekly_km, 0)} km" + (f"; tu mejor mes del año, {fmt(fit.peak_week[0], 0)} km" if fit.peak_week and fit.peak_week[0] > fit.weekly_km * 1.1 else "")))
    if fit.best_year_km:
        lines.append(("Tu salida más larga", f"{fmt(fit.longest_km)} km en el último mes" + (f"; {fmt(fit.best_year_km)} en el año" if fit.best_year_km > fit.longest_km * 1.1 else "")
                      if fit.longest_km else f"{fmt(fit.best_year_km)} km en el año"))
    if fit.easy:
        lines.append(("Tu ritmo suave de verdad", f"{insights.pace(fit.easy)}, con el pulso tranquilo"))
    legs = carrera.leg_days(a)
    if legs:
        lines.append(("Tus días de pierna en el gimnasio", join_words([WEEKDAYS[d] for d in legs]) + ("" if brought else ": al día siguiente no van sesiones rápidas")))
    else:
        lines.append(("Fuerza", "Dos sesiones de piernas por semana te harían gastar menos energía al correr. En Gimnasio puedes elegir la meta «Correr mejor»."))
    checks = [f.check for f in v.seen if f.check]
    if checks:
        better, hard_ones = (sum(1 for c in checks if c.level in x) for x in (("mejor",), ("costo", "corta")))
        said = [f"{len(checks)} hechas"] + ([f"{better} mejor que lo pedido"] if better else []) + ([f"{hard_ones} que costaron"] if hard_ones else [])
        lines.append(("Tus sesiones del plan", ", ".join(said)))
    items = "".join(f"<div><dt>{_esc(k)}</dt><dd>{_esc(t)}</dd></div>" for k, t in lines)
    return (f"<details class='rc-basis'><summary>{'Con qué datos lo sigo' if brought else 'En qué se basa tu plan'}</summary><dl>{items}</dl><p class='fine'>Se vuelve a mirar cada vez que llegan datos nuevos. Si corres una carrera o un "
            "tramo mejor que lo previsto, o dos sesiones rápidas te quedan cortas, Pulsar te propone subir los ritmos; si te cuestan, bajarlos.</p></details>")


REASON_FORM = (  # motivo, título y qué hacer: guía práctica, no un diagnóstico
    ("cansancio", "Cansancio o estrés", "Duermes mal, tienes mucho trabajo o las piernas pesadas: baja unos días y vuelve."),
    ("resfrio", "Resfrío de nariz o garganta", "Sin fiebre y con ánimo: puedes trotar suave. Si a los 15 minutos te sientes peor, para."),
    ("enfermo", "Fiebre, pecho o cuerpo", "También dolor de estómago, de cabeza fuerte o mucho cansancio: no corras hasta estar un día sin eso y sin remedios para la fiebre."),
)
UNWELL_LEVELS = (("facil", "Sin sesiones rápidas"), ("suave", "Solo suave y más corto"), ("corto", "Solo trotes cortos"), ("nada", "No correr"))
UNWELL_RETURNS = (("lenta", "Lenta", "dos semanas"), ("normal", "Normal", "una semana"), ("rapida", "Rápida", "sigue el plan"))


def _radios(name: str, items: Sequence[tuple[str, str, str]], checked: str, extra: Mapping[str, str] | None = None) -> str:
    return "".join(f"<label class='rc-opt'><input type='radio' name='{name}' value='{key}'{' checked' if key == checked else ''}"
                   f"{extra.get(key, '') if extra else ''}><span><b>{_esc(title)}</b>{f'<small>{_esc(sub)}</small>' if sub else ''}</span></label>"
                   for key, title, sub in items)


def unwell_form(v: View, in_app: bool) -> str:
    """«No me siento bien»: qué tienes, por cuántos días, cuánto bajar y cómo volver."""
    if not in_app or v.over or ajustes.calming(v.plan, v.today):
        return ""
    hint = {key: f" data-nivel='{ajustes.REASONS[key][0]}' data-vuelta='{ajustes.REASONS[key][1]}'" for key in ajustes.REASONS}
    ache = ("<button type='button' class='rc-ache' data-ache-open='correr'><b>Una molestia al correr</b><small>Va aparte: dices dónde y cuánto molesta, y vuelves con trote y caminata.</small></button>")
    days = "".join(f"<option value='{n}'{' selected' if n == 5 else ''}>{n} días</option>" for n in range(ajustes.UNWELL_DAYS[0], ajustes.UNWELL_DAYS[1] + 1))
    return (f"<details class='rc-unwell'><summary>No me siento bien</summary><form data-race-unwell>"
            f"<p class='rc-q'>¿Qué tienes?</p><div class='rc-opts'>{_radios('motivo', REASON_FORM, 'cansancio', hint)}</div>{ache}"
            f"<label class='rc-field'><span class='rc-q'>¿Por cuántos días?</span><select name='dias'>{days}</select></label>"
            f"<p class='rc-q'>¿Cuánto bajo?</p><div class='rc-opts rc-opts-row'>{_radios('nivel', [(k, t, '') for k, t in UNWELL_LEVELS], 'suave')}</div>"
            f"<p class='rc-q'>¿Cómo vuelves después?</p><div class='rc-opts rc-opts-row'>{_radios('vuelta', UNWELL_RETURNS, 'normal')}</div>"
            "<button type='submit' class='cta'><span class='label'>Ajustar mi plan</span></button>"
            "<p class='fine'>Es una guía práctica, no un diagnóstico. Si te duele el pecho, te falta el aire o te sientes muy mal, consulta a un médico. "
            "Mientras dura, y en la vuelta, Pulsar no te propone otros cambios.</p></form></details>")


def unwell_box(v: View, in_app: bool) -> str:
    """Mientras dura el ajuste: hasta cuándo, qué incluye y el botón para volver antes."""
    info = v.plan.unwell
    if not ajustes.calming(v.plan, v.today):
        return ""
    end, calm = date.fromisoformat(info["hasta"]), date.fromisoformat(info["calma"])
    if v.today <= end:
        after = f" Después, {ajustes.RETURN_WORDS[info['vuelta']]}." if ajustes.RETURNS[info["vuelta"]] else ""
        text = f"Hasta el {fmt_short(end, v.today)}, {ajustes.LEVEL_WORDS[info['nivel']]}.{after}"
        button = ("<button type='button' class='pill' data-race-well><span class='label'>Ya estoy bien</span></button>" if in_app else "")
        head = f"Plan ajustado por {ajustes.REASON_WORDS[info['motivo']]}"
    else:
        text, button, head = f"Vuelves de a poco, todo suave, hasta el {fmt_short(calm, v.today)}. Después sigue tu plan.", "", "Estás volviendo"
    return f"<div class='rc-unwell-on'><div><b>{head}</b><p>{_esc(text)}</p></div>{button}</div>"


def pace_card(v: View, in_app: bool) -> str:
    """«Tus ritmos»: cómo te vienen saliendo las sesiones rápidas, con qué 10 km se calculan y lo que ya cambió."""
    plan, today = v.plan, v.today
    brought = plan.origin == "garmin"
    if v.over or brought and not plan.pace_log:  # un plan que trajiste usa sus propios ritmos, salvo que ya hayas cambiado alguno
        return ""
    st = ajustes.pace_status(v.seen, v.today)
    bars = ""
    if st.items:
        cols = []
        for f in st.items:
            ratio = f.check.ratio if f.check and f.check.ratio else 1.0
            height = min(max(50 + (ratio - 1) * 600, 8), 96)
            when = fmt_short(date.fromisoformat(f.run.date), today) if f.run else ""
            label = f"{f.session.name}, {when}: {fmt((ratio - 1) * 100, 0, signed=True)}% contra lo pedido"
            cols.append(f"<span class='rc-pb rc-is-{f.check.level if f.check else 'cumplida'}' role='img' aria-label='{_esc(label)}'>"
                        f"<i style='height:{height:.0f}%'></i><small>{_esc(when)}</small></span>")
        bars = (f"<div class='rc-pace-bars'><em aria-hidden='true'></em>{''.join(cols)}</div>"
                "<p class='rc-pace-key'>Cada barra es una sesión rápida: sobre la línea, más rápido que lo pedido; bajo la línea, más lento.</p>")
    ref = insights.clock(round(plan.ten_on(today)))
    buttons = ("<div class='rc-pace-btns'><button type='button' class='pill' data-race-pace='-20'><span class='label'>Más rápidos · −20 s</span></button>"
               "<button type='button' class='pill' data-race-pace='20'><span class='label'>Más lentos · +20 s</span></button></div>" if in_app and not v.over else "")
    log = ""
    if plan.pace_log:
        rows = "".join(f"<li><span>{fmt_short(date.fromisoformat(x['fecha']), today)}</span><b>{insights.clock(x['antes'])} → {insights.clock(x['despues'])}{' por km' if x.get('tipos') else ''}</b>"
                       f"<small>{_esc('Lo cambiaste tú' if x['quien'] == 'tú' else str(x['por'])[:1].upper() + str(x['por'])[1:])}</small></li>"
                       for x in reversed(plan.pace_log))
        undo = ("<button type='button' class='link' data-race-pace-undo><span class='label'>Deshacer el último cambio</span></button>" if in_app else "")
        log = f"<details class='rc-pace-log'><summary>Cambios de ritmo ({len(plan.pace_log)})</summary><ul>{rows}</ul>{undo}</details>"
    basis = "" if brought else f"<div class='rc-pace-ref'><p>Tus ritmos se calculan como si hoy corrieras 10 km en <b>{ref}</b>.</p>{buttons}</div>"
    return (f"<div class='rc-pace'><div class='rc-pace-head'><h4>{'Los ritmos de tu plan' if brought else 'Tus ritmos'}</h4><span class='rc-ps rc-ps-{st.key}'>{st.word}</span></div>"
            f"<p class='sub muted'>{_esc(st.text)}</p>{bars}{basis}{log}</div>")


def _tip(v: View) -> str:
    """Si tus salidas suaves se te van de fuertes, se dice una vez aquí."""
    easy = [f.check for f in v.seen if f.check and f.session.kind in ("suave", "rectas", "largo")][-4:]
    fast = sum(1 for c in easy if c.level == "fuerte")
    return (f"<p class='rc-said'>Ojo: {fast} de tus últimas {len(easy)} salidas suaves fueron más fuertes de lo pedido. Más lento llegas mejor a las rápidas, que son las que suben tu ritmo.</p>"
            if fast >= 3 else "")


def _verdict(v: View, a: Analysis) -> tuple[str, str]:
    """(los tres números de arriba, la frase sobre tu meta)."""
    plan, goal = v.plan, v.plan.goal
    fit = carrera.fitness(a)
    if fit is None:
        return "", ""
    if not goal.race:  # mantenerte o volver a correr: cuánto, cuántas veces y tu forma de hoy
        ahead = [f.session for f in v.seen if f.session.week == min(max(plan.week_of(v.today), 1), plan.weeks) and f.session.kind != "descanso"]
        facts = (f"<dl class='wk-facts rc-facts'><div><dt>Esta semana</dt><dd>{fmt(sum(s.km for s in ahead), 0)} km<small>{len(ahead)} {'salida' if len(ahead) == 1 else 'salidas'}</small></dd></div>"
                 f"<div><dt>Hoy harías</dt><dd>{insights.clock(round(fit.ten_s / 30) * 30)}<small>en 10 km</small></dd></div>"
                 f"<div><dt>Termina</dt><dd>{fmt_short(goal.date, v.today)}<small>{plan.weeks} semanas</small></dd></div></dl>")
        said = ("Partes con trote y caminata y subes de a poco: sin ritmos, solo constancia." if goal.mode == "volver"
                else "Los mismos kilómetros cada semana, con una más suave cada cuatro: para no perder lo que ganaste.")
        return facts, f"<p class='rc-said'>{said}</p>"
    o = carrera.outlook(fit, goal.km, max(carrera.weeks_to(goal.date, v.today), 0.2), len(goal.days))
    likely = carrera.nice(o.likely, goal.km)
    word = carrera.verdict(goal.target, o)
    target = insights.clock(goal.target) if goal.target else "Llegar bien"
    pace = f"<small>{insights.pace(goal.km * 1000 / goal.target)}</small>" if goal.target else "<small>sin tiempo</small>"
    facts = (f"<dl class='wk-facts rc-facts'><div><dt>Tu meta</dt><dd>{target}{pace}</dd></div>"
             f"<div><dt>Hoy harías</dt><dd>{insights.clock(round(o.now / 30) * 30)}<small>estimado</small></dd></div>"
             f"<div><dt>Lo razonable</dt><dd>{insights.clock(likely)}<small>si sigues el plan</small></dd></div></dl>")
    said = {
        "irreal": "Elegiste una meta muy exigente para el tiempo que queda. El plan usa sus ritmos, pero los kilómetros suben de a poco, para cuidarte.",
        "ambiciosa": "Tu meta es ambiciosa, pero posible: necesita constancia y buen sueño.",
    }.get(word, "")
    if o.short:
        said += f" Tu salida más larga llegaría a {fmt(o.longest, 0)} km, y conviene haber pasado de los {fmt(o.need, 0)}: cuenta con caminar algunos tramos."
    return facts, f"<p class='rc-said'>{said.strip()}</p>" if said else ""


NEAR_DAYS = 7  # desde cuándo «El día de la carrera» pasa a la ventana Semana
WINDOWS = {"plan": "Plan", "semana": "Semana", "km": "Por km", "avance": "Avance", "datos": "Datos", "ajustes": "Ajustes",  # las ventanas de Correr
           "cuerpo": "Cuerpo", "ciclo": "Ciclo"}  # y las de Recuperación


def windows(top: str, inside: Mapping[str, str], attrs: str = "", *, name: str = "correr", label: str = "Correr") -> str:
    """Una pestaña en ventanas: ``top`` se ve siempre y, debajo, una parte a la vez (graficos.js). Sin JavaScript se ven todas."""
    shown = {k: x for k, x in inside.items() if x}
    nav = "".join(f"<button type='button' data-rn-to='{k}' aria-pressed='false'>{WINDOWS[k]}</button>" for k in shown)
    return (f"<div class='run-group{' is-run' if label == 'Correr' else ''}' data-rn-group='{name}'{attrs}>{top}<div class='seg gy-nav rn-nav' role='group' aria-label='Partes de {label}' data-rn-nav hidden>{nav}</div>"
            + "".join(f"<div data-rn='{k}'>{x}</div>" for k, x in shown.items()) + "</div>")


def card(a: Analysis, v: View | None, *, in_app: bool, better: str = "", stats: str = "", cardio: str = "", running: str = "", form: str = "",
         kms: str = "", last: str = "") -> str:
    """La pestaña Correr (o Cardio): tu plan en ventanas. ``better``: si corres mejor; ``stats``: cuánto y qué tan fuerte entrenas; ``form``: tu
    forma de hoy, tus ritmos y tus salidas largas, que con un plan van en Avance (corredor.py).
    ``cardio``: tu semana de cardio, si no corres seguido (cardio.py); ``running``: tu semana corriendo, si corres sin plan (corredor.py). Sin nada
    de eso, la invitación a armarlo. ``kms``: cada kilómetro de tus salidas (kilometros.py) y ``last``: la última en un renglón (en Cardio no van)."""
    ache = trote.strip(a, v.plan if v and not v.over else None, shape, _day) if in_app else ""  # «Tengo una molestia», al correr
    if v is None and cardio:
        return windows("", {"semana": cardio + _invite(a, in_app), "avance": better, "datos": stats}, label="Cardio")
    if v is None and running:  # con una carrera marcada, eso va primero
        here = (_race_strip(a) + running + _bring_card(a) if in_app and _coming(a) and not traer.waiting(a)
                else _invite(a, in_app) + running if _coming(a) else running + _invite(a, in_app))
        return windows("", {"semana": f"<div class='cr-one'>{ache}{last}{here}</div>", "km": kms, "avance": better, "datos": stats})
    if v is None:
        return windows("", {"plan": last + _invite(a, in_app), "km": kms, "avance": better, "datos": stats})
    plan, goal = v.plan, v.plan.goal
    km = fmt(goal.km, 0 if goal.km % 1 == 0 else 1)
    if v.over:
        return windows("", {"plan": (ache if trote.current(a) else "") + last + _after(a, v, km, in_app), "km": kms, "avance": better, "datos": stats})
    left = (goal.date - v.today).days
    here = min(max(plan.week_of(v.today), 1), plan.weeks)
    facts, said = _verdict(v, a)
    waiting = [f for f in v.seen if not f.done and f.session.date >= v.today and f.session.steps and reloj.state(plan, f.session) != "listo"]
    sent = sum(1 for f in v.seen if not f.done and f.session.date >= v.today and reloj.state(plan, f.session) == "listo")
    send = (f"<button type='button' class='cta' data-race-send='todas'><span class='label'>{'Mandar las ' + str(len(waiting)) + ' que faltan' if sent else 'Mandar todas al reloj'}"
            "</span></button>" if waiting else "<p class='rc-sent'>Todas tus sesiones están en tu Garmin</p>")
    brought = plan.origin == "garmin"
    kept = ("Siguen en tu calendario de Garmin, cada una en su día. Si aceptas un cambio, ese día queda la versión nueva y la original no se borra: vuelve si quitas el plan."
            if brought else "Quedan en tu calendario de Garmin, cada una en su día, y llegan al reloj cuando lo sincronizas. Si una cambia, Pulsar actualiza la misma.")
    switch = (f"<div class='rc-auto'><div><b>Mandar solas al reloj</b><small>{'Las próximas 2 semanas quedan en tu Garmin y se ponen al día solas.' if plan.auto else 'Apagado: las mandas tú cuando quieras.'}</small></div>"
              f"<button type='button' class='rc-switch' role='switch' aria-checked='{str(plan.auto).lower()}' aria-label='Mandar solas al reloj' data-race-auto='{'0' if plan.auto else '1'}'>"
              f"<span class='label'>{'Encendido' if plan.auto else 'Apagado'}</span></button></div>")
    unwell = unwell_form(v, in_app)
    settings = (f"<section class='card race-card'><h3>Tu reloj</h3>{send}{switch}<p class='fine'>{kept}</p></section>"
                + (f"<section class='card race-card rn-unwell'><h3>¿Cómo te sientes?</h3>{unwell}</section>" if unwell else "")
                + f"<section class='card race-card'><h3>Tu plan</h3>{'<p class=fine>Son tus sesiones, traídas de tu Garmin.</p>' if brought else ''}<div class='rn-plan'>"
                f"<button type='button' class='pill' {'data-bring-open' if brought else 'data-race-open'}>Cambiar mi plan</button>"
                "<button type='button' class='pill rn-quit' data-race-remove><span class='label'>Quitar plan</span></button></div></section>" if in_app else "")
    nav = ("<span class='wk-nav rc-nav' data-rc-nav hidden><button type='button' class='pill' data-rc-step='-1' aria-label='Semana anterior'>‹</button>"
           "<button type='button' class='pill' data-rc-step='1' aria-label='Semana siguiente'>›</button></span>")
    weeks = "".join(_week(v, n, here, in_app) for n in range(1, plan.weeks + 1))
    change = change_box(v, in_app) if v.change is not None else ""
    counted = [f for f in v.seen if f.session.kind not in ("descanso", "carrera")]
    done = sum(1 for f in counted if f.done)
    share = (here - 1 + min((v.today - plan.start).days % 7, 6) / 7) / plan.weeks if v.today >= plan.start else 0.0
    progress = (f"<div class='rc-progress'><i role='progressbar' aria-label='Semana {here} de {plan.weeks}' aria-valuenow='{share * 100:.0f}' aria-valuemin='0' aria-valuemax='100'>"
                f"<b style='width:{share * 100:.1f}%'></b></i></div>")
    week = (f"{unwell_box(v, in_app)}{ache}{change}{_tip(v)}{last}<section class='card race-card rw'>{nav}{weeks}</section>"
            f"<section class='card race-card'><div class='cr-top'><h3>Tu plan, semana a semana</h3><p class='sub muted'>{done} de {len(counted)} hechas</p></div>{_columns(v)}</section>")
    # Avance: primero la meta, después tu forma; en qué se basa y lo técnico, guardado
    aim = f"{facts}{said}{_road(v, a)}"
    rest = [f"<section class='card race-card'>{x}</section>" for x in (pace_card(v, in_app), _opinions(v, a), _basis(v, a)) if x]
    close, day = left <= NEAR_DAYS, futuro.race_day(a, plan, v.seen)  # la última semana, lo de ese día va primero
    ahead = ((f"<section class='card race-card rw-aim'>{aim}</section>" if aim else "") + futuro.arrival_card(a, plan, v.seen) + ("" if close else day) + form + "".join(rest))
    top = (f"<section class='card race-card rc-cover'><div class='rc-hero'><div class='rc-head'><div><h3>{_esc(goal.name)}</h3><p class='sub muted'>{_when(goal, km)}</p></div>"
           f"<p class='rc-left'><b>{left}</b> {'día' if left == 1 else 'días'}</p></div>{progress}</div></section>")
    return windows(top, {"semana": (day if close else "") + week, "km": kms, "avance": ahead + better, "datos": stats, "ajustes": settings},
                   f" id='plan-carrera' data-race data-rc-here='{here}'")


def _when(goal: carrera.Goal, km: str) -> str:
    """La línea bajo el nombre: el día y la distancia de la carrera o, sin carrera, hasta cuándo va."""
    if goal.mode == "rapido":
        return f"Prueba el {fmt_long(goal.date)[:1].lower()}{fmt_long(goal.date)[1:]} · {km} km"
    if not goal.race:
        return f"Hasta el {fmt_long(goal.date)[:1].lower()}{fmt_long(goal.date)[1:]}"
    tune = f" · preparación de {fmt(goal.tune[1], 0 if goal.tune[1] % 1 == 0 else 1)} km el {fmt_short(goal.tune[0], goal.date)}" if goal.tune else ""
    return f"{fmt_long(goal.date)} · {km} km{tune}"


RECOVER_DAYS = ((5.0, 3), (10.0, 5), (carrera.HALF, 10), (carrera.MARATHON, 21))  # días solo suaves después de una carrera: regla práctica


def recovery(goal: carrera.Goal, today: date) -> str:
    """Después de la carrera: cuántos días ir solo suave antes de volver a lo rápido."""
    if not goal.race:
        return ""
    days = round(carrera.between(goal.km, RECOVER_DAYS))
    end = goal.date + timedelta(days=days)
    if today > end:
        return ""
    return (f"<div class='rc-recover'><b>Recupérate hasta el {fmt_short(end, today)}</b><p>Los {days} días después de una carrera de {fmt(goal.km, 0 if goal.km % 1 == 0 else 1)} km: "
            "descansa los primeros y después solo trotes suaves y cortos, nada rápido. Si algo duele al trotar, espera un poco más. Después arma tu próximo plan.</p></div>")


def _opinions(v: View, a: Analysis) -> str:
    """Un plan que hizo otra persona, mirado como uno propio: lo que está bien y lo que conviene cuidar."""
    found = traer.review(v.plan, a) if v.plan.origin == "garmin" else []
    if not found:
        return ""
    items = "".join(f"<li class='{'ok' if x.good else 'ojo'}'>{_esc(x.text)}</li>" for x in found)
    return f"<div class='rc-opinions'><h4>Cómo veo este plan</h4><ul>{items}</ul></div>"


def _after(a: Analysis, v: View, km: str, in_app: bool) -> str:
    goal, found = v.plan.goal, ajustes.result(v.plan, a)
    if found is None:
        text = "<p>Tu plan terminó. Si corriste con el reloj, actualiza Pulsar para ver tu tiempo.</p>"
    else:
        gap = f" Tu meta era {insights.clock(goal.target)}." if goal.target else ""
        good = "¡Lo lograste! " if goal.target and found.seconds <= goal.target else ""
        text = f"<p class='rc-result'><b>{insights.clock(found.seconds)}</b></p><p>{good}Corriste {fmt(found.km)} km.{gap}</p>"
    if not goal.race:
        text = "<p>Terminaste tu bloque. Si quieres seguir, arma otro: parte desde lo que corres hoy.</p>"
    text += recovery(goal, v.today)
    done = sum(1 for f in v.seen if f.done)
    again = ("<div class='rc-foot'><button type='button' class='cta' data-race-open>Armar otro plan</button></div>" if in_app else "")
    return (f"<section class='card race-card' id='plan-carrera' data-race><div class='rc-head'><div><h3>{_esc(goal.name)}</h3><p class='sub muted'>"
            f"{fmt_long(goal.date)} · {km} km</p></div></div>{text}<p class='sub muted'>Hiciste {done} de las {len(v.seen)} sesiones del plan.</p>{again}</section>")


def _coming(a: Analysis) -> list[tuple[str, str]]:
    """(día, nombre) de tus carreras que vienen, de la más cercana en adelante."""
    return sorted((day, name) for day, name, _ in a.races if day > a.today.date.isoformat())


def _drop(a: Analysis, day: str) -> str:
    """Para quitar una carrera que ya no vas a correr, donde se ve la cuenta de días. Las de Garmin se quitan allá."""
    if not any(when == day and source != "garmin" for when, _, source in a.races):
        return ""
    return f"<button type='button' class='link rc-drop' data-race-drop='{_esc(day)}'><span class='label'>No la voy a correr</span></button>"


def _race_strip(a: Analysis) -> str:
    """Tu próxima carrera en una franja, con el botón para armar el plan: arriba de tu semana (corredor.py)."""
    day, name = _coming(a)[0]
    when = date.fromisoformat(day)
    left = (when - a.today.date).days
    return (f"<section class='card cr-race' id='plan-carrera'><div><small>{fmt_long(when)}</small><h3>{_esc(name)}</h3><p>{corredor.race_line(a, name) or 'Aún no tienes plan.'}</p>{_drop(a, day)}</div>"
            f"<div><p><b>{left}</b> {'día' if left == 1 else 'días'}</p><button type='button' class='cta' data-race-open data-race-date='{_esc(day)}' data-race-name='{_esc(name)}'>Armar plan</button></div></section>")


def _invite(a: Analysis, in_app: bool) -> str:
    if not in_app:
        return ""
    coming = _coming(a)
    if coming:
        day, name = coming[0]
        when = date.fromisoformat(day)
        left = (when - a.today.date).days
        title, text = name, corredor.race_line(a, name) or "Aún no tienes plan."
        start = f" data-race-date='{_esc(day)}' data-race-name='{_esc(name)}'"
        drop = _drop(a, day)
        lead, count = f"<p class='rc-eyebrow'>{fmt_long(when)}</p>", f"<p class='rc-left'><b>{left}</b> {'día' if left == 1 else 'días'}</p>"
    else:
        title, text, start = "¿Tienes una carrera?", "Te armo un plan a tu medida: según lo que corres hoy, los días que puedes y el tiempo que buscas.", ""
        lead = count = drop = ""
    found = _bring_card(a)
    ready = found.startswith("<section")  # ya hay un plan empezado: eso va primero
    anchor = "" if ready else " id='plan-carrera'"
    own = (f"<section class='card race-card rc-invite'{anchor}><div class='rc-head'><div>{lead}<h3>{_esc(title)}</h3></div>{count}</div><p class='sub muted'>{text}</p>"
            f"<button type='button' class='cta' data-race-open{start}>Armar mi plan</button>{drop}</section>")
    return found + own if ready else own + found


def _bring_card(a: Analysis) -> str:
    """Lo que ya tienes en tu calendario de Garmin: si hay un plan empezado, se ofrece; si no, se puede buscar."""
    ahead = traer.waiting(a)
    if not ahead:
        return ("<p class='rc-search'>¿Ya tienes un plan en tu Garmin? <button type='button' class='link' data-bring-search><span class='label'>Buscarlo</span>"
                "</button></p>")
    last = date.fromisoformat(ahead[-1]["fecha"])
    return (f"<section class='card race-card rc-invite' id='plan-carrera'><div><h3>Ya tienes un plan en tu Garmin</h3><p class='sub muted'>Hay {len(ahead)} entrenamientos en tu calendario, "
            f"hasta el {fmt_short(last, a.today.date)}. Elige cuáles son de tu carrera y sigo desde donde vas: miro cómo te salen y te propongo cambios cuando haga falta.</p></div>"
            "<button type='button' class='cta' data-bring-open>Usar esos entrenamientos</button></section>")


# ------------------------------------------------------------------ el formulario

DISTANCES = ((5.0, "5 km"), (10.0, "10 km"), (carrera.HALF, "Media"), (carrera.MARATHON, "Maratón"))


def bring_dialog(a: Analysis, v: View | None) -> str:
    """La lista de entrenamientos de tu Garmin, por semana, para elegir los de tu carrera (carrera.js la dibuja)."""
    rows, mine = traer.offers(a), v is not None and v.plan.origin == "garmin"
    if not mine and not any(r["fecha"] >= a.today.date.isoformat() for r in rows):
        return ""
    keys = ("clave", "fecha", "nombre", "km", "s", "grupo", "hecho", "carrera")
    chosen = [f"{s.garmin['id']}@{s.garmin['fecha']}" for s in v.plan.sessions if s.garmin and s.garmin.get("ajeno")] if mine else []
    chosen += [f"{n}@{d}" for n, d in v.plan.parked] if mine else []
    said = json.dumps({"lista": [{k: r[k] for k in keys} for r in rows], "hoy": a.today.date.isoformat(), "elegidos": chosen}, ensure_ascii=False, separators=(",", ":"))
    return f"""<dialog class="dlg wide race-dialog bring-dialog" data-bring-dialog data-bring='{_esc(said)}' aria-labelledby="bring-title">
<p class="rc-step-n">Paso 1 de 3</p><h2 id="bring-title" tabindex="-1" autofocus>¿Cuáles son de tu carrera?</h2>
<p class="muted">Marca semanas completas o ábrelas para elegir uno por uno.</p>
<div class="rc-chips br-groups" data-bring-groups></div><div class="br-list" data-bring-list></div>
<p class="form-error" role="alert" data-bring-error hidden></p>
<div class="form-actions br-actions"><span data-bring-count aria-live="polite"></span><button type="button" data-bring-close>Cerrar</button>
<button type="button" class="primary" data-bring-next>Siguiente</button></div>
<p class="fine">No se borra ni se cambia nada en tu Garmin. <button type="button" class="link" data-bring-search><span class="label">Buscar de nuevo</span></button></p></dialog>"""


def dialog(a: Analysis, v: View | None) -> str:
    """Pide la carrera en tres pasos. Los números para opinar de tu meta van en ``data-race-form`` (carrera.js)."""
    data = carrera.form_data(a)
    goal = v.plan.goal.to_dict() if v and not v.over else None
    said = json.dumps({"datos": data, "meta": goal, "semanas": carrera.MODE_WEEKS}, ensure_ascii=False, separators=(",", ":"))
    chips = "".join(f"<button type='button' data-km='{km}' aria-pressed='false'>{label}</button>" for km, label in DISTANCES)
    days = "".join(f"<button type='button' data-day='{i}' aria-pressed='false' aria-label='{WEEKDAYS[i]}'>{d}</button>" for i, d in enumerate(DAYS))
    tomorrow = (a.today.date + timedelta(days=1)).isoformat()
    week_on = (a.today.date + timedelta(days=carrera.TUNE_BEFORE)).isoformat()
    modes = "".join(f"<button type='button' data-mode='{key}' aria-pressed='{str(key == 'carrera').lower()}'>{label}</button>" for key, label in carrera.MODES.items())
    marked = [(d, name) for d, name, _ in sorted(a.races) if d >= tomorrow][:3]
    known = ("<fieldset><legend>Ya tienes marcada</legend><div class='rc-chips rc-known'>" + "".join(
        f"<button type='button' data-known='{_esc(d)}' data-known-name='{_esc(name)}' aria-pressed='false'>{_esc(name)}<small>{fmt_short(date.fromisoformat(d), a.today.date)}</small></button>"
        for d, name in marked) + "</div></fieldset>") if marked else ""
    return f"""<dialog class="dlg wide race-dialog" data-race-dialog aria-labelledby="race-title"><form data-race-form='{_esc(said)}' novalidate>
<p class="rc-step-n" data-race-n>Paso 1 de 3</p>
<div data-race-step="1"><h2 id="race-title" tabindex="-1" autofocus>Tu plan</h2>
<fieldset data-race-modes><legend>¿Qué quieres?</legend><div class="rc-chips">{modes}</div></fieldset>
<div data-race-only>{known}<label>¿Qué día es la carrera?<span class="date-pick is-empty"><input type="date" name="fecha" min="{tomorrow}" required></span></label>
<p class="rc-when" data-race-when aria-live="polite"></p></div>
<fieldset data-race-weeks hidden><legend>¿Cuántas semanas?</legend><div class="rc-chips" data-race-weeks-list></div></fieldset>
<fieldset><legend>¿Qué distancia?</legend><div class="rc-chips" data-race-km>{chips}<button type="button" data-km="" aria-pressed="false">Otra</button></div>
<label class="rc-other" data-race-other hidden>Kilómetros<input name="km" inputmode="decimal" placeholder="Por ejemplo, 15" autocomplete="off"></label></fieldset>
<label data-race-only>¿Cómo se llama? (opcional)<input name="nombre" maxlength="80" autocomplete="off" placeholder="Por ejemplo, Media de otoño"></label>
<details class="rc-tune" data-race-only><summary>Agregar una carrera de preparación (opcional)</summary>
<p class="muted">Una más corta antes de la tuya: desde una semana desde hoy y hasta dos antes de tu carrera. Los días de alrededor quedan suaves.</p>
<label>¿Qué día?<span class="date-pick is-empty"><input type="date" name="prep_fecha" min="{week_on}"></span></label>
<label>¿Cuántos km?<input name="prep_km" inputmode="decimal" placeholder="Por ejemplo, 10" autocomplete="off"></label></details></div>
<div data-race-step="2" hidden><h2>Tus días</h2><p class="muted">Marca los días en que puedes correr. Con 3 o 4 alcanza para la mayoría: los demás son de descanso o de gimnasio.</p>
<div class="rc-chips rc-days" data-race-days>{days}</div>
<fieldset><legend>¿En cuál prefieres la salida larga?</legend><div class="rc-chips" data-race-long></div></fieldset></div>
<div data-race-step="3" hidden><h2>Tu meta</h2><p class="rc-now" data-race-now></p>
<fieldset><legend>¿En cuánto tiempo la quieres correr?</legend><div class="rc-time"><label><input name="h" inputmode="numeric" maxlength="2" placeholder="0" autocomplete="off"><span>h</span></label>
<label><input name="m" inputmode="numeric" maxlength="2" placeholder="00" autocomplete="off"><span>min</span></label><label><input name="s" inputmode="numeric" maxlength="2" placeholder="00" autocomplete="off"><span>s</span></label></div></fieldset>
<div class="rc-verdict" data-race-verdict aria-live="polite"></div></div>
<p class="form-error" role="alert" data-race-error hidden></p>
<div class="rc-go" data-race-go></div>
<div class="form-actions"><button type="button" data-race-back hidden>Atrás</button><button type="button" data-race-close>Cerrar</button><button type="button" class="primary" data-race-next>Siguiente</button></div>
</form></dialog>"""
