# Escrito por Matías Hernán
"""Qué movió tu Frescura hoy: cómo cerraste ayer, lo que llevas descansado y lo que entrenaste.

Usa la fórmula clásica (load.py), avanzando hora a hora: a las 8 de la mañana ya cuenta un tercio del descanso del día, y a medianoche
no salta. Tu sueño no entra aquí. Se probó que una buena noche contara más y una mala, menos: en 103 días de gimnasio anticipó la
fuerza del día igual que la clásica (0,18 contra 0,19) y, entre las dos, se prefirió la más simple. Cómo dormiste está en «Cuerpo»
y en el consejo del día."""

from __future__ import annotations

from dataclasses import dataclass, replace

from . import load
from .analysis import Analysis
from .formats import join_words


@dataclass(frozen=True)
class Part:
    key: str  # ayer | descanso | entrenar | ahora
    label: str
    value: float
    detail: str = ""


def story(a: Analysis) -> list[Part]:
    """Los pasos de tu Frescura de hoy; suman exactamente el número de la tarjeta, con un decimal. Vacío si no se sabe la hora."""
    if a.elapsed is None or len(a.days) < 2:
        return []
    last, today = a.days[-2], a.today
    hours, minutes = divmod(round(a.elapsed * 1440), 60)
    rested = a.elapsed * (last.atl / load.ATL_DAYS - last.ctl / load.CTL_DAYS)
    parts = [Part("ayer", "Ayer cerraste en", last.tsb), Part("descanso", "Descansar", rested, f"{hours} h {minutes:02d} desde la medianoche, durmiendo y despierto")]
    if today.load:
        names = list(dict.fromkeys(x.name for x in a.activities if x.date == today.date.isoformat() and x.trimp and x.name))
        more = [f"{len(names) - 2} más"] if len(names) > 2 else []
        parts.append(Part("entrenar", "Entrenar", today.load * (1 / load.CTL_DAYS - 1 / load.ATL_DAYS), join_words([*names[:2], *more]) if names else ""))
    shown, now = [replace(p, value=round(p.value, 1)) for p in parts], round(today.tsb, 1)
    shown[1] = replace(shown[1], value=round(now - sum(p.value for p in shown if p.key != "descanso"), 1))  # lo que sobra del redondeo
    return [*shown, Part("ahora", "Ahora", now)]
