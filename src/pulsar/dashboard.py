# Escrito por Matías Hernán
"""Dashboard de Pulsar: el resumen de hoy, tus números y los gráficos para explorar cada día.

Lo arman tres piezas: el HTML (este módulo), los gráficos y los datos de cada día (charts.py) y el
script que los dibuja y permite recorrerlos (web/graficos.js). Sirve igual para la app del PC, el
archivo exportado y el iPhone.
"""

from __future__ import annotations

import functools
import hashlib
import html
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any

try:
    from plotly.utils import PlotlyJSONEncoder
except ImportError:  # en el teléfono (movil.py) solo se dibuja el gimnasio, que no lo necesita
    PlotlyJSONEncoder = json.JSONEncoder

from . import (
    ajustes,
    anual,
    avance,
    calor,
    cardio,
    carrera,
    carrera_vista,
    catalogo,
    causas,
    charts,
    ciclo,
    ciclo_vista,
    clima,
    coach,
    columnas,
    corredor,
    cuerpo,
    curva,
    descanso,
    diario,
    dosis,
    efficiency,
    ejecucion,
    entrenar,
    entreno,
    fallo,
    fases,
    franja,
    fuerza,
    fuerza_vista,
    futuro,
    gym,
    horarios,
    historia, hoy,
    huella,
    iguales,
    informe,
    insights,
    kilometros,
    leccion,
    load,
    mejor_hora,
    molestia,
    musculos,
    papel_vista,
    partes,
    pesos,
    piloto,
    plan_semanal,
    programa,
    progresion,
    prueba,
    rendir,
    reposo,
    resfrio,
    rodilla,
    rutinas,
    salud,
    semana,
    senales,
    states,
    sugerencias,
    tendon,
    trote,
    vistazo,
)
from .analysis import STILL_SPEED, Analysis, Day, Split, Wellness
from .charts import comparison, pearson, split_by_sign  # noqa: F401  (se usan desde fuera)
from .formats import MONTHS, WEEKDAYS, clock, fmt, fmt_date, fmt_long, fmt_short, join_words

WEB = Path(__file__).with_name("web")
CSS = (WEB / "pulsar.css").read_text(encoding="utf-8")
STYLESHEET = f"/* Escrito por Matías Hernán */\n{CSS}"  # la hoja de estilos que se publica con la página del iPhone
STYLE = hashlib.sha256(STYLESHEET.encode("utf-8")).hexdigest()[:10]  # con cuál se dibujó: si no calza, la app se renueva
# Gráficos, día elegido, vista ampliada, guía y tu plan de carrera: el mismo archivo lo usan la app del PC, el HTML
# exportado y el iPhone.
CHARTS_JS = "\n".join((WEB / name).read_text(encoding="utf-8") for name in ("graficos.js", "carrera.js", "futuro.js", "entreno.js", "rodilla.js", "molestia.js", "fuerza.js", "historia.js", "papel.js"))

THEME_BOOT = """try { const t = localStorage.getItem("pulsar-theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
  if (localStorage.getItem("pulsar-guia-uso") === "vista") document.documentElement.classList.add("guia-vista");
} catch (e) {}
try { document.documentElement.dataset.tab = sessionStorage.getItem("pulsar-pestana") || "hoy"; }
catch (e) { document.documentElement.dataset.tab = "hoy"; }"""

# Las pestañas. Cada bloque de la página lleva data-in="<clave>" y el CSS muestra los de la pestaña elegida
# (<html data-tab="...">, que pone graficos.js). «Correr» se llama «Cardio» si casi no corres.
TABS = ("hoy", "gimnasio", "recuperacion", "correr", "mas")
TAB_LABELS = {"hoy": "Hoy", "gimnasio": "Gimnasio", "recuperacion": "Recuperación", "correr": "Correr", "mas": "Más"}
TAB_ICONS = {
    "hoy": '<path d="M3 12h4l2.5-6 4.5 12 2.5-6H21"/>',
    "gimnasio": '<path d="M7 7v10M17 7v10M4 9.5v5M20 9.5v5M7 12h10"/>',
    "recuperacion": '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/>',
    "correr": '<circle cx="14.5" cy="4.5" r="1.8"/><path d="M6 10l3.5-2.5 4 1.5-2.5 5 3.5 2.5V21M13.5 9l2 2.5h3M11 14l-2 3.5H5"/>',
    "mas": '<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>',
}

ICONS = {
    "prev": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>',
    "next": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7"/></svg>',
    "zoom": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/></svg>',
    "info": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></svg>',
    "day": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
}


# ------------------------------------------------------------------ piezas chicas


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _colors(token: str) -> str:
    """Un color de los gráficos como variables CSS para los dos temas (--c-l y --c-d)."""
    return f"--c-l:{charts.resolve(token, 'light')};--c-d:{charts.resolve(token, 'dark')}"


def _swatch(scale: int | None) -> str:
    if scale is None:
        return ""
    return f"<span class='swatch' style='{_colors(f'@div{scale}')}' aria-hidden='true'></span>"


def _chip(key: str | None, classes: Sequence[tuple[str, str]]) -> str:
    if key is None:
        return "<span class='chip'>—</span>"
    index = [k for k, _ in classes].index(key)
    return f"<span class='chip'>{_swatch(index)}{_esc(states.LABELS[key])}</span>"


# Los colores van en el CSS; estos son el respaldo para un teléfono que todavía tiene los estilos de una versión anterior,
# donde un dibujo sin estilo se pinta entero de negro.
PLAIN = "height='66' width='100%' fill='none' stroke='#4a9af0' stroke-width='2'"
PLAIN_AREA = "fill='#4a9af0' stroke='none' opacity='.14'"


def _range(label: str, value: float, low: float, high: float, text: Callable[[float], str], *, bad: int, out: bool = False,
           goal: float | None = None, middle: str = "") -> str:
    """Dónde cayó un valor dentro de lo normal en ti: la barra, tu rango al medio y un punto. ``middle``: qué se escribe entre los dos límites.

    ``bad``: hacia qué lado preocupa salirse (1 hacia arriba, −1 hacia abajo); ese extremo va en rojo suave. ``goal``: una raya con
    otra referencia. Un valor muy lejano se queda en el borde, para que tu rango no se achique hasta no verse."""
    start, end = vistazo.reach(value, low, high, goal)

    def at(v: float) -> float:
        return min(max((v - start) / (end - start) * 100, 3.0), 97.0)

    left, right = at(low), at(high)
    tick = f"<i class='rg-goal' style='left:{at(goal):.1f}%'></i>" if goal is not None else ""
    said = f"{label}: {text(value)}. Lo normal en ti va de {text(low)} a {text(high)}."
    return (f"<div class='rg' role='img' aria-label='{_esc(said)}'><div class='rg-bar'>"
            f"<i class='rg-side{' rg-bad' if bad < 0 else ''}' style='left:0;width:{left:.1f}%'></i>"
            f"<i class='rg-mine' style='left:{left:.1f}%;width:{right - left:.1f}%'></i>"
            f"<i class='rg-side{' rg-bad' if bad > 0 else ''}' style='left:{right:.1f}%;width:{100 - right:.1f}%'></i>{tick}"
            f"<b class='rg-now{' rg-out' if out else ''}' style='left:{at(value):.1f}%'></b></div>"
            f"<p class='rg-ends'><span style='left:{left:.1f}%'>{text(low)}</span><span style='left:{right:.1f}%'>{text(high)}</span>"
            f"{f'<em style=left:{(left + right) / 2:.1f}%>{middle}</em>' if middle and right - left > 45 else ''}</p></div>")


def _axis(digits: int, signed: bool = False) -> Callable[[float], str]:
    return lambda v: fmt(v, digits, signed=signed)


def _tile(label: str, value: str, extra: str = "", *, spark: str = "", help_text: str = "") -> str:
    help_html = f"<p class='help'>{_esc(help_text)}</p>" if help_text else ""
    value_html = f"<p class='value'>{value}</p>" if value else ""
    return f"<div class='tile'><p class='label'>{_esc(label)}</p>{help_html}{value_html}{extra}{spark}</div>"


def _hours(h: float | None) -> str:
    if h is None:
        return "—"
    hours, minutes = divmod(round(h * 60), 60)
    return f"{hours} h {minutes:02d}"


# ------------------------------------------------------------------ resumen y números


def _more(tab: str, tabs: dict[str, str], question: str) -> str:
    if tab not in tabs:
        return ""
    return (f"<button type='button' class='more' data-go='{tab}' aria-label='{_esc(question)} Ver el detalle en "
            f"{_esc(tabs[tab])}'>Ver en {_esc(tabs[tab])}</button>")


SEEN = ("recuperacion", "fitness", "fatiga", "hoy", "fuerza", "entrenamiento", "correr")  # las que van en tarjetas con su dibujo, en orden
LISTED = ("distancia", "carrera")  # las que se dicen con un dato, en renglones


def _row(label: str, value: str, *, scale: int | None = None, note: str = "", inside: str = "", attrs: str = "") -> str:
    """Un renglón de «Hoy»: de qué habla y cómo está. Si tiene más que decir, se abre al tocarlo."""
    dot = _swatch(scale) or "<span class='swatch none' aria-hidden='true'></span>"
    head = f"{dot}<span class='row-said'><small>{_esc(label)}</small><b>{_esc(value)}</b>{f'<em{attrs}>{_esc(note)}</em>' if note else ''}</span>"
    return f"<details class='row'><summary>{head}</summary><div class='row-in'>{inside}</div></details>" if inside else f"<div class='row'>{head}</div>"


def _answer_row(x: coach.Answer, tabs: dict[str, str]) -> str:
    return _row(x.label, x.short, scale=x.scale, note=x.note, inside=_told(x, tabs))


Shown = Sequence[tuple[str, str]]  # (ejercicio, su imagen en Hevy): gym.shown


def _seen(text: str, shown: Shown) -> str:
    """La imagen en Hevy del ejercicio que nombra una frase. "" si no nombra ninguno."""
    return next((_face(image) for name, image in shown if name in text), "")


def _with_face(text: str, shown: Shown) -> str:
    """Un renglón de una lista: si nombra un ejercicio, va con su imagen."""
    face = _seen(text, shown)
    return f"<li class='has-face'>{face}<span>{_esc(text)}</span></li>" if face else f"<li>{_esc(text)}</li>"


def _card(kind: str, token: str, label: str, value: str, drawing: str, *, inside: str, help_text: str = "", sub: str = "", note: str = "",
          wide: bool = False, ends: tuple[str, str] | None = ("hace 6 semanas", "hoy"), charts_in: str = "") -> str:
    """Una tarjeta de «Hoy»: el nombre, su valor en grande y su dibujo. Al tocarla se abre ahí mismo, a todo el ancho, con la explicación
    (graficos.js la deja en la fila en que la tocaste). ``charts_in``: su gráfico completo, con el período; ocupa el lugar del dibujo chico."""
    when = f"<span class='gl-when'><span>{ends[0]}</span><span>{ends[1]}</span></span>" if ends and drawing else ""
    return (f"<details class='glance gl-{kind}{' gl-wide' if wide else ''}' data-glance style='{_colors(token)}'><summary>"
            f"<span class='gl-said'><small>{_esc(label)}</small>" + (f"<span class='gl-help'>{_esc(help_text)}</span>" if help_text else "")
            + f"<b>{value}</b>" + (f"<span class='gl-sub'>{sub}</span>" if sub else "") + (f"<span class='gl-note'>{_esc(note)}</span>" if note else "")
            + f"</span><span class='gl-plot'>{drawing}</span>{when}</summary>"
            + (f"<div class='gl-charts'>{charts_in}</div>" if charts_in else "") + f"<div class='row-in'>{inside}</div></details>")


def _told(x: coach.Answer, tabs: dict[str, str], shown: Shown = ()) -> str:
    """La explicación de una respuesta, para cuando se abre su tarjeta o su renglón. Con ``shown``, cada ejercicio que nombra va con su imagen."""
    parts = x.figures.split(" · ")
    named = [(face, part) for part in parts if (face := _seen(part, shown))]
    rest = " · ".join(part for part in parts if not _seen(part, shown))
    return (f"<p>{_esc(x.text)}</p>" + (f"<p class='figures'>{_esc(rest)}</p>" if rest else "")
            + (f"<ul class='ex-named'>{''.join(f'<li>{face}<span>{_esc(part[:1].upper() + part[1:])}</span></li>' for face, part in named)}</ul>" if named else "")
            + _more(x.tab, tabs, x.question))


def _moved(now: float, before: float | None, *, good_when_up: bool | None = None) -> str:
    """«▼ 3,0 en 7 días», en verde o rojo solo si subir es bueno o malo."""
    if before is None:
        return ""
    change = round(now - before, 1)
    if not change:
        return "igual que hace 7 días"
    css = "" if good_when_up is None else "up-good" if (change > 0) == good_when_up else "down-bad"
    return f"<span class='{css}'>{'▲' if change > 0 else '▼'} {fmt(abs(change))}</span> en 7 días"


def _body_card(a: Analysis, x: coach.Answer, tabs: dict[str, str]) -> str:
    """Cómo amaneciste: en palabras y, al lado, dónde está tu VFC de 7 días en tu rango (sin VFC, tu pulso en reposo)."""
    rec = insights.recovery(a)
    if rec is None:
        return ""
    if rec.hrv_week is not None and rec.hrv_low is not None and rec.hrv_high is not None:
        drawing = vistazo.arc(rec.hrv_week, rec.hrv_low, rec.hrv_high, fmt(rec.hrv_week, 0), "ms", bad=-1)
        sub = f"VFC de 7 días<br>tu rango: {fmt(rec.hrv_low, 0)} a {fmt(rec.hrv_high, 0)}"
    elif rec.rhr is not None and rec.rhr_usual:
        drawing = vistazo.arc(rec.rhr, rec.rhr_usual - insights.RHR_HIGH, rec.rhr_usual + insights.RHR_HIGH, fmt(rec.rhr, 0), "lpm", bad=1)
        sub = f"Pulso en reposo<br>lo habitual: {fmt(rec.rhr_usual, 0)}"
    else:
        return ""
    _, _, rest = x.cause.strip().partition(". ")  # lo primero de la causa ya se lee arriba, en la nota
    inside = _told(replace(x, text=x.text.replace(x.cause, f" {rest}" if rest else "")) if x.note and x.cause else x, tabs)
    return _card("arco", "@body", x.label, _esc(x.short), drawing, inside=inside, sub=sub, note=x.note, wide=True, ends=None)


def _strength_card(a: Analysis, x: coach.Answer, tabs: dict[str, str]) -> str:
    if a.gym:
        trend = avance.strength(a)
        steps = vistazo.strength_steps(a) if trend else []
        said = [f"{fmt(x, 1, signed=True)}%" for x in steps]
        if trend and trend.way == progresion.SAME:
            said[-1:] = ["Igual"]
        drawing = vistazo.columns(steps, least=2, said=said)
        return _card("columnas", "@strength", "Fuerza", said[-1], drawing, inside=_told(x, tabs, gym.shown(a.gym)),
                     help_text="en 6 semanas", sub=f"{trend.up} de {trend.known} suben" if trend.known else "") if trend and drawing else ""
    weeks = insights.strength_weeks(a, coach.SESSION_WEEKS + 1)
    drawing = vistazo.columns(weeks, least=3, labels=[str(n) for n in weeks], said=[str(n) for n in weeks], last="esta semana")
    return _card("columnas", "@strength", "Fuerza", f"{fmt(mean(weeks[:-1]))}", drawing, inside=_told(x, tabs), help_text="sesiones por semana",
                 sub=f"{weeks[-1]} esta semana") if drawing else ""


def _sync_note(a: Analysis) -> str:
    """Pulsar solo ve lo que el reloj ya mandó a Garmin Connect: si falta la noche, se dice cómo traerla."""
    if not insights.sleep_pending(a):
        return ""
    return ("<aside class='sync-note' data-sync-note><b>Falta tu sueño de anoche</b><p>Abre Garmin Connect, espera a que tu reloj se sincronice y después toca "
            "actualizar aquí. Si dormiste sin el reloj, no tienes que hacer nada.</p></aside>")


def _freshness_story(a: Analysis) -> str:
    """Qué movió tu Frescura desde anoche, paso a paso, hasta el número de hoy."""
    parts = descanso.story(a)
    if not parts:
        return ""
    most = max((abs(p.value) for p in parts[1:-1]), default=0) or 1
    rows = []
    for p in parts:
        edge = p.key in ("ayer", "ahora")
        bar = "" if edge else f"<i class='fs-bar {'fs-up' if p.value >= 0 else 'fs-down'}' style='width:{max(abs(p.value) / most * 100, 3):.0f}%'></i>"
        rows.append(f"<li{' class=fs-edge' if edge else ''}><span>{_esc(p.label)}{f'<small>{_esc(p.detail)}</small>' if p.detail else ''}{bar}</span><b>{fmt(p.value, signed=True)}</b></li>")
    return f"<h4>Qué la movió hoy</h4><ul class='fs'>{''.join(rows)}</ul>"


FITNESS_ASKS = "¿Y si paras?"  # la pregunta que se responde al abrir la tarjeta
BAND_WORDS = {"dentro": "En tu franja", "sobre": "Sobre tu franja", "bajo": "Bajo tu franja"}
BAND_SAID = {
    "alto": "Hoy estás en la <b>parte alta de tu franja</b>: llevas algo más que de costumbre y tu cuerpo lo aguanta. Es lo normal en un bloque de entrenamiento.",
    "dentro": "Hoy estás <b>dentro de tu franja</b>: lo que entrenas calza con lo que ya aguantas.",
    "sobre": "Hoy estás <b>sobre tu franja</b>: llevas bastante más que de costumbre.",
    "bajo": "Hoy estás <b>bajo tu franja</b>: llevas menos que de costumbre. Sirve para descansar o para llegar bien a una carrera; varias semanas así hacen perder forma.",
}


def _band_story(a: Analysis) -> str:
    """Dónde estás en tu franja y dónde quedarías con cada sesión de las que sueles hacer."""
    now, (low, high) = franja.place(a.today.atl, a.today.ctl), franja.limits(a.today.ctl)
    said = BAND_SAID["alto" if a.today.fatigue == "cargado" else now]
    if now == "sobre":
        days, ask = franja.streak(a.days), coach.asked(a)
        said += (" Uno o dos días así son normales; si sigue, toca bajar el ritmo." if days <= 2
                 else f" Van {days} días seguidos: toca bajar el ritmo." if not ask.race
                 else f" Van {days} días seguidos: {ask.extra}. Quédate con lo que trae tu plan." if ask.extra
                 else f" Van {days} días seguidos, y es lo que pide tu plan en estas semanas: no le sumes nada.")
    text = f"<p>{said} La franja va de {fmt(low, 0)} a {fmt(high, 0)} y sale de tu Fitness: se mueve contigo.</p>"
    if (next_ := franja.ahead(a)) is None:
        return text
    rows = "".join(f"<li><span><i class='fr-dot fr-{x.place}' aria-hidden='true'></i>{_esc(x.label)}</span><b>{franja.outcome(now, x.place)}</b></li>" for x in next_.options)
    return f"{text}<h4>Si {next_.when} toca…</h4><ul class='fs'>{rows}</ul>"


# el gráfico completo de cada tarjeta de «Cómo estás»: se ve al abrirla
CARD_CHARTS = {"fitness": ("c-ctl",), "fatiga": ("c-band", "c-load"), "hoy": ("c-tsb",), "entrenamiento": ("c-states",)}


def _number_cards(a: Analysis, found: dict[str, coach.Answer], tabs: dict[str, str], race: carrera_vista.View | None = None,
                  built: dict[str, str] | None = None) -> dict[str, str]:
    """Tus números con su gráfico de 6 semanas: Fitness, Fatiga, Frescura, Fuerza, Fase y cómo corres. Por la respuesta que explica cada uno.

    ``built``: los gráficos completos ya armados; cada tarjeta lleva dentro los suyos (CARD_CHARTS)."""
    def full(key: str) -> str:
        mine = "".join((built or {}).get(name, "") for name in CARD_CHARTS[key])
        return _periods(a) + mine if mine else ""

    d, week = a.today, a.day(a.today.date - timedelta(days=7))
    recent = a.days[-vistazo.DAYS:]
    out = {}
    if body := _body_card(a, found["recuperacion"], tabs) if "recuperacion" in found else "":
        out["recuperacion"] = body
    if drawing := vistazo.area(vistazo.recent(a, "ctl"), "@ctl", least=8, said=[fmt(x.ctl) for x in recent]):
        stop = futuro.pause(a, [f.session.date for f in race.seen if not f.done and f.session.kind != "descanso"] if race and not race.over else ())
        out["fitness"] = _card(
            "area", "@ctl", "Fitness", fmt(d.ctl), drawing, help_text="tu base de 6 semanas", sub=_moved(d.ctl, week.ctl if week else None, good_when_up=True),
            note=FITNESS_ASKS if stop else "", charts_in=full("fitness"),
            inside=stop + "<p>Es tu forma física: lo que has entrenado en las últimas 6 semanas. Se construye de a poco y también se pierde de a poco. Hacia dónde va lo dice «Fase».</p>")
    if drawing := vistazo.band([x.atl for x in recent], [franja.limits(x.ctl) for x in recent], name="franja", said=[fmt(x.atl) for x in recent]):
        now = franja.place(d.atl, d.ctl)
        out["fatiga"] = _card("franja", "@atl", "Fatiga", fmt(d.atl), drawing, help_text="tu carga de estos días", sub=f"<span class='chip'><i class='fr-dot fr-{now}' aria-hidden='true'></i>{BAND_WORDS[now]}</span>",
                              charts_in=full("fatiga"), inside=_band_story(a) + (f"<p class='figures'>{_moved(d.atl, week.atl)}</p>" if week else ""))
    if drawing := vistazo.sides(vistazo.recent(a, "tsb"), "descansado", "cansado", least=8, name="frescura",
                                said=[fmt(x.tsb, signed=True) for x in recent]):
        out["hoy"] = _card("lados", "@pos", "Frescura", fmt(d.tsb, signed=True), drawing, inside=_freshness_story(a) + _told(found["hoy"], tabs), help_text="Fitness − Fatiga",
                           sub=_chip(d.fatigue, states.FATIGUE_STATES), charts_in=full("hoy"))
    if "fuerza" in found and (card := _strength_card(a, found["fuerza"], tabs)):
        out["fuerza"] = card
    if d.ramp is not None and d.phase is not None and (
            drawing := vistazo.sides(vistazo.recent(a, "ramp"), "subiendo", "bajando", least=5, name="fase", unit="%",
                                    said=[fmt(x.ramp, 1, signed=True, suffix="%") for x in recent])):
        out["entrenamiento"] = _card("lados", "@ctl", "Fase", f"{fmt(d.ramp, 1, signed=True)}%", drawing, inside=_told(found["entrenamiento"], tabs),
                                     help_text="tu Fitness en 7 días", sub=_chip(d.phase, states.PHASES), charts_in=full("entrenamiento"))
    if "correr" in found and coach.stale_runs(a) is None and d.level is not None and d.trend is not None and (
            drawing := vistazo.sides(vistazo.recent(a, "trend"), "mejor que antes", "peor que antes", least=0.25, name="correr", digits=1, calm=insights.running_margin(a, d.date),
                                    said=[fmt(x.level, 2) for x in recent])):
        before = a.day(d.date - timedelta(days=vistazo.DAYS))
        out["correr"] = _card("lados", "@aerobic", "Al correr", f"{fmt(d.level, 2)} <em>m</em>", drawing, inside=_told(found["correr"], tabs),
                              help_text="avance por latido",
                              sub=f"{fmt((d.level / before.level - 1) * 100, 1, signed=True)}% en 6 semanas" if before and before.level else "")
    return out


def _muscle_bars(x: coach.Answer, a: Analysis | None, tabs: dict[str, str], label: str) -> str:
    """Los músculos que te conviene entrenar, con lo que llevan de su meta de la semana."""
    found = musculos.advice(a) if a is not None else None
    top = found.now[:musculos.TOP] if found else ()
    if not top:
        return _answer_row(replace(x, scale=None), tabs)
    items = "".join(
        f"<span class='mb'><b>{_esc(m.label.replace('Isquiotibiales', 'Isquios'))}</b><i aria-hidden='true'><u style='width:{min(m.week / m.target, 1) * 100:.0f}%'></u></i>"
        f"<small>{_number(round(m.week, 1))} de {m.target} series</small></span>" for m in top)
    return (f"<details class='row mb-row'><summary><span class='row-said'><small>{_esc(label)}</small><span class='mbs'>{items}</span></span></summary>"
            f"<div class='row-in'><p>{_esc(x.text)}</p>{_more(x.tab, tabs, x.question)}</div></details>")


def _today_panel(r: coach.Reading, tabs: dict[str, str], *, a: Analysis | None = None, gym_plan: str = "", routine: hoy.Routine | None = None,
                 done: entreno.Review | None = None, race: carrera_vista.View | None = None, in_app: bool = False,
                 built: dict[str, str] | None = None, ran: entreno.Review | None = None, told: str = "", middle: str = "") -> str:
    """Lo primero que se ve: qué te toca hoy (hoy.py) y cómo estás, en tarjetas con su curva.

    ``routine``: tu rutina de hoy; ``gym_plan``: el botón si tienes rutinas, pero ninguna puesta para hoy.
    ``done``: hoy ya entrenaste. Entonces arriba va cómo te fue (la tarjeta de la sesión) y aquí, qué viene mañana.
    ``ran``: la salida que muestra esa tarjeta, si está abierta: lo que ya dice allá no se repite aquí. ``told``: la frase de su portada.
    ``middle``: la tarjeta de ayer, si no salió lo que pedía tu plan: va justo después de lo que toca hoy."""
    if race and carrera_vista.race_near(race, race.today):
        gym_plan, routine = "", None  # las pesas esperan; en Gimnasio siguen todas
    gym_line = "" if done else hoy.also(routine, gym_plan)
    hero = carrera_vista.hero(race, in_app, gym_line) if race else ""  # hoy toca correr: eso es lo primero
    below = ""
    if race:
        asked = bool(race.change and ran and ran.lesson and ran.lesson.change == race.change.id)
        below = ("" if ran and (ran.asked or ran.lesson) else carrera_vista.finished(race, told)) + ("" if asked and in_app else carrera_vista.notice(race, in_app))
    planned = bool(race and race.now and not race.over)
    off = ""
    if not done and not planned:
        off = carrera_vista.rest(race, gym_line) if race and routine is None else ""
        hero = f"{off or hoy.gym_card(a, r, routine, gym_plan)}{hero}"
    found = {x.key: x for x in r.answers if x.key != "carrera" or x.figures}  # sin carrera marcada no hay nada que decir
    muscles = found.pop("musculos", None)
    tomorrow = muscles is not None and "mañana" in muscles.question
    if muscles and race and carrera_vista.race_near(race, race.today + timedelta(days=int(tomorrow))):
        muscles = None
    coming = []
    if muscles:
        coming.append(_muscle_bars(muscles, a, tabs, "Te conviene entrenar" if tomorrow and done else muscles.label
                                   + (" mañana" if tomorrow else " hoy")))
    if done and done.rest:
        rest = done.rest.removeprefix("Deja descansar ").rstrip(".").replace("; ", ", ")
        coming.append(_row("Deja descansar", rest[:1].upper() + rest[1:]))
    drawn = _number_cards(a, found, tabs, race, built) if a is not None else {}
    cards = "".join(drawn[k] for k in SEEN if k in drawn)
    listed = [_answer_row(found[k], tabs) for k in (*(k for k in SEEN if k not in drawn), *LISTED) if k in found]
    if race and not race.over and not planned and not off and race.coming and "correr" in tabs:
        ahead = race.coming.session
        when = race.hours.get(ahead.id)
        listed.insert(0, _row("Tu próxima salida", f"{fmt_long(ahead.date).rsplit(' de ', 1)[0]}: {carrera_vista.plain_name(ahead.name)}",
                              note=mejor_hora.short(when), attrs=" data-mh-short",
                              inside=f"<p>{_esc(carrera.WHY.get(ahead.kind, ''))}</p>{mejor_hora.piece(when)}{_more('correr', tabs, 'Tu plan de carrera')}"))
    title = "Para mañana" if tomorrow and done else ""
    return (f"{hero}{middle}{below}{_odd_box(r)}" + (_rows(title, coming) if coming else "")
            + (f"<div class='glances' data-glances><h3>Cómo estás <small>últimas 6 semanas</small></h3>{cards}</div>" if cards else "")
            + (_rows("", listed) if listed else ""))


def _rows(title: str, rows: Sequence[str]) -> str:
    return f"<section class='card state'>{f'<h3>{title}</h3>' if title else ''}{''.join(rows)}</section>" if rows else ""


SICK_HINT = "Respiración o temperatura altas junto con un cambio en la VFC o el pulso: a veces es el comienzo de un resfrío. Fíjate si tienes molestias."


def _why(found: causas.Why | None) -> str:
    """A qué se puede deber: primero lo que se ve en tus datos y después lo que el reloj no puede saber."""
    if found is None or not (found.seen or found.unseen):
        return ""
    seen = (f"<p><b>En tus datos</b> no se ve la causa: {_esc(found.nothing)}</p>" if found.nothing else
            f"<p><b>En tus datos:</b> {_esc(found.seen[0])}.</p>" if len(found.seen) == 1 else
            f"<p><b>En tus datos:</b></p><ul>{''.join(f'<li>{_esc(x)}</li>' for x in found.seen)}</ul>" if found.seen else "")
    unseen = f"<p><b>Lo que el reloj no sabe:</b> {_esc(found.unknown)}.</p>" if found.unseen else ""
    sick = f"<p>{SICK_HINT}</p>" if found.sick else ""
    return f"<div class='rg-why'><h4>A qué se puede deber</h4>{seen}{unseen}{sick}</div>"


def _why_open(found: causas.Why | None) -> str:
    """Lo mismo que ``_why``, entero y en viñetas: va a la vista bajo el aviso de Recuperación, sin nada que tocar."""
    if found is None or not (found.seen or found.unseen):
        return ""
    points = [f"{_esc(x[:1].upper() + x[1:])}." for x in found.seen]
    if found.nothing:
        points.append(f"<b>En tus datos</b> no se ve la causa: {_esc(found.nothing)}")
    doubts = [x.removeprefix("si ") for x in found.unseen if not (found.sick and "resfriando" in x)]  # del resfrío ya habla SICK_HINT
    if doubts:
        points.append(f"<b>El reloj no sabe</b> si {_esc(' o '.join([', '.join(doubts[:-1]), doubts[-1]] if len(doubts) > 1 else doubts))}.")
    if found.sick:
        points.append(SICK_HINT)
    return f"<ul class='rg-may'>{''.join(f'<li>{x}</li>' for x in points)}</ul>"


def _odd_box(r: coach.Reading) -> str:
    """El aviso de «algo raro en tu cuerpo»: solo aparece cuando 3 señales o más se salen a la vez."""
    if r.odd is None:
        return ""
    when = senales.when(r.odd, r.day)
    return (f"<aside class='odd' role='note'><h3>{_swatch(4)}Algo cambió en tu cuerpo</h3>"
            f"<p>{when.capitalize()}, {_esc(senales.reasons(r.odd))}.</p>"
            + (_why(r.why) or "<p>Suele pasar por poco sueño, alcohol, calor, estrés o un entrenamiento muy duro; a veces, porque te estás "
               "resfriando.</p>") +
            "<p><b>Qué hacer:</b> entrena suave o descansa hasta que vuelvan a lo tuyo. Si además te sientes mal, "
            "consulta. Es un aviso de tu reloj, no un diagnóstico.</p></aside>")


def _week_panel(w: semana.Week, index: int, today: date, shown: Shown = ()) -> str:
    facts = "".join(f"<div><dt>{_esc(f.label)}</dt><dd>{_esc(f.value)}<small>{_esc(f.usual)}</small></dd></div>"
                    for f in w.facts)

    def block(css: str, title: str, lines: Sequence[str], empty: str) -> str:
        items = "".join(_with_face(x, shown) for x in lines) if lines else f"<li class='none'>{empty}</li>"
        return f"<section class='wk-{css}'><h4>{title}</h4><ul>{items}</ul></section>"

    records = [*w.records, *([f"y {w.more_records} más"] if w.more_records else [])]
    again = " <span class='muted'>Es el mismo consejo de la semana anterior: sigue siendo lo que más te ayudaría.</span>"
    return (f"<div class='wk-panel' data-week='{index}' data-week-label='{_esc(_week_label(w, today))}'"
            f"{' hidden' if index else ''}><dl class='wk-facts'>{facts}</dl><div class='wk-blocks'>"
            + block("better", "Mejoró", w.better, "Nada cambió lo suficiente para destacarlo.")
            + block("missing", "Faltó", w.missing, "Nada importante.")
            + block("records", "Récords", records, "Ninguno esta semana.")
            + f"</div><p class='wk-advice'><b>Un solo consejo:</b> {_esc(w.advice)}{again if w.repeated else ''}</p></div>")


def _week_label(w: semana.Week, today: date) -> str:
    start = str(w.start.day) if w.start.month == w.end.month else fmt_short(w.start, w.end)
    return f"{start} al {fmt_short(w.end, today)}" + (" (hasta hoy)" if w.open else "")


def _fold(css: str, anchor: str, label: str, value: str, inside: str, *, scale: int | None = None, note: str = "", under: str = "") -> str:
    """Una tarjeta cerrada, con lo esencial en un renglón. Se abre al tocarla. ``under``: algo más que se ve bajo ese renglón mientras está cerrada."""
    return (f"<details class='card fold {css}' id='{anchor}'><summary>{_swatch(scale)}<span class='row-said'><small>{_esc(label)}</small>"
            f"<b>{_esc(value)}</b>{f'<em>{_esc(note)}</em>' if note else ''}{under}</span></summary>{inside}</details>")


def _week_card(a: Analysis) -> str:
    """Tu semana: a la vista, su único consejo; al abrirla, qué mejoró, qué faltó y los récords. Con las flechas se ven las anteriores."""
    weeks = semana.weeks(a)
    if not weeks:
        return ""
    panels = "".join(_week_panel(w, i, a.today.date, gym.shown(a.gym)) for i, w in enumerate(weeks))
    nav = (f"<div class='wk-nav' data-week-nav hidden><button type='button' class='db-btn' data-week-step='1' "
           f"aria-label='Semana anterior'>{ICONS['prev']}</button><button type='button' class='db-btn' data-week-step='-1' "
           f"aria-label='Semana siguiente' disabled>{ICONS['next']}</button></div>" if len(weeks) > 1 else "")
    inside = (f"<div class='fold-in'><div class='wk-head'><p class='sub muted' data-week-title aria-live='polite'>"
              f"{_esc(_week_label(weeks[0], a.today.date))}</p>{nav}</div>{panels}</div>")
    return _fold("week-card", "tu-semana", "Tu semana", weeks[0].advice.split(". ")[0].rstrip("."), inside)


UNITS = re.compile(r"(\d) (kg|km|min|lpm|series|repeticiones)\b")


def _tight(text: str) -> str:
    """Que una cifra no quede en una línea y su unidad en la siguiente."""
    return UNITS.sub("\\1\u00a0\\2", text)


EX_TONES = {"mejor": "bien", "igual": "igual", "nuevo": "hoy", "menos": "ojo"}


def _ex_tile(e: entreno.Exercise, name: str, key: str, today: date, pictures: dict[str, str]) -> str:
    """Un ejercicio de la sesión: su imagen y qué cambió desde la vez anterior. Al tocarla se abre, ahí mismo, lo que hiciste, lo de antes y lo que viene."""
    def sets(text: str) -> str:
        return "".join("<span>" + re.sub(r" (@[\d,]+)", r" <small>\1</small>", _esc(x)) + "</span>" for x in text.split(" · "))

    before = ""
    if e.before and e.before_day:
        where = f" en {_esc(e.before_at)}" if e.before_at else f", en {_esc(e.before_in)}" if e.before_in else ""
        before = f"<h5>Antes <small>{fmt_short(e.before_day, today)}{where}</small></h5><p class='tx-sets'>{sets(e.before)}</p>"
    goal = f"<p>Tocaba {_esc(e.goal)}{' <b class=tr-ok>✓ Lo lograste</b>' if e.reached else ''}</p>" if e.goal else ""
    instead = (f"<h5>En vez de</h5><ul class='ex-named'><li>{_face(gym.safe_image(pictures.get(gym.plain(e.instead) or e.instead)))}<span>{_esc(e.instead)}</span></li></ul>" if e.instead else "")
    ahead = f"<p class='tx-next'>La próxima vez <b>{_esc(_tight(e.next))}</b></p>" if e.next else ""
    return (f"<button type='button' class='tx-tile t-{EX_TONES[e.tag]}' data-ex-open aria-expanded='false' aria-controls='{key}'>"
            f"{_face(gym.safe_image(pictures.get(gym.plain(e.name) or e.name)))}<em>{_esc(_tight(columnas.short_change(e)))}</em><b>{_esc(name)}</b></button>"
            f"<div class='tx-open t-{EX_TONES[e.tag]}' id='{key}' hidden><h4>{_esc(e.name)}</h4><p class='tx-change'>{_esc(e.change)}</p>"
            f"<h5>Esta vez</h5><p class='tx-sets'>{sets(e.done)}</p>{before}{instead}{goal}{ahead}</div>")


def _ex_tiles(r: entreno.Review, index: int, today: date, pictures: dict[str, str]) -> str:
    """Los ejercicios de la sesión con sus imágenes, en el orden en que los hiciste."""
    names = [columnas.bare(e.name) for e in r.exercises]
    tiles = "".join(_ex_tile(e, e.name if names.count(short) > 1 else short, f"ej-{index}-{n}", today, pictures)
                    for n, (e, short) in enumerate(zip(r.exercises, names)))
    return f"<div class='tx-grid'{' data-four' if len(names) == 4 else ''}>{tiles}</div>"


def _ex_strip(r: entreno.Review, pictures: dict[str, str]) -> str:
    """Las imágenes de tu última sesión en su renglón cerrado, con el color de cómo te fue en cada una."""
    shown = r.exercises if len(r.exercises) <= STRIP else r.exercises[:STRIP - 1]
    left = len(r.exercises) - len(shown)
    faces = "".join(f"<span class='t-{EX_TONES[e.tag]}'>{_face(gym.safe_image(pictures.get(gym.plain(e.name) or e.name)))}</span>" for e in shown)
    return f"<span class='tx-strip' aria-hidden='true'>{faces}{f'<b>+{left}</b>' if left else ''}</span>" if faces else ""


def _zone_bars(zones: Sequence[float]) -> str:
    total = sum(zones)
    rows = "".join(
        f"<li><span>Zona {i}</span><span class='tr-bar' aria-hidden='true'><i style='width:{z / total * 100:.0f}%'></i></span>"
        f"<b>{fmt(z / 60, 0)} min</b><small>{fmt(z / total * 100, 0)}%</small></li>" for i, z in enumerate(zones, 1))
    return f"<h4>Tiempo en cada zona de pulso</h4><ul class='tr-zones'>{rows}</ul>"


def _split_table(splits: Sequence[Split]) -> str:
    """Kilómetro a kilómetro, sin las pausas, como en las columnas. El último puede ser una parte: su ritmo también va en min/km."""
    rows, done = [], 0.0
    climbs = any(s.climb is not None for s in splits)
    for s in splits:
        length = s.km - done
        done = s.km
        label = fmt(s.km, 0) if abs(length - 1) < 0.01 else f"{fmt(s.km, 2)}"
        rows.append(f"<tr><td>{label}</td><td>{kilometros.clock(kilometros.moving_s(s) / length)}</td><td>{fmt(s.hr, 0)}</td>"
                    + (f"<td>{fmt(s.climb, 0, signed=True)} m</td>" if climbs else "") + "</tr>")
    return ("<h4>Kilómetro a kilómetro</h4><div class='table-wrap'><table class='tr-splits'><thead><tr><th>Km</th>"
            f"<th>Ritmo</th><th>Pulso</th>{'<th>Desnivel</th>' if climbs else ''}</tr></thead><tbody>{''.join(rows)}</tbody>"
            "</table></div>")


CARD_ICONS = {
    "win": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 4h8v5a4 4 0 0 1-8 0zM8 5H4.5c0 3 1.2 4.5 3.5 5M16 5h3.5c0 3-1.2 4.5-3.5 5M12 13v4M8.5 20h7M10 17h4"/></svg>',
    "tip": kilometros.TIP_ICON,
}
MOODS = {"gimnasio": ("bien", "bien", "azul"), "cardio": ("bien", "bien", "ojo"), "correr": ("bien", "bien", "ojo")}
MOVES_SHOWN = 5
STRIP = 6  # imágenes que caben en el renglón cerrado


def _mood(r: entreno.Review) -> str:
    """El color de la portada: verde si salió bien, ámbar si hay algo que mirar y azul si no hay nada que calificar."""
    if r.kind == "fuerza" or (r.kind == "cardio" and not r.zones):
        return "azul"
    return MOODS[r.kind][r.scale] if r.scale < 3 else "ojo"


def _session_title(title: str) -> str:
    """El nombre sin el código que le ponen Garmin Coach y los planes: «07 · Suave (30') · Remo» → «Suave · Remo»."""
    short = re.sub(r"^(?:Pulsar\s+|S?\d{1,2}(?: (?:Lun|Mar|Mié|Jue|Vie|Sáb|Dom))?\s*[·•-]\s+)", "", title)
    return re.sub(r"\s*\(\d+['’′]?\)", "", short).strip() or title


def _columns(chart: columnas.Chart) -> str:
    """Las columnas. Lo que bajó cuelga de la línea, y la meta es una línea punteada."""
    low = any(b.height < 0 for b in chart.bars)
    cells = [f"<u class='tc-band' style='--h:{chart.band[1]:.3f};--d:{chart.band[1] - chart.band[0]:.3f}'></u>"] if chart.band else []
    for at, b in enumerate(chart.bars, 1):
        value = f"<b>{_esc(b.value)}</b>" if b.value else ""
        bar, css = f"<i style='--h:{abs(b.height):.3f}'></i>" if b.height else "", f"t-{b.tone}{' is-now' if b.now else ''}"
        cells.append(f"<div class='tc-{'up' if b.height >= 0 else 'low'} {css}' style='--c:{at}'>{value + bar if b.height >= 0 else bar + value}</div>"
                     f"<span class='{css}' style='--c:{at}'>{_esc(b.label)}</span>")
    goal = ""
    if chart.goal is not None:
        # el cartel de la meta va donde no tape el número de una columna
        clash = [chart.goal - 0.18 < b.height < chart.goal + 0.14 for b in (chart.bars[-1], chart.bars[0])]
        goal = f"<u class='tc-goal{' is-left' if clash[0] and not clash[1] else ''}' style='--h:{chart.goal:.3f}'><em>{_esc(chart.goal_said)}</em></u>"
    said = f"{chart.title}. " + "; ".join(b.said for b in chart.bars) + "".join(f". {x}" for x in (chart.goal_said, chart.note) if x)
    return (f"<div class='tc-cols tc-{chart.kind}{' has-low' if low else ''}' role='img' aria-label='{_esc(said)}' style='--n:{len(chart.bars)}'>"
            f"{''.join(cells)}{goal}</div>")


# Trazos simples en un cuadro de 24: por qué pudo pasar y qué hacer (leccion.Point.icon)
POINT_ICONS = {
    "sueno": "M20 14A8 8 0 1 1 10 4a7 7 0 0 0 10 10Z", "resfrio": "M14 14V5a2 2 0 1 0-4 0v9a4 4 0 1 0 4 0ZM12 9v7",
    "calor": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
    "ritmo": "M4 16a8 8 0 1 1 16 0M12 16l4-5M12 4v2", "carga": "M4 8h13v8H4zM20 11v2M7 11v2", "cuerpo": "M3 12h4l3-7 4 14 3-7h4",
    "pausa": "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", "duda": "M9 9a3 3 0 1 1 4 2.8c-.8.4-1 1-1 1.7M12 17.5v.1", "no": "M6 6l12 12M18 6 6 18",
    "sigue": "M5 12h14m-5-5 5 5-5 5", "meta": "M5 21V4M5 5h11l-2.5 4L16 13H5", "ajuste": "M4 7h9M17 7h3M15 5v4M4 17h3M11 17h9M9 15v4",
}


def _points(points: Sequence[leccion.Point]) -> str:
    return "<ul>" + "".join(f"<li><svg viewBox='0 0 24 24' aria-hidden='true'><path d='{POINT_ICONS[p.icon]}'/></svg><span>{_esc(_tight(p.text))}</span></li>" for p in points) + "</ul>"


def _lesson(x: leccion.Lesson, in_app: bool) -> str:
    """Lo que no salió: por qué pudo pasar y qué hacer. Todo a la vista; si conviene bajar un ritmo, el botón va aquí mismo."""
    button = (f"<button type='button' class='tc-yes' data-race-answer='{_esc(x.change)}' data-race-accept='1'><span class='label'>{_esc(x.button)}</span></button><p class='tc-what'>{_esc(x.note)}</p>"
              f"<button type='button' class='tc-not' data-race-answer='{_esc(x.change)}'><span class='label'>Dejarlo como está</span></button>") if x.change and in_app else ""
    if x.undo and in_app:
        button = "<button type='button' class='tc-not' data-race-pace-undo><span class='label'>Volver al ritmo de antes</span></button>"
    return (f"<section class='tc-why'><h4>Por qué pudo pasar</h4>{_points(x.why)}</section>"
            f"<section class='tc-tip tc-do'><div><h4>{'Qué hacemos ahora' if len(x.do) > 1 else 'La próxima vez'}</h4>{_points(x.do)}{button}</div></section>")


def _rep_strip(chart: columnas.Chart | None) -> str:
    """Las series de tu última sesión en su renglón cerrado, con el color de cómo te fue en cada una."""
    if chart is None or chart.kind != "series" or len(chart.bars) > 6:
        return ""
    return "<span class='tx-reps' aria-hidden='true'>" + "".join(f"<b class='t-{b.tone}'>{_esc(b.value)}</b>" for b in chart.bars) + "</span>"


def _ahead(r: entreno.Review, today: date, tip: str, pictures: dict[str, str]) -> str:
    """«La próxima vez»: los pesos que cambian o el consejo. El día que entrenaste, qué dejar descansar va aparte, en «Para mañana»."""
    def without_rest(text: str) -> str:
        return text.replace(r.rest, "").strip() if r.rest and r.day == today else text

    if r.moves:
        names = [columnas.bare(m.exercise) for m in r.moves]
        rows = "".join(f"<li>{_face(gym.safe_image(pictures.get(gym.plain(m.exercise) or m.exercise)))}<span>{_esc(m.exercise if names.count(short) > 1 else short)}</span>"
                       f"<em class='km-say'>{'Sube' if m.way == 'sube' else 'Baja'} a</em><i aria-hidden='true'>{'↑' if m.way == 'sube' else '↓'}</i><b>{_esc(_tight(m.weight))}</b></li>"
                       for m, short in list(zip(r.moves, names))[:MOVES_SHOWN])
        more, tail = len(r.moves) - MOVES_SHOWN, without_rest(r.tail)
        said = " ".join(x for x in (f"Y {more} más: están en el detalle." if more > 0 else "", tail) if x)
        inside = f"<ul>{rows}</ul>" + (f"<p class='tc-tail'>{_esc(_tight(said))}</p>" if said else "")
    else:
        lines = [x for x in (tip, without_rest(r.next)) if x]
        inside = "".join(f"<p>{_esc(_tight(x))}</p>" for x in lines)
    return f"<div class='tc-tip'>{'' if r.moves else CARD_ICONS['tip']}<div><h4>La próxima vez</h4>{inside}</div></div>" if inside else ""


def _training_panel(r: entreno.Review, index: int, siblings: Sequence[tuple[int, entreno.Review]], today: date,
                    pictures: dict[str, str], chart: columnas.Chart | None = None, tip: str = "", in_app: bool = False, run: kilometros.Run | None = None, pain: str = "") -> str:
    """Una sesión: la portada con sus ejercicios (o su dibujo), el récord y la próxima vez a la vista; todo lo demás, al abrir el detalle."""
    compared = any(e.tag != "nuevo" for e in r.exercises)
    advice = tip or (r.improve if r.kind != "gimnasio" else "")
    facts = "".join(f"<div><dt>{_esc(f.label)}</dt><dd>{_esc(f.value)}<small>{_esc(f.note)}</small></dd></div>" for f in r.facts)
    shown = sorted(((e.name, gym.safe_image(pictures.get(gym.plain(e.name) or e.name))) for e in r.exercises), key=lambda x: -len(x[0]))
    lines = "".join(f"<li class='tr-{css}'><b>{title}</b>{f'<div>{face}<span>{_esc(_tight(said))}</span></div>' if (face := _seen(said, shown)) else f'<span>{_esc(_tight(said))}</span>'}</li>" for css, title, said in (
        ("best", "Lo mejor", r.best), ("improve", "Para mejorar", r.improve if r.improve != advice else "")) if said)
    drawing = curva.draw(run, brief=True) if run is not None else ""  # el mismo de «Por km»: una salida se ve igual en toda la app
    front = r.lesson.said if r.lesson else r.text if drawing else chart.title if chart else r.text
    inside = [f"<p class='tr-text'>{_esc(_tight(r.text))}</p>"] if r.text and (chart or compared) and not (drawing and front == r.text) else []
    inside += [f"<ul class='tr-lines'>{lines}</ul>"] if lines else []
    if r.skipped:
        left = "".join(f"<li>{_face(gym.safe_image(pictures.get(gym.plain(x) or x)))}<span>{_esc(x)}</span></li>" for x in r.skipped)
        inside.append(f"<h4>Esta vez no hiciste</h4><ul class='ex-named'>{left}</ul>")
    if r.muscles:
        said = " · ".join(f"{gym.GROUP_LABELS[k]} {_number(v)}" for k, v in r.muscles)
        inside.append(f"<h4>Series duras por músculo</h4><p>{_esc(said)}</p>")
    if drawing and run is not None and run.trace is not None and (reps := huella.numbers(run.trace, fold=False)):
        inside.append(f"<h4>{'Serie por serie' if run.trace.each == 'Serie' else 'Tramo por tramo'}</h4>{reps}")
    if r.splits:
        inside.append(_split_table(r.splits))
    if facts:
        inside.append(f"<h4>Los números</h4><dl class='wk-facts'>{facts}</dl>")
    if r.zones:
        inside.append(_zone_bars(r.zones))
    day, name = entreno.day_label(r.day, today), _session_title(r.title)
    tabs = "".join(f"<button type='button' data-training-to='{i}' aria-pressed='{'true' if i == index else 'false'}'>{_esc(columnas.bare(_session_title(s.title)))}</button>"
                   for i, s in sorted([(index, r), *siblings], key=lambda x: x[1].end)) if siblings else ""
    stats = "".join(f"<div><dt>{_esc(s.label)}</dt><dd>{_esc(s.value)}{f'<small> {_esc(s.note)}</small>' if s.note else ''}</dd></div>" for s in r.stats)
    more = "Ver kilómetro por kilómetro" if r.splits and (chart is None or chart.kind in ("km", "series")) else "Ver todos los datos"
    win = (f"<div class='tc-win'>{_seen(r.record.label, shown)}{CARD_ICONS['win']}<p><span>{_esc(r.record.label)}</span><b>{_esc(r.record.value)}</b> <small>{_esc(r.record.note)}</small></p></div>"
           if r.record else "")
    if r.exercises:
        hero = (f"<p class='tc-sub'>{'Contra la vez anterior' if compared else _esc(_tight(r.text))}</p>{_ex_tiles(r, index, today, pictures)}"
                "<p class='tx-hint'>Toca un ejercicio para ver sus series</p>")
    else:
        note = "" if drawing or not chart else chart.note or (chart.title if r.lesson else "")
        hero = (f"<p class='tc-sub'>{_esc(_tight(front))}</p>" if front else "") + (drawing or (_columns(chart) if chart else "")) + (f"<p class='tc-note'>{_esc(note)}</p>" if note else "")
    return (f"<div class='tr-panel' data-training='{index}' data-training-label='{_esc(day)} · {_esc(name)}'{' hidden' if index else ''}>"
            + (f"<div class='tc-tabs' role='group' aria-label='Lo que hiciste ese día' data-training-same hidden>{tabs}</div>" if tabs else "")
            + f"<section class='tc-hero m-{_mood(r)}'><p class='tr-headline'>{_esc(r.headline)}</p>"
            + f"{hero}<dl class='tc-stats'>{stats}</dl>{calor.strip(r.air)}</section>{pain}{win}{_lesson(r.lesson, in_app) if r.lesson else _ahead(r, today, advice, pictures)}"
            + f"<details class='tr-more'><summary>{more}</summary><div class='tr-inside'>{''.join(inside)}</div></details></div>")


def _still_open(last: entreno.Review, today: date) -> bool:
    """Si ayer no salió lo que pedía tu plan, al día siguiente sigue abierta: hay algo que decidir y casi nadie mira la app apenas termina."""
    return last.lesson is not None and last.day == today - timedelta(days=1)


def _pains(a: Analysis) -> dict[str, dict[str, str]]:
    x = molestia.current(a)
    return {"gimnasio": molestia.by_day(x, molestia.sessions(a, x), a.today.date) if x else {}, "correr": trote.by_day(a)}


def _training_card(found: Sequence[entreno.Review], today: date, pictures: dict[str, str], charts: dict[str, columnas.Chart] | None = None,
                   tips: dict[str, str] | None = None, runs: Sequence[kilometros.Run] = (), *, in_app: bool = False, pains: Mapping[str, Mapping[str, str]] | None = None) -> str:
    """Cómo te fue en tu último entrenamiento. Si fue hoy, va abierta y primero; si no, cerrada y en un renglón (_still_open). Con las flechas se ven
    los anteriores. ``charts`` y ``tips``: las columnas (columnas.py) y el consejo de «Por km» de cada sesión, por su clave. ``runs``: tus salidas a
    fondo, que llevan su curva o su huella (curva.py) en vez de columnas. ``pains``: cuánto molestó la zona que cuidas, por tipo de sesión y día."""
    if not found:
        return ""
    last, fresh = found[0], found[0].day == today or _still_open(found[0], today)
    deep = {str(x.activity_id): x for x in runs}
    panels = "".join(_training_panel(r, i, [(j, s) for j, s in enumerate(found) if s.day == r.day and j != i], today, pictures,
                                     (charts or {}).get(r.key), (tips or {}).get(r.key, ""), in_app, deep.get(r.key), (pains or {}).get(r.kind, {}).get(r.day.isoformat(), "")) for i, r in enumerate(found))
    nav = (f"<div class='wk-nav' data-training-nav hidden><button type='button' class='db-btn' data-training-step='1' "
           f"aria-label='Entrenamiento anterior'>{ICONS['prev']}</button><button type='button' class='db-btn' "
           f"data-training-step='-1' aria-label='Entrenamiento siguiente' disabled>{ICONS['next']}</button></div>"
           if len(found) > 1 else "")
    inside = (f"<div class='wk-head'><div><h2 id='entreno-titulo'>Cómo te fue</h2><p class='sub muted' data-training-title aria-live='polite'>"
              f"{_esc(entreno.day_label(last.day, today))} · {_esc(_session_title(last.title))}</p></div>{nav}</div>{panels}")
    if not fresh:
        return _fold("training-card", "ultimo-entreno", f"Tu última sesión · {entreno.day_label(last.day, today)}", last.headline,
                     f"<div class='fold-in'>{inside}</div>", scale=last.scale, note=_session_title(last.title),
                     under=_ex_strip(last, pictures) or _rep_strip((charts or {}).get(last.key)))
    return f"<section class='card training-card' id='ultimo-entreno' aria-labelledby='entreno-titulo'>{inside}</section>"


def _howto(in_app: bool, who: insights.Focus, with_gym: bool) -> str:
    races = ("Márcala en «Carreras» (en el teléfono, la bandera de arriba)" if in_app
             else 'Márcala con <code>.\\pulsar.cmd carrera AAAA-MM-DD "Nombre"</code>')
    update = ("aprieta «Actualizar» después de entrenar" if in_app
              else "corre <code>.\\pulsar.cmd sync</code> después de entrenar")
    # a quien no usa Hevy no se le nombra en ninguna parte de la página
    lifting = """
<li><b>Si vas al gimnasio.</b> Pulsar cuenta tu esfuerzo real (las series, el peso y el RPE que anotas en Hevy) y no solo tu
pulso, que en las pesas sube poco. Te dice qué músculos conviene entrenar hoy; la rutina la eliges tú.</li>""" if with_gym else ""
    long_run = (f"""
<li><b>Antes de una salida larga.</b> Mira «{coach.LABELS['distancia']}»: no corras de una vez más de un 10% por sobre tu
salida más larga del último mes, o más de medio kilómetro si es de menos de 5.</li>""" if who.runner else "")
    return f"""
<section class="card howto" id="como-usar">
<h2>Cómo sacarle provecho</h2>
<ol>
<li><b>Cada día, 10 segundos.</b> Lee la frase de arriba: te dice si hoy toca entrenar fuerte, suave o
descansar. Debajo, cada renglón dice cómo está una cosa; tócalo y verás el porqué.</li>
<li><b>Después de entrenar.</b> «Cómo te fue» te muestra cómo estuvo la sesión (en el gimnasio, con la imagen de cada ejercicio), tu récord si lo hubo y qué hacer la próxima vez. Con las
flechas ves tus entrenamientos anteriores y al abrir el detalle están todos los datos.</li>
<li><b>El detalle, en las pestañas.</b> Gimnasio, Recuperación y las demás tienen sus propios números y gráficos. Los
renglones de Hoy cambian según lo que más entrenas.</li>{long_run}
<li><b>Cada semana.</b> Lee «Tu semana»: qué mejoró, qué faltó, tus récords y un solo consejo. Con las flechas ves las
anteriores. Y mira «{coach.LABELS['entrenamiento']}»: sube la carga de a poco y cada 3 o 4 semanas haz una semana más
suave.</li>
<li><b>Para revisar un día.</b> En las tarjetas de Hoy, desliza el dedo sobre el gráfico: el número pasa a ser el de ese día y al soltar vuelve al de hoy. En los demás
gráficos, toca o desliza el dedo, o elige la fecha en la barra: verás todo lo de ese día. Con <span class="kbd">⤢</span> abres un gráfico en grande y haces zoom con dos dedos.</li>
<li><b>Antes de una carrera.</b> {races} (sirve para fechas futuras): Pulsar te dice cuándo empezar a bajar la carga
y con qué frescura llegarías.</li>{lifting}
<li><b>Para que sea preciso.</b> Usa el reloj también para dormir y {update}.</li>
</ol>
<p>Cada gráfico tiene su explicación en <span class="kbd">i</span>. No necesitas entenderlos todos para usar Pulsar.</p>
<button type="button" class="pill" data-howto-close>Entendido</button>
</section>"""


def _sleep_card(a: Analysis) -> tuple[str, str, str]:
    """El sueño que te falta esta semana, en corto y explicado: información de fondo, que no cambia el consejo de hoy."""
    debt = insights.sleep_debt(a)
    if debt is None:
        return "", "", ""
    x = coach.sleep(debt)
    return x.question, x.verdict, (f"<div class='sleep-week'><p class='big'>{_esc(x.verdict)}</p><p>{_esc(x.text)}</p><p class='fine'>Es el promedio de tus últimas "
                                   f"{debt.nights} noches y no cambia lo que te digo en Hoy: eso depende de cómo dormiste anoche.</p></div>")


# ------------------------------------------------------------------ explorar los días


def _legend(chart: charts.Chart) -> str:
    items = []
    for i, entry in enumerate(chart.legend):
        mark = "" if entry["m"] == "none" else (
            f"<i class='mk mk-{entry['m']}' style='{_colors(entry['c'])}' aria-hidden='true'></i>")
        body = f"{mark}<span class='lg-t'>{_esc(entry['t'])}</span> <b class='lg-v' data-v>—</b>"
        if "i" in entry:
            items.append(f"<button type='button' class='lg' data-lg='{i}' aria-pressed='true'>{body}</button>")
        else:
            items.append(f"<span class='lg' data-lg='{i}'>{body}</span>")
    return f"<div class='legend' data-legend>{''.join(items)}</div>" if items else ""


def _chart_card(chart: charts.Chart) -> str:
    zoom = (f"<button type='button' class='icon-btn' data-zoom='{chart.id}' aria-label='Ampliar «{_esc(chart.title)}»'>"
            f"{ICONS['zoom']}</button>") if chart.time else ""
    height = chart.layout.get("height")
    # el alto del gráfico queda reservado antes de dibujarlo: la página no salta cuando aparece
    reserve = f" style='min-height:{int(height)}px'" if height else ""
    return f"""<section class="card chart" data-chart="{chart.id}" aria-labelledby="{chart.id}-t">
<header class="chart-head"><div class="chart-titles"><h3 id="{chart.id}-t">{_esc(chart.title)}</h3>
<p>{_esc(chart.sub)}</p></div><div class="chart-tools">
<button type="button" class="icon-btn" data-info="{chart.id}-i" aria-expanded="false" aria-label="Qué muestra «{_esc(chart.title)}»">{ICONS['info']}</button>{zoom}</div></header>
<p class="chart-info" id="{chart.id}-i" hidden>{_esc(chart.info)}</p>
{_legend(chart)}
<div class="chart-plot{' scrub' if chart.time else ''}" id="{chart.id}"{reserve} role="img" aria-label="Gráfico: {_esc(chart.title)}"></div>
</section>"""


def _day_panel(a: Analysis) -> str:
    first, last = a.days[0].date.isoformat(), a.days[-1].date.isoformat()
    return f"""<aside class="day-panel" aria-label="El día elegido">
<div class="daybar" data-daybar>
<button type="button" class="db-btn" data-step="-1" aria-label="Día anterior">{ICONS['prev']}</button>
<div class="db-date"><span class="db-dot" data-day-dot aria-hidden="true"></span>
<span class="db-text"><b data-day-label>Hoy</b><small data-day-sub>{fmt_date(a.today.date)}</small></span>
<input type="date" class="db-input" data-day-input min="{first}" max="{last}" value="{last}" aria-label="Elegir una fecha"></div>
<button type="button" class="db-btn" data-step="1" aria-label="Día siguiente">{ICONS['next']}</button>
<button type="button" class="db-pill" data-day-today hidden>Hoy</button>
<button type="button" class="db-pill db-open" data-day-open>{ICONS['day']}<span>Ver día</span></button>
</div>
<article class="card day-card" data-day-card aria-live="polite"><p class="muted">Elige un día.</p></article>
</aside>"""


def _periods(a: Analysis) -> str:
    """El período de los gráficos. Va en cada pestaña, arriba de su primer gráfico; todos se mueven juntos."""
    span = len(a.days)
    options = [(days, label) for days, label in ((30, "1 mes"), (91, "3 meses"), (182, "6 meses"), (365, "1 año"))
               if days < span]
    start = 182 if any(days == 182 for days, _ in options) else 0  # al abrir, a lo más 6 meses (graficos.js)
    buttons = "".join(f"<button type='button' data-range='{days}' aria-pressed='{str(days == start).lower()}'>"
                      f"{label}</button>" for days, label in options)
    buttons += f"<button type='button' data-range='0' aria-pressed='{str(start == 0).lower()}'>Todo</button>"
    return (f"<div class='explore-bar'><div class='seg' role='group' aria-label='Período de los gráficos'>{buttons}"
            "</div><p class='explore-hint'>Toca o desliza un gráfico para ver ese día · "
            f"<span class='kbd'>⤢</span> para ampliarlo</p></div>")


def _group(title: str, sub: str, inner: str, *, group_id: str = "") -> str:
    attr = f" id='{group_id}'" if group_id else ""
    return (f"<section class='group'{attr}><header class='group-head'><h2>{_esc(title)}</h2>"
            f"<p>{sub}</p></header>{inner}</section>")


HRV_STATES = {"normal": ("Normal", 1), "alta": ("Sobre tu rango", 2), "desequilibrada": ("Desequilibrada", 3),
              "baja": ("Baja", 4), "muy baja": ("Muy baja", 4)}
SLEEP_SCALE = {"excelente": 1, "buena": 1, "regular": 2, "mala": 4}  # la nota de Garmin, con los colores de la página


def _week(text: str, unit: str, state: str, scale: int, bar: str) -> str:
    """El promedio de los últimos 7 días cuando se sale de lo normal, con su propia barra: su rango es más angosto que el de una noche y,
    sin verlo, no se entiende qué está alto o bajo."""
    return (f"<div class='rg-week'><p>Últimos 7 días <b>{text}{f' <small>{unit}</small>' if unit else ''}</b></p>{bar}"
            f"<p class='sub'><span class='chip'>{_swatch(scale)}{_esc(state)}</span></p></div>")


def _hrv_week(rec: insights.Recovery) -> str:
    """La VFC de los últimos 7 días, con el rango de Garmin. Es la que cambia el consejo del día."""
    if rec.hrv_week is None or rec.hrv_state in ("normal", None) or rec.hrv_low is None or rec.hrv_high is None:
        return ""
    state, scale = HRV_STATES[rec.hrv_state]
    low = rec.hrv_state in ("baja", "muy baja")
    return _week(fmt(rec.hrv_week, 0), "ms", state, scale,
                 _range("VFC de los últimos 7 días", rec.hrv_week, rec.hrv_low, rec.hrv_high, _axis(0), bad=-1, out=low))


def _usual_week(s: senales.Signal | None) -> str:
    """Lo mismo para los demás datos, contra tus propias semanas."""
    if s is None or not s.beyond:
        return ""
    text = _hours if s.key == "sleep_h" else s.text
    return _week(text(s.value), {"resting_hr": "lpm", "skin_temp": "°C"}.get(s.key, ""), s.state, 4 if s.out else 2,
                 _range(f"{s.label}, últimos 7 días", s.value, s.low, s.high, text, bad=1 if s.up_is_bad else -1, out=s.out))


def _spark(values: Sequence[float | None]) -> str:
    """La curva chica de una casilla: un punto por mes."""
    found = [(i, v) for i, v in enumerate(values) if v is not None]
    if len(found) < 2:
        return ""
    low, high = min(v for _, v in found), max(v for _, v in found)
    room = (high - low) or 1.0
    step = 100 / max(len(values) - 1, 1)
    points = " ".join(f"{i * step:.1f},{34 - (v - low) / room * 28:.1f}" for i, v in found)
    return (f"<svg class='hl-spark' viewBox='0 0 100 38' preserveAspectRatio='none' aria-hidden='true'><polyline points='{points}' fill='none' "
            "stroke='currentColor' stroke-width='2.2' vector-effect='non-scaling-stroke' stroke-linejoin='round' stroke-linecap='round'/></svg>")


def _health(a: Analysis, in_app: bool) -> str:
    """«Tu salud a largo plazo»: lo que cambia en meses, con su curva del último año."""
    h = salud.health(a)
    if h is None:
        return ""
    tiles = []
    for s in h.series:
        if s.now is None:
            continue
        said = salud.note(s)
        tone = "hl-good" if "· bien" in said else "hl-bad" if "· ojo" in said else ""
        value = f"{s.now:.{s.decimals}f}".replace(".", ",") if s.key != "actividad" else f"{round(s.now)}"
        tiles.append(f"<div class='tile hl-tile hl-{s.key}'><p class='label'>{_esc(s.label)}</p><p class='value'>{value} <small>{_esc(s.unit)}</small></p>"
                     f"<p class='sub {tone}'>{_esc(said.replace(' · bien', '').replace(' · ojo', ''))}</p>{_spark(s.months)}</div>")
    first = h.months[0]
    doctor = ("<button type='button' class='pill hl-doc' data-health-report><span class='label'>Informe para tu médico</span></button>" if in_app else "")
    return (f"<section class='group health' id='salud'><div class='group-head'><h2>Tu salud a largo plazo</h2>"
            "<p>Lo que cambia en meses, no en días. Cada curva es el último año, mes a mes.</p></div>"
            f"<div class='kpis'>{''.join(tiles)}</div><p class='hl-move'>{_esc(salud.activity_line(h))}</p>"
            f"<p class='fine'>Desde el {fmt_short(first, a.today.date)} hasta hoy, con los datos de tu reloj. Son tendencias, no un diagnóstico; de dónde sale cada "
            f"referencia, en «Cómo se calcula».</p>{doctor}</section>{_doctor(a) if in_app else ''}")


def _doctor(a: Analysis) -> str:
    """El informe para tu médico, en su propio diálogo: al imprimir sale solo él."""
    return ("<dialog class='dlg wide doc-report' data-health-doc aria-label='Informe para tu médico'><div class='doc-actions'>"
            "<button type='button' class='cta' data-doc-pdf><span class='label'>Guardar o compartir PDF</span></button>"
            "<button type='button' class='pill' data-doc-print>Imprimir</button><button type='button' class='pill' data-doc-close>Cerrar</button></div>"
            "<p class='fine doc-tip'>En el iPhone se abre la hoja de «Compartir»: elige «Guardar en Archivos» o mándalo por correo o WhatsApp. En el PC se descarga.</p>"
            f"{informe.report(a)}</dialog>")


def _body_windows(body: str, cycle: str) -> str:
    """Recuperación y, en su propia ventana, el ciclo. Sin ciclo, no hay ventanas: todo queda como siempre."""
    return carrera_vista.windows("", {"cuerpo": body, "ciclo": cycle}, name="recuperacion", label="Recuperación") if cycle else body


def _journal(a: Analysis, in_app: bool) -> str:
    """«¿Algo de ayer?», por dentro: anotar es opcional y no pide nada; con unas semanas, dice qué te afecta."""
    day = a.today.date - timedelta(days=1)
    marked = a.journal.get(day.isoformat(), ())
    found = diario.effects(a.journal, a.wellness, a.today.date)
    clear = [e for e in found if e.clear]
    rows = "".join(f"<li class='{'dy-bad' if e.bad else 'dy-ok'}'><b>{_esc(diario.NAMES[e.key])}</b><span>{_esc(e.text())}</span></li>" for e in clear[:4])
    calm = [diario.NAMES[e.key].lower() for e in found if not e.clear]
    learned = ""
    if rows or calm:
        learned = (f"<div class='dy-learn'><h4>Lo que te afecta</h4>{f'<ul>{rows}</ul>' if rows else ''}"
                   + (f"<p class='fine'>Sin diferencia clara en ti: {_esc(join_words(calm))}.</p>" if calm else "")
                   + "<p class='fine'>Compara tus noches anotadas entre sí: es una pista, no una prueba. Puede coincidir con otra cosa, como acostarte tarde.</p></div>")
    elif a.journal:
        count = diario.waiting(a.journal, a.today.date)
        learned = (f"<p class='fine dy-wait'>Llevas {count} {'día anotado' if count == 1 else 'días anotados'}. Con unas noches más con y sin cada cosa, te digo qué "
                   "te afecta a ti.</p>")
    if not in_app:
        return f"<div class='diary'>{learned}</div>" if learned else ""
    chips = "".join(f"<button type='button' class='dy-chip' data-diary-mark='{key}' aria-pressed='{str(key in marked).lower()}'><span aria-hidden='true'>{icon}</span>{_esc(name)}</button>"
                    for key, name, icon in diario.HABITS)
    chips += f"<button type='button' class='dy-chip dy-none' data-diary-mark='{diario.NONE}' aria-pressed='{str(diario.NONE in marked).lower()}'>Nada de esto</button>"
    return (f"<div class='diary' data-diary data-diary-day='{day.isoformat()}'>"
            f"<p class='fine'>Si quieres, marca lo del {WEEKDAYS[day.weekday()]}. Si un día no marcas nada, no pasa nada: solo sirve para saber qué te afecta.</p>"
            f"<div class='dy-chips'>{chips}</div>{learned}</div>")


def _journal_said(a: Analysis) -> str:
    """Lo que marcaste de ayer, en palabras."""
    marked = a.journal.get((a.today.date - timedelta(days=1)).isoformat(), ())
    return "" if not marked else "nada de esto" if diario.NONE in marked else join_words([diario.NAMES[m].lower() for m in marked])


# ------------------------------------------------------------------ recuperación, de un vistazo


# campo, nombre en la pantalla, nombre completo, qué es, unidad y su gráfico
VITALS = (
    ("sleep_h", "Sueño", "Sueño", "", "", "c-sleep"),
    ("hrv", "VFC", "VFC", "variabilidad del pulso, de noche", "ms", "c-hrv"),
    ("resting_hr", "Pulso reposo", "Pulso en reposo", "el más bajo del día", "lpm", "c-rhr"),
    ("breath", "Respiración", "Respiración de noche", "veces que respiras por minuto, durante el sueño", "/min", "c-resp"),
    ("respiration", "Respiración", "Respiración", "promedio del día", "/min", ""),
    ("skin_temp", "Piel", "Temperatura de la piel", "de noche, contra tu nivel de siempre", "°C", "c-temp"),
    ("stress", "Estrés", "Estrés", "promedio del día, de 0 a 100", "/100", ""),
)
BY_DAY = frozenset({"resting_hr", "respiration", "stress"})  # lo que se mide en el día y no en la noche
DOT = 2.6  # % del ancho de la barra que ocupa cada puntito
DOTS_H = 64  # hasta dónde se apilan, en px
WEEK_WORDS = {"Menos que siempre": "menos", "Más que siempre": "más"}


def _sheet(key: str, title: str, about: str, body: str) -> str:
    """El detalle de algo, en una hoja que sube al tocarlo (graficos.js)."""
    return (f"<dialog class='day-sheet vt-sheet' id='vt-{key}' data-vt aria-label='{_esc(title)}'><header data-grab><div class='grab' aria-hidden='true'></div>"
            f"<h3 tabindex='-1' autofocus>{_esc(title)}</h3>{f'<p>{_esc(about)}</p>' if about else ''}<button type='button' class='icon-btn' data-vt-close aria-label='Cerrar'>"
            f"<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M6 6l12 12M18 6L6 18'/></svg></button></header><div class='vt-in'>{body}</div></dialog>")


def _span(h: float) -> str:
    """Un rato: «34 min», «1 h 25»."""
    minutes = round(h * 60)
    return f"{minutes} min" if minutes < 60 else _hours(h)


def _sleep_hero(rec: insights.Recovery, wellness: Wellness, chip: str, side: str, usual: tuple[float, float] | None, phases: Sequence[fases.Phase],
          longer: tuple[float, float] | None) -> str:
    """Tu noche: cuánto dormiste, de qué fases y cuánto te faltó. Al tocarla se abre su detalle."""
    slept, need = rec.sleep_h, wellness.sleep_need_h
    times = f"{clock(wellness.bed_h)} a {clock(wellness.wake_h)}" if wellness.bed_h is not None and wellness.wake_h is not None else ""
    head = (f"<span class='vt-v'><span class='vt-n'>{_hours(slept)}</span><span class='vt-of'>de sueño<br>{times if slept else 'sin dato'}</span>"
            f"<span class='vt-s'>{chip}{side}</span></span>")
    if not slept:
        return f"<button type='button' class='vt vt-sl' data-sheet='vt-sleep_h'>{head}</button>"
    top = max(slept, need or 0.0)
    share = slept / top * 100 / (sum(p.value for p in phases) or 1.0)  # llenan justo lo dormido: lo rayado es solo lo que faltó
    parts = "".join(f"<i class='f-{p.key[:-2]}' style='width:{p.value * share:.1f}%'></i>" for p in phases) or f"<i class='f-all' style='width:{slept / top * 100:.1f}%'></i>"
    tick = f"<b style='left:{need / top * 100:.1f}%'></b>" if need and slept > need else ""
    said = "Dormiste " + _hours(slept) + "".join(f"; {p.name.lower() if p.key != 'rem_h' else 'REM'}, {_span(p.value)}" for p in phases) + (f". Necesitabas {_hours(need)}." if need else ".")
    missing = "" if not need else f"te faltaron <b>{_span(need - slept)}</b>" if need - slept >= insights.SLEEP_FINE_H else f"necesitabas <b>{_hours(need)}</b>"
    cells = "".join(f"<span class='f-{p.key[:-2]}'><small>{p.name}</small><b{' class=is-few' if p.few else ''}>{_span(p.value)}</b>"
                    f"{f'<em>lo tuyo {_span(p.usual)}</em>' if p.usual is not None else ''}</span>" for p in phases)
    more = f"<span class='vt-learn'>Cuando duermes {_hours(longer[0])} o más, tu REM llega a <b>{_span(longer[1])}</b>.</span>" if longer and phases else ""
    return (f"<button type='button' class='vt vt-sl' data-sheet='vt-sleep_h'>{head}<span class='vt-bar' role='img' aria-label='{_esc(said)}'>{parts}{tick}</span>"
            f"<span class='vt-under'><span>{f'lo tuyo {_hours(usual[0])} a {_hours(usual[1])}' if usual else ''}</span><span>{missing}</span></span>"
            f"{f'<span class=vt-ph>{cells}</span>' if cells else ''}{more}</button>")


def _phases_card(phases: Sequence[fases.Phase]) -> str:
    """Las fases de la noche, cada una con lo normal en ti: van dentro de la hoja del sueño."""
    if not phases:
        return ""
    rows = "".join(
        f"<li class='f-{p.key[:-2]}'><b class='vt-k'>{p.name}</b><span class='vt-n{' is-bad' if p.few else ''}'>{_span(p.value)}</span>"
        + (_range(p.name, p.value, p.low, p.high, _span, bad=0 if p.key == "light_h" else -1, out=p.few) if p.low is not None and p.high is not None else "<span></span>")
        + f"<span class='vt-w'>{f'<span class=vh>7 días</span><b>{_span(p.week)}</b>' if p.week is not None else ''}</span></li>" for p in phases)
    return (f"<div class='vt-phases'><p class='vt-hd'><b>Fases</b><span>7 días</span></p><ul>{rows}</ul>"
            "<p class='fine'>Las estima tu reloj y se equivoca seguido: mira la tendencia, no una noche suelta.</p></div>")


def _more_row(key: str, name: str, said: str) -> str:
    """Lo de fondo, bajo tus datos: cada cosa en corto, y entera al tocarla."""
    return f"<button type='button' class='vt-row' data-sheet='vt-{key}'><b>{_esc(name)}</b>{said}</button>"


def _dots(a: Analysis, key: str, day: date, value: float, low: float, high: float, *, bad: int, goal: float | None) -> str:
    """Tus 30 noches anteriores, cada una en su lugar sobre la barra."""
    start, end = vistazo.reach(value, low, high, goal)
    places: list[tuple[int, str]] = []
    for back in range(senales.BASE_DAYS, 0, -1):
        w = a.wellness.get((day - timedelta(days=back)).isoformat())
        v = getattr(w, key) if w else None
        if v is not None:
            css = " class='is-bad'" if (v <= low if bad < 0 else v >= high) else "" if low < v < high else " class='is-far'"
            places.append((round(min(max((v - start) / (end - start) * 100, 3.0), 97.0) / DOT), css))
    if not places:
        return ""
    tallest = max(Counter(slot for slot, _ in places).values())
    step = min(8.0, DOTS_H / tallest)  # muchas noches iguales se juntan en vez de crecer hacia arriba
    out, used = "", Counter[int]()
    for slot, css in places:
        out += f"<i{css} style='left:{slot * DOT:.1f}%;bottom:{used[slot] * step:.0f}px'></i>"
        used[slot] += 1
    return f"<div class='vt-dots' style='height:{tallest * step + 8:.0f}px' aria-hidden='true'>{out}</div>"


def _vital(a: Analysis, rec: insights.Recovery, spec: tuple[str, str, str, str, str, str], night: Mapping[str, senales.Signal],
           weeks: Mapping[str, senales.Signal], chart: str) -> tuple[str, str]:
    """Un dato de tu noche: (lo que se ve sin tocar nada, su hoja)."""
    key, short, name, about, unit, _ = spec
    wellness, s, week = a.wellness[rec.day.isoformat()], night.get(key), weeks.get(key)
    value, goal, word, more = getattr(wellness, key), None, "", []
    text: Callable[[float], str] = s.text if s else _axis(1 if key in ("breath", "skin_temp") else 0, key == "skin_temp")
    low, high, bad, out, chip = (s.low, s.high, 1 if s.up_is_bad else -1, s.out, _state_chip(s)) if s else (None, None, 1, False, "")
    if key == "sleep_h":
        text, bad, goal, word, usual = _hours, -1, wellness.sleep_need_h, _sleep_word(a, rec), insights.usual_sleep(a, rec.day)
        low, high = usual or (None, None)
        out = _short_sleep(a, rec) if usual else False
        label = insights.night_label(rec.sleep_score) if rec.sleep_score is not None else ""
        if label or word:
            said = f"{'Poco' if word == 'poco' else label.capitalize() or 'Mala'}{f', {fmt(rec.sleep_score, 0)}' if label else ''}"
            chip = f"<span class='chip'>{_swatch(4 if word else SLEEP_SCALE[label])}{said}</span>"
        about = "la noche pasada" if rec.day == a.today.date else f"noche del {fmt_short(rec.day, a.today.date)}"
        if wellness.bed_h is not None and wellness.wake_h is not None:
            about += f", de {clock(wellness.bed_h)} a {clock(wellness.wake_h)}"
        if label:
            more.append(f"Nota de Garmin: <b>{fmt(rec.sleep_score, 0)}</b>, {label}.")
        if goal and value is not None:
            more.append(f"Necesitabas <b>{_hours(goal)}</b>{': es la raya de la barra' if usual else ''}.")
    if key == "resting_hr" and value is not None and rec.rhr_usual and (over := value - rec.rhr_usual) >= insights.RHR_HIGH:
        more.append(f"<span class='down-bad'>{fmt(over, 0)} lpm sobre lo habitual.</span>")

    # los últimos 7 días: en la VFC, con el rango que da Garmin; en lo demás, contra tus propias semanas
    if key == "hrv":
        seven, state = rec.hrv_week, HRV_STATES[rec.hrv_state][0].lower() if rec.hrv_state else ""
        off, own = rec.hrv_state in ("baja", "muy baja"), _hrv_week(rec)
    else:
        seven, state = (week.value, WEEK_WORDS.get(week.state, week.state.lower())) if week else (None, "")
        off, own = bool(week and week.out), _usual_week(week)
    finer = week.text if week and key not in ("hrv", "sleep_h") else text  # un promedio puede ir con más decimales que un día
    average = finer(seven) if seven is not None else ""
    shown = text(value) if value is not None else "—"
    big = f"{shown}{f' <small>{unit}</small>' if unit and value is not None else ''}"
    word7 = _esc(state) if state not in ("", "normal") else ""
    phases = fases.night(a, rec.day) if key == "sleep_h" else ()
    has = value is not None and low is not None and high is not None

    def bar(middle: str = "") -> str:
        return _range(name, value, low, high, text, bad=bad, out=out, goal=goal, middle=middle) if has else ""

    if key == "sleep_h":
        side = f"<span class='vt-w{' is-bad' if off else ''}'>7 días{f', {word7}' if word7 else ''} <b>{average}</b></span>" if average else ""
        front = _sleep_hero(rec, wellness, chip, side, usual, phases, fases.longer(a, rec.day))
    else:
        apart = "sin dato" if value is None else s.state.lower() if s and s.beyond else ""
        front = (f"<button type='button' class='vt vt-l{' is-out' if out else ''}' data-sheet='vt-{key}'><b class='vt-k'>{short}{f'<small>{apart}</small>' if apart else ''}</b>"
                 f"<span class='vt-n'>{big}</span>{bar() or '<span></span>'}<span class='vt-w{' is-bad' if off else ''}'>"
                 f"{f'<span class=vh>7 días</span><b>{average}</b>' if average else ''}{f'<small>{word7}</small>' if word7 else ''}</span></button>")

    month, before = reposo.months(a, key)
    cells = "".join(f"<li><small>{when}</small><b>{finer(v)}</b>{f'<em>{_esc(note)}</em>' if note else ''}</li>"
                    for when, v, note in (("7 días", seven, state), ("4 semanas", month, ""), ("Hace 3 meses", before, "")) if v is not None)
    days = "uno de tus 30 días anteriores" if key in BY_DAY else "una de tus 30 noches anteriores"
    fine = (f"El punto grande es {'ese día' if key in BY_DAY else 'tu última noche'} y cada puntito, {days}. "
            + ("La parte azul es donde caen 8 de cada 10 de tus noches" if key == "sleep_h" else "La parte azul es lo normal en ti") + "; la roja, el lado que preocupa. " if has else "")
    if key == "hrv":
        fine += "Una noche suelta varía mucho: lo que cuenta es el promedio de 7 días. Si cae bajo su rango, hoy conviene ir suave aunque tu carga diga lo contrario. "
    dots = _dots(a, key, rec.day, value, low, high, bad=bad, goal=goal) if has else ""
    sheet = _sheet(key, name, about, f"<p class='vt-big'><b>{big}</b>{chip or ('' if value is not None else "<span class='chip'>sin dato</span>")}</p>{dots}{bar('lo normal en ti')}"
                   + (f"<p class='vt-more'>{' '.join(more)}</p>" if more else "") + _phases_card(phases) + (f"<ul class='vt-3'>{cells}</ul>" if cells else "") + own
                   + (f"{_periods(a)}{chart}" if chart else "") + f"<p class='fine'>{fine}No es un diagnóstico.</p>")
    return front, sheet


def _recovery(a: Analysis, cards: dict[str, str], in_app: bool = False) -> str:
    """Cómo amaneció tu cuerpo, entero en una pantalla: si hay algo raro, tu noche con sus fases, cada dato con su rango y lo de fondo. El detalle de cada cosa se abre al tocarla."""
    rec = insights.recovery(a)
    blocks = [cards.get(name, "") for name in ("c-hrv", "c-rhr", "c-sleep", "c-resp", "c-temp")]
    if rec is None:  # sin noches recientes quedan los gráficos
        return _group("Recuperación", "Tu reloj no tiene noches recientes: esto es lo que midió antes.", _periods(a) + "".join(blocks), group_id="recuperacion") if any(blocks) else ""
    night, weeks, wellness = senales.night(a, rec.day), senales.week(a, rec.day), a.wellness[rec.day.isoformat()]
    hero = lines = sheets = ""
    for spec in VITALS:  # lo que tu reloj no mide no aparece
        key, chart = spec[0], cards.get(spec[5], "")
        if key in ("respiration", "stress"):  # la respiración del día, solo si falta la de noche
            there = key in night
        elif key in ("breath", "skin_temp"):
            there = bool(chart) and charts.records(a, key)
        else:
            there = bool(chart) or getattr(wellness, key) is not None
        if there and not (key == "breath" and "respiration" in night):
            front, sheet = _vital(a, rec, spec, night, weeks, chart)
            hero, lines, sheets = hero + front if key == "sleep_h" else hero, lines if key == "sleep_h" else lines + front, sheets + sheet
    rows = ""
    asked, missing, text = _sleep_card(a)
    if text:
        rows, sheets = rows + _more_row("falta", "Sueño que falta", f"<span>{_esc(missing.removesuffix(' por noche'))}</span>"), sheets + _sheet("falta", asked, "", text)
    regular = horarios.regularity(a)
    if regular is not None:
        rows += _more_row("regular", "Regularidad", f"<span>{_swatch(regular.scale)}{fmt(regular.index, 0)} de 100</span>")
        sheets += _sheet("regular", "Regularidad de tu sueño", "", _regularity(a))
    if journal := _journal(a, in_app):
        rows += _more_row("ayer", "¿Algo de ayer?" if in_app else "Lo que te afecta", f"<span data-diary-said data-idle='opcional'>{_esc(_journal_said(a) or 'opcional')}</span>" if in_app else "")
        sheets += _sheet("ayer", "¿Algo de ayer?" if in_app else "Lo que te afecta", "", journal)
    verdict = _night_verdict(a, rec, night)
    old = "" if rec.day == a.today.date else f"<p class='vt-old'>Son datos del {fmt_short(rec.day, a.today.date)}.</p>"
    return (f"<section class='group vt-all{'' if verdict else ' is-bare'}' id='recuperacion'><header class='group-head'><h2>Recuperación</h2></header>{verdict}{old}"
            f"<div class='vt-g'>{hero}{f'<div class=vt-body><p class=vt-hd><span>Toca un dato para ver su historia</span><span>7 días</span></p>{lines}</div>' if lines else ''}"
            f"{f'<div class=vt-rows>{rows}</div>' if rows else ''}</div>{sheets}</section>")


def _state_chip(s: senales.Signal) -> str:
    """Normal, o cuánto se salió: en rojo solo hacia el lado malo."""
    return f"<span class='chip'>{_swatch(4 if s.out else 2 if s.beyond else 1)}{s.state}</span>"


NIGHT_WORDS = {"resting_hr": "pulso en reposo", "hrv": "VFC", "breath": "respiración de noche", "respiration": "respiración", "stress": "estrés",
               "skin_temp": "temperatura de la piel", "sleep_h": "sueño"}


def _short_sleep(a: Analysis, rec: insights.Recovery) -> bool:
    """¿Dormiste menos horas que casi siempre?"""
    usual = insights.usual_sleep(a, rec.day)
    return rec.sleep_h is not None and usual is not None and rec.sleep_h < usual[0]


def _sleep_word(a: Analysis, rec: insights.Recovery) -> str:
    """«poco», «malo» (las horas de siempre, pero con mala nota) o nada."""
    if _short_sleep(a, rec) or (rec.bad_night == "poco" and (rec.sleep_score is None or rec.sleep_score >= insights.POOR_NIGHT)):
        return "poco"
    return "malo" if rec.bad_night else ""


def _night_verdict(a: Analysis, rec: insights.Recovery, night: dict[str, senales.Signal]) -> str:
    """Lo primero de Recuperación: si hay algo fuera de lo normal en ti, qué es, qué hacer y a qué se puede deber."""
    if not night:
        return ""

    def named(items: Iterable[senales.Signal]) -> list[str]:
        return [f"{NIGHT_WORDS[s.key]} ({s.state.lower()})" for s in items]

    weeks = {key: s for key, s in senales.week(a, rec.day).items() if key in night or key == "sleep_h"}  # los que tienen tarjeta
    sleep = _sleep_word(a, rec)
    today = named(s for s in night.values() if s.out) + ([f"sueño ({sleep})"] if sleep else [])
    lasting = named(s for s in weeks.values() if s.out)
    if rec.hrv_state in ("baja", "muy baja", "desequilibrada"):
        lasting.insert(0, f"VFC ({rec.hrv_state})")
    good = named(s for s in night.values() if s.beyond and not s.out)
    good_weeks = named(s for s in weeks.values() if s.beyond and not s.out)
    alert = senales.alert(a)
    lines = ""
    if today or lasting:
        calm = rec.level == "baja" or alert is not None
        scale, head = 4 if calm else 3, "Fuera de lo normal en ti"
        lines = _when_lines(today, lasting)
        more = ("Hoy conviene ir suave." if calm else "Lleva varios días así: ve cómo te sientes antes de exigirte." if lasting
                else "Una mala noche suelta no cambia mucho: guíate por cómo te sientes." if sleep and len(today) == 1
                else "Una sola señal no dice mucho: guíate también por cómo te sientes." if len(today) == 1
                else "Ve cómo te sientes antes de exigirte.")
    elif alert:
        scale, head = 3, "Todo volvió a lo normal en ti"
        more = f"{senales.when(alert, a.today.date).capitalize()} se salieron {len(alert.out)} señales a la vez: ve suave un día más."
    elif rec.flags:
        scale, head = 3, "Dentro de tu rango, con un aviso"
        more = f"{join_words(rec.flags)[:1].upper()}{join_words(rec.flags)[1:]}."
    elif good or good_weeks:
        scale, head, lines = 1, "Nada que preocupe", _when_lines(good, good_weeks)
        more = "Fuera de tu rango, pero no hacia el lado que preocupa."
        more += _good_sign(a, {s.key for s in [*night.values(), *weeks.values()] if s.beyond and not s.out})
    else:
        scale, head, more = 1, "Todo dentro de lo normal en ti", ""
    found = causas.why(a, rec) if scale >= 3 else None
    what = lines + (f"<span class='rg-do'>{_esc(more)}</span>" if more else "")
    return f"<div class='rg-said'><p>{_swatch(scale)}<b>{_esc(head)}</b></p>{f'<p>{what}</p>' if what else ''}{_why_open(found)}</div>"


def _good_sign(a: Analysis, keys: set[str]) -> str:
    """Por qué algo se sale hacia el lado que no preocupa."""
    if "hrv" in keys and a.today.fatigue in coach.HIGH_LOAD:
        return " Con tanta carga encima, una VFC alta no siempre es descanso: guíate por cómo te sientes."
    if keys & causas.BODY:
        return " Suele pasar cuando descansas más, duermes mejor o mejora tu estado físico."
    return ""


def _when_lines(today: Sequence[str], lasting: Sequence[str]) -> str:
    return "".join(f"<b>{when}:</b> {_esc(join_words(items))}. " for when, items in (("Hoy", today), ("Últimos 7 días", lasting)) if items)


def _regularity(a: Analysis) -> str:
    """Qué tan parecidos son tus horarios de sueño, noche a noche."""
    r = horarios.regularity(a)
    if r is None:
        return ""
    return (f"<div class='regular'><p class='reg-score'><b>{fmt(r.index, 0)}</b><span>de 100</span><span class='chip'>{_swatch(r.scale)}"
            f"{_esc(r.level)}</span></p><p>{_esc(horarios.habits(r))}</p>"
            f"<p><b>Qué probar:</b> {_esc(horarios.advice(r))}</p>{horarios.svg(r, a.today.date)}"
            "<p class='reg-detail' data-night-detail data-idle='Toca una noche para ver sus horas.' aria-live='polite' hidden>"
            "</p><p class='fine'>Cada barra es una noche: arriba te duermes, abajo despiertas. Las líneas punteadas son tus "
            "horas de siempre.</p></div>")


def _intensity_bar(split: tuple[float, float, float]) -> str:
    easy, middle, hard = split
    parts = "".join(f"<span style='width:{w:.1f}%;{_colors(token)}'></span>"
                    for w, token in ((easy, "@z1"), (middle, "@z2"), (hard, "@z4")) if w > 0)
    return f"<div class='splitbar' aria-hidden='true'>{parts}</div>"


def _week_hours(a: Analysis, found: Sequence[Any]) -> tuple[list[float], list[float]]:
    """(lo que dura cada sesión de esta semana, las de las 4 anteriores), en horas. Las semanas van de lunes a domingo."""
    now, before = insights.monday(a.today.date), insights.weeks_back(a, 5)[0]
    hours = [(x.date, (x.duration_s or 0) / 3600) for x in found]
    return [h for day, h in hours if day >= now.isoformat()], [h for day, h in hours if before.isoformat() <= day < now.isoformat()]


def _cardio_tile(a: Analysis) -> str:
    """Para quien casi no corre: cuánto cardio hiciste, sea cual sea."""
    now, before = _week_hours(a, [x for x in a.activities if not insights.is_strength(x)])
    return _tile("Cardio · esta semana", _hours(sum(now)),
                 f"<p class='sub'>promedio de las 4 anteriores: {_hours(sum(before) / 4)}</p>",
                 help_text="todo lo que no es fuerza, desde el lunes")


def _training(a: Analysis, cards: dict[str, str]) -> str:
    weeks = charts.weekly(a)
    limit = insights.run_limit(a)
    split = insights.zone_split(a)
    w = insights.week(a)
    who = insights.focus(a)
    tiles = [] if who.runner else [_cardio_tile(a)]
    if any(weeks["km"] if who.runner else weeks["km"][-5:]):
        this_week = weeks["km"][-1] or 0.0
        before = [v or 0.0 for v in weeks["km"][-5:-1]]
        tiles.append(_tile("Esta semana", f"{fmt(this_week)} <small>km</small>",
                           f"<p class='sub'>promedio de las 4 anteriores: {fmt(mean(before)) if before else '—'} km</p>",
                           help_text="corriendo, desde el lunes"))
    if limit is not None:
        tiles.append(_tile("Salida más larga · 30 días", f"{fmt(limit.longest_km)} <small>km</small>",
                           f"<p class='sub'>tu próxima: hasta <b>{limit.said} km</b> ({limit.more})</p>",
                           help_text=f"el {fmt_short(date.fromisoformat(limit.longest_date), a.today.date)}"))
    if split is not None:
        tiles.append(_tile("Intensidad · 4 semanas", f"{fmt(split[0], 0)}% <small>suave</small>",
                           f"{_intensity_bar(split)}<p class='sub'>zona 3: {fmt(split[1], 0)}% · zonas 4–5: "
                           f"{fmt(split[2], 0)}%</p>", help_text="tiempo en zonas 1–2"))
    if w.monotony is not None:
        word = ("variada" if w.monotony < 1.5 else "algo pareja" if w.monotony < insights.MONOTONY_HIGH
                else "muy pareja: alterna días duros y suaves")
        tiles.append(_tile("Monotonía · 7 días", fmt(w.monotony, 1),
                           f"<p class='sub'>{word}</p>", help_text="carga media ÷ su variación"))
    spikes = _spike_list(a)
    charts_order = ("c-volume", "c-zones") if who.runner else ("c-zones", "c-volume")
    blocks = "".join(cards.get(k, "") for k in charts_order)
    if not tiles and not blocks:
        return ""
    return _group("Entrenamiento", "Cuánto y qué tan fuerte entrenas, semana a semana, y si alguna salida se pasó de "
                  "la cuenta.", f"<div class='kpis'>{''.join(tiles)}</div>{_periods(a) if blocks else ''}{blocks}{spikes}",
                  group_id="entrenamiento")


GY_TABS = {"entrenar": "Entrenar", "progreso": "Progreso", "ajustes": "Ajustes"}


def _gy_fold(title: str, inner: str, *, said: str = "", css: str = "", opened: bool = False) -> str:
    """Algo que sirve, pero no siempre: una línea que se abre con un toque. ``opened``: parte abierta."""
    return (f"<details class='gy-fold{css}'{' open' if opened else ''}><summary><b>{title}</b>{f'<span>{said}</span>' if said else ''}</summary>"
            f"<div class='gy-in'>{inner}</div></details>") if inner else ""


# Los dibujos de Ajustes que no son un ejercicio ni el cuerpo (de 24 × 24, solo líneas).
ST_ICONS = {
    "iguales": "<path d='M4 8h13l-3.5-3.5M20 16H7l3.5 3.5'/>",
    "pesos": "<path d='M3 9.5v5M6 7v10M18 7v10M21 9.5v5M6 12h12'/>",
    "semana": "<path d='M4 6.5h16v13H4zM4 10.5h16M8.5 4v4M15.5 4v4'/>",
    "sonido": "<path d='M12 7.5V12l3 2M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16z'/>",
    "lista": "<path d='M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01'/>",
    "fuerza": "<path d='M12 4l2.3 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.8 2.7 1.1-5.4-4-3.7 5.4-.6z'/>"}


def _st_icon(name: str) -> str:
    return f"<i class='st-pic st-ico' aria-hidden='true'><svg viewBox='0 0 24 24'>{ST_ICONS[name]}</svg></i>"


def _st_text(title: str, said: str) -> str:
    return f"<span class='st-t'><b>{title}</b>{f'<small>{said}</small>' if said else ''}</span>"


def _st_fold(picture: str, title: str, inner: str, said: str = "") -> str:
    """Una opción de Ajustes: su imagen, su nombre y lo que tienes puesto. Se abre ahí mismo."""
    return (f"<details class='gy-fold st-row'><summary>{picture}{_st_text(title, said)}</summary><div class='gy-in'>{inner}</div></details>") if inner else ""


def _st_group(title: str, *rows: str) -> str:
    inside = "".join(rows)
    return f"<section class='st-group'><h4>{title}</h4><div class='st-list'>{inside}</div></section>" if inside else ""


STATE_CSS = {avance.MORE: "up", avance.FLAT: "flat", avance.LESS: "down", avance.UNKNOWN: ""}


def _report(a: Analysis, *, in_app: bool) -> str:
    """El informe de tu progreso: la semana, cómo va la fuerza de cada músculo, qué hace Pulsar con eso, y cada ejercicio."""
    today = a.today.date
    monday = insights.monday(today)
    days = {w.date for w in a.gym}
    week = [w for w in a.gym if w.date >= monday.isoformat()]
    plan = programa.programs(a)
    goal = plan[0].settings.days if plan else 0
    streak, at = 0, monday
    while any(at.isoformat() <= d < (at + timedelta(days=7)).isoformat() for d in days) or at == monday:  # la de ahora todavía no termina
        streak += any(at.isoformat() <= d < (at + timedelta(days=7)).isoformat() for d in days)
        at -= timedelta(days=7)
    done = f"{len(week)}<small> de {goal}</small>" if goal else str(len(week))
    hard = sum(w.hard_sets for w in week)
    facts = (f"<li class='rp-f1'><b>{done}</b><span>entrenamientos esta semana</span></li><li class='rp-f2'><b>{hard}</b><span>series duras esta semana</span></li>"
             f"<li class='rp-f3'><b>{streak}</b><span>semana{'s' if streak != 1 else ''} seguida{'s' if streak != 1 else ''}</span></li>")
    trends, aims, goals = avance.trends(a), plan[0].aims if plan else avance.aims(a), avance.goals(a)
    rows, count = [], {avance.MORE: 0, avance.FLAT: 0, avance.LESS: 0}
    for x in sorted(trends, key=lambda x: (aims[x.key].sets == 0, x.change is None, -(x.change or 0))):
        if not x.usual and x.change is None:
            continue
        aim = aims[x.key]
        count[x.state] = count.get(x.state, 0) + 1
        arrow = "▲" if x.state == avance.MORE else "▼" if x.state == avance.LESS else "="
        big = "—" if x.change is None else "= igual" if x.state == avance.FLAT else f"{arrow} {fmt(abs(x.change), 0)}%"
        turn = " ▲" if aim.delta > 0 else " ▼" if aim.delta < 0 else ""
        chip = (f"<i class='rp-chip {'add' if aim.delta > 0 else 'cut' if aim.delta else ''}'>meta {round(goals[x.key])}{turn}</i>" if aim.sets
                else "<i class='rp-chip off'>no te interesa</i>")
        why = aim.why or ("Le alcanza con lo que haces." if x.change is not None else "Faltan sesiones para ver su fuerza.")
        if aim.delta:
            why = f"{'Le subí' if aim.delta > 0 else 'Le bajé'} la meta en {_sets_said(abs(aim.delta))} por semana. {why}"
        rows.append(f"<li><details class='rp-mt rp-{STATE_CSS[x.state] or 'new'}'><summary><span class='rp-name'>{gym.GROUP_LABELS[x.key]}</span>"
                    f"<b class='rp-big'>{big}</b>{chip}</summary><p>{_esc(why)}</p><p class='rp-sets'>{_sets_said(round(x.usual * 2) / 2)} por semana "
                    f"<small>(antes {_half(round(x.before * 2) / 2)})</small></p></details></li>")
    summary = "".join(f"<span class='rp-sum {css}'>{arrow} {n} {word}</span>" for n, arrow, word, css in (
        (count[avance.MORE], "▲", "suben" if count[avance.MORE] != 1 else "sube", "up"), (count[avance.FLAT], "=", "iguales" if count[avance.FLAT] != 1 else "igual", "flat"),
        (count[avance.LESS], "▼", "bajan" if count[avance.LESS] != 1 else "baja", "down")) if n)
    lifts = sorted(progresion.lift_trends(avance.without_deloads(a), today, a.same_gear), key=lambda x: -(x.change or 0))
    up, down = [x for x in lifts if x.way == progresion.UP], [x for x in lifts if x.way == progresion.DOWN]
    flat, few = [x for x in lifts if x.known and x.way == progresion.SAME], [x for x in lifts if not x.known]
    top, images = max([abs(x.change or 0) for x in (*up, *down)] + [1.0]), gym.pictures(a.gym)

    def moved(x: progresion.LiftTrend, css: str) -> str:
        if css == "few":
            return f"<small>{x.sessions} {'sesión' if x.sessions == 1 else 'sesiones'}</small>"
        width, said = (4, "igual") if css == "flat" else (max(abs(x.change or 0) / top * 100, 4), f"{fmt(x.change or 0, 0, signed=True)}%")
        return f"<i class='rp-bar {css}'><em style='width:{width:.0f}%'></em></i><b class='{css}'>{said}</b>"

    stories = historia.stories(a) if lifts else {}
    each = "".join(f"<h5>{title} ({len(found)})</h5><ul class='rp-lifts'>" + "".join(
        historia.row(f"{_face(gym.safe_image(images.get(gym.plain(x.exercise) or x.exercise)))}<span>{_esc(x.exercise)}</span>{moved(x, css)}",
                     stories.get(gym.plain(x.exercise) or x.exercise)) for x in found) + "</ul>"
        for title, found, css in (("Subiendo", up, "up"), ("Estables", flat, "flat"), ("Bajando", down, "down"), ("Faltan sesiones para saber", few, "few")) if found)
    beaten, beaten_said = historia.records(a, _face, images)
    resting = avance.resting(a)
    rest = ""
    if in_app and resting:
        rest = ("<div class='gy-note'><p><b>Semana de descarga.</b> La mitad de las series y menos peso.</p>"
                "<button type='button' data-deload='quitar'>Entrenar normal</button></div>")
    elif in_app and avance.tired(trends):
        rest = ("<div class='gy-note'><p><b>Te conviene una semana de descarga.</b> Bajan varios músculos a la vez, y eso suele ser cansancio.</p>"
                "<button type='button' data-deload='ya'>Hacerla esta semana</button></div>")
    strength = (f"<div class='rp-head'><h4>Tu fuerza en 6 semanas</h4><div class='rp-sums'>{summary}</div></div>"
                f"<ul class='rp-grid'>{''.join(rows)}</ul><p class='fine'>Meta: tus series por semana de cada músculo. Toca uno para ver por qué cambió.</p>" if rows else "")
    return (f"<section class='card rp' id='informe'><h3>Tu progreso</h3><ul class='rp-facts'>{facts}</ul>{rest}{strength}"
            f"{_gy_fold('Ejercicio por ejercicio', f'<p class=\'rp-tip\'>Toca uno para ver su historia.</p>{each}', said=f'{len(up)} suben · {len(down)} bajan') if each else ''}"
            f"{_gy_fold('Tus récords', beaten, said=beaten_said)}</section>")


def _mine(a: Analysis) -> str:
    """Los entrenamientos que hiciste en Pulsar: mandarlos a Hevy, uno o todos, o borrarlos."""
    if not a.own_workouts:
        return ""
    left = sum(1 for x in a.own_workouts if not x.sent and x.ready)
    rows = "".join(
        f"<li><span><b>{_esc(x.title)}</b><small>{fmt_short(x.start.date(), a.today.date)} · {_sets_said(x.sets)}{' · está en Hevy' if x.sent else ''}</small></span>"
        + (f"<button type='button' data-needs-hevy hidden data-train-send='{_esc(x.workout_id)}'>Mandar a Hevy</button>" if x.ready and not x.sent else "")
        + f"<button type='button' class='mine-no' data-train-delete='{_esc(x.workout_id)}' aria-label='Borrar {_esc(x.title)}'>Borrar</button></li>"
        for x in a.own_workouts[:entrenar.RECENT])
    every = (f"<button type='button' class='pill' data-needs-hevy hidden data-train-send='todos'>Mandar {'los ' + str(left) + ' que faltan' if left > 1 else 'el que falta'} a Hevy</button>"
             if left else "")
    return _gy_fold("Hechos en Pulsar", f"{every}<ul class='mine'>{rows}</ul>", said=str(len(a.own_workouts)))


def _gym(a: Analysis, cards: dict[str, str], train: str = "", more: str = "", settings: str = "", waiting: int = 0, bar: str = "",
         strong: str = "") -> str:
    """Gimnasio anotado en Hevy, en tres partes para ver una cosa a la vez: qué toca hoy (``train``), cómo vas (``strong``: tu foco de fuerza, series, esfuerzo,
    músculos y levantamientos, con ``more`` al final) y lo que eliges tú (``settings``; ``waiting``: cuántas respuestas faltan)."""
    if not a.gym:
        return _gy_shell({"entrenar": train, "ajustes": settings}, bar) if train or settings else ""
    today = a.today.date
    start = insights.monday(today)
    hard = gym.hard_sets(a.gym, start, today)
    before = [gym.hard_sets(a.gym, start - timedelta(days=7 * k), start - timedelta(days=7 * k - 6)) for k in range(1, 5)]
    recent = [w for w in a.gym if start.isoformat() <= w.date <= today.isoformat()]
    (rpe, failure), near = gym.effort_stats(a.gym, today - timedelta(days=27), today), fallo.near(a)
    last = date.fromisoformat(a.gym[-1].date)
    if rpe is not None:
        effort = _tile("Esfuerzo · 4 semanas", f"RPE {fmt(rpe, 1)}",
                       "" if near else f"<p class='sub'>al fallo: {gym.share(failure)} de tus series efectivas</p>",
                       help_text="promedio del RPE que anotas")
    else:
        effort = _tile("Esfuerzo · 4 semanas", gym.share(failure) if failure else "—",
                       "<p class='sub'>" + ("de tus series, al fallo. " if failure else "")
                       + "Anota el RPE de tus series en Hevy para medir mejor tu esfuerzo.</p>",
                       help_text="RPE: 10 = al fallo, 8 = te quedaban 2")
    tiles = [
        _tile("Series duras · esta semana", fmt(hard, 0),
              f"<p class='sub'>la semana pasada: {fmt(before[0], 0)} · promedio de 4 semanas: {fmt(mean(before), 0)}</p>",
              help_text="RPE 7 o más, sin calentamiento"),
        _tile("Sesiones · esta semana", fmt(len(recent), 0),
              f"<p class='sub'>{_hours(sum(w.minutes for w in recent) / 60) + ' en total · ' if recent else ''}"
              f"la última el {fmt_short(last, today)}</p>", help_text="anotadas serie por serie"),
        effort,
    ]
    if not any(w.source in ("api", "archivo") for w in a.gym):
        sub = "Lo que anotas en Pulsar, serie por serie."
    elif any(w.source == "api" for w in a.gym):
        sub = "Lo que anotas en Hevy, serie por serie. Se actualiza solo con tu llave de Hevy."
    else:
        sub = (f"Lo que anotas en Hevy, serie por serie: importado del archivo, hasta el {fmt_short(last, today)}. "
               "Vuelve a importarlo para sumar lo nuevo.")
    chart = cards.get("c-sets", "")
    learned = _gy_fold("Lo que te hace rendir", rendir.card(a.study), said=rendir.headline(a.study) if a.study else "", opened=True)
    trial, trial_said = prueba.card(a) if settings else ("", "")
    progress = (f"{strong}{learned}{_gy_fold('Prueba de 4 semanas', trial, said=trial_said)}{_report(a, in_app=bool(settings))}{_muscles(a)}{_gy_fold('Tus levantamientos', _lifts(a))}"
                f"{_gy_fold('Series y esfuerzo', f'<div class=\'kpis three\'>{''.join(tiles)}</div>' + fallo.card(near, _face, gym.pictures(a.gym)) + (_periods(a) if chart else '') + chart)}"
                f"{_mine(a) if settings else ''}{more}<p class='fine'>{_esc(sub)}</p>")
    return _gy_shell({"entrenar": train, "progreso": progress, "ajustes": settings}, bar, waiting)


def _gy_shell(inside: Mapping[str, str], bar: str, waiting: int = 0) -> str:
    shown = {k: v for k, v in inside.items() if v}
    dot = f"<i aria-label='{waiting} sin responder'>{waiting}</i>" if waiting else ""
    nav = "".join(f"<button type='button' data-gy-to='{k}' aria-pressed='false'>{GY_TABS[k]}{dot if k == 'ajustes' else ''}</button>" for k in shown)
    return (f"<section class='group gym-group' id='gimnasio' data-gy-group><header class='group-head'><h2>Gimnasio</h2></header>"
            f"<div class='seg gy-nav' role='group' aria-label='Partes de Gimnasio' data-gy-nav hidden>{nav}</div>"
            + "".join(f"<div data-gy='{k}'>{v}</div>" for k, v in shown.items()) + f"{bar}</section>")


WP_TAGS = {"hecha": "✓ hecha", "hoy": "hoy", "sin-hacer": "sin hacer", "pendiente": "", "libre": ""}


def _wp_day(d: plan_semanal.Day, today: date) -> str:
    tag = f"✓ el {plan_semanal.DAYS[d.when.weekday()]}" if d.state == "otro-dia" and d.when else WP_TAGS.get(d.state, "")
    extra = f"<small>Hiciste {_esc(join_words([*d.extra]))}</small>" if d.extra else ""
    classes = f"wp-{d.state}" + (" is-today" if d.date == today else "")
    return (f"<li class='{classes}'><span class='wp-when'>{plan_semanal.SHORT[d.date.weekday()]} {d.date.day}</span>"
            f"<span class='wp-what'><b>{_esc(d.title) or 'Libre'}</b>{extra}</span>"
            f"<span class='wp-tag'>{tag}</span></li>")


def _wp_sets(week: plan_semanal.Week, groups: Sequence[str], goals: Mapping[str, float]) -> str:
    """Series duras por músculo: lo hecho y lo que queda. La escala es fija y la raya marca la meta."""
    rows = []
    for key in groups:
        done, left = week.done.get(key, 0.0), week.left.get(key, 0.0)
        wide = [min(v, plan_semanal.SCALE) / plan_semanal.SCALE * 100 for v in (done, done + left)]
        said = f"{_number(done)} hechas" + (f" y {_number(left)} por hacer" if left else "")
        rows.append(f"<li data-wp-m='{key}' style='--goal:{min((goals.get(key) or gym.target(key)) / plan_semanal.SCALE, 1):.0%}'{'' if done + left or key in semana.BIG else ' hidden'}>"
                    f"<span class='wp-name'>{_esc(gym.GROUP_LABELS[key])}</span><span class='wp-bar' aria-hidden='true'>"
                    f"<i class='wp-left' style='width:{wide[1]:.0f}%'></i><i class='wp-done' style='width:{wide[0]:.0f}%'></i>"
                    f"</span><b>{_number(done + left)}</b><span class='vh'>{said}</span></li>")
    return f"<ul class='wp-muscles'>{''.join(rows)}</ul>"


def _number(value: float) -> str:
    return fmt(value, 1 if value % 1 else 0)


def _need_row(m: musculos.Muscle, today: date, span: str) -> str:
    when = "sin entrenarlo hace tiempo" if m.last is None else f"la última vez, {_ago(m.last, today)}"
    share = min(m.week / m.target, 1.0) * 100
    return (f"<li><div class='need-top'><b>{_esc(m.label)}</b><span>{'Le' if m.key not in gym.PLURAL else 'Les'} "
            f"{'falta' if m.missing == 1 else 'faltan'} {m.missing}</span></div><div class='need-bar' aria-hidden='true'>"
            f"<i style='width:{share:.0f}%'></i></div><p>{_number(m.week)} de {m.target} series {span} · "
            f"{_esc(when)}</p></li>")


def _until(day: date, today: date) -> str:
    days = (day - today).days
    return "mañana" if days == 1 else "pasado mañana" if days == 2 else f"el {plan_semanal.DAYS[day.weekday()]}"


NEED_ROWS = 4  # los que se ven con detalle; el resto va en una línea


def _muscle_card(a: Analysis) -> str:
    """Qué grupos musculares conviene entrenar hoy. Habla de músculos, nunca de rutinas: esas las eliges tú."""
    found = musculos.advice(a)
    if found is None:
        return ""
    when = "mañana" if found.tomorrow else "hoy"
    head = (f"<section class='card need-card' id='musculos'><h3>Qué músculos te conviene entrenar {when}</h3>"
            f"<p class='sub muted'>{'Hoy ya entrenaste, así que miro el día siguiente. ' if found.tomorrow else ''}"
            "Según las series que llevas y lo que ha descansado cada uno. Es una guía: la rutina la eliges tú.</p>")
    if found.pause:
        return (f"{head}<p class='need-line'>Lo último que anotaste en Hevy es de {_ago(found.last, a.today.date)}. Si de "
                "verdad paraste, ningún músculo viene cansado: parte por el que quieras, con menos series que antes.</p>"
                "</section>")
    today, rest = a.today.date, found.now[NEED_ROWS:]
    parts = []
    ready = rutinas.readiness(a)
    if ready and ready.level == "baja" and not found.tomorrow:
        parts.append(f"<p class='plan-ready'>{_swatch(READY_SCALE['baja'])}{_esc(musculos.EASY)}</p>")
    if found.now:
        parts.append(f"<ol class='need-list'>{''.join(_need_row(m, today, found.span) for m in found.now[:NEED_ROWS])}</ol>")
    else:
        parts.append("<p class='need-line'>Ninguno con apuro: los que no llegan a su meta todavía se recuperan.</p>"
                     if any(m.missing for m in found.waiting) else
                     "<p class='need-line'>Ninguno con apuro: todos llegaron a su meta de la semana.</p>")
    if rest:
        parts.append("<p class='need-line'><b>También:</b> "
                     + _esc(" · ".join(f"{m.label} (faltan {m.missing})" for m in rest)) + "</p>")
    if found.waiting:
        parts.append("<p class='need-line'><b>Mejor esperar:</b> "
                     + _esc(" · ".join(f"{m.label}, desde {_until(m.ready or found.day, today)}" for m in found.waiting))
                     + "</p>")
    if found.done:
        parts.append("<p class='need-line'><b>Al día:</b> "
                     + _esc(" · ".join(f"{m.label} ({_number(m.week)})" for m in found.done)) + "</p>")
    why = (f"{_dose_table(a)}<p class='fine'>Mira solo lo que anotas en Hevy: si corriste o pedaleaste fuerte, tus piernas también vienen "
           "cansadas.</p>")
    return f"{head}{''.join(parts)}{why}</section>"


def _dose_table(a: Analysis) -> str:
    """Las series que haces de cada músculo y cómo va tu fuerza con ellas."""
    found = musculos.doses(a)
    if not found:
        return ""

    def trend(d: musculos.Dose) -> str:
        if d.change is None:
            return "<span class='muted'>—</span>"
        way = {avance.MORE: "up", avance.LESS: "down"}.get(d.state, "same")
        return f"<span class='dose-{way}'>{'igual' if way == 'same' else f'{fmt(d.change, 0, signed=True)}%'}</span>"

    rows = "".join(f"<li><b>{_esc(gym.GROUP_LABELS[d.key])}</b><span class='dose-n'>{_number(round(d.usual, 1))}<small> de "
                   f"{d.target}</small></span>{trend(d)}<p><strong>{_esc(d.next[0])}.</strong> "
                   f"{_esc(d.next[1])}</p></li>" for d in found)
    return (
        "<details class='need-why'><summary>¿Cuántas series necesita cada músculo?</summary>"
        "<p class='dose-lead'>Se parte de una meta común y se mira si mejoras con lo que haces. Así vas tú:</p>"
        f"<p class='dose-head' aria-hidden='true'><span>Músculo</span><span>Series por semana</span><span>Tu fuerza, {progresion.TREND_WEEKS} "
        f"semanas</span></p><ul class='dose-list'>{rows}</ul>"
        "<p class='fine'>Tu fuerza es una pista, no una medida del músculo. Es el cambio de tu 1RM estimado en los ejercicios "
        "de cada uno, comparando cada gimnasio solo consigo mismo. «Igual»: cambió menos de lo que tus sesiones varían de un día a otro.</p></details>")


def _fit_line(p: progresion.RoutinePlan, found: musculos.Advice | None) -> str:
    """La rutina que elegiste, comparada con lo que necesitan tus músculos."""
    fit = musculos.fit(found, ((g, n) for g, n, _ in p.muscles), dict(p.load))

    def said(keys: Sequence[str]) -> str:
        return _esc(musculos.names(gym.GROUP_LABELS[k] for k in keys))

    lines = []
    if fit.good:
        lines.append(f"<b>Les faltan series y ya descansaron:</b> {said(fit.good)}.")
    if fit.waiting:
        lines.append(f"<b>Todavía se recuperan:</b> {said(fit.waiting)}.")
    for key, value in fit.heavy:
        lines.append(f"<b>Muchas para un solo día:</b> {_number(value)} series de {gym.muscle_label(key)}. Puedes dejar algunas para "
                     "otro día.")
    return f"<ul class='plan-fit'>{''.join(f'<li>{x}</li>' for x in lines)}</ul>" if lines else ""


def _week_plan_card(a: Analysis, *, in_app: bool) -> str:
    """Tu semana de gimnasio: la armas tú y aquí ves qué llevas hecho y cuántas series suma cada músculo."""
    week = plan_semanal.week(a)
    if not (week.planned or in_app and not programa.is_on(a)):
        return ""
    today = a.today.date
    names = plan_semanal.titles(a.gym)
    sets = plan_semanal.routine_sets(a.gym)
    routines = {p.key: p.title for p in progresion.plans(a.gym, today)}
    if not routines:
        return ""
    end = week.start + timedelta(days=6)
    span = f"{week.start.day if week.start.month == end.month else fmt_short(week.start, end)} al {fmt_short(end, today)}"
    groups = [k for k in gym.GROUP_LABELS if k != "otros"]
    if week.planned:
        body = (f"<div data-wp-view><ol class='wp-days'>{''.join(_wp_day(d, today) for d in week.days)}</ol></div>")
        sub = f"Del {span}. La armaste tú y se repite cada semana."
    else:
        body = ""
        sub = ("Elige qué rutina haces cada día y verás cuántas series suma cada músculo en la semana. Pulsar no te "
               "propone ninguna.")
    edit = form = ""
    if in_app:
        edit = (f"<button type='button' class='pill' data-wp-edit hidden>"
                f"{'Cambiar' if week.planned else 'Planificar mi semana'}</button>")

        def select(day: int) -> str:
            now = a.week_plan.get(day, "")
            known = {**routines, **({now: names[now]} if now in names and now not in routines else {})}
            options = "".join(f"<option value='{_esc(k)}'{' selected' if k == now else ''}>{_esc(t)}</option>"
                              for k, t in known.items())
            return (f"<label><span>{plan_semanal.DAYS[day].capitalize()}</span><select name='d{day}' data-wp-day='{day}'>"
                    f"<option value=''>Libre</option>{options}</select></label>")

        before = {str(d): k for d, k in plan_semanal.last_week(a).items() if k in routines}
        copy = (f"<button type='button' class='pill' data-wp-copy='{_esc(_json(before))}'>Poner lo que hice la semana "
                "pasada</button>" if before else "")
        form = (f"<form class='wp-form' data-wp-form novalidate hidden>{''.join(select(d) for d in range(7))}"
                f"<div class='wp-tools'>{copy}<button type='button' class='pill' data-wp-clear>Dejar todo libre</button></div>"
                "<p class='wp-error' role='alert' hidden></p><div class='wp-actions'><button type='button' class='pill' "
                "data-wp-cancel>Cancelar</button><button type='submit' class='pill wp-save'><span class='label'>Guardar"
                "</span></button></div></form>")
    numbers = ("<details class='wp-more' data-wp-more" + ("" if week.planned else " hidden") + "><summary>Cuántas series suma "
               "cada músculo</summary><p class='sub muted' data-wp-said data-wp-full='Una semana completa con este plan.'>Esta "
               f"semana: lo que ya hiciste y lo que queda del plan.</p>{_wp_sets(week, groups, avance.goals(a))}"
               "<p class='wp-legend'><span class='wp-key-done'><i class='wp-done'></i>Hechas</span><span><i class='wp-left'></i>"
               f"Por hacer</span><span><i class='wp-goal'></i>Su meta</span></p>"
               "<p class='fine'>Series duras, contando las que hiciste la última vez en cada rutina. Cada una suma 1 al "
               "músculo principal y ½ a los secundarios.</p></details>")
    own = _esc(_json({k: {g: v for g, v in sets.get(k, {}).items()} for k in {**routines, **dict.fromkeys(
        a.week_plan.values())}}))
    return (f"<section class='card wp-card' id='plan-semana' data-wp data-wp-sets='{own}'><div class='plan-head'><div>"
            f"<h3>Tu semana de gimnasio</h3><p class='sub muted'>{_esc(sub)}</p></div>{edit}</div>{body}{form}{numbers}"
            "</section>")


def _gym_by_watch(a: Analysis, *, below: bool = False) -> str:
    """Entrenas fuerza y no usas Hevy: lo que sabe el reloj, sin recordarte lo que falta. ``below``: va debajo de «Gimnasio», sin repetir el título."""
    sessions = [x for x in a.activities if insights.is_strength(x)]
    if not insights.focus(a).lifter:
        return ""
    week, month = _week_hours(a, sessions)
    last = date.fromisoformat(sessions[-1].date)
    tiles = [
        _tile("Sesiones · esta semana", fmt(len(week), 0),
              f"<p class='sub'>promedio de las 4 anteriores: {fmt(len(month) / 4)}</p>",
              help_text="de fuerza, en tu reloj"),
        _tile("Tiempo · esta semana", _hours(sum(week)),
              f"<p class='sub'>promedio: {_hours(sum(month) / 4)} por semana</p>",
              help_text=f"la última, {_ago(last, a.today.date)}"),
    ]
    return _group("Según tu reloj" if below else "Gimnasio", "Tus sesiones de fuerza." if below else "Tus sesiones de fuerza, según tu reloj.",
                  f"<div class='kpis'>{''.join(tiles)}</div>", group_id="fuerza")


def _ago(day: date, today: date) -> str:
    days = (today - day).days
    if days <= 0:
        return "hoy"
    if days == 1:
        return "ayer"
    if days < 14:
        return f"hace {days} días"
    if days < 60:
        return f"hace {days // 7} semanas"
    return f"el {fmt_short(day, today)}"


READY_TEXT = {
    "bien": "Hoy amaneciste bien: si toca subir, sube.",
    "atencion": "Hoy {reason}: progresa, pero si la primera serie se siente pesada, quédate con el peso de la última vez.",
    "baja": "Hoy {reason}: no subas pesos; repite los de la última vez.",
}
READY_SCALE = {"bien": 1, "atencion": 3, "baja": 4}


def _picture(pictures: dict[str, str], exercise: str) -> str:
    """La miniatura de Hevy. Sin imagen (un ejercicio tuyo, o sin llave), nada."""
    url = pictures.get(gym.plain(exercise) or exercise)
    return (f"<img class='ex-pic' src='{_esc(url)}' alt='' width='44' height='44' loading='lazy' decoding='async' "
            "referrerpolicy='no-referrer'>") if url else ""


def _same_row(q: iguales.Question, pictures: dict[str, str], today: date) -> str:
    """Un ejercicio y en cuáles de tus gimnasios es el mismo."""
    several = len(q.gyms) > 2
    keys = {g.key for g in q.gyms}
    same = (q.same or frozenset()) & keys
    now = "" if q.pending else "todos" if same == keys else "algunos" if len(same) > 1 else "ninguno"
    options = [("todos", "Todos iguales" if several else "Iguales"), ("ninguno", "Todos distintos" if several else "Distintos")]
    if several:
        options.insert(1, ("algunos", "Algunos"))
    buttons = "".join(f"<button type='button' data-eq-to='{k}' aria-pressed='{'true' if k == now else 'false'}'>{t}</button>"
                      for k, t in options)
    where = "".join(f"<li><span>{_esc(g.label)}</span> <b>{_esc(g.sets)}</b> <small>{_ago(g.last, today)}</small></li>" for g in q.gyms)
    chips = ("<div class='eq-some' data-eq-some" + ("" if now == "algunos" else " hidden") + "><p>Marca los que son iguales entre sí:</p>"
             + "".join(f"<label><input type='checkbox' value='{_esc(g.key)}'{' checked' if g.key in same else ''}> {_esc(g.label)}</label>"
                       for g in q.gyms) + "</div>") if several else ""
    before = ("<p class='eq-new'>Apareció un gimnasio nuevo. "
              + (f"Antes dijiste que es igual en {_esc(join_words([g.label for g in q.gyms if g.key in same]))}." if len(same) > 1
                 else "Antes dijiste que son distintos.") + "</p>") if q.pending and q.same is not None else ""
    return (f"<li class='eq-row' data-eq='{_esc(q.key)}' data-eq-gyms='{_esc(_json([g.key for g in q.gyms]))}'>"
            f"<div class='eq-top'>{_picture(pictures, q.exercise)}<div><h4>{_esc(q.exercise)}</h4><ul>{where}</ul></div></div>{before}"
            f"<div class='seg' role='group' aria-label='{_esc(q.exercise)}'>{buttons}</div>{chips}</li>")


def _same_card(a: Analysis) -> tuple[str, bool]:
    """«¿Es el mismo en tus gimnasios?»: (la tarjeta, si falta responder algo)."""
    found = iguales.questions(a)
    if not found:
        return "", False
    pictures, today = gym.pictures(a.gym), a.today.date
    waiting, done = [q for q in found if q.pending], [q for q in found if not q.pending]
    count = f"{len(waiting)} ejercicio{'s' if len(waiting) != 1 else ''}"

    def rows(items: Sequence[iguales.Question]) -> str:
        return f"<ul class='eq-list'>{''.join(_same_row(q, pictures, today) for q in items)}</ul>"

    inside = rows(waiting) if waiting else ""
    if done:
        inside += (f"<h4 class='eq-done'>Ya respondidos ({len(done)})</h4>" if waiting else "") + rows(done)
    return (f"<section class='card eq-card' id='ejercicios-iguales'><h3>¿Es el mismo en tus gimnasios?</h3>"
            "<p class='sub muted'>Si un ejercicio pesa igual en dos gimnasios, dilo aquí y compartirán historial, metas y récords. "
            "Mientras no respondas, cada gimnasio va por separado.</p>"
            f"<details{' open' if waiting else ''}><summary>{f'Responder: falta{"n" if len(waiting) != 1 else ""} {count}' if waiting else 'Ver o cambiar mis respuestas'}</summary>"
            f"<form data-eq-form novalidate>{inside}<p class='wp-error' role='alert' hidden></p><div class='eq-save' hidden>"
            "<span data-eq-count></span><button type='submit' class='pill'><span class='label'>Guardar</span></button></div></form>"
            "</details></section>"), bool(waiting)


def _pg_select(name: str, label: str, options: Sequence[tuple[str, str]], now: str, more: str = "") -> str:
    inside = "".join(f"<option value='{_esc(k)}'{' selected' if k == now else ''}>{_esc(t)}</option>" for k, t in options)
    return f"<label><span>{label}</span><select name='{name}' data-pg='{name}'{more}>{inside}</select></label>"


def _pg_pick(name: str, label: str, options: Sequence[tuple[str, str, str]], now: str, css: str) -> str:
    """Una pregunta corta, con todas sus respuestas a la vista: (valor, respuesta, detalle o dibujo). El valor lo guarda el select escondido."""
    inside = "".join(f"<button type='button' data-pick='{_esc(k)}' aria-pressed='{'true' if k == now else 'false'}'>{more if more.startswith('<') else ''}<b>{_esc(t)}</b>"
                     f"{f'<small>{_esc(more)}</small>' if more and not more.startswith('<') else ''}</button>" for k, t, more in options)
    kept = "".join(f"<option value='{_esc(k)}'{' selected' if k == now else ''}></option>" for k, _, _ in options)
    return (f"<div class='pg-pick {css}' role='group' aria-label='{_esc(label)}'><h4>{label}</h4><select name='{name}' data-pg='{name}' hidden>{kept}</select>"
            f"<div>{inside}</div></div>")


def _pg_checks(name: str, options: Sequence[tuple[str, str]], now: Sequence[str]) -> str:
    return "".join(f"<label class='pg-chip'><input type='checkbox' data-pg-many='{name}' value='{_esc(k)}'{' checked' if k in now else ''}>"
                   f"<span>{_esc(t)}</span></label>" for k, t in options)


def _pg_gym(name: str, gear: Sequence[str], *, on: bool, new: bool = False, single: bool = False) -> str:
    """Un gimnasio del formulario: si entrenas ahí y qué equipo tiene."""
    if new:
        head = "<input type='text' data-pg-name maxlength='40' placeholder='Nombre del gimnasio' aria-label='Nombre del gimnasio' autocomplete='off'>"
    elif single:
        head = "<b>Tu gimnasio</b>"
    else:
        head = f"<label class='pg-on'><input type='checkbox' data-pg-here{' checked' if on else ''}><b>{_esc(name)}</b></label>"
    checks = _pg_checks("equipo", [(k, t) for k, (t, _) in programa.EQUIPMENT.items()], gear)
    return (f"<fieldset data-pg-gym='{_esc(name)}'{' hidden data-pg-new' if new else ''}><div class='pg-gym-head'>{head}</div>"
            f"<div class='pg-chips' data-pg-gear{'' if on or new else ' hidden'}>{checks}</div></fieldset>")


def _program_form(a: Analysis, every: Sequence[programa.Program]) -> str:
    """Lo que Pulsar necesita saber para sugerirte rutinas."""
    mine = {p.place: p.settings for p in every}
    places = list(dict.fromkeys([*programa.places_of(a.gym), *(s.place for s in mine.values() if s.place)]))
    s = every[0].settings if every else programa.Settings()
    splits = _esc(_json({str(d): list(k) for d, k in programa.BY_DAYS.items()}))
    levels = [(k, *t.rstrip(")").split(" (")) for k, t in programa.LEVELS.items()]
    first = [
        _pg_pick("dias", "Días por semana", [(str(d), str(d), "") for d in programa.BY_DAYS], str(s.days), "is-num"),
        _pg_pick("minutos", "Minutos por sesión, sin calentar", [(str(k), str(k), "") for k in programa.MINUTES], str(s.minutes), "is-num"),
        _pg_pick("meta", "Tu meta", [(k, t, f"<svg viewBox='0 0 24 24' aria-hidden='true'>{GOAL_ICONS[k]}</svg>") for k, t in programa.GOALS.items()], s.goal, "is-goal"),
        _pg_pick("nivel", "Tu nivel", [(k, t, more) for k, t, more in levels], s.level, "is-level"),
    ]
    more = [
        _pg_select("division", "Cómo repartir la semana", list(programa.SPLITS.items()), s.split, f" data-pg-splits='{splits}'"),
        *([_pg_select("iguales", "Ejercicios en tus gimnasios", list(programa.SAME.items()), s.same)] if len(places) > 1 else []),
        _pg_select("nuevos", "Ejercicios nuevos", list(programa.NEWS.items()), s.news),
        _pg_select("cambio", "Cambiar de ejercicios", list(programa.CHANGE.items()), s.change),
        _pg_select("descanso", "Descanso entre series", list(programa.RESTS.items()), s.rest),
        _pg_select("descarga", "Semana de descarga", list(programa.DELOAD.items()), s.deload),
    ]
    gyms = "".join(_pg_gym(x, mine[gym.plain(x)].equipment if gym.plain(x) in mine else programa.default_equipment(a.gym, x),
                           on=gym.plain(x) in mine or not mine and i < programa.MAX_GYMS) for i, x in enumerate(places))
    if not places:
        gyms = _pg_gym("", mine[""].equipment if "" in mine else programa.default_equipment(a.gym, ""), on=True, single=True)
    care = _pg_checks("cuidar", [(k, t) for k, (t, _) in programa.CARE.items()], s.care)
    said = ("Las rutinas son las mismas en todos, con los pesos de cada uno. Marca dónde entrenas y qué hay en cada lugar." if len(places) > 1
            else "Marca qué hay. Si entrenas en otro lugar, agrégalo: cada uno lleva sus pesos." if places else
            "Marca qué hay. ¿Entrenas en más de uno? Termina el nombre de tus rutinas con el gimnasio, como «Tirón (Centro)», y cada uno tendrá su set.")
    add = (_pg_gym("", programa.default_equipment((), ""), on=True, new=True)
           + "<button type='button' class='pg-add' data-pg-add>+ Agregar otro gimnasio</button>") if places and len(places) < programa.MAX_GYMS else ""
    return (f"{''.join(first)}<div class='pg-gyms'><h4>Tus gimnasios</h4><p>{said}</p>{gyms}{add}</div>"
            f"<details class='pg-extra'><summary>Más opciones</summary><div class='pg-fields'>{''.join(more)}</div>"
            f"<div class='pg-gyms'><h4>Zonas que quieres cuidar</h4><div class='pg-chips'>{care}</div>"
            "<p>Deja fuera los ejercicios que más las cargan. No reemplaza a un médico: si algo te duele, consúltalo.</p></div></details>")


GOAL_ICONS = {"musculo": ST_ICONS["pesos"], "fuerza": ST_ICONS["fuerza"],
              "grasa": "<path d='M12 3.5c.6 3.6 5 5.2 5 10a5 5 0 0 1-10 0c0-2 1-3.200 2-4 .2 1.300.8 2 1.600 2.300C10.300 8.500 10.600 5.800 12 3.500z'/>",
              "correr": "<path d='M3 13h4l2.500-6 4 11 2.500-5H21'/>"}
PG_ICONS = {"mio": "<path d='M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4'/>",
            "pulsar": "<path d='M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z'/>"}


def _program_card(a: Analysis) -> str:
    """«¿Quién arma tus rutinas?»: la elección es tuya y se cambia cuando quieras."""
    every = programa.programs(a)
    plan = every or programa.saved(a)  # el que está en uso o el que dejaste guardado
    now = "pulsar" if every else "mio"
    ways = (("mio", "Las armo yo", "Pulsar adapta pesos, series, repeticiones y descansos."),
            ("pulsar", "Que las sugiera Pulsar", "Vuelve a tu plan guardado, sin responder de nuevo." if plan and not every else
             "Te propone rutinas y ejercicios. Cambias lo que quieras."))
    who = "".join(f"<label><input type='radio' name='modo' value='{k}'{' checked' if k == now else ''}><svg viewBox='0 0 24 24' aria-hidden='true'>"
                  f"{PG_ICONS[k]}</svg><span><b>{t}</b><small>{d}</small></span></label>" for k, t, d in ways)
    status = edit = ""
    if plan:
        p = plan[0]
        s = p.settings
        turn = f"Los ejercicios cambian el {fmt_short(p.changes_on, a.today.date)}" if p.changes_on else "Los ejercicios no cambian solos"
        rest = [f"Descarga el {fmt_short(p.deload_on, a.today.date)}"] if p.deload_on and every else []
        block = 6 if s.change == "seis" else 0  # las semanas con los mismos ejercicios
        at = (p.week - 1) % block + 1 if block else p.week
        steps = f"<div class='st-steps' aria-hidden='true'>{''.join(f'<i{' class=on' if i < at else ''}></i>' for i in range(block))}</div>" if block and every else ""
        facts = ((str(s.days), "día por semana" if s.days == 1 else "días por semana"), (str(s.minutes), "minutos por sesión"),
                 (f"{at}<small> de {block}</small>" if block else str(at), "semanas con estos ejercicios" if block else "semana del plan"))
        where = f"<p class='st-where'>{_esc(join_words([x.settings.place for x in plan]))}</p>" if s.place else ""
        resume = "" if every else ("<p class='pg-kept'><b>Tu plan está guardado.</b> Al volver sigue donde lo dejaste, con los ejercicios que cambiaste y "
                                   "los que vetaste.</p>")
        status = (f"<div class='pg-now' data-pg-now>{resume}<div class='st-plan'><small>{_esc(programa.GOALS[s.goal])}</small><h4>{_esc(programa.SPLITS[s.split])}</h4>{where}"
                  f"<ul>{''.join(f'<li><b>{n}</b><span>{t}</span></li>' for n, t in facts)}</ul>{steps}"
                  + (f"<p class='st-turn'>{_esc(' · '.join([turn, *rest]))}</p>" if every else "") + "</div></div>")
        edit = ("<button type='button' class='pill pg-drop' data-pg-drop>Borrar mi plan</button>"
                "<button type='button' class='pill' data-pg-edit>Cambiar mis respuestas</button>")
    again = ("<p class='pg-again'>Al guardar se arma de nuevo. Los ejercicios que cambiaste a mano se quedan mientras su rutina siga existiendo; los vetados siguen "
             "vetados y tu historial no se toca.</p>") if plan else ""
    return (f"<section class='card pg-card' id='quien-arma' data-pg-now-mode='{now}'{' data-pg-has' if plan else ''}><h3>¿Quién arma tus rutinas?</h3>"
            f"<form class='pg-form' data-pg-form novalidate><div class='pg-who' role='radiogroup' aria-label='Quién arma tus rutinas'>{who}</div>{status}"
            f"<div class='pg-more' data-pg-more hidden>{_program_form(a, plan)}{again}</div>"
            f"<p class='wp-error' role='alert' hidden></p><div class='wp-actions'>{edit}<button type='submit' class='pill wp-save' data-pg-save hidden>"
            "<span class='label'>Guardar</span></button></div></form></section>")


def _half(value: float) -> str:
    return fmt(value, 0 if value == int(value) else 1)


def _sets_said(value: float) -> str:
    return f"{_half(value)} {'serie' if value == 1 else 'series'}"


def _where_sets_go(found: programa.Detail, images: Mapping[str, str]) -> str:
    """El detalle de un músculo: qué parte trabaja cada ejercicio, en qué rutina y con cuántas series."""
    out = "".join((f"<h6>{_esc(label)}<b>{_sets_said(n)}</b></h6>" if label else "")
                  + "<ul>" + "".join(f"<li>{_face(images.get(name, ''))}<span>{_esc(name)}<small>{_esc(day)}</small></span><b>{sets}</b></li>" for name, day, sets in rows) + "</ul>"
                  for label, n, rows in found.parts)
    if found.aside > 0:
        out += f"<p>{_sets_said(found.aside)} de paso, con ejercicios de otros músculos (cada una vale media).</p>"
    if found.missing:
        out += f"<p class='pg-miss'>Sin ejercicio esta semana: {_esc(join_words(found.missing))}.</p>"
    return f"<div class='pg-in'>{out}</div>"


def _program_weeks(every: Sequence[programa.Program], pictures: Mapping[str, str]) -> str:
    """Las series de una semana contra la meta de cada músculo, y por qué esa meta. Una sola vez si en tus gimnasios son las mismas."""
    seen: dict[tuple, list[programa.Program]] = {}
    images = {s.chosen.name: gym.safe_image(s.chosen.image or pictures.get(s.chosen.key, "")) for p in every for r in p.routines for s in r}
    for p in every:
        counts = programa.allocate(p)
        seen.setdefault(tuple((g, v, programa.detail(p, counts, g)) for g, v, _ in programa.short(p, counts)), []).append(p)
    out = []
    for key, same in seen.items():
        p, rows = same[0], []
        for g, value, parts in key:
            goal, aim = p.goal(g), p.aims.get(g)
            why = "no te interesa: solo trabaja de paso" if not goal else ""
            if aim and goal and aim.why:
                why = (f"{'+' if aim.delta > 0 else '−'}{_half(abs(aim.delta))} · " if aim.delta else "") + aim.why
            if g in p.settings.focus and not any(gym.group_of(s.chosen.muscle) == g for r in p.routines for s in r):
                why = "No encontré ejercicios con tu equipo. Márcalo en «Cambiar mis respuestas»."
            rows.append(f"<li{' class=pg-low' if goal and value < goal * 0.7 else ' class=pg-off' if not goal else ''}><details><summary><span>{gym.GROUP_LABELS[g]}</span>"
                        f"<i><em style='width:{min(value / goal, 1) if goal else 0:.0%}'></em></i><b>{_half(value)}<small>{f'/{_half(round(goal))}' if goal else ''}</small></b>"
                        f"{f'<small class=pg-why>{_esc(why)}</small>' if why else ''}</summary>{_where_sets_go(parts, images)}</details></li>")
        honest = programa.advice_for(p, programa.allocate(p))
        label = f"<h5>{_esc(join_words([x.settings.place for x in same]))}</h5>" if len(seen) > 1 else ""
        out.append(f"{label}<p class='pg-tip'>Toca un músculo para ver qué parte trabaja cada serie.</p><ul class='pg-bars'>{''.join(rows)}</ul>{f'<p class=pg-honest>{honest}</p>' if honest else ''}")
    return "".join(out)


MUSCLE_MOVES = {"trapecios": "Subir los hombros", "abductores": "Abrir las piernas", "aductores": "Cerrar las piernas"}  # sus nombres se confunden
MUSCLE_WAYS = (("mas", "Más"), ("", "Normal"), ("no", "No"))


MUSCLE_PARTS = (("Torso", ("pecho", "espalda", "trapecios", "hombros", "abdomen")), ("Brazos", ("biceps", "triceps", "antebrazos")),
                ("Piernas", ("cuadriceps", "isquios", "gluteos", "aductores", "abductores", "pantorrillas")))


def _choice_body(more: Sequence[str], no: Sequence[str]) -> str:
    """El cuerpo pintado con lo que elegiste para cada músculo; entreno.js lo repinta al tocar."""
    paint = ";".join(f"--g-{k}:var(--mu-{'mas' if k in more else 'no' if k in no else 'normal'})" for k in avance.CHOICE)
    return (f"<svg class='bm-mini' data-mu-body viewBox='0 0 372 410' aria-hidden='true' style='{paint}'><use href='#bm-f' width='184' height='410'/>"
            "<use href='#bm-b' x='188' width='184' height='410'/></svg>")


def _choice_said(a: Analysis) -> str:
    more, no = avance.muscles(a.program)
    names = (lambda keys: join_words([gym.GROUP_LABELS[k].lower() for k in keys]))
    return ". ".join([*([f"Más {names(more)}"] if more else []), *([f"Sin {names(no)}"] if no else [])]) or "Todos parejo"


def _muscle_choice(a: Analysis) -> str:
    """Qué músculos quieres potenciar y cuáles no te interesan. Vale para tus rutinas y para las de Pulsar."""
    more, no = avance.muscles(a.program)
    rows, usual, found = {}, gym.weekly_group_sets(a.gym, a.today.date), {x.key: x for x in avance.trends(a)}
    for x in (found.get(k) or avance.Trend(k, None, 0, usual.get(k, 0.0), 0.0) for k in avance.CHOICE):
        now = "mas" if x.key in more else "no" if x.key in no else ""
        said = [avance.STATES[x.state] + (f" {fmt(x.change, 0, signed=True)}%" if x.change is not None and x.state != avance.FLAT else "")] if x.change is not None else []
        said += [_sets_said(round(x.usual * 2) / 2)] if x.usual else []
        said = [MUSCLE_MOVES[x.key], *said] if x.key in MUSCLE_MOVES else said
        ways = "".join(f"<button type='button' data-mu-to='{k}' aria-pressed='{'true' if k == now else 'false'}'>{t}</button>" for k, t in MUSCLE_WAYS)
        rows[x.key] = (f"<li data-mu='{x.key}' data-mu-now='{now}'><span><b>{gym.GROUP_LABELS[x.key]}</b><small>{_esc(' · '.join(said)) or 'Todavía sin datos'}</small></span>"
                    f"<div class='seg' role='group' aria-label='{gym.GROUP_LABELS[x.key]}'>{ways}</div></li>")
    parts = "".join(f"<h5>{title}</h5><ul>{''.join(rows[k] for k in keys)}</ul>" for title, keys in MUSCLE_PARTS)
    key = "".join(f"<li><i class='is-{css}'></i><span><b>{t}</b> {about}</span></li>" for css, t, about in
                  (("mas", "Más", "va primero y lleva más series"), ("normal", "Normal", "su parte de siempre"), ("no", "No", "no le busco series")))
    return (f"<div class='mu' data-mu-box><div class='mu-map'>{_choice_body(more, no)}<ul>{key}</ul></div>"
            f"<p>Al lado de cada músculo, cómo va tu fuerza y tus series por semana.</p>{parts}"
            "<div class='wp-actions'><button type='button' class='pill wp-save' data-mu-save hidden>Guardar</button></div></div>")


def _exercise_table(a: Analysis, data: dict[str, Any]) -> str:
    """La entrada a la tabla de ejercicios: todos, con una columna por gimnasio."""
    gyms = data["g"]
    some = [(g["l"], len(g["v"])) for g in gyms.values()]
    said = " · ".join(f"{n} vetados en {label}" if label else f"{n} vetados" for label, n in some if n) or "Ninguno vetado"
    return (f"<button type='button' class='gy-go st-row' data-table-open>{_st_icon('lista')}<span><b>Ejercicios que me recomienda</b><small>{len(data['x'])} ejercicios · {_esc(said)}</small></span></button>")


NO_PICTURE = ("<svg class='ex-none' viewBox='0 0 24 24' aria-hidden='true'><path d='M3 9.5v5M6 7v10M18 7v10M21 9.5v5M6 12h12'/></svg>")


def _face(image: str) -> str:
    """La imagen del ejercicio en Hevy. Si Hevy no tiene (uno creado por ti), una mancuerna."""
    picture = (f"<img class='ex-pic' src='{_esc(image)}' alt='' width='60' height='60' loading='lazy' decoding='async' referrerpolicy='no-referrer'>"
               if image else "")
    return f"<span class='ex-face'>{NO_PICTURE}{picture}</span>"


def _ban_buttons(key: str, place: str, label: str) -> str:
    """Vetar un ejercicio: aquí o en todos tus gimnasios."""
    one = f"<button type='button' data-ban='{_esc(key)}' data-where='{_esc(place)}'>No está en {_esc(label)}</button>" if place else ""
    return f"{one}<button type='button' data-ban='{_esc(key)}' data-where='{programa.EVERYWHERE}'>{'No me gusta' if place else 'No me lo recomiendes'}</button>"


def _swap_picker(a: Analysis, slot: programa.Slot, place: str, every: Sequence[programa.Program], sets: int) -> str:
    """Los ejercicios por los que puedes cambiar este, cada uno con su figura, y en qué gimnasios vale el cambio."""
    here = next(p for p in every if p.place == place)
    day = int(slot.key.split("-")[0])
    elsewhere = {x.chosen.key: here.names[d] for d, r in enumerate(here.routines) if d != day for x in r}
    mine, group = partes.label(slot.chosen.name, slot.chosen.muscle), gym.group_of(slot.chosen.muscle)
    zones: dict[str, list[str]] = {mine: []}  # primero, los de la misma parte
    for o in slot.options:
        now, zone = o.key == slot.chosen.key, partes.label(o.name, o.muscle)
        said = "el de ahora" if now else f"{o.sessions} {'sesión' if o.sessions == 1 else 'sesiones'}" if o.sessions else "nuevo para ti"
        said += f" · {catalogo.FATIGUE[o.fatigue].lower()}" if o.fatigue != slot.chosen.fatigue else ""
        if o.key in elsewhere and not now:
            said += f" · está en {elsewhere[o.key]}"
        zones.setdefault(zone, []).append(
            f"<label class='sw-o' data-part='{_esc(zone)}' data-parts='{' '.join(partes.of(o.name, o.muscle))}'><input type='radio' name='sw-{_esc(place.replace(' ', '-'))}-{slot.key}' "
            f"value='{_esc(o.key)}'{' checked' if now else ''}>{_face(gym.safe_image(o.image))}<b>{_esc(o.name)}</b><small>{_esc(said)}</small></label>")
    split = any(zones)  # algún ejercicio dice su parte
    cards = [(f"<p class='sw-part'>{_esc(zone or 'Otros')}{' <small>la misma de ahora</small>' if zone == mine and zone and len(zones) > 1 else ''}</p>" if split else "")
             + "".join(found) for zone, found in sorted(zones.items(), key=lambda z: (z[0] != mine, not z[0]))]
    rest = {part for r in here.routines for x in r if x.key != slot.key and gym.group_of(x.chosen.muscle) == group for part in partes.of(x.chosen.name, x.chosen.muscle)}
    alone = [[k, label] for k, label in partes.PARTS.get(group, ()) if k in partes.of(slot.chosen.name, slot.chosen.muscle) and k not in rest]
    twins = [{"g": t.place, "l": t.label, "s": t.slot, "n": t.now, "c": list(t.can)} for t in programa.twins(a, every, here, slot)]
    where = ("<div class='sw-where' data-swap-where hidden><p data-swap-said></p><div class='seg' role='group' aria-label='Dónde cambiarlo'>"
             f"<button type='button' data-swap-to='uno' aria-pressed='false'>Solo en {_esc(here.settings.place)}</button>"
             f"<button type='button' data-swap-to='todos' aria-pressed='true'></button></div></div>") if twins else ""
    find = "<button type='button' class='sw-find' data-find-open>Buscar otro ejercicio</button>" if a.exercise_list else ""
    return (f"<fieldset class='sw' data-swap='{slot.key}' data-gym='{_esc(place)}' data-swap-group='{gym.group_of(slot.chosen.muscle)}' data-swap-sets='{sets}' data-swap-alone='{_esc(_json(alone))}' "
            f"data-swap-all='{int(here.settings.same == 'si')}' data-swap-twins='{_esc(_json(twins))}'><legend>Cambiar por</legend><div class='sw-list'>{''.join(cards)}</div>{find}"
            f"<p class='sw-note' data-swap-note hidden></p>{where}</fieldset>")


FINDER = ("<dialog class='finder' data-finder aria-label='Buscar ejercicio'><header><button type='button' class='plan-back' data-find-close>Volver</button>"
          "<h3>Buscar ejercicio</h3><input type='search' data-find-text placeholder='Nombre, músculo o equipo' aria-label='Buscar ejercicio' autocomplete='off' "
          "enterkeyhint='search'><div class='finder-by'><select data-find-muscle aria-label='Músculo'><option value=''>Todos los músculos</option></select>"
          "<select data-find-gear aria-label='Equipo'><option value=''>Todo el equipo</option></select></div></header>"
          "<ul data-find-list></ul><button type='button' class='pill' data-find-more hidden>Ver más</button></dialog>")


def _gym_data(data: dict[str, Any]) -> str:
    """Los datos para entrenar, buscar ejercicios y la tabla (entrenar.py): una sola vez en la página."""
    return f"<div hidden data-gym-data='{_esc(_json(data))}'></div>{FINDER}"


def _load_button(x: progresion.Advice) -> str:
    """Decir si es unilateral y cuánto salta el peso (la hoja la abre entreno.js)."""
    if x.kind != "peso":
        return ""
    return f"<button type='button' class='ex-load' data-load='{_esc(gym.plain(x.exercise) or x.exercise)}'>Unilateral y salto de peso</button>"


def _loads_list(a: Analysis) -> str:
    """Tus ejercicios con peso: cuáles son unilaterales y cuánto salta cada uno."""
    found = pesos.rows(a.gym, a.loads, a.today.date)
    if not found:
        return ""
    pictures = gym.pictures(a.gym)
    names = {gym.plain(p): p for p in programa.places_of(a.gym)}

    def general(entry: Mapping[str, Any], first: str, none: str) -> str:
        said = [first] if entry.get("lados") == 2 else []
        for place, step in (entry.get("saltos") or {}).items():
            said.append(" ".join(filter(None, [names.get(place, ""), f"{gym.kg(step[0])} a {gym.kg(step[-1])} kg" if isinstance(step, list) else f"de a {gym.kg(step)} kg"])))
        return " · ".join(said) or none

    shared = [("*", "Todas las mancuernas", general(a.loads.dumbbells, "Anotas las dos sumadas", "Dime si anotas el peso de una o de las dos"))]
    if a.loads.pulleys or any(x.family == "poleas" for x in found):
        shared.append(("*p", "Todas las poleas", general(a.loads.pulleys, "Los de un brazo, sumados", "La torre, no las máquinas con cable")))
    rows = "".join(f"<li><button type='button' data-load='{_esc(x.key)}'>{_picture(pictures, x.exercise)}<span><b>{_esc(x.exercise)}</b>"
                   f"<small>{_esc(x.said) or 'Automático'}</small></span></button></li>" for x in found)
    return ("<p class='sub muted'>Marca los que haces de un lado a la vez y pon el salto más parecido al de cada máquina. Si después anotas otro peso, Pulsar lo aprende.</p>"
            "<ul class='ld-list'>" + "".join(f"<li class='ld-all'><button type='button' data-load='{key}'><span><b>{name}</b><small>{_esc(said)}</small></span></button></li>"
                                             for key, name, said in shared) + f"{rows}</ul>")


def _slot_tools(a: Analysis, slot: programa.Slot, x: programa.Suggested, place: str, every: Sequence[programa.Program]) -> str:
    """Cambiar el ejercicio por otro del mismo músculo, o vetarlo."""
    sets = len(next((e.series for s, e in programa.pairs(x) if s and s.key == slot.key), ()))
    swap = _swap_picker(a, slot, x.place, every, sets) if len(slot.options) > 1 or a.exercise_list else ""
    return (f"<details class='ex-more ex-edit'><summary>Cambiar o vetar</summary>{swap}<div class='ex-bans'>"
            f"{_ban_buttons(slot.chosen.key, x.place, place)}</div></details>")


PENDING = "<div data-train-pending></div>"  # lo llena entreno.js: el entrenamiento en curso y lo que falta subir
REST_SETTINGS = f"<button type='button' class='gy-go st-row' data-train-settings>{_st_icon('sonido')}<span><b>Sonido, descansos y pantalla</b><small>Para cuando entrenas con Pulsar</small></span></button>"

# Guardar lo que cambiaste en las rutinas sugeridas, todo junto: en el iPhone cada guardado tarda cerca de un minuto.
EDIT_BAR = ("<form class='pg-bar' data-pg-edits data-pg-bar novalidate hidden><span data-pg-count></span><p class='wp-error' role='alert' hidden></p>"
            "<button type='button' class='pill' data-pg-undo>Deshacer</button><button type='submit' class='pill wp-save' data-pg-save>"
            "<span class='label'>Guardar</span></button></form>")


def _at_gym(place: str) -> str:
    """De qué gimnasio es. Lo que no dice ninguno se ve en todos."""
    return f" data-gym='{_esc(place)}'" if place else ""


def _faces(found: Sequence[tuple[str, str]], most: int = 5) -> str:
    """Los ejercicios de una rutina, de un vistazo."""
    more = f"<span class='rt-plus'>+{len(found) - most}</span>" if len(found) > most else ""
    return f"<div class='rt-faces' aria-hidden='true'>{''.join(_face(image) for _, image in found[:most])}{more}</div>" if found else ""


def _lead_card(key: str, name: str, place: str, sets: Mapping[str, float], said: str, *, tag: str, why: str = "", hidden: bool = False, index: int | None = None,
               faces: str = "", in_app: bool = False, pilot: str = "", care: str = "") -> str:
    """La rutina que toca: lo primero, y lo único grande. Desde aquí se empieza o se omite; con Hevy, también se ve qué cambia y si ya está allá (``pilot``)."""
    muscles_ = join_words([gym.GROUP_LABELS[g].lower() if i else gym.GROUP_LABELS[g] for i, (g, _) in enumerate(sorted(sets.items(), key=lambda x: -x[1])[:3]) if g in gym.GROUP_LABELS])
    skip = "<button type='button' class='rt-skip' data-rt-skip>Omitir</button>" if index is not None else ""
    do = f"<div class='rt-do'><button type='button' class='rt-go' data-train-start='{_esc(key)}'>Empezar</button>{skip}</div>" if in_app else ""
    at = f" data-rt-i='{index}'" if index is not None else ""
    return (f"<article class='rt-lead' data-rt='{_esc(key)}'{at} data-next{_at_gym(place)}{' hidden' if hidden else ''}><button type='button' class='rt-open' data-rt-open>"
            f"<span><em data-rt-tag>{_esc(tag)}</em><b>{_esc(name)}</b><small>{_esc(muscles_)}</small><small>{_esc(said)}</small>"
            f"<small data-rt-why>{_esc(why)}</small></span>{cuerpo.mini(sets)}</button>{care}{pilot or faces + do}</article>")


def _row_card(key: str, name: str, place: str, said: str, *, tag: str = "", hidden: bool = False, index: int | None = None) -> str:
    """Las demás: una línea cada una."""
    at = f" data-rt-i='{index}'" if index is not None else ""
    return (f"<button type='button' class='rt-row' data-rt='{_esc(key)}'{at}{_at_gym(place)}{' hidden' if hidden else ''}><span><b>{_esc(name)}</b>"
            f"<small>{_esc(said)}</small></span>{f'<em>{_esc(tag)}</em>' if tag else ''}</button>")


def _hero(name: str, sets: Mapping[str, float], facts: Sequence[str], said: str) -> str:
    """Lo primero de una rutina abierta: cuál es y cuánto dura."""
    return (f"<header class='hero'><div><h4>{_esc(name)}</h4><p><b>{_esc(' · '.join(facts))}</b></p><p>{_esc(said)}</p></div>{cuerpo.mini(sets)}</header>")


def _session_fold(p: progresion.RoutinePlan, found: musculos.Advice | None) -> str:
    """Qué músculos trabaja esta sesión y cómo le viene a tu semana."""
    chips = "".join(f"<li>{gym.GROUP_LABELS[g]} <b>{fmt(n, 0 if n == int(n) else 1)}</b></li>" for g, n, _ in p.muscles)
    return _gy_fold("Músculos de esta sesión", f"<ul class='hero-m' aria-label='Series por músculo en esta sesión'>{chips}</ul>{_fit_line(p, found)}" if chips else "")


def _suggested_panel(a: Analysis, x: programa.Suggested, every: Sequence[programa.Program], *, hidden: bool, label: str,
                     found: musculos.Advice | None, pictures: dict[str, str], in_app: bool) -> str:
    today = a.today.date
    p = x.plan
    said = " · ".join([*([label] if label else []), f"la hiciste {_ago(x.last, today)}" if x.last else "primera vez"])
    rows = "".join(_exercise_row(e, today, {**pictures, **x.pictures}, warm=programa.warmup_sets(e, x.warmups.get(gym.plain(e.exercise) or e.exercise, 0)),
                                 tools=(_load_button(e) if slot else "") + ("" if not slot or slot.force else _slot_tools(a, slot, x, label, every)) if in_app else "", ban=slot.chosen.key if slot else "", slot=slot) for slot, e in programa.pairs(x))
    hero = _hero(x.name, {g: n for g, n, _ in p.muscles}, _facts(p), said)
    return (f"<div class='plan' data-plan-id='{_esc(p.key)}'{' hidden' if hidden else ''}{_at_gym(x.place)}>{hero}"
            f"<ol class='plan-list'>{rows}</ol>"
            + (f"<button type='button' class='plan-sort' data-ex-sort='{x.index}'>Reordenar ejercicios</button>" if in_app and len(p.exercises) > 1 else "")
            + f"{_session_fold(p, found)}</div>")


def _facts(p: progresion.RoutinePlan) -> list[str]:
    done = [x for x in p.exercises if not x.skipped and x.action != "pausa"]
    sets = sum(len(x.series) for x in done)
    return [*([f"{fmt(max(round(p.minutes / 5) * 5, 5), 0)} min"] if p.minutes else []), f"{len(done)} ejercicio{'s' if len(done) != 1 else ''}",
            f"{sets} serie{'s' if sets != 1 else ''}"]


def _history_chart(x: progresion.Advice, today: date) -> str:
    """Cómo has ido en este ejercicio: cada punto es tu mejor serie de una sesión, en su fecha.

    La altura junta el peso y las repeticiones (es el 1RM estimado), pero nunca se escribe ese número: son kilos que no
    levantaste. Lo que se lee es siempre una serie que hiciste de verdad."""
    if len(x.spark) < 3 or x.spark[0][0] == x.spark[-1][0]:
        return ""
    values = [v for _, v, _ in x.spark]
    low, high = min(values), max(values)
    middle, span = (low + high) / 2, max(high - low, high * 0.03, 1.0)  # un cambio ínfimo no se agranda
    start, days = x.spark[0][0], (x.spark[-1][0] - x.spark[0][0]).days
    dots = [((d - start).days / days * 100, 50 - (v - middle) / span * 74) for d, v, _ in x.spark]
    path = " ".join(f"{px:.1f},{py:.1f}" for px, py in dots)
    top = max(i for i, v in enumerate(values) if v == high)
    trend, word = "", ""
    if x.change is not None:
        trend = {progresion.UP: "up", progresion.DOWN: "down"}.get(x.way, "flat")
        word = {"up": f"▲ Subes {fmt(x.change, 0)}% en 6 semanas", "down": f"▼ Bajas {fmt(-x.change, 0)}% en 6 semanas",
                "flat": "= Estable en 6 semanas"}[trend]
    marks = "".join(f"<i class='hx-dot{' hx-top' if i == top else ''}{' hx-now' if i == len(dots) - 1 else ''}' "
                    f"style='left:{px:.1f}%;top:{py:.1f}%'></i>" for i, (px, py) in enumerate(dots))
    px, py = dots[top]
    side = " hx-left" if px > 70 else " hx-right" if px < 30 else ""
    about = "Cada punto es tu mejor serie de ese día" + (". Sube si haces más peso o más repeticiones." if x.kind == "peso" else ".")
    return (f"<div class='hx {trend}'><p class='hx-head'><span>Última vez <b>{_esc(x.spark[-1][2])}</b></span>"
            f"<em>{word}</em></p><div class='hx-plot' aria-hidden='true'><svg viewBox='0 0 100 100' preserveAspectRatio='none' {PLAIN}>"
            f"<polygon {PLAIN_AREA} points='0,100 {path} 100,100'/><polyline points='{path}'/></svg>{marks}"
            f"<span class='hx-best{side}' style='left:{px:.1f}%;top:{py:.1f}%'>tu mejor: {_esc(x.spark[top][2])}</span></div>"
            f"<p class='hx-days' aria-hidden='true'><span>{fmt_short(start, today)}</span><span>{len(dots)} sesiones</span>"
            f"<span>{fmt_short(x.spark[-1][0], today)}</span></p><p class='hx-about'>{about}</p></div>")


def _sets_table(x: progresion.Advice, warm: Sequence[tuple[float | None, int]]) -> str:
    """Las series de hoy, una por una, junto a las de la última vez: lo mismo que verás en Hevy."""
    still = x.action == tendon.HOLD
    weighted, timed, seen = x.kind in ("peso", "asistido"), x.kind == "tiempo" or still, bool(x.sessions and x.before)

    def row(mark: str, css: str, kilos: float | None, goal: str, before: str) -> str:
        weight = f"<td><b>{'—' if kilos is None else gym.kg(kilos)}</b></td>" if weighted else ""
        return f"<tr{f' class={css}' if css else ''}><td><i>{mark}</i></td>{f'<td>{_esc(before)}</td>' if seen else ''}{weight}<td><b>{goal}</b></td></tr>"

    rows = [row("C", "st-warm", kilos, f"{reps} rep." if still else str(reps), "") for kilos, reps in warm]
    for i, s in enumerate(x.series):
        low, high = s.reps or (0, 0)
        goal = gym.clock(s.seconds or tendon.HOLD_S) if timed else str(low) if low == high else f"{low}–{high}"
        rows.append(row("D" if s.kind == "dropset" else str(i + 1), "", s.weight, goal, x.before[i] if i < len(x.before) else "—"))
    head = ("<th>Serie</th>" + ("<th>La última vez</th>" if seen else "") + (f"<th>{'Ayuda kg' if x.kind == 'asistido' else 'Kg'}</th>" if weighted else "")
            + f"<th>{'Tiempo' if timed else 'Reps'}</th>")
    return f"<table class='st'><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>" if rows else ""


def _exercise_row(x: progresion.Advice, today: date, pictures: dict[str, str], *, warm: Sequence[tuple[float | None, int]] = (), tools: str = "",
                  ban: str = "", slot: programa.Slot | None = None) -> str:
    """Un ejercicio de la sesión: su imagen, qué hacer en cada serie y, si lo abres, el porqué y cómo vas."""
    facts, chart = [], _history_chart(x, today)
    if x.e1rm is not None and not chart:
        facts.append(f"tu máximo a 1 repetición sería de unos {fmt(x.e1rm, 0)} kg")
    if x.status:
        facts.append("se mantiene" if x.status == "estancado" else "bajando")
    if x.best and not chart:
        facts.append(f"récord {x.best}" + (", la última vez" if x.best_now else ""))
    if x.reps and x.sessions:
        facts.append(f"tu rango {x.reps[0]}–{x.reps[1]}" + (", sacado de tus subidas de peso" if x.learned else ""))
    if x.sessions:
        facts.append(f"{x.sessions} {'sesión' if x.sessions == 1 else 'sesiones'} en {x.shared or 'esta rutina'}")
    cost = ""
    if slot:  # lo que se sabe del ejercicio: cuánto cansa y, si lo hay, el estudio que lo comparó con otros
        good = catalogo.proven(slot.chosen.name, slot.chosen.muscle)
        cost = f"<p class='ex-cost' data-l='{slot.chosen.fatigue}'>{catalogo.FATIGUE[slot.chosen.fatigue]}{f' · {good}' if good else ''}</p>"
        if zone := partes.label(slot.chosen.name, slot.chosen.muscle):
            cost = f"<p class='ex-zone'>Trabaja más: <b>{_esc(zone[:1].lower() + zone[1:])}</b></p>{cost}"
    last = (f"<p class='ex-last'>Última vez, {_ago(x.last_day, today)}{f' en {_esc(x.last_at)}' if x.last_at else ''}: {_esc(x.last)}</p>"
            if x.sessions else "")
    notes = "".join(f"<p class='ex-note'>{_esc(n)}</p>" for n in x.notes)
    if x.spare:
        notes += (f"<div class='ex-busy'>{_face(x.spare.image)}<p>¿Ocupada? {_esc(x.spare.lead)}<b>{_esc(x.spare.exercise)}</b>"
                  f"<span>{_esc(_tight(x.spare.what))}</span></p></div>")
    hist = f"<p class='ex-hist'>{_esc(' · '.join(facts))}</p>" if facts else ""
    image = gym.safe_image(pictures.get(gym.plain(x.exercise) or x.exercise))
    trend = ""
    if x.change is not None and x.way in (progresion.UP, progresion.DOWN) and not (x.status == "bajando" and x.way == progresion.UP):  # no las dos cosas a la vez
        trend = f"<span class='ex-trend {'up' if x.change > 0 else 'down'}'>{'▲' if x.change > 0 else '▼'} {fmt(abs(x.change), 0)}%</span>"
    if x.force:  # el del foco de fuerza: sus series se ven sin abrir nada
        inside = "" if x.force == fuerza.WAIT else (f"<div class='ex-in'>{_sets_table(x, warm)}<p class='ex-effort'>{_esc(x.effort)}</p><p class='ex-why'>{_esc(x.why)}</p>{cost}"
                                                     + (f"<details class='ex-more'><summary>Cómo vas</summary>{last}{chart}{hist}</details>" if x.sessions else "") + f"{tools}</div>")
        return (f"<li class='ex is-force'{f' data-ban-item={chr(39)}{_esc(ban)}{chr(39)}' if ban else ''}{f' data-slot={chr(39)}{slot.key}{chr(39)}' if slot else ''}><details class='ex-d'>"
                f"<summary class='ex-top'>{fuerza_vista.head(x, _face(image))}</summary>{inside}</details>{fuerza_vista.after(x, slot, lambda name: _face(gym.safe_image(pictures.get(gym.plain(name) or name))))}</li>")
    mark = (f" data-ban-item='{_esc(ban)}'" if ban else "") + (f" data-slot='{slot.key}'" if slot else "")
    tag = f"<span class='ex-tag {x.direction}'>{_esc(x.tag)}</span>" if x.action != "repite" else ""  # repetir el peso es lo normal: no se anuncia
    effort = " · ".join([*([f"Descansa {_rest_text(x.rest)}"] if x.rest else []), x.effort])
    more = f"<details class='ex-more'><summary>Cómo vas{trend}</summary>{last}{chart}{hist}</details>" if x.sessions else ""
    return (f"<li class='ex'{mark}><details class='ex-d'><summary class='ex-top'>{_face(image)}<div><b>{_esc(x.exercise)}</b>"
            f"<small>{_esc(x.plan)}{f' · {x.each}' if x.each else ''}</small></div>{tag}</summary><div class='ex-in'>{_sets_table(x, warm)}<p class='ex-effort'>{_esc(effort)}</p>"
            f"<p class='ex-why'>{_esc(x.why)}</p>{notes}{cost}{more}{tools}</div></details></li>")


def _rest_text(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d} min" if seconds % 60 else f"{seconds // 60} min"


def _ideas(ideas: Sequence[sugerencias.Idea], today: date, pictures: dict[str, str]) -> str:
    """Ejercicios que podrías sumar. Nacen sin marcar: si no tocas nada, va tu rutina de siempre."""
    if not ideas:
        return ""
    rows = []
    for i in ideas:
        x = i.advice
        rest = f" · descansa {x.rest // 60} min" if x.rest else ""
        rows.append(f"<li><label><input type='checkbox' data-plan-add='{_esc(i.key)}'>{_picture(pictures, x.exercise)}"
                    f"<span><b>{_esc(x.exercise)}</b><em>{_esc(x.plan)}{rest}</em><small>{_esc(i.why)} · unos {i.minutes} min más</small>"
                    "</span></label></li>")
    return _gy_fold("¿Quieres sumarle algo?", "<div class='plan-adds'><p><span class='adds-can'>Marca lo que quieras y va con tu rutina al "
                 "mandarla a Hevy. Si no marcas nada, va la de siempre.</span><span class='adds-no'>Son opcionales, para el final de la "
                 f"sesión.</span></p><ul>{''.join(rows)}</ul></div>")


def _routine_panel(p: progresion.RoutinePlan, today: date, *, hidden: bool, found: musculos.Advice | None = None,
                   ideas: Sequence[sugerencias.Idea] = (), pictures: dict[str, str] | None = None, place: str = "",
                   warm: Mapping[str, Sequence[Mapping[str, Any]]] | None = None, in_app: bool = False) -> str:
    said = [*([place] if place else []), f"la hiciste {_ago(p.last, today)}"]
    rows = "".join(_exercise_row(x, today, pictures or {}, warm=[(s["weight_kg"], s["reps"]) for s in (warm or {}).get(gym.plain(x.exercise) or x.exercise, [])],
                                 tools=_load_button(x) if in_app else "") for x in p.exercises)
    return (f"<div class='plan' data-plan-id='{_esc(p.key)}'{' hidden' if hidden else ''}{_at_gym(gym.plain(place))}>"
            f"{_hero(gym.without_place(p.title, place), {g: n for g, n, _ in p.muscles}, _facts(p), ' · '.join(said))}"
            f"<ol class='plan-list'>{rows}</ol>{_ideas(ideas, today, pictures or {})}{_session_fold(p, found)}</div>")


# Nace escondido: lo muestra la app (app.js, nube.js) si el perfil tiene su llave de Hevy.
SEND_TO_HEVY = (
    "<div class='plan-send' data-hevy-send hidden><button type='button' class='pill' data-action='hevy-send'>"
    "<span class='label'>Mandar a Hevy</span></button>"
    "<button type='button' class='plan-all' data-action='hevy-send-all' hidden><span class='label'>Mandar todas las de este gimnasio</span></button>"
    "<p class='plan-sent' data-hevy-sent role='status' hidden></p></div>")


START = ("<div class='rt-do plan-go'><button type='button' class='rt-go' data-train-start='.'>Empezar entrenamiento</button>"
         "<button type='button' class='rt-skip' data-rt-pin hidden>Dejarla como la que sigue</button></div>")


def _first_steps() -> str:
    """Todavía no hay ninguna rutina: las dos maneras de partir."""
    return ("<section class='card gy-first' id='proxima-sesion'><h3>Entrena con Pulsar</h3><p>Arma un plan a tu medida o parte de cero y anota cada serie, con su peso, "
            "sus repeticiones, su RPE y el descanso. No necesitas otra app.</p><div class='rt-do'><button type='button' class='rt-go' data-gy-make>Armar mi plan</button>"
            "<button type='button' class='rt-skip' data-train-start=''>Entrenamiento vacío</button></div></section>")


def _plan_card(a: Analysis, *, in_app: bool = False, suggested: Sequence[programa.Suggested] = (), now: programa.Now | None = None,
               routines: Sequence[progresion.RoutinePlan] = (), where: Mapping[str, str] | None = None) -> str:
    """Tu próxima sesión: dices en qué gimnasio estás y tocas la rutina; se abre sola, en su propia vista."""
    today = a.today.date
    ready = rutinas.readiness(a)
    mine, where = {x.plan.key for x in suggested}, where or {}
    if not routines and not suggested:
        return ""
    found = musculos.advice(a)
    ctx = avance.context(a, ready)
    every = programa.programs(a)
    labels = {p.place: p.settings.place for p in every}
    known = programa.places_of(a.gym)
    places = {gym.plain(x): x for x in [*labels.values(), *known] if x}
    # La rutina la eliges tú: solo viene puesta la que planificaste para hoy o, si pediste que Pulsar las sugiera, la que sigue en
    # tu programa. Si no, la lista parte vacía.
    planned = plan_semanal.for_today(a)
    follows = {x.place: x.plan.key for x in suggested if now and x.index == now.index}  # la que sigue, en cada gimnasio
    chosen = planned if planned in {*mine, *where} else follows.get(now.place, "") if now else ""
    here = next((x.place for x in suggested if x.plan.key == chosen), None)
    if here is None:
        here = gym.plain(where.get(chosen, "")) or (now.place if now else gym.plain(next(iter(known), "")))

    def option(key: str, title: str, said: str) -> str:
        return (f"<option value='{_esc(key)}'{' selected' if key == chosen else ''}>{_esc(title)} · "
                f"{'tu plan de hoy' if key == planned else 'la que sigue' if key in follows.values() else said}</option>")

    own = "".join(option(p.key, p.title, _ago(p.last, today)) for p in routines)
    yours = f"<optgroup label='Tus rutinas'>{own}</optgroup>" if own else ""
    options = ("" if chosen else "<option value='' selected>Elige tu rutina…</option>") + (
        "<optgroup label='Sugeridas por Pulsar'>" + "".join(option(x.plan.key, x.plan.title, _ago(x.last, today) if x.last else "nueva") for x in suggested)
        + f"</optgroup>{yours}" if suggested else own)

    def away(place: str) -> bool:
        return len(places) > 1 and bool(place) and place != here

    def said_of(p: progresion.RoutinePlan) -> str:
        done = [x for x in p.exercises if not x.skipped and x.action != "pausa"]
        return f"{len(done)} ejercicio{'s' if len(done) != 1 else ''}" + (f" · {fmt(max(round(p.minutes / 5) * 5, 5), 0)} min" if p.minutes else "")

    pictures = gym.pictures(a.gym)
    lead = rows = own_rows = ""
    with_hevy = in_app and rutinas.can_send(a.gym)
    nexts = {x.plan.key for x in piloto.coming(a, suggested, now, routines)} if with_hevy else set()
    drawn = pictures | {k: v for x in suggested for k, v in x.pictures.items() if v}
    care = molestia.strip(a) if in_app else ""  # va dentro de la tarjeta de la que sigue: en qué paso vas y lo que falta saber

    def pilot(plan: progresion.RoutinePlan, name: str, place: str, *, skip: bool) -> str:
        return piloto.inside(a, piloto.Next(plan, name, place), _face, drawn, skip=skip) if nexts else ""

    turn = {i: n for n, i in enumerate(now.order)} if now else {}
    for x in sorted(suggested, key=lambda x: turn.get(x.index, 0)):  # cada una trae sus dos formas: la página muestra la que corresponde
        key, sets, off = x.plan.key, {g: n for g, n, _ in x.plan.muscles}, away(x.place)
        follow = key in follows.values()
        faces = "" if nexts else _faces([(e.exercise, x.pictures.get(gym.plain(e.exercise) or e.exercise, "")) for e in x.plan.exercises])
        lead += _lead_card(key, x.name, x.place, sets, said_of(x.plan), tag="Tu plan de hoy" if key == planned else "Sigue", index=x.index, faces=faces, in_app=in_app, pilot=pilot(x.plan, x.name, x.place, skip=True), care=care,
                           why=now.why if follow and now and now.why.startswith(("Va antes", "Es la que elegiste.")) else "", hidden=off or not follow)
        done = now.week.get(x.index) if now else None
        tag = "Tu plan de hoy" if key == planned else ""
        if done and not tag:
            tag = f"✓ {plan_semanal.SHORT[done[0].weekday()].lower()}" + (f" · {done[1]}" if done[1] and len(labels) > 1 else "")
        rows += _row_card(key, x.name, x.place, said_of(x.plan), tag=tag, hidden=off or follow, index=x.index)
    for p in routines:
        place, title = where[p.key], gym.without_place(p.title, where[p.key])
        off = away(gym.plain(place))
        if p.key == planned or p.key in nexts:
            faces = _faces([(e.exercise, gym.safe_image(pictures.get(gym.plain(e.exercise) or e.exercise))) for e in p.exercises if not e.skipped])
            lead = _lead_card(p.key, title, gym.plain(place), {g: n for g, n, _ in p.muscles}, said_of(p), tag="Tu plan de hoy" if p.key == planned else "Sigue", hidden=off, faces=faces,
                              in_app=in_app, pilot=pilot(p, title, "", skip=False) if p.key in nexts else "", care=care) + lead
        else:
            own_rows += _row_card(p.key, title, gym.plain(place), f"{said_of(p)} · {_ago(p.last, today)}", hidden=off)
    notes = "".join(f"<p class='rt-none' data-note data-gym='{_esc(k)}'{' hidden' if k != here else ''}>No tengo rutinas para {_esc(v)}. Súmalo en Ajustes, "
                    "con «Cambiar mis respuestas», o haz una de las tuyas.</p>" for k, v in places.items() if k not in labels) if suggested else ""
    asks = piloto.asks(piloto.stalled(a, suggested, every, now.index if now else None), here, _face, drawn) if nexts else ""
    after = "<p class='rt-after'>Después</p>" if nexts and lead and (rows or own_rows) else ""
    cards = f"{lead}{notes}{asks}{after}{f'<div class=rt-list>{rows}</div>' if rows else ''}" + (
        _gy_fold("Mis rutinas", f"<div class='rt-list'>{own_rows}</div>") if suggested and own_rows else f"<div class='rt-list'>{own_rows}</div>" if own_rows else "")
    chips = ("<div class='gyms' role='group' aria-label='¿Dónde entrenas hoy?' data-gyms><div>" + "".join(
        f"<button type='button' data-gym-to='{_esc(k)}' aria-pressed='{'true' if k == here else 'false'}'>{_esc(v)}</button>" for k, v in places.items())
        + "</div></div>") if len(places) > 1 else ""
    if now and every and every[0].deload and in_app:
        cards = ("<div class='gy-note'><p><b>Semana de descarga.</b> La mitad de las series y menos peso.</p><button type='button' data-deload='quitar'>Entrenar normal</button></div>"
                 + cards)
    sort = "<button type='button' data-rt-sort>Reordenar</button>" if suggested and now and len(now.order) > 1 else ""
    tools = (f"<div class='rt-tools'>{sort}<button type='button' data-train-start=''>Entrenamiento vacío</button><button type='button' data-clock-open>Reloj</button></div>"
             if in_app else "")
    stock = "".join(hoy.template(r) for r in _routines_today(a, suggested, routines, where)) if in_app else ""
    panels = "".join(_suggested_panel(a, x, every, hidden=x.plan.key != chosen,
                                      label=labels.get(x.place, ""), found=found, pictures=pictures, in_app=in_app) for x in suggested)
    panels += "".join(_routine_panel(p, today, hidden=p.key != chosen, found=found, ideas=sugerencias.ideas(a, p, ctx, found), pictures=pictures,
                                     place=where[p.key], warm=rutinas.warmups(p.exercises, a.gym, p.key), in_app=in_app) for p in routines)
    # cómo amaneciste cambia los pesos: se dice solo cuando no es lo normal
    ready_html = (f"<p class='plan-ready'>{_swatch(READY_SCALE[ready.level])}"
                  f"{_esc(READY_TEXT[ready.level].format(reason=ready.reason))}</p>") if ready and ready.level != "bien" else ""
    piloted = bool(nexts) or with_hevy and piloto.is_on(a)  # sin nada que mandar, solo el interruptor
    return (f"<section class='card plan-card' id='proxima-sesion' data-plan{'' if chosen else ' data-plan-none'}>"
            f"<label class='plan-pick' hidden><span>Rutina</span><select data-plan-pick>{options}</select></label>"
            f"<div class='rt-all{' is-piloted' if piloted else ''}' data-plan-all>{'' if piloted else f'<h3>{"Tu próxima sesión" if lead else "Elige tu rutina"}</h3>'}{chips}{piloto.waiting(a) if piloted and not nexts else ''}{cards}{'' if lead else care}{tools}</div>"
            f"<div class='plan-top' data-plan-top><button type='button' class='plan-back' data-plan-back>Rutinas</button></div>{panels}"
            f"<div class='plan-foot'>{ready_html}{START if in_app else ''}{SEND_TO_HEVY if with_hevy else ''}</div>{stock}</section>")


def _routines_today(a: Analysis, suggested: Sequence[programa.Suggested], routines: Sequence[progresion.RoutinePlan], where: Mapping[str, str]) -> list[hoy.Routine]:
    """Cada rutina como se vería en Hoy (hoy.py)."""
    pictures = gym.pictures(a.gym)
    return ([hoy.routine(a, x.plan, x.name, pictures | {k: v for k, v in x.pictures.items() if v}, _face) for x in suggested]
            + [hoy.routine(a, p, gym.without_place(p.title, where.get(p.key, "")), pictures, _face) for p in routines])


def _days_per_week(value: float) -> str:
    if value < 0.75:
        return "menos de 1 día por semana"
    days = round(value)
    return f"{days} {'día' if days == 1 else 'días'} por semana"


MAP_HINT = "Toca un músculo para ver de qué ejercicios vienen sus series."


def _week_span(start: date, today: date) -> str:
    end = start + timedelta(days=6)
    if end >= today:  # la de ahora: sin el año, aunque termine en el siguiente
        return f"{start.day}{'' if start.month == end.month else f' {MONTHS[start.month - 1]}'} al {end.day} {MONTHS[end.month - 1]}"
    return f"{start.day if start.month == end.month else fmt_short(start, end)} al {fmt_short(end, today)}"


def _muscle_weeks(a: Analysis, goals: Mapping[str, float]) -> str:
    """Tus semanas para el mapa (graficos.js): cada una con sus series por músculo y los ejercicios de donde salen."""
    today, pictures, names = a.today.date, gym.pictures(a.gym), {}
    weeks = [{"n": _week_span(w.start, today), "d": f"{w.start.day} {MONTHS[w.start.month - 1]}", "t": w.total, "s": w.sessions,
              "m": {key: [[names.setdefault(ex, len(names)), *n] for ex, n in sorted(by.items(), key=lambda x: (-x[1][0] - x[1][1] / 2, x[0]))]
                    for key, by in w.muscles.items()}} for w in gym.muscle_weeks(a.gym, today)]
    return _json({"w": weeks, "e": [[ex, gym.safe_image(pictures.get(gym.plain(ex) or ex)) or ""] for ex in names],
                  "g": {k: round(v) for k, v in goals.items() if v}})


def _muscles(a: Analysis) -> str:
    today = a.today.date
    freq = gym.group_frequency(a.gym, today)
    weekly = sorted(((key, value) for key, value in gym.weekly_group_sets(a.gym, today).items() if value > 0),
                    key=lambda kv: (kv[0] == "otros", -kv[1]))
    if not weekly:
        return ""
    month, goals = dict(weekly), avance.goals(a)
    start = insights.monday(today)
    week, days = gym.group_sets(a.gym, start, today), gym.group_days(a.gym, start, today)
    came = {"7": gym.group_sources(a.gym, start, today),
            "28": gym.group_sources(a.gym, today - timedelta(days=27), today)}

    def said(key: str, period: str, lead: str) -> str:
        from_ = ", ".join(name for name, _ in came[period].get(key, [])[:3])
        return f"{gym.GROUP_LABELS[key]}: {lead}." + (f" De: {from_}." if from_ else "")

    def number(value: float) -> str:
        return fmt(value, 1 if value % 1 and (value < 10 or value * 2 % 1 == 0) else 0)

    order = sorted((k for k in gym.GROUP_LABELS if k != "otros"), key=lambda k: -month.get(k, 0.0))
    items = []
    for key in [*order, *(["otros"] if month.get("otros") or week.get("otros") else [])]:
        now, usual, n = week.get(key, 0.0), month.get(key, 0.0), days.get(key, 0)
        # cada lista dice lo mismo que el dibujo, en números: el mapa nunca es la única forma de leerlo
        goal = f" (tu meta: {round(goals[key])} por semana)" if goals.get(key) else ""
        seven = said(key, "7", f"{number(now)} {'serie dura' if now == 1 else 'series duras'} esta semana{goal}"
                     + (f", en {n} {'día' if n == 1 else 'días'}" if n else ""))
        avg = said(key, "28", f"{number(usual)} {'serie dura' if usual == 1 else 'series duras'} por semana{goal}, {_days_per_week(freq.get(key, 0.0))}"
                   if usual else "nada en las últimas 4 semanas")
        items.append(
            f"<li data-m='{key}' data-l7='{cuerpo.level(now)}' data-l28='{cuerpo.level(usual)}' data-t7='{_esc(seven)}' "
            f"data-t28='{_esc(avg)}'><i></i><span>{_esc(gym.GROUP_LABELS[key])}</span> <b data-p='7'>{number(now)}</b>"
            f" <b data-p='28'>{number(usual)}</b></li>")
    guessed = any(w.source == "archivo" for w in a.gym if w.date >= (today - timedelta(days=27)).isoformat())
    hint = (" Con el archivo de Hevy, el músculo de cada ejercicio (y los secundarios de los ejercicios compuestos) "
            "se deduce de su nombre; con la llave de Hevy Pro llega exacto.") if guessed else ""
    return (f"<section class='card list-card map-card' data-map='7'><div class='map-head'><div>"
            f"<h3>Series duras por músculo</h3><p class='sub'><span data-p='7'>de lunes a domingo</span>"
            f" <span data-p='28'>por semana, promedio de las últimas 4</span></p></div>"
            "<div class='seg' role='group' aria-label='Período del mapa' data-map-picker hidden>"
            "<button type='button' data-map-to='7' aria-pressed='true'>Semana</button>"
            "<button type='button' data-map-to='todas' aria-pressed='false'>Todas</button>"
            "<button type='button' data-map-to='28' aria-pressed='false'>Promedio</button></div></div>"
            f"<div class='mw-nav' data-p='7' data-mw='{_esc(_muscle_weeks(a, goals))}'><button type='button' data-mw-go='-1' aria-label='Semana anterior' hidden>‹</button>"
            f"<p aria-live='polite'><b data-mw-name>Esta semana</b><small data-mw-said>{_week_span(start, today)}</small></p>"
            "<button type='button' data-mw-go='1' aria-label='Semana siguiente' hidden>›</button></div><div class='mw-all' data-mw-all></div>"
            f"<div class='map-body'><div class='map-figure'>{cuerpo.svg(week, month)}{cuerpo.legend()}"
            f"<p class='bm-detail' data-map-detail data-idle='{MAP_HINT}' aria-live='polite' hidden></p></div>"
            f"<div class='map-side'><ul class='bm-list'>{''.join(items)}</ul></div></div>"
            "<p class='fine'>Cada serie suma 1 al músculo principal del ejercicio y ½ a sus músculos secundarios."
            f"{hint}</p></section>")


def _lifts(a: Analysis) -> str:
    """Tus ejercicios con peso más frecuentes, en cada gimnasio por separado: la misma máquina pesa distinto en otro."""
    today = a.today.date
    main = sorted((x for x in progresion.lifts(avance.without_deloads(a), today, a.same_gear) if x.sessions >= 2), key=lambda x: (-x.sessions, x.exercise))[:5]
    if not main:
        return ""
    rows, pictures = [], gym.pictures(a.gym)
    for x in main:
        lines = []
        for at in x.places:
            if at.drift is not None and at.drift.error <= progresion.MAX_ERROR_LIFT:
                css = {progresion.UP: "up-good", progresion.DOWN: "down-bad"}.get(at.drift.way, "")
                tag = f"<b class='{css}'>{f'{fmt(at.drift.change, 0, signed=True)}%' if css else 'igual'}</b>"
            else:
                away = (today - at.last).days
                tag = f"<small>{f'hace {away // 7} sem.' if away > progresion.STRENGTH_RECENT else 'faltan sesiones'}</small>"
            lines.append(f"<li><span class='lift-at'>{_esc(at.place)}</span><span>{gym.kg(at.best.weight_kg or 0)} kg × "
                         f"{fmt(at.best.reps, 0)}</span>{tag}</li>")
        rows.append(f"<li><h4>{_picture(pictures, x.exercise)}{_esc(x.exercise)}</h4><ul>{''.join(lines)}</ul></li>")
    return ("<section class='card list-card'><h3>Tus levantamientos principales</h3>"
            "<p class='sub muted'>Tu mejor serie reciente y cuánto cambió tu fuerza en 6 semanas, en cada gimnasio por separado</p>"
            f"<ul class='lifts'>{''.join(rows)}</ul>"
            "<p class='fine'>La misma máquina puede pesar distinto en otro gimnasio: los kilos de uno no se comparan con los de "
            "otro, salvo en los ejercicios que marcaste como iguales. Pulsar reconoce el gimnasio por el final del nombre de tus rutinas, como «Tirón (Centro)». El cambio es el de "
            "tu 1RM estimado, en %. «Igual»: cambió menos de lo que tus sesiones varían de un día a otro.</p></section>")


SPIKE_WORDS = {"pequeño": ("Pico pequeño", 3), "moderado": ("Pico moderado", 3), "grande": ("Pico grande", 4)}


def _spike_list(a: Analysis) -> str:
    since = (a.today.date - timedelta(days=90)).isoformat()
    found = sorted((s for s in insights.spikes(a).values() if s.level and s.date >= since),
                   key=lambda s: s.date, reverse=True)[:6]
    if not found:
        if not insights.runs(a):
            return ""
        body = ("<p class='muted'>Ninguna salida de los últimos 3 meses fue mucho más larga que la mayor de los 30 días anteriores. "
                "Así se progresa con menos riesgo.</p>")
    else:
        rows = "".join(
            f"<li>{_swatch(SPIKE_WORDS[s.level][1])}<span class='when'>{fmt_short(date.fromisoformat(s.date), a.today.date)}"
            f"</span><span class='what'><b>{fmt(s.km)} km</b> · {fmt(s.pct, 0, signed=True)}% vs {fmt(s.longest_km)} km"
            f"</span><span class='tag'>{SPIKE_WORDS[s.level][0]}</span></li>"
            for s in found)
        body = f"<ul class='rows'>{rows}</ul>"
    return (f"<section class='card list-card'><h3>Picos de distancia · últimos 3 meses</h3>{body}"
            "<p class='fine'>Cada salida comparada con la más larga de los 30 días anteriores. Conviene no pasarla en más de un 10%, o de medio kilómetro si corres menos de 5.</p>"
            "</section>")


def _performance(a: Analysis, cards: dict[str, str]) -> str:
    cs = insights.critical_speed(a)
    durable = insights.durability(a)
    tiles = []
    if cs is not None:
        fast, typical, slow = cs.marathon_s
        tiles.append(_tile("Velocidad crítica", insights.pace(cs.speed).replace(" min/km", " <small>min/km</small>"),
                           f"<p class='sub'>tu ritmo de «máximo sostenible» · D′ {fmt(cs.d_prime, 0)} m</p>",
                           help_text="con tus mejores esfuerzos de 16 semanas"))
        tiles.append(_tile("Maratón posible", insights.clock(typical),
                           f"<p class='sub'>entre {insights.clock(fast)} y {insights.clock(slow)}, según cuánto "
                           "entrenes para esa distancia</p>", help_text="estimación, no promesa"))
    elif insights.runs(a):
        tiles.append(_tile("Velocidad crítica", "—",
                           "<p class='sub'>Hacen falta mejores marcas de 1 km a 5 km en las últimas 16 semanas (el "
                           "reloj las registra solas).</p>", help_text="tu ritmo de «máximo sostenible»"))
    if durable is not None:
        tiles.append(_tile("Durabilidad", f"{fmt(durable, 1)}% <small>desacople</small>",
                           f"<p class='sub'>{'tu pulso aguanta pegado a tu ritmo' if durable < insights.DURABLE else 'tu pulso se despega en los fondos'}"
                           "</p>", help_text="mediana de tus últimos fondos de 1 h o más"))
    blocks = cards.get("c-fi", "") + cards.get("c-level", "")
    long_runs = _long_runs(a)
    if not tiles and not blocks:
        return ""
    return _group("Al correr", "Si estás corriendo mejor, tu ritmo de referencia y cuánto aguantas en los fondos.",
                  f"<div class='kpis'>{''.join(tiles)}</div>{blocks}{long_runs}", group_id="correr")


def _run_numbers(r: entreno.Review) -> str:
    """Los números sueltos y las zonas de pulso de una salida."""
    facts = "".join(f"<div><dt>{_esc(f.label)}</dt><dd>{_esc(f.value)}<small>{_esc(f.note)}</small></dd></div>" for f in r.facts)
    return f"<dl class='wk-facts'>{facts}</dl>" + (_zone_bars(r.zones) if r.zones and sum(r.zones) else "")


def _moving(a: Analysis, race: carrera_vista.View | None, built: dict[str, str], in_app: bool, runner: bool, splits: Sequence[kilometros.Run]) -> str:
    """La pestaña Correr o, si no corres seguido, Cardio: primero tu semana, después cómo vienes, y lo más técnico guardado en una línea."""
    better, week = _performance(a, built), "" if runner or race else cardio.week_card(a)
    said, heat = calor.card(a)
    heat = _gy_fold("El calor y tu ritmo", heat, said=said)
    heat = f"{mejor_hora.fold(a) if runner and not (race and not race.over) else ''}{heat}"
    running = corredor.week_card(a) if runner and not race else ""
    if week:
        better = cardio.month_card(a) + _gy_fold("Tus datos al correr", better + heat)
    elif running:
        better = corredor.progress_card(a) + heat + _gy_fold("Más datos al correr", better)
    form = ""
    if race and not race.over:  # con un plan: tu forma en Avance, y lo más técnico guardado
        form = corredor.progress_card(a, race.plan.goal.km if race.plan.goal.race else None, paces=race.plan.origin == "garmin")
        better = heat + _gy_fold("Más datos al correr", better)
    return carrera_vista.card(a, race, in_app=in_app, better=better, stats=_training(a, built), cardio=week, running=running, form=form,
                              kms=kilometros.card(a, splits, _run_numbers, curva.draw), last=kilometros.teaser(a, splits))


def _tabs_nav(tabs: dict[str, str]) -> str:
    """La barra de pestañas. Nace escondida y graficos.js la muestra: una página guardada en el teléfono de una versión
    anterior, que no sabe de pestañas, sigue mostrando todo seguido y sin botones que no hacen nada."""
    buttons = "".join(
        f"<button type='button' data-tab-to='{key}'{' aria-current=page' if key == 'hoy' else ''}>"
        f"<svg viewBox='0 0 24 24' width='19' height='19' aria-hidden='true'>{TAB_ICONS[key]}</svg><span>{_esc(label)}</span></button>"
        for key, label in tabs.items())
    return f"<nav class='tabs' data-tabs hidden aria-label='Secciones'>{buttons}</nav>"


def _in(tab: str, inner: str) -> str:
    return f"<div data-in='{tab}'>{inner}</div>" if inner else ""


def _long_runs(a: Analysis) -> str:
    runs = list(reversed(insights.long_runs(a, 8)))
    if not runs:
        return ""
    top = max(max(abs(r.decoupling or 0) for r in runs), 10.0)
    rows = "".join(
        f"<li><span class='when'>{fmt_short(date.fromisoformat(r.date), a.today.date)}</span><span class='what'>"
        f"{_esc(r.name)} · {fmt((r.distance_m or 0) / 1000)} km</span><span class='bar'><i style='width:"
        f"{min(abs(r.decoupling or 0) / top * 100, 100):.0f}%' class='{'warn' if (r.decoupling or 0) >= insights.DURABLE else ''}'>"
        f"</i></span><b>{fmt(r.decoupling, 1)}%</b></li>"
        for r in runs)
    return (f"<section class='card list-card'><h3>Desacople en tus fondos</h3><ul class='rows drift'>{rows}</ul>"
            "<p class='fine'>Cuánto más pulso necesitaste en la segunda mitad para el mismo ritmo (ajustado por "
            "pendiente). Bajo 5% es buena señal; el calor y la falta de hidratación lo suben.</p></section>")


# Los estudios del gimnasio. En los textos de «Cómo se calcula» se citan por su clave: [[pelland26]].
GYM_REFS: dict[str, tuple[str, str]] = {
    "tran25": (
        "Tran y cols. (2025). Ejercicio con dolor o sin dolor en molestias crónicas: metaanálisis. J Orthop Sports Phys Ther 55(8):1–11.",
        "https://pubmed.ncbi.nlm.nih.gov/40699606/"),
    "weidner98": (
        "Weidner y cols. (1998). Entrenar con un resfrío: cuánto dura y qué tan fuerte es. Med Sci Sports Exerc 30:1578–1583.",
        "https://pubmed.ncbi.nlm.nih.gov/9813869/"),
    "snyders22": (
        "Snyders y cols. (2022). Enfermedad respiratoria aguda y volver al deporte: metaanálisis de 54 estudios. Br J Sports Med 56:223–231.",
        "https://pubmed.ncbi.nlm.nih.gov/34789459/"),
    "dick14": (
        "Dick y Diehl (2014). La fiebre en quienes hacen deporte: revisión. Sports Health 6:225–231.",
        "https://pubmed.ncbi.nlm.nih.gov/24790692/"),
    "silbernagel07": (
        "Silbernagel y cols. (2007). Seguir haciendo deporte vigilando el dolor, en el tendón de Aquiles. Am J Sports Med 35:897–906.",
        "https://pubmed.ncbi.nlm.nih.gov/17307888/"),
    "breda21": (
        "Breda y cols. (2021). Cargar el tendón de la rodilla por etapas: ensayo con 76 deportistas. Br J Sports Med 55:501–509.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC8070614/"),
    "kongsgaard09": (
        "Kongsgaard y cols. (2009). Cortisona, ejercicio excéntrico o peso lento para el tendón de la rodilla. Scand J Med Sci Sports 19:790–802.",
        "https://doi.org/10.1111/j.1600-0838.2009.00949.x"),
    "agergaard21": (
        "Agergaard y cols. (2021). Peso lento, pesado o moderado, para el tendón de la rodilla. Am J Sports Med 49:982–993.",
        "https://doi.org/10.1177/0363546520988741"),
    "agergaard26": (
        "Agergaard y cols. (2026). Uno o tres días por semana de peso lento para el tendón de la rodilla. Scand J Med Sci Sports 36:e70235.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC12968374/"),
    "malliaras15": (
        "Malliaras y cols. (2015). El tendón de la rodilla: cómo reconocerlo y cómo cargarlo. J Orthop Sports Phys Ther 45:887–898.",
        "https://doi.org/10.2519/jospt.2015.5987"),
    "ophey25": (
        "Ophey y cols. (2025). Guía para el dolor en la parte de adelante de la rodilla. Knee Surg Sports Traumatol Arthrosc 33:457–469.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11792096/"),
    "sprague19": (
        "Sprague y cols. (2019). El tendón de arriba y el de abajo de la rótula: en qué se distinguen (opinión de expertos). J Orthop Sports Phys Ther 49:627–630.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC6746230/"),
    "scattone24": (
        "Scattone Silva y cols. (2024). Cuánto carga el tendón de la rodilla cada ejercicio. Med Sci Sports Exerc 56:545–552.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC10925836/"),
    "winters20": (
        "Winters y cols. (2020). Tratamientos para el dolor alrededor de la rótula: 22 ensayos comparados entre sí. Br J Sports Med, bjsports-2020-102819.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7982922/"),
    "pereira22": (
        "Pereira y cols. (2022). Qué sentadillas cargan más la rótula: revisión de estudios. Int J Environ Res Public Health 19:9241.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9367913/"),
    "sanchez24": (
        "Sanchez-Alvarado y cols. (2024). La cintilla en corredores: revisión de 13 estudios. Front Sports Act Living 6:1386456.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11377285/"),
    "mckay20": (
        "McKay y cols. (2020). Estirar o fortalecer la cadera por la cintilla: 24 corredoras. J Orthop Surg Res 15:188.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7247177/"),
    "kise16": (
        "Kise y cols. (2016). Ejercicio u operación para un menisco gastado: ensayo con 140 personas. BMJ 354:i3740.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC4957588/"),
    "frush15": (
        "Frush y Noyes (2015). El quiste de Baker, detrás de la rodilla: revisión. Sports Health 7:359–365.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC4481672/"),
    "cuyul22": (
        "Cuyul-Vásquez y cols. (2022). Entrenar la pierna sana tras operar la rodilla: metaanálisis. J Sport Rehabil 31:605–616.",
        "https://pubmed.ncbi.nlm.nih.gov/35279020/"),
    "foster01": (
        "Foster y cols. (2001). Un nuevo enfoque para monitorear el entrenamiento: el esfuerzo de la sesión. J Strength Cond Res 15:109–115.",
        "https://pubmed.ncbi.nlm.nih.gov/11708692/"),
    "singh07": (
        "Singh y cols. (2007). El esfuerzo de la sesión en distintos tipos de entrenamiento de fuerza. Int J Sports Physiol Perform 2:34–45.",
        "https://pubmed.ncbi.nlm.nih.gov/19255453/"),
    "zourdos16": (
        "Zourdos y cols. (2016). Escala de esfuerzo (RPE) según las repeticiones en reserva. J Strength Cond Res 30:267–275.",
        "https://pubmed.ncbi.nlm.nih.gov/26049792/"),
    "sch17": (
        "Schoenfeld y cols. (2017). Volumen semanal y crecimiento muscular: un metaanálisis. J Sports Sci 35:1073–1082.",
        "https://pubmed.ncbi.nlm.nih.gov/27433992/"),
    "pelland26": (
        "Pelland y cols. (2026). Volumen y frecuencia semanal, hipertrofia y fuerza: metarregresiones. Sports Med 56:481–505.",
        "https://pubmed.ncbi.nlm.nih.gov/41343037/"),
    "nunes21": (
        "Nunes y cols. (2021). El orden de los ejercicios, la fuerza y la hipertrofia: un metaanálisis. Eur J Sport Sci 21:149–157.",
        "https://pubmed.ncbi.nlm.nih.gov/32077380/"),
    "baz22": (
        "Baz-Valle y cols. (2022). Efectos de distintos volúmenes en la hipertrofia, por músculo. J Hum Kinet 81:199–210.",
        "https://pubmed.ncbi.nlm.nih.gov/35291645/"),
    "kassiano24": (
        "Kassiano y cols. (2024). ¿Pantorrillas más grandes con más series? Int J Sports Med 45:739–747.",
        "https://pubmed.ncbi.nlm.nih.gov/38684187/"),
    "ronnestad07": (
        "Rønnestad y cols. (2007). Una o tres series: efectos distintos en piernas y tren superior. J Strength Cond Res 21:157–163.",
        "https://pubmed.ncbi.nlm.nih.gov/17313291/"),
    "scarpelli22": (
        "Scarpelli y cols. (2022). La hipertrofia depende del volumen que ya hacías. J Strength Cond Res 36:1153–1157.",
        "https://pubmed.ncbi.nlm.nih.gov/32108724/"),
    "robinson24": (
        "Robinson y cols. (2024). Cercanía al fallo, fuerza e hipertrofia: metarregresiones. Sports Med 54:2209–2231.",
        "https://pubmed.ncbi.nlm.nih.gov/38970765/"),
    "acsm09": (
        "Colegio Americano de Medicina del Deporte (2009). Modelos de progresión en el entrenamiento de fuerza. Med Sci Sports Exerc 41:687–708.",
        "https://pubmed.ncbi.nlm.nih.gov/19204579/"),
    "acsm26": (
        "Colegio Americano de Medicina del Deporte (2026). Cómo entrenar fuerza: revisión de 137 revisiones. Med Sci Sports Exerc 58:851–872.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC12965823/"),
    "grgic18": (
        "Grgic y cols. (2018). Cuánto descansar entre series para ganar fuerza: revisión de 23 estudios. Sports Med 48:137–151.",
        "https://doi.org/10.1007/s40279-017-0788-x"),
    "helms16": (
        "Helms y cols. (2016). La escala RPE de repeticiones en reserva en el entrenamiento de fuerza. Strength Cond J 38:42–49.",
        "https://pubmed.ncbi.nlm.nih.gov/27531969/"),
    "androulakis21": (
        "Androulakis-Korakakis y cols. (2021). La dosis mínima para ganar fuerza en powerlifters. Front Sports Act Living 3:713655.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC8435792/"),
    "helms18": (
        "Helms y cols. (2018). Elegir el peso por esfuerzo o por porcentaje, con las mismas series. Front Physiol 9:247.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC5877330/"),
    "johnsen21": (
        "Johnsen y van den Tillaar (2021). Dos o cuatro días por semana con las mismas series, en press de banca. PeerJ 9:e10781.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7897409/"),
    "grgic18f": (
        "Grgic y cols. (2018). Cuántos días por semana para ganar fuerza: un metaanálisis. Sports Med 48:1207–1220.",
        "https://doi.org/10.1007/s40279-018-0872-x"),
    "halperin22": (
        "Halperin y cols. (2022). Qué tan bien calculamos las repeticiones que nos quedan: revisión y metaanálisis. Sports Med 52:377–390.",
        "https://doi.org/10.1007/s40279-021-01559-x"),
    "reynolds06": (
        "Reynolds y cols. (2006). Calcular la fuerza máxima desde 5, 10 o 20 repeticiones. J Strength Cond Res 20:584–592.",
        "https://doi.org/10.1519/R-15304.1"),
    "grgic20": (
        "Grgic y cols. (2020). Cuánto varía una prueba de fuerza máxima al repetirla. Sports Med Open 6:31.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7367986/"),
    "grgic22": (
        "Grgic y cols. (2022). Llegar o no al fallo: fuerza e hipertrofia, un metaanálisis. J Sport Health Sci 11:202–211.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9068575/"),
    "badillo14": (
        "González-Badillo y cols. (2014). Subir la barra lo más rápido posible en press de banca. Eur J Sport Sci 14:772–781.",
        "https://doi.org/10.1080/17461391.2014.905987"),
    "travis20": (
        "Travis y cols. (2020). Cómo llegar en tu mejor día a una prueba de fuerza. Sports 8:125.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7552788/"),
    "sch14": (
        "Schoenfeld y cols. (2014). Siete series de 3 o tres de 10, en gente entrenada. J Strength Cond Res 28:2909–2918.",
        "https://doi.org/10.1519/JSC.0000000000000480"),
    "saeter16": (
        "Saeterbakken y cols. (2016). Press con barra, mancuernas o máquina Smith: cuánto pasa de uno a otro. Eur J Appl Physiol 116:2247–2256.",
        "https://doi.org/10.1007/s00421-016-3470-3"),
    "remmert26": (
        "Remmert y cols. (2026). Series por sesión, hipertrofia y fuerza: metarregresiones. Sports Med, publicado en línea.",
        "https://pubmed.ncbi.nlm.nih.gov/43155272/"),
    "moran17": (
        "Morán-Navarro y cols. (2017). Cuánto demora la recuperación al llegar o no al fallo. Eur J Appl Physiol 117:2387–2399.",
        "https://pubmed.ncbi.nlm.nih.gov/28965198/"),
    "refalo23": (
        "Refalo y cols. (2023). Cercanía al fallo y fatiga muscular, hasta 48 horas después. Sports Med Open 9:10.",
        "https://pubmed.ncbi.nlm.nih.gov/36752989/"),
    "sch16d": (
        "Schoenfeld y cols. (2016). Descansos más largos entre series: más fuerza e hipertrofia. J Strength Cond Res 30:1805–1812.",
        "https://pubmed.ncbi.nlm.nih.gov/26605807/"),
    "sch16f": (
        "Schoenfeld, Ogborn y Krieger (2016). Frecuencia de entrenamiento y crecimiento muscular: un metaanálisis. Sports Med 46:1689–1697.",
        "https://pubmed.ncbi.nlm.nih.gov/27102172/"),
    "bernardez22": (
        "Bernárdez-Vázquez y cols. (2022). Qué variables optimizan la hipertrofia: revisión de metaanálisis. Front Sports Act Living 4:949021.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9302196/"),
    "baz21": (
        "Baz-Valle y cols. (2021). Contar series como medida del volumen. J Strength Cond Res 35:870–878.",
        "https://pubmed.ncbi.nlm.nih.gov/30063555/"),
    "krieger": (
        "Krieger. Cuántas series para ganar músculo: guía con los estudios al día. Weightology.",
        "https://weightology.net/the-members-area/evidence-based-guides/set-volume-for-muscle-size-the-ultimate-evidence-based-bible/"),
    "lopez21": (
        "Lopez y cols. (2021). Carga, hipertrofia y fuerza: metaanálisis en red. Med Sci Sports Exerc 53:1206–1216.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC8126497/"),
    "swinton24": (
        "Swinton y cols. (2024). Dosis y respuesta del entrenamiento de fuerza: un metaanálisis. Sports Med 54:1579–1594.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11239729/"),
    "helms15": (
        "Helms y cols. (2015). Recomendaciones de entrenamiento para culturismo natural. J Sports Med Phys Fitness 55:164–178.",
        "https://pubmed.ncbi.nlm.nih.gov/24998610/"),
    "davies24": (
        "Davies y cols. (2024). Cuánto dura la síntesis de proteína muscular tras entrenar. Transl Sports Med 2024:3184356.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11074832/"),
    "krz19": (
        "Krzysztofik y cols. (2019). Técnicas avanzadas para la hipertrofia: revisión. Int J Environ Res Public Health 16:4897.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC6950543/"),
    "salles09": (
        "de Salles y cols. (2009). El descanso entre series en el entrenamiento de fuerza. Sports Med 39:765–777.",
        "https://pubmed.ncbi.nlm.nih.gov/19691365/"),
    "rahimi05": (
        "Rahimi (2005). Descansos y repeticiones logradas en sentadilla. J Sports Sci Med 4:361–366.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC3899651/"),
    "simao12": (
        "Simão y cols. (2012). El orden de los ejercicios en el entrenamiento de fuerza. Sports Med 42:251–265.",
        "https://pubmed.ncbi.nlm.nih.gov/22292516/"),
    "simao10": (
        "Simão y cols. (2010). Orden de los ejercicios, fuerza y grosor muscular. J Sports Sci Med 9:1–7.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC3737971/"),
    "costa22": (
        "Costa y cols. (2022). ¿Variar los ejercicios da más fuerza? J Strength Cond Res 36:3032–3039.",
        "https://pubmed.ncbi.nlm.nih.gov/35481889/"),
    "kassiano22": (
        "Kassiano y cols. (2022). ¿Variar los ejercicios da más músculo y fuerza? Revisión de 8 estudios. J Strength Cond Res 36:1753–1762.",
        "https://doi.org/10.1519/JSC.0000000000004258"),
    "latella22": (
        "Latella y cols. (2022). Cuánta fuerza se gana con los años en sentadilla, press de banca y peso muerto. Med Sci Sports Exerc 54:841–850.",
        "https://doi.org/10.1249/MSS.0000000000002858"),
    "fonseca14": (
        "Fonseca y cols. (2014). Cambiar de ejercicio o de carga: fuerza y cuádriceps. J Strength Cond Res 28:3085–3092.",
        "https://pubmed.ncbi.nlm.nih.gov/24832974/"),
    "costa21": (
        "Costa y cols. (2021). Variar los ejercicios de un músculo y en qué zonas crece. Int J Sports Med 42:803–811.",
        "https://pubmed.ncbi.nlm.nih.gov/33440446/"),
    "curls25": (
        "Kassiano y cols. (2025). Curl predicador o inclinado: dónde crece el brazo. Int J Sports Med 46:334–343.",
        "https://pubmed.ncbi.nlm.nih.gov/39809454/"),
    "zabaleta20": (
        "Zabaleta-Korta y cols. (2020). Hipertrofia regional: el músculo no crece parejo. Strength Cond J 42:94–101.",
        "https://doi.org/10.1519/SSC.0000000000000574"),
    "brigatto20": (
        "Brigatto y cols. (2020). Ejercicios de una o varias articulaciones y fuerza. Int J Exerc Sci 13:1677–1690.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7745915/"),
    "chaves20": (
        "Chaves y cols. (2020). Press plano, inclinado o ambos. Int J Exerc Sci 13:859–872.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7449336/"),
    "ridao20": (
        "Rodríguez-Ridao y cols. (2020). Cinco inclinaciones del press de banca y qué músculos trabajan. Int J Environ Res Public Health 17:7339.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7579505/"),
    "lehman04": (
        "Lehman y cols. (2004). Jalones y remos: cuánto trabajan los dorsales. Dyn Med 3:4.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC449729/"),
    "sch15": (
        "Schoenfeld y cols. (2015). Curl de piernas o peso muerto: qué parte de los isquiotibiales trabaja. J Strength Cond Res 29:159–164.",
        "https://pubmed.ncbi.nlm.nih.gov/24978835/"),
    "sch19": (
        "Schoenfeld y cols. (2019). ¿Cuántas veces por semana entrenar un músculo? Un metaanálisis. J Sports Sci 37:1286–1295.",
        "https://pubmed.ncbi.nlm.nih.gov/30558493/"),
    "sch21": (
        "Schoenfeld y cols. (2021). Cargas para fuerza, hipertrofia y resistencia: el continuo de repeticiones revisado. Sports 9:32.",
        "https://pubmed.ncbi.nlm.nih.gov/33671664/"),
    "plotkin22": (
        "Plotkin y cols. (2022). Progresar en carga o en repeticiones: efectos en fuerza e hipertrofia. PeerJ 10:e14142.",
        "https://pubmed.ncbi.nlm.nih.gov/36199287/"),
    "kassiano26": (
        "Kassiano y cols. (2026). Subir la carga de a poco y cuánto crece el músculo. Med Sci Sports Exerc 58:1556–1565.",
        "https://pubmed.ncbi.nlm.nih.gov/41718594/"),
    "simao05": (
        "Simão y cols. (2005). Influencia del orden de los ejercicios en las repeticiones y el esfuerzo percibido. J Strength Cond Res 19:152–156.",
        "https://pubmed.ncbi.nlm.nih.gov/15705026/"),
    "haugen23": (
        "Haugen y cols. (2023). Peso libre o máquinas para fuerza, músculo y salto: revisión y metaanálisis. BMC Sports Sci Med Rehabil 15:103.",
        "https://pubmed.ncbi.nlm.nih.gov/37582807/"),
    "maeo21": (
        "Maeo y cols. (2021). Los isquiotibiales crecen más entrenando en posición estirada (sentado) que acortada. Med Sci Sports Exerc 53:825–837.",
        "https://pubmed.ncbi.nlm.nih.gov/33009197/"),
    "maeo23": (
        "Maeo y cols. (2023). El tríceps crece bastante más con la extensión sobre la cabeza que con los brazos abajo. Eur J Sport Sci 23:1240–1250.",
        "https://pubmed.ncbi.nlm.nih.gov/35819335/"),
    "kinoshita23": (
        "Kinoshita y cols. (2023). Las pantorrillas crecen más con elevaciones de talones de pie que sentado. Front Physiol 14:1272106.",
        "https://pubmed.ncbi.nlm.nih.gov/38156065/"),
    "plotkin23": (
        "Plotkin y cols. (2023). Hip thrust y sentadilla hacen crecer parecido los glúteos. Front Physiol 14:1279170.",
        "https://pubmed.ncbi.nlm.nih.gov/37877099/"),
    "soares15": (
        "Soares y cols. (2015). La recuperación es distinta tras ejercicios de una o de varias articulaciones en hombres muy entrenados. J Strength Cond Res 29:2594–2599.",
        "https://pubmed.ncbi.nlm.nih.gov/25807025/"),
    "bell23": (
        "Bell y cols. (2023). Cómo integrar las semanas de descarga en deportes de fuerza y físico: un consenso internacional. Sports Med Open 9:87.",
        "https://pubmed.ncbi.nlm.nih.gov/37730925/"),
    "llanos24": (
        "Llanos-Lagos y cols. (2024). La fuerza y la economía de carrera en corredores de medio fondo y fondo, a distintas velocidades: 31 estudios. "
        "Sports Med 54:895–932.", "https://pmc.ncbi.nlm.nih.gov/articles/PMC11052887/"),
    "lauersen18": (
        "Lauersen y cols. (2018). Entrenar fuerza previene lesiones deportivas, y más con más volumen e intensidad. Br J Sports Med 52:1557–1563.",
        "https://pubmed.ncbi.nlm.nih.gov/30131332/"),
    "coleman24": (
        "Coleman y cols. (2024). ¿Ganar más haciendo menos? Una semana sin entrenar en medio de un programa de fuerza. PeerJ 12:e16777.",
        "https://pubmed.ncbi.nlm.nih.gov/38274324/"),
    "pancar26": (
        "Pancar y cols. (2026). Semanas de descarga e hipertrofia en hombres jóvenes sin experiencia. Sci Rep 16.",
        "https://pubmed.ncbi.nlm.nih.gov/41730991/"),
    "refalo24": (
        "Refalo y cols. (2024). Hipertrofia similar llegando al fallo o quedándose a 1–2 repeticiones. J Sports Sci 42:85–101.",
        "https://pubmed.ncbi.nlm.nih.gov/38393985/"),
    "bickel11": futuro.REFS["bickel11"],
    "bosquet13": (
        "Bosquet y cols. (2013). Qué pasa con la fuerza al dejar de entrenar: un metaanálisis. Scand J Med Sci Sports 23:e140–e149.",
        "https://pubmed.ncbi.nlm.nih.gov/23347054/"),
    "barsuhn25": (
        "Barsuhn y cols. (2025). Subir las series o mantener las que ya hacías, en hombres entrenados. J Appl Physiol 138:259–269.",
        "https://pubmed.ncbi.nlm.nih.gov/39665246/"),
    "enes24": (
        "Enes y cols. (2024). Sumar series cada dos semanas en hombres entrenados. Med Sci Sports Exerc 56:553–563.",
        "https://pubmed.ncbi.nlm.nih.gov/37796222/"),
    "hermann25": (
        "Hermann y cols. (2025). Una serie por ejercicio, al fallo o casi, en gente entrenada. Med Sci Sports Exerc 57:2021–2031.",
        "https://pubmed.ncbi.nlm.nih.gov/40249908/"),
    "mannarino21": (
        "Mannarino y cols. (2021). Remo o curl con mancuerna: cuánto crece el brazo. J Strength Cond Res 35:2677–2681.",
        "https://pubmed.ncbi.nlm.nih.gov/31268995/"),
    "kinoshita26": (
        "Kinoshita y cols. (2026). Extensión de pierna o prensa: qué músculos del muslo y la cadera crecen. Med Sci Sports Exerc 58:1566–1580.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC13215645/"),
    "singer24": (
        "Singer y cols. (2024). Cuánto descansar entre series para crecer: metaanálisis. Front Sports Act Living 6:1429789.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11349676/"),
    "sodal23": (
        "Sødal y cols. (2023). Drop sets y crecimiento muscular: metaanálisis. Sports Med Open 9:66.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC10390395/"),
    "zhang25": (
        "Zhang y cols. (2025). Superseries o series normales: metaanálisis. Sports Med 55:953–975.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC12011898/"),
    "varovic25": (
        "Varović y cols. (2025). Entrenar con el músculo más largo o más corto: metaanálisis. Int J Sports Med 46:1027–1036.",
        "https://pubmed.ncbi.nlm.nih.gov/40570881/"),
}


# De estos solo se ha leído el resumen: se dice en la lista. Al conseguir el estudio completo y revisar su regla, se borra de aquí.
SUMMARY_ONLY = (
    "Costa y cols. (2022)", "Cuyul-Vásquez y cols. (2022)", "Esculier y cols. (2018)", "Foster (1998)",
    "Foster y cols. (2001)", "Helms y cols. (2015)", "Kassiano y cols. (2024)", "Kassiano y cols. (2025)", "Le Meur y cols. (2013)",
    "Minetti y cols. (2002)", "Muniz-Pumares y cols. (2025)", "Riegel (1981)", "Simão y cols. (2005)", "Townshend y cols. (2010)", "Tran y cols. (2025)", "Trowell y cols. (2024)", "Van Hooren y cols. (2024). Cuánto cargan", "Varović y cols. (2025)", "Warden y cols. (2021)",
    "Weidner y cols. (1998)")


def _ref(text: str, url: str) -> str:
    """Un estudio de la lista, con su enlace y, si no se consiguió completo, el aviso."""
    return (f"<li>{_esc(text)}{' <i>Solo el resumen.</i>' if text.startswith(SUMMARY_ONLY) else ''}"
            + (f" <a href='{url}' target='_blank' rel='noopener noreferrer'>Ver</a>" if url else "") + "</li>")


RUN_REFS: dict[str, tuple[str, str]] = {  # los de correr: los usan la lista de abajo y el paper de «papel/trote.tex»
    "frandsen25": (
        "Frandsen y cols. (2025). ¿Cuánto correr es demasiado? Sesiones de alto riesgo en 5.200 corredores. Br J Sports Med 59:1203–1210.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC12421110/"),
    "nielsen14": (
        "Nielsen y cols. (2014). Subir los kilómetros de golpe y el tipo de lesión: 873 principiantes. J Orthop Sports Phys Ther 44:739–747.",
        "https://doi.org/10.2519/jospt.2014.5164"),
    "damsted19": (
        "Damsted y cols. (2019). Cambios en los kilómetros de la semana y lesiones: 261 corredores que preparaban una media. J Orthop Sports Phys Ther 49:230–238.",
        "https://doi.org/10.2519/jospt.2019.8541"),
    "bosquet07": (
        "Bosquet y cols. (2007). Efectos de la puesta a punto en el rendimiento: un metaanálisis. Med Sci Sports Exerc 39:1358–1365.",
        "https://pubmed.ncbi.nlm.nih.gov/17762369/"),
    "vesterinen16": (
        "Vesterinen y cols. (2016). Entrenamiento guiado por VFC en corredores recreativos. Med Sci Sports Exerc 48:1347–1354.",
        "https://pubmed.ncbi.nlm.nih.gov/26909534/"),
    "nuuttila22": (
        "Nuuttila y cols. (2022). Entrenamiento individualizado según la recuperación en corredores recreativos. Med Sci Sports Exerc 54:1690–1701.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9473708/"),
    "munoz14": (
        "Muñoz y cols. (2014). ¿Mejora el entrenamiento polarizado a los corredores recreativos? Int J Sports Physiol Perform 9:265–272.",
        "https://pubmed.ncbi.nlm.nih.gov/23752040/"),
    "rosenblat25": (
        "Rosenblat y cols. (2025). Qué distribución de la intensidad mejora más: metaanálisis con datos individuales. Sports Med 55:655–673.",
        "https://doi.org/10.1007/s40279-024-02149-3"),
    "vickers16": (
        "Vickers y Vertosick (2016). Tiempos de carrera en 2.303 corredores recreativos. BMC Sports Sci Med Rehabil 8:26.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC5000509/"),
    "fokkema20": (
        "Fokkema y cols. (2020). Volumen, salida más larga, rendimiento y lesiones en media y maratón. Scand J Med Sci Sports 30:1692–1704.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7496388/"),
    "smyth21": (
        "Smyth y Lawlor (2021). Puestas a punto más largas y maratones más rápidos, en 158.000 corredores. Front Sports Act Living 3:735220.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC8506252/"),
    "feely23": (
        "Feely y cols. (2023). Lo que cuesta una pausa antes del maratón. Front Sports Act Living 4:1096124.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC9871827/"),
    "riegel81": (
        "Riegel (1981). Récords y resistencia humana. American Scientist 69:285–290.",
        ""),
    "lemeur13": (
        "Le Meur y cols. (2013). VFC más alta en atletas sobrecargados por el entrenamiento. Med Sci Sports Exerc 45:2061–2071.",
        "https://pubmed.ncbi.nlm.nih.gov/24136138/"),
    "silbernagel07": (
        "Silbernagel y cols. (2007). Seguir corriendo, guiándose por el dolor, durante la recuperación del tendón de Aquiles. Am J Sports Med 35:897–906.",
        "https://pubmed.ncbi.nlm.nih.gov/17307888/"),
    "warden21": (
        "Warden y cols. (2021). Cuánto cargar para volver a correr tras una lesión por estrés de la tibia o del pie. J Orthop Sports Phys Ther 51:322–330.",
        "https://pubmed.ncbi.nlm.nih.gov/33962529/"),
    "george24": (
        "George y cols. (2024). Criterios y pautas para volver a correr tras una lesión por estrés de la tibia: revisión de 50 estudios. Sports Med 54:2247–2265.",
        "https://pubmed.ncbi.nlm.nih.gov/39141251/"),
    "esculier18": (
        "Esculier y cols. (2018). Educar, sumar ejercicios o cambiar la técnica en 69 corredores con dolor de rodilla. Br J Sports Med 52:659–666.",
        "https://pubmed.ncbi.nlm.nih.gov/28476901/"),
    "vanhooren24": (
        "Van Hooren y cols. (2024). Cuánto cargan la rodilla, la tibia y el tendón de Aquiles la velocidad, los cerros y la cadencia. Scand J Med Sci Sports 34:e14570.",
        "https://pubmed.ncbi.nlm.nih.gov/38389144/"),
    "heiderscheit11": (
        "Heiderscheit y cols. (2011). Dar más pasos por minuto y la carga de cadera, rodilla y tobillo al correr. Med Sci Sports Exerc 43:296–302.",
        "https://pubmed.ncbi.nlm.nih.gov/20581720/"),
    "smyth20": (
        "Smyth y Muniz-Pumares (2020). Velocidad crítica calculada con datos de entrenamiento y rendimiento en maratón. Med Sci Sports Exerc 52:2637–2645.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7664951/"),
    "smyth22": (
        "Smyth y cols. (2022). Durabilidad: desacople del pulso en 82.303 maratonistas. Sports Med 52:2283–2295.",
        "https://link.springer.com/article/10.1007/s40279-022-01680-5"),
    "smyth18": (
        "Smyth (2018). Partir rápido y terminar lento: el ritmo de 1,7 millones de maratonistas aficionados. J Sports Anal 4:229–242.",
        "https://doi.org/10.3233/JSA-170205"),
    "haney11": (
        "Haney y Mercer (2011). Cuánto varía el ritmo en una maratón. Int J Exerc Sci 4:133–140.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC4738997/"),
    "nikolaidis19": (
        "Nikolaidis y cols. (2019). El ritmo de mujeres y hombres en media maratón y maratón. Medicina 55:14.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC6358870/"),
    "minetti02": (
        "Minetti y cols. (2002). Cuánta energía cuesta caminar y correr en subida y en bajada. J Appl Physiol 93:1039–1046.",
        "https://pubmed.ncbi.nlm.nih.gov/12183501/"),
    "townshend10": (
        "Townshend y cols. (2010). Cómo se regula el ritmo al correr en cerros. Med Sci Sports Exerc 42:160–169.",
        "https://pubmed.ncbi.nlm.nih.gov/20010117/"),
    "coyle98": (
        "Coyle (1998). Por qué sube el pulso en el ejercicio largo y qué hace la falta de agua. Int J Sports Med 19:S121–S124.",
        "https://pubmed.ncbi.nlm.nih.gov/9694416/"),
    "montain07": (
        "Montain y cols. (2007). El rendimiento en maratón con calor. Sports Med 37:320–323.",
        "https://pubmed.ncbi.nlm.nih.gov/17465598/"),
    "elhelou12": (
        "El Helou y cols. (2012). El clima en 60 maratones, con 1,8 millones de corredores. PLoS One 7:e37407.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC3359364/"),
    "mantzios22": (
        "Mantzios y cols. (2022). El clima y el rendimiento en 1.258 competencias de fondo. Med Sci Sports Exerc 54:153–161.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC8677617/"),
    "jenkins23": (
        "Jenkins y cols. (2023). La temperatura y la humedad, por separado, en 14 ciclistas. Exp Physiol 108:207–220.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC10103870/"),
    "hunterfujii26": (
        "Hunter, Fujii y cols. (2026). Correr 90 minutos a 19 y a 30 °C: 10 corredores entrenados. Scand J Med Sci Sports 36:e70394.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC13741990/"),
    "leslie24": (
        "Leslie y cols. (2024). El calor y los esfuerzos cortos en 15 corredores aficionados. Physiol Rep 12:e70013.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC11329748/"),
    "hottenrott16": (
        "Hottenrott y cols. (2016). Alternar trote y caminata en una maratón. J Sci Med Sport 19:64–68.",
        "https://pubmed.ncbi.nlm.nih.gov/25467199/"),
    "munizpumares25": (
        "Muniz-Pumares y cols. (2025). Distribución de la intensidad según el nivel, en 151.813 maratones. Sports Med 55:1023–1035.",
        "https://doi.org/10.1007/s40279-024-02137-7"),
    "bok22": (
        "Bok y cols. (2022). Métodos subjetivos para medir la intensidad: la prueba del habla. Sports Med 52:2085–2109.",
        "https://pubmed.ncbi.nlm.nih.gov/35507232/"),
    "foster98": (
        "Foster (1998). Monitoreo del entrenamiento: monotonía y tensión. Med Sci Sports Exerc 30:1164–1168.",
        ""),
    "banister91": (
        "Banister (1991). Modelo de impulso-respuesta del entrenamiento (Fitness y Fatiga).",
        ""),
    "qin25": (
        "Qin y cols. (2025). La carga reciente contra la habitual y las lesiones: metaanálisis de 22 estudios. BMC Sports Sci Med Rehabil 17:285.",
        "https://doi.org/10.1186/s13102-025-01332-x"),
    "nakaoka21": (
        "Nakaoka y cols. (2021). La carga reciente contra la habitual y las lesiones en 435 corredores. Sports Med 51:2437–2447.",
        "https://doi.org/10.1007/s40279-021-01483-0"),
    "impellizzeri20": (
        "Impellizzeri y cols. (2020). Problemas de medir la carga para prevenir lesiones. J Athl Train 55:893–901.",
        "https://pmc.ncbi.nlm.nih.gov/articles/PMC7534938/"),
    "knopp24": (
        "Knopp y cols. (2024). Lo que piden 92 planes de maratón en sus últimas 12 semanas. Sports Med Open 10:50.",
        "https://doi.org/10.1186/s40798-024-00717-5"),
    "wang23": (
        "Wang y cols. (2023). La puesta a punto en deportes de resistencia: metaanálisis. PLoS One 18:e0282838.",
        "https://doi.org/10.1371/journal.pone.0282838"),
    "fredette22": (
        "Fredette y cols. (2022). El entrenamiento y las lesiones al correr: revisión de 36 estudios. J Athl Train 57:650–671.",
        "https://doi.org/10.4085/1062-6050-0195.21"),
    "toresdahl23": (
        "Toresdahl y cols. (2023). Cómo entrenaron y cuánto se lesionaron 735 inscritos en la maratón de Nueva York. Br J Sports Med 57:146–152.",
        "https://doi.org/10.1136/bjsports-2022-105670"),
    "silva24": (
        "Silva Oliveira y cols. (2024). Entrenar en polos contra otros repartos de la intensidad: metaanálisis. Sports Med 54:2071–2095.",
        "https://doi.org/10.1007/s40279-024-02034-z"),
    "manresa21": (
        "Manresa-Rocamora y cols. (2021). Guiar el entrenamiento por la VFC: metaanálisis. Int J Environ Res Public Health 18:10299.",
        "https://doi.org/10.3390/ijerph181910299"),
    "haugen22": (
        "Haugen y cols. (2022). Cómo entrenan los mejores fondistas del mundo. Sports Med Open 8:46.",
        "https://doi.org/10.1186/s40798-022-00438-7"),
    "casado23": (
        "Casado y cols. (2023). Series a umbral con mucho volumen suave. Int J Environ Res Public Health 20:3782.",
        "https://doi.org/10.3390/ijerph20053782"),
    "zouhal24": (
        "Zouhal y cols. (2024). Descansar quieto o en movimiento entre series: revisión. Sports Med Open 10:21.",
        "https://doi.org/10.1186/s40798-024-00673-0"),
    "smyth21b": (
        "Smyth (2021). Cuándo y a quiénes les pega el muro en la maratón. PLoS One 16:e0251513.",
        "https://doi.org/10.1371/journal.pone.0251513"),
    "emig20": (
        "Emig y Peltonen (2020). El rendimiento de 14.000 corredores, visto en sus entrenamientos. Nat Commun 11:4936.",
        "https://doi.org/10.1038/s41467-020-18737-6"),
}


def _studies() -> str:
    refs = [
        ("Craven y cols. (2022). Efectos de una noche de poco sueño en el rendimiento físico: un metaanálisis. "
         "Sports Med 52:2669–2690.", "https://pmc.ncbi.nlm.nih.gov/articles/PMC9584849/"),
        ("Miller y cols. (2022). Seis relojes y anillos contra un laboratorio del sueño. Sensors 22:6317.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC9412437/"),
        ("Watson y cols. (2015). Cantidad de sueño recomendada para un adulto sano: consenso. J Clin Sleep Med 11:591–592.",
         "https://pubmed.ncbi.nlm.nih.gov/25979105/"),
        ("Saner y cols. (2020). Dormir poco cinco noches seguidas y la fabricación de proteína muscular en hombres "
         "jóvenes. J Physiol 598:1523–1536.", "https://pubmed.ncbi.nlm.nih.gov/32078168/"),
        ("Knowles y cols. (2018). Dormir poco y la fuerza muscular: revisión de 17 estudios. J Sci Med Sport 21:959–968.",
         "https://pubmed.ncbi.nlm.nih.gov/29422383/"),
        ("Natarajan y cols. (2021). La respiración de noche medida con relojes y la COVID-19. npj Digit Med 4:136.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC8443549/"),
        ("Leota y cols. (2025). Entrenar de noche: cuánto, a qué hora y cómo se duerme después. Nat Commun 16.",
         "https://pubmed.ncbi.nlm.nih.gov/40234380/"),
        ("Quer y cols. (2020). El pulso en reposo de 92.457 adultos con reloj durante dos años. PLoS One 15:e0227709.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC7001906/"),
        ("McNulty y cols. (2020). El ciclo menstrual y el rendimiento deportivo: revisión de 78 estudios. Sports Med 50:1813–1827.",
         "https://pubmed.ncbi.nlm.nih.gov/32661839/"),
        ("Kodama y cols. (2009). La capacidad aeróbica y la mortalidad: 33 estudios con 102.980 personas. JAMA 301:2024–2035.",
         "https://pubmed.ncbi.nlm.nih.gov/19454641/"),
        ("Zhang y cols. (2016). Pulso en reposo y mortalidad: 46 estudios con 1,2 millones de personas. CMAJ 188:E53–E63.",
         "https://pubmed.ncbi.nlm.nih.gov/26598376/"),
        ("Watson y cols. (2015). Cuánto deberían dormir los adultos: recomendación de la Academia Americana de Medicina del Sueño. Sleep 38:843–844.",
         "https://pubmed.ncbi.nlm.nih.gov/26039963/"),
        ("Bull y cols. (2020). Las recomendaciones de la OMS sobre actividad física y conducta sedentaria. Br J Sports Med 54:1451–1462.",
         "https://pubmed.ncbi.nlm.nih.gov/33239350/"),
        ("Weidner y cols. (1998). Entrenar con un resfrío: cuánto dura y qué tan fuerte es. Med Sci Sports Exerc 30:1578–1583.",
         "https://pubmed.ncbi.nlm.nih.gov/9813869/"),
        ("Dick y Diehl (2014). La fiebre en quienes hacen deporte: revisión. Sports Health 6:225–231.",
         "https://pubmed.ncbi.nlm.nih.gov/24790692/"),
        ("Snyders y cols. (2022). Enfermedad respiratoria aguda y volver al deporte: metaanálisis de 54 estudios. Br J Sports Med 56:223–231.",
         "https://pubmed.ncbi.nlm.nih.gov/34789459/"),
        ("Faust y cols. (2020). Acostarse a otra hora y el pulso en reposo. npj Digit Med 3:39.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC7090013/"),
        ("Pietilä y cols. (2018). Alcohol y recuperación en las primeras horas de sueño, en 4.098 personas. JMIR Ment Health 5:e23.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC5878366/"),
        ("O'Connor y cols. (2025). La temperatura de la pieza y la VFC de noche en personas mayores. BMC Med 23:703.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC12751657/"),
        ("Goodale y cols. (2019). Lo que cambia en el cuerpo durante el ciclo menstrual, medido en la muñeca. J Med Internet Res 21:e13404.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC6495289/"),
        ("Alzueta y cols. (2022). Sueño, temperatura y pulso durante el ciclo menstrual. Int J Womens Health 14:491–503.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC9005074/"),
        ("Li y cols. (2023). Cuánto cambia el largo del ciclo menstrual: Apple Women's Health Study. npj Digit Med 6:100.",
         "https://pubmed.ncbi.nlm.nih.gov/37248288/"),
        ("Jasinski y cols. (2024). El pulso y la VFC de cada día durante el ciclo menstrual, medidos con reloj. npj Digit Med 7.",
         "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11666598/"),
        ("Armour y cols. (2019). El ejercicio para los cólicos menstruales. Cochrane Database Syst Rev 9:CD004142.",
         "https://pubmed.ncbi.nlm.nih.gov/31538328/"),
        ("Yuan y cols. (2026). El calor para los cólicos menstruales: revisión y metaanálisis. Front Med 12:1730505.",
         "https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12876241/"),
        ("Windred y cols. (2023). La regularidad del sueño predice la mortalidad mejor que su duración. Sleep 47:zsad253.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC10782501/"),
        ("Esmaeilpour y cols. (2024). Detección de infecciones respiratorias con relojes en 470 trabajadores de la salud. "
         "JMIR Form Res 8:e53716.", "https://pmc.ncbi.nlm.nih.gov/articles/PMC11292157/"),
        ("Prigent y cols. (2022). Cómo cambian el pulso y la técnica en una media maratón. Front Physiol 13:814172.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC8874325/"),
        ("Hunter y cols. (2026). Durabilidad del pulso y de la técnica durante una maratón. J Sports Sci 44:131–145.",
         "https://pubmed.ncbi.nlm.nih.gov/41102929/"),
        ("Szymanek y cols. (2020). La cadencia y las lesiones en 381 militares que corrían. Int J Sports Phys Ther 15:221–228.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC7134352/"),
        ("Smith y cols. (2022). Qué tan bien miden el rebote los aparatos para correr. PLoS One 17:e0277810.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC9671438/"),
        ("Trowell y cols. (2024). Cómo cambia la forma de correr con el cansancio: metaanálisis de 16 estudios. Sports Biomech 24:3109–3135.",
         "https://pubmed.ncbi.nlm.nih.gov/38752790/"),
        ("Van Hooren y cols. (2024). La técnica y la economía al correr: metaanálisis de 51 estudios. Sports Med 54:1269–1316.",
         "https://pmc.ncbi.nlm.nih.gov/articles/PMC11127892/"),
        *RUN_REFS.values(),
        *futuro.REFS.values(),
    ]
    return ("<section><h3>Estudios en los que se basa</h3><p>Donde dice «solo el resumen» no tuve el estudio completo.</p>"
            f"<ul class='refs'>{''.join(_ref(*x) for x in refs)}</ul></section>")


def _explain(a: Analysis, races_hint: str) -> str:
    m = a.model
    who = {"FEMALE": "mujer", "MALE": "hombre"}.get((a.athlete.gender or "").upper(), "hombre (por defecto)")
    source = {"garmin": "de tu perfil de Garmin", "manual": "ingresada a mano",
              "observada": "la más alta registrada en tus actividades"}[a.athlete.hr_max_source]
    lifts = records = ""  # lo que sale de tus series: solo si las anotas
    if a.gym:
        lifts = f"""<p>Cada ejercicio se compara con la vez anterior en la misma rutina. Con el mismo peso mandan las repeticiones
(una menos cuenta como igual); si el peso cambió, tu 1RM estimado: mejor desde +{fmt(entreno.E1RM_UP, 0)}% y menos desde
{fmt(entreno.E1RM_DOWN)}%, y subir de peso sin bajar de ahí también es mejorar. «Tocaba» es la meta que salía de tu historial ese día.
Si un ejercicio del final bajó, se sugiere adelantarlo: la fuerza sube más en los que van primero, aunque el músculo crece
parecido en cualquier orden (Nunes y cols., 2021).</p>
"""
        records = ("Un récord de fuerza es una serie con un 1RM estimado más alto que todas las anteriores de ese ejercicio en el "
                   "mismo gimnasio (o en la misma rutina, si su nombre no dice cuál), con "
                   f"{semana.MIN_SESSIONS} sesiones previas o más. ")
    return f"""
<div class='explain'>
<section><h3>Carga de cada sesión: TRIMP</h3>
<p><code>TRIMP = Σ minutos × x × {fmt(m.a, 2)}·e^({fmt(m.b, 2)}·x)</code>, con
<code>x = (FC − {fmt(m.hr_rest, 0)}) / ({fmt(m.hr_max, 0)} − {fmt(m.hr_rest, 0)})</code>, sumado muestra a muestra.</p>
<p>FC máxima {fmt(m.hr_max, 0)} ({source}), FC de reposo {fmt(m.hr_rest, 0)} y coeficientes de Banister
para {who}. Dominio <b>Fuerza</b>: {"fuerza, HIIT y lo anotado en Hevy" if a.gym else "fuerza y HIIT"}. Todo lo demás es <b>Aeróbico</b>.</p></section>
{_explain_gym(a)}
<section><h3>Fitness, Fatiga y Frescura (modelo de Banister)</h3>
<p><code>Fit = Fit₋₁ + (TRIMP − Fit₋₁) / {load.CTL_DAYS}</code> ·
<code>Fat = Fat₋₁ + (TRIMP − Fat₋₁) / {load.ATL_DAYS}</code> · <code>Frescura = Fit − Fat</code>.</p>
<p>Arrancan con tu carga promedio de las primeras {load.SEED_DAYS // 7} semanas (no desde cero). Las primeras
{load.CTL_DAYS // 7} semanas, sombreadas, valen menos: el modelo todavía se está llenando.</p></section>
<section><h3>Tendencia y Nivel al correr (diseño propio)</h3>
<p>La <b>eficiencia</b> de cada carrera al aire libre es <code>velocidad ajustada por pendiente / (FC − reposo)</code>,
en metros por latido, sin los primeros 5 minutos. Se corrige por intensidad con tu propia relación entre eficiencia y
FC ({fmt(a.intensity_slope * 10, 3, signed=True)} m/latido por cada 10 lpm, llevada a {fmt(a.hr_ref, 0)} lpm).</p>
<p><b>Nivel</b> = promedio con peso e^(−días/{efficiency.LEVEL_DAYS:.0f}). <b>Tendencia</b> = tanh((nivel de
{efficiency.TREND_DAYS:.0f} días / nivel de {efficiency.LEVEL_DAYS:.0f} días − 1) / {efficiency.TREND_SCALE:.0%}),
atenuada si hay pocas carreras recientes. Tu eficiencia cambia cerca de un {efficiency.spread([x.ef_adj for x in a.activities if x.ef_adj]) * 100:.0f}% de una salida a otra, así que la tendencia también se mueve sola:
solo se dice que corres mejor o peor cuando pasa del doble de eso. {'El calor de cada salida ya está descontado (ver «El calor»).' if a.heat.runs else 'Ojo: no está corregida por calor, que sube la FC.'}</p></section>
<section><h3>Fase y Fatiga</h3>
<p><b>Fase</b>, según el cambio del Fitness en 7 días: ≥ +10% construcción fuerte, +4 a +10% construcción,
−4 a +4% mantenimiento, −10 a −4% descarga, &lt; −10% desentrenamiento.</p>
<p><b>Fatiga</b>, según la Frescura en % del Fitness: &gt; +20% muy fresco, +5 a +20% fresco, −10 a +5% neutral,
−30 a −10% cargado (carga productiva) y &lt; −30% sobrecarga.</p></section>
<section><h3>Tu franja</h3>
<p>Va desde un {fmt(states.VERY_FRESH, 0)}% bajo tu Fitness hasta un {fmt(-states.OVERLOAD, 0)}% sobre él: son los mismos límites con que tu Frescura pasa a «muy fresco» y a «sobrecarga». Garmin hace
algo parecido con su carga aguda, que se queda en lo óptimo entre 0,8 y 1,5 veces su carga crónica, pero le da muy poca carga a la fuerza.</p>
<p>Al juntar 22 estudios de deportes como fútbol, tenis y rugby (ninguno de corredores ni de gimnasio), las lesiones fueron menos frecuentes con una carga reciente de 0,8 a 1,3 veces la de costumbre, aunque sus autores piden usarlo con cautela (Qin y cols., 2025). En
corredores los estudios no coinciden: en dos, pasarse fue de la mano con menos lesiones (Nakaoka y cols., 2021; Frandsen y cols., 2025); en 735 que preparaban una maratón, los días con 1,5 veces o más, con un poco más (Toresdahl y cols., 2023). Y hay críticas de fondo a esta forma de comparar (Impellizzeri y cols., 2020). Por eso la
franja dice si haces más o menos que de costumbre; no calcula tu riesgo de lesión. Al correr, lo que sí pesó fue una salida más larga que las del último mes, ya desde un 10% más, y eso se mira aparte.</p>
<p>«Si mañana toca…» suma a tu Fatiga y a tu Fitness, con las fórmulas de arriba, una sesión como las tuyas: la del medio de tus últimas {franja.WINDOW // 7} semanas de cada tipo y tu salida más larga del mes.
Si hoy todavía no entrenas, lo calcula para hoy.</p></section>
{futuro.explain()["pausa"]}
<section><h3>Tu salud a largo plazo</h3>
<p>Mes a mes, el último año. El <b>VO2max</b> es el que estima Garmin. En estudios que lo sacaron de pruebas de esfuerzo, más alto se asoció a menos mortalidad, un 13% menos por cada 3,5 ml/kg/min (Kodama y cols., 2009).
El <b>pulso en reposo</b> es tu promedio de 4 semanas: más bajo suele ir con mejor forma, y más alto se asoció a más riesgo (Zhang y cols., 2016). En el <b>sueño</b>
se recomiendan 7 horas o más en adultos (Watson y cols., 2015). En la <b>actividad</b>, la OMS recomienda de {salud.WHO_LOW} a {salud.WHO_HIGH} minutos por semana de
actividad moderada (o la mitad, si es intensa) y fuerza al menos {salud.WHO_STRENGTH} días (Bull y cols., 2020). Aquí se suman todos tus minutos de ejercicio
sin separar la intensidad, así que es una referencia. Son asociaciones entre muchas personas, no un pronóstico tuyo. Si casi no corres, la pestaña Cardio usa esa misma
meta de {cardio.GOAL} minutos: lo que falta se reparte en sesiones como las que sueles hacer y en los días que quedan. Con un resfrío, esa meta espera.</p></section>
<section><h3>Tu año</h3>
<p>Cuenta tus entrenamientos desde el 1 de enero; las toneladas son los kilos por las repeticiones de tus series efectivas. «Lo que más creció» compara la mejor serie de tus
{anual.FIRST} primeras sesiones del año con la de las {anual.LAST} últimas, siempre en el mismo gimnasio, y muestra series que hiciste, no un máximo estimado. Pide {anual.SESSIONS} sesiones o más,
con {anual.APART // 7} semanas entre la primera y la última.</p></section>
<section><h3>Tu ciclo</h3>
<p>Solo en perfiles de mujer y si lo marcas. El largo de tu ciclo es la mediana de tus últimos ciclos (o {ciclo.USUAL} días, mientras no haya); la ovulación se estima unos {ciclo.LUTEAL} días
antes de la próxima regla. La próxima regla va como un rango: los ciclos de una misma persona cambian varios días (Li y cols., 2023), y con pocas fechas tampoco se sabe bien tu largo. En el rango
caen unas 2 de cada 3 veces, y crece mientras más lejos esté; con más de {fmt(ciclo.SURE, 0)} días de duda, no se dice cómo te tocaría la carrera. En la segunda mitad es normal que suban el pulso en reposo, la temperatura y la respiración, y que baje la VFC (Goodale y cols., 2019;
Alzueta y cols., 2022): Pulsar lo dice en vez de tratarlo como algo raro. El rendimiento casi no cambia entre fases, y lo poco que cambia depende de cada mujer
(McNulty y cols., 2020): por eso tu plan no cambia solo por la fecha.</p>
<p>Si marcas que algo te molesta, la sesión de hoy se puede cambiar por la próxima suave donde quepa sin quedar pegada a otra exigente; si no cabe, queda en un trote corto (son reglas de Pulsar).
El calor alivia los cólicos (Yuan y cols., 2026). Entrenar seguido, unas 3 veces por semana durante 2 meses o más, también podría, aunque la evidencia es de baja calidad (Armour y cols., 2019). Algo «se repite» si lo marcaste en al menos {ciclo.TIMES} de
tus últimas {ciclo.CYCLES} reglas. Tu patrón de pulso compara la última semana de cada ciclo con sus días 2 al 8, donde suele estar lo más alto y lo más bajo (Jasinski y cols., 2024), y pide
{ciclo.PULSE_CYCLES} ciclos con datos.</p></section>
<section><h3>Recuperación</h3>
<p>Se compara tu VFC promedio de 7 días con tu rango normal (el que calcula Garmin), tu pulso en reposo con la mediana
de tus 30 días anteriores (alerta desde +{insights.RHR_HIGH:.0f} lpm) y tu sueño de anoche con el tuyo de siempre. Cuenta como
mala noche si dormiste menos de {insights.SHORT_SLEEP_H:.0f} horas y al menos {fmt(insights.SLEEP_DROP_H, 0)} hora menos que de costumbre (la
mediana de 30 noches), o si el puntaje de Garmin fue menor que {insights.POOR_NIGHT}. Si tu VFC está baja, o hay dos señales a la
vez, el resumen te sugiere ir suave aunque tu carga diga que puedes exigirte; con una sola, como una mala noche, te avisa. Y si dormiste poco
pero lo de siempre, no es un aviso: solo se guarda el «día ideal» para cuando dormiste bien.</p>
<p>El <b>pulso en reposo</b> lo mide Garmin. Pulsar muestra además el promedio de {reposo.MONTH} días y el de hace 3 meses, porque de un día a
otro varía solo: unos 3 lpm dentro de la semana (Quer, 2020).</p>
<p><b>Hoy</b> se calcula hora a hora: el cansancio baja de a poco mientras descansas, también de noche, y sube cuando entrenas. A medianoche no salta, al despertar
ya se nota lo que descansaste y al final del día da lo mismo que las fórmulas de arriba.</p>
<p>La <b>Frescura</b> no incluye el sueño: sale solo de lo que entrenas. Por eso puede estar alta después de varios días
de descanso aunque hayas dormido mal. Van separadas porque son dos cosas distintas, y el titular de arriba las junta. En
promedio, una noche de poco sueño baja el rendimiento físico cerca de un 7,5%, con mucha diferencia entre estudios
(Craven y cols., 2022). En la fuerza máxima, una mala noche casi no se notó. Tres seguidas durmiendo 3 horas sí la bajaron en el peso muerto, la prensa y el press de banca,
pero no en el curl; lo probó un solo estudio, con 8 hombres (Knowles y cols., 2018).</p></section>
<section><h3>VFC de anoche, respiración y temperatura</h3>
<p>La parte azul de cada barra es lo normal en ti: la mediana de tus {senales.BASE_DAYS} noches anteriores y {fmt(senales.OUT, 0)} veces lo que sueles
variar, hacia cada lado. El rojo suave marca el lado que preocupa. En el sueño, que cambia mucho más, es el tramo donde caen 8 de cada 10 de tus noches:
dice si dormiste como siempre, no si te alcanzó; eso lo dice la raya, que es lo que Garmin estima que necesitabas.</p>
<p>En la VFC hay dos rangos. El de Garmin es para tu promedio de 7 días: está en su gráfico y, si el promedio se sale, también al tocar la tarjeta. El de una noche es el de la barra y es más ancho, porque
una noche suelta varía más. En los demás datos, el rango de 7 días sale de tus promedios de los {senales.WEEK_BASE} días anteriores; muestra lo que
se mantiene, pero no cambia el consejo del día. Una VFC alta suele ser descanso; pero en atletas con
semanas de mucha carga también subió cuando ya estaban sobrecargados (Le Meur y cols., 2013), y por eso con carga alta no se
toma como buena señal. En dos estudios con corredores, los investigadores tomaban como mala señal salirse del rango, por arriba o por abajo (Vesterinen y cols., 2016; Nuuttila y cols., 2022). Pulsar la muestra, pero no
baja tu día por eso: sola no basta, y casi nunca se ve junto a otra señal.</p>
<p>La respiración es la de mientras duermes: casi no cambia de una noche a otra y suele subir al enfermarse (Natarajan y
cols., 2021); en adultos sanos va de 12 a 19 por minuto. La temperatura de la piel es la diferencia con tu nivel de siempre, según Garmin; no es la temperatura de tu
cuerpo. Lo normal en ti se calcula igual que con la VFC. Si tu reloj no mide alguna, no aparece en ninguna parte.</p></section>
<section><h3>Las fases de tu sueño</h3>
<p>Profundo, REM y ligero los estima tu reloj con tu pulso y tus movimientos. Sabe bien cuándo duermes, pero se equivoca seguido en la fase: contra un
laboratorio del sueño, un Garmin acertó si la persona dormía o no el 89% del tiempo, y en qué fase estaba, el 50% (Miller y cols., 2022). Por eso
ninguna fase cambia el aviso de arriba ni el consejo del día.</p>
<p>«Lo tuyo» es la mediana de tus {fases.BASE} noches anteriores, y la barra, el tramo donde caen 8 de cada 10. El profundo o el REM van en rojo solo si quedan
bajo ese tramo. «Cuando duermes … o más» compara tus noches más largas, una de cada cinco, con las demás; aparece solo si la diferencia se nota.</p></section>
<section><h3>Sueño que te falta</h3>
<p>Cada noche Garmin estima cuánto necesitabas dormir. Pulsar le resta lo que dormiste y promedia las últimas
{insights.SLEEP_WEEK} noches (con {insights.SLEEP_MIN_NIGHTS} o más con datos). Una noche larga compensa una corta
dentro de la semana. Es información de fondo y está en Recuperación: no cambia el titular{" ni los pesos que te propongo" if a.gym else ""},
porque a casi nadie le alcanza para esa meta y un aviso de todos los días no avisa nada.</p>
<p>Es una estimación de tu reloj, no un examen. En hombres jóvenes, cinco noches con 4 horas en cama bajaron la
fabricación de proteína muscular (Saner y cols., 2020); ese estudio no midió faltas más chicas.</p></section>
<section><h3>Regularidad del sueño</h3>
<p>Es el Índice de Regularidad del Sueño: qué parte del día coincide tu estado (dormido o despierto) con el de 24 horas
antes, en tus últimas {horarios.NIGHTS} noches. <code>índice = 200 × coincidencia − 100</code>: 100 es todas las noches
iguales y 0, al azar. Las etiquetas usan los valores del estudio de Windred y cols. (2023): la mediana fue 81 y la mitad
del medio quedó entre 73,8 y 86,3. En ese estudio, con 60.977 personas, las de horarios más parejos tuvieron entre 20 y 48% menos riesgo
de morir en los años siguientes, y eso lo predijo mejor que las horas dormidas. Es una asociación: no prueba que sea la causa. Aquí sale de tus horas de dormirte y de despertar, sin siestas ni despertares de la
noche, así que puede dar algo más alto que en el estudio.</p></section>
<section><h3>A qué se puede deber</h3>
<p>Cuando algo se sale hacia el lado que preocupa, primero se buscan pistas en tus datos: un día de entrenamiento con {fmt(causas.HARD)} veces tu carga
habitual, haber terminado de entrenar a menos de {fmt(causas.LATE_H, 0)} horas de dormirte, acostarte {fmt(causas.BED_H, 0)} hora más tarde o dormir {fmt(causas.SLEEP_H, 0)}
hora menos que de costumbre, más estrés el día anterior o una semana con un {fmt((causas.WEEK_MORE - 1) * 100, 0)}% más de carga. Si no hay ninguna, también te lo digo.
Después van las causas que el reloj no puede ver.</p>
<p>En qué se apoya: en 4 millones de noches, entrenar más fuerte y más cerca de dormirse fue de la mano con un pulso más alto y una VFC más baja;
terminando 4 horas antes el sueño ya no cambió, aunque tras un día fuerte el pulso igual quedó algo más alto (Leota y cols., 2025). Acostarse aunque sea 30 minutos más tarde subió el pulso en reposo hasta el día siguiente (Faust y cols., 2020).
El alcohol sube el pulso y baja la VFC, también con poco (Pietilä y cols., 2018). Una pieza a más de 24 °C hizo algo parecido en mayores de 65 años
(O'Connor y cols., 2025). Al enfermarse suele subir la respiración de noche: se midió con COVID-19 (Natarajan y cols., 2021). En la segunda mitad del ciclo
menstrual suben la temperatura, el pulso y la respiración (Goodale y cols., 2019; Alzueta y cols., 2022); solo se nombra si tu perfil de
Garmin dice que eres mujer. Son cosas que van juntas en grupos de personas: en tu caso, son posibles causas y no un diagnóstico.</p></section>
<section><h3>Cuándo te aviso que algo cambió en tu cuerpo</h3>
<p>Mira tu pulso en reposo, tu VFC, tu respiración y tu estrés, y la temperatura de tu piel si tu reloj la mide. Cada uno se
compara con la mediana de tus {senales.BASE_DAYS} días anteriores; se sale de lo tuyo cuando se aleja {fmt(senales.OUT, 0)} veces lo
que sueles variar. Con {senales.ALERT} o más a la vez hacia el lado malo, el resumen te avisa y te sugiere ir suave. Es poco frecuente a
propósito: un aviso que suena siempre se ignora.</p>
<p>No es un diagnóstico. En un estudio con relojes y avisos parecidos, solo entre 4 y 10% terminó siendo una infección
(Esmaeilpour y cols., 2024): lo más común es que haya otra explicación, o que no se encuentre ninguna.</p></section>
<section><h3>Cómo te fue</h3>
<p>Lo que ves cambia con lo que hiciste. En el gimnasio, la imagen de cada ejercicio con cuánto cambió desde la vez anterior: verde si subió, ámbar si bajó y azul si es nuevo. Al tocarlo se abren sus series. Al correr, el mismo dibujo
de «Por km»: la curva de tu salida o, con series, su huella. En el resto hay columnas. En el cardio con una zona en el nombre, qué parte del tiempo estuviste en ella, con tus sesiones anteriores a la izquierda. Si no hay con qué comparar, los
minutos en cada zona de pulso.</p>
{lifts}<p>Al correr, tu eficiencia se compara con la de tus salidas de un largo parecido (en las largas el pulso siempre termina más alto) o, si tienes menos de {insights.EASE_ALIKE}, con tu nivel del día
anterior. Solo se dice que fue mejor o que te costó cuando se sale de lo que varías de un día a otro: {fmt(insights.EASE_SURE, 0)} veces esa variación, y nunca menos de un {fmt(insights.EASE_BETTER, 0)}%
para mejor ni de un {fmt(insights.EASE_WORSE, 0)}% para peor. Si el nombre de la sesión dice que era suave (rodaje, largo, zona 2…), se espera al menos
{fmt(entreno.EASY_OK * 100, 0)}% del tiempo con tu pulso suave: hasta {carrera.easy_hr(a)[1]} pulsaciones, el mismo límite de tu plan de carrera (o el techo de la zona, si el nombre la dice). En otro cardio, si dice «zona 2», al menos {fmt(entreno.ZONE_IN * 100, 0)}% en ella. Poder conversar
sin cortarte es una forma probada de saber que vas suave (Bok y cols., 2022); los porcentajes son una regla mía. Las zonas son las que tienes en Garmin: si
están mal puestas, esto también se equivoca.</p></section>
<section><h3>Tus salidas, a fondo</h3>
<p>Cada kilómetro se compara con el resto de esa misma salida. «Inicio» y «Final» son el primer y el último tercio. Los estudios dicen qué mirar; los márgenes desde los que se avisa son una regla mía.</p>
<p><b>Ritmo en plano.</b> Subir cuesta más energía que ir en plano, y bajar menos (Minetti y cols., 2002): ocho corredores con experiencia fueron un 23% más lentos en las subidas y un 14% más rápidos
en las bajadas (Townshend y cols., 2010). Por eso cada kilómetro se juzga con la pendiente descontada y sin las pausas (menos de {fmt(STILL_SPEED)} m/s).</p>
<p><b>Partir rápido e ir parejo.</b> En 1,7 millones de maratonistas aficionados, los mejores tiempos fueron de quienes partieron a su ritmo promedio; más de un 5% sobre él, subió el riesgo de desplomarse al final (Smyth, 2018). Los más rápidos variaron menos su
ritmo (Haney y Mercer, 2011). En media maratón lo habitual es ir perdiendo ritmo, y se aconseja ir más parejo (Nikolaidis y cols., 2019). Se avisa si el primer tercio fue un 6% más rápido que el último, o si
los kilómetros se alejan en promedio más de un {fmt(kilometros.UNEVEN * 100, 0)}% de tu ritmo.</p>
<p><b>El pulso que se despega.</b> En una salida larga el pulso sube aunque el ritmo no cambie, más con calor y con falta de agua (Coyle, 1998, en ciclistas). Cuánto sube, y desde qué kilómetro, se relacionó con el tiempo
final de 82.303 maratonistas (Smyth y cols., 2022). El kilómetro que se nombra es el primero desde el que avanzas un {fmt(kilometros.UNHITCHED * 100, 0)}% menos por latido que al principio y ya no lo recuperas.
En siete maratones, el calor les costó más tiempo a quienes llegaron del puesto 25 al 300 que a los tres primeros (Montain y cols., 2007).</p>
<p><b>El calor.</b> La temperatura es la del aire donde partiste, hora por hora ({clima.SOURCE}); la humedad suma algo si hacía calor. Bajo {fmt(clima.COMFORT, 0)} °C no se descuenta nada: en 1.258 competencias lo mejor se corrió entre
10 y 17,5 °C, y cada grado fuera de ahí costó de 0,3 a 0,4% (Mantzios y cols., 2022). Al mismo pulso cuesta más. En 14 personas pedaleando, el pulso subió cerca de un latido por grado (Jenkins y cols., 2023), y 10 corredores entrenados fueron un 7%
más lentos en el umbral aeróbico a 30 °C que a 19 (Hunter, Fujii y cols., 2026). Por eso Pulsar parte de {fmt(clima.PULSE)}% por grado al mismo pulso y de {fmt(clima.EFFORT)}% en los tramos rápidos, donde 15 aficionados perdieron un 4% entre 21 y 34 °C (Leslie y cols., 2024).
Después mide lo tuyo, separándolo de lo que mejoraste en esos meses, y promedia los dos según cuánto se sabe de cada uno: hoy usa {fmt(a.heat.slope, 2)}% por grado para ti. Es una estimación: no cuenta el sol, el viento ni la sombra.
En «Cómo te fue», la regla marca como ideal de {fmt(clima.COLD, 0)} a {fmt(clima.COMFORT, 0)} °C: en 1,8 millones de llegadas a la meta de maratones, lo mejor estuvo entre 4 y 10 °C según el nivel (El Helou y cols., 2012).</p>
<p><b>Qué cambia con eso.</b> Tu nivel y tu avance se calculan sin contar el calor, para que el verano no parezca una pérdida de forma. Con el pronóstico ({clima.SOURCE}) se calcula lo mismo para cada hora de partida, de las {mejor_hora.FIRST} a las {mejor_hora.LAST}, con el aire de todo el rato
que vas a correr: si entre la mejor y la peor hay menos de {mejor_hora.EVEN} segundos por km, cualquier hora sirve. Y si no llegaste a un ritmo por un día más caluroso que los de esas semanas, no se propone bajarlo. Si todas tus
salidas son con calor, sí: ahí lo que hay que ajustar es el plan.</p>
<p><b>La técnica.</b> Con el cansancio, a la misma velocidad cada pie pasa más tiempo en el suelo (Trowell y cols., 2024); también se vio en aficionados durante una media maratón (Prigent y cols., 2022).
Pero ir más lento ya cambia la técnica por sí solo: en 69 maratonistas, a quienes más se les despegó el pulso también se les deterioró más la técnica, pero casi toda esa diferencia desapareció al descontar la velocidad (Hunter y cols., 2026). Por eso primero se calcula cuánto contacto es
normal en ti a cada ritmo, con tus otras salidas, y solo se avisa si al final pasó {fmt(kilometros.HEAVY_FEET, 0)} milésimas de eso.</p>
<p><b>Por qué no te doy un número ideal.</b> Entre corredores, el contacto y la zancada casi no se relacionan con gastar menos energía, y la cadencia, poco (Van Hooren y cols., 2024). En 381 militares que corrían, los
que se lesionaron tenían la misma cadencia que los demás, aunque fueron pocos (Szymanek y cols., 2020). El rebote que miden los aparatos sirve para compararte contigo, pero el valor exacto cambia de uno a otro (Smith y cols., 2022).</p>
<p><b>Caminar a ratos.</b> En una maratón, 21 aficionados que caminaron un minuto cada 2,5 km demoraron parecido a 19 que corrieron todo (7 minutos más, que pudo ser casualidad) y dijeron terminar con menos dolor y cansancio (Hottenrott y cols., 2016). No se marca como error.</p></section>
<section><h3>Tu semana</h3>
<p>De lunes a domingo, contra el promedio de tus {semana.USUAL_WEEKS} semanas anteriores. Solo se nombra lo que cambió lo
suficiente: {round(semana.SLEEP_STEP_H * 60)} minutos de sueño por noche, {fmt(semana.HRV_STEP * 100, 0)}% de VFC o
{fmt(semana.RHR_STEP, 0)} lpm de pulso en reposo. {records}El consejo es uno
solo, por orden: tu cuerpo, la carga, el sueño (si dormiste menos que de costumbre), la constancia y al final los detalles.</p></section>
<section><h3>Qué renglones ves en Hoy</h3>
<p>Depende de lo que entrenaste las últimas 12 semanas. Con {insights.MIN_STRENGTH} sesiones de fuerza o más aparece
«{coach.LABELS['fuerza']}»; con {insights.MIN_RUNS} salidas a correr o más, los de correr. El día que ya entrenaste, arriba va cómo te fue y después, qué viene mañana.</p></section>
<section><h3>Picos de distancia y monotonía</h3>
<p>Cada salida se compara con la más larga de los {insights.SPIKE_WINDOW} días anteriores: hasta +10% sin pico (o medio kilómetro más, si corres menos de 5, y con un {fmt((insights.GPS - 1) * 100, 0)}% de margen, que es
lo que puede errar el reloj; es el mismo tope con que se arma tu plan),
+10 a +30% pequeño, +30 a +100% moderado y más del doble grande. En más de 5.000 corredores con reloj, que una sola salida pasara en más de un 10% a la más larga del mes se asoció a más
lesiones, y más aún sobre el doble; el cambio del total de la semana no mostró esa relación (Frandsen y cols., 2025), aunque en estudios más chicos los saltos grandes sí (abajo, en «Los kilómetros»). <b>Monotonía</b> = carga media de 7 días ÷ su
desviación estándar; <b>tensión</b> = carga de la semana × monotonía.</p></section>
<section><h3>Puesta a punto</h3>
<p>Desde 5 semanas antes de tu próxima carrera, Pulsar proyecta tu Frescura del día de la carrera si sigues igual y
si haces {insights.TAPER_DAYS} días de puesta a punto: la penúltima semana a ~65% y la última a ~35% de tu carga
habitual (en promedio, bajar el volumen 41–60% sin tocar la intensidad).</p></section>
{_explain_week(a)}
{_explain_race(a)}
<section><h3>Velocidad crítica y durabilidad</h3>
<p>Con tus mejores tiempos de 2 a 40 minutos de las últimas 16 semanas (1 km, milla, 5 km...) se ajusta la recta
<code>distancia = VC × tiempo + D′</code>. En maratón, los corredores sostienen en promedio ~85% de su VC (los más
rápidos ~93%, los más lentos ~79%). El <b>desacople</b> compara latidos por metro entre la primera y la segunda mitad
de cada fondo de 1 hora o más, sin los primeros 10 minutos, y solo si fuiste parejo: con series o con un final a ritmo, el pulso cambia porque cambió el ritmo. En maratón, comparando los kilómetros 35 a 40 con los 5 a 10, los corredores que lo mantuvieron bajo rindieron mejor (Smyth y cols., 2022).</p></section>
<section><h3>Carreras</h3>
<p>Las líneas punteadas marcan carreras: las que marcaste como «Carrera» en Garmin y {races_hint}.</p></section>
{_studies()}
</div>"""


def _explain_week(a: Analysis) -> str:
    """De dónde sale la meta de la semana de quien corre sin un plan."""
    if not insights.focus(a).runner:
        return ""
    return f"""<section><h3>Tu semana corriendo, sin un plan</h3>
<p>La meta es lo que tú ya corres: el promedio de tus últimas 4 semanas o, si hubo flojas, el 80% de tus dos mejores de las últimas 6. La salida larga se lleva la mitad y nunca pasa del 10% sobre la más larga del
último mes (o medio kilómetro, si corres distancias cortas). Con {corredor.AWAY} semanas seguidas sin correr, la vuelta parte en el {fmt(ajustes.BACK[0][1] * 100, 0)}% de lo tuyo y desde ahí sube como mucho un
{fmt((carrera.WEEK_JUMP - 1) * 100, 0)}% por semana, igual que con un plan. Con {corredor.LOST} o más, partes de nuevo, con trote y caminata. Después de una carrera no hay meta hasta que te recuperes, y con un resfrío o
una molestia tampoco: ahí manda cómo te sientes. El {fmt(ajustes.BACK[0][1] * 100, 0)}% es una regla de Pulsar. El {fmt((carrera.WEEK_JUMP - 1) * 100, 0)}% sale de 873 personas que empezaban a correr: con subidas
mayores hubo más lesiones de las que vienen de sumar kilómetros (Nielsen y cols., 2014).</p></section>"""


def _explain_race(a: Analysis) -> str:
    """De dónde salen la meta razonable, las sesiones y los cambios del plan de carrera."""
    fit = carrera.fitness(a)
    if fit is None:
        return ""
    names = {"tramos": f"tus mejores tramos de las últimas {carrera.KEPT_DAYS // 7} semanas", "pulso": "el ritmo que llevarías a tu pulso de umbral, según tu eficiencia",
             "garmin": "la predicción de Garmin"}
    low, high = carrera.easy_hr(a)
    weeks = 12
    gains = [(1 - math.exp(-weeks / carrera.GAIN_WEEKS)) * g * 100 for g in (carrera.GAIN, carrera.BEST_GAIN)]
    return f"""<section><h3>Tu plan de carrera</h3>
<p><b>Tu forma de hoy.</b> Se resume en cuánto tardarías en 10 km: {fit.said}. Sale de {join_words([names[s] for s in fit.sources])}; se usa el valor del
medio y nunca uno más lento que lo que ya corriste. Un tramo de hace más de {carrera.KEPT_FROM} días se pone al día con tu pulso: si hoy vas igual de rápido con los mismos latidos, vale lo mismo. Pasadas {carrera.EFFORT_DAYS // 7} semanas
cuenta solo si tu pulso puede decirlo. Cuánto cambias se mide siempre igual en las dos fechas, para que entrenar suave no parezca perder forma. Para otras distancias se usa la fórmula de Riegel, <code>tiempo × (distancia ÷ 10)^{fmt(carrera.RIEGEL, 2)}</code>.
Calza bien hasta la media, pero en maratón le da al menos 10 minutos de menos a la mitad de los corredores (Vickers y Vertosick, 2016): por eso se suma un recargo, mayor mientras
menos kilómetros corres por semana. Ese recargo es un ajuste propio de Pulsar.</p>
<p><b>De dónde vienes.</b> Tu forma se calcula también para cada semana de los últimos meses (con {carrera.POINT_RUNS} salidas en 6 semanas, o una exigente). De ahí sale cuánto mejoras por semana en dos
meses: si vas más rápido que el {fmt(carrera.USUAL_RATE, 2)}% habitual, el tiempo razonable sube con un tope, que es mayor si estás recuperando una forma que ya tuviste este año. Si vienes bajando, pesa poco: puede ser
{'algo pasajero' if a.heat.runs else 'el calor'}. Como ninguna salida sale igual a la anterior, esa cifra también se mueve sola: solo se dice que mejoras o bajas si pasa del doble de lo que se movería sin cambiar nada{f" (en ti, {fmt(2 * fit.noise)}% por semana)" if fit.noise else ""}, y mientras más se mueve sola, menos pesa. También cuentan los kilómetros de tu mejor mes, tu ritmo real cuando corres suave y los días en que haces pierna. Cuánto pesa cada cosa es un ajuste propio de Pulsar.</p>
<p><b>Cómo te salió cada sesión.</b> En la grabación del reloj se buscan tus mejores tramos de la duración que pedía el plan, sin los cerros, y su ritmo se compara con el pedido. Cada uno cuenta como hecho solo si
se acerca más a ese ritmo que a tu trote de ese día (dentro del calentamiento se pide más); los que faltan, se dice que faltaron. «A ritmo» es dentro de lo pedido, con un 1% de margen por el GPS; «muy cerca», desde el
{fmt(ejecucion.REP_OK * 100, 0)}% de ese ritmo; menos que eso es «más lenta». La sesión queda hecha si al menos el {fmt(ejecucion.ENOUGH * 100, 0)}% de los tramos llegó. En las suaves se mira cuánto tiempo pasaste sobre tu pulso suave y si, con el mismo pulso, fuiste más rápido que tu nivel. En la cinta no se juzga: ahí el ritmo del reloj no es exacto.</p>
<p><b>Cuando una sesión no sale.</b> Pulsar dice qué pasó, por qué pudo ser y qué hacer. Los motivos salen de tus datos: cuánto dormiste contra lo que necesitabas, si venías de un resfrío (hasta {leccion.SICK_DAYS} días), tu
carga, tu VFC y tu pulso en reposo, cuántos días llevabas sin nada rápido y si el ritmo pedía más de lo que hoy se calcula para ti. Son posibles causas, no un diagnóstico. Los consejos son reglas simples de
entrenamiento, propias de Pulsar: no se repite ni se compensa la sesión y se sigue con el plan. Basta una sesión para proponer ritmos más lentos si, además de no llegar, pedía al menos un {fmt(ajustes.HARD_ASK * 100, 0)}% más de lo tuyo; se baja
el {fmt(ajustes.DAMP * 100, 0)}% de esa diferencia. Si te apuraste al principio, el ritmo estaba bien y no se toca. En un plan que trajiste de Garmin cambian solo las sesiones de ese tipo.</p>
<p><b>Lo razonable y lo ambicioso.</b> En 10 semanas, 30 aficionados que corrieron 5 o 6 días por semana mejoraron entre 3,5 y 5% en 10 km (Muñoz y cols., 2014). En 12 semanas mejoraron un 2,9% con un plan fijo y
un 6,2% con uno que se ajustaba a su recuperación (Nuuttila y cols., 2022). De ahí salen los dos límites: {fmt(gains[0])}% y {fmt(gains[1])}% en {weeks} semanas, con 4 días por semana.
Cambian con los días que corres, con las semanas que quedan y si vienes de correr poco. Más allá de lo ambicioso, la app te lo dice, pero la decisión es tuya.</p>
<p><b>Los kilómetros.</b> Parten de los que corres hoy y suben hasta un 10% por semana (15% si corres menos de 25 km), con una semana un {fmt((1 - carrera.CALM) * 100, 0)}% más corta cada cuatro. Es una regla prudente, no una ley: una revisión de 36 estudios
no encontró respaldo para ese 10% (Fredette y cols., 2022). Los saltos grandes son otra cosa. En 873 principiantes, subir más de un 30% de una semana a la otra fue de la mano con más lesiones de las que vienen por sumar distancia, como el dolor de rodilla, aunque pudo ser casualidad (Nielsen y cols., 2014).
En 261 que preparaban una media, subir de 20 a 60% se asoció a más lesiones a las tres semanas; más adelante la diferencia ya no fue clara (Damsted y cols., 2019). Por eso ninguna semana sube más de un {fmt((carrera.WEEK_JUMP - 1) * 100, 0)}% sobre la anterior, tampoco después de la corta. En 5.200 corredores el total de la semana no pesó; lo que sí pesó fue una sola salida que pasaba en más de un 10% a la más larga del mes: por eso ninguna se pasa de ahí, tampoco las que llevan ritmo (Frandsen y cols., 2025). Las largas van de a medio kilómetro, y eso es lo menos que suben. Al final, dos semanas de puesta a punto, o tres en maratón: baja el volumen y
se mantiene el ritmo (Bosquet y cols., 2007; Wang y cols., 2023; Smyth y Lawlor, 2021). En 997 corredores (Fokkema y cols., 2020), preparar una maratón sin pasar de 25 km de una vez fue de la mano con llegar unos 13 minutos después; de ahí sale la salida larga que conviene haber hecho. En media maratón, haber pasado de 21 km fue de la mano con llegar unos 4 minutos antes; los 15 que pido como mínimo son una regla mía.
En media, haber pasado de 21 km fue de la mano con llegar unos 4 minutos antes: el plan puede llegar a {carrera.long_cap(carrera.HALF, 9):.0f}, si te caben en 2 horas y media y en los kilómetros de tu semana. Los 15 km que conviene haber hecho antes de una media son una regla mía.</p>
<p><b>Las sesiones.</b> La mayoría son suaves, con tu pulso entre {low} y {high} (de 72 a 89% de tu pulso de umbral, una regla mía: si puedes conversar, vas bien), y una o dos por semana llevan ritmo. Lo que va a ritmo no pasa de cerca de un {fmt(carrera.FAST_SHARE * 100, 0)}% del tiempo de la semana, otra regla mía: los mejores fondistas corren suave el 80% de sus
kilómetros o más (Haugen y cols., 2022) y 92 planes de maratón, entre un 76 y un 82% (Knopp y cols., 2024). Por eso, si la larga ya termina a ritmo de carrera, esa semana lleva solo una rápida más. Entre repartir la intensidad en «pirámide» o en
«polos» no hubo diferencias, tampoco en los tiempos de carrera; a los aficionados la pirámide les subió algo más el VO2max, pero puede ser casualidad (Rosenblat y cols., 2025). En otra revisión, los polos se lo
subieron algo más a personas muy entrenadas, y los tiempos fueron iguales (Silva Oliveira y cols., 2024). Las rápidas quedan lejos de la larga y, si planificas tu semana de gimnasio, no
al día siguiente de hacer pierna.</p>
<p><b>Cuándo propone un cambio.</b> Hoy toca algo exigente y tu VFC de 7 días está bajo tu rango, o varias señales cambiaron a la vez: se corre suave y lo exigente pasa a otro día, si cabe.
Si solo es la VFC y sigue baja, no lo repite más de {ajustes.PATIENCE} veces en {ajustes.PATIENCE_DAYS} días: tu plan sigue, y el resumen te lo dice. Si un día te pide ir suave y le haces caso, esa sesión cuenta como cumplida; si descansas, no cuenta como saltada.
Guiarse así por la VFC rindió apenas mejor que un plan fijo, y puede ser casualidad (Manresa-Rocamora y cols., 2021): por eso es una propuesta y no una orden. Llevas
{ajustes.PAUSE_DAYS} días sin correr, o hiciste menos del {fmt(ajustes.FEW * 100, 0)}% de los kilómetros de dos semanas: se rehace desde lo que corres hoy; en maratón, una pausa de 7 a 13 días costó cerca de un 4%, y una de 3 a 4 semanas, cerca de un 8% en hombres y un 4% en mujeres (Feely y cols., 2023). Llevas
{ajustes.HEAVY_DAYS} días con sobrecarga y además hay otra señal (tu VFC, tu pulso en reposo, una sesión rápida que costó o más kilómetros que los pedidos): la semana baja un 25%. Si es solo la carga que trae tu plan, sigue: ya contaba con eso.
Tu próxima larga, a {ajustes.LONG_AHEAD} días o menos, quedó al menos {fmt(ajustes.LONG_LESS, 0)} km sobre ese 10% porque te saltaste otras: se acorta, y las que siguen crecen desde ahí. Si hace uno o dos días no hiciste una sesión clave (larga o con ritmo), pasa a un día suave de los
{ajustes.MOVE_DAYS} siguientes, siempre que no quede pegada a otra exigente ni en la última semana; si no cabe, se deja. Después de una pausa puedes elegir
también volver con dos semanas al {fmt(ajustes.BACK[0][1] * 100, 0)}% y al {fmt(ajustes.BACK[1][1] * 100, 0)}%, todo suave, y seguir el plan como estaba. Tú puedes mover una sesión hasta
{ajustes.MOVE_REACH} días antes o después, a un día sin otra salida; las exigentes no van en los últimos {carrera.CALM_DAYS} días antes de la carrera. Los ritmos suben apenas corres una carrera o un tramo un {fmt(ajustes.RECORD * 100, 0)}% mejor que lo previsto, o si dos sesiones rápidas seguidas te quedan cortas; bajan si en dos de
tres no llegas, y también se corrigen si en dos semanas tu forma se aleja de lo previsto más del doble de lo que se mueve sola, salvo que tu última rápida haya salido como pedía. Nunca quedan más de un {fmt(ajustes.MOST_BELOW * 100, 0)}% más lentos que tu forma de hoy: más lento que eso, ya no entrenan lo suyo. Si en dos semanas hiciste todo, corriste un {fmt((ajustes.PLENTY - 1) * 100, 0)}% más que lo pedido y tu cuerpo está bien, los kilómetros suaves suben un {fmt((ajustes.MORE - 1) * 100, 0)}%. En el estudio de Nuuttila,
solo 1 de cada 10 decisiones fue bajar la carga: por eso Pulsar propone poco y tú decides.</p>
<p><b>Tu carga, con un plan.</b> Venir cargado es parte de entrenar para una carrera: mientras hagas lo que trae tu plan, «Hoy» no te manda a descansar solo por eso, ni te dice que aproveches cuando toca una semana suave. Si tu forma física baja en tu semana suave, en la puesta a punto o
después de la carrera, es porque tocaba.</p>
<p><b>Después de la carrera.</b> Solo descanso o trotes suaves y cortos: {carrera.RECOVER_DAYS[0][1]} días tras 5 km, {carrera.RECOVER_DAYS[1][1]} tras 10, {carrera.RECOVER_DAYS[2][1]} tras una media y {carrera.RECOVER_DAYS[3][1]} tras una maratón. Es una costumbre de quienes entrenan corredores, no el resultado de un estudio.</p>
<p><b>Tus ritmos.</b> Se miran tus últimas {ajustes.PACE_SHOWN} sesiones rápidas medidas: si en promedio fuiste un 2% o más rápido que lo pedido, o la mayoría te quedó
corta, «vas por delante»; un 2% o más lento, o la mayoría te costó, «te están costando»; si unas van muy rápido y otras muy lento, «variable». Es solo para mirar: el cambio
lo propone Pulsar con las reglas de arriba, o lo haces tú, de a 20 segundos en tus 10 km de referencia (hasta {ajustes.NUDGE_MOST} de una vez). Cada cambio queda anotado y
se puede deshacer; solo cambian las sesiones rápidas que faltan.</p>
<p><b>No me siento bien.</b> Eliges de {ajustes.UNWELL_DAYS[0]} a {ajustes.UNWELL_DAYS[1]} días y cuánto bajar: sin sesiones rápidas, solo suave y más corto, solo trotes de hasta {fmt(ajustes.SHORT_KM, 0)} km o
no correr. La vuelta es de dos semanas (al 60% y al 80%), de una (al 80%) o ninguna, siempre suave; esos porcentajes son una regla mía. Mientras dura no se proponen otros cambios,
y esos días no cuentan como pausa. Con un resfrío de nariz o garganta, sin fiebre y con ánimo, se puede trotar suave: hacerlo no lo alargó ni lo empeoró (Weidner y cols., 1998). Si a los 15 minutos
te sientes peor, se para. Con fiebre o malestar en todo el cuerpo, no se corre (Dick y Diehl, 2014). Decidir solo por si es «del cuello para arriba» es una costumbre: una revisión de 54 estudios no le encontró respaldo. En uno de ellos, con 84 deportistas,
volvieron más tarde quienes tuvieron fiebre, dolor de cabeza o cansancio fuerte; es un dato temprano (Snyders y cols., 2022). Sin un plan, son trotes suaves de {resfrio.JOG[2]} minutos o menos mientras dure. Con una molestia, en 38 personas con dolor del tendón de Aquiles,
seguir corriendo con dolor de hasta 5 de 10, que se fuera a la mañana siguiente, no dio peores resultados que dejarlo seis semanas (Silbernagel y cols., 2007); todas hacían, además, ejercicios de
pantorrilla casi a diario.</p>
<p><b>Una molestia al correr.</b> Vuelves por pasos. Primero, trote y caminata: {", ".join(f"{s.run} y {s.walk}" for s in trote.STEPS.values())} minutos, durante el {", ".join(f"{s.share * 100:.0f}" for s in trote.STEPS.values())}%
de lo que duraba tu salida, sin correr dos días seguidos. Después, todo suave con el {fmt(trote.FLAT_SHARE * 100, 0)}% de los kilómetros y, al final, tu plan completo con lo rápido. Partir con trote y caminata, y
recuperar los minutos antes que la velocidad, es lo que recomiendan quienes tratan lesiones de la tibia (Warden y cols., 2021; George y cols., 2024), aunque casi todo viene de la experiencia clínica
y no de experimentos. Los minutos y los porcentajes son una regla de Pulsar. Subes con {molestia.GOOD} salidas seguidas de {molestia.EASY} o menos sin amanecer peor, te quedas con {molestia.EASY + 1} o {molestia.MOST}, y bajas con más o si amaneces peor.
En corredores con dolor alrededor de la rótula, aprender a ajustar la carga según lo que sienten funcionó igual que sumar ejercicios o cambiar la técnica (Esculier y cols., 2018).</p>
<p>En la canilla soy más estricto, porque puede ser el hueso y ahí no se corre con dolor (Warden y cols., 2021): si descansas, vuelves tras 5 días sin dolor. Subir con 1 o menos y bajar con 4 o más es una regla mía. Las subidas cargan más la
tibia y el tendón de Aquiles; las bajadas y la velocidad, la rodilla; y dar más pasos por minuto baja la carga en los tres (Van Hooren y cols., 2024) y, con un 10% más, también en la cadera (Heiderscheit y cols., 2011).
Esas salidas no cuentan para tu eficiencia ni para tus ritmos. No es un diagnóstico: no corras y consulta si {trote.SIGNS}.</p>
{futuro.explain()["carrera"]}
<p><b>Un plan que ya tenías en Garmin.</b> Pulsar lee los entrenamientos de correr de tu calendario, una vez al día, y tú eliges cuáles son de tu carrera. Se usan tal como están: sus pasos, ritmos y zonas.
Lo ya corrido se reconoce porque Garmin guarda qué entrenamiento seguiste; si no, por el día y los kilómetros. Se siguen con las mismas reglas de arriba, salvo después de una pausa: se vuelve con el
{fmt(ajustes.BACK[0][1] * 100, 0)}% y el {fmt(ajustes.BACK[1][1] * 100, 0)}% de los kilómetros en las dos primeras semanas y luego sigue el plan original. Los entrenamientos originales nunca se cambian ni se borran: si aceptas un cambio, se sacan de ese
día y entra una copia ajustada.</p></section>
"""


_CITE = re.compile(r"\s*\[\[([a-z0-9 ]+)\]\]")


def _topic(title: str, html: str) -> str:
    """Un tema de «Cómo se calcula»: se abre con un toque y al final lista sus estudios. En el texto, ``[[pelland26 baz22]]`` pasa a
    ser el número de cada uno, en el orden en que aparecen, y abre el estudio."""
    order: list[str] = []

    def number(match: re.Match[str]) -> str:
        links = []
        for key in match[1].split():
            text, url = GYM_REFS[key]
            if key not in order:
                order.append(key)
            name = text.split(").", 1)[0] + ")" if ")." in text else text.split(".", 1)[0]
            links.append(f"<a class='cite' href='{url}' target='_blank' rel='noopener noreferrer' aria-label='Estudio {order.index(key) + 1}: {_esc(name)}'>"
                         f"{order.index(key) + 1}</a>")
        return "".join(links)

    body = _CITE.sub(number, html)
    refs = "".join(_ref(*GYM_REFS[key]) for key in order)
    listed = f"<h4>Estudios</h4><ol class='refs'>{refs}</ol>" if refs else ""
    return f"<details class='topic'><summary>{title}</summary>{body}{listed}</details>"


def _explain_gym(a: Analysis) -> str:
    """El gimnasio, por temas: qué hace Pulsar y en qué estudios se apoya cada regla."""
    if not a.gym and not programa.saved(a):
        return ""
    typical = gym.typical_rpe(a.gym)
    load_ = _topic("Cuánto cuenta cada sesión", f"""
<p>En las pesas el pulso sube poco aunque llegues al fallo, así que la carga de cada sesión anotada en Hevy se calcula
con tu esfuerzo [[foster01 singh07]], serie por serie: cada serie efectiva (sin calentamiento ni cardio) usa su RPE. Una serie sin RPE
vale 10 si la marcaste «al fallo» o «drop set» y, si no, tu RPE habitual ({fmt(typical, 1)}). Ese esfuerzo se lleva a
la escala del pulso con la tabla de intensidades del ACSM, <code>x = (esfuerzo + 3) / 13</code>, y entra a la misma
fórmula del TRIMP por lo que dura la serie (40 s si no anotaste tiempo): <code>carga = minutos × x ×
{fmt(a.model.a, 2)}·e^({fmt(a.model.b, 2)}·x)</code>. El resto de la sesión, descansos y calentamiento, cuenta según tu
pulso: el de esa sesión si la grabó el reloj o, si no, el típico de tus sesiones de fuerza (con menos de
{gym.MIN_TYPICAL} sesiones con pulso, {gym.REST_RESERVE:.0%} de tu FC de reserva). El RPE dice qué tan cerca del fallo
quedó cada serie [[zourdos16]], no qué tan dura fue la hora entera: esa nota suele salir más baja que el promedio de las series [[singh07]]. Se usa la mayor entre esta carga y la de tu pulso.</p>
<p>Cada entrenamiento de Hevy se une a la sesión del reloj que comparte al menos la mitad de su horario y usa la
duración del reloj; si no hay ninguna, a la sesión de fuerza del reloj de ese mismo día (un día con Hevy es un día de
gimnasio) y, si tampoco hay, cuenta solo, con su propia duración (hasta 3 horas). Las sesiones de fuerza del reloj que
no anotaste usan tu carga típica por minuto en Hevy.</p>
<p><b>Series duras</b>: series efectivas con RPE 7 o más (hasta 3 repeticiones en reserva) o sin RPE anotado.
<b>1RM estimado</b> = peso × (1 + repeticiones / 30), con 1 a 12 repeticiones.</p>
<p><b>«{coach.LABELS['fuerza']}»</b>: la tendencia de tu 1RM estimado en cada ejercicio con peso (una recta robusta sobre sus
sesiones de 12 semanas) y, de todas, la del medio. Cada sesión se compara solo con otras del mismo gimnasio: si entrenas en
varios se juntan los cambios en %, nunca los kilos. <b>Solo digo que algo sube o baja si el cambio es de {fmt(progresion.STRENGTH_STEP)}% o más en 6 semanas y, además, más
grande que lo que tus sesiones varían de un día a otro.</b> Para decir que baja pido el doble de seguridad: es una regla mía. Un día nunca es igual a otro: hasta la prueba de fuerza
máxima, repetida en las mismas personas, cambia cerca de un 4% [[grgic20]]. Si paraste {progresion.BREAK_DAYS // 7} semanas o más, se mide desde que volviste.</p>""")
    who = _topic("Quién arma tus rutinas", f"""
<p>Lo decides tú en «¿Quién arma tus rutinas?», y puedes cambiarlo cuando quieras. <b>Si las armas tú</b>, Pulsar solo ajusta por dentro
la que elijas. <b>Si las sugiere Pulsar</b>, propone rutinas y ejercicios con las mismas reglas de peso, esfuerzo y descanso.</p>
<p><b>La semana.</b> Se reparte para que cada músculo trabaje dos días o más cuando tus días alcanzan: con las mismas series, dos días hicieron
crecer más que uno [[sch16f]], aunque al juntar más estudios la diferencia casi desaparece [[sch19 pelland26]]. Si los músculos grandes de la rutina que
sigue todavía se recuperan, pasa antes a otra del programa.</p>
<p><b>Los ejercicios.</b> Primero los que ya haces; los nuevos salen de la lista completa y calzan con tu equipo. Cada día tiene
compuestos y de una articulación: en principiantes, la extensión de pierna hizo crecer una parte del muslo que la prensa casi no cambió, y la prensa hizo
crecer los glúteos [[kinoshita26]]. Ese estudio los probó por separado: juntarlos en el día es una regla mía. En fuerza, en gente entrenada, los dos tipos subieron parecido la sentadilla, pero el press de banca subió más con los de varias articulaciones [[brigatto20]]. Para la espalda se combinan jalón y
remo, porque en el remo la parte media trabajó más, aunque se midió cuánto se activa y no cuánto crece [[lehman04]]. Puedes cambiar cualquiera por el que quieras, o desmarcarlo en la tabla de ejercicios:
en un gimnasio, porque no está, o en todos, porque no te gusta. Uno desmarcado no vuelve a aparecer hasta que lo marques. Los que se hacen con impulso, con saltos o haciendo equilibrio no los
propongo, porque ahí cuesta terminar cerca del fallo con buena técnica: es una regla mía. Están en la lista y, si eliges uno, va.</p>
<p><b>Las partes de cada músculo.</b> Si en la semana una parte se queda sin ejercicio, cambio uno que se repite por otro que la trabaje: por ejemplo, un curl martillo
para el braquial si ya hay varios curls normales. Los que elegiste tú no se tocan. En cuádriceps, bíceps y tríceps, el músculo no crece parejo [[zabaleta20]]: al variar los ejercicios crecieron las 12 zonas
medidas y, con los mismos siempre, 10, aunque la diferencia entre los dos grupos no fue clara [[costa21]]. El curl inclinado hizo crecer más la parte alta del brazo y el predicador, la baja [[curls25]]. Es una guía: ningún
ejercicio aísla una cabeza, y que el martillo haga crecer más el braquial se supone por anatomía, no encontré un estudio que lo mida.</p>
<p><b>Varios gimnasios.</b> Las rutinas son las mismas en todos. Un ejercicio cambia solo si en alguno no se puede hacer, y entonces se busca otro que sirva
en todos; si prefieres que cada gimnasio tenga los suyos, se elige en las preguntas. Los kilos de uno nunca se usan en otro, salvo en los ejercicios que
marcaste como iguales. El orden de la semana es uno solo, y lo manejas tú: puedes omitir, elegir otro entrenamiento o reordenarlos.</p>
<p><b>Las series.</b> De {programa.MIN_SETS} a {programa.MAX_SETS} por ejercicio. En hombres sin experiencia, 3 en piernas dieron más fuerza y más músculo que 1; en el
torso dio lo mismo [[ronnestad07]]. Con una por ejercicio, dos veces por semana, la gente entrenada también creció algo [[hermann25]]: el mínimo de 2 es una regla mía. Se reparten para acercar cada músculo a su meta sin pasarse de tu tiempo. La meta es {fmt(programa.base_sets('pecho', 'principiante'), 0)}
por semana si recién empiezas, {gym.TARGET_SETS} con 1 a 3 años (12 en pantorrillas y tríceps) y {fmt(programa.base_sets('pecho', 'avanzado'), 0)} con más:
lo que más rinde son las primeras 5 a 10 [[pelland26]] y, en gente entrenada, una revisión de 7 estudios donde casi todo se hacía al fallo recomienda de 12 a 20 [[baz22]].
Mantener de 12 a 14 en promedio, cerca del fallo, también hizo crecer [[barsuhn25]].</p>
<p><b>Las repeticiones.</b> Para fuerza, 4–6 en los compuestos y 10–12 en los demás; para músculo o perder grasa, 8–12 y 12–15. Si buscas músculo y
ya tienes tu propio rango entre {programa.OWN_RANGE[0]} y {programa.OWN_RANGE[1]}, se respeta: se crece parecido con pesos altos o livianos si las series llegan al fallo o muy cerca [[lopez21 sch21]]. Esos dos límites son una regla mía. El
tuyo es el que hacías por tu cuenta antes de que Pulsar armara tus rutinas: lo que haces porque él te lo pide no cuenta, así que tu meta no se mueve sola. Solo cambia si en {progresion.STALL} sesiones seguidas te
alejas de ella.</p>
<p><b>Correr mejor.</b> Piernas con pesos altos: 4–6 repeticiones en los compuestos y 8–12 en los demás. En corredores, la fuerza con más del 80% de lo
máximo que levantas mejoró un poco cuánta energía gastan a la misma velocidad, quizá más en los más rápidos [[llanos24]]. Las pantorrillas llevan un
{fmt((programa.RUNNER['pantorrillas'] - 1) * 100, 0)}% más de series y el torso un {fmt((1 - programa.RUNNER['pecho']) * 100, 0)}% menos, para mantenerlo sin cansarte para correr: esos
porcentajes son una regla mía. Entrenar fuerza también redujo las lesiones en 6 ensayos, y más mientras más se entrenó; casi todos eran futbolistas y ninguno, corredor [[lauersen18]]. Si tienes un
plan de carrera, sus sesiones rápidas no caen el día después de pierna.</p>
<p><b>Cuándo cambian.</b> Cada 6 semanas, nunca o cada semana, como prefieras. En los pocos estudios que lo probaron, cambiar muy seguido no ayudó y podría frenar, quizá porque cuesta ver si progresas [[kassiano22]]. Por eso, si eliges cada semana,
Pulsar rota entre pocos ejercicios y los grandes duran 3 semanas.</p>
<p><b>El calentamiento</b> son dos series, de 40 y 60% del peso de trabajo, en el primer ejercicio con peso de cada músculo. No se cuentan en la duración de la sesión. Es una costumbre práctica: no
conozco un estudio que fije esos números. La meta de cada nivel también es una regla mía, dentro de lo que muestran esos estudios.</p>
<p><b>Unilaterales y saltos.</b> En los ejercicios que marcas como unilaterales, y en las mancuernas si lo dices, el peso es la suma de los dos lados y las
repeticiones son las de uno. Lo que anotaste antes de otra forma se convierte solo para los cálculos: si una sesión tiene cerca de la mitad del peso y del doble de las
repeticiones que la siguiente, se toma como repeticiones de los dos lados. Si algo quedó mal contado, se corrige en ese mismo ejercicio, en «Unilateral y salto de peso». Los pesos que te tocan salen del salto que dijiste para ese gimnasio, o de tu lista de pesos.
Ese salto es un punto de partida: un peso que ya hiciste ahí manda sobre la cuenta, si te saltaste el sugerido se toma el que pusiste, y si dos de tus últimas subidas fueron
parecidas entre sí y distintas del salto, cambia el salto. En las máquinas con discos en libras (saltos de 4 y 5, o de 6 y 7 kilos) se calculan los pesos que faltan. Los pesos intermedios, los que se ponen aparte de los
discos, se suman a cualquier disco. En cada gimnasio, las mancuernas comparten una sola lista de pesos y la torre de poleas otra; un ejercicio con pesos propios manda sobre
esa. Las máquinas con cable, como el jalón al pecho o el remo sentado, van aparte. Si en un ejercicio ya levantas más que lo último de la lista de todas, esa lista no se usa ahí.</p>
<p><b>La semana de descarga.</b> Es la mitad de las series, cerca de un 10% menos de peso y lejos del fallo. Un grupo de entrenadores y científicos la recomienda
para soltar cansancio [[bell23]], pero no hace crecer más: con una semana entera sin entrenar, el músculo quedó igual y la fuerza subió algo menos [[coleman24]], y
en principiantes, entrenar la mitad de los días y con menos series dos semanas de ocho no mostró diferencia [[pancar26]]. Por eso parte apagada: la pides tú, la programas cada cierto tiempo o te la sugiero si bajan varios
músculos a la vez. Lo que levantas esa semana no cuenta para tu progreso.</p>""")
    which = _topic("Qué músculos te conviene entrenar", f"""
<p>De cada músculo se suman sus series duras de esta semana, de lunes a domingo, y su promedio de 4 semanas. La prioridad es lo que le
falta para su meta, la misma que usan tu plan y tu progreso, en las dos cuentas:
así pesa más el que siempre queda corto. Un músculo espera 2 días desde la
última vez que hiciste {musculos.DIRECT} series directas o más ({fmt(musculos.PARTIAL, 0)} contando las ½), o 3 días si al
menos la mitad terminó al fallo (RPE 9,5 o más). Un día después de 6 series de press de banca cerca del fallo todavía se levanta algo más lento y a los
dos ya no se nota, tampoco llegando al fallo [[refalo23]]. En otro, con 10 hombres muy entrenados, llegar al fallo en todas las series sí demoró la recuperación entre 1 y 2 días más [[moran17]]: por las dudas, ahí dejo 3. El músculo sigue construyéndose
más de un día y, en un estudio, hasta 48 horas [[davies24]]. Son estudios con pocas personas: entrenar antes no es peligroso, solo suele rendir menos.
Trapecios, antebrazos, abductores y aductores no salen ahí: son músculos chicos o que casi siempre trabajan de paso con otros. Si hoy ya entrenaste, el consejo es para mañana. Al elegir
una rutina, te dice qué músculos de esa rutina lo necesitan y cuáles todavía se recuperan.</p>
<p><b>Tu semana de gimnasio.</b> La rutina de cada día la eliges tú. Una rutina del plan cuenta como hecha si la hiciste
cualquier día de la semana (lunes a domingo). Las series por músculo suman las que ya hiciste y, por cada rutina que
queda de hoy en adelante, las series duras de la última vez que la hiciste.</p>""")
    weight = _topic("Cuándo subir de peso", f"""
<p>Cada una de tus rutinas (el nombre del entrenamiento en Hevy) se sigue por separado, porque en otro gimnasio las máquinas pesan
distinto. Las que arma Pulsar llevan una sola cuenta por ejercicio en cada gimnasio: si no, el mismo subiría en una rutina y bajaría en la otra. Y si en «¿Es el mismo en tus gimnasios?» dices que un ejercicio es igual, sus sesiones en esos
gimnasios (que salen del final del nombre de la rutina) cuentan como un solo historial, en cualquier rutina. De cada ejercicio se usa todo lo que has hecho ahí: tu <b>rango de repeticiones</b> (las que
hacías justo antes de cada subida de peso marcan el tope y las de justo después, la base, sin contar la que recién hiciste ni las que tuviste que deshacer; si todavía no subes, las que
sueles hacer ± 2). Mientras sigues con el mismo peso ese rango no se mueve, y bajar de peso tampoco lo baja: solo cambia si haces {progresion.STALL} sesiones seguidas lejos de él. También se usan tus <b>saltos de peso</b> en esa máquina o barra y tu <b>1RM estimado</b> de cada sesión con el RPE
que anotas: <code>peso × (1 + (repeticiones + en reserva) / 30)</code>, con <code>en reserva = 10 − RPE</code> [[helms16]]. Mientras más repeticiones, menos exacta es esa cuenta: con 5 el error fue cerca de la mitad que con 10 o más [[reynolds06]].
Por eso sirve para comparar tus series parecidas entre sí, no para saber cuánto levantarías una sola vez.</p>
<p>La regla es la doble progresión, la misma de Hevy. Si llegaste al tope de tu rango en todas las series (o te
sobraron 4 repeticiones o más), toca subir: el peso nuevo es el que te dejaría hacer la base de tu rango + 1 con 2 en
reserva, redondeado a tus saltos, entre un salto y un 10% más. Con el peso nuevo harás menos repeticiones, y te digo cuántas: si haces esas, o una menos, vas bien. Ese 10% viene de la guía de 2009 del Colegio Americano de Medicina del Deporte, que pedía subir de 2 a 10%, y menos en los músculos chicos
[[acsm09]]; la de 2026, que la actualiza, no da un porcentaje [[acsm26]]. La de 2009 espera a pasarse 1 o 2 repeticiones en dos sesiones seguidas; yo pido una sola sesión, pero con el tope en todas las series: es una regla mía. Dentro del rango: mismo peso y la
meta es el tope de tu rango en todas las series. Si la última vez quedaste lejos en alguna, esa serie va como rango
(«9–12»): al menos una repetición más que esa vez, o las mismas si es un ejercicio grande y habías llegado al fallo. A Hevy se mandan esas mismas metas, y
tu calentamiento cambia en la misma proporción que el peso. Progresar así importa: en 55
mujeres jóvenes que recién empezaban, el tríceps del brazo que subía el peso al llegar al tope creció casi el doble que el del brazo que repitió siempre lo mismo [[kassiano26]]. Dos sesiones
seguidas bajo el rango (o 3 repeticiones menos de una vez): baja. Después de bajar, la cuenta parte de nuevo: lo de antes ya tuvo su respuesta, y cumplir con el peso nuevo nunca es venir bajando. Un peso que hace poco no te
resultó se vuelve a intentar cuando hagas 2 repeticiones más que el tope, o cuando de verdad te sobren. Si el salto es
mayor a un 12% (mancuernas livianas) y al darlo quedarías bajo tu rango, tu meta es más larga desde el primer día: {progresion.EXTRA_REPS} repeticiones más que el tope o, si el salto es enorme, las que falten para hacer unas 7 con el peso nuevo. En 8 semanas, progresar en repeticiones hizo crecer
parecido que progresar en peso [[plotkin22]]. El 12%, las 2 y las 4 son reglas mías. Por lo mismo, los ejercicios sin peso siguen la misma regla: la meta se queda quieta hasta que llegas al tope en todas las series, y ahí sube 2. Los que van por tiempo
suben 5 segundos por serie, hasta 1:30; desde ahí conviene una variante más difícil.</p>
<p>Además: si llevas 3 semanas o más sin hacer el ejercicio en ninguna rutina, se retoma un 5 a 15% más liviano. Al juntar 103 estudios de gente que dejó de entrenar, la fuerza empezó a bajar
de forma clara entre la tercera y la cuarta semana, y más mientras más larga fue la pausa; las repeticiones cayeron algo más que el peso máximo [[bosquet13]]. Los porcentajes son una regla mía. Pero cambiar de ejercicio no es
parar: si mientras tanto hiciste {progresion.KEPT_SETS} series por semana o más de ese músculo (en hombros, espalda e isquios, de esa misma parte), sigues con tu peso y el primer día basta con igualar lo de la última vez. Con esa cantidad, toda
el mismo día, la fuerza se mantuvo 32 semanas en gente que llevaba 4 meses entrenando [[bickel11]]. Después de una molestia se parte más liviano igual. Si desde la última vez ahí mejoraste con claridad el mismo ejercicio en otro gimnasio, el
peso sube con ese cambio; si empeoraste un 5% o más, hoy no se sube. Si llevas 3 sesiones sin mejorar, se propone una salida. Una repetición más con el mismo peso, en cualquier serie, ya es mejorar. La salida es una serie más
si ese músculo no llega a su meta semanal, acercarte más al fallo, quitar una serie si vienes cargado o
cambiar de rango. Si bajó más de un 5%, de forma clara y no solo porque quedó atrás un día muy bueno, una sesión más liviana, nunca dos seguidas. Si la cumples, la próxima vuelves al peso de
antes: directo si te sobraron 2 repeticiones o más, a mitad de camino si te costó. Una sesión con al menos un {fmt((1 - progresion.LIGHTER) * 100, 0)}% menos de peso y lejos del fallo no cuenta para medir tu fuerza,
y tampoco se comparan series que difieren en más de {progresion.LIKE_REPS} repeticiones: con las muy largas la estimación se pasa de optimista. Son reglas mías. Y si tu reloj dice que amaneciste mal (VFC
baja, pulso en reposo alto, poco sueño o mucha carga acumulada), hoy no se sube.</p>""")
    volume = _topic("Cuántas series por músculo", f"""
<p>Una <b>serie dura</b> es la que termina a 3 repeticiones del fallo o menos [[baz21]]. Suma 1 al músculo principal y ½ a los
secundarios: de las tres cuentas que se probaron, es la que mejor explica cuánto se crece [[pelland26]]. En el brazo calza: en 10 hombres sin experiencia, el curl hizo crecer la parte de adelante cerca del doble que el remo [[mannarino21]].</p>
<p><b>La meta semanal.</b> Con unas 10 series por músculo a la semana, o más, se tiende a crecer más que con menos [[sch17 bernardez22 acsm26]]. En gente entrenada, una revisión recomienda
de 12 a 20 [[baz22]], pero cada serie extra suma menos: de 5 a 10 son las que más
rinden, de 11 a 18 rinden algo menos y desde 19 bastante menos [[pelland26]]. Para casi todos los músculos no hay estudios que comparen cuántas
les convienen por separado, así que uso la misma meta. Las excepciones: en pantorrillas, 12 hicieron crecer más que 6 casi en todo el músculo, en mujeres principiantes
[[kassiano24]]; en tríceps, más de 20 contando enteros los presses fueron mejores que 12 a 20, en pocos estudios [[baz22]], y como aquí cada
press suma ½, dejo 12.</p>
<p><b>La parte de cada sesión.</b> Es la meta dividida por las veces que entrenas ese músculo en la semana, con un tope de {dosis.GOOD:.0f}. Con
descansos largos, pasadas 6 a 8 series por músculo en un día cada una suma menos [[krieger]], y desde unas {gym.SESSION_MAX:.0f} ya no es
probable que otra se note [[remmert26]]. Si a una rutina le falta para su parte, se le suman hasta {dosis.PER_MUSCLE} series por músculo y {dosis.PER_SESSION} en toda la
sesión, en ejercicios que no pasen de {dosis.EACH}: con 2 a 4 por ejercicio ya se consigue casi todo [[bernardez22 krieger]]. Primero en el que no viene subiendo y después en el que
menos lleva. Si la última vez ya subiste, se espera a que esa cantidad se vuelva la habitual. Y si un músculo pasa de {gym.SESSION_MAX:.0f} en el día y su semana
ya está completa, se quita una.</p>
<p><b>Cuando un ejercicio se mantiene.</b> Si lleva {progresion.STALL} sesiones sin mejorar y a su músculo no le faltan series, se prueba con una más. Es una prueba, no una promesa: en
hombres entrenados, hacer un 30 o un 60% más de series no mostró en 8 semanas más músculo que mantener las de siempre, aunque terminaron 29 y una diferencia chica no se vería
[[barsuhn25]]. En otro estudio, sumar 4 o 6 series cada dos semanas dio más fuerza en sentadilla, sin una diferencia clara en músculo [[enes24]]. Lo que sí ayudó, en el muslo de 16 personas, fue partir de lo que cada una ya hacía, con un
20% más, en vez de darles a todas 22 [[scarpelli22]]. Si amaneciste mal, no se suma nada. Mantenerse no es fallar: 1.896 personas que compiten
levantando pesos mejoraron entre 9 y 14% desde su primera competencia hasta la mejor, compitiendo 1,7 años en promedio [[latella22]]. A ese ritmo, en 6 semanas casi no se nota.</p>
<p><b>Según tu fuerza.</b> Cada {avance.REVIEW_WEEKS} semanas reviso cómo cambió la fuerza de cada músculo (la mediana de sus ejercicios). Entre una revisión y otra la meta no se mueve, para que no persigas un número que cambia. Si sigue igual o baja y todavía no
hace las series de su meta, la meta no cambia: primero hay que llegar a ella. Si ya las hacía y sigue igual, se prueba con {fmt(avance.STEP, 0)} más. Si va subiendo y otro se quedó atrás, le cede {fmt(avance.STEP, 0)}. Si baja con
hartas series, o bajan varios a la vez, no sumo: suele ser cansancio, y eso no espera a la revisión. Nunca paso de {dosis.WEEK_MAX:.0f} por semana: ese tope es mío, porque los estudios no muestran un punto exacto desde el que otra serie deje de servir.</p>
<p><b>Lo que eliges tú.</b> Un músculo marcado «Más» lleva un {(avance.FOCUS_MORE - 1):.0%} más de series y va primero. Uno marcado «No» queda sin meta: no le busco
series, no te lo recomiendo y su tiempo pasa a los demás. Igual trabaja de paso en los ejercicios grandes. Ese {(avance.FOCUS_MORE - 1):.0%} es una regla mía: en 8 semanas, un 30% más de series no mostró más
músculo [[barsuhn25]].</p>""")
    effort = _topic("Cuántas repeticiones y qué tan cerca del fallo", f"""
<p>Las series terminan a 1–2 repeticiones del fallo (RPE 8–9): acercarse al fallo hace crecer más [[robinson24]], pero, medido en el muslo, llegar a él rindió parecido a
quedarse a 1–2 [[refalo24]] y cansa por más tiempo [[moran17]]. Para la fuerza eso importa mucho menos: pesa más cuánto levantas [[robinson24 acsm26]]. Al calcular cuántas te quedaban, lo común es creer que queda una menos de las que de verdad hay, y se acierta más cerca del fallo y con menos de 12 repeticiones [[halperin22]]. Por eso el
fallo queda solo para la última serie de los ejercicios de una articulación [[helms15]]. En los grandes, si la última vez llegaste al
fallo en una serie, hoy basta con repetir esas repeticiones sin llegar.</p>
<p><b>¿Qué tan cerca llegas?</b> En Progreso, «Series y esfuerzo» cuenta con cuántas guardadas terminaron tus series de las últimas 4 semanas, según el RPE que anotas: al fallo es 9,5 o más.
En verde va lo que te pido, también lo fácil a propósito: una descarga, una mañana mala, volver de una pausa, cuidar una zona o tu foco de fuerza. Solo te digo algo si al menos {fallo.SOME:.0%} llegó al fallo sin que
te lo pida, o si en {fallo.SPARE:.0%} te sobraban 3 o más. Esos límites son míos.</p>
<p><b>La historia y los récords.</b> En Progreso, al tocar un ejercicio ves tu mejor serie de cada sesión, o serie por serie, en cada gimnasio. «Tus récords» junta los de cada mes: una serie
que supera todo lo que habías hecho antes de ese mes en ese gimnasio, si ya lo habías entrenado ahí {semana.MIN_SESSIONS} veces o más. Con más de {gym.E1RM_MAX_REPS} repeticiones la cuenta del máximo deja de ser confiable: esas
series valen como {gym.E1RM_MAX_REPS}.</p>
<p>Para crecer sirve casi cualquier peso, desde cerca del 30% de lo máximo que levantas, si llevas las series al fallo o muy cerca [[lopez21 sch21]]. Los pesos medianos son los más prácticos: los muy
livianos toman más tiempo y molestan más, y con los muy pesados hacen falta más series [[sch21]]. Para la fuerza máxima sirve más el peso alto [[swinton24]], el que permite 8 repeticiones o
menos [[lopez21]]. Por eso se respeta tu rango, salvo en los ejercicios de una articulación
con menos de {progresion.GROWTH_REPS}: ahí contar series ya no dice tan bien cuánto se crece [[baz21]], y prefiero más repeticiones. Esa excepción es una regla mía.</p>
<p>Si haces drop sets o superseries, se respetan: ahorran tiempo. Los drop sets hicieron crecer parecido en la mitad o un tercio del tiempo, en pocos estudios [[sodal23]]. Las superseries
toman cerca de un 37% menos de tiempo, sin diferencias en músculo ni fuerza, pero cansan más, y si los dos ejercicios son del mismo músculo alcanzas a mover menos peso en total [[zhang25]]. Cuántas hacer todavía no tiene una
pauta clara [[krz19]].</p>""")
    rest = _topic("Cuánto descansar", """
<p><b>Para crecer</b>, descansar más de 1 minuto ayuda un poco, y pasado 1½ ya no se nota diferencia [[singer24]]. <b>Para la fuerza</b>, a la gente entrenada le convienen más de 2
[[grgic18]], aunque la guía de 2026 no vio que cambie mucho el resultado [[acsm26]]. En hombres entrenados, 3 minutos dieron más fuerza que 1, y más músculo en la parte de adelante del muslo [[sch16d]]. Con pesos altos, descansar más deja hacer más repeticiones en total [[salles09 rahimi05]]. Por eso van 3 en los
ejercicios de varias articulaciones, 4 si son de 6 repeticiones o menos y 2 en los demás: esos minutos exactos son una regla mía. Si tienes poco tiempo, «Más corto» deja 2 y 1½: para crecer sirve igual. Ese descanso también va a Hevy; si tú
habías puesto uno más largo, se queda el tuyo, y si lo cambias en la carpeta «Pulsar», también.</p>""")
    order = _topic("En qué orden", f"""
<p>En tus rutinas, el orden es el tuyo. Lo que va primero sale con más repeticiones, sea un músculo grande o chico [[simao12]], y suele ganar más fuerza [[nunes21 simao12 acsm26]], aunque en otro estudio de 12 semanas la diferencia no fue clara [[simao10]]. Para
crecer no se le ha visto importancia [[nunes21]]. Solo se adelanta un músculo que hace menos del {dosis.LATE:.0%} de su meta si iba después de otro
que ya la cumple. El abdomen no, porque cansarlo primero quita apoyo en los ejercicios grandes.</p>
<p><b>En las que sugiere Pulsar</b>, primero van los músculos que quieres potenciar y después los compuestos. Al principio estás fresco: el mismo ejercicio sale con
menos repeticiones si lo dejas para el final, y la diferencia crece en la última serie [[simao05]]. Lo que no está demostrado es que el orden, por sí solo, haga crecer más: en los 7 estudios que lo midieron, el
músculo creció parecido en cualquier orden [[nunes21]]. Sirve porque así lo que más te importa recibe tus mejores series. Puedes mover los ejercicios como quieras.</p>
<p><b>Si está ocupada.</b> Lo más fácil es hacer el ejercicio que sigue y volver: para crecer, el orden casi no importa [[nunes21]]. O lo cambias por el que te muestro: trabaja
la misma parte del músculo con otro equipo, y va con el peso que te toca en ese gimnasio. Paso antes los que ya haces ahí; si es nuevo, no invento un peso. En «Cómo te fue» sale «En vez de»: no cuenta como saltarte
nada. Si cuidas una zona o es tu foco de fuerza no propongo otro, porque ahí importa que sea ese ejercicio. Cómo elijo el reemplazo es una regla mía.</p>""")
    learn = _topic("Lo que te hace rendir, el piloto y las pruebas", f"""
<p><b>Lo que te hace rendir.</b> Cada ejercicio se compara consigo mismo: tu 1RM estimado de ese día contra tu propia tendencia de las {rendir.NEAR // 7} semanas de alrededor, en el
mismo gimnasio. Después separo los días por hora, sueño, descanso y carga. Solo muestro una diferencia si su intervalo del 95% deja fuera el cero (99% en lo que miro de paso).
Lo de partir al fallo compara las dos series siguientes con el mismo ejercicio, gimnasio y peso. Usa lo hecho hasta el domingo pasado y dice qué cosas van juntas en tus datos,
no cuál causa cuál.</p>
<p><b>Lo de la noche.</b> Si rindes menos desde las {rendir.NIGHT} h, esa diferencia se suma a tus sesiones de noche al ver tu tendencia y cómo te fue. Los pesos que te tocan no cambian.</p>
<p><b>Piloto automático.</b> En cada actualización mira qué rutina sigue. Si algo cambió, la deja en Hevy: en la carpeta «Pulsar», con todas, y en «Hoy», donde está solo la que sigue. Las tuyas no se tocan. Propone cambiar un ejercicio
cuando su fuerza de las últimas {piloto.RECENT // 7} semanas no supera en {fmt(piloto.GREW, 0)}% la de hace {piloto.OLD[0] // 7} a {piloto.OLD[1] // 7} semanas, por otro de la misma parte del músculo. Pide al menos {piloto.ENOUGH} sesiones de cada lado, y solo dice que bajó si es más que lo que varía un día. Si lo dejas, no
vuelvo a preguntar en {piloto.LEAVE // 7} semanas.</p>
<p><b>Pruebas de {prueba.WEEKS} semanas.</b> Se alterna una semana de cada forma, decidido desde antes: así un día malo no confunde. Solo cuentan las series y las noches en que hiciste lo que tocaba,
y si la diferencia puede ser casualidad, digo que dio lo mismo.</p>""")
    choice = _topic("Qué ejercicios elegir y cada cuánto cambiarlos", f"""
<p><b>Los que te sugiero sumar a tus rutinas</b> son opcionales. Aparecen si un músculo que calza con esa rutina hace menos del {sugerencias.SHARE:.0%} de su meta
y ya descansó. Son ejercicios que ya haces en ese gimnasio, porque ahí se sabe que la máquina está y cuánto peso te toca. Darle un segundo día a
un músculo mejora sobre todo la fuerza [[pelland26]]; para crecer, con las mismas series, la diferencia entre uno y más días es chica o no aparece
[[sch16f sch19]]. Van primero los de una articulación: las extensiones de pierna hacen crecer una parte del cuádriceps
que la prensa casi no toca [[kinoshita26]] y que con pura sentadilla tampoco creció de forma clara [[fonseca14]], y el curl trabaja más la parte baja de los
isquiotibiales que el peso muerto con piernas casi rectas [[sch15]].</p>
<p><b>Pecho.</b> No pido un press en especial: en principiantes, el inclinado hizo crecer más la
parte alta y en el resto dio lo mismo, y combinarlo con el plano no fue mejor que el plano solo [[chaves20]]. Si usas el inclinado, cerca de 30° es donde más trabajó la parte alta, aunque
la diferencia con el plano fue chica; sobre 45° pasa a los hombros [[ridao20]].</p>
<p><b>Cambiar o mantener.</b> En 8 estudios, variar a veces ayudó y a veces frenó [[kassiano22]]. Ayudó juntar pocos ejercicios que trabajan partes distintas de un músculo
[[costa21 fonseca14]]. Frenó elegirlos al azar en cada sesión [[kassiano22]], y repartir las series entre dos presses hizo crecer menos la parte alta del pecho que dárselas todas al inclinado [[chaves20]]. En fuerza, lo más común fue que diera lo mismo [[kassiano22 costa22]]:
ahí lo que importa es no soltar el ejercicio que quieres subir. Todos eran hombres jóvenes y pocos por estudio. Pulsar nunca cambia los de tus rutinas.</p>
<p><b>Cuánto cansa cada uno.</b> Cada ejercicio dice si cansa poco, medio o mucho. Mucho: los que mueven más peso con barra libre y cargan la espalda o todo el cuerpo, como
peso muerto, sentadilla y remo inclinado. Poco: los de una articulación y los de torso en máquina o polea. Es una guía por tipo de ejercicio, no una medida de tu sistema
nervioso: no encontré un estudio que ordene los ejercicios así. Y que canse poco el cuerpo no dice cuánto demora el músculo: en 16 hombres muy entrenados, el bíceps perdió más fuerza y quedó adolorido por más tiempo con un
curl que con un remo [[soares15]].</p>
<p>Entre máquinas y peso libre no se ha visto diferencia en el músculo que se gana, aunque son pocos estudios [[haugen23]]. Los glúteos crecieron parecido con hip thrust y con sentadilla, que además hizo crecer más los muslos
[[plotkin23]]. Por eso, si tu meta es músculo, entre dos que sirven prefiero el que cansa menos, y en una sesión no junto dos de los que más cansan (para fuerza, hasta
dos). De los nuevos van antes los que ganaron en una comparación directa, casi siempre con gente sin experiencia: curl femoral sentado antes que acostado [[maeo21]], tríceps sobre la cabeza antes que con los
brazos abajo [[maeo23]] y pantorrillas de pie antes que sentado: el gemelo creció más y el sóleo, igual [[kinoshita23]]. No es una regla para todo: al juntar 12 estudios, entrenar con
el músculo más estirado o más corto dio casi lo mismo [[varovic25]].</p>""")
    focus = _topic("El foco de fuerza", f"""
<p>Eliges un ejercicio grande, de 1 a 3 días por semana y {", ".join(str(w) for w in fuerza.WEEKS[:-1])} o {fuerza.WEEKS[-1]} semanas. Pulsar lo pone primero esos días y saca, mientras dura, un ejercicio parecido para que no sumes series de más.
Lo demás de tu rutina sigue igual. Solo se puede con los que mueven varias articulaciones: en los de una sola, entrenar más días no dio más fuerza de forma clara [[grgic18f]].</p>
<p><b>El día pesado.</b> Una serie de 5, 4 o 3 repeticiones a la que le sobran 2 y dos más con {fuerza.BACK:.0%} de ese peso. Sale de un estudio con gente que compite levantando pesos: una serie muy pesada más dos livianas
subió mucho más que la pesada sola en 6 semanas, aunque eran 4 a 8 personas por grupo [[androulakis21]]. Con el mismo volumen, los pesos altos subieron algo más el press de banca que los medianos, en 17 personas [[sch14]], y desde 5 series por semana ya no es seguro que más series
sumen fuerza [[pelland26]].</p>
<p><b>Sin llegar al fallo.</b> Para la fuerza, llegar al fallo no dio más que quedarse antes [[grgic22]], ni importó qué tan cerca se quedara cada uno [[robinson24]]. Además, con todo al fallo y muy pesado, 2 de 10 personas dejaron un
estudio por una lesión en una articulación, y ninguna del grupo con pesos medianos. Son pocas personas, pero sus autores aconsejan hacer menos series cuando el peso es muy alto [[sch14]].</p>
<p><b>Cuántos días.</b> Pasar de uno a dos días por semana sube más la fuerza; después cada día suma menos [[pelland26]]. Con las mismas series, dos y cuatro días dieron lo mismo [[johnsen21]]. Por eso parte en 2: uno pesado y otro liviano, de {fuerza.SETS} × {fuerza.MEDIUM_REPS}.</p>
<p><b>Cuánto peso.</b> No es un porcentaje fijo: sale de cómo te fue la última vez. Elegir el peso por esfuerzo rindió al menos igual que seguir porcentajes [[helms18]]. De ahí viene la cuenta: cada repetición que faltó, o cada punto de RPE de más,
baja el peso un {fuerza.PER_POINT:.0%}. Si te sobraron 2, sube un salto; si el salto es grande, espera a que te sobren 3 o más. Por eso ayuda que anotes el RPE de la serie pesada. Los kilos de cada gimnasio van aparte.</p>
<p><b>Sube rápido.</b> En press de banca, subir la barra lo más rápido posible casi duplicó la ganancia frente a subirla a la mitad de velocidad [[badillo14]]. Vale solo para la subida: la bajada, con control.</p>
<p><b>El descanso</b> parte en 4 minutos, una regla mía: quienes ya entrenan ganan más fuerza con más de 2 [[grgic18]]. Si en tus respuestas pediste descansos cortos son 3, y si los pediste largos, 5.</p>
<p><b>La semana suave</b> lleva 2 series livianas, pero no se para: una semana entera sin entrenar a mitad de camino no ayudó a la fuerza [[coleman24]].</p>
<p><b>La prueba.</b> Es una serie de 3 repeticiones a la que le sobra 1, no tu máximo. Para llegar con fuerzas, la semana anterior tiene una serie menos y son {fuerza.FREE_DAYS} días sin hacer el ejercicio: lo que mejor parece resultar es bajar las series entre un
30 y un 50%, mantener el peso y parar todo de 2 a 7 días [[travis20]].</p>
<p><b>Qué cuenta como avance.</b> Se comparan tus series pesadas con su 1RM estimado y se dice solo el cambio en %; los kilos que ves son siempre de series que hiciste. Repetir la misma prueba ya varía cerca de un {fuerza.NOISE:.0f}% [[grgic20]]: un cambio menor puede ser solo un
buen día. Al terminar, tu rutina vuelve a ser la de antes.</p>
<p><b>Cuánto esperar.</b> En press de banca, gente entrenada subió de 8 a 10% en 8 semanas [[johnsen21 helms18]]. No se repite en cada foco: 1.896 personas que compiten levantando pesos mejoraron el press de banca entre 10 y 12% desde su
primera competencia hasta la mejor, compitiendo 1,7 años en promedio, y los hombres más fuertes subieron más lento [[latella22]]. Mujeres y hombres mejoraron parecido. Por eso la línea punteada supone {fuerza.RISE:.0%} por semana, y la mitad
desde la semana {fuerza.FAST_WEEKS + 1} o si ya terminaste un foco de ese ejercicio en el último año. Es solo el dibujo: el peso de cada día sale de cómo te fue.</p>
<p><b>El ejercicio no se cambia.</b> El que quieres subir va primero y se queda fijo todo el foco, aunque los demás roten: una revisión de 8 estudios recomienda ponerlo primero y no soltarlo [[kassiano22]]. Ahí, repartir las series entre
sentadilla y prensa subió menos la sentadilla (20%) que hacer solo sentadilla (32%); en otro de esos estudios, combinarla con estocadas y peso muerto la subió más [[fonseca14]].</p>
<p><b>Otros ejercicios.</b> Se gana sobre todo en el que entrenas: lo ganado con mancuernas pasó solo en parte a la barra. Lo de la máquina Smith pasó en mayor parte, pero ahí se ganó menos, y en la barra los grupos terminaron parecidos [[saeter16]].</p>
<p><b>Qué es regla mía.</b> El orden de las semanas, el {fuerza.BACK:.0%} de las series livianas, el peso del día liviano, el calentamiento de tres series y que una semana sin hacer el ejercicio no cuente. Están dentro de lo que muestran esos estudios, pero ninguno probó
este plan completo. Casi todos se hicieron con hombres jóvenes, así que en tu caso puede ser distinto.</p>""")
    sore = _topic("Entrenar con una molestia", f"""
<p><b>Por qué no te hago parar.</b> En molestias que duran, no se vio diferencia entre hacer ejercicio con algo de dolor o sin nada de dolor, aunque la evidencia es muy débil
[[tran25]]. En 38 personas con el tendón de Aquiles adolorido, seguir corriendo y saltando con dolor de hasta 5 de 10, que se fuera a la mañana siguiente, no dio peores resultados que dejarlo 6 semanas; todos hacían además ejercicios de pantorrilla, casi siempre a diario [[silbernagel07]].</p>
<p><b>Los pasos son una regla de Pulsar.</b> Vas con el {", ".join(f"{p * 100:.0f}" for p in molestia.STEPS[1:-1])} y {molestia.STEPS[-1] * 100:.0f}% de tu peso. Con {molestia.EASY} o menos de 10 partes al 70%, con {molestia.EASY + 1} o
{molestia.MOST} al 50%, y con más esa zona descansa. Si fue un golpe o un tirón, un poco más abajo. Subes un paso con {molestia.GOOD} sesiones seguidas de {molestia.EASY} o menos sin amanecer peor; bajas uno si molesta {molestia.MOST + 1} o
más, o si amaneces peor. No encontré un estudio que diga cuánto subir cada semana: por eso manda lo que sientes y puedes cambiar el paso a mano.</p>
<p><b>Menos peso, más repeticiones.</b> Con cargas livianas también se crece si se llega al fallo [[lopez21]]. Aquí te quedas lejos del fallo: la idea es seguir moviendo la zona, no que crezca.</p>
<p><b>Si es la rodilla.</b> Lo que cambia depende del punto donde duele, y si es un tendón hace meses los pasos son otros: están en los dos temas que siguen.</p>
<p><b>El lado sano.</b> Entrenar solo la pierna sana, además de la rehabilitación, ayudó a la fuerza de la operada en personas con cirugía del ligamento cruzado [[cuyul22]]. En otras zonas está menos claro, por eso parte apagado.</p>
<p><b>Tu progreso no se ensucia.</b> Lo que haces más liviano por cuidarte no cuenta para tu fuerza, y al volver se parte de tu peso de antes. Si un ejercicio lo partiste mientras te cuidabas, no hay un peso de antes: sube desde lo que hiciste, de a un {(molestia.JUMP - 1):.0%} como mucho y sin pasar lo que esas series dicen que puedes. Qué ejercicios cargan cada zona se decide
por su músculo principal y su nombre: es una guía, y tú puedes cambiarlo en cada uno.</p>
<p><b>No es un diagnóstico.</b> No entrenes esa zona y consulta si {molestia.SIGNS}.</p>
<p><b>Con un resfrío.</b> A 34 personas les contagiaron un resfrío a propósito y las hicieron entrenar 40 minutos día por medio, a intensidad moderada: no les duró más ni les pegó más fuerte
que a las que no entrenaron [[weidner98]]. Los síntomas duran unos 7 días en promedio, con mucha diferencia entre personas [[snyders22]]. Por eso, con nariz o garganta sigues con el {resfrio.pct(2)} de tu peso y una serie menos mientras dure. Si a los 15 minutos te sientes
peor, para [[dick14]].</p>
<p>Decidir solo por si es «del cuello para arriba» es una costumbre: una revisión de 54 estudios no le encontró respaldo. En uno de ellos, con 84 deportistas, volvieron más tarde quienes tuvieron fiebre, dolor de cabeza o cansancio fuerte; es un dato temprano
[[snyders22]]. Por eso, con cualquiera de esas cosas también descansas.</p>
<p>La fiebre puede bajar la fuerza y la resistencia, y ninguna recomendación apoya volver antes de que pase; después conviene hacerlo de a poco [[dick14]]. Con fiebre o malestar en todo el cuerpo descansas hasta
pasar un día entero sin eso, y vuelves con {resfrio.EASIER} días al {resfrio.pct(1)} y el resto de la semana al {resfrio.pct(2)}. Esos porcentajes y esos días son una regla de Pulsar: no encontré un estudio que los fije. Lo que
haces más liviano no cuenta para tu fuerza, y si en {resfrio.LONG} días no dices nada, un resfrío sin fiebre se da por pasado. No entrenes y consulta si {resfrio.SIGNS}.</p>""")
    lento, saltos = [r for r in tendon.RUNGS if r.stage == 2], [r for r in tendon.RUNGS if r.jumps]
    where = _topic("La rodilla, según dónde duele", f"""
<p><b>Por qué pregunto el punto.</b> Lo que carga una parte de la rodilla no es lo mismo que carga otra. Tocas el dibujo y de ahí salen qué suele ser, qué ejercicios bajan, hasta dónde doblarla y qué sumar. No es un diagnóstico: dos cosas distintas pueden doler
en el mismo lugar.</p>
<p><b>Justo bajo la rótula.</b> Suele ser su tendón. Sin peso encima, correr lo carga casi tres veces más que una sentadilla a 60°, y bajar hasta el fondo, cerca del doble [[scattone24]]. Con peso no pasas de {rodilla.SQUARE}°, y si duele hace meses van las 4 etapas.</p>
<p><b>Justo sobre la rótula.</b> Suele ser el tendón del cuádriceps, que se carga más mientras más doblas la rodilla. No hay ensayos: es la opinión de expertos, que piden llegar a doblarla mucho, pero no de entrada si está muy adolorido [[sprague19]]. Por eso
partes hasta unos {rodilla.LITTLE}°, desde el 80% de tu peso llegas a {rodilla.SQUARE}° y con tu peso completo la doblas como siempre.</p>
<p><b>Alrededor o detrás de la rótula.</b> La presión ahí es mayor entre 60 y 90°, y cuando la rodilla pasa la punta del pie [[pereira22]]. Por eso la doblas de a poco, igual que arriba. En 22 ensayos con 1.472 personas, cualquier tratamiento
fue mejor que esperar a que se pase, y ningún ejercicio claramente mejor que otro, con evidencia débil [[winters20]]. Una guía de 2025 pide ejercicios de muslo, de cadera o de los dos por 6 a 12 semanas [[ophey25]]: por eso sigues entrenando y sumo uno de cadera.</p>
<p><b>Por fuera.</b> Suele ser la cintilla. Fortalecer la cadera es lo que más se repite en 13 estudios con 201 corredores: el dolor bajó entre 27 y 100% en 2 a 8 semanas, casi todos muy chicos [[sanchez24]]. Ojo: en el único ensayo que lo comparó solo con estirar,
con 24 corredoras, no hubo una diferencia clara entre los grupos [[mckay20]]. Lo que haces a una pierna baja como en cualquier molestia y lo de dos piernas, {rodilla.AHEAD} pasos menos: eso es regla mía.</p>
<p><b>Por dentro.</b> En 140 personas de 35 a 60 años con un menisco gastado, 12 semanas de ejercicio dieron lo mismo que operarse, 2 años después; 1 de cada 5 terminó operándose igual [[kise16]]. Si la rodilla se traba, es otra cosa: consulta. Que además bajen
el curl de pierna y la aducción es prudencia mía, por los tendones que terminan ahí.</p>
<p><b>Por atrás.</b> Un bulto o dolor detrás suele venir de otro problema dentro de la rodilla, y se confunde con un coágulo cuando duele o se hincha la pantorrilla [[frush15]]. No encontré ensayos de ejercicio: Pulsar solo baja lo que la carga y te pide que la vean.</p>
<p><b>El ejercicio de cadera.</b> Va en los días en que cargas la rodilla, {rodilla.HIP_SETS} series de {rodilla.HIP_REPS[0]} a {rodilla.HIP_REPS[1]}: en los estudios fueron de 2 a 3 series de 10 a 20 [[mckay20]]. Si ya haces uno ese día, no se suma nada.</p>""")
    knee = _topic("El plan para el tendón de la rodilla", f"""
<p><b>Para quién es.</b> Lo típico de ese tendón es un dolor en un punto, justo bajo la rótula, que crece mientras más cargas la rodilla y que casi no está en reposo [[malliaras15]]. Si duele alrededor de toda la rótula, o también al caminar o pedalear, puede ser
otra cosa. Pulsar no diagnostica: un kinesiólogo puede confirmarlo.</p>
<p><b>Por qué 4 etapas.</b> En 76 deportistas con dolor hace unos 2 años, ir por etapas (aguantar, peso lento, saltos y deporte) llegó a 84 puntos de 100 en 24 semanas; hacer sentadillas que duelen, a 75. A las 12 semanas todavía daban lo mismo: pide
paciencia. De ahí salen las etapas y la prueba para pasar a la que sigue: una sentadilla a una pierna que moleste {tendon.EASY} o menos y al menos una semana en la anterior [[breda21]].</p>
<p><b>El peso lento.</b> 3 segundos al bajar y 3 al subir, con {lento[0].sets} series que parten en {lento[0].reps} repeticiones y terminan en 6, cada vez con más peso. Así lo hicieron 13 de los 39 hombres de un estudio: a los 6 meses seguían mejor, y quienes recibieron
cortisona mejoraron al principio y después lo perdieron [[kongsgaard09]]. En Pulsar son {", ".join(f"{r.sets} × {r.reps} por {r.days // 7} semana{'s' if r.days > 7 else ''}" for r in lento)}, y 4 × 6 desde ahí.</p>
<p><b>Cuánto peso.</b> Entrenar con el 55% del máximo o llegar hasta el 90% dio lo mismo, incluso un año después, en 44 personas [[agergaard21]]. Por eso no se busca el límite: partes al {lento[0].part:.0%} de tu peso de siempre y subes hasta tu peso.
Esos porcentajes, y los días mínimos en cada escalón, son una regla de Pulsar.</p>
<p><b>Cuántos días.</b> Uno o tres días por semana dieron lo mismo a las 12 semanas, en 52 personas [[agergaard26]]. Por eso no te sumo días: va en los de pierna. En ese estudio no se podía correr ni saltar aparte.</p>
<p><b>Cuánto puede doler.</b> Hasta {tendon.MOST} de 10 al entrenar, si después no empeora: es el margen de dos de estos estudios [[agergaard21 agergaard26]]. En el de las etapas fue {tendon.EASY} [[breda21]]. Si molesta {tendon.MOST + 1} o más, o amaneces peor, vuelves un
escalón; y con más de {tendon.MOST} desde el comienzo, esa zona descansa primero.</p>
<p><b>Qué ejercicios van.</b> Una prensa, hack o sentadilla y una extensión de pierna, que son los que usaron. Las estocadas, los saltos y lo que se hace a una pierna con el cuerpo encima esperan. En la etapa quieta va uno solo y en máquina: aguantar
{tendon.HOLD_S} segundos con una barra encima no es buena idea. Si no tienes ninguno, sentadilla contra la pared.</p>
<p><b>Los saltos.</b> De {saltos[0].jumps} × {tendon.JUMP_REPS} a {saltos[-1].jumps} × {tendon.JUMP_REPS}, como en el estudio de las etapas [[breda21]]. Allá terminaban con una pierna; aquí van siempre con las dos. Si no corres ni juegas a nada donde se salte, los puedes apagar.</p>
<p><b>Lo que no se sabe.</b> Casi todos eran hombres jóvenes y deportistas, en grupos chicos, y en el estudio de las etapas cumplieron el 40% de los ejercicios [[breda21]]. Del tendón de arriba de la rótula no encontré ensayos: usar las mismas etapas ahí es
una suposición mía, y lo que cambia es cuánto se dobla la rodilla (está en el tema anterior). Nadie probó el plan exactamente como está aquí. Si en {tendon.LONG_DAYS // 7} semanas no llegas a los saltos, Pulsar te dice que consultes: una guía de 2025 propone pensar en otros tratamientos si después de ese tiempo no hay cambios
claros [[ophey25]].</p>
<p><b>Tu progreso no se ensucia.</b> Lo que haces lento no cuenta para tu fuerza, y al terminar se parte de tu peso de antes.</p>""")
    return f"""<section class='topics'><h3>Gimnasio</h3>
<p>Toca un tema para ver qué hace Pulsar y en qué estudios se apoya. Los números abren cada estudio.</p>
{load_}{who}{which}{weight}{focus}{volume}{effort}{rest}{order}{choice}{sore}{where}{knee}{learn}
<p class='fine'>Sin Hevy, los dibujos son de <a href='https://github.com/everkinetic/data' target='_blank' rel='noopener noreferrer'>Everkinetic</a> (licencia <a href='https://creativecommons.org/licenses/by-sa/4.0/deed.es' target='_blank' rel='noopener noreferrer'>CC BY-SA 4.0</a>, adaptados) y algunos de Pulsar.</p>
<p class='fine'>Casi todos estos estudios duran de 6 a 12 semanas y muchos son con principiantes: son promedios, no reglas para cada persona. Donde dice
«solo el resumen» no tuve el estudio completo.</p></section>"""


def _tables(a: Analysis) -> str:
    some = [(key, label, signed) for key, label, signed in (("breath", "Respiración de noche", False),
                                                            ("skin_temp", "Temperatura (°C)", True)) if charts.records(a, key)]
    day_rows = "".join(
        "<tr>"
        f"<td class='text'>{d.date.isoformat()}</td><td>{fmt(d.load, 0)}</td><td>{fmt(d.ctl)}</td>"
        f"<td>{fmt(d.atl)}</td><td>{fmt(d.tsb, signed=True)}</td><td class='text'>{_esc(states.LABELS.get(d.phase or '', '—'))}</td>"
        f"<td class='text'>{_esc(states.LABELS[d.fatigue])}</td><td>{fmt(d.trend, 2, signed=True)}</td>"
        f"<td>{fmt(d.level, 3)}</td><td>{fmt(w.hrv if w else None, 0)}</td><td>{fmt(w.resting_hr if w else None, 0)}</td>"
        f"<td>{fmt(w.sleep_h if w else None, 1)}</td>"
        + "".join(f"<td>{fmt(getattr(w, key) if w else None, 1, signed=signed)}</td>" for key, _, signed in some) +
        f"<td>{fmt(d.garmin_acute, 0)}</td><td>{fmt(d.garmin_chronic, 0)}</td></tr>"
        for d in reversed(a.days) for w in [a.wellness.get(d.date.isoformat())]
    )
    spikes = insights.spikes(a)
    act_rows = "".join(
        "<tr>"
        f"<td class='text'>{_esc(x.date)}</td><td class='text'>{_esc(x.name)}</td>"
        f"<td class='text'>{_esc(charts.type_label(x.type_key))}</td><td>{fmt((x.duration_s or 0) / 60, 0)}</td>"
        f"<td>{fmt((x.distance_m or 0) / 1000, 2) if x.distance_m else '—'}</td><td>{fmt(x.avg_hr, 0)}</td>"
        f"<td>{fmt(x.trimp, 0)}</td><td>{fmt(x.garmin_load, 0)}</td><td>{fmt(x.ef_adj, 3)}</td>"
        f"<td>{fmt(x.decoupling, 1)}</td><td>{fmt(spikes[x.activity_id].pct, 0, signed=True) if x.activity_id in spikes else '—'}</td></tr>"
        for x in reversed(a.activities)
    )
    return f"""
<details class='card tables'><summary>Ver todos los datos en tablas</summary>
<h3>Por día</h3>
<div class='table-wrap'><table><thead><tr><th class='text'>Fecha</th><th>Carga</th><th>Fitness</th><th>Fatiga</th>
<th>Frescura</th><th class='text'>Fase</th><th class='text'>Fatiga</th><th>Tendencia</th><th>Nivel</th><th>VFC</th>
<th>Reposo</th><th>Sueño (h)</th>{"".join(f"<th>{label}</th>" for _, label, _ in some)}<th>Garmin aguda</th><th>Garmin crónica</th></tr></thead><tbody>{day_rows}</tbody></table></div>
<h3>Por actividad</h3>
<div class='table-wrap'><table><thead><tr><th class='text'>Fecha</th><th class='text'>Actividad</th>
<th class='text'>Tipo</th><th>Min</th><th>Km</th><th>FC media</th><th>TRIMP</th><th>Garmin</th><th>Eficiencia</th>
<th>Desacople %</th><th>vs más larga %</th></tr></thead><tbody>{act_rows}</tbody></table></div>
</details>"""


# ------------------------------------------------------------------ página


def _json(value: Any) -> str:
    return script_safe(json.dumps(value, cls=PlotlyJSONEncoder, ensure_ascii=False, separators=(",", ":")))


def script_safe(text: str) -> str:
    """JSON que va dentro de un <script>. Sin ningún «<» literal, un nombre no puede cerrar ni descuadrar la etiqueta."""
    return text.replace("<", "\\u003c")


def chart_script(payload: dict[str, Any]) -> str:
    """Script autocontenido que dibuja los gráficos de un dashboard."""
    return f"{CHARTS_JS}\nPulsarGraficos.mount({_json(payload)});\n"


@dataclass
class Parts:
    """Piezas del dashboard para insertar en una página: la app, el archivo exportado o el iPhone."""

    summary: str
    body: str
    script: str
    payload: dict[str, Any] = field(default_factory=dict)


CLI_RACES_HINT = 'las que agregues con <code>.\\pulsar.cmd carrera AAAA-MM-DD "Nombre"</code>'


@dataclass(frozen=True)
class GymPart:
    html: str
    suggested: Sequence[programa.Suggested]
    now: programa.Now | None
    plan: str
    first: hoy.Routine | None = None  # la de hoy, si se sabe cuál es


def _first_up(a: Analysis, suggested: Sequence[programa.Suggested], now: programa.Now | None, routines: Sequence[progresion.RoutinePlan],
              where: Mapping[str, str]) -> hoy.Routine | None:
    """La que planificaste para hoy o la que sigue en tu programa, en el gimnasio donde estás."""
    planned = plan_semanal.for_today(a)
    key = planned or next((x.plan.key for x in sorted(suggested, key=lambda x: x.place != now.place) if x.index == now.index), "") if planned or now else ""
    found = next((r for r in _routines_today(a, suggested, routines, where) if r.key == key), None) if key else None
    return replace(found, planned=True) if found and planned else found


def _focus_card(a: Analysis, suggested: Sequence[programa.Suggested], routines: Sequence[progresion.RoutinePlan]) -> str:
    """Cómo va tu foco de fuerza: lo primero de Progreso mientras lo llevas."""
    now = fuerza.now(a)
    if now is None:
        return ""
    lifts = [e for p in (*(x.plan for x in suggested), *routines) for e in p.exercises if now.focus.key == (gym.plain(e.exercise) or e.exercise) and e.kind == "peso"]
    heavy = next((e for e in lifts if e.force == fuerza.HEAVY), None)
    inner, said = fuerza_vista.progress(a, _face, (heavy or lifts[0]).step if lifts else progresion.DEFAULT_STEP, heavy, routines)
    return _gy_fold("Foco de fuerza", inner, said=said, opened=True)


def gym_part(a: Analysis, cards: dict[str, str], *, in_app: bool) -> GymPart:
    """La pestaña Gimnasio entera. También se dibuja en el teléfono, después de cada cambio (movil.py)."""
    suggested = programa.suggestions(a, rutinas.readiness(a))
    made = {x.plan.key for x in suggested}
    routines = [p for p in avance.plans(a, rutinas.readiness(a)) if p.key not in made] if a.gym else []
    homes = progresion.history(a.gym, a.same_gear).gyms if a.gym else {}
    where = {p.key: homes.get(p.key, "") for p in routines}  # en qué gimnasio es cada rutina tuya
    now = programa.now(suggested, a, musculos.advice(a)) if suggested else None
    plan = _plan_card(a, in_app=in_app, suggested=suggested, now=now, routines=routines, where=where) if a.gym or suggested else ""
    every = programa.programs(a)
    data = entrenar.data(a, every, suggested, routines, where, now) if in_app else None
    train = more = settings = bar = ""
    waiting = 0
    if plan:
        week, need = _week_plan_card(a, in_app=in_app), _muscle_card(a)
        planned = plan_semanal.week(a) if a.week_plan else None
        made = sum(d.state in ("hecha", "otro-dia") for d in planned.days) if planned else 0
        total = sum(bool(d.key) for d in planned.days) if planned else 0
        goes = _gy_fold("Mi semana", week, said=f"{made} de {total} hechas") if total else ""
        advice = musculos.advice(a)
        first = musculos.names(m.label for m in advice.now[:3]) if advice and not advice.pause else ""
        if suggested:  # Pulsar ya los tuvo en cuenta al armar la semana: quedan como referencia
            train, more = plan + goes, _gy_fold("Qué músculos te conviene entrenar", need)
        else:
            train = _gy_fold(f"Conviene {'mañana' if advice and advice.tomorrow else 'hoy'}" if first else "Qué músculos te conviene entrenar", need,
                          said=_esc(first)) + plan + goes
        if in_app and data:
            card, pending = _same_card(a) if a.gym else ("", False)
            waiting = sum(q.pending for q in iguales.questions(a)) if pending else 0
            focus, focus_said = fuerza_vista.settings(a, _face, routines)
            strength = fuerza.now(a)
            face = gym.safe_image(gym.pictures(a.gym).get(strength.focus.key, "")) if strength and strength.ended is None else ""
            sums = programa.weekly(every[0], programa.allocate(every[0])) if every else {}
            settings = _program_card(a) + _st_group(
                "Lo que entrenas",
                _st_fold(f"<i class='st-pic'>{_choice_body(*avance.muscles(a.program))}</i>", "Qué músculos quiero trabajar", _muscle_choice(a), _esc(_choice_said(a))),
                _st_fold(f"<i class='st-pic'>{_face(face)}</i>" if face else _st_icon("fuerza"), "Foco de fuerza", focus, _esc(focus_said[:1].upper() + focus_said[1:])),
                _exercise_table(a, data),
                _st_fold(f"<i class='st-pic'>{cuerpo.mini(sums, weekly=True)}</i>", "Series por músculo en una semana",
                         _program_weeks(every, gym.pictures(a.gym)) if every else "", "Lo que suma tu plan contra la meta de cada uno"),
            ) + _st_group(
                "Tus pesos y gimnasios",
                _st_fold(_st_icon("iguales"), "Ejercicios iguales en tus gimnasios", card, f"Te falta responder {waiting}" if waiting else "Comparten historial, metas y récords"),
                _st_fold(_st_icon("pesos"), "Unilaterales y saltos de peso", _loads_list(a), "Cómo anotas cada uno y de a cuánto sube"),
            ) + _st_group("Cuando entrenas", _st_fold(_st_icon("semana"), "Planificar mi semana", "" if total else week, "Qué día va cada rutina"), REST_SETTINGS)
            bar = (EDIT_BAR if suggested else "") + _gym_data(data)
            train = PENDING + train
    elif in_app and data:  # sin ninguna rutina todavía: se puede partir de cero, sin Hevy
        more = _muscle_card(a) if a.gym else ""
        train = PENDING + _first_steps()
        settings = _program_card(a) + _st_group(
            "Lo que entrenas", _st_fold(f"<i class='st-pic'>{_choice_body(*avance.muscles(a.program))}</i>", "Qué músculos quiero trabajar", _muscle_choice(a), _esc(_choice_said(a))),
            _exercise_table(a, data)) + _st_group("Cuando entrenas", REST_SETTINGS)
        bar = _gym_data(data)
    elif a.gym:
        more = _muscle_card(a)
    strong = _focus_card(a, suggested, routines) if a.focus and settings else ""
    shell = _gym(a, cards, train, more, settings, waiting, bar, strong)
    first = _first_up(a, suggested, now, routines, where) if plan else None
    return GymPart(shell + ("" if a.gym else _gym_by_watch(a, below=bool(shell))), suggested, now, plan, first)


def render_parts(a: Analysis, *, races_hint: str = CLI_RACES_HINT, in_app: bool = False) -> Parts:
    drawn = charts.charts(a)
    payload, built = charts.payload(a, drawn), {c.id: _chart_card(c) for c in drawn}
    n_aerobic = sum(1 for x in a.activities if x.domain == load.AEROBIC)
    races_text = (
        f"{len(a.races)} carrera{'s' if len(a.races) != 1 else ''} marcada{'s' if len(a.races) != 1 else ''}"
        if a.races else "sin carreras marcadas"
    )
    summary = (
        f"Al {fmt_date(a.today.date)} · {len(a.activities)} actividades ({n_aerobic} aeróbicas) desde el "
        f"{fmt_date(a.days[0].date)} · {races_text}"
    )
    reading = coach.read(a, races_hint="con el botón «Carreras»" if in_app else "con .\\pulsar.cmd carrera AAAA-MM-DD")
    garmin = "".join(built.get(k, "") for k in ("c-cmp-ctl", "c-cmp-atl", "c-cmp-level", "c-scatter"))
    part = gym_part(a, built, in_app=in_app)
    suggested = part.suggested
    who = insights.focus(a)
    race = carrera_vista.view(a)
    # si lo tuyo es el cardio de gimnasio, cuentan los minutos: calificar kilómetros de una carrera antigua no viene al caso
    splits = kilometros.recent(a) if who.runner or race else []
    inside = {
        "hoy": "",  # sus gráficos van dentro de las tarjetas de «Cómo estás»
        "gimnasio": part.html,
        "recuperacion": _body_windows(_recovery(a, built, in_app), ciclo_vista.window(a, race, in_app)),
        "correr": _moving(a, race, built, in_app, who.runner, splits),
        "mas": f"""{anual.card(a, functools.partial(_picture, gym.pictures(a.gym)))}{_health(a, in_app)}<details class="group garmin" data-lazy-group><summary><h2>¿Cuadra con Garmin?</h2>
<p>Garmin calcula su carga con otro método, así que importa que se muevan juntas, no que valgan lo mismo.</p></summary>
{_periods(a)}{garmin}</details>
{papel_vista.cards(running=who.runner or bool(race)) if in_app else ''}<details class="group explain-group"><summary><h2>Cómo se calcula</h2>
<p>Las fórmulas de cada número y los estudios en los que se basan.</p></summary>
<section class="card">{_explain(a, races_hint)}</section></details>
{_tables(a)}
<div class="theme-row"><span class="muted">Tema</span><div class="seg" role="group" aria-label="Tema">
<button type="button" data-theme-choice="auto" aria-pressed="true">Automático</button>
<button type="button" data-theme-choice="light" aria-pressed="false">Claro</button>
<button type="button" data-theme-choice="dark" aria-pressed="false">Oscuro</button></div></div>
{calor.switch(a) if in_app and (a.heat.runs or not a.asks_weather) else ''}
<p class="note">Estos índices orientan; no reemplazan cómo te sientes ni el consejo de un entrenador o de un médico.</p>""",
    }
    tabs = {key: TAB_LABELS[key] for key in TABS if inside[key] or key == "hoy"}
    if "correr" in tabs and not who.runner:
        tabs["correr"] = "Cardio"
    done = entreno.reviews(a)
    training = _training_card(done, a.today.date, gym.pictures(a.gym), columnas.charts(a, done, splits), {str(r.activity_id): r.tip for r in splits if r.tip}, splits, in_app=in_app, pains=_pains(a) if in_app else None)
    fresh = done[0] if done and done[0].day == a.today.date else None  # hoy ya entrenaste: lo primero es saber cómo te fue
    still = done[0] if done and not fresh and _still_open(done[0], a.today.date) else None
    ran = still or next((r for r in done if r.day == a.today.date and r.kind == "correr"), None)
    told = ran.text if ran and any(str(x.activity_id) == ran.key and curva.draw(x, brief=True) for x in splits) else ""
    head = f"""{_sync_note(a) if in_app else ''}{training if fresh else ''}
{_today_panel(reading, tabs, a=a, gym_plan="Elegir mi rutina" if part.plan else "", routine=part.first, done=fresh, race=race, in_app=in_app, built=built, ran=ran, told=told, middle=training if still else '')}
{'' if fresh or still else training}
{_week_card(a)}
{_howto(in_app, who, bool(a.gym))}
<button type="button" class="howto-open" data-howto-open>¿Cómo uso Pulsar?</button>"""
    # con pocos días todavía no hay alguna tarjeta: su gráfico no se pierde, queda abajo
    alone = "".join(built[name] for names in CARD_CHARTS.values() for name in names if f'data-chart="{name}"' not in head)
    if alone:
        inside["hoy"] = _group("Tu forma física", "Tu base, tu cansancio y cómo se combinan, día a día.", _periods(a) + alone, group_id="forma")
    body = f"""<div class="tabbed" data-tabbed>{cuerpo.symbols() if a.gym or suggested or who.runner or race else ''}
{_tabs_nav(tabs)}
{_in("hoy", head)}
<section class="explore">
<div class="explore-grid">
{_day_panel(a)}
<div class="explore-charts">
{''.join(_in(key, f'<!--gimnasio-->{inside[key]}<!--/gimnasio-->' if key == 'gimnasio' and in_app else inside[key]) for key in tabs)}
</div>
</div>
</section>
{carrera_vista.dialog(a, race) + carrera_vista.bring_dialog(a, race) if in_app else ''}
</div>"""
    return Parts(summary=summary, body=body, script=chart_script(payload), payload=payload)


def _plotlyjs() -> str:
    from plotly.offline import get_plotlyjs

    return get_plotlyjs()


def build_html(a: Analysis, *, generated: datetime | None = None) -> str:
    """Dashboard en un solo archivo HTML que funciona sin internet (Plotly va adentro)."""
    generated = generated or datetime.now()
    parts = render_parts(a)
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="author" content="Matías Hernán">
<meta name="generator" content="Pulsar">
<title>Pulsar · Dashboard</title>
<script>{THEME_BOOT}</script>
<style>{CSS}</style>
<script>{_plotlyjs()}</script>
</head>
<body>
<main class="viz-root"><div class="wrap">
<header class="page-head">
<h1>Pulsar</h1>
<p class="muted">{_esc(parts.summary)}</p>
</header>
{parts.body}
<footer>Pulsar · generado el {generated.strftime('%d-%m-%Y %H:%M')} con tus datos de Garmin ·
Escrito por Matías Hernán</footer>
</div></main>
<script>{parts.script}</script>
</body>
</html>
"""


def write_dashboard(a: Analysis, path: Path, *, generated: datetime | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_html(a, generated=generated), encoding="utf-8")
    return path


def summary_line(a: Analysis) -> str:
    d: Day = a.today
    return (
        f"Hoy ({fmt_date(d.date)}): Fitness {fmt(d.ctl)} · Fatiga {fmt(d.atl)} · "
        f"Frescura {fmt(d.tsb, signed=True)} ({states.LABELS[d.fatigue]}) · "
        f"Fase: {states.LABELS.get(d.phase or '', '—')} · Tendencia al correr {fmt(d.trend, 2, signed=True)}"
    )
