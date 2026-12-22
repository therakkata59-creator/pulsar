# Escrito por Matías Hernán
"""Tu salud a largo plazo: lo que cambia en meses, no en días. Mes a mes, el último año.

* **VO2max**: el que estima Garmin. Más alto se asoció a menos mortalidad: un 13% menos por cada 3,5 ml/kg/min (Kodama y cols., 2009).
* **Pulso en reposo**: tu promedio de 4 semanas (reposo.py). Más bajo suele ir con mejor forma; más alto, con más riesgo (Zhang y cols., 2016).
* **Sueño**: horas por noche. En adultos se recomiendan 7 o más (Watson y cols., 2015).
* **Actividad**: minutos de ejercicio por semana, sin contar la fuerza, y días de fuerza. La OMS recomienda de 150 a 300 minutos de
  actividad moderada (o de 75 a 150 de intensa) y fuerza al menos 2 días por semana (Bull y cols., 2020). Aquí se cuentan todos los
  minutos de ejercicio, sin separar la intensidad: es una referencia, no una medición exacta.

Son tendencias de tu propio reloj, no un diagnóstico.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

from . import insights, reposo
from .analysis import Analysis

MONTHS = 12
WHO_LOW, WHO_HIGH, WHO_STRENGTH = 150, 300, 2
SLEEP_ENOUGH = 7.0
WEEKS_NOW = 4  # lo de «ahora»: las últimas 4 semanas


@dataclass(frozen=True)
class Series:
    key: str  # vo2 | reposo | sueno | actividad
    label: str
    unit: str
    now: float | None
    year_ago: float | None
    months: tuple[float | None, ...]  # del más antiguo al último
    better_up: bool  # ¿subir es bueno?
    decimals: int = 0

    @property
    def change(self) -> float | None:
        return None if self.now is None or self.year_ago is None else self.now - self.year_ago


@dataclass(frozen=True)
class Health:
    series: tuple[Series, ...]
    cardio_week: float  # minutos de ejercicio por semana, últimas 4 semanas
    strength_days: float  # días de fuerza por semana, últimas 4 semanas
    months: tuple[date, ...]  # el primer día de cada mes

    def get(self, key: str) -> Series | None:
        return next((s for s in self.series if s.key == key), None)


def _month_starts(today: date, count: int = MONTHS) -> list[date]:
    first = today.replace(day=1)
    out = []
    for _ in range(count):
        out.append(first)
        first = (first - timedelta(days=1)).replace(day=1)
    return out[::-1]


def _strength(a: Analysis, x) -> bool:  # noqa: ANN001
    return insights.is_strength(x) or x.gym is not None


def _cardio_minutes(a: Analysis, start: date, end: date) -> float:
    return sum((x.duration_s or 0) / 60 for x in a.activities if start.isoformat() <= x.date <= end.isoformat() and not _strength(a, x))


def _strength_days(a: Analysis, start: date, end: date) -> int:
    days = {x.date for x in a.activities if start.isoformat() <= x.date <= end.isoformat() and _strength(a, x)}
    days |= {w.date for w in a.gym if start.isoformat() <= w.date <= end.isoformat()}
    return len(days)


def _avg(values: Sequence[float | None], least: int = 7) -> float | None:
    found = [v for v in values if v is not None]
    return mean(found) if len(found) >= least else None


def _first(a: Analysis) -> date | None:
    """Desde cuándo hay datos de tu reloj. Lo que traes de Hevy puede ser de mucho antes y no dice si hacías cardio."""
    found = [min(a.wellness)] if a.wellness else []
    found += [min(days)] if (days := [x.date for x in a.activities if not _strength(a, x)]) else []
    return date.fromisoformat(str(min(found))) if found else None


def health(a: Analysis) -> Health | None:
    today = a.today.date
    starts = _month_starts(today)
    ends = [*(s - timedelta(days=1) for s in starts[1:]), today]

    def wellness(field: str, start: date, end: date) -> list[float | None]:
        return [getattr(w, field) if (w := a.wellness.get((start + timedelta(days=k)).isoformat())) else None for k in range((end - start).days + 1)]

    vo2_by_day = {d.date: d.vo2max for d in a.days if d.vo2max}

    def vo2(start: date, end: date) -> float | None:
        found = [v for d, v in vo2_by_day.items() if start <= d <= end]
        return found[-1] if found else None

    def last_vo2(day: date) -> float | None:
        found = [v for d, v in sorted(vo2_by_day.items()) if day - timedelta(days=30) <= d <= day]
        return found[-1] if found else None

    def per_week(minutes: float, start: date, end: date) -> float:
        return minutes / max(((end - start).days + 1) / 7, 1)

    year_ago = today - timedelta(days=365)
    rhr_months = tuple(_avg(wellness("resting_hr", s, e)) for s, e in zip(starts, ends))
    sleep_months = tuple(_avg(wellness("sleep_h", s, e)) for s, e in zip(starts, ends))
    since = _first(a) or today  # antes de tu primer dato no es «cero»: no se sabe
    move_months = tuple(per_week(_cardio_minutes(a, max(s, since), e), max(s, since), e) if e >= since else None for s, e in zip(starts, ends))
    recent = today - timedelta(days=WEEKS_NOW * 7 - 1)
    series = (
        Series("vo2", "VO2max", "ml/kg/min", last_vo2(today), last_vo2(year_ago), tuple(vo2(s, e) for s, e in zip(starts, ends)), True),
        Series("reposo", "Pulso en reposo", "lpm", reposo.average(a, today), reposo.average(a, year_ago), rhr_months, False),
        Series("sueno", "Sueño", "h por noche", _avg(wellness("sleep_h", recent, today)), _avg(wellness("sleep_h", year_ago - timedelta(days=27), year_ago)),
               sleep_months, True, 1),
        Series("actividad", "Ejercicio", "min por semana", per_week(_cardio_minutes(a, recent, today), recent, today),
               per_week(_cardio_minutes(a, year_ago - timedelta(days=27), year_ago), year_ago - timedelta(days=27), year_ago)
               if since <= year_ago - timedelta(days=27) else None, move_months, True),
    )
    if not any(s.now is not None for s in series):
        return None
    return Health(series, per_week(_cardio_minutes(a, recent, today), recent, today), _strength_days(a, recent, today) / WEEKS_NOW, tuple(starts))


def note(s: Series) -> str:
    """Una frase corta: cómo va contra hace un año."""
    if s.change is None:
        return "Todavía no hay datos de hace un año."
    step = {"vo2": 1.0, "reposo": 2.0, "sueno": 0.25, "actividad": 20.0}[s.key]
    if abs(s.change) < step:
        return "Igual que hace un año."
    good = (s.change > 0) == s.better_up
    word = "más" if s.change > 0 else "menos"
    amount = f"{abs(s.change):.{s.decimals}f}".replace(".", ",")
    return f"{'▲' if s.change > 0 else '▼'} {amount} {word} que hace un año" + (" · bien" if good else " · ojo")


def activity_line(h: Health) -> str:
    minutes, days = round(h.cardio_week), h.strength_days
    move = ("dentro de lo que recomienda la OMS" if WHO_LOW <= minutes <= WHO_HIGH else "más de lo que pide la OMS: bien, si te recuperas"
            if minutes > WHO_HIGH else f"le faltan {WHO_LOW - minutes} para los {WHO_LOW} que recomienda la OMS")
    force = "y fuerza al menos 2 días, como se recomienda" if days >= WHO_STRENGTH - 0.25 else "y menos de 2 días de fuerza: la OMS recomienda al menos 2"
    return f"{minutes} minutos de ejercicio por semana, {move}, {force}."
