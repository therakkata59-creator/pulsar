# Escrito por Matías Hernán
"""Cómo te salió cada sesión de tu plan de carrera, contra lo que pedía.

* Con tramos rápidos (umbral, series, ritmo de carrera, cambios): se buscan en la grabación del reloj tus mejores tramos de la misma
  duración que pedía el plan, sin que se pisen, y se compara su ritmo (sin los cerros) con el pedido. No importa si apretaste el botón
  de vuelta ni si los hiciste con el entrenamiento cargado en el reloj.
* Suaves y largas: cuánto tiempo pasaste sobre tu pulso suave y si, con el mismo pulso, fuiste más rápido o más lento que tu nivel.

El resultado es una palabra (mejor, cumplida, costo, corta o fuerte) y lo que vale para el plan: ajustes.py junta las últimas sesiones
para decidir si conviene mover los ritmos. En la cinta el ritmo del reloj no es confiable: la sesión cuenta, pero no se juzga.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import efficiency, insights
from .analysis import ActivityMetrics
from .formats import fmt

BETTER, WORSE = 1.005, 0.985  # cuánto hay que salirse del rango pedido para que cuente como mejor o peor: menos que eso es el GPS
REP_OK = 0.955  # un tramo está hecho si llegó al menos a esta parte del ritmo pedido
ENOUGH = 0.7  # de los tramos (o de los kilómetros) para no contarla como corta
EASY_OVER, EASY_BEATS = 0.30, 3  # parte del tiempo sobre tu pulso suave, con unos latidos de margen
EF_BETTER, EF_WORSE = 1.03, 0.96
THRESHOLD_BEATS = 5  # si para ir más rápido tu pulso se fue de largo, no es que estés mejor
STEP_S = 2.0
MIN_COVER = 0.8
WALKING = 2.0  # m/s

WORDS = {"mejor": "Mejor", "cumplida": "Hecha", "costo": "Costó", "corta": "Corta", "fuerte": "Muy fuerte"}


@dataclass(frozen=True)
class Check:
    level: str  # mejor | cumplida | costo | corta | fuerte
    text: str
    ratio: float | None = None  # tu ritmo contra el pedido (1,02 = 2% más rápido); None si no se midió
    paces: tuple[float, ...] = ()  # m/s de cada tramo, en orden
    asked: tuple[float, float] | None = None  # m/s: el rango pedido

    @property
    def word(self) -> str:
        return WORDS[self.level]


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


def best_parts(track: Track, seconds: Sequence[float]) -> list[tuple[int, float, float | None]] | None:
    """Tus mejores tramos de esas duraciones, sin que se pisen: (dónde parte, m/s, pulso al final), en orden."""
    grid = _grid(track)
    if grid is None:
        return None
    metres, beats = grid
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
            break
        i, gain = best
        for k in range(i, i + size):
            taken[k] = True
        last = [b for b in beats[i + size - max(size // 3, 1):i + size] if b]
        found.append((i, gain / (size * STEP_S), sum(last) / len(last) if last else None))
    return sorted(found)


def _pace(v: float) -> str:
    return insights.pace(v).removesuffix(" min/km")


def check(kind: str, km: float, steps: Sequence[Mapping[str, Any]], run: ActivityMetrics, track: Track, *, easy_top: float, threshold: float,
          level: float | None) -> Check:
    """Cómo salió una sesión. ``level``: tu eficiencia del día anterior, para saber si corriste mejor o peor que tu nivel."""
    done = (run.distance_m or 0.0) / 1000
    short = kind != "caminata" and done < km * ENOUGH
    outdoor = run.type_key in efficiency.EFFICIENCY_TYPES
    parts = fast_parts(steps) if outdoor else []
    if parts and track:
        found = best_parts(track, [p[0] for p in parts])
        if found:
            return _fast(kind, parts, found, threshold)
    if short:
        return Check("corta", f"Corriste {fmt(done)} de los {fmt(km, 0 if km % 1 == 0 else 1)} km.")
    if kind in ("umbral", "series", "ritmo", "cambios"):
        return Check("cumplida", "La hiciste. En la cinta el ritmo del reloj no es exacto, así que no lo comparo." if not outdoor else "La hiciste.")
    return _easy(run, track, easy_top, level)


def _fast(kind: str, parts: Sequence[tuple[float, float, float]], found: Sequence[tuple[int, float, float | None]], threshold: float) -> Check:
    low, high = min(p[1] for p in parts), max(p[2] for p in parts)
    asked = sum((p[1] + p[2]) / 2 * p[0] for p in parts) / sum(p[0] for p in parts)
    speeds = [v for _, v, _ in found]
    good = [v for v in speeds if v >= low * REP_OK]
    ratio = sum(speeds) / len(speeds) / asked
    said = f"pedía entre {_pace(high)} y {_pace(low)}"
    if len(good) < len(parts) * ENOUGH:
        what = f"{len(good)} de {len(parts)} tramos a ritmo" if len(parts) > 1 else "El tramo a ritmo no llegó a lo pedido"
        return Check("corta", f"{what}: {said} por km.", ratio, tuple(speeds), (low, high))
    mine = _pace(sum(speeds) / len(speeds))
    beats = [b for _, _, b in found if b]
    hot = kind == "umbral" and bool(beats) and sum(beats) / len(beats) > threshold + THRESHOLD_BEATS
    speed = sum(speeds) / len(speeds)
    better = speed >= high * BETTER
    if better and not hot:
        return Check("mejor", f"Fuiste a {mine} por km y {said}: te quedó corta.", ratio, tuple(speeds), (low, high))
    if better:
        return Check("fuerte", f"Fuiste a {mine} por km y {said}, pero con el pulso muy alto: en umbral sirve más quedarse en el ritmo.", None, tuple(speeds), (low, high))
    if speed <= low * WORSE:
        return Check("costo", f"Fuiste a {mine} por km y {said}.", ratio, tuple(speeds), (low, high))
    return Check("cumplida", f"Fuiste a {mine} por km{', justo lo pedido' if low <= speed <= high else ', apenas más rápido' if speed > high else ', apenas más lento'}: {said}.", ratio, tuple(speeds), (low, high))


def _easy(run: ActivityMetrics, track: Track, top: float, level: float | None) -> Check:
    over = timed = 0.0
    for (t0, hr, v, _), (t1, *_rest) in zip(track, track[1:]):
        if t0 is None or t1 is None or not hr or t1 - t0 > efficiency.MAX_GAP_S:
            continue
        timed += t1 - t0
        over += t1 - t0 if hr > top + EASY_BEATS else 0.0
    if timed > 300 and over / timed > EASY_OVER:
        return Check("fuerte", f"El {fmt(over / timed * 100, 0)}% del tiempo fue sobre tu pulso suave ({fmt(top, 0)}). Más lento te sirve más: llegas entero a la próxima.")
    change = run.ef_adj / level if run.ef_adj and level else None
    if change is not None and change >= EF_BETTER:
        return Check("mejor", f"Con el mismo pulso fuiste un {fmt((change - 1) * 100, 0)}% más rápido que tu nivel.")
    if change is not None and change <= EF_WORSE:
        return Check("costo", f"Con el mismo pulso fuiste un {fmt((1 - change) * 100, 0)}% más lento que tu nivel. Puede ser el calor, los cerros o cansancio.")
    return Check("cumplida", "Suave, como tocaba.")
