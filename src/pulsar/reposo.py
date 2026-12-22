# Escrito por Matías Hernán
"""El promedio de las últimas 4 semanas y el de hace 3 meses, de tu pulso en reposo o de otro dato de la noche: para mirar, sin consejos.

El dato de cada día lo mide Garmin. Cómo amaneciste lo miran insights.py y senales.py; aquí solo se promedia, porque de un día a
otro varía solo: unos 3 lpm dentro de la semana (Quer y cols., 2020, https://pmc.ncbi.nlm.nih.gov/articles/PMC7001906/).
"""

from __future__ import annotations

from datetime import date, timedelta
from statistics import mean

from .analysis import Analysis

MONTH, MIN_MONTH = 28, 14  # días de cada promedio, y cuántos con dato hacen falta
AGO = 91  # «hace 3 meses»


def average(a: Analysis, last: date, key: str = "resting_hr") -> float | None:
    """El promedio de las 4 semanas que terminan ese día."""
    found = [v for k in range(MONTH) if (w := a.wellness.get((last - timedelta(days=k)).isoformat())) and (v := getattr(w, key)) is not None]
    return mean(found) if len(found) >= MIN_MONTH else None


def averages(a: Analysis, days: list[str]) -> list[float | None]:
    """Lo mismo para cada uno de esos días, para el gráfico."""
    return [average(a, date.fromisoformat(x)) for x in days]


def months(a: Analysis, key: str = "resting_hr") -> tuple[float | None, float | None]:
    """(estas 4 semanas, las de hace 3 meses)."""
    return average(a, a.today.date, key), average(a, a.today.date - timedelta(days=AGO), key)
