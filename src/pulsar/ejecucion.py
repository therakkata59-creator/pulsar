# Escrito por Matías Hernán
"""Cómo te salió cada sesión de tu plan de carrera, contra lo que pedía.

* Con tramos rápidos (umbral, series, ritmo de carrera, cambios): se buscan en la grabación del reloj tus mejores tramos de la misma
  duración que pedía el plan, sin que se pisen, y se compara su ritmo (sin los cerros) con el pedido. No importa si apretaste el botón
  de vuelta ni si los hiciste con el entrenamiento cargado en el reloj. Un pedazo del calentamiento no cuenta como tramo: si paraste antes,
  se dice cuántos faltaron (``reps``) y qué falló (``story``). Qué hacer con eso lo dice leccion.py.
* Suaves y largas: cuánto tiempo pasaste sobre tu pulso suave y si, con el mismo pulso, fuiste más rápido o más lento que en tus salidas parecidas
  (insights.ease): hacer lo que pedía tu plan nunca «costó» solo porque una larga siempre termina con el pulso más alto.

El resultado es una palabra (mejor, cumplida, costo, corta o fuerte) y lo que vale para el plan: ajustes.py junta las últimas sesiones
para decidir si conviene mover los ritmos. En la cinta el ritmo del reloj no es confiable: la sesión cuenta, pero no se juzga.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import median
from typing import Any

from . import efficiency, insights
from .analysis import ActivityMetrics
from .formats import fmt, join_words

BETTER, WORSE = 1.005, 0.985  # cuánto hay que salirse del rango pedido para que cuente como mejor o peor: menos que eso es el GPS
REP_OK = 0.955  # un tramo está hecho si llegó al menos a esta parte del ritmo pedido
ENOUGH = 0.7  # de los tramos (o de los kilómetros) para no contarla como corta
ON_PACE, RUSHED = 0.99, 1.015  # a ritmo: desde un 1% bajo el rango (el GPS); más de un 1,5% sobre él ya es apurarse
NEAR_LATER, NEAR_WARM = 0.4, 0.75  # 0: tu trote de ese día; 1: lo pedido. Desde dónde un tramo se cuenta como hecho, y dentro del calentamiento
WALK_SPEED = 1.9  # m/s: más lento que esto es caminar
LONG_PART_S = 480  # un tramo de 8 minutos o más se mira también por tercios: así se ve si se te fue al final
EASY_OVER, EASY_BEATS = 0.30, 3  # parte del tiempo sobre tu pulso suave, con unos latidos de margen
THRESHOLD_BEATS = 5  # si para ir más rápido tu pulso se fue de largo, no es que estés mejor
STEP_S = 2.0
MIN_COVER = 0.8

WORDS = {"mejor": "Mejor", "cumplida": "Hecha", "costo": "Costó", "corta": "Corta", "fuerte": "Muy fuerte"}
CARED = "cuidado"  # la historia de una sesión que hiciste más suave porque ese día tu cuerpo lo pedía


@dataclass(frozen=True)
class Rep:
    """Un tramo a ritmo de la sesión."""

    speed: float | None  # m/s; None si no lo hiciste
    state: str  # ritmo | rapida | cerca | lenta | falta
    seconds: float  # lo que debía durar
    asked: tuple[float, float]  # m/s: entre qué y qué lo pedía
    span: tuple[float, float] = (0.0, 0.0)  # qué parte de la salida ocupó, de 0 a 1
    thirds: tuple[float, ...] = ()  # m/s al principio, al medio y al final, si es largo
    at: tuple[int, int] = (0, 0)  # entre qué pasos de STEP_S de la grabación cayó


@dataclass(frozen=True)
class Stretch:
    """Un pedazo de lo que corriste, en orden: con eso se dibuja la huella de la sesión (huella.py)."""

    kind: str  # antes | tramo | entre | despues
    seconds: float
    speed: float  # m/s, sin los cerros
    rep: int = -1  # qué tramo de los pedidos es
    walked: bool = False  # casi todo caminando o sin avanzar
    beats: tuple[float, ...] = ()  # tu pulso, de principio a fin, en partes iguales
    peak: float | None = None  # lo más alto que llegó
    rested: float | None = None  # y lo más bajo


@dataclass(frozen=True)
class Check:
    level: str  # mejor | cumplida | costo | corta | fuerte
    text: str
    ratio: float | None = None  # tu ritmo contra el pedido (1,02 = 2% más rápido); None si no se midió
    paces: tuple[float, ...] = ()  # m/s de cada tramo, en orden
    asked: tuple[float, float] | None = None  # m/s: el rango pedido
    reps: tuple[Rep, ...] = ()  # cada tramo que pedía, hecho o no
    story: str = ""  # qué falló (``story``)
    trail: tuple[Stretch, ...] = ()  # la sesión entera, pedazo a pedazo
    heat: float = 0.0  # qué parte de tu velocidad se llevó el calor, más allá del que ya es normal para ti (clima.py)

    @property
    def fair(self) -> float | None:
        """Tu ritmo contra el pedido, sin contar ese calor."""
        return self.ratio / (1 - self.heat) if self.ratio else None

    @property
    def excused(self) -> bool:
        """¿No llegaste, pero con ese calor de menos sí habrías llegado? Entonces el ritmo pedido estaba bien. La sesión sigue sin salir."""
        if not self.heat or not self.asked or self.level not in ("costo", "corta") or self.story in ("apuro", "ninguna"):
            return False
        cool, low = [v / (1 - self.heat) for v in self.paces], self.asked[0]
        return sum(v >= low * REP_OK for v in cool) >= len(self.reps) * ENOUGH and sum(cool) / len(cool) > low * WORSE

    @property
    def missing(self) -> int:
        """Los tramos que no hiciste."""
        return sum(r.speed is None for r in self.reps)

    @property
    def word(self) -> str:
        return "Más suave" if self.story == CARED else "Incompleta" if self.missing else WORDS[self.level]


def cared() -> Check:
    """Esa mañana Pulsar pedía bajar y bajaste: se cumplió, aunque no sea lo que decía el plan."""
    return Check("cumplida", "Ese día tu cuerpo pedía bajar y le hiciste caso: era lo que tocaba.", story=CARED)


Track = Sequence[tuple[float | None, float | None, float | None, float | None]]  # (segundo, pulso, velocidad, velocidad sin cerros)


def fast_parts(steps: Sequence[Mapping[str, Any]]) -> list[tuple[float, float, float]]:
    """Los tramos a ritmo de una sesión: (segundos, velocidad mínima, máxima)."""
    flat = [q for p in steps for q in (p["pasos"] * p["x"] if "x" in p else [p])]
    return [(p.get("s") or p["m"] / (sum(p["v"]) / 2), p["v"][0], p["v"][1]) for p in flat if "v" in p]


def _grid(track: Track) -> tuple[list[float], list[float | None]] | None:
    """(metros acumulados sin los cerros, pulso) cada STEP_S segundos. None si la grabación viene con muchos hoyos."""
    points = [(t, hr, gap if gap is not None else v) for t, hr, v, gap in track if t is not None]
    points = [(t, hr, v) for t, hr, v in points if v is not None]
    if len(points) < 30 or points[-1][0] <= points[0][0]:
        return None
    metres, beats = [0.0], [points[0][1]]
    i, t, end, covered = 0, points[0][0], points[-1][0], 0.0
    while t < end:
        t += STEP_S
        while i + 1 < len(points) and points[i + 1][0] <= t:
            i += 1
        known = t - points[i][0] <= efficiency.MAX_GAP_S
        covered += STEP_S if known else 0.0
        metres.append(metres[-1] + (min(points[i][2], 8.0) * STEP_S if known else 0.0))
        beats.append(points[i][1])
    return (metres, beats) if covered >= MIN_COVER * (end - points[0][0]) else None


@dataclass(frozen=True)
class _Window:
    """Un tramo de la grabación: dónde parte y cuánto dura (en pasos de STEP_S), a qué velocidad y con qué pulso al final."""

    at: int
    size: int
    speed: float
    beat: float | None


def _windows(metres: Sequence[float], beats: Sequence[float | None], seconds: Sequence[float]) -> list[tuple[float, _Window]]:
    """Tus mejores tramos de esas duraciones, sin que se pisen: (duración pedida, tramo)."""
    taken = [False] * len(metres)
    found = []
    for s in sorted(seconds, reverse=True):
        size = max(round(s / STEP_S), 1)
        best = None
        for i in range(0, len(metres) - size):
            if taken[i] or taken[i + size - 1]:
                continue
            gain = metres[i + size] - metres[i]
            if (best is None or gain > best[1]) and not any(taken[i:i + size:5]):
                best = (i, gain)
        if best is None:
            continue
        i, gain = best
        for k in range(i, i + size):
            taken[k] = True
        last = [x for x in beats[i + size - max(size // 3, 1):i + size] if x]
        found.append((s, _Window(i, size, gain / (size * STEP_S), sum(last) / len(last) if last else None)))
    return found


def _warm(steps: Sequence[Mapping[str, Any]], metres: Sequence[float]) -> int:
    """Hasta dónde llega el calentamiento que pedía la sesión, en pasos de STEP_S. 0: partía directo a ritmo."""
    flat = [q for p in steps for q in (p["pasos"] * p["x"] if "x" in p else [p])]
    before = flat[:next((i for i, p in enumerate(flat) if "v" in p), 0)]
    at = min(round(sum(p.get("s") or 0 for p in before) / STEP_S), len(metres) - 1)
    far = metres[at] + sum(0 if p.get("s") else p.get("m") or 0 for p in before)
    while at < len(metres) - 1 and metres[at] < far:
        at += 1
    return at


def _easy_speed(metres: Sequence[float], windows: Sequence[_Window], low: float) -> float:
    """A qué velocidad ibas fuera de los tramos rápidos, sin contar lo caminado: contra esto se nota si un tramo fue a ritmo."""
    inside = [False] * len(metres)
    for w in windows:
        inside[w.at:w.at + w.size] = [True] * w.size
    half_minute = round(30 / STEP_S)
    out = [(metres[i + half_minute] - metres[i]) / 30 for i in range(0, len(metres) - half_minute, half_minute) if not any(inside[i:i + half_minute])]
    jog = [v for v in out if v >= WALK_SPEED]
    return min(median(jog) if len(jog) >= 3 else low * 0.8, low * 0.9)


def _from_start(metres: Sequence[float], beats: Sequence[float | None], w: _Window, low: float) -> _Window:
    """Un tramo largo, contado desde que tomaste el ritmo: si se te fue a la mitad, el mejor tramo toma un pedazo del calentamiento en vez del final."""
    step, last = round(120 / STEP_S), len(metres) - 1 - w.size

    def fast(i: int, size: int) -> bool:
        return (metres[i + size] - metres[i]) / (size * STEP_S) >= low * REP_OK

    if w.size < 3 * step or fast(w.at, w.size // 3):
        return w
    at = next((i for i in range(w.at, min(w.at + w.size - step, last + 1)) if fast(i, step)), None)
    return w if at is None else _Window(at, w.size, (metres[at + w.size] - metres[at]) / (w.size * STEP_S), w.beat)


def _covered(metres: Sequence[float], w: _Window, length: float) -> _Window:
    """Un tramo que se pide en metros termina al completarlos: si fuiste más rápido de lo pedido, el resto de la ventana ya es trote."""
    end, best = w.at + w.size, w
    j = w.at
    for i in range(w.at, end):
        while j < end and metres[j] - metres[i] < length:
            j += 1
        if metres[j] - metres[i] < length:
            break
        if j - i < best.size:
            best = _Window(i, j - i, (metres[j] - metres[i]) / ((j - i) * STEP_S), w.beat)
    return best


def state(v: float, low: float, high: float) -> str:
    return "rapida" if v > high * RUSHED else "ritmo" if v >= low * ON_PACE else "cerca" if v >= low * REP_OK else "lenta"


def reps(steps: Sequence[Mapping[str, Any]], track: Track) -> tuple[tuple[Rep, ...], list[float], list[float], list[float | None]] | None:
    """Cada tramo a ritmo que pedía la sesión, en orden, con lo que hiciste, el pulso al final de cada uno, y los metros acumulados y el pulso
    de toda la grabación. None si no hay con qué medir.

    Buscar los mejores tramos siempre encuentra algo, aunque pares antes: el calentamiento o el trote del final. Por eso cada uno cuenta solo si se
    acerca más al ritmo pedido que a tu trote de ese día; dentro del calentamiento se pide bastante más. Lo que falta, se dice que faltó."""
    grid, parts = _grid(track), fast_parts(steps)
    if grid is None or not parts:
        return None
    metres, beats = grid
    total = metres[-1] or 1.0
    found = _windows(metres, beats, [p[0] for p in parts])
    if len(parts) == 1 and found and parts[0][0] >= LONG_PART_S:
        found = [(s, _from_start(metres, beats, w, parts[0][1])) for s, w in found]
    lengths = {p["m"] / (sum(p["v"]) / 2): p["m"] for x in steps for p in (x["pasos"] if "x" in x else [x]) if "v" in p and not p.get("s")}
    found = [(s, _covered(metres, w, lengths[s]) if s in lengths else w) for s, w in found]
    warm, easy = _warm(steps, metres), _easy_speed(metres, [w for _, w in found], min(p[1] for p in parts))
    out, pulses = [], []
    for each in dict.fromkeys(p[0] for p in parts):
        asked = [i for i, p in enumerate(parts) if p[0] == each]
        low = min(parts[i][1] for i in asked)

        def thirds(w: _Window) -> tuple[float, ...]:
            third = w.size // 3
            return tuple((metres[w.at + (k + 1) * third] - metres[w.at + k * third]) / (third * STEP_S) for k in range(3)) if each >= LONG_PART_S else ()

        def counts(w: _Window) -> bool:
            if max([w.speed, *thirds(w)]) >= low * REP_OK:
                return True
            near = (w.speed - easy) / (low - easy)
            return near >= (NEAR_WARM if w.at + w.size <= warm + w.size / 2 else NEAR_LATER)

        mine = sorted((w for s, w in found if s == each and counts(w)), key=lambda w: w.at)
        for n, i in enumerate(asked):
            seconds, bottom, top = parts[i]
            if n < len(mine):
                w = mine[n]
                out.append((i, Rep(w.speed, state(w.speed, bottom, top), seconds, (bottom, top), (metres[w.at] / total, metres[w.at + w.size] / total), thirds(w), (w.at, w.at + w.size))))
                pulses += [w.beat] if w.beat else []
            else:
                out.append((i, Rep(None, "falta", seconds, (bottom, top))))
    return tuple(r for _, r in sorted(out, key=lambda x: x[0])), pulses, metres, beats


PIECE_M, PIECE_S = 1000.0, 20  # el trote largo se corta por kilómetro; un pedazo más corto que esto no se dibuja
BEAT_S, MOST_BEATS = 30, 12  # cada cuánto va un punto del pulso, y cuántos por pedazo a lo más


def trail(found: Sequence[Rep], metres: Sequence[float], beats: Sequence[float | None] = ()) -> tuple[Stretch, ...]:
    """Lo que corriste de principio a fin: cada tramo a ritmo y lo que hubo antes, entremedio y después."""
    out: list[Stretch] = []

    def pulse(a: int, b: int) -> dict[str, Any]:
        n = min(max(round((b - a) * STEP_S / BEAT_S), 1), MOST_BEATS)
        n = 3 * math.ceil(n / 3) if (b - a) * STEP_S >= LONG_PART_S else n  # un tramo largo se mira por tercios
        cuts = [a + round((b - a) * k / n) for k in range(n + 1)]
        parts = [[x for x in beats[i:j] if x] for i, j in zip(cuts, cuts[1:])]
        known = [x for part in parts for x in part]
        return {"beats": tuple(sum(p) / len(p) for p in parts), "peak": max(known), "rested": min(known)} if all(parts) else {}

    def easy(kind: str, a: int, b: int) -> None:
        cuts = [a]
        for i in range(a + 1, b) if kind != "entre" else ():  # el calentamiento y la vuelta a la calma, kilómetro a kilómetro
            if metres[i] - metres[cuts[-1]] >= PIECE_M and metres[b] - metres[i] >= PIECE_M * 0.4:
                cuts.append(i)
        for i, j in zip(cuts, [*cuts[1:], b]):
            seconds = (j - i) * STEP_S
            if seconds >= PIECE_S:
                speed = (metres[j] - metres[i]) / seconds
                out.append(Stretch(kind, seconds, speed, walked=speed < WALK_SPEED, **pulse(i, j)))

    done = sorted(((r.at, n, r) for n, r in enumerate(found) if r.speed), key=lambda x: x[0])
    here, last = 0, len(metres) - 1
    for k, ((a, b), n, r) in enumerate(done):
        easy("entre" if k else "antes", here, max(a, here))
        out.append(Stretch("tramo", (b - a) * STEP_S, r.speed or 0.0, n, **pulse(a, b)))
        here = b
    easy("despues" if done else "antes", min(here, last), last)
    return tuple(out)


def _pace(v: float) -> str:
    return insights.pace(v).removesuffix(" min/km")


def check(kind: str, km: float, steps: Sequence[Mapping[str, Any]], run: ActivityMetrics, track: Track, *, easy_top: float, threshold: float,
          ease: insights.Ease | None = None) -> Check:
    """Cómo salió una sesión. ``ease``: si te costó más o menos que tus salidas parecidas."""
    done = (run.distance_m or 0.0) / 1000
    short = kind != "caminata" and done < km * ENOUGH
    outdoor = run.type_key in efficiency.EFFICIENCY_TYPES
    if outdoor and track and (found := reps(steps, track)):
        return replace(_fast(kind, found[0], found[1], threshold), trail=trail(found[0], found[2], found[3]))
    if short:
        return Check("corta", f"Corriste {fmt(done)} de los {fmt(km, 0 if km % 1 == 0 else 1)} km.")
    if kind in ("umbral", "series", "ritmo", "cambios"):
        return Check("cumplida", "La hiciste. En la cinta el ritmo del reloj no es exacto, así que no lo comparo." if not outdoor else "La hiciste.")
    return _easy(run, track, easy_top, ease)


def story(found: Sequence[Rep]) -> str:
    """Qué falló en los tramos a ritmo: ninguna (no los hiciste) | apuro (más rápido de lo pedido y después no alcanzó) | final (partiste a ritmo y se te
    fue) | faltaron (a ritmo, pero no todos) | lento (no llegaste al ritmo desde el principio). "" si salió."""
    done = [r for r in found if r.speed]
    if not done:
        return "ninguna"
    missing = len(done) < len(found)
    alone = len(found) == 1 and bool(done[0].thirds)
    states = [state(v, *done[0].asked) for v in done[0].thirds] if alone else [r.state for r in done]
    speeds = done[0].thirds if alone else tuple((r.speed or 0) / sum(r.asked) for r in done)
    slow = [i for i, s in enumerate(states) if s in ("cerca", "lenta")]
    if not missing and "lenta" not in states and len(slow) * 2 <= len(states):
        return ""
    rushed = next((i for i, s in enumerate(states) if s == "rapida"), None)
    if rushed is not None and (missing or any(i > rushed for i in slow)):
        return "apuro"
    began = states[0] not in ("lenta", "cerca") or alone and states[1] in ("ritmo", "rapida")  # el primer tercio puede traer un pedazo del calentamiento
    if began and slow and speeds[-1] < speeds[0]:
        return "final"
    return "faltaron" if missing and not slow else "lento"


def _fast(kind: str, found: tuple[Rep, ...], beats: Sequence[float], threshold: float) -> Check:
    low, high = min(r.asked[0] for r in found), max(r.asked[1] for r in found)
    done = [r for r in found if r.speed]
    said, count = f"pedía entre {_pace(high)} y {_pace(low)}", len(found)
    if not done:
        what = "los tramos rápidos" if count > 1 else "el tramo rápido"
        return Check("corta", f"No se ve{'n' if count > 1 else ''} {what} en lo que grabó tu reloj: {said} por km.", None, (), (low, high), found, "ninguna")
    speeds = tuple(r.speed or 0.0 for r in done)
    asked = sum(sum(r.asked) / 2 * r.seconds for r in done) / sum(r.seconds for r in done)
    speed = sum(speeds) / len(speeds)
    ratio, mine, missing, told = speed / asked, _pace(speed), count - len(done), story(found)

    def level(name: str, text: str, measured: float | None = ratio) -> Check:
        return Check(name, text, measured, speeds, (low, high), found, (told or "lento") if name in ("corta", "costo") or missing else "")

    if sum(r.speed >= low * REP_OK for r in done if r.speed) < count * ENOUGH:
        if count == 1:
            return level("corta", f"Fuiste a {mine} por km: {said}." + (" Partiste a ritmo y después se te fue." if told in ("final", "apuro") else ""))
        each = join_words([_pace(v) for v in speeds])
        return level("corta", (f"Hiciste {len(done)} de {count}: {each}. " if missing else f"Fuiste a {each}. ") + f"{said[:1].upper()}{said[1:]} por km.")
    if speed <= low * WORSE:
        return level("costo", f"{f'Hiciste {len(done)} de {count}, ' if missing else 'Fuiste '}a {mine} por km: {said}.")
    if missing:  # aunque las que hiciste salieran rápidas: no la terminaste
        return level("cumplida", f"Hiciste {len(done)} de {count}, a {mine} por km: {said}.")
    hot = kind == "umbral" and bool(beats) and sum(beats) / len(beats) > threshold + THRESHOLD_BEATS
    better = speed >= high * BETTER
    if better and not hot:
        return level("mejor", f"Fuiste a {mine} por km y {said}: te quedó corta.")
    if better:
        return level("fuerte", f"Fuiste a {mine} por km y {said}, pero con el pulso muy alto: en umbral sirve más quedarse en el ritmo.", None)
    return level("cumplida", f"Fuiste a {mine} por km{', justo lo pedido' if low <= speed <= high else ', apenas más rápido' if speed > high else ', apenas más lento'}: {said}.")


def _easy(run: ActivityMetrics, track: Track, top: float, ease: insights.Ease | None) -> Check:
    over = timed = 0.0
    for (t0, hr, v, _), (t1, *_rest) in zip(track, track[1:]):
        if t0 is None or t1 is None or not hr or t1 - t0 > efficiency.MAX_GAP_S:
            continue
        timed += t1 - t0
        over += t1 - t0 if hr > top + EASY_BEATS else 0.0
    if timed > 300 and over / timed > EASY_OVER:
        return Check("fuerte", f"El {fmt(over / timed * 100, 0)}% del tiempo fue sobre tu pulso suave ({fmt(top, 0)}). Más lento te sirve más: llegas con piernas a la próxima.")
    if ease is not None and ease.way == "mejor":
        return Check("mejor", f"Con el mismo pulso fuiste {ease.said}{', descontando el calor' if run.heat >= 0.01 else ''}.")
    if ease is not None and ease.way == "peor":
        return Check("costo", f"Con el mismo pulso fuiste {ease.said}"
                     + (", y eso ya sin contar el calor. Pueden ser los cerros o cansancio." if run.heat >= 0.01 else ". Pueden ser los cerros o cansancio." if run.weather else
                        ". Puede ser el calor, los cerros o cansancio."))
    return Check("cumplida", "Suave, como tocaba.")
