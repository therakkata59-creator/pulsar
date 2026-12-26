# Escrito por Matías Hernán
"""Las columnas de «Cómo te fue»: qué se dibuja de cada entrenamiento.

* Gimnasio: no lleva columnas, sino la imagen de cada ejercicio (dashboard.py). De aquí sale su cambio en dos palabras.
* Correr: el mismo dibujo de «Por km» (curva.py y huella.py). Las columnas quedan para una salida que tu reloj no grabó punto a punto (el ritmo de cada
  kilómetro) y para el renglón cerrado de una sesión rápida (cada serie contra la franja que pedía, y las que faltaron).
* Cardio con una zona en el nombre: qué parte del tiempo estuviste en ella, contra tus sesiones anteriores y la meta.
* Fuerza sin series anotadas: cuánto duraron tus últimas sesiones.
* Si no hay nada de eso, los minutos en cada zona de pulso; y sin pulso, ningún gráfico.

En los gráficos de varias sesiones, lo nuevo va a la derecha. Aquí solo se decide qué se dibuja: el HTML es de dashboard.py.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from . import ejecucion, entreno, insights, kilometros, leccion
from .analysis import ActivityMetrics, Analysis
from .formats import fmt, fmt_short

BACK = 6  # sesiones que se ven hacia atrás
LOWEST = 0.12  # la columna más lenta también se ve
SPREAD = 60  # segundos por km entre la más alta y la más baja, por lo menos: un ritmo parejo se ve parejo
GRADES = {"top": "bien", "bien": "bien", "ojo": "ojo", "mal": "mal"}


@dataclass(frozen=True)
class Bar:
    label: str  # abajo: el kilómetro, la zona o el día
    value: str  # arriba; "" si no cabe
    height: float  # de 0 a 1; negativa si cuelga
    tone: str  # bien | ojo | mal | hoy | antes | igual | falta
    said: str  # lo mismo, dicho entero para quien no ve el dibujo
    now: bool = False  # es la sesión que se está mirando


@dataclass(frozen=True)
class Chart:
    title: str
    bars: tuple[Bar, ...]
    kind: str  # km | dias | zonas | series
    goal: float | None = None  # a qué altura va la meta, de 0 a 1
    goal_said: str = ""
    band: tuple[float, float] | None = None  # la franja que pedía tu plan, de 0 a 1
    note: str = ""  # qué es la franja


# ------------------------------------------------------------------ gimnasio


def bare(name: str) -> str:
    """El ejercicio sin el equipo: «Peso Muerto Rumano (Barra)» → «Peso Muerto Rumano»."""
    return re.sub(r"\s*\([^)]*\)", "", name).strip() or name


def short_change(e: entreno.Exercise) -> str:
    """El cambio en dos palabras: «+9 reps», «−2,5 kg», «igual» o «nuevo»."""
    if e.tag == "nuevo":
        return "nuevo"
    found = re.match(r"([\d.,]+) (kg|repetici|segundo|serie)\w* (más|menos)( de ayuda)?", e.change)
    if not found:
        return "más fácil" if e.change.endswith("menos esfuerzo") else "más liviano" if e.change.startswith("Más liviano") else "igual"
    n, unit, way, helped = found.groups()
    if e.tag == "mejor" and way == "menos" and not helped:  # con menos peso hiciste tantas más repeticiones que fue mejor
        return "más reps"
    words = {"repetici": "rep" if n == "1" else "reps", "segundo": "s", "serie": "serie" if n == "1" else "series", "kg": "kg"}
    return f"{'+' if way == 'más' else '−'}{n} {words[unit]}{' ayuda' if helped else ''}"


# ------------------------------------------------------------------ correr


def _named(paces: Sequence[float]) -> set[int]:
    """En qué kilómetros se escribe el ritmo: el más rápido, el más lento y las puntas, sin que se tapen."""
    n = len(paces)
    if n <= 6:
        return set(range(n))
    room = 2 if n <= 14 else 4
    out: set[int] = set()
    for i in (min(range(n), key=paces.__getitem__), max(range(n), key=paces.__getitem__), 0, n - 1):
        if all(abs(i - j) >= room for j in out):
            out.add(i)
    return out


def run_chart(run: kilometros.Run) -> Chart | None:
    """El ritmo de cada kilómetro, sin las pausas."""
    if len(run.kms) < 2:
        return None
    paces = [k.pace for k in run.kms]
    fast, wide = min(paces), max(max(paces) - min(paces), SPREAD)
    named, n = _named(paces), len(paces)
    step = 1 if n <= 14 else 2 if n <= 24 else 5
    return Chart("Cada kilómetro: más alto, más rápido", tuple(
        Bar(str(k.n) if k.n == 1 or k.n % step == 0 else "", kilometros.clock(k.pace) if i in named else "", 1 - (k.pace - fast) / wide * (1 - LOWEST),
            GRADES[k.grade], f"kilómetro {k.n}: {kilometros.clock(k.pace)}, {kilometros.GRADES[k.grade].lower()}") for i, k in enumerate(run.kms)), "km")


REP_TONES = {"ritmo": "bien", "rapida": "bien", "cerca": "ojo", "lenta": "mal", "falta": "falta"}
REP_LOW = 0.34  # la más lenta, y el hueco de la que no hiciste


def rep_chart(kind: str, c: ejecucion.Check) -> Chart | None:
    """Cada tramo a ritmo contra lo que pedía tu plan. Uno solo y largo se ve por tercios."""
    if not c.asked or not any(r.speed for r in c.reps):
        return None
    if len(c.reps) == 1:
        r = c.reps[0]
        if not r.thirds:
            return None
        names, rows = ("Al principio", "Al medio", "Al final"), [(v, ejecucion.state(v, *r.asked)) for v in r.thirds]
    else:
        names, rows = tuple(f"{i}{'ª' if kind == 'series' else 'º'}" for i in range(1, len(c.reps) + 1)), [(r.speed, r.state) for r in c.reps]
    paces = [1000 / v if v else None for v, _ in rows]
    low, high = 1000 / c.asked[1], 1000 / c.asked[0]
    known = [p for p in paces if p]
    fast, wide = min(low, *known), max(max(high, *known) - min(low, *known), SPREAD)

    def at(pace: float) -> float:
        return 1 - (pace - fast) / wide * (1 - REP_LOW)

    crowded = len(rows) > 7
    bars = tuple(Bar(name, ("" if crowded and i % 2 else kilometros.clock(p)) if p else "no", at(p) if p else REP_LOW,
                     "ojo" if state == "rapida" and c.story == "apuro" else REP_TONES[state], f"{name}: {kilometros.clock(p) if p else 'sin hacer'}")
                 for i, (name, p, (_, state)) in enumerate(zip(names, paces, rows)))
    asked = f"{kilometros.clock(low)} a {kilometros.clock(high)} por km"
    title = leccion.count(kind, c) if len(c.reps) > 1 else c.text
    return Chart(title, bars, "series", band=(at(high), at(low)), note=f"La franja es lo pedido: {asked}")


# ------------------------------------------------------------------ cardio y fuerza


def _before(a: Analysis, x: ActivityMetrics, same: Callable[[ActivityMetrics], bool]) -> list[ActivityMetrics]:
    """Esa sesión y las parecidas de antes, de la más antigua a la más nueva."""
    found = [y for y in a.activities if (y.date, y.start) <= (x.date, x.start) and (y.duration_s or 0) >= entreno.MIN_MINUTES * 60 and same(y)]
    return sorted(found, key=lambda y: (y.date, y.start))[-BACK:]


def _when(y: ActivityMetrics, today: date) -> str:
    day = date.fromisoformat(y.date)
    ago = (today - day).days
    return "Hoy" if ago == 0 else "Ayer" if ago == 1 else fmt_short(day, today)


def zone_chart(a: Analysis, x: ActivityMetrics, target: int) -> Chart | None:
    """Qué parte del tiempo estuviste en la zona que pedía la sesión."""
    found = _before(a, x, lambda y: entreno.is_cardio(y) and entreno.target_zone(y.name) == target and bool(y.zones_s and sum(y.zones_s)))
    if len(found) < 2:
        return None
    bars = []
    for y in found:
        inside = y.zones_s[target - 1] / sum(y.zones_s) if y.zones_s else 0.0
        when = _when(y, a.today.date)
        bars.append(Bar(when, f"{fmt(inside * 100, 0)}%", inside, "bien" if inside >= entreno.ZONE_IN else "ojo", f"{when}: {fmt(inside * 100, 0)}%", y is x))
    goal = f"meta {fmt(entreno.ZONE_IN * 100, 0)}%"
    return Chart(f"Tiempo en zona {target}", tuple(bars), "dias", entreno.ZONE_IN, goal)


def minutes_chart(a: Analysis, x: ActivityMetrics, same: Callable[[ActivityMetrics], bool]) -> Chart | None:
    """Cuánto duraron tus últimas sesiones de lo mismo."""
    found = _before(a, x, same)
    if len(found) < 2:
        return None
    top = max(y.duration_s or 0 for y in found)
    return Chart("Minutos de tus últimas sesiones", tuple(
        Bar(when := _when(y, a.today.date), fmt((y.duration_s or 0) / 60, 0), (y.duration_s or 0) / top, "hoy" if y is x else "antes",
            f"{when}: {fmt((y.duration_s or 0) / 60, 0)} minutos", y is x) for y in found), "dias")


def pulse_chart(zones: Sequence[float] | None) -> Chart | None:
    """Los minutos en cada zona de pulso: sirve para cualquier sesión con pulso."""
    if not zones or sum(zones) < 60:
        return None
    top = max(zones)
    return Chart("Minutos en cada zona de pulso", tuple(
        Bar(f"Zona {i}", fmt(z / 60, 0), z / top, "hoy", f"zona {i}: {fmt(z / 60, 0)} minutos") for i, z in enumerate(zones, 1)), "zonas")


# ------------------------------------------------------------------ todo junto


def charts(a: Analysis, found: Sequence[entreno.Review], runs: Sequence[kilometros.Run] = ()) -> dict[str, Chart]:
    """El gráfico de cada sesión, por su clave. ``runs``: tus salidas a fondo; vacío si lo tuyo no son los kilómetros."""
    known = {str(r.activity_id): r for r in runs}
    seen = {str(x.activity_id): x for x in a.activities}
    out: dict[str, Chart] = {}
    for r in found:
        if r.exercises:  # con sus imágenes no hace falta un gráfico
            continue
        x, chart = seen.get(r.key), None
        if r.asked is not None and x is not None:
            chart = rep_chart(r.asked_kind, r.asked)
        if chart is None and r.kind == "correr" and r.key in known:
            chart = run_chart(known[r.key])
        elif chart is None and x is not None and r.kind == "cardio":
            target = entreno.target_zone(x.name)
            chart = zone_chart(a, x, target) if target and x.zones_s else None
        elif chart is None and x is not None and r.kind == "fuerza":
            chart = minutes_chart(a, x, insights.is_strength)
        if chart := chart or pulse_chart(r.zones):
            out[r.key] = chart
    return out
