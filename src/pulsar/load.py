# Escrito por Matías Hernán
"""Carga de entrenamiento: TRIMP de Banister y el modelo Fitness/Fatiga/Frescura (impulso-respuesta de Banister).

    TRIMP    = Σ minutos × x × a·e^(b·x),   x = (FC − FC reposo) / (FC máx − FC reposo)
    Fit_t    = Fit_{t−1} + (TRIMP_t − Fit_{t−1}) / 42        (CTL, "Fitness")
    Fat_t    = Fat_{t−1} + (TRIMP_t − d_t·Fat_{t−1}) / 7     (ATL, "Fatiga"; d_t: cuánto descansaste ese día, 1 en lo normal)
    Frescura = Fit − Fat                                     (TSB)

Como el promedio exponencial es lineal, el Fitness global es exactamente la suma
del Fitness aeróbico y el de fuerza.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

CTL_DAYS = 42
ATL_DAYS = 7
SEED_DAYS = 28  # el modelo arranca con el promedio de las primeras 4 semanas, no desde cero
MAX_GAP_S = 30.0  # un hueco mayor entre muestras no cuenta como tiempo a esa FC
MIN_COVERAGE = 0.5  # si las muestras con FC cubren menos que esto, se usa la FC media

AEROBIC, STRENGTH = "aerobico", "fuerza"
DOMAINS = (AEROBIC, STRENGTH)
DOMAIN_LABELS = {AEROBIC: "Aeróbico", STRENGTH: "Fuerza"}
STRENGTH_TYPES = frozenset({"strength_training", "hiit"})

# Banister (1991): ponderación y = a·e^(b·x), distinta para hombres y mujeres.
BANISTER = {"MALE": (0.64, 1.92), "FEMALE": (0.86, 1.67)}


def domain_of(type_key: str | None) -> str:
    return STRENGTH if type_key in STRENGTH_TYPES else AEROBIC


@dataclass(frozen=True)
class HeartRateModel:
    hr_max: float
    hr_rest: float
    a: float = BANISTER["MALE"][0]
    b: float = BANISTER["MALE"][1]

    def __post_init__(self) -> None:
        if self.hr_max <= self.hr_rest:
            raise ValueError(f"FC máxima ({self.hr_max}) debe ser mayor que la de reposo ({self.hr_rest})")

    @classmethod
    def for_athlete(cls, hr_max: float, hr_rest: float, gender: str | None) -> HeartRateModel:
        a, b = BANISTER.get((gender or "").upper(), BANISTER["MALE"])
        return cls(hr_max=hr_max, hr_rest=hr_rest, a=a, b=b)

    def reserve(self, hr: float) -> float:
        """Fracción de la FC de reserva, acotada a [0, 1]."""
        return min(max((hr - self.hr_rest) / (self.hr_max - self.hr_rest), 0.0), 1.0)

    def per_minute(self, hr: float) -> float:
        """TRIMP que suma un minuto a esa FC."""
        return self.per_reserve(self.reserve(hr))

    def per_reserve(self, x: float) -> float:
        """TRIMP que suma un minuto a esa fracción de la FC de reserva."""
        return x * self.a * math.exp(self.b * x)


def trimp_from_samples(
    samples: Sequence[tuple[float | None, float | None]], model: HeartRateModel
) -> tuple[float, float]:
    """Suma el TRIMP muestra a muestra. ``samples`` = [(segundo, FC), ...] en orden.

    Devuelve (TRIMP, segundos cubiertos con FC).
    """
    total = covered = 0.0
    for (t0, hr), (t1, _) in zip(samples, samples[1:]):
        if t0 is None or t1 is None or hr is None:
            continue
        dt = min(t1 - t0, MAX_GAP_S)
        if dt <= 0:
            continue
        total += dt / 60.0 * model.per_minute(hr)
        covered += dt
    return total, covered


def session_trimp(
    duration_s: float | None,
    avg_hr: float | None,
    samples: Sequence[tuple[float | None, float | None]],
    model: HeartRateModel,
) -> tuple[float | None, str]:
    """TRIMP de una sesión y cómo se calculó: "muestras", "fc_media" o "sin_fc"."""
    trimp, covered = trimp_from_samples(samples, model)
    if covered > 0 and covered >= MIN_COVERAGE * (duration_s or 0):
        return trimp, "muestras"
    if duration_s and avg_hr:
        return duration_s / 60.0 * model.per_minute(avg_hr), "fc_media"
    return None, "sin_fc"


@dataclass(frozen=True)
class Session:
    date: str
    domain: str
    trimp: float | None


def day_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def daily_loads(sessions: Iterable[Session], days: Sequence[date]) -> dict[str, list[float]]:
    """Carga de cada día, total y por dominio."""
    index = {d.isoformat(): i for i, d in enumerate(days)}
    loads = {"total": [0.0] * len(days), **{domain: [0.0] * len(days) for domain in DOMAINS}}
    for session in sessions:
        i = index.get(session.date)
        if i is None or not session.trimp:
            continue
        loads["total"][i] += session.trimp
        loads[session.domain][i] += session.trimp
    return loads


def seed(loads: Sequence[float], days: int = SEED_DAYS) -> float:
    head = list(loads[:days])
    return sum(head) / len(head) if head else 0.0


def ewma(loads: Sequence[float], days: int, start: float = 0.0, rest: Sequence[float] | None = None) -> list[float]:
    """Media móvil exponencial: x_t = x_{t−1} + (carga_t − x_{t−1}) / días. ``rest``: cuánto descansaste cada día (1 = lo normal en ti);
    multiplica lo que baja."""
    out: list[float] = []
    x = start
    for i, load in enumerate(loads):
        x += (load - (rest[i] if rest else 1.0) * x) / days
        out.append(x)
    return out


@dataclass(frozen=True)
class LoadSeries:
    load: list[float]
    ctl: list[float]
    atl: list[float]

    @property
    def tsb(self) -> list[float]:
        return [c - a for c, a in zip(self.ctl, self.atl)]

    def with_open_day(self, passed: float, rested: float | None = None) -> LoadSeries:
        """El último día todavía no termina: solo cuenta el descanso de la parte que ya pasó (``passed``, de 0 a 1) y lo que ya entrenaste.
        Así a medianoche no hay salto y al despertar ya se nota la noche. ``rested``: lo mismo para la Fatiga, que además depende de cómo
        dormiste (descanso.py)."""
        if len(self.load) < 2:
            return self

        def now(series: list[float], days: int, part: float) -> list[float]:
            return [*series[:-1], series[-2] + (self.load[-1] - part * series[-2]) / days]

        return LoadSeries(self.load, now(self.ctl, CTL_DAYS, passed), now(self.atl, ATL_DAYS, passed if rested is None else rested))


def load_series(loads: Sequence[float], rest: Sequence[float] | None = None) -> LoadSeries:
    start = seed(loads)
    return LoadSeries(list(loads), ewma(loads, CTL_DAYS, start), ewma(loads, ATL_DAYS, start, rest))
