# Escrito por Matías Hernán
"""Números y fechas a la chilena: coma decimal, punto de miles y signo menos tipográfico."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date

MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
LONG_MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")
WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MINUS = "−"


def fmt(value: float | None, decimals: int = 1, *, signed: bool = False, suffix: str = "") -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    rounded = round(value, decimals)
    text = f"{abs(rounded):,.{decimals}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    sign = MINUS if rounded < 0 else ("+" if signed and rounded > 0 else "")
    return f"{sign}{text}{suffix}"


def fmt_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def fmt_long(day: date) -> str:
    """«Martes 15 de diciembre»."""
    return f"{WEEKDAYS[day.weekday()].capitalize()} {day.day} de {LONG_MONTHS[day.month - 1]}"


def fmt_short(day: date, today: date) -> str:
    """«1 dic» si es del mismo año que ``today``; si no, con el año."""
    return f"{day.day} {MONTHS[day.month - 1]}" if day.year == today.year else fmt_date(day)


def join_words(parts: Sequence[str]) -> str:
    """«a», «a y b», «a, b y c»."""
    link = " e " if parts[-1].lower().startswith("i") else " y "  # «glúteos e isquiotibiales»
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + link + parts[-1]


def clock(hour: float, step: int = 1) -> str:
    """Una hora contada desde la medianoche: 1,5 → «1:30»; −0,5 → «23:30». ``step``: minutos a los que se redondea."""
    hours, minutes = divmod(round(hour * 60 / step) * step % 1440, 60)
    return f"{hours}:{minutes:02d}"


def clock_words(hour: float, step: int = 1) -> str:
    """Con su artículo: «la 1:50», «las 23:30»."""
    text = clock(hour, step)
    return f"{'la' if text.startswith('1:') else 'las'} {text}"


def duration(h: float) -> str:
    """Un tiempo en palabras, de a 5 minutos (más detalle no significa nada): «45 min» o «2 h 15»."""
    minutes = max(round(h * 60 / 5) * 5, 5)
    hours, rest = divmod(minutes, 60)
    return f"{minutes} min" if not hours else f"{hours} h" if not rest else f"{hours} h {rest:02d}"
