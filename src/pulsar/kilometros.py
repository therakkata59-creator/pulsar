# Escrito por Matías Hernán
"""Cómo te fue en cada kilómetro de tus últimas salidas a correr, y por qué.

Cada kilómetro se compara con el resto de la misma salida, con la pendiente descontada (así una subida no cuenta como un kilómetro malo),
y con tu pulso: en una salida suave lo bueno es no pasar tu pulso suave; en una carrera, ir parejo; en series o umbral, los tramos
rápidos son el trabajo. Si la sesión era de tu plan, cada kilómetro se mira contra lo que pedía la serie que cae en él (ejecucion.py): sostener el
esfuerzo no basta si no era el ritmo. Las pausas no cuentan como ir lento.

Además, de cada salida se dice qué pasó: el resultado (el mismo de «Cómo te fue», entreno.py), si partiste rápido, si tu pulso se despegó
del ritmo y si tu técnica aguantó. La técnica se compara solo contigo: no hay una cadencia ni un contacto con el suelo ideales para todos.
Son reglas simples de entrenamiento: orientan, no diagnostican. Los estudios que respaldan cada regla están en «Cómo se calcula» (dashboard._explain y _studies)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from html import escape
from statistics import mean, median
from typing import Any

from . import calor, carrera, clima, ejecucion, entreno, huella, insights
from .analysis import ActivityMetrics, Analysis, Halt, Split, Spot
from .formats import fmt, fmt_short, join_words

SHOWN = 14  # las mismas salidas que tienen su kilómetro a kilómetro (analysis.SPLIT_RUNS)
MIN_LAST = 0.3  # un tramo final más corto que esto no se califica
RECENT_DAYS = 10  # hasta cuándo tu última salida se anuncia en la primera ventana de Correr
HARD_KINDS = ("umbral", "series", "ritmo", "cambios", "activacion")  # sesiones del plan con tramos rápidos
RACE_KINDS = ("carrera", "preparacion")
GRADES = {"top": "Excelente", "bien": "Bueno", "ojo": "Regular", "mal": "Malo"}
MARKS = {"top": "★", "bien": "✓", "ojo": "!", "mal": "✕"}
KINDS = {"suave": "Suave", "fuerte": "Trabajo fuerte", "carrera": "Carrera", "libre": "Libre"}
MARGIN = 2  # pulsaciones sobre tu pulso suave que todavía no cuentan como pasarse (es ruido del reloj)
SLOWEST = 15 * 60  # s por km: más lento que esto no es correr (o el reloj midió mal la distancia, típico de la cinta)
FAST_START = ("Partiste muy rápido", "Saliste muy rápido")
PULSE_UP = ("El pulso fue subiendo",)
FADED = ("Se te fue el ritmo", "Perdiste algo de ritmo", "Aflojaste", "Te costó mucho", "Te costó más")
MIN_THIRDS = 5  # kilómetros enteros para comparar cómo partiste con cómo terminaste
LOST = 0.04  # perder más de esta parte del ritmo en plano entre el principio y el final ya se nota
HEAVY_FEET = 5.0  # milésimas de más en el suelo que no explica ir más lento
FIT_KMS = 20  # kilómetros de otras salidas para saber cuánto contacto con el suelo es normal en ti a cada ritmo
STOPPED_S, WALKED_S = 45, 60  # desde cuánto se menciona una parada o haber caminado
FINDINGS = 6
WALKED_KM_S = 30  # caminar más que esto en un kilómetro explica que haya salido más lento
UNEVEN = 0.06  # kilómetros que varían más que esto (en promedio) ya no son un ritmo parejo
REP_SHARE, KM_SHARE = 0.5, 0.35  # una serie es de ese kilómetro si cae ahí la mitad de ella, o si llena esta parte del kilómetro
QUICK_KM = 0.2  # km: con esto de algo rápido, un kilómetro de una salida suave ya no se mira por su pulso
UNHITCHED = 0.05  # avanzar esta parte menos por latido que al principio: el pulso se despegó del ritmo


@dataclass(frozen=True)
class Km:
    n: int
    length: float  # en km: el último puede ser una parte
    pace: float  # segundos por km mientras avanzabas (sin las pausas)
    flat: float  # lo mismo, en plano
    hr: float | None
    zone: int | None  # zona de pulso de 1 a 5 (0: bajo la 1)
    climb: float | None  # metros entre su inicio y su final
    grade: str = "bien"
    title: str = ""
    why: str = ""
    note: str = ""  # el terreno, cuando explica el ritmo
    still: float = 0.0  # segundos sin avanzar
    walk: float = 0.0  # segundos caminando
    cadence: float | None = None
    stride: float | None = None
    contact: float | None = None
    bounce: float | None = None
    power: float | None = None
    quick: str = ""  # lo que tu plan pedía ahí, dentro de una salida suave: «ritmo» o «rectas»

    @property
    def reach(self) -> float | None:
        """Metros que avanzas por cada latido, en plano."""
        return 60000 / self.flat / self.hr if self.hr else None

    @property
    def speed(self) -> float | None:
        """m/s mientras corrías."""
        return self.stride * self.cadence / 6000 if self.stride and self.cadence else None


@dataclass(frozen=True)
class Finding:
    """Algo que pasó en la salida: ``mood`` es bien, ojo o dato (ni bueno ni malo)."""

    mood: str
    title: str
    text: str
    figure: str = ""  # el dato que se ve sin abrirlo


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
    text: str = ""
    findings: tuple[Finding, ...] = ()
    review: entreno.Review | None = None
    film: tuple[Spot, ...] = ()  # la salida punto a punto (curva.py)
    halts: tuple[Halt, ...] = ()  # dónde paraste o caminaste
    beat: float | None = None  # tu pulso promedio y el más alto
    peak: float | None = None
    climbed: float | None = None  # metros que subiste en total
    trace: huella.Trace | None = None  # tus series contra lo pedido, si las tenía

    @property
    def level(self) -> str:
        """El color de la salida entera."""
        if self.review is not None and self.review.scale >= 2:
            return "ojo"
        return "bien" if self.good >= len(self.kms) * 0.7 else "ojo" if self.good >= len(self.kms) * 0.4 else "mal"

    @property
    def good(self) -> int:
        return sum(k.grade in ("top", "bien") for k in self.kms)


def clock(seconds: float) -> str:
    """Segundos por km → «7:31»."""
    total = round(seconds)
    return f"{total // 60}:{total % 60:02d}"


def _floors(a: Analysis) -> tuple[float, ...]:
    return a.athlete.zone_floors or tuple(a.athlete.hr_max * p for p in (0.5, 0.6, 0.7, 0.8, 0.9))


def _cared(planned: Any) -> bool:
    """¿La hiciste más suave porque ese día tu cuerpo lo pedía? Entonces se mira como una salida suave."""
    return planned.check is not None and planned.check.story == ejecucion.CARED


def _kind(a: Analysis, x: ActivityMetrics, planned: Any) -> tuple[str, int | None]:
    """Qué tipo de salida era y, si era suave, hasta qué pulso (``entreno.soft_top``)."""
    session = planned.session if planned is not None else None
    if any(when == x.date for when, *_ in a.races) or (session is not None and session.kind in RACE_KINDS):
        return "carrera", None
    if session is not None:
        kind = "fuerte" if session.kind in HARD_KINDS and not _cared(planned) else "suave"
    else:
        kind = entreno.intent(x.name) or "libre"
    return kind, entreno.soft_top(a, x, planned) if kind == "suave" else None


def moving_s(s: Split) -> float:
    """Los segundos de ese kilómetro sin las pausas."""
    moving = s.seconds - s.still
    return moving if moving >= s.seconds * 0.3 else s.seconds  # si el reloj casi no midió velocidad, no son pausas


def _parts(a: Analysis, x: ActivityMetrics) -> list[Km]:
    floors, out, done = _floors(a), [], 0.0
    for n, s in enumerate(x.splits, 1):
        length, done = s.km - done, s.km
        if length <= 0 or s.seconds <= 0 or (length < MIN_LAST and n > 1):  # sin tiempo: un salto del GPS
            continue
        zone = sum(s.hr >= f for f in floors) if s.hr else None
        moving = moving_s(s)
        out.append(Km(n, length, moving / length, (s.flat or s.seconds) * moving / s.seconds / length, s.hr, zone, s.climb,
                      still=s.seconds - moving, walk=s.walk, cadence=s.cadence, stride=s.stride, contact=s.contact, bounce=s.bounce, power=s.power))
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
    weather: clima.Weather | None = None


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
    """Cuántas pulsaciones pasaste tu pulso suave (con el número que se muestra, ya redondeado). Donde tu plan pedía ir rápido, ninguna."""
    return round(k.hr) - ceiling if k.hr and ceiling and not k.quick else 0


def _quick(planned: Any, kms: Sequence[Km], easy: float) -> list[str]:
    """Qué kilómetros de una salida suave llevaban algo rápido en tu plan: el final a ritmo de una larga o las rectas de un rodaje. Sin eso, hacer lo pedido
    se leía como «demasiado fuerte»."""
    out = [""] * len(kms)
    if planned is None or _cared(planned):
        return out
    steps, total = planned.session.steps, sum(k.length for k in kms)
    at = next((i for i, p in enumerate(steps) if any("v" in q or q["k"] == "recta" for q in (p["pasos"] if "x" in p else [p]))), None)
    if at is None:
        return out
    name = "rectas" if any(q["k"] == "recta" for p in steps[at:] for q in (p["pasos"] if "x" in p else [p])) else "ritmo"
    done = [r.span for r in planned.check.reps if r.speed] if planned.check is not None else []
    # medidos, donde cayeron; si no, donde tocaban: van al final
    spans = [(a * total, b * total) for a, b in done] or [(total - carrera.measure(steps[at:], easy)[0], total)]
    here = 0.0
    for i, k in enumerate(kms):
        if any(min(here + k.length, b) - max(here, a) >= min(QUICK_KM, k.length * KM_SHARE) for a, b in spans):
            out[i] = name
        here += k.length
    return out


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
    if k.quick:
        return ("bien", "Con tus rectas", "Aquí iban unos tramos cortos y rápidos: que el pulso suba es parte de la sesión.") if k.quick == "rectas" else (
            "bien", "A ritmo, como tocaba", "Aquí tu plan pedía ir más rápido.")
    over = _over(k, x.ceiling) if x.kind == "suave" else 0
    if over > 10:
        return "mal", "Demasiado fuerte", f"Era una salida suave y pasaste por mucho tu pulso suave (hasta {x.ceiling} pulsaciones)."
    if over > MARGIN:
        return "ojo", "Un poco fuerte", f"Pasaste tu pulso suave (hasta {x.ceiling} pulsaciones)."
    if first and x.fast_start:
        return "ojo", "Partiste muy rápido", f"El primero salió {gap} s por km más veloz que tu ritmo y después no lo sostuviste."
    if i < x.early and change <= -0.05:
        return "ojo", "Rápido para empezar", f"{gap} s por km más veloz que tu ritmo típico, y después no lo sostuviste."
    if k.walk >= WALKED_KM_S and not first and change >= 0.04:
        return "bien", "Con un tramo caminando", f"Caminaste {_span(k.walk)}: por eso salió más lento. Alternar también suma."
    if drift >= 10 and change >= -0.02:
        return "ojo", "El pulso fue subiendo", f"{drift} pulsaciones más sin ir más rápido: " + (
            "calor, sed o cansancio." if x.weather is None else f"con {x.weather.said} es esperable, y la sed también cuenta." if x.weather.warm else "sed o cansancio.")
    if x.kind == "libre" and not first and change >= 0.12:
        return "ojo", "Bajaste el ritmo", f"{gap} s por km más lento que tu ritmo típico."
    if i == x.best:
        return "top", "Tu mejor kilómetro", "Donde más avanzaste con cada latido."
    if last and not first and k.length >= 0.95 and change <= -0.04:
        return "top", "Gran final", f"Cerraste {gap} s por km más rápido que tu ritmo típico."
    if x.kind == "libre" and gain <= -0.15:
        return "mal", "Te costó mucho", "Bastante más pulso para ir más lento que en el resto."
    if x.kind in ("suave", "libre") and gain <= -0.08:
        return "ojo", "Te costó más", "Avanzaste menos por cada latido que en el resto de la salida."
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


REP_GRADES = {"ritmo": "top", "rapida": "top", "cerca": "ojo", "lenta": "mal"}


def _against_plan(kms: Sequence[Km], check: Any, kind: str) -> list[tuple[str, str, str]]:
    """Lo mismo que ``_judge``, pero contra las series que pedía tu plan: cuál cayó en cada kilómetro y si fue al ritmo pedido."""
    total, at, out = sum(k.length for k in kms), 0.0, []
    done = [(n, r) for n, r in enumerate(check.reps, 1) if r.speed]
    noun = "serie" if kind == "series" else "tramo"
    first, last = min((r.span[0] for _, r in done), default=2.0), max((r.span[1] for _, r in done), default=-1.0)
    told = 0  # la última serie que ya se contó
    for i, k in enumerate(kms):
        start, at = at, at + k.length / total
        here = []
        for n, r in done:
            both = min(at, r.span[1]) - max(start, r.span[0])
            if both > 0 and (both >= (r.span[1] - r.span[0]) * REP_SHARE or both >= (at - start) * KM_SHARE):
                here.append((both, n, r))
        walked = f" Caminaste {_span(k.walk)}." if k.walk >= WALKED_KM_S else ""
        if not done:  # nunca hubo un tramo rápido
            out.append(("bien", "Calentamiento", "Partir suave prepara las piernas para lo rápido.") if not i else ("ojo", "Sin el tramo rápido", "Aquí tu plan ya pedía ir a ritmo." + walked))
        elif len(here) > 2 or (len(here) == 2 and here[0][2].seconds < 150):  # series cortas: varias por kilómetro
            slow = sum(r.state == "lenta" for _, _, r in here)
            grade = "top" if all(r.state in ("ritmo", "rapida") for _, _, r in here) else "mal" if slow * 2 > len(here) else "ojo"
            out.append((grade, f"{len(here)} tramos rápidos", f"A {join_words([clock(1000 / r.speed) for _, _, r in here])} por km." + walked))
        elif here:
            _, n, r = max(here)
            if n == told and len(here) == 1:  # el kilómetro que viene después trae solo el final de la misma serie
                rest = f"Después {'faltó' if check.missing == 1 else 'faltaron'} {f'la {n + 1}ª' if check.missing == 1 and kind == 'series' else f'{check.missing} {noun}' + ('s' if check.missing > 1 else '')}." if check.missing and n == done[-1][0] else ""
                out.append(("ojo" if rest else REP_GRADES[r.state], f"Final de {'tu tramo a ritmo' if len(check.reps) == 1 else f'la {n}ª serie' if kind == 'series' else f'tu tramo {n}'}", (rest or "Es parte del mismo esfuerzo.") + walked))
                continue
            told = n
            asked = r.asked[1] if r.state == "rapida" else r.asked[0]
            gap = abs(round(1000 / r.speed - 1000 / asked))
            grade = "ojo" if r.state == "rapida" and check.story == "apuro" else REP_GRADES[r.state]
            title = f"{'Tu tramo a ritmo' if len(check.reps) == 1 else f'{n}ª serie' if kind == "series" else f'Tramo {n}'}, a {clock(1000 / r.speed)}"
            why = {"ritmo": "Justo lo que pedía tu plan.", "rapida": f"{gap} s por km más rápido de lo pedido" + (": esas piernas faltaron después." if check.story == "apuro" else "."),
                   "cerca": f"Muy cerca: {gap} s por km más lento de lo pedido.", "lenta": f"{gap} s por km más lento de lo pedido: aquí se te fue el ritmo."}[r.state]
            out.append((grade, title, why + walked))
        elif at <= first + 0.02 or start < first:
            out.append(("bien", "Calentamiento", "Partir más lento prepara las piernas para lo rápido."))
        elif start >= last - 0.02 and check.missing:
            out.append(("ojo", f"Aquí faltó {'una' if kind == 'series' else 'un'} {noun}" if check.missing == 1 else f"Aquí faltaron {check.missing} {noun}s", "Tu plan pedía seguir a ritmo." + walked))
        elif start >= last - 0.02:
            out.append(("bien", "Vuelta a la calma", "Terminar suave es parte de la sesión."))
        else:
            out.append(("bien", "Recuperación", "Bajar el ritmo entre esfuerzos es parte de la sesión." + walked))
    return out


def _headline(kind: str, kms: Sequence[Km], ceiling: int | None, findings: Sequence[Finding] = ()) -> str:
    good, n = sum(k.grade in ("top", "bien") for k in kms), len(kms)
    if kind == "suave" and sum(1 for k in kms if _over(k, ceiling) > MARGIN) > n / 2:
        return "Más fuerte de lo que tocaba"
    if _too_fast_early(kind, kms):
        return "Bien, pero partiste fuerte" if good >= n * 0.6 else "Partiste demasiado fuerte"
    if good == n and not any(f.mood == "ojo" for f in findings):
        return "Salida redonda"
    return "Buena salida" if good >= n * 0.7 else "Con altibajos" if good >= n * 0.4 else "Salida difícil"


def _summary(kind: str, kms: Sequence[Km], ceiling: int | None) -> str:
    said = []
    pulsed = [k for k in kms if k.hr and not k.quick]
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


def _tip(kind: str, kms: Sequence[Km], ceiling: int | None, typical: float, drift: float | None = None, findings: Sequence[Finding] = ()) -> str:
    """Una sola cosa para la próxima vez: lo que más importa primero."""
    if _too_fast_early(kind, kms):
        return f"Parte cerca de {clock(typical)} por km: lo que guardas al principio rinde al final."
    if kms[0].title in FAST_START:
        return "Parte más lento: lo que guardas al principio rinde al final."
    if kind == "suave" and any(_over(k, ceiling) > MARGIN for k in kms):
        return f"En los suaves, baja el ritmo hasta poder conversar (bajo {ceiling} pulsaciones)."
    if any(k.title in PULSE_UP for k in kms):
        return "Toma agua antes y, si hace calor, baja un poco el ritmo."
    if any(k.title in FADED for k in kms):
        return "Empieza un poco más lento que el ritmo con el que quieres terminar."
    if drift is not None and drift >= entreno.DRIFT_HIGH:
        return "Toma agua antes y parte un poco más lento: así tu pulso no se despega del ritmo al final."
    fine = all(k.grade in ("top", "bien") for k in kms) and not any(f.mood == "ojo" for f in findings)
    return "Vuelve a correr así: salió muy bien." if fine else ""


def _thirds(kms: Sequence[Km], of: Callable[[Km], float | None]) -> tuple[float, float] | None:
    """El promedio del primer y del último tercio de los kilómetros enteros."""
    full = _full(kms)
    if len(full) < MIN_THIRDS:
        return None
    n = max(1, len(full) // 3)
    first, last = ([v for v in map(of, part) if v is not None] for part in (full[:n], full[-n:]))
    return (mean(first), mean(last)) if first and last else None


def _usual_contact(others: Sequence[Km]) -> tuple[float, float] | None:
    """Tu contacto con el suelo según tu velocidad (una recta sobre tus otras salidas): más lento siempre es más rato en el suelo."""
    points = [(k.speed, k.contact) for k in others if k.speed and k.contact]
    if len(points) < FIT_KMS:
        return None
    x, y = mean(p[0] for p in points), mean(p[1] for p in points)
    spread = sum((p[0] - x) ** 2 for p in points)
    slope = sum((p[0] - x) * (p[1] - y) for p in points) / spread if spread else 0.0
    return y - slope * x, slope


def _technique(kms: Sequence[Km], others: Sequence[Km]) -> Finding | None:
    """Si tu forma de correr aguantó hasta el final: zancada, cadencia y contacto con el suelo, contra cómo partiste."""
    stride, cadence, contact = (_thirds(kms, lambda k, name=name: getattr(k, name)) for name in ("stride", "cadence", "contact"))
    pace = _thirds(kms, lambda k: k.flat)
    if stride is None or cadence is None or pace is None:
        return None
    steps = f"la cadencia, de {fmt(cadence[0], 0)} a {fmt(cadence[1], 0)} pasos por minuto"
    heavy = 0.0
    line = _usual_contact(others)
    if contact is not None and line is not None:
        rest = _thirds(kms, lambda k: k.contact - line[0] - line[1] * k.speed if k.contact and k.speed else None)
        heavy = rest[1] - rest[0] if rest else 0.0
    if contact is not None and heavy >= HEAVY_FEET:
        return Finding("ojo", "Tus piernas llegaron cansadas", f"Al final cada pie pasó más tiempo en el suelo ({fmt(contact[0], 0)} → {fmt(contact[1], 0)} "
                       "milésimas), más de lo que explica ir más lento.", f"+{fmt(contact[1] - contact[0], 0)} ms")
    if pace[1] >= pace[0] * (1 + LOST):
        shorter, slower = 1 - stride[1] / stride[0], 1 - cadence[1] / cadence[0]
        if shorter >= 0.03 and shorter >= slower:
            return Finding("ojo", "Se te acortó la zancada", f"Pasó de {fmt(stride[0], 0)} a {fmt(stride[1], 0)} cm; {steps}. "
                           "Ahí se te fue el ritmo.", f"{fmt(stride[1] - stride[0], 0, signed=True)} cm")
        if slower >= 0.03:
            return Finding("ojo", "Se te cayó la cadencia", f"Bajó de {fmt(cadence[0], 0)} a {fmt(cadence[1], 0)} pasos por minuto. Ahí se te fue el ritmo.",
                           f"{fmt(cadence[1] - cadence[0], 0, signed=True)} pasos")
        return None
    if stride[1] >= stride[0] * 1.03:
        return Finding("bien", "Cerraste con más zancada", f"Pasó de {fmt(stride[0], 0)} a {fmt(stride[1], 0)} cm; {steps}.",
                       f"{fmt(stride[1] - stride[0], 0, signed=True)} cm")
    return Finding("bien", "Técnica firme hasta el final", f"Tu zancada casi no cambió ({fmt(stride[0], 0)} → {fmt(stride[1], 0)} cm); {steps}.")


def _unhitched(kms: Sequence[Km]) -> int | None:
    """Desde qué kilómetro avanzaste bastante menos por latido que al principio, y ya no lo recuperaste."""
    known = [(k.n, k.reach) for k in _full(kms)[1:] if k.reach]  # el primero no cuenta: el pulso todavía sube
    start = max(2, len(known) // 3)
    if len(known) < MIN_THIRDS:
        return None
    limit = median(r for _, r in known[:start]) * (1 - UNHITCHED)
    return next((n for i, (n, r) in enumerate(known) if i >= start and r <= limit and mean(v for _, v in known[i:]) <= limit), None)


def _uneven(kms: Sequence[Km], typical: float) -> float:
    """Cuánto se alejan en promedio tus kilómetros de tu ritmo típico, como parte de ese ritmo."""
    full = _full(kms)
    return mean(abs(k.flat - typical) for k in full) / typical if full else 0.0


def _span(seconds: float) -> str:
    return insights.clock(seconds) + " min" if seconds >= 60 else f"{round(seconds)} s"


def _named(said: str, usual: str) -> str:
    """Un título que se entienda sin abrir el renglón, según de qué habla «Cómo te fue»."""
    return next((title for start, title in (("La sesión era de", "Más larga que lo planeado"), ("Fueron ", "Más larga que las del último mes"),
                                            ("Con el mismo pulso fuiste", "Más lento con el mismo pulso"),
                                            ("Con el mismo pulso corriste", "Más rápido con el mismo pulso"),
                                            ("Tu salida más larga", "Tu salida más larga del mes"), ("Tus ", "Nuevo récord"), ("Tu ", "Nuevo récord"))
                 if said.startswith(start)), usual)


def _findings(a: Analysis, x: ActivityMetrics, kind: str, kms: Sequence[Km], ceiling: int | None, others: Sequence[Km],
              review: entreno.Review | None, check: Any = None) -> tuple[Finding, ...]:
    """Lo que pasó en la salida, primero lo que conviene mirar."""
    out: list[Finding] = []
    pulsed = [k for k in kms if k.hr and not k.quick]
    if check is not None and check.reps and check.asked:
        series = review is not None and review.asked_kind == "series"
        each = " · ".join(f"{n}{'ª' if series else 'º'} {clock(1000 / r.speed) if r.speed else 'sin hacer'}" for n, r in enumerate(check.reps, 1))
        ok = sum(r.state in ("ritmo", "rapida") for r in check.reps)
        fine = check.level in ("cumplida", "mejor") and not check.missing and ok >= len(check.reps) / 2
        if len(check.reps) == 1:
            out.append(Finding("bien" if fine else "ojo", "Tu tramo a ritmo", check.text, clock(1000 / check.reps[0].speed) if check.reps[0].speed else "sin hacer"))
        else:
            out.append(Finding("bien" if fine else "ojo", "Tus series" if series else "Tus tramos rápidos",
                               f"{each}. Tu plan pedía entre {clock(1000 / check.asked[1])} y {clock(1000 / check.asked[0])} por km.", f"{ok} de {len(check.reps)} a ritmo"))
    if kind == "suave" and ceiling and pulsed:
        inside, n = sum(1 for k in pulsed if _over(k, ceiling) <= MARGIN), len(pulsed)
        out.append(Finding("bien", "Pulso suave, como tocaba", f"{inside} de {n} km sin pasar de {ceiling} pulsaciones.", f"{inside} de {n} km") if inside >= n * 0.8 else
                   Finding("ojo", "Pulso alto para una suave", f"{n - inside} de {n} km sobre {ceiling} pulsaciones, tu pulso suave.", f"{n - inside} de {n} km"))
    ends = _ends(kms, 3)
    if early := _too_fast_early(kind, kms):
        out.append(Finding("ojo", "Partiste rápido", f"Tus primeros kilómetros fueron {early} s por km más rápidos que los últimos, sin contar pausas ni pendientes.",
                           f"{early} s/km"))
    elif kind != "fuerte" and ends:
        change = ends[1] / ends[0] - 1
        if change <= -0.02:
            out.append(Finding("bien", "Terminaste más rápido", f"Tus últimos kilómetros fueron {round(ends[0] - ends[1])} s por km más rápidos que los primeros.",
                               f"{round(ends[0] - ends[1])} s/km"))
        elif change < LOST:
            typical = median(k.flat for k in _full(kms))
            apart, wide = round(_uneven(kms, typical) * typical), _uneven(kms, typical) > UNEVEN
            out.append(Finding("ojo" if kind == "carrera" else "dato", "Ritmo con altibajos", f"Tus kilómetros variaron unos {apart} s entre sí. "
                               "Ir más parejo suele dar mejores tiempos.", f"± {apart} s") if wide else
                       Finding("bien", "Ritmo parejo", f"Tus kilómetros variaron solo unos {apart} s, sin contar pausas ni pendientes.", f"± {apart} s"))
        else:
            out.append(Finding("ojo", "Fuiste perdiendo ritmo", f"Los últimos kilómetros fueron {round(ends[1] - ends[0])} s por km más lentos que los primeros.",
                               f"{round(ends[1] - ends[0])} s/km"))
    if x.decoupling is not None:
        share = f"{fmt(abs(x.decoupling))}%"
        if x.decoupling >= entreno.DRIFT_HIGH:
            out.append(Finding("ojo", "Tu pulso se despegó del ritmo", (f"Desde el km {since}, " if (since := _unhitched(kms)) else "En la segunda mitad, ")
                               + f"el mismo ritmo te costó más pulso: un {share} más entre una mitad y la otra. Bajo 5% es buena señal.", f"+{share}"))
        else:
            out.append(Finding("bien", "Buen aguante", f"En la segunda mitad, el mismo ritmo te costó {'solo un ' + share + ' más' if x.decoupling > 0 else 'lo mismo o menos'} de pulso.",
                               f"+{share}" if x.decoupling > 0 else ""))
    if kind != "fuerte" and (found := _technique(kms, others)):
        out.append(found)
    if review is not None:
        if review.best and not review.best.startswith("Aguantaste bien"):
            out.insert(0, Finding("bien", _named(review.best, "Lo mejor"), review.best))
        # lo que ya dice otro hallazgo no se repite
        if review.improve and not review.improve.startswith(("En la segunda mitad", "Baja el ritmo")) and review.text not in review.improve:
            out.insert(0, Finding("ojo", _named(review.improve, "Para cuidar"), review.improve))
    still, walked = sum(k.still for k in kms), sum(k.walk for k in kms)
    context = []
    told = review is not None and "Puede ser porque" in review.improve
    lesson = review.lesson if review is not None else None
    if lesson is not None:  # lo mismo que dice «Cómo te fue»
        context.append(Finding("dato", "Por qué pudo pasar", ". ".join(p.text for p in lesson.why) + "."))
        told = True
    if not told and (why := entreno.reasons(a, date.fromisoformat(x.date))) and (any(f.mood == "ojo" for f in out) or (review is not None and review.scale >= 2)):
        context.append(Finding("dato", "Cómo llegabas ese día", join_words(why[:3])[:1].upper() + join_words(why[:3])[1:] + ". Eso también pesa."))
    if still >= STOPPED_S or walked >= WALKED_S:
        said = " y ".join(([f"paraste {_span(still)}"] if still >= STOPPED_S else []) + ([f"caminaste {_span(walked)}"] if walked >= WALKED_S else []))
        context.append(Finding("dato", "Pausas y caminata" if still >= STOPPED_S and walked >= WALKED_S else "Pausas" if still >= STOPPED_S else "Caminaste un rato", f"{said[:1].upper() + said[1:]} en total. " + ("Las paradas no cuentan como ir lento." if still >= STOPPED_S else "Caminar a ratos no es un error.")))
    order = {"ojo": 0, "bien": 1, "dato": 2}
    return tuple(sorted(out, key=lambda f: order[f.mood])[:FINDINGS - len(context)] + [replace(f, text=f.text.strip()) for f in context])


def analyze(a: Analysis, x: ActivityMetrics, planned: Any = None, *, others: Sequence[Km] = (), review: entreno.Review | None = None) -> Run | None:
    """El análisis de una salida, o None si no tiene kilómetros que mirar. ``others``: los kilómetros de tus otras salidas."""
    parts = _parts(a, x)
    if not parts:
        return None
    kind, ceiling = _kind(a, x, planned)
    if kind == "suave":
        parts = [replace(k, quick=q) for k, q in zip(parts, _quick(planned, parts, 1000 / median(k.flat for k in parts)))]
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
            and _over(k, ceiling) <= MARGIN and not k.quick]
    fast = _too_fast_early(kind, parts)
    around = _Around(kind, typical, ceiling, median(warm) if warm else None, 4 if long else 2, usual, rest, len(parts),
                     _fast_start(parts, typical), max(1, len(full) // 3) if fast else 0,
                     max(good)[1] if good and kind in ("suave", "libre") and not fast else -1, x.weather)
    check = planned.check if planned is not None else None
    asked = _against_plan(parts, check, planned.session.kind) if kind in ("fuerte", "suave") and check is not None and check.reps else None
    judged = []
    for i, k in enumerate(parts):
        grade, title, why = asked[i] if asked and (kind == "fuerte" or k.quick) else _judge(i, k, around)
        judged.append(replace(k, grade=grade, title=title, why=why, note=_terrain(k)))
    # el resultado es el mismo de «Cómo te fue»; si ahí todo salió normal, manda lo que se ve kilómetro a kilómetro
    notable = review is not None and (review.scale != 1 or kind == "carrera")
    findings = _findings(a, x, kind, judged, ceiling, others, review, check)
    return Run(x.activity_id, date.fromisoformat(x.date), entreno.clean_name(x.name) or "Correr", (x.distance_m or 0) / 1000,
               x.duration_s or 0, kind, typical, ceiling, tuple(judged), review.headline if notable else _headline(kind, judged, ceiling, findings),
               _summary(kind, judged, ceiling), review.lesson.tip if review is not None and review.lesson else _tip(kind, judged, ceiling, typical, x.decoupling, findings), text=review.text if notable or (kind == "fuerte" and review) else "",
               findings=findings, review=review, film=x.film, halts=x.halts, beat=x.avg_hr, peak=x.max_hr, climbed=x.elev_gain,
               trace=huella.measured(planned.session.kind, planned.session.steps, check) if kind == "fuerte" and check is not None else None)


def recent(a: Analysis) -> list[Run]:
    """Tus últimas salidas, de la más nueva a la más antigua."""
    found = sorted((x for x in a.activities if insights.is_run(x) and x.splits), key=lambda x: (x.date, x.start), reverse=True)[:SHOWN]
    if not found:
        return []
    planned, reviews = entreno.plan_runs(a)[0], entreno.run_reviews(a, [x for x in found if x.distance_m])
    kms = {x.activity_id: _parts(a, x) for x in found if insights.is_run(x) and "treadmill" not in x.type_key}  # en la cinta el ritmo no es exacto
    return [r for x in found if (r := analyze(a, x, planned.get(x.activity_id), review=reviews.get(x.activity_id),
                                              others=[k for i, ks in kms.items() if i != x.activity_id for k in ks]))]


# ------------------------------------------------------------------ cómo se ve


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


def _label(r: Run, today: date) -> str:
    return f"{entreno.day_label(r.day, today)} · {r.name}"


def _values(r: Run) -> str:
    """Los números de cada kilómetro para los otros gráficos (graficos.js): solo las medidas que tu reloj trae."""
    def row(of: Callable[[Km], float | None], digits: int = 0) -> list[float | None]:
        return [None if (v := of(k)) is None else round(v, digits) if digits else round(v) for k in r.kms]

    found = {"pulso": row(lambda k: k.hr), "latido": row(lambda k: k.reach, 2), "cadencia": row(lambda k: k.cadence), "zancada": row(lambda k: k.stride),
             "contacto": row(lambda k: k.contact), "rebote": row(lambda k: k.bounce, 1),
             "desnivel": row(lambda k: k.climb)}
    return json.dumps({k: v for k, v in found.items() if sum(x is not None for x in v) >= 2 and any(v)}, separators=(",", ":"))


def _telling(r: Run) -> int:
    """El kilómetro que se abre solo: el que peor salió o, si no hubo, el mejor."""
    rank = {"mal": 0, "ojo": 1, "top": 2, "bien": 3}
    return min(r.kms, key=lambda k: (rank[k.grade], -abs(r.typical - k.flat))).n


def _chart(r: Run) -> str:
    """Una columna por kilómetro: hacia arriba si fue más rápido que tu ritmo típico, hacia abajo si fue más lento (en plano). El color
    dice cómo estuvo; la estrella, que fue excelente. Con los botones de arriba (los pone graficos.js) se ven las otras medidas."""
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
    top = f" data-km-top='{r.ceiling}'" if r.ceiling else ""
    return (f"<div class='km-graph' data-km-vals='{_esc(_values(r))}'{top} data-km-first='{_telling(r)}'><div class='km-chart'>{''.join(cols)}</div>"
            f"<p class='km-caption'>La línea es tu ritmo típico de esta salida ({clock(r.typical)} por km, sin contar pausas ni pendientes). "
            "Hacia arriba, más rápido.</p>"
            "<ul class='km-legend'><li class='g-top'>★ Excelente</li><li class='g-bien'>Bueno</li><li class='g-ojo'>Regular</li>"
            "<li class='g-mal'>Malo</li></ul></div>")


def _row(k: Km, kind: str) -> str:
    facts = []
    if k.length < 0.95:
        facts.append(f"últimos {fmt(k.length * 1000, 0)} m")
    if k.hr:
        # en una salida suave manda el límite de arriba: un número de zona de Garmin al lado solo confundiría
        facts.append(f"{fmt(k.hr, 0)} pulsaciones" + (f", zona {k.zone}" if k.zone and kind != "suave" else ""))
    if k.cadence:
        facts.append(f"{fmt(k.cadence, 0)} pasos por minuto")
    if k.stride:
        facts.append(f"zancada de {fmt(k.stride, 0)} cm")
    if k.climb is not None and abs(k.climb) >= 3:
        facts.append(f"{fmt(k.climb, 0, signed=True)} m de desnivel")
    if k.still >= 5:
        facts.append(f"parada de {_span(k.still)}")
    if k.walk >= 10:
        facts.append(f"{_span(k.walk)} caminando")
    return (f"<li class='km-row g-{k.grade}' data-km-item='{k.n}'><span class='km-n'><span class='km-say'>Kilómetro </span>{k.n}</span><div>"
            f"<p class='km-line'><b class='km-grade'><i aria-hidden='true'>{MARKS[k.grade]}</i>{GRADES[k.grade]}</b>"
            f"<span class='km-pace'>{clock(k.pace)}<small> /km</small></span></p>"
            f"<p class='km-title'>{_esc(k.title)}</p><p class='km-why'>{_esc(' '.join(x for x in (k.why, k.note) if x))}</p>"
            + (f"<p class='km-facts'>{_esc(' · '.join(facts))}</p>" if facts else "") + "</div></li>")


def _finding(f: Finding) -> str:
    mark = {"ojo": "!", "bien": "✓", "dato": "i"}[f.mood]
    return (f"<li><details class='km-f g-{f.mood}'><summary><i aria-hidden='true'>{mark}</i><b>{_esc(f.title)}</b><span>{_esc(f.figure)}</span></summary>"
            f"<p>{_esc(f.text)}</p></details></li>")


MEASURES: tuple[tuple[str, str, Callable[[Km], float | None], Callable[[float], str]], ...] = (
    ("Ritmo en plano", "por km", lambda k: k.flat, clock),
    ("Pulso", "lpm", lambda k: k.hr, lambda v: fmt(v, 0)),
    ("Avance por latido", "metros", lambda k: k.reach, lambda v: fmt(v, 2)),
    ("Cadencia", "pasos/min", lambda k: k.cadence, lambda v: fmt(v, 0)),
    ("Zancada", "cm", lambda k: k.stride, lambda v: fmt(v, 0)),
    ("Contacto", "milésimas", lambda k: k.contact, lambda v: fmt(v, 0)),
    ("Rebote", "cm", lambda k: k.bounce, lambda v: fmt(v, 1)),
)


def _ring(r: Run, inside: str, tag: str = "div") -> str:
    """Un anillo con un tramo por kilómetro, en orden desde arriba, del color de cómo salió."""
    total = sum(k.length for k in r.kms)
    gap = min(1.3, 30 / len(r.kms))
    parts, at = [], 0.0
    for k in r.kms:
        size = k.length / total * 100
        parts.append(f"<circle class='g-{k.grade}' cx='50' cy='50' r='44' pathLength='100' stroke-dasharray='{max(size - gap, 0.4):.2f} 100' stroke-dashoffset='{-at:.2f}'/>")
        at += size
    return f"<{tag} class='km-ring'><svg viewBox='0 0 100 100' aria-hidden='true'>{''.join(parts)}</svg>{inside}</{tag}>"


def _then_and_now(r: Run, others: Sequence[Run]) -> str:
    """Cómo partiste, cómo terminaste y cómo sueles ir: en salidas del mismo tipo, si hay suficientes."""
    alike = [o for o in others if o.kind == r.kind]
    pool = [k for o in (alike if len(alike) >= 3 else others) for k in _full(o.kms)]
    rows, compared = [], False
    for name, unit, of, say in MEASURES:
        ends = _thirds(r.kms, of)
        if ends is None:
            continue
        found = [v for v in map(of, pool) if v is not None]
        usual = median(found) if len(found) >= 8 else None
        compared |= usual is not None
        seen = [*ends, *([usual] if usual is not None else [])]
        # la escala de cada medida: lo que se ve, con aire a los lados; un cambio mínimo no puede parecer enorme
        middle, wide = (min(seen) + max(seen)) / 2, max(max(seen) - min(seen), abs(ends[0]) * 0.06) * 1.25
        x0, x1, *rest = (50 + (v - middle) / wide * 100 for v in seen)
        tick = f"<s style='left:{rest[0]:.1f}%'></s>" if rest else ""
        rows.append(f"<li><p><b>{name}<small>{unit}</small></b><span>{say(ends[0])} → <strong>{say(ends[1])}</strong></span></p>"
                    f"<div class='km-track' aria-hidden='true'><u style='left:{min(x0, x1):.1f}%;width:{abs(x1 - x0):.1f}%'></u>{tick}<i style='left:{x0:.1f}%'></i><i style='left:{x1:.1f}%'></i></div>"
                    + (f"<span class='km-say'>Lo tuyo: {say(usual)}</span>" if usual is not None else "") + "</li>")
    if not rows:
        return ""
    return ("<section class='card km-b'><h4>Cómo partiste y cómo terminaste</h4><p class='km-key'><span><i></i>Inicio</span><span><i class='on'></i>Final</span>"
            + ("<span><s></s>Lo tuyo</span>" if compared else "") + f"</p><ul class='km-ends'>{''.join(rows)}</ul><p class='km-caption'>El primer y el último tercio."
            + (f" «Lo tuyo» es lo que sueles hacer en tus otras salidas{' del mismo tipo' if len(alike) >= 3 else ''}." if compared else "") + "</p></section>")


TIP_ICON = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M5 21V4M5 5h11l-2.5 4L16 13H5'/></svg>"  # una bandera: adónde ir


def _panel(r: Run, index: int, today: date, others: Sequence[Run], numbers: Callable[[entreno.Review], str] | None, drawing: Callable[[Run], str] | None) -> str:
    good, n = r.good, len(r.kms)
    moving = r.seconds - sum(k.still for k in r.kms)
    pace = f"<div><dt>Ritmo</dt><dd>{clock(moving / r.km)}<small> /km</small></dd></div>" if r.km and moving > 0 else ""
    more = numbers(r.review) if numbers and r.review is not None else ""
    coming = r.review.next if r.review is not None else ""
    score = f"<p class='km-score'><b>{good}</b><span>{'bueno' if good == 1 else 'buenos'}<br>de {n} km</span></p>"
    found = (f"<section class='card km-b'><h4>Lo que pasó</h4><ul class='km-found'>{''.join(map(_finding, r.findings))}</ul></section>" if r.findings else
             f"<section class='card km-b'><p class='km-summary'>{_esc(r.summary)}</p></section>" if r.summary else "")
    return (f"<div class='km-run' data-km='{index}' data-km-label='{_esc(_label(r, today))}'{' hidden' if index else ''}>"
            f"<section class='card km-b km-hero g-{r.level}'><p class='km-when'>{_esc(_label(r, today))}</p><div class='km-top'>{_ring(r, score)}<div><span class='km-kind'>{KINDS[r.kind]}</span>"
            f"<p class='km-headline'>{_esc(r.headline)}</p></div><button type='button' class='km-fold' data-km-fold aria-expanded='true' aria-label='Abrir o cerrar el detalle' hidden></button></div>{drawing(r) if drawing else ''}"
            f"<dl class='km-stats'><div><dt>Distancia</dt><dd>{fmt(r.km, 1)}<small> km</small></dd></div><div><dt>Tiempo</dt><dd>{insights.clock(r.seconds)}</dd></div>{pace}</dl>"
            + calor.strip(r.review.air if r.review is not None else None)
            + (f"<p class='km-text'>{_esc(r.text)}</p>" if r.text else "") + "</section>"
            + (f"<p class='km-tip'>{TIP_ICON}<span><b>La próxima vez</b>{_esc(r.tip)}</span></p>" if r.tip else "") + found
            + f"<section class='card km-b'><h4>Kilómetro por kilómetro</h4>{_chart(r)}<div class='km-pick' aria-live='polite' hidden></div>"
            + f"<details class='km-all'><summary>Ver los {n} kilómetros, uno por uno</summary><ol class='km-list'>{''.join(_row(k, r.kind) for k in r.kms)}</ol></details></section>"
            + _then_and_now(r, others)
            + (f"<section class='card km-b km-more'><details class='km-all'><summary>Zonas de pulso, carga y más números</summary>{more}</details></section>" if more else "")
            + (f"<p class='km-caption km-coming'>{_esc(coming)}</p>" if coming else "") + "</div>")


HOW = ("<details class='km-how'><summary>Cómo se analiza cada salida</summary>"
       "<p>Cada kilómetro se compara con el resto de la misma salida, sin las pausas y con la pendiente descontada (la corrige Garmin), y con tu pulso.</p>"
       "<p><b>La curva</b> es tu ritmo en plano y tu pulso de principio a fin: más alto es más rápido. Las paradas no cuentan; si caminaste, se ve como un bajón. "
       "Lo pintado debajo compara cómo partiste con cómo terminaste: naranjo es la parte que conviene mirar, azul la otra y verde lo que salió bien. "
       "Con series de tu plan se ve en cambio <b>la huella</b>: cada bloque es tan ancho como duró y tan alto como lo rápido que fuiste; un ritmo en amarillo o en rojo quedó lejos de lo que pedía tu plan.</p>"
       "<p><b>Suave:</b> lo bueno es no partir rápido ni pasar tu pulso suave: el que pide tu plan o, si la salida no es de un plan, "
       "el que Pulsar calcula con tu pulso de umbral. "
       "<b>Carrera:</b> ir parejo y, si puedes, cerrar más rápido. <b>Series o umbral:</b> los tramos rápidos son el trabajo; los lentos, "
       "recuperación; si la sesión es de tu plan, cada serie se compara con el ritmo que pedía. <b>Libre:</b> cuánto avanzas por cada latido, comparado contigo.</p>"
       "<p><b>Tu técnica</b> (cadencia, zancada, contacto con el suelo y rebote) se compara solo contigo: no hay un número ideal para todos.</p>"
       "<p><b>Caminar o parar</b> no cuenta como error.</p>"
       "<p><b>El clima</b> es la temperatura del aire donde partiste, a esa hora (Open-Meteo.com). Desde los 15 °C, el calor te frena al mismo pulso; se compara con cómo sueles correr.</p>"
       "<p>Son reglas de entrenamiento para orientarte, no un diagnóstico.</p></details>")


def card(a: Analysis, runs: Sequence[Run] | None = None, numbers: Callable[[entreno.Review], str] | None = None, drawing: Callable[[Run], str] | None = None) -> str:
    """La ventana «Por km» de Correr. ``numbers``: cómo se muestran las zonas y los números sueltos de una salida (dashboard.py); ``drawing``: su
    dibujo (curva.py)."""
    found = recent(a) if runs is None else list(runs)
    if not found:
        return ""
    today = a.today.date
    nav = ("<div class='wk-nav' data-km-nav hidden><button type='button' class='db-btn' data-km-step='1' aria-label='Salida anterior'>‹</button>"
           "<button type='button' class='db-btn' data-km-step='-1' aria-label='Salida siguiente' disabled>›</button></div>" if len(found) > 1 else "")
    chips = "".join(f"<button type='button' class='g-{r.level}' data-km-go='{i}' aria-pressed='{'false' if i else 'true'}' aria-label='{_esc(_label(r, today))}'>"
                    f"<b>{'Hoy' if r.day == today else fmt_short(r.day, today)}</b><small><i></i>{fmt(r.km, 0 if r.km >= 9.95 else 1)} km</small></button>"
                    for i, r in reversed(list(enumerate(found))))  # como en los gráficos y las flechas: lo nuevo, a la derecha
    pick = f"<div class='km-chips' role='group' aria-label='Elige una salida' data-km-chips hidden>{chips}</div>" if len(found) > 1 else ""
    return (f"<section class='card race-card km-card' aria-labelledby='km-titulo'><div class='wk-head'><div><h3 id='km-titulo'>Tus salidas, a fondo</h3>"
            f"<p class='sub muted' data-km-title aria-live='polite'>{_esc(_label(found[0], today))}</p></div>{nav}</div>{pick}"
            + "".join(_panel(r, i, today, [o for o in found if o is not r], numbers, drawing) for i, r in enumerate(found)) + HOW + "</section>")


def teaser(a: Analysis, runs: Sequence[Run] | None = None) -> str:
    """Un renglón en la primera ventana de Correr: tu última salida, si es reciente, en colores. Al tocarlo se abre entera ahí mismo, y al tocar
    otra vez el círculo se cierra (graficos.js). Si una salida
    anterior dejó algo que mirar, no se pierde al salir de nuevo: queda en otro renglón."""
    found = recent(a) if runs is None else list(runs)
    fresh = [(i, r) for i, r in enumerate(found) if (a.today.date - r.day).days <= RECENT_DAYS]
    if not fresh:
        return ""

    def line(i: int, r: Run, said: str) -> str:
        return (f"<button type='button' class='card race-card km-teaser' data-km-open='{i}' aria-expanded='false'>{_ring(r, str(r.good), 'span')}"
                f"<span><b>{_esc(r.headline)}</b><small>{_esc(_label(r, a.today.date))}<br>{said}</small></span></button>")

    r = found[0]
    pending = next(((i, o) for i, o in fresh[1:] if o.level != "bien"), None)
    return (line(0, r, f"{r.good} {'bueno' if r.good == 1 else 'buenos'} de {len(r.kms)} km")
            + (line(*pending, "Ver por qué") if pending else ""))
