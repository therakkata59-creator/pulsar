# Escrito por Matías Hernán
"""Las fases de tu sueño: cuánto fue profundo, REM y ligero, contra lo tuyo.

Las estima el reloj. Contra un laboratorio del sueño, Garmin acertó si dormías o no el 89% del tiempo, pero en qué fase estabas solo el
50% (Miller y cols., 2022, https://pmc.ncbi.nlm.nih.gov/articles/PMC9412437/). Por eso se muestran para mirar la tendencia y nunca cambian
el aviso de Recuperación ni el consejo del día.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean, median, quantiles, stdev

from .analysis import Analysis

PHASES = (("deep_h", "Profundo"), ("rem_h", "REM"), ("light_h", "Ligero"))
BASE, MIN_NIGHTS = 30, 14  # noches anteriores para saber qué es lo tuyo, y cuántas con dato hacen falta
WEEK, WEEK_NIGHTS = 7, 4
GROUP = 20  # noches largas, y de las otras, para decir cuánto REM ganas al dormir más
MORE = 1.25  # y la diferencia tiene que notarse: un 25% más


@dataclass(frozen=True)
class Phase:
    key: str
    name: str
    value: float  # horas
    usual: float | None = None  # tu mediana
    low: float | None = None  # entre qué horas cae 8 de cada 10 noches
    high: float | None = None
    week: float | None = None  # el promedio de 7 días

    @property
    def few(self) -> bool:
        """Menos que lo normal en ti. Del ligero no se dice: baja solo cuando duermes menos."""
        return self.key != "light_h" and self.low is not None and self.value < self.low


def _known(a: Analysis, key: str, day: date, days: range) -> list[float]:
    return [v for k in days if (w := a.wellness.get((day - timedelta(days=k)).isoformat())) and (v := getattr(w, key)) is not None]


def night(a: Analysis, day: date) -> tuple[Phase, ...]:
    """Las tres fases de esa noche; vacío si el reloj no las dio todas."""
    w = a.wellness.get(day.isoformat())
    if w is None or not w.sleep_h or any(getattr(w, key) is None for key, _ in PHASES):
        return ()
    out = []
    for key, name in PHASES:
        before, recent = _known(a, key, day, range(1, BASE + 1)), _known(a, key, day, range(WEEK))
        cuts = quantiles(before, n=10) if len(before) >= MIN_NIGHTS else None
        out.append(Phase(key, name, getattr(w, key), median(before) if cuts else None, cuts[0] if cuts else None, cuts[-1] if cuts else None,
                         mean(recent) if len(recent) >= WEEK_NIGHTS else None))
    return tuple(out)


def longer(a: Analysis, day: date) -> tuple[float, float] | None:
    """(desde cuántas horas, cuánto REM tienes esas noches): lo que ganas al dormir más, con tus noches. None si la última ya fue larga o
    si con tus datos no se nota."""
    last = a.wellness.get(day.isoformat())
    nights = [(w.sleep_h, w.rem_h) for x, w in a.wellness.items() if x <= day.isoformat() and w.sleep_h and w.rem_h is not None]
    if last is None or not last.sleep_h or len(nights) < 2 * GROUP:
        return None
    limit = int(quantiles([h for h, _ in nights], n=5)[-1] * 2) / 2  # tus noches más largas, una de cada cinco, en medias horas
    long, rest = [r for h, r in nights if h >= limit], [r for h, r in nights if h < limit]
    if last.sleep_h >= limit or min(len(long), len(rest)) < GROUP:
        return None
    gain, noise = mean(long) - mean(rest), (stdev(long) ** 2 / len(long) + stdev(rest) ** 2 / len(rest)) ** 0.5
    return (limit, mean(long)) if mean(long) >= MORE * mean(rest) and gain > 2 * noise else None
