# Escrito por Matías Hernán
"""Cuánto te recuperas cada día: la mayor parte, durmiendo.

El modelo de siempre baja tu Fatiga lo mismo todos los días. Aquí ese descanso se reparte: un 60% llega con la noche y un 40%, de a
poco, en las horas que estás despierto. Y la noche no vale siempre igual: si dormiste más o mejor que de costumbre, tu Fatiga baja más
rápido; si dormiste poco o mal, más lento (de la mitad a una vez y media). Se compara contigo, no con 8 horas: en tu noche normal da
exactamente lo mismo que el modelo de siempre, así que a la larga tus números no cambian de escala.

Que dormir mal empeora el rendimiento del día siguiente está bien medido (Craven y cols., 2022); cuánto pesa en estos números es un
ajuste propio de Pulsar. No se usa la Body Battery de Garmin: en los datos con que se revisó repetía el sueño (correlación de 0,62 a
0,70 con su puntaje) y ya incluye lo que entrenaste, que aquí se cuenta aparte.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import median
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .analysis import Analysis, Wellness

NIGHT, AWAKE = 0.6, 0.4  # cuánto del descanso del día llega durmiendo y cuánto despierto
SWING = 0.5  # una noche muy buena o muy mala recupera hasta la mitad más o menos que la tuya de siempre
HOURS, POINTS = 2.5, 30.0  # dormir 2 horas y media más (o 30 puntos más) que de costumbre ya es el máximo
BASE_NIGHTS, MIN_NIGHTS = 30, 10
USUAL_WAKE, EARLIEST, LATEST = 8.0, 4.0, 14.0


@dataclass(frozen=True)
class Rest:
    """El descanso de un día, hasta la hora en que se mira."""

    arrived: bool  # ya está el sueño de esa noche
    rate: float  # lo que valió la noche: 1 es la tuya de siempre
    night: float  # parte del descanso del día que ya llegó durmiendo (hasta NIGHT)
    awake: float  # y despierto (hasta AWAKE)
    hours: float | None = None
    score: float | None = None
    usual_hours: float | None = None

    @property
    def passed(self) -> float:
        """Qué parte del día de descanso ya pasó, para lo que no depende de cómo dormiste."""
        return self.night + self.awake

    @property
    def total(self) -> float:
        """Cuánto descansaste de verdad: 1 es un día completo normal."""
        return self.night * self.rate + self.awake


def _clip(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def _quality(records: Mapping[str, Wellness], day: date) -> tuple[float, float | None]:
    """(cuánto valió esa noche, tus horas de siempre). 1 si no hay con qué comparar."""
    tonight = records.get(day.isoformat())
    if tonight is None or tonight.sleep_h is None:
        return 1.0, None
    before = [w for k in range(1, BASE_NIGHTS + 1) if (w := records.get((day - timedelta(days=k)).isoformat()))]
    hours, scores = [w.sleep_h for w in before if w.sleep_h], [w.sleep_score for w in before if w.sleep_score is not None]
    if len(hours) < MIN_NIGHTS:
        return 1.0, None
    usual = median(hours)
    parts = [_clip((tonight.sleep_h - usual) / HOURS, -1, 1)]
    if tonight.sleep_score is not None and len(scores) >= MIN_NIGHTS:
        parts.append(_clip((tonight.sleep_score - median(scores)) / POINTS, -1, 1))
    return 1 + SWING * sum(parts) / len(parts), usual


def whole_day(records: Mapping[str, Wellness], day: date) -> float:
    """El descanso de un día que ya terminó."""
    return NIGHT * _quality(records, day)[0] + AWAKE


def until(records: Mapping[str, Wellness], day: date, hour: float) -> Rest:
    """El descanso de hoy hasta esa hora (0 a 24). Mientras no llega tu sueño, la noche se cuenta como una normal, hora a hora."""
    hour, found = _clip(hour, 0.0, 24.0), records.get(day.isoformat())
    if found is None or found.sleep_h is None or not hour:
        return Rest(False, 1.0, NIGHT * min(hour / USUAL_WAKE, 1.0), AWAKE * max(hour - USUAL_WAKE, 0.0) / (24 - USUAL_WAKE))
    rate, usual = _quality(records, day)
    wake = _clip(found.wake_h if found.wake_h is not None else USUAL_WAKE, EARLIEST, LATEST)
    return Rest(True, rate, NIGHT, AWAKE * max(hour - wake, 0.0) / (24 - wake), found.sleep_h, found.sleep_score, usual)


# ------------------------------------------------------------------ qué movió tu Frescura hoy


@dataclass(frozen=True)
class Part:
    key: str  # ayer | noche | dia | entrenar | ahora
    label: str
    value: float
    detail: str = ""


def _hours(h: float) -> str:
    whole, minutes = divmod(round(h * 60), 60)
    return f"{whole} h {minutes:02d}"


def story(a: Analysis) -> list[Part]:
    """De dónde sale tu Frescura de hoy, paso a paso: cómo cerraste ayer, lo que hizo la noche, el descanso del día y lo que entrenaste.
    Los pasos suman exactamente el número de la tarjeta."""
    from . import load  # analysis importa este módulo

    rest, today = a.rest, a.today
    if rest is None or len(a.days) < 2:
        return []
    last = a.days[-2]

    def gain(share: float, rate: float = 1.0) -> float:
        return share * (last.atl * rate / load.ATL_DAYS - last.ctl / load.CTL_DAYS)

    if rest.arrived:
        against = ""
        if rest.usual_hours:
            word = "mejor que tu noche de siempre" if rest.rate >= 1.08 else "peor que tu noche de siempre" if rest.rate <= 0.92 else "como siempre"
            against = f", {word}"
        night = f"{_hours(rest.hours or 0)}" + (f" y {rest.score:.0f} puntos" if rest.score is not None else "") + against
    else:
        night = "todavía no llega tu sueño: por ahora cuenta como una noche normal"
    parts = [Part("ayer", "Ayer cerraste en", last.tsb), Part("noche", "Dormir", gain(rest.night, rest.rate), night)]
    if rest.awake > 0.01:
        parts.append(Part("dia", "Descanso del día", gain(rest.awake), "lo que llevas despierto"))
    if today.load:
        done = [x.name for x in a.activities if x.date == today.date.isoformat() and x.trimp]
        parts.append(Part("entrenar", "Entrenar", today.load * (1 / load.CTL_DAYS - 1 / load.ATL_DAYS), ", ".join(_names(done))))
    # con un decimal, como se muestran: la noche se queda con lo que sobra del redondeo, para que la suma calce a la vista
    shown = [replace(p, value=round(p.value, 1)) for p in parts]
    now = round(today.tsb, 1)
    shown[1] = replace(shown[1], value=round(now - sum(p.value for p in shown if p.key != "noche"), 1))
    return [*shown, Part("ahora", "Ahora", now)]


def _names(names: Sequence[str]) -> list[str]:
    out = list(dict.fromkeys(n for n in names if n))
    return [*out[:2], *([f"y {len(out) - 2} más"] if len(out) > 2 else [])]
