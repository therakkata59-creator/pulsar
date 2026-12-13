# Escrito por Matías Hernán
"""«Algo raro en tu cuerpo»: cuando varias señales del reloj se salen a la vez de lo tuyo.

Mira cuatro: pulso en reposo, VFC, respiración y estrés. Cada una se compara con tus 30 días anteriores (la mediana y
cuánto sueles variar) y cuenta solo si se mueve hacia el lado malo. Una señal sola no dice nada: avisa con 3 o más a la
vez, que en los datos reales con que se ajustó pasó 1 día de 238.

No es un diagnóstico. En un estudio con avisos parecidos, solo entre 4 y 10% terminó siendo una infección
(https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11292157/): lo normal es que sea poco sueño, alcohol, calor, estrés o un
entrenamiento muy duro.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from .analysis import Analysis
from .formats import fmt, fmt_short, join_words

BASE_DAYS = 30
MIN_DAYS = 14  # días con dato para saber qué es normal en ti
OUT = 2.0  # cuánto debe alejarse de tu mediana, en veces lo que sueles variar
ALERT = 3  # señales a la vez
RECENT_DAYS = 2  # el aviso vale por hoy y por ayer
SPREAD = 1.4826  # de desviación mediana a desviación estándar

# campo, nombre, unidad, decimales, +1 si lo malo es subir, variación mínima creíble
SIGNALS = (
    ("resting_hr", "Pulso en reposo", "lpm", 0, 1, 1.5),
    ("hrv", "VFC de anoche", "ms", 0, -1, 3.0),
    ("respiration", "Respiración", "por min", 0, 1, 0.75),  # Garmin la redondea: 1 más por minuto todavía es normal
    ("stress", "Estrés del día", "de 100", 0, 1, 3.0),
)
IN_WORDS = {"resting_hr": "tu pulso en reposo subió", "hrv": "tu VFC bajó", "respiration": "respiras más rápido",
            "stress": "tu estrés subió"}


@dataclass(frozen=True)
class Signal:
    key: str
    label: str
    unit: str
    value: float
    usual: float  # tu mediana de los 30 días anteriores
    limit: float  # desde aquí se sale de lo tuyo
    out: bool
    decimals: int = 0

    @property
    def up_is_bad(self) -> bool:
        return self.key != "hrv"


@dataclass(frozen=True)
class Check:
    day: date
    signals: tuple[Signal, ...]

    @property
    def out(self) -> tuple[Signal, ...]:
        return tuple(s for s in self.signals if s.out)

    @property
    def alert(self) -> bool:
        return len(self.out) >= ALERT


def check(a: Analysis, day: date) -> Check | None:
    """Las señales de un día contra tus 30 días anteriores; None si ese día no hay con qué comparar."""
    today = a.wellness.get(day.isoformat())
    if today is None:
        return None
    previous = [w for k in range(1, BASE_DAYS + 1) if (w := a.wellness.get((day - timedelta(days=k)).isoformat()))]
    signals = []
    for key, label, unit, decimals, bad, floor in SIGNALS:
        value = getattr(today, key)
        usual = [v for w in previous if (v := getattr(w, key)) is not None]
        if value is None or len(usual) < MIN_DAYS:
            continue
        middle = median(usual)
        spread = max(median(abs(v - middle) for v in usual) * SPREAD, floor)
        limit = middle + bad * OUT * spread
        signals.append(Signal(key, label, unit, value, middle, limit, (value - limit) * bad >= 0, decimals))
    return Check(day, tuple(signals)) if signals else None


def latest(a: Analysis) -> Check | None:
    """Las señales más recientes: las de hoy o, si el reloj todavía no manda nada, las de ayer."""
    for back in range(RECENT_DAYS):
        found = check(a, a.today.date - timedelta(days=back))
        if found is not None and len(found.signals) >= ALERT:
            return found
    return None


def alert(a: Analysis) -> Check | None:
    """El día de hoy o el de ayer con 3 señales o más fuera de lo tuyo."""
    for back in range(RECENT_DAYS):
        found = check(a, a.today.date - timedelta(days=back))
        if found is not None and found.alert:
            return found
    return None


def when(found: Check, today: date) -> str:
    back = (today - found.day).days
    return "hoy" if back == 0 else "ayer" if back == 1 else f"el {fmt_short(found.day, today)}"


def reasons(found: Check) -> str:
    """En palabras, con números: «tu pulso en reposo subió (62; lo tuyo es 55)»."""
    return join_words([f"{IN_WORDS[s.key]} ({fmt(s.value, s.decimals)}; lo tuyo es {fmt(s.usual, s.decimals)})"
                       for s in found.out])
