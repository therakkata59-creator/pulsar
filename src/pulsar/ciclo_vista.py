# Escrito por Matías Hernán
"""La ventana «Ciclo» de Recuperación: en qué día vas, lo que viene y qué hacer con eso.

Los cálculos están en ``ciclo.py``; aquí solo se arma lo que se ve. Los botones los atiende graficos.js y el aviso del día antes, nube.js.
Nada cambia tu entrenamiento por la fase: una sesión solo se cambia si tú lo pides (``ajustes.gentle``).
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import NormalDist

from . import ajustes, carrera, ciclo
from .analysis import Analysis
from .carrera_vista import View, plain_name
from .formats import LONG_MONTHS, MONTHS, WEEKDAYS, fmt, fmt_long

ICONS = {
    "colico": "<path d='M7 3c-1 5-3 6-3 10a8 8 0 0 0 16 0c0-4-2-5-3-10'/><path d='M13 9l-3 4h4l-3 4'/>",
    "cansancio": "<rect x='3' y='8' width='16' height='9' rx='2.5'/><path d='M21.5 11v3M6.5 11v3'/>",
    "cabeza": "<circle cx='12' cy='13' r='7.5'/><path d='M9 15.5c2-1.4 4-1.4 6 0M9.3 11.4h.01M14.7 11.4h.01M12 2v1.6M4.5 4.5l1 1.2M19.5 4.5l-1 1.2'/>",
    "hinchazon": "<path d='M9 3.5c-6 5-6 12 0 17M15 3.5c6 5 6 12 0 17M12 9.5v5M9.5 12h5'/>",
    "animo": "<circle cx='12' cy='12' r='9'/><path d='M8.5 16c2-1.8 5-1.8 7 0M9 10h.01M15 10h.01'/>",
    "sueno": "<path d='M19.5 14.5A8 8 0 1 1 9.5 4.5a6.5 6.5 0 0 0 10 10z'/>",
    "correr": "<circle cx='14.5' cy='4.5' r='1.8'/><path d='M7 10l4-2.5 3.5 2 1 3.5 3.5 1M11.5 8.5L10 13l3.5 3-1 5M10 13l-2 3.5-4 .5'/>",
    "bandera": "<path d='M6 21V4M6 4h11l-2 4 2 4H6'/>",
    "gota": "<path d='M12 3c3.5 4.5 6 7.5 6 11a6 6 0 0 1-12 0c0-3.5 2.5-6.5 6-11z'/>",
    "corazon": "<path d='M12 20S4 15 4 9.3A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 8 2.3C20 15 12 20 12 20z'/>",
    "ok": "<path d='M5 12.5l4.5 4.5L19 7.5'/>",
    "candado": "<rect x='5' y='11' width='14' height='9' rx='2.5'/><path d='M8 11V8a4 4 0 0 1 8 0v3'/>",
}
SUGGESTED = 2  # fechas de antes que se proponen
CHIPS = 5  # fechas anotadas que se ven
ENOUGH = 4  # con estas, ya no hace falta pedir más
NEAR_DAYS = (1, 2)  # los días en que más suele costar una sesión exigente
SAME_DAYS = 2  # un ensayo cae «en tus mismos días» si está a esto o menos del día de la carrera
REHEARSALS = 2


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _svg(key: str) -> str:
    return (f"<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round' "
            f"aria-hidden='true'>{ICONS[key]}</svg>")


def _short(day: date) -> str:
    """«13 ene»: aquí todo está cerca, así que el año no hace falta."""
    return f"{day.day} {MONTHS[day.month - 1]}"


def _span(first: date, last: date) -> str:
    """«10 al 16 de enero»; si cambia de mes, «28 ene al 3 feb»."""
    if first == last:
        return f"{first.day} de {LONG_MONTHS[first.month - 1]}"
    if first.month == last.month:
        return f"{first.day} {'y' if (last - first).days == 1 else 'al'} {last.day} de {LONG_MONTHS[first.month - 1]}"
    return f"{_short(first)} al {_short(last)}"


def _button(text: str, attrs: str, css: str = "pill") -> str:
    return f"<button type='button' class='{css}' {attrs}><span class='label'>{text}</span></button>"


# ------------------------------------------------------------------ arriba: en qué día vas


def _bar(c: ciclo.Cycle, today: date) -> str:
    parts = "".join(f"<i class='cy-{key}' style='flex:{(last - first).days + 1}'></i>" for key, first, last in ciclo.phases(c, today))
    at = min((c.day - 0.5) / c.length, 1.0) * 100
    return f"<span class='cy-bar' aria-hidden='true'>{parts}<b style='left:{at:.1f}%'></b></span>"


def _top(a: Analysis, c: ciclo.Cycle | None) -> str:
    today = a.today.date
    if c is None:
        old = "Hace tiempo que no anotas. Marca la última y sigo desde ahí." if a.cycle_starts else "Anota cuándo te llegó la última y te digo qué se acerca."
        return f"<section class='card cycle cy-top'><h3>Tu ciclo</h3><p>{old}</p></section>"
    x = ciclo.ahead(a.cycle_starts, today)
    assert x is not None
    first, last = x.window(today)
    late = ciclo.overdue(a.cycle_starts, today)
    when = "Se atrasó unos días" if late else "Puede ser hoy" if first == last else _span(first, last)
    rows = "".join(f"<li class='cy-{key}{' is-now' if key == c.phase else ''}'><i aria-hidden='true'></i><b>{_esc(ciclo.PHASES[key][0])}</b>"
                   f"<span>{_short(d)} al {_short(e)}</span></li>" for key, d, e in ciclo.phases(c, today))
    head = f"<span class='cy-head'><span><small>Hoy</small><b>Día {c.day}</b></span><span><small>Próxima regla</small><b>{when}</b></span></span>"
    if late:
        return f"<section class='card cycle cy-top'>{head}<p class='cy-late'>Si te llegó, márcalo. Si no, no pasa nada.</p></section>"
    # tocar la tarjeta abre las fechas de cada fase, y el mismo toque las cierra
    return (f"<section class='card cycle cy-top'><details class='cy-parts'><summary aria-label='Día {c.day}. Próxima regla: {when}. Ver las fechas de cada fase'>{head}{_bar(c, today)}</summary>"
            f"<ul class='cy-phases'>{rows}</ul><p class='fine'>{_esc(c.text)} Las fechas son una estimación.</p></details></section>")


# ------------------------------------------------------------------ lo que viene


@dataclass(frozen=True)
class Item:
    day: date  # para ordenar
    icon: str
    color: str  # clase: amber | rose | blue | good
    when: str
    title: str
    text: str
    below: str = ""


def race_of(a: Analysis, v: View | None) -> tuple[date, str] | None:
    """Tu próxima carrera: la del plan o, si no hay, la que marcaste."""
    if v is not None and v.plan.goal.race and not v.over:
        return v.plan.goal.date, v.plan.goal.name
    coming = sorted((day, name) for day, name, _ in a.races if day >= a.today.date.isoformat())
    return (date.fromisoformat(coming[0][0]), coming[0][1]) if coming else None


def closest(a: Analysis, day: date) -> ciclo.Next | None:
    """La regla que se espera más cerca de ese día, contando desde los días en que estarías con ella."""
    best, n = None, 1
    while (x := ciclo.ahead(a.cycle_starts, a.today.date, n)) is not None and n < 40:
        gap = (x.day - day).days
        if best is None or abs(gap + 2) < abs((best.day - day).days + 2):
            best = x
        if gap > ciclo.LONGEST:
            break
        n += 1
    return best


def race_words(a: Analysis, day: date) -> tuple[str, str, int | None]:
    """(una línea, la explicación, el día del ciclo). El día es None mientras no se pueda decir con algo de base."""
    x, at = closest(a, day), ciclo.day_of(a.cycle_starts, a.today.date, day)
    if ciclo.overdue(a.cycle_starts, a.today.date):
        return ("Lo sabré cuando te llegue la próxima.", "Cuando te llegue la próxima, te digo si la carrera te toca con la regla.", None)
    if x is None or at is None or x.sd > ciclo.SURE:
        few = len(ciclo.gaps(a.cycle_starts)) < ENOUGH - 1
        return ("Todavía no se sabe si te toca con la regla.",
                f"Falta mucho para saber si te toca con la regla. {f'Con {ENOUGH} fechas anotadas lo calculo mejor.' if few else 'Lo afino a medida que se acerque.'}", None)
    gap = (x.day - day).days
    if 1 <= gap <= 7:
        return ("Puede tocarte justo antes de tu regla.", "Lo más probable es que corras unos días antes de tu regla. También podría llegar ese día.", at)
    if -ciclo.PERIOD_DAYS < gap <= 0:
        return ("Puede tocarte con tu regla.", "Lo más probable es que ese día estés con tu regla. También podría correrse unos días.", at)
    return ("Lo más probable es que no te toque con la regla.", "Lo más probable es que ese día no estés con tu regla. Igual, lleva repuesto.", at)


def _hard(a: Analysis, v: View | None) -> Item | None:
    """Una sesión clave que cae cerca de los primeros días de tu próxima regla: la dejas, o la cambias desde ya."""
    x = ciclo.ahead(a.cycle_starts, a.today.date)
    if v is None or v.over or x is None or x.sd > ciclo.SURE or ciclo.overdue(a.cycle_starts, a.today.date):
        return None
    today = a.today.date
    found = next((s for s in v.plan.sessions if s.hard and s.date > today and s.id in v.moves and s.id not in a.cycle_more.left
                  and NEAR_DAYS[0] <= (s.date - x.day).days + 1 <= NEAR_DAYS[1]), None)
    if found is None:
        return None
    spot = ajustes.easy_spot(v.plan, a, found)
    text = (f"Si ese día te cuesta, la cambias por el trote del {WEEKDAYS[spot.date.weekday()]}." if spot is not None else
            "Si ese día te cuesta, la cambias por un trote corto.")
    buttons = (f"<div class='cy-two'>{_button('Dejarla', f'data-cycle-keep={chr(39)}{_esc(found.id)}{chr(39)}')}"
               f"{_button('Cambiarla', f'data-cycle-ease={chr(39)}{_esc(found.id)}{chr(39)}')}</div>")
    return Item(found.date, "correr", "blue", f"{fmt_long(found.date)} · cerca del día {(found.date - x.day).days + 1}", plain_name(found.name), text, buttons)


def items(a: Analysis, v: View | None) -> list[Item]:
    today, found = a.today.date, []
    x = ciclo.ahead(a.cycle_starts, today)
    if x is None or a.cycle_more.hormonal:
        return []
    first, last = x.window(today)
    for r in ciclo.repeats(a.cycle_starts, a.cycle_more.feel)[:1]:  # lo que más se te repite, solo si ya pasó varias veces
        start, end = x.day + timedelta(days=r.first), x.day + timedelta(days=r.last)
        if end >= today:
            color = "rose" if r.key == "colico" else "amber"
            found.append(Item(max(start, today), r.key, color, _span(max(start, today), end), r.text, f"Te pasó en tus últimas {r.of} reglas." if r.times == r.of else f"Te pasó en {r.times} de tus últimas {r.of} reglas."))
    if not ciclo.overdue(a.cycle_starts, today):  # si se atrasó, ya se dice arriba
        on, still = bool(a.cycle_more.notify), today < x.day - timedelta(days=x.reach)  # ya dentro del rango, avisar no sirve
        notify = f"<div class='cy-two'>{_button('Ya no avisar' if on else 'Avísame el día antes', f'data-cycle-notify={chr(39)}{int(not on)}{chr(39)} data-cycle-phone={chr(39)}{_esc(a.cycle_more.notify)}{chr(39)}')}</div>" if still else ""
        found.append(Item(first, "gota", "rose", "Hoy" if first == last else _span(first, last), "Puede llegar tu regla",
                          "Te aviso el día antes." if on and still else "Con más fechas, el rango se achica." if x.reach > 4 else f"Lo más probable: cerca del {_short(x.day)}.", notify))
    if (hard := _hard(a, v)) is not None:
        found.append(hard)
    if (race := race_of(a, v)) is not None:
        line, _, at = race_words(a, race[0])
        found.append(Item(race[0], "bandera", "good", f"{race[0].day} de {LONG_MONTHS[race[0].month - 1]}{f' · cerca del día {at}' if at else ''}", "Tu carrera", line,
                          f"<div class='cy-two'>{_button('Prepararme', 'data-cycle-open aria-expanded=false aria-controls=cy-race')}</div>"))
    return sorted(found, key=lambda i: i.day)


def _coming(a: Analysis, v: View | None, in_app: bool) -> str:
    rows = "".join(f"<li><span class='cy-ico cy-{i.color}'>{_svg(i.icon)}</span><div><small>{_esc(i.when)}</small><b>{_esc(i.title)}</b><p>{_esc(i.text)}</p>"
                   f"{i.below if in_app else ''}</div></li>" for i in items(a, v))
    return f"<section class='card cycle'><h3>Lo que viene</h3><ul class='cy-list'>{rows}</ul></section>" if rows else ""


# ------------------------------------------------------------------ cómo te sientes


def _swap(a: Analysis, v: View | None) -> str:
    """Tu sesión de hoy y por cuál la cambiarías. Aparece solo si marcas que algo te molesta."""
    if v is None or v.over or v.now is None:
        return ""
    s = v.now.session
    if s.id in a.cycle_more.left or s.note == ajustes.GENTLER or not ajustes.can_ease(s):
        return ""
    try:
        plan, _ = ajustes.gentle(v.plan, a, s.id)
    except carrera.BadGoal:
        return ""
    fresh = next((x for x in plan.sessions if x.date == s.date), None)
    if fresh is None:
        return ""
    spot = ajustes.easy_spot(v.plan, a, s)
    later = "mañana" if spot and (spot.date - s.date).days == 1 else f"el {WEEKDAYS[spot.date.weekday()]}" if spot else ""
    note = f"La otra pasa a {later}, si te sientes mejor." if later == "mañana" else f"La otra pasa al {later[3:]}, si te sientes mejor." if spot else "Mover el cuerpo suave suele ayudar. Una sesión menos no cambia tu carrera."
    return (f"<div class='cy-swap' data-cycle-swap hidden><small>Hoy te toca</small><s>{_esc(_with_km(s))}</s><b>{_esc(_with_km(fresh))}</b><p>{_esc(note)}</p>"
            f"<div class='cy-two'>{_button('Cambiar hoy', f'data-cycle-ease={chr(39)}{_esc(s.id)}{chr(39)}', 'cta')}"
            f"{_button('Dejar igual', f'data-cycle-keep={chr(39)}{_esc(s.id)}{chr(39)}')}</div></div>")


def _with_km(s: carrera.Session) -> str:
    name, km = plain_name(s.name), f"{fmt(s.km, 0 if s.km % 1 == 0 else 1)} km"
    return name if km in name else f"{name} · {km}"


def _feelings(a: Analysis, v: View | None) -> str:
    today = a.today.date.isoformat()
    marked, much = a.cycle_more.feel.get(today, ((), 0))
    six = "".join(f"<button type='button' data-cycle-feel='{k}' aria-pressed='{str(k in marked).lower()}'>{_svg(k)}<span>{_esc(name.replace('Dolor de c', 'C'))}</span></button>"
                  for k, (name, _, _) in ciclo.FEELINGS.items())
    levels = "".join(f"<button type='button' data-cycle-level='{n}' aria-pressed='{str(n == much).lower()}'>{name}</button>" for n, name in ciclo.LEVELS.items())
    tips = "".join(f"<p data-cycle-tip='{k}' hidden>{_esc(tip)}</p>" for k, (_, _, tip) in ciclo.FEELINGS.items())
    return (f"<section class='card cycle' data-cycle-today='{today}'><h3>¿Cómo te sientes hoy?</h3><div class='cy-six'>{six}</div>"
            f"<div class='seg cy-seg' role='group' aria-label='Cuánto te molesta' data-cycle-levels hidden>{levels}</div>{_swap(a, v)}"
            f"<div class='cy-tips' data-cycle-tips hidden><h4>Para sentirte mejor</h4>{tips}<p class='fine' data-cycle-strong hidden>Si el dolor no te deja hacer tu día, vale la pena consultarlo.</p></div></section>")


# ------------------------------------------------------------------ las fechas de antes


def suggestions(starts: Sequence[str], today: date) -> list[date]:
    """Por dónde pudo estar cada regla anterior a la más antigua que anotaste. Son para tocar y corregir: nunca se anotan solas."""
    if not starts:
        return []
    size, _ = ciclo.length(tuple(starts))
    oldest = date.fromisoformat(starts[0])
    found = [oldest - timedelta(days=size * k) for k in range(1, SUGGESTED + 1)]
    return [d for d in found if (today - d).days <= ciclo.BACK_DAYS]


def _dates(a: Analysis, in_app: bool) -> str:
    today, starts = a.today.date, a.cycle_starts
    days = [date.fromisoformat(d) for d in starts]
    chips = []
    for k in range(len(days) - 1, max(len(days) - 1 - CHIPS, -1), -1):
        d, after = days[k], days[k + 1] if k + 1 < len(days) else None
        under = f"{(after - d).days} días" if after else "la última"
        body = f"<b>{_short(d)}</b><small>{under}</small>"
        chips.append(f"<button type='button' class='is-on' data-cycle-date='{d.isoformat()}' data-cycle-noted aria-expanded='false' aria-controls='cy-date'>{body}</button>" if in_app
                     else f"<span class='is-on'>{body}</span>")
    if in_app:
        if len(starts) < ENOUGH:
            chips += [f"<button type='button' data-cycle-date='{d.isoformat()}' aria-expanded='false' aria-controls='cy-date'><b>{_short(d)}</b><small>¿cerca?</small></button>"
                      for d in suggestions(starts, today)]
        chips.append(f"<button type='button' class='is-add' data-cycle-date='' aria-expanded='false' aria-controls='cy-date'><b>{'+ otra' if starts else 'Elegir día'}</b></button>")
    edit = (f"<div class='cy-date' id='cy-date' hidden><label><span data-cycle-ask>¿Qué día te llegó?</span><span class='date-pick'><input type='date' data-cycle-day "
            f"min='{(today - timedelta(days=ciclo.BACK_DAYS)).isoformat()}' max='{today.isoformat()}'></span></label>"
            f"{_button('Anotar', 'data-cycle-save')}{_button('Borrar esta fecha', 'data-cycle-drop hidden')}</div>" if in_app else "")
    return f"<div class='cy-chips'>{''.join(chips)}</div>{edit}"


def _gains(a: Analysis) -> str:
    """Qué se gana con cada fecha. Lo que ya ganaste dice el resultado."""
    today = a.today.date
    size, known = ciclo.length(a.cycle_starts)
    nights = sum(1 for w in a.wellness.values() if w.resting_hr)
    seen = ciclo.pulse(a.cycle_starts, a.wellness)
    beats = ("Tu patrón de pulso" + (f", con las {nights} noches que ya están guardadas" if nights >= 60 else "") if seen is None else
             f"Tu pulso en reposo sube unos {fmt(seen[0], 0)} latidos antes de tu regla" if seen[0] >= 1.5 else "Tu pulso en reposo sube apenas antes de tu regla" if seen[0]
             else "Tu pulso en reposo casi no cambia con tu ciclo")
    c = ciclo.cycle(a.cycle_starts, today)
    rows = (("1 fecha", f"Vas en el día {c.day}" if c else "En qué día vas", bool(c), "gota"),
            ("2 fechas", f"Tu ciclo dura unos {size} días" if known else "Tu largo real, no 28 días para todas", known, "gota"),
            (f"{ENOUGH} fechas", beats, seen is not None, "corazon"))
    return ("<ul class='cy-gains'>" + "".join(f"<li class='{'is-done' if done else ''}'>{_svg('ok' if done else icon)}<div><b>{title}</b><p>{_esc(text)}</p></div></li>"
                                               for title, text, done, icon in rows) + "</ul>")


def _pills(a: Analysis) -> str:
    seg = "".join(f"<button type='button' data-cycle-pills='{k}' aria-pressed='{str(k == a.cycle_more.pills).lower()}'>{name}</button>" for k, name in ciclo.PILLS.items())
    return (f"<div class='cy-ask'><h4>¿Usas anticonceptivo hormonal?</h4><div class='seg cy-seg' role='group' aria-label='Anticonceptivo hormonal'>{seg}</div>"
            "<p class='fine'>Con ellos el cuerpo no pasa por las mismas fases: Pulsar miraría solo cómo te sientes.</p></div>")


def _privacy(a: Analysis) -> str:
    on = a.cycle_more.private
    return (f"<div class='rc-auto cy-private'><div><b>Ocultar en otros teléfonos</b><small>{'Se ve solo en este.' if on else 'Tu ciclo se vería solo en este.'} No es una clave: "
            f"quien abra tu perfil puede volver a mostrarlo.</small></div>"
            f"<button type='button' class='rc-switch' role='switch' aria-checked='{str(on).lower()}' aria-label='Ocultar en otros teléfonos' data-cycle-private='{int(not on)}'>"
            f"<span class='label'>{'Oculto' if on else 'Visible'}</span></button></div>")


def _past(a: Analysis, in_app: bool) -> str:
    hormonal = a.cycle_more.hormonal
    if not in_app:
        return f"<section class='card cycle'><h3>Tus fechas</h3>{_dates(a, False)}</section>"
    asking = len(a.cycle_starts) < ENOUGH and not hormonal
    if asking:
        title = "¿Recuerdas las anteriores?" if a.cycle_starts else "¿Cuándo te llegó la última?"
        return (f"<section class='card cycle'><h3>{title}</h3><p>Mira tu calendario o la app que usabas. Con la fecha basta.</p>{_dates(a, True)}{_gains(a)}</section>"
                f"<section class='card cycle'>{_pills(a)}{_privacy(a)}</section>")
    inside = f"{_pills(a)}{_privacy(a)}" if hormonal else f"{_dates(a, True)}{_gains(a)}{_pills(a)}{_privacy(a)}"
    return f"<section class='card cycle'><details class='cy-fold'><summary>{'Opciones' if hormonal else 'Tus fechas y opciones'}</summary>{inside}</details></section>"


# ------------------------------------------------------------------ tu carrera y tu ciclo


def _hump(a: Analysis, day: date) -> str:
    """Cuándo podría llegar tu regla alrededor de la carrera. La curva es la probabilidad de cada día, no un pronóstico exacto."""
    x = closest(a, day)
    if x is None or x.sd > ciclo.SURE:
        return ""
    half = max(round(2.2 * x.sd), abs((x.day - day).days) + 4)
    first, w, h, base = x.day - timedelta(days=half), 320, 128, 104
    curve, at = NormalDist(half, x.sd), (day - first).days
    px = lambda d: 6 + d / (2 * half) * (w - 12)  # noqa: E731
    py = lambda d: base - curve.pdf(d) / curve.pdf(half) * 66  # noqa: E731
    line = " ".join(f"{px(k / 2):.1f},{py(k / 2):.1f}" for k in range(4 * half + 1))
    top = 20
    names = [(at, day, "cy-tick is-race")]
    if abs(half - at) / (2 * half) > 0.16:
        names.append((half, x.day, "cy-tick"))
    names += [(d, first + timedelta(days=d), "cy-tick") for d in (0, 2 * half) if all(abs(d - n[0]) / (2 * half) > 0.2 for n in names)]
    ticks = "".join(f"<text x='{px(d):.1f}' y='{base + 17}' class='{css}' text-anchor='{'start' if d == 0 else 'end' if d == 2 * half else 'middle'}'>{_short(when)}</text>"
                    for d, when, css in names)
    left = at <= half  # la carrera, a la izquierda del centro: el rótulo de la curva va a la derecha
    race_anchor = "start" if at / (2 * half) < 0.28 else "end" if at / (2 * half) > 0.72 or left else "start"
    shift = 8 if race_anchor == "start" else -8
    return (f"<svg class='cy-hump' viewBox='0 0 {w} {h}' role='img' aria-label='Tu carrera es el {_short(day)}; tu regla podría llegar cerca del {_short(x.day)}'>"
            f"<polygon points='{px(0):.1f},{base} {line} {px(2 * half):.1f},{base}'/><polyline points='{line}'/>"
            f"<line x1='{px(at):.1f}' x2='{px(at):.1f}' y1='{top}' y2='{base}'/><circle cx='{px(at):.1f}' cy='{top}' r='4.5'/>"
            f"<text x='{px(at) + shift:.1f}' y='{top + 4}' class='cy-mark' text-anchor='{race_anchor}'>Tu carrera</text>{ticks}</svg>"
            f"<p class='cy-key'><i aria-hidden='true'></i>Cuándo podría llegar tu regla</p>")


def rehearsals(a: Analysis, v: View | None, day: date) -> list[tuple[date, str, int]]:
    """Salidas largas del plan que caen en los mismos días del ciclo que la carrera: (día, nombre, día del ciclo)."""
    at = race_words(a, day)[2]
    if v is None or v.over or at is None:
        return []
    size, _ = ciclo.length(a.cycle_starts)
    out = []
    for s in v.plan.sessions:
        if s.kind != "largo" or not a.today.date < s.date < day:
            continue
        n = ciclo.day_of(a.cycle_starts, a.today.date, s.date)
        if n is not None and min(abs(n - at), size - abs(n - at)) <= SAME_DAYS:
            out.append((s.date, _with_km(s), n))
    return out[-REHEARSALS:]


def _race(a: Analysis, v: View | None) -> str:
    race = race_of(a, v)
    if race is None or a.cycle_more.hormonal or ciclo.cycle(a.cycle_starts, a.today.date) is None:
        return ""
    day, name = race
    _, text, at = race_words(a, day)
    tries = rehearsals(a, v, day)
    rows = "".join(f"<li><span class='cy-ico cy-blue'>{_svg('correr')}</span><div><small>{fmt_long(d)}</small><b>{_esc(what)}</b><p>"
                   f"{f'Cerca del día {n}, igual que la carrera.' if k == 0 else 'También en esos días. Prueba la ropa y el desayuno.'}</p></div></li>"
                   for k, (d, what, n) in enumerate(tries))
    title = f"<h4>{'Dos ensayos' if len(tries) > 1 else 'Un ensayo'} en tus mismos días</h4><ul class='cy-list'>{rows}</ul>" if rows else ""
    checks = "".join(f"<li>{_svg('ok')}<span>{x}</span></li>" for x in ("Lleva repuesto en el bolsillo", "No estrenes nada: ni ropa ni remedios"))
    return (f"<section class='card cycle cy-race' id='cy-race' hidden><small>{_esc(name)} · {fmt_long(day).lower()}</small><h3>{'Llega con todo listo' if at else 'Prepárate igual'}</h3>"
            f"<p>{_esc(text)}</p>{_hump(a, day)}{title}<h4>Para ese día</h4><ul class='cy-checks'>{checks}</ul></section>")


# ------------------------------------------------------------------ la ventana


FINE = "<p class='fine cy-fine'>Es opcional y se guarda con el resto de tus datos. No sirve como método anticonceptivo ni es un diagnóstico.</p>"


def window(a: Analysis, v: View | None, in_app: bool) -> str:
    """Solo en perfiles de mujer. En el archivo exportado va sin botones y, si lo ocultaste, no va."""
    if not ciclo.for_woman(a.athlete.gender) or (not in_app and (not a.cycle_starts or a.cycle_more.private)):
        return ""
    c, hormonal = ciclo.cycle(a.cycle_starts, a.today.date), a.cycle_more.hormonal
    top = "" if hormonal else _top(a, c)  # con anticonceptivos hormonales no hay fases ni fechas que calcular: queda cómo te sientes
    if not in_app:
        return f"<section class='group cycle-group' id='ciclo'>{top}{_coming(a, v, False)}{_past(a, False)}{FINE}</section>"
    feel = _feelings(a, v)
    recent = f" data-cycle-instead='{a.cycle_starts[-1]}' data-cycle-was='{_short(date.fromisoformat(a.cycle_starts[-1]))}'" if c is not None and c.day <= ciclo.APART else ""  # recién anotada: se corrige
    came = "" if c is not None and c.day == 1 else f"<button type='button' class='cta cy-came' data-cycle-start='{a.today.date.isoformat()}'{recent}><span class='label'>Me llegó hoy</span></button>"
    noted = "" if hormonal else (f"<div class='cy-noted'>{came}"
                                 + ("<button type='button' class='link' data-cycle-other>Me llegó otro día</button>" if a.cycle_starts else "") + "</div>")
    x = ciclo.ahead(a.cycle_starts, a.today.date)
    # en los días en que más puede costar, primero cómo te sientes; el resto del mes, lo que viene
    soon = c is not None and x is not None and (c.day <= 3 or x.window(a.today.date)[0] - timedelta(days=2) <= a.today.date)
    order = (feel, _coming(a, v, True), noted) if soon or hormonal else (_coming(a, v, True), noted, feel)
    race, past = _race(a, v) if not hormonal else "", _past(a, True)
    if c is None and not hormonal:  # sin una fecha no hay nada que decir: primero, anotarla
        order, past = (noted, past, feel), ""
    middle = "".join(part + (race if k == (1 if soon or hormonal else 0) else "") for k, part in enumerate(order))
    lock = (f"<section class='card cycle cy-lock' data-cycle-lock>{_svg('candado')}<h3>Oculto en este teléfono</h3><p>Quien lleva este perfil prefirió verlo solo en su teléfono.</p>"
            f"{_button('Es mi ciclo: mostrarlo aquí', 'data-cycle-show', 'link')}</section>" if a.cycle_more.private else "")
    return (f"<section class='group cycle-group{' is-private' if a.cycle_more.private else ''}' id='ciclo' data-cycle>{lock}<div class='cy-in' data-cycle-in>{top}{middle}{past}{FINE}</div></section>")
