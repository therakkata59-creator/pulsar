# Escrito por Matías Hernán
"""Estados de cada día, en dos ejes.

Eje A — Fase: cuánto cambió tu Fitness (CTL) en la última semana, en % del Fitness.
    Sin entrenar nada una semana, el CTL cae ~15%; con 1,5 veces tu carga habitual sube ~8%.

Eje B — Fatiga: tu Frescura en % del Fitness (TSB / CTL), con las zonas de forma
    habituales: > +20% muy fresco, +5 a +20 fresco, −10 a +5 neutral,
    −30 a −10 cargado (carga productiva) y < −30% sobrecarga.
"""

from __future__ import annotations

from collections.abc import Sequence

CTL_FLOOR = 10.0  # evita porcentajes enormes cuando el Fitness es casi cero
VERY_FRESH, OVERLOAD = 20.0, -30.0  # entre los dos está tu franja (franja.py)

PHASES = (
    ("construccion_fuerte", "Construcción fuerte"),
    ("construccion", "Construcción"),
    ("mantenimiento", "Mantenimiento"),
    ("descarga", "Descarga"),
    ("desentrenamiento", "Desentrenamiento"),
)
FATIGUE_STATES = (
    ("muy_fresco", "Muy fresco"),
    ("fresco", "Fresco"),
    ("neutral", "Neutral"),
    ("cargado", "Cargado"),
    ("sobrecarga", "Sobrecarga"),
)
LABELS = dict(PHASES + FATIGUE_STATES)


def weekly_ramp(ctl: Sequence[float], i: int) -> float | None:
    """Cambio del Fitness en 7 días, en % del valor de hace una semana."""
    if i < 7:
        return None
    previous = ctl[i - 7]
    return (ctl[i] - previous) / max(previous, CTL_FLOOR) * 100.0


def phase(ramp_pct: float | None) -> str | None:
    if ramp_pct is None:
        return None
    if ramp_pct >= 10:
        return "construccion_fuerte"
    if ramp_pct >= 4:
        return "construccion"
    if ramp_pct > -4:
        return "mantenimiento"
    if ramp_pct > -10:
        return "descarga"
    return "desentrenamiento"


def form_pct(tsb: float, ctl: float) -> float:
    return tsb / max(ctl, CTL_FLOOR) * 100.0


def fatigue(form: float) -> str:
    if form > VERY_FRESH:
        return "muy_fresco"
    if form > 5:
        return "fresco"
    if form >= -10:
        return "neutral"
    if form >= OVERLOAD:
        return "cargado"
    return "sobrecarga"
