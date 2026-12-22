# Escrito por Matías Hernán
"""Cómo te fue en cada kilómetro de tus últimas salidas a correr, y por qué.

Cada kilómetro se compara con el resto de la misma salida, con la pendiente descontada (así una subida no cuenta como un kilómetro malo),
y con tu pulso: en una salida suave lo bueno es no pasar tu pulso suave; en una carrera, ir parejo; en series o umbral, los tramos
rápidos son el trabajo. Son reglas simples de entrenamiento: orientan, no diagnostican."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from html import escape
from statistics import mean, median
from typing import Any

from . import carrera, entreno, insights
from .analysis import ActivityMetrics, Analysis
from .formats import fmt

SHOWN = 14  # las mismas salidas que tienen su kilómetro a kilómetro (analysis.SPLIT_RUNS)
MIN_LAST = 0.3  # un tramo final más corto que esto no se califica
RECENT_DAYS = 10  # hasta cuándo tu última salida se anuncia en la primera ventana de Correr
HARD_KINDS = ("umbral", "series", "ritmo", "cambios")  # sesiones del plan con tramos rápidos
RACE_KINDS = ("carrera", "preparacion")
GRADES = {"top": "Excelente", "bien": "Bueno", "ojo": "Regular", "mal": "Malo"}
MARKS = {"top": "★", "bien": "✓", "ojo": "!", "mal": "✕"}
KINDS = {"suave": "Suave", "fuerte": "Trabajo fuerte", "carrera": "Carrera", "libre": "Libre"}
MARGIN = 2  # pulsaciones sobre tu pulso suave que todavía no cuentan como pasarse (es ruido del reloj)
SLOWEST = 15 * 60  # s por km: más lento que esto no es correr (o el reloj midió mal la distancia, típico de la cinta)
FAST_START = ("Partiste muy rápido", "Saliste muy rápido")
PULSE_UP = ("El pulso fue subiendo",)
FADED = ("Se te fue el ritmo", "Perdiste algo de ritmo", "Aflojaste", "Te costó mucho")


@dataclass(frozen=True)
class Km:
    n: int
    length: float  # en km: el último puede ser una parte
    pace: float  # segundos por km
    flat: float  # segundos por km en plano
    hr: float | None
    zone: int | None  # zona de pulso de 1 a 5 (0: bajo la 1)
    climb: float | None  # metros entre su inicio y su final
    grade: str = "bien"
    title: str = ""
    why: str = ""
    note: str = ""  # el terreno, cuando explica el ritmo


@dataclass(frozen=True)
class Run:
    activity_id: int
    day: date
    name: str
    km: float
    seconds: float
    kind: str  # suave | fuerte | carrera | libre
    typical: float  # segundos por km en plano: tu ritmo típico en esta salida
    ceiling: int | None  # hasta qué pulso es suave, si era una salida suave
    kms: tuple[Km, ...]
    headline: str = ""
    summary: str = ""
    tip: str = ""

    @property
    def good(self) -> int:
        return sum(k.grade in ("top", "bien") for k in self.kms)


def clock(seconds: float) -> str:
    """Segundos por km → «7:31»."""
    total = round(seconds)
    return f"{total // 60}:{total % 60:02d}"


def _floors(a: Analysis) -> tuple[float, ...]:
    return a.athlete.zone_floors or tuple(a.athlete.hr_max * p for p in (0.5, 0.6, 0.7, 0.8, 0.9))


def _plan_ceiling(steps: Any) -> int | None:
    """El pulso más alto que pedía una sesión suave del plan."""
    if isinstance(steps, Mapping):
        fc = steps.get("fc")
        found = [int(fc[1])] if isinstance(fc, (list, tuple)) and len(fc) == 2 else []
        found += [x for x in (_plan_ceiling(steps.get("pasos")),) if x]
        return max(found, default=None)
    if isinstance(steps, (list, tuple)):
        return max((x for x in map(_plan_ceiling, steps) if x), default=None)
    return None


def _kind(a: Analysis, x: ActivityMetrics, planned: Any) -> tuple[str, int | None]:
    """Qué tipo de salida era y, si era suave, hasta qué pulso: el de tu plan o el mismo límite suave que usa el plan de carrera (sale de
    tu pulso de umbral; las zonas de Garmin cambian según cómo estén configuradas y las básicas lo dejan muy abajo)."""
    session = planned.session if planned is not None else None
    if any(when == x.date for when, *_ in a.races) or (session is not None and session.kind in RACE_KINDS):
        return "carrera", None
    if session is not None:
        kind = "fuerte" if session.kind in HARD_KINDS else "suave"
    else:
        kind = entreno.intent(x.name) or "libre"
    if kind != "suave":
        return kind, None
    asked = _plan_ceiling(session.steps) if session is not None else None
    return kind, asked or carrera.easy_hr(a)[1]


def _parts(a: Analysis, x: ActivityMetrics) -> list[Km]:
    floors, out, done = _floors(a), [], 0.0
    for n, s in enumerate(x.splits, 1):
        length, done = s.km - done, s.km
        if length <= 0 or s.seconds <= 0 or (length < MIN_LAST and n > 1):  # sin tiempo: un salto del GPS
            continue
        zone = sum(s.hr >= f for f in floors) if s.hr else None
        out.append(Km(n, length, s.seconds / length, (s.flat or s.seconds) / length, s.hr, zone, s.climb))
    return out


def _terrain(k: Km) -> str:
    if k.climb is None:
        return ""
    steep = k.climb / k.length
    if steep >= 12 and k.pace - k.flat >= 6:
        return f"Subida de {fmt(k.climb, 0)} m: en plano habrías ido a {clock(k.flat)}."
    if steep <= -12 and k.flat - k.pace >= 6:
        return f"La bajada de {fmt(-k.climb, 0)} m te ayudó: en plano habrías ido a {clock(k.flat)}."
    return ""


@dataclass(frozen=True)
class _Around:
    """Contra qué se compara cada kilómetro: el resto de la salida."""

    kind: str
    typical: float
    ceiling: int | None
    warm_hr: float | None  # tu pulso ya en calor, antes de que pese el cansancio
    settled: int  # desde qué kilómetro se mira si el pulso fue subiendo
    usual: float | None  # metros por latido sobre el reposo, en plano
    rest: float  # tu pulso en reposo
    count: int
    fast_start: bool  # el primero fue el más rápido y después no lo sostuviste
    early: int = 0  # cuántos de los primeros kilómetros miran si fueron demasiado rápidos (0: partiste bien)
    best: int = -1  # el kilómetro en que más avanzaste por latido (sin pasarte del pulso)


def _gain(k: Km, rest: float, usual: float | None) -> float:
    """Cuánto más (o menos) avanzaste por latido que en el resto de la salida, en plano."""
    return (1000 / k.flat / (k.hr - rest)) / usual - 1 if k.hr and usual and k.hr > rest + 20 else 0.0


def _full(kms: Sequence[Km]) -> list[Km]:
    return [k for k in kms if k.length >= 0.95]


def _ends(kms: Sequence[Km], parts: int) -> tuple[float, float] | None:
    """El ritmo medio en plano de los primeros y de los últimos kilómetros enteros (un ``1/parts`` de ellos cada vez)."""
    full = _full(kms)
    if len(full) < 4:
        return None
    n = max(1, len(full) // parts)
    return mean(k.flat for k in full[:n]), mean(k.flat for k in full[-n:])


def _fast_start(kms: Sequence[Km], typical: float) -> bool:
    full = _full(kms)
    if len(full) < 3 or full[0] is not kms[0]:
        return False
    later = mean(k.flat for k in full[-max(1, len(full) // 2):])
    first = full[0].flat
    return first <= typical * 0.95 and first <= min(k.flat for k in full[:3]) and later >= first * 1.04


def _too_fast_early(kind: str, kms: Sequence[Km]) -> int:
    """Cuántos segundos por km fueron más rápidos tus primeros kilómetros que los últimos, si fue mucho (y no eran series)."""
    ends = _ends(kms, 3)
    return round(ends[1] - ends[0]) if kind != "fuerte" and ends and ends[0] <= ends[1] * 0.94 else 0


def _over(k: Km, ceiling: int | None) -> int:
    """Cuántas pulsaciones pasaste tu pulso suave (con el número que se muestra, ya redondeado)."""
    return round(k.hr) - ceiling if k.hr and ceiling else 0


def _judge(i: int, k: Km, x: _Around) -> tuple[str, str, str]:
    """(calificación, título, por qué) de un kilómetro."""
    first, last = i == 0, i == x.count - 1
    change = (k.flat - x.typical) / x.typical  # positivo: más lento que tu ritmo típico
    gap = round(abs(k.flat - x.typical))
    drift = round(k.hr - x.warm_hr) if k.hr and x.warm_hr and i >= x.settled else 0
    gain = _gain(k, x.rest, x.usual) if i else 0.0
    if x.kind == "carrera":
        if first and change <= -0.03 and x.count > 2:
            return "ojo", "Saliste muy rápido", f"{gap} s por km más veloz que tu ritmo de carrera: se paga al final."
        if last and not first and change < 0:
            return "top", "Gran cierre", f"Terminaste {gap} s por km más rápido que tu ritmo: te quedaban piernas."
        if change <= -0.03:
            return "top", "Tramo fuerte", f"{gap} s por km más rápido que tu ritmo de carrera."
        if change >= 0.06:
            return "mal", "Se te fue el ritmo", f"{gap} s por km más lento que tu ritmo, aun descontando las subidas."
        if change >= 0.03:
            return "ojo", "Perdiste algo de ritmo", f"{gap} s por km más lento que tu ritmo."
        return "bien", "Ritmo parejo", "Casi igual a tu ritmo medio: así se corre una carrera."
    if x.kind == "fuerte":
        if change <= -0.04:
            return "top", "Tramo rápido", f"{gap} s por km más rápido que tu ritmo típico: aquí está el trabajo."
        if first:
            return "bien", "Calentamiento", "Partir más lento prepara las piernas para lo rápido."
        if change >= 0.08:
            return "bien", "Vuelta a la calma" if last else "Recuperación", "Bajar el ritmo entre esfuerzos es parte de la sesión."
        if change >= 0.03 and k.zone and k.zone >= 4 and i >= x.count * 2 / 3:
            return "ojo", "Aflojaste", f"Pulso alto y {gap} s por km más lento: las piernas ya pesaban."
        return "bien", "Trabajo firme", "Sostuviste el esfuerzo."
    over = _over(k, x.ceiling) if x.kind == "suave" else 0
    if over > 10:
        return "mal", "Demasiado fuerte", f"Era una salida suave y pasaste por mucho tu pulso suave (hasta {x.ceiling} pulsaciones)."
    if over > MARGIN:
        return "ojo", "Un poco fuerte", f"Pasaste tu pulso suave (hasta {x.ceiling} pulsaciones)."
    if first and x.fast_start:
        return "ojo", "Partiste muy rápido", f"El primero salió {gap} s por km más veloz que tu ritmo y después no lo sostuviste."
    if i < x.early and change <= -0.05:
        return "ojo", "Rápido para empezar", f"{gap} s por km más veloz que tu ritmo típico, y después no lo sostuviste."
    if drift >= 10 and change >= -0.02:
        return "ojo", "El pulso fue subiendo", f"{drift} pulsaciones más sin ir más rápido: calor, sed o cansancio."
    if x.kind == "libre" and not first and change >= 0.12:
        return "ojo", "Bajaste el ritmo", f"{gap} s por km más lento que tu ritmo típico."
    if i == x.best:
        return "top", "Tu mejor kilómetro", "Donde más avanzaste con cada latido."
    if last and not first and k.length >= 0.95 and change <= -0.04:
        return "top", "Gran final", f"Cerraste {gap} s por km más rápido que tu ritmo típico."
    if x.kind == "libre" and gain <= -0.15:
        return "mal", "Te costó mucho", "Bastante más pulso para ir más lento que en el resto."
    if x.kind == "libre" and gain <= -0.08:
        return "ojo", "Costó un poco más", "Más pulso para el mismo ritmo que antes."
    if over > 0:
        return "bien", "En el límite", f"Justo en el borde de tu pulso suave (hasta {x.ceiling} pulsaciones)."
    if x.kind == "libre" and change <= -0.04:
        return "bien", "Tramo rápido", f"{gap} s por km más rápido que tu ritmo típico."
    if first:
        return ("bien", "Buen comienzo", "Partiste con calma.") if change > -0.03 else (
            "bien", "Partiste con ganas", "Algo más rápido que tu ritmo típico, sin pasarte.")
    if x.kind == "suave":
        return "bien", "Suave, como tocaba", "Sin pasar tu pulso suave." if k.hr else "Parejo y tranquilo."
    return "bien", "En tu ritmo", "Parejo con el resto de la salida."


def _headline(kind: str, kms: Sequence[Km], ceiling: int | None) -> str:
    good, n = sum(k.grade in ("top", "bien") for k in kms), len(kms)
    if kind == "suave" and sum(1 for k in kms if _over(k, ceiling) > MARGIN) > n / 2:
        return "Más fuerte de lo que tocaba"
    if _too_fast_early(kind, kms):
        return "Bien, pero partiste fuerte" if good >= n * 0.6 else "Partiste demasiado fuerte"
    if good == n:
        return "Salida redonda"
    return "Buena salida" if good >= n * 0.7 else "Con altibajos" if good >= n * 0.4 else "Salida difícil"


def _summary(kind: str, kms: Sequence[Km], ceiling: int | None) -> str:
    said = []
    pulsed = [k for k in kms if k.hr]
    if kind == "suave" and ceiling and pulsed:
        inside = sum(1 for k in pulsed if _over(k, ceiling) <= MARGIN)
        said.append(f"{inside} de {len(pulsed)} km con pulso suave (hasta unas {ceiling} pulsaciones).")
    ends = _ends(kms, 2)
    if kind != "fuerte" and ends:  # en series, comparar mitades no dice nada
        first, second = ends
        change = (second - first) / first
        said.append("Terminaste más rápido de lo que partiste." if change <= -0.02 else
                    f"En la segunda mitad perdiste {round(second - first)} s por km." if change >= 0.04 else "Ritmo parejo de principio a fin.")
    return " ".join(said)


def _tip(kind: str, kms: Sequence[Km], ceiling: int | None) -> str:
    """Una sola cosa para la próxima vez: lo que más importa primero."""
    if early := _too_fast_early(kind, kms):
        return f"Empieza más tranquilo: tus primeros kilómetros fueron {early} s por km más rápidos que los últimos."
    if kms[0].title in FAST_START:
        return "Parte más lento: lo que guardas al principio rinde al final."
    if kind == "suave" and any(_over(k, ceiling) > MARGIN for k in kms):
        return f"En los suaves, baja el ritmo hasta poder conversar (bajo {ceiling} pulsaciones)."
    if any(k.title in PULSE_UP for k in kms):
        return "Toma agua antes y, si hace calor, baja un poco el ritmo."
    if any(k.title in FADED for k in kms):
        return "Empieza un poco más lento que el ritmo con el que quieres terminar."
    return "Vuelve a correr así: salió muy bien." if all(k.grade in ("top", "bien") for k in kms) else ""


def analyze(a: Analysis, x: ActivityMetrics, planned: Any = None) -> Run | None:
    """El análisis de una salida, o None si no tiene kilómetros que mirar."""
    parts = _parts(a, x)
    if not parts:
        return None
    kind, ceiling = _kind(a, x, planned)
    full = _full(parts) or parts
    typical = median(k.flat for k in (full[1:] if len(full) >= 3 else full))
    if typical > SLOWEST:
        return None
    long = len(parts) >= 5
    warm = [k.hr for k in (parts[2:4] if long else parts[1:3]) if k.hr]
    rest = a.athlete.hr_rest
    usual_all = [1000 / k.flat / (k.hr - rest) for k in parts[1:] if k.hr and k.hr > rest + 20]
    usual = median(usual_all) if len(usual_all) >= 2 else None
    # el mejor: donde más avanzaste por latido, sin contar el primero (el pulso todavía sube) ni pasarte de pulso. Si partiste
    # demasiado fuerte, no se premia: sería felicitar justo lo que conviene cambiar.
    good = [(g, i) for i, k in enumerate(parts) if i and k.length >= 0.95 and (g := _gain(k, rest, usual)) >= 0.05
            and _over(k, ceiling) <= MARGIN]
    fast = _too_fast_early(kind, parts)
    around = _Around(kind, typical, ceiling, median(warm) if warm else None, 4 if long else 2, usual, rest, len(parts),
                     _fast_start(parts, typical), max(1, len(full) // 3) if fast else 0,
                     max(good)[1] if good and kind in ("suave", "libre") and not fast else -1)
    judged = []
    for i, k in enumerate(parts):
        grade, title, why = _judge(i, k, around)
        judged.append(replace(k, grade=grade, title=title, why=why, note=_terrain(k)))
    return Run(x.activity_id, date.fromisoformat(x.date), entreno.clean_name(x.name) or "Correr", (x.distance_m or 0) / 1000,
               x.duration_s or 0, kind, typical, ceiling, tuple(judged), _headline(kind, judged, ceiling),
               _summary(kind, judged, ceiling), _tip(kind, judged, ceiling))


def recent(a: Analysis) -> list[Run]:
    """Tus últimas salidas, de la más nueva a la más antigua."""
    found = sorted((x for x in a.activities if insights.is_run(x) and x.splits), key=lambda x: (x.date, x.start), reverse=True)[:SHOWN]
    planned = entreno.plan_runs(a)[0] if found else {}
    return [r for x in found if (r := analyze(a, x, planned.get(x.activity_id)))]


# ------------------------------------------------------------------ cómo se ve


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


def _label(r: Run, today: date) -> str:
    return f"{entreno.day_label(r.day, today)} · {r.name}"


def _chart(r: Run) -> str:
    """Una columna por kilómetro: hacia arriba si fue más rápido que tu ritmo típico, hacia abajo si fue más lento (en plano). El color
    dice cómo estuvo; la estrella, que fue excelente."""
    diffs = [r.typical - k.flat for k in r.kms]
    scale = max(30.0, *(abs(d) for d in diffs))
    n = len(r.kms)
    named = {i for i in (max(range(n), key=diffs.__getitem__), min(range(n), key=diffs.__getitem__)) if abs(diffs[i]) >= 5}
    step = 1 if n <= 12 else 2 if n <= 24 else 5
    cols = []
    for i, (k, d) in enumerate(zip(r.kms, diffs)):
        way, height = "up" if d >= 0 else "down", abs(d) / scale * 100
        pace = clock(k.pace)
        cols.append(f"<button type='button' class='km-col km-{way} g-{k.grade}' style='--h:{height:.0f}' data-km-row='{k.n}' "
                    f"title='Km {k.n}: {pace} por km · {GRADES[k.grade]}' aria-label='Kilómetro {k.n}: {GRADES[k.grade]}, {pace} por kilómetro'>"
                    f"<i></i>{f'<b>{pace}</b>' if i in named else ''}{'<em aria-hidden=true>★</em>' if k.grade == 'top' else ''}"
                    f"<small>{k.n if k.n == 1 or k.n % step == 0 else ''}</small></button>")
    return (f"<div class='km-chart'>{''.join(cols)}</div>"
            f"<p class='km-caption'>La línea es tu ritmo típico de esta salida ({clock(r.typical)} por km, sin contar las pendientes). "
            "Hacia arriba, más rápido. Toca una columna para ver su kilómetro.</p>"
            "<ul class='km-legend'><li class='g-top'>★ Excelente</li><li class='g-bien'>Bueno</li><li class='g-ojo'>Regular</li>"
            "<li class='g-mal'>Malo</li></ul>")


def _row(k: Km, kind: str) -> str:
    facts = []
    if k.length < 0.95:
        facts.append(f"últimos {fmt(k.length * 1000, 0)} m")
    if k.hr:
        # en una salida suave manda el límite de arriba: un número de zona de Garmin al lado solo confundiría
        facts.append(f"{fmt(k.hr, 0)} pulsaciones" + (f", zona {k.zone}" if k.zone and kind != "suave" else ""))
    if k.climb is not None and abs(k.climb) >= 3:
        facts.append(f"{fmt(k.climb, 0, signed=True)} m de desnivel")
    return (f"<li class='km-row g-{k.grade}' data-km-item='{k.n}'><span class='km-n'><span class='km-say'>Kilómetro </span>{k.n}</span><div>"
            f"<p class='km-line'><b class='km-grade'><i aria-hidden='true'>{MARKS[k.grade]}</i>{GRADES[k.grade]}</b>"
            f"<span class='km-pace'>{clock(k.pace)}<small> /km</small></span></p>"
            f"<p class='km-title'>{_esc(k.title)}</p><p class='km-why'>{_esc(' '.join(x for x in (k.why, k.note) if x))}</p>"
            + (f"<p class='km-facts'>{_esc(' · '.join(facts))}</p>" if facts else "") + "</div></li>")


def _panel(r: Run, index: int, today: date) -> str:
    good, n = r.good, len(r.kms)
    mood = "bien" if good >= n * 0.7 else "ojo" if good >= n * 0.4 else "mal"
    return (f"<div class='km-run' data-km='{index}' data-km-label='{_esc(_label(r, today))}'{' hidden' if index else ''}>"
            f"<div class='km-top'><p class='km-score g-{mood}'><b>{good}</b><span>{'bueno' if good == 1 else 'buenos'}<br>de {n} km</span></p>"
            f"<div><p class='km-headline'>{_esc(r.headline)}</p><p class='km-meta'>{KINDS[r.kind]} · {fmt(r.km, 1)} km · "
            f"{insights.clock(r.seconds)}</p></div></div>"
            + (f"<p class='km-tip'><b>La próxima vez:</b> {_esc(r.tip)}</p>" if r.tip else "")
            + _chart(r)
            + (f"<p class='km-summary'>{_esc(r.summary)}</p>" if r.summary else "")
            + f"<ol class='km-list'>{''.join(_row(k, r.kind) for k in r.kms)}</ol></div>")


HOW = ("<details class='km-how'><summary>Cómo se califica cada kilómetro</summary>"
       "<p>Se compara con el resto de la misma salida, con la pendiente descontada (la corrige Garmin), y con tu pulso.</p>"
       "<p><b>Suave:</b> lo bueno es no partir rápido ni pasar tu pulso suave: el que pide tu plan o, si la salida no es de un plan, "
       "el que Pulsar calcula con tu pulso de umbral. "
       "<b>Carrera:</b> ir parejo y, si puedes, cerrar más rápido. <b>Series o umbral:</b> los tramos rápidos son el trabajo; los lentos, "
       "recuperación. <b>Libre:</b> cuánto avanzas por cada latido, comparado contigo.</p>"
       "<p>Son reglas de entrenamiento para orientarte, no un diagnóstico.</p></details>")


def card(a: Analysis, runs: Sequence[Run] | None = None) -> str:
    """La ventana «Por km» de Correr."""
    found = recent(a) if runs is None else list(runs)
    if not found:
        return ""
    today = a.today.date
    nav = ("<div class='wk-nav' data-km-nav hidden><button type='button' class='db-btn' data-km-step='1' aria-label='Salida anterior'>‹</button>"
           "<button type='button' class='db-btn' data-km-step='-1' aria-label='Salida siguiente' disabled>›</button></div>" if len(found) > 1 else "")
    return (f"<section class='card race-card km-card' aria-labelledby='km-titulo'><div class='wk-head'><div><h3 id='km-titulo'>Kilómetro a kilómetro</h3>"
            f"<p class='sub muted' data-km-title aria-live='polite'>{_esc(_label(found[0], today))}</p></div>{nav}</div>"
            + "".join(_panel(r, i, today) for i, r in enumerate(found)) + HOW + "</section>")


def teaser(a: Analysis, runs: Sequence[Run] | None = None) -> str:
    """Un renglón en la primera ventana de Correr: tu última salida, si es reciente, en colores. Al tocarlo se abre «Por km»."""
    found = recent(a) if runs is None else list(runs)
    if not found or (a.today.date - found[0].day).days > RECENT_DAYS:
        return ""
    r = found[0]
    strip = "".join(f"<i class='g-{k.grade}'></i>" for k in r.kms)
    return (f"<button type='button' class='card race-card km-teaser' data-rn-to='km'><span class='km-teaser-head'><b>{_esc(r.headline)}</b>"
            f"<small>{r.good} {'bueno' if r.good == 1 else 'buenos'} de {len(r.kms)} km ›</small></span><span class='km-teaser-sub'>{_esc(_label(r, a.today.date))}, km por km</span>"
            f"<span class='km-strip' aria-hidden='true'>{strip}</span></button>")
