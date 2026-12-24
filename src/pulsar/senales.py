# Escrito por Matías Hernán
"""«Algo raro en tu cuerpo»: cuando varias señales del reloj se salen a la vez de lo tuyo.

Mira cuatro: pulso en reposo, VFC, respiración y estrés; y la temperatura de la piel, si tu reloj la mide. Cada una se
compara con tus 30 días anteriores (la mediana y cuánto sueles variar) y cuenta solo si se mueve hacia el lado malo. Una
señal sola no dice nada: avisa con 3 o más a la vez, que en los datos reales con que se ajustó pasó 1 día de 238 (igual con
la temperatura que sin ella).

Salirse hacia el otro lado también se muestra, porque es un valor atípico, pero no cuenta para el aviso: una VFC de anoche
muy alta suele ser descanso.

Además se mira el promedio de los últimos 7 días contra las semanas de los 60 días anteriores: varía mucho menos que una noche y
muestra lo que se mantiene. Solo se enseña en Recuperación; no cuenta para el aviso ni cambia el consejo del día. La VFC no está
aquí porque Garmin ya da el rango de su promedio (insights.recovery), y ese sí cambia el consejo.

No es un diagnóstico. En un estudio con avisos parecidos, solo entre 4 y 10% terminó siendo una infección
(https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11292157/): lo normal es que sea poco sueño, alcohol, calor, estrés o un
entrenamiento muy duro.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean, median

from .analysis import Analysis
from .formats import fmt, fmt_short, join_words
from .memoria import once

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
    ("breath", "Respiración de noche", "por min", 1, 1, 0.6),
    ("respiration", "Respiración", "por min", 0, 1, 0.75),  # la del día, solo si falta la de noche. Viene redondeada: 1 más es normal
    ("stress", "Estrés del día", "de 100", 0, 1, 3.0),
    ("skin_temp", "Temperatura de la piel", "°C", 1, 1, 0.25),  # ya viene como diferencia con tu nivel de siempre
)
# El promedio de 7 días. Con estos valores se sale hacia el lado malo entre el 1 y el 11% de los días, en pocas rachas al año.
WEEK_BASE, WEEK_MIN, WEEK_NIGHTS, WEEK_OUT = 60, 21, 4, 2.5  # días de base, promedios que hacen falta, noches por semana, veces lo usual
WEEK = (
    ("resting_hr", "Pulso en reposo", "lpm", 0, 1, 1.0),
    ("breath", "Respiración de noche", "por min", 1, 1, 0.3),
    ("respiration", "Respiración", "por min", 1, 1, 0.3),
    ("stress", "Estrés", "de 100", 0, 1, 2.0),
    ("skin_temp", "Temperatura de la piel", "°C", 1, 1, 0.12),
    ("sleep_h", "Sueño", "h", 1, -1, 0.35),
)
IN_WORDS = {"resting_hr": "tu pulso en reposo subió", "hrv": "tu VFC bajó", "respiration": "respiras más rápido",
            "breath": "respiraste más rápido de noche",
            "stress": "tu estrés subió", "skin_temp": "tu piel estuvo más caliente de noche"}
FEMININE = frozenset({"hrv", "respiration", "breath", "skin_temp"})


@dataclass(frozen=True)
class Signal:
    key: str
    label: str
    unit: str
    value: float
    usual: float  # tu mediana de los 30 días anteriores
    limit: float  # desde aquí se sale de lo tuyo, hacia el lado malo
    out: bool
    decimals: int = 0

    @property
    def up_is_bad(self) -> bool:
        return self.key not in ("hrv", "sleep_h")

    @property
    def low(self) -> float:
        return min(self.limit, 2 * self.usual - self.limit)

    @property
    def high(self) -> float:
        return max(self.limit, 2 * self.usual - self.limit)

    @property
    def beyond(self) -> int:
        """1 si está sobre lo normal en ti, −1 si está bajo, 0 si está dentro. Hacia el lado malo o hacia el otro."""
        return 1 if self.value >= self.high else -1 if self.value <= self.low else 0

    @property
    def state(self) -> str:
        """«Normal», «Alto» o «Alta», «Bajo» o «Baja»."""
        if not self.beyond:
            return "Normal"
        if self.key == "sleep_h":
            return "Más que siempre" if self.beyond > 0 else "Menos que siempre"
        return ("Alt" if self.beyond > 0 else "Baj") + ("a" if self.key in FEMININE else "o")

    def text(self, value: float) -> str:
        return fmt(value + 0.0, self.decimals, signed=self.key == "skin_temp")

    @property
    def band(self) -> str:
        """Lo normal en ti: «24 a 48»."""
        return f"{self.text(self.low)} a {self.text(self.high)}"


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


@once()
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
        if value is None or len(usual) < MIN_DAYS or (key == "respiration" and any(s.key == "breath" for s in signals)):
            continue
        middle = median(usual)
        spread = max(median(abs(v - middle) for v in usual) * SPREAD, floor)
        limit = middle + bad * OUT * spread
        signals.append(Signal(key, label, unit, value, middle, limit, (value - limit) * bad >= 0, decimals))
    return Check(day, tuple(signals)) if signals else None


def night(a: Analysis, day: date) -> dict[str, Signal]:
    """Las señales de una noche, por nombre; vacío si no hay con qué comparar."""
    found = check(a, day)
    return {s.key: s for s in found.signals} if found else {}


def week(a: Analysis, day: date) -> dict[str, Signal]:
    """El promedio de los últimos 7 días de cada dato contra tus semanas anteriores. Vacío si no hay historia para comparar."""
    nights = [a.wellness.get((day - timedelta(days=k)).isoformat()) for k in range(WEEK_BASE + 14)]
    found = {}
    for key, label, unit, decimals, bad, floor in WEEK:
        values = [getattr(w, key) if w else None for w in nights]  # del más nuevo al más antiguo
        means = [mean(known) if len(known := [v for v in values[k:k + 7] if v is not None]) >= WEEK_NIGHTS else None
                 for k in range(WEEK_BASE + 7)]
        usual = [m for m in means[7:] if m is not None]  # sin los 7 días que se comparan
        if means[0] is None or len(usual) < WEEK_MIN:
            continue
        middle = median(usual)
        limit = middle + bad * WEEK_OUT * max(median(abs(m - middle) for m in usual) * SPREAD, floor)
        found[key] = Signal(key, label, unit, means[0], middle, limit, (means[0] - limit) * bad >= 0, decimals)
    return found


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
    return join_words([f"{IN_WORDS[s.key]} ({s.text(s.value)}{' °C' if s.key == 'skin_temp' else ''}; lo tuyo es "
                       f"{s.text(s.usual)})" for s in found.out])
