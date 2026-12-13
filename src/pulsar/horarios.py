# Escrito por Matías Hernán
"""Regularidad del sueño: qué tan parecidas son tus horas de dormirte y de despertar entre una noche y otra.

Es el Índice de Regularidad del Sueño: cuánto del día coincide tu estado (dormido o despierto) con el de 24 horas antes.
100 = todas las noches iguales; 0 = al azar. En 60.977 personas del Reino Unido la mediana fue 81 (la mitad del medio,
entre 73,8 y 86,3), y las personas más regulares murieron menos durante los 6 años siguientes; la regularidad lo predijo
mejor que las horas dormidas (Windred y cols., Sleep 2023). Es una asociación: no prueba que una cosa cause la otra.

Aquí se calcula con la hora en que te dormiste y despertaste según Garmin, sin siestas ni despertares de la noche, así que
puede salir algo más alta que en el estudio.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from statistics import mean, median

from .analysis import Analysis
from .formats import MONTHS, clock, clock_words, duration, fmt_short

NIGHTS = 28
MIN_NIGHTS = 14
MIN_PAIRS = 10  # noches seguidas que se pueden comparar
LEVELS = ((86.3, "Muy regular", 0), (81.0, "Regular", 1), (73.8, "Algo irregular", 3), (-101.0, "Irregular", 4))
WEEKEND = (5, 6)  # despiertas sábado o domingo
WEEKEND_GAP_H = 1.0
WIDE_H = 1.5  # entre qué horas cabe casi todo: más ancho que esto ya es cambiar de horario


@dataclass(frozen=True)
class Night:
    day: date  # el día en que despiertas
    bed_h: float  # contadas desde la medianoche de ese día (−0,5 = 23:30)
    wake_h: float


@dataclass(frozen=True)
class Regularity:
    nights: tuple[Night, ...]  # de la más antigua a la más nueva
    index: float
    bed: tuple[float, float, float]  # 10%, mediana y 90%
    wake: tuple[float, float, float]
    weekend_gap_h: float | None  # cuánto más tarde despiertas sábado y domingo

    @property
    def level(self) -> str:
        return next(label for since, label, _ in LEVELS if self.index >= since)

    @property
    def scale(self) -> int:
        return next(scale for since, _, scale in LEVELS if self.index >= since)

    @property
    def irregular(self) -> bool:
        return self.index < LEVELS[2][0]


def _quantiles(values: list[float]) -> tuple[float, float, float]:
    ordered = sorted(values)
    return ordered[round(0.1 * (len(ordered) - 1))], median(ordered), ordered[round(0.9 * (len(ordered) - 1))]


def same_state(a: Night, b: Night) -> float:
    """Parte de las 24 horas en que ambas noches coinciden (dormido con dormido, despierto con despierto)."""
    overlap = max(0.0, min(a.wake_h, b.wake_h) - max(a.bed_h, b.bed_h))
    return 1 - ((a.wake_h - a.bed_h) + (b.wake_h - b.bed_h) - 2 * overlap) / 24


def regularity(a: Analysis, end: date | None = None, nights: int = NIGHTS) -> Regularity | None:
    end = end or a.today.date
    found = {}
    for k in range(nights):
        day = end - timedelta(days=k)
        w = a.wellness.get(day.isoformat())
        if w and w.bed_h is not None and w.wake_h is not None:
            found[day] = Night(day, w.bed_h, w.wake_h)
    pairs = [same_state(found[day - timedelta(days=1)], night) for day, night in found.items()
             if day - timedelta(days=1) in found]
    if len(found) < MIN_NIGHTS or len(pairs) < MIN_PAIRS:
        return None
    ordered = tuple(found[day] for day in sorted(found))
    free = [n.wake_h for n in ordered if n.day.weekday() in WEEKEND]
    work = [n.wake_h for n in ordered if n.day.weekday() not in WEEKEND]
    return Regularity(ordered, 200 * mean(pairs) - 100, _quantiles([n.bed_h for n in ordered]),
                      _quantiles([n.wake_h for n in ordered]),
                      median(free) - median(work) if len(free) >= 4 and len(work) >= 8 else None)


def habits(r: Regularity) -> str:
    """Entre qué horas cabe casi todo (8 de cada 10 noches)."""
    return (f"Casi siempre te duermes entre {clock_words(r.bed[0], 5)} y {clock_words(r.bed[2], 5)}, y despiertas entre "
            f"{clock_words(r.wake[0], 5)} y {clock_words(r.wake[2], 5)}.")


def advice(r: Regularity) -> str:
    """Una sola cosa para probar."""
    if r.weekend_gap_h is not None and r.weekend_gap_h >= WEEKEND_GAP_H:
        return (f"Sábado y domingo despiertas {duration(r.weekend_gap_h)} más tarde. Prueba levantarte a una hora más "
                f"parecida a la de la semana (cerca de {clock_words(r.wake[1], 15)}) y, si te falta sueño, acuéstate antes.")
    if r.index >= LEVELS[0][0]:
        return "Tus horarios ya son muy parejos: mantenlos."
    bed, wake = r.bed[2] - r.bed[0], r.wake[2] - r.wake[0]
    if bed >= wake and bed >= WIDE_H:
        return (f"Lo que más cambia es tu hora de dormirte. Elige una, cerca de {clock_words(r.bed[1], 15)}, y trata "
                "de repetirla.")
    if wake >= WIDE_H:
        return (f"Lo que más cambia es tu hora de despertar. Elige una, cerca de {clock_words(r.wake[1], 15)}, y "
                "repítela también el fin de semana.")
    return "Vas bien: trata de moverte menos de media hora entre una noche y otra."


# ------------------------------------------------------------------ dibujo
W, H, LEFT, RIGHT, TOP, BOTTOM = 420, 200, 2, 44, 8, 22
DAYS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def svg(r: Regularity, end: date, nights: int = NIGHTS) -> str:
    """Una barra por noche, desde que te dormiste hasta que despertaste; la franja es tu horario de casi siempre."""
    top = min(min(n.bed_h for n in r.nights), r.bed[0])
    low = max(max(n.wake_h for n in r.nights), r.wake[2])
    first, last = int(top // 2) * 2, int(-(-low // 2)) * 2

    def y(hour: float) -> float:
        return TOP + (hour - first) / (last - first) * (H - TOP - BOTTOM)

    step = (W - LEFT - RIGHT) / nights
    width = step * 0.62
    # los colores van en el CSS; estos atributos son el respaldo si la página guardada es de una versión anterior
    parts = [f"<svg class='nights' viewBox='0 0 {W} {H}' fill='#8b9199' stroke='#8b919955' stroke-width='0' role='img' aria-label='Tus últimas {nights} noches: a qué hora te "
             "dormiste y a qué hora despertaste. Los números de cada noche aparecen al tocar su barra.'>"]
    for hour in range(first, last + 1, 2):
        parts.append(f"<line class='n-grid' x1='{LEFT}' x2='{W - RIGHT}' y1='{y(hour):.1f}' y2='{y(hour):.1f}'/>"
                     f"<text x='{W - RIGHT + 6}' y='{y(hour) + 4:.1f}'>{clock(hour)}</text>")
    for hour in (r.bed[1], r.wake[1]):
        parts.append(f"<line class='n-usual' x1='{LEFT}' x2='{W - RIGHT}' y1='{y(hour):.1f}' y2='{y(hour):.1f}'/>")
    found = {n.day: n for n in r.nights}
    for i in range(nights):
        day = end - timedelta(days=nights - 1 - i)
        x = LEFT + step * (i + 0.5)
        if day.weekday() == 0:
            edge = x < 24  # la primera fecha no cabe centrada en el borde
            parts.append(f"<text x='{LEFT if edge else round(x, 1)}' y='{H - 5}' text-anchor='{'start' if edge else 'middle'}'>"
                         f"{day.day} {MONTHS[day.month - 1]}</text>")
        night = found.get(day)
        if night is None:
            continue
        hours, minutes = divmod(round((night.wake_h - night.bed_h) * 60), 60)
        text = (f"{DAYS[day.weekday()].capitalize()} {fmt_short(day, end)}: te dormiste a {clock_words(night.bed_h)} y despertaste "
                f"a {clock_words(night.wake_h)} ({hours} h {minutes:02d})")
        parts.append(
            f"<g class='n-bar' data-night='{escape(text, quote=True)}'><title>{escape(text)}</title>"
            f"<rect class='n-hit' fill='transparent' x='{x - step / 2:.1f}' y='0' width='{step:.1f}' height='{H - BOTTOM}'/>"
            f"<rect class='n-fill' fill='#257de0' x='{x - width / 2:.1f}' y='{y(night.bed_h):.1f}' width='{width:.1f}' "
            f"height='{y(night.wake_h) - y(night.bed_h):.1f}' rx='3'/></g>")
    parts.append("</svg>")
    return "".join(parts)
