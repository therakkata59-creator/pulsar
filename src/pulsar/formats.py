# Escrito por Matías Hernán
"""Números y fechas a la chilena: coma decimal, punto de miles y signo menos tipográfico."""

from __future__ import annotations

import math
from datetime import date

MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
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


def fmt_short(day: date, today: date) -> str:
    """«1 dic» si es del mismo año que ``today``; si no, con el año."""
    return f"{day.day} {MONTHS[day.month - 1]}" if day.year == today.year else fmt_date(day)
