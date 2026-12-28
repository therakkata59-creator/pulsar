# Escrito por Matías Hernán
"""Cuando una sesión de tu plan no salió: qué pasó, por qué pudo ser y qué hacer ahora, como lo diría quien te entrena.

``ejecucion.py`` mide la sesión y dice qué falló; aquí se junta con lo que se sabe de esos días (qué temperatura hacía, cómo dormiste, si venías de un resfrío, la
carga que traías, si el ritmo pedido va más rápido que lo que hoy calcula Pulsar para ti) y con lo que viene en tu plan. Son posibles causas, no un
diagnóstico, y los consejos son reglas simples de entrenamiento:

* No se repite ni se compensa: se sigue con el plan.
* Si pedía más de lo que hoy se calcula para ti, se ofrece bajar un poco ese ritmo (ajustes.easing). Tú decides.
* Si no llegaste por un calor poco habitual (clima.py), el ritmo pedido estaba bien: no se baja, y con un día así se parte más lento.
* Si partiste más rápido de lo pedido, el ritmo estaba bien: se cuida la partida.

Si la sesión salió, no hay nada que decir y ``look`` devuelve None.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean

from . import ajustes, carrera, clima, ejecucion, insights, resfrio
from .ajustes import Followed, Proposal
from .analysis import Analysis
from .carrera import Plan, Session
from .ejecucion import Check
from .formats import WEEKDAYS, fmt, fmt_short, join_words

MOST_WHY, MOST_DO = 3, 4
SICK_DAYS, GAP_DAYS = 14, 12  # hasta cuándo se nombra un resfrío, y desde cuándo cuenta no haber hecho nada rápido
SEVERAL = ("series", "cambios", "umbral", "ritmo")
TITLES = {"final": "Te faltaron piernas al final", "apuro": "Fuiste muy rápido y no alcanzó", "lento": "No llegaste al ritmo pedido",
          "ninguna": "Faltó la parte rápida"}
AFTER = {"resfrio": "del resfrío", "enfermo": "de estar con malestar fuerte", "cansancio": "de tus días de cansancio", "molestia": "de tu molestia"}
COUNT = ("", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez")


@dataclass(frozen=True)
class Point:
    icon: str  # calor | sueno | resfrio | ritmo | carga | cuerpo | pausa | duda | no | sigue | meta | ajuste
    text: str


@dataclass(frozen=True)
class Lesson:
    title: str
    said: str  # qué pasó, en una línea
    why: tuple[Point, ...]
    do: tuple[Point, ...]  # qué hacer ahora; si ya corriste otra vez, solo lo que sirve para la próxima
    tip: str  # la próxima vez, en una frase
    change: str = ""  # la propuesta (ajustes.Proposal.id) que se acepta con un botón
    button: str = ""
    note: str = ""  # qué cambia si lo aceptas
    undo: bool = False  # ya lo aceptaste y fue lo último que cambió: se puede deshacer


# ------------------------------------------------------------------ palabras


def pace(v: float) -> str:
    return insights.pace(v).removesuffix(" min/km")


def between(asked: Sequence[float]) -> str:
    """«5:30–5:40»: primero lo más rápido."""
    return f"{pace(asked[1])}–{pace(asked[0])}"


def noun(kind: str, count: int = 1) -> str:
    return ("serie" if kind == "series" else "tramo") + ("" if count == 1 else "s")


def _many(n: int, she: bool) -> str:
    return ("una" if she else "uno") if n == 1 else COUNT[n] if n < len(COUNT) else str(n)


def count(kind: str, check: Check) -> str:
    """«Dos series a ritmo, una muy cerca, una más lenta y una sin hacer»."""
    she, states = kind == "series", [r.state for r in check.reps]
    end = "a" if she else "o"
    words = (("ritmo", "a ritmo", "a ritmo"), ("rapida", f"más rápid{end} de lo pedido", f"más rápid{end}s de lo pedido"), ("cerca", "muy cerca", "muy cerca"),
             ("lenta", f"más lent{end}", f"más lent{end}s"), ("falta", "sin hacer", "sin hacer"))
    said = []
    for state, one, many in words:
        if n := states.count(state):
            first = ("una" if she else "un") if n == 1 else _many(n, she)
            said.append(f"{first} {noun(kind, n)} {one if n == 1 else many}" if not said else f"{_many(n, she)} {one if n == 1 else many}")
    text = join_words(said)
    return text[:1].upper() + text[1:]


def when(day: date, today: date) -> str:
    ago = (day - today).days
    name = WEEKDAYS[day.weekday()].capitalize()
    return "Hoy" if ago == 0 else "Mañana" if ago == 1 else name if 1 < ago <= 3 else f"{name} {day.day}"


def told(s: Session) -> str:
    """Lo que pide una sesión, en corto: «11 km suaves», «15 min a 6:00–6:10», «3 de 2 km a 6:00–6:10»."""
    fast = [q for p in s.steps for q in (p["pasos"] * p["x"] if "x" in p else [p]) if "v" in q]
    if not fast and s.kind in ("suave", "largo"):
        return f"{fmt(s.km, 0 if s.km % 1 == 0 else 1)} km suaves"
    if not fast or s.kind == "largo" or any((q.get("m"), q.get("s"), q["v"]) != (fast[0].get("m"), fast[0].get("s"), fast[0]["v"]) for q in fast):
        return s.name.replace("Rodaje", "Trote")
    q = fast[0]
    size = (f"{fmt(q['m'] / 1000, 0 if q['m'] % 1000 == 0 else 1)} km" if q["m"] >= 1000 else f"{q['m']} m") if q.get("m") else f"{fmt(q['s'] / 60, 0 if q['s'] % 60 == 0 else 1)} min"
    return f"{f'{len(fast)} de ' if len(fast) > 1 else ''}{size} a {between(q['v'])}"


def _span(hours: float) -> str:
    """Horas y minutos, de 10 en 10: «3 h 40»."""
    whole, rest = divmod(round(hours * 6) * 10, 60)
    return f"{whole} h {rest:02d}" if whole and rest else f"{whole} h" if whole else f"{rest} min"


# ------------------------------------------------------------------ por qué pudo pasar


def _sick(a: Analysis, plan: Plan, day: date, seen: Sequence[Followed]) -> Point | None:
    """Si venías de unos días sin sentirte bien, y si era tu primera sesión rápida desde entonces."""
    found: list[tuple[date, str]] = []  # (el último día, de qué)
    if plan.unwell and plan.unwell.get("desde", "9") <= day.isoformat():
        found.append((min(date.fromisoformat(plan.unwell["hasta"]), day), AFTER.get(plan.unwell.get("motivo", ""), "")))
    for cold in resfrio.every(a.ache):
        if cold.start <= day:
            found.append((min(cold.end or max([cold.start, *(d for d, _ in cold.log)]), day), AFTER["resfrio"]))
    found += [(f.session.date, AFTER["resfrio"]) for f in seen if f.session.date <= day and f.session.note.startswith("Por un resfrío")]
    last, what = max(found, default=(date.min, ""))
    if not what or (day - last).days > SICK_DAYS:
        return None
    since = [f for f in seen if f.run and f.check and f.check.reps and last < date.fromisoformat(f.run.date) < day]
    return Point("resfrio", f"Hace poco que saliste {what}" if since else f"Era tu primera sesión rápida después {what}")


def _hot(f: Followed) -> Point | None:
    """El calor que hacía, y cuánto cuesta en un tramo rápido."""
    assert f.run is not None and f.check is not None
    w, c = f.run.weather, f.check
    if w is None or not w.warm or c.story == "ninguna":
        return None
    if c.asked:
        speed = mean(c.paces or c.asked)  # la misma cuenta que en calor.air: las dos se leen juntas
        return Point("calor", f"Hacía {w.said}: a ritmo rápido, eso cuesta unos {clima.seconds(speed, clima.effort_loss(w))} s por km")
    return Point("calor", f"Hacía {w.said}: con calor el pulso sube más al mismo ritmo") if c.level == "fuerte" else None  # en una suave, tu nivel ya lo descuenta


def _why(a: Analysis, plan: Plan, f: Followed, seen: Sequence[Followed], own: ajustes.Demand | None) -> tuple[Point, ...]:
    assert f.run is not None and f.check is not None
    day, c = date.fromisoformat(f.run.date), f.check
    out: list[Point] = []
    if c.story == "apuro" and len(c.reps) > 1:
        i, r = next((i, r) for i, r in enumerate(c.reps, 1) if r.state == "rapida")
        gap = round(1000 / r.asked[1] - 1000 / (r.speed or 1))
        out.append(Point("ritmo", f"La {i}ª serie fue {gap} s por km más rápida de lo pedido" if f.session.kind == "series" else
                         f"El tramo {i} fue {gap} s por km más rápido de lo pedido"))
    heat, w = _hot(f), f.run.weather
    if heat is not None and c.excused:  # con ese calor de menos sí llegabas: es lo primero
        out.append(heat)
    known = [d for d in a.days if d.date <= day]
    rec = insights.recovery(replace(a, days=known)) if a.wellness and known else None
    night = a.wellness.get(day.isoformat())
    flags = list(rec.flags) if rec is not None and rec.day == day else []
    if rec is not None and rec.day == day and rec.bad_night and night is not None:
        if rec.bad_night == "poco" and night.sleep_h:
            hours, minutes = divmod(round(night.sleep_h * 60), 60)
            less = (night.sleep_need_h or 0) - night.sleep_h
            out.append(Point("sueno", f"Dormiste {hours} h {minutes:02d}" + (f", unas {_span(less)} menos de lo que necesitabas" if less >= 1 else "")))
        else:
            out.append(Point("sueno", f"Dormiste mal: {fmt(night.sleep_score, 0)} puntos de 100"))
    if (sick := _sick(a, plan, day, seen)) is not None:
        out.append(sick)
    if own is not None and own.high and not c.excused and c.story in ("final", "lento", "faltaron"):
        out.append(Point("ritmo", f"El ritmo pedido es exigente: hoy calculo {pace(own.mine)} por km para {'tus series' if f.session.kind == 'series' else 'un tramo así'}"))
    if heat is not None and not c.excused:
        out.append(heat)
    before = next((d for d in a.days if d.date == day - timedelta(days=1)), None)
    if before is not None and before.fatigue in ("cargado", "sobrecarga"):
        out.append(Point("carga", "Venías con carga acumulada"))
    for flag in flags:
        if not flag.startswith("dormiste"):
            out.append(Point("cuerpo", f"{flag[:1].upper()}{flag[1:]}".replace("está", "estaba", 1)))
    if sick is None and c.reps:
        fast = [date.fromisoformat(x.run.date) for x in seen if x.run and x is not f and x.check and x.check.paces and x.run.date < f.run.date]
        if fast and (gap := (day - max(fast)).days) >= GAP_DAYS:
            out.append(Point("pausa", f"Hacía {gap} días que no hacías una sesión rápida"))
    if not out:
        rested = rec is not None and rec.day == day and rec.level == "bien"
        known = [*(["dormiste bien", "venías sin carga de más"] if rested else []), *([f"hacía {w.said}, así que no fue el calor"] if w is not None and not w.warm else [])]
        maybe = [*(["el calor"] if w is None else []), "el viento", *([] if rested else ["los cerros"])]
        out.append(Point("duda", f"En tus datos no se ve la causa: {join_words(known) + '. Puede' if known else 'puede'} ser {', '.join(maybe)} o un mal día"))
    return tuple(out[:MOST_WHY])


# ------------------------------------------------------------------ qué hacer


def _known(seen: Sequence[Followed], s: Session, today: date) -> str:
    """Si ya corriste a ese ritmo en un tramo de al menos la mitad de largo: da confianza y es verdad."""
    parts = ejecucion.fast_parts(s.steps)
    if not parts:
        return ""
    size, low = max(p[0] for p in parts), max(p[1] for p in parts)
    days = [f.run.date for f in seen if f.run and f.check for r in f.check.reps if r.speed and r.speed >= low * ejecucion.ON_PACE and r.seconds >= size / 2]
    return f"Ese ritmo ya lo hiciste el {fmt_short(date.fromisoformat(max(days)), today)}" if days else ""


def _touched(plan: Plan, change: Proposal) -> list[Session]:
    """Las sesiones que cambiarían."""
    old = {s.id: s.steps for s in plan.sessions}
    return [s for s in change.plan.sessions if old.get(s.id) != s.steps]


def _eased(plan: Plan, f: Followed, own: ajustes.Demand | None, change: Proposal | None) -> tuple[float, float] | None:
    """El rango de esa sesión, ya más suave: el mismo que deja el botón, si hay uno. None si no hace falta bajarlo."""
    if change is not None and f.check and f.check.reps:
        old = {s.id: ejecucion.fast_parts(s.steps) for s in plan.sessions if s.kind == f.session.kind}
        for s in change.plan.sessions:
            if (new := ejecucion.fast_parts(s.steps)) and old.get(s.id) and new[0][1] < old[s.id][0][1]:
                low, high = (ajustes.snap(v * new[0][1] / old[s.id][0][1]) for v in f.check.reps[0].asked)
                return low, high
    return own.eased if own is not None and own.high else None


def _lowered(plan: Plan, f: Followed) -> bool:
    """¿Ya bajaste el ritmo de esas sesiones después de esta salida?"""
    assert f.run is not None
    return any(str(x.get("fecha") or "") >= f.run.date and x.get("quien") == "pulsar" and x["despues"] > x["antes"] and f.session.kind in x.get("tipos", (f.session.kind,))
               for x in plan.pace_log)


def _tip(a: Analysis, plan: Plan, f: Followed, seen: Sequence[Followed], eased: tuple[float, float] | None) -> str:
    """La próxima vez que toque algo así."""
    c, s = f.check, f.session
    assert c is not None and f.run is not None
    if not c.reps:
        if c.level == "fuerte":
            return f"En la próxima suave, quédate bajo {carrera.easy_hr(a)[1]} pulsaciones: si se te pasa, camina un minuto"
        if c.level == "costo":
            return "En la próxima suave, guíate por el pulso y no por el ritmo. Si te cuesta varias veces seguidas, te falta descanso"
        return "No sumes a la próxima los kilómetros que faltaron"
    low, high = c.asked or (0.0, 0.0)
    ones = noun(s.kind, 2)
    after = [x.session for x in seen if not x.done and x.session.date > date.fromisoformat(f.run.date) and x.session.kind == s.kind]
    if _lowered(plan, f) and after and (new := ejecucion.fast_parts(after[0].steps)):
        return f"Tus próxim{'a' if s.kind == 'series' else 'o'}s {ones} ya van más lent{'a' if s.kind == 'series' else 'o'}s: a {between(new[0][1:])}"
    if c.story == "ninguna":
        return f"Cuando toque {s.name}, haz {'cada' if len(c.reps) > 1 else 'el'} {noun(s.kind)} a {between((low, high))}" + (" y trota muy suave entre medio" if len(c.reps) > 1 else "")
    if c.story == "apuro":
        return f"La próxima vez no pases de {pace(high)}: {'la primera serie' if s.kind == 'series' else 'el principio'} tiene que sentirse fácil"
    if c.excused and f.run.weather is not None:
        loss = clima.effort_loss(f.run.weather)
        return f"Con un calor así, parte a {between(tuple(ajustes.snap(v * (1 - loss)) for v in (low, high)))} o sal a la hora más fresca"
    if eased is not None:
        return f"En tus próxim{'a' if s.kind == 'series' else 'o'}s {ones}{f' de {_size(s)}' if _size(s) else ''}, parte a {between(eased)}"
    if c.story == "faltaron":
        return f"La próxima vez parte a {pace(low)}, lo más lento de lo pedido, para completar{'las todas' if s.kind == 'series' else 'los todos'}"
    return f"La próxima vez parte a {pace(low)}, lo más lento de lo pedido, y guarda para el final"


def _size(s: Session) -> str:
    """«1 km» o «15 min»: lo que dura cada tramo. "" si son distintos."""
    found = re.match(r"(?:\d+ de )?([\d,]+ (?:km|m|min)) a ", told(s))
    return found[1] if found else ""


def look(a: Analysis, f: Followed, *, newest: bool, plan: Plan | None = None, seen: Sequence[Followed] | None = None, extra: str = "",
         change: Proposal | None = None) -> Lesson | None:
    """Qué pasó con esa sesión, por qué pudo ser y qué hacer; None si salió. ``extra``: algo que cuidar que ya dijo la reseña (entreno.py) y va primero."""
    c = f.check
    if c is None or f.run is None or not (c.missing or c.level in ("costo", "corta", "fuerte")):
        return None
    plan = plan or carrera.load(a)
    if plan is None:
        return None
    seen = ajustes.follow(plan, a) if seen is None else seen
    today, kind = a.today.date, f.session.kind
    own = ajustes.demand(a, f) if c.level in ("costo", "corta") else None  # si las que hiciste salieron a ritmo, el ritmo no era el problema
    title = {"costo": "Te costó más que lo habitual", "corta": "La sesión quedó corta", "fuerte": "Más fuerte de lo que pedía tu plan"}[c.level] if not c.reps or c.level == "fuerte" else ""
    if not title:
        one = f"faltó {'una' if kind == 'series' else 'un'} {noun(kind)}" if c.missing == 1 else f"faltaron {c.missing} {noun(kind, c.missing)}"
        title = (f"Casi completa: {one}" if c.level == "cumplida" else f"Quedó a medias: {one}") if c.story == "faltaron" else TITLES[c.story]
        if c.story == "lento" and c.level == "costo":
            title = "Te costó llegar al ritmo pedido"
    said = count(kind, c) if len(c.reps) > 1 and c.story != "ninguna" else c.text if c.reps else c.text.split(". ")[0].rstrip(".")
    mine = change if newest and c.reps and change is not None and change.kind == "ritmos" and change.slower else None  # en un trote suave no viene al caso
    eased = _eased(plan, f, own, mine)
    tip = _tip(a, plan, f, seen, eased)
    why = _why(a, plan, f, seen, own)
    do = [Point("meta", extra)] if extra else []
    if newest and not plan.goal.date < today:
        ahead = [x.session for x in seen if not x.done and x.session.kind != "descanso" and x.session.date >= today and x.session.date > date.fromisoformat(f.run.date)]
        if c.level == "corta" or c.missing:
            do.append(Point("no", "No la repitas ni la compenses"))
        if ahead:
            s = ahead[0]
            do.append(Point("sigue", f"{when(s.date, today)}: {told(s)}" + (", sin apurarte" if s.kind == "largo" and not ejecucion.fast_parts(s.steps) else "")))
        other = change is not None and change.kind not in ("ritmos", "cuerpo")  # hay otro cambio esperando respuesta: lo que viene puede no ser esto
        if other:
            do.append(Point("ajuste", "Más abajo te propongo un cambio para los próximos días"))
        hard = None if other else next((s for s in ahead[1:] if ejecucion.fast_parts(s.steps) and s.kind in SEVERAL), None)
        if hard is not None and c.reps:
            known = _known(seen, hard, today)
            do.append(Point("meta", f"{when(hard.date, today)}: {told(hard)}" + (f". {known}" if known else "")))
        if ajustes.calming(plan, today):
            do.append(Point("ajuste", "Por ahora, solo suave: los ritmos los vemos cuando termines de volver"))
    if len(do) >= MOST_DO:
        del do[MOST_DO - 1:]
    do.append(Point("ajuste" if eased is not None and c.reps and c.story not in ("apuro", "ninguna") else "meta", tip))
    if newest and len(do) < MOST_DO and any(p.icon == "sueno" for p in why) and c.reps:
        do.append(Point("sueno", "Con una noche así, pasa la sesión rápida a otro día"))
    return Lesson(title, said, why, tuple(do), tip + ".", mine.id if mine else "", mine.button if mine else "",
                  f"{mine.note}{' También se cambia en tu reloj.' if any(s.garmin for s in _touched(plan, mine)) else ''}" if mine else "",
                  newest and mine is None and bool(c.reps) and _lowered(replace(plan, pace_log=plan.pace_log[-1:]), f))


def troubles(a: Analysis, plan: Plan, seen: Sequence[Followed]) -> dict[str, Lesson]:
    """Las sesiones de tu plan que no salieron, por su id."""
    out = {f.session.id: look(a, f, newest=False, plan=plan, seen=seen) for f in seen if f.check is not None}
    return {k: x for k, x in out.items() if x is not None}
