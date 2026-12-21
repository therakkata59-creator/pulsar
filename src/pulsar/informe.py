# Escrito por Matías Hernán
"""El informe para tu médico: una hoja sobria, para imprimir o guardar en PDF, con las tendencias de tu reloj.

Lleva solo números y fechas, sin consejos de entrenamiento: el último mes (con lo normal en ti), los últimos 12 meses mes a mes y los
días en que varias señales se salieron a la vez. Lo dice claro al pie: son datos de un reloj, no un diagnóstico.
"""

from __future__ import annotations

from datetime import date, timedelta
from html import escape
from statistics import mean

from . import diario, horarios, salud, senales
from .analysis import Analysis
from .formats import MONTHS, fmt, fmt_long, fmt_short

RECENT = 30
EVENT_DAYS = 90


def _avg(a: Analysis, field: str, start: date, end: date) -> tuple[float, float, float] | None:
    """(promedio, mínimo, máximo) de un dato del reloj entre esas fechas."""
    values = [v for k in range((end - start).days + 1) if (w := a.wellness.get((start + timedelta(days=k)).isoformat())) and (v := getattr(w, field)) is not None]
    return (mean(values), min(values), max(values)) if len(values) >= 5 else None


def _num(value: float | None, decimals: int = 0) -> str:
    return "—" if value is None else fmt(value, decimals)


def _events(a: Analysis) -> list[date]:
    """Los días de los últimos 3 meses con 3 señales o más fuera de lo tuyo a la vez."""
    out = []
    for k in range(EVENT_DAYS):
        day = a.today.date - timedelta(days=k)
        found = senales.check(a, day)
        if found is not None and found.alert:
            out.append(day)
    return sorted(out)


def report(a: Analysis) -> str:
    """El informe, en HTML simple. Va dentro de la página (en un diálogo) y se imprime solo eso."""
    today = a.today.date
    start = today - timedelta(days=RECENT - 1)
    rows = []
    for field, label, unit, decimals in (("resting_hr", "Pulso en reposo", "lpm", 0), ("hrv", "VFC de noche", "ms", 0), ("sleep_h", "Sueño", "h", 1),
                                         ("sleep_score", "Nota del sueño (Garmin)", "de 100", 0), ("breath", "Respiración de noche", "por min", 1),
                                         ("respiration", "Respiración del día", "por min", 0), ("stress", "Estrés del día (Garmin)", "de 100", 0),
                                         ("skin_temp", "Temperatura de la piel", "°C sobre su nivel", 1)):
        found = _avg(a, field, start, today)
        if found:
            rows.append(f"<tr><td>{label}</td><td><b>{_num(found[0], decimals)}</b> {unit}</td><td>{_num(found[1], decimals)} a {_num(found[2], decimals)}</td></tr>")
    regular = horarios.regularity(a)
    if regular is not None:
        rows.append(f"<tr><td>Regularidad del sueño</td><td><b>{fmt(regular.index, 0)}</b> de 100</td><td>{escape(regular.level)}</td></tr>")
    h = salud.health(a)
    months = ""
    if h is not None:
        heads = "".join(f"<th>{MONTHS[m.month - 1]}</th>" for m in h.months)
        lines = []
        for s in h.series:
            if any(v is not None for v in s.months):
                cells = "".join(f"<td>{_num(v, s.decimals)}</td>" for v in s.months)
                lines.append(f"<tr><th scope='row'>{escape(s.label)} <small>({escape(s.unit)})</small></th>{cells}</tr>")
        months = (f"<h2>Últimos 12 meses</h2><div class='doc-wide'><table class='doc-months'><thead><tr><th></th>{heads}</tr></thead><tbody>{''.join(lines)}</tbody></table></div>"
                  f"<p>Ejercicio en las últimas 4 semanas: {round(h.cardio_week)} minutos por semana (sin contar fuerza) y fuerza {fmt(h.strength_days, 1)} días por semana.</p>")
    events = _events(a)
    said = (f"<h2>Días con varias señales fuera de lo habitual</h2><p>En los últimos 3 meses, {len(events)} "
            f"{'día' if len(events) == 1 else 'días'} con 3 o más señales a la vez (pulso, VFC, respiración, estrés o temperatura) fuera de lo normal en esta persona: "
            f"{', '.join(fmt_short(d, today) for d in events[-10:])}.</p>" if events else
            "<h2>Días con varias señales fuera de lo habitual</h2><p>Ninguno en los últimos 3 meses.</p>")
    habits = ""
    clear = [e for e in diario.effects(a.journal, a.wellness, today) if e.clear]
    if clear:
        habits = "<h2>Hábitos anotados</h2><ul>" + "".join(f"<li>{escape(diario.NAMES[e.key])}: {escape(e.text())}</li>" for e in clear) + "</ul>"
    return (f"<article class='doc-sheet'><header><h1>Resumen de datos de salud</h1><p>Del {fmt_long(start)[:1].lower()}{fmt_long(start)[1:]} al "
            f"{fmt_long(today)[:1].lower()}{fmt_long(today)[1:]} de {today.year}</p></header>"
            f"<h2>Último mes</h2><table class='doc-now'><thead><tr><th>Dato</th><th>Promedio</th><th>Rango</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
            f"{months}{said}{habits}<footer><p>Datos medidos por un reloj Garmin y resumidos por Pulsar. Son mediciones de un dispositivo de consumo, no de un equipo "
            "médico, y no son un diagnóstico.</p><p>Pulsar · Escrito por Matías Hernán</p></footer></article>")
