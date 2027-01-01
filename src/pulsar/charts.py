# Escrito por Matías Hernán
"""Los gráficos de Pulsar y los números de cada día, listos para el navegador.

Cada gráfico es una figura chica de Plotly en su propia tarjeta. Los que tienen fechas comparten el
eje de tiempo y los mismos márgenes: al elegir un día (tocando, deslizando el dedo o con las flechas)
se marca en todos a la vez, alineado, y la leyenda de cada uno muestra sus valores de ese día. Eso lo
hace graficos.js con ``day_payload``: los números de cada día, en columnas.

Los colores van como fichas («@ctl», o «@ctl@0.14» con transparencia) que el navegador cambia por
los del tema claro u oscuro: así cada figura viaja una sola vez.
"""

from __future__ import annotations

import html
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean
from typing import Any

from . import analysis, franja, gym, insights, load, reposo, senales, states
from .analysis import Analysis

FONT = '-apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, "Segoe UI", Roboto, sans-serif'

# Colores validados con el verificador de paletas: la categórica, la divergente de los estados
# (div0 a div4) y la escala ordinal de las zonas de pulso (z0 a z4), en los dos temas.
THEMES: dict[str, dict[str, str]] = {
    "light": {
        "surface": "#ffffff", "ink": "#191919", "ink2": "#666666", "grid": "#ececec", "axis": "#c2c2c2",
        "tint": "#f3f3f3", "muted": "#b3b3b3",
        "ctl": "#257de0", "atl": "#f47230", "aerobic": "#00b894", "strength": "#f2a600", "body": "#8b5cf6",
        "pos": "#2370cd", "neg": "#d63c3d",
        "div0": "#1b64be", "div1": "#84b9f3", "div2": "#efefef", "div3": "#f19a9a", "div4": "#c93637",
        "z0": "#84b9f3", "z1": "#519ced", "z2": "#257de0", "z3": "#1b64be", "z4": "#0e3d7e",
    },
    "dark": {
        "surface": "#191919", "ink": "#efefef", "ink2": "#9c9c9c", "grid": "#2a2a2a", "axis": "#474747",
        "tint": "#212121", "muted": "#5e5e5e",
        "ctl": "#338ced", "atl": "#e76624", "aerobic": "#00a888", "strength": "#d28e05", "body": "#9b7bf7",
        "pos": "#519ced", "neg": "#eb6263",
        "div0": "#6aabf1", "div1": "#1b64be", "div2": "#383838", "div3": "#a83a3a", "div4": "#f17d7d",
        "z0": "#1757ac", "z1": "#2370cd", "z2": "#338ced", "z3": "#6aabf1", "z4": "#b6d5f8",
    },
}

# Márgenes iguales en todos los gráficos con fechas: así el mismo día cae en la misma vertical.
MARGIN = {"l": 8, "r": 44, "t": 12, "b": 24, "pad": 0}
TICKS = [  # fechas del eje según el zoom: «8 dic», «dic» o «dic 2026»
    {"dtickrange": [None, "M1"], "value": "%-d %b"},
    {"dtickrange": ["M1", "M3"], "value": "%b"},
    {"dtickrange": ["M3", None], "value": "%b %Y"},
]
WEEK_MS = 6 * 86_400_000  # ancho de la barra de una semana

TYPE_LABELS = {
    "running": "Carrera", "street_running": "Carrera", "track_running": "Pista", "trail_running": "Trail",
    "treadmill_running": "Cinta", "indoor_running": "Carrera bajo techo", "virtual_run": "Carrera virtual",
    "ultra_run": "Ultra", "strength_training": "Fuerza", "hiit": "HIIT", "indoor_cycling": "Bici fija",
    "cycling": "Bici", "road_biking": "Bici de ruta", "mountain_biking": "Mountain bike",
    "virtual_ride": "Bici virtual", "indoor_cardio": "Cardio", "walking": "Caminata", "hiking": "Excursión",
    "stair_climbing": "Escaleras", "lap_swimming": "Piscina", "open_water_swimming": "Aguas abiertas",
    "swimming": "Natación", "elliptical": "Elíptica", "indoor_rowing": "Remo", "rowing": "Remo",
    "yoga": "Yoga", "pilates": "Pilates", "breathwork": "Respiración", "other": "Otra",
}


def type_label(type_key: str) -> str:
    return TYPE_LABELS.get(type_key) or type_key.replace("_", " ").capitalize()


def resolve(value: Any, theme: str) -> Any:
    """Cambia las fichas de color por los colores del tema (lo mismo que hace graficos.js)."""
    if isinstance(value, str) and value.startswith("@"):
        key, _, alpha = value[1:].partition("@")
        color = THEMES[theme][key]
        if not alpha:
            return color
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        return f"rgba({r},{g},{b},{alpha})"
    if isinstance(value, list):
        return [resolve(v, theme) for v in value]
    if isinstance(value, dict):
        return {k: resolve(v, theme) for k, v in value.items()}
    return value


def clean(values: Iterable[float | None], decimals: int | None = None) -> list[float | None]:
    out: list[float | None] = []
    for v in values:
        if v is None or (isinstance(v, float) and not math.isfinite(v)):
            out.append(None)
        else:
            out.append(round(v, decimals) if decimals is not None else v)
    return out


def split_by_sign(
    days: Sequence[date], values: Sequence[float | None]
) -> tuple[list[str], list[float | None], list[str], list[float | None]]:
    """Separa una serie en su parte positiva y negativa, cortando justo en cero.

    Así cada parte se pinta de su color sin huecos ni solapes en los cruces.
    """
    pos_x: list[str] = []
    pos_y: list[float | None] = []
    neg_x: list[str] = []
    neg_y: list[float | None] = []
    previous: tuple[datetime, float] | None = None
    for day, value in zip(days, values):
        stamp = datetime(day.year, day.month, day.day)
        label = day.isoformat()
        if value is None:
            pos_x.append(label), pos_y.append(None), neg_x.append(label), neg_y.append(None)
            previous = None
            continue
        if previous is not None and previous[1] * value < 0:
            fraction = previous[1] / (previous[1] - value)
            crossing = (previous[0] + (stamp - previous[0]) * fraction).replace(microsecond=0)
            text = crossing.strftime("%Y-%m-%d %H:%M:%S")
            pos_x.append(text), pos_y.append(0.0), neg_x.append(text), neg_y.append(0.0)
        if value >= 0:
            pos_x.append(label), pos_y.append(value)
            neg_x.append(label), neg_y.append(0.0 if value == 0 else None)
        else:
            neg_x.append(label), neg_y.append(value)
            pos_x.append(label), pos_y.append(None)
        previous = (stamp, value)
    return pos_x, pos_y, neg_x, neg_y


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 3:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if not sx or not sy:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def comparison(a: Analysis, ours: str, garmin: str) -> tuple[list[float | None], list[float | None], float | None]:
    """Índices (100 = promedio) de una serie de Pulsar y su par de Garmin, y su correlación.

    Solo cuenta lo posterior al arranque del modelo y los días con ambos valores.
    """
    mine = [getattr(d, ours) for d in a.days]
    theirs = [getattr(d, garmin) for d in a.days]
    keep = [d.date > a.warmup_until and m is not None and g is not None for d, m, g in zip(a.days, mine, theirs)]
    pairs = [(m, g) for m, g, k in zip(mine, theirs, keep) if k]
    r = pearson([p[0] for p in pairs], [p[1] for p in pairs]) if pairs else None

    def index(values: Sequence[float | None]) -> list[float | None]:
        base = [v for v, k in zip(values, keep) if v is not None and k]
        avg = sum(base) / len(base) if base else None
        return [None if v is None or not avg else v / avg * 100 for v in values]

    return index(mine), index(theirs), r


# ------------------------------------------------------------------ estructura


@dataclass
class Chart:
    """Un gráfico con su tarjeta: título, explicación, figura y qué muestra su leyenda."""

    id: str
    title: str
    sub: str
    info: str  # qué muestra y cómo leerlo, en palabras simples
    data: list[dict[str, Any]]
    layout: dict[str, Any]
    legend: list[dict[str, Any]]
    time: bool = True  # comparte el eje de días (y se puede ampliar y recorrer)
    fixed: bool = False  # eje vertical fijo: no se reajusta al cambiar el período

    def payload(self) -> dict[str, Any]:
        return {"data": self.data, "layout": self.layout, "legend": self.legend, "time": self.time,
                "fixed": self.fixed, "title": self.title}


def item(label: str, field: str | list[str], color: str, *, d: int = 1, s: bool = False, u: str = "",
         mark: str = "line", trace: int | list[int] | None = None, kind: str = "num") -> dict[str, Any]:
    """Una entrada de leyenda que muestra el valor del día elegido.

    ``field`` es una columna de ``day_payload`` («ctl», «w.km» para la semana del día...); ``kind``
    dice cómo mostrarla: número, estado (con su color), rango («52–66») u horas («7 h 30»).
    """
    out: dict[str, Any] = {"t": label, "f": field, "c": color, "d": d, "m": mark, "k": kind}
    if s:
        out["s"] = True
    if u:
        out["u"] = u
    if trace is not None:
        out["i"] = trace if isinstance(trace, list) else [trace]
    return out


def _layout(height: int, *, y: dict[str, Any] | None = None, top: int | None = None) -> dict[str, Any]:
    small = {"size": 10.5, "color": "@ink2"}
    return {
        "height": height, "autosize": True, "margin": dict(MARGIN, t=MARGIN["t"] if top is None else top),
        "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": FONT, "size": 11, "color": "@ink2"}, "separators": ",.",
        "showlegend": False, "hovermode": False, "dragmode": False, "barmode": "stack", "bargap": 0.25,
        "xaxis": {"type": "date", "automargin": False, "showgrid": False, "showline": True, "linecolor": "@axis",
                  "ticks": "outside", "ticklen": 4, "tickcolor": "@axis", "nticks": 6, "fixedrange": True,
                  "tickfont": small, "tickformatstops": TICKS},
        "yaxis": {"automargin": False, "side": "right", "gridcolor": "@grid", "gridwidth": 1, "zeroline": False,
                  "nticks": 6, "fixedrange": True, "tickfont": small, "showline": False, "ticks": "",
                  "separatethousands": False, **(y or {})},
    }


def _race_days(a: Analysis) -> list[tuple[str, str]]:
    first, last = a.days[0].date.isoformat(), a.days[-1].date.isoformat()
    return sorted((d, n) for d, n, _ in a.races if first <= d <= last)


def _marks(a: Analysis, *, warmup: bool) -> list[dict[str, Any]]:
    """La franja del arranque del modelo y una línea punteada por carrera."""
    shapes: list[dict[str, Any]] = []
    if warmup:
        shapes.append({
            "type": "rect", "xref": "x", "yref": "paper", "x0": (a.days[0].date - timedelta(days=1)).isoformat(),
            "x1": a.warmup_until.isoformat(), "y0": 0, "y1": 1, "fillcolor": "@tint", "line": {"width": 0},
            "layer": "below",
        })
    for day, _ in _race_days(a):
        shapes.append({"type": "line", "xref": "x", "yref": "paper", "x0": day, "x1": day, "y0": 0, "y1": 1,
                       "line": {"color": "@ink2", "width": 1, "dash": "dot"}, "layer": "below"})
    return shapes


def _line(x: list[str], y: list[float | None], name: str, color: str, *, width: float = 2, dash: str = "solid",
          mode: str = "lines", **extra: Any) -> dict[str, Any]:
    return {"type": "scatter", "x": x, "y": y, "name": name, "mode": mode,
            "line": {"color": color, "width": width, "dash": dash}, "connectgaps": False, **extra}


def _signed(days: Sequence[date], values: Sequence[float | None]) -> list[dict[str, Any]]:
    pos_x, pos_y, neg_x, neg_y = split_by_sign(days, values)
    return [
        _line(xs, clean(ys, 3), name, color, fill="tozeroy", fillcolor=f"{color}@0.14")
        for xs, ys, color, name in ((pos_x, pos_y, "@pos", "positivo"), (neg_x, neg_y, "@neg", "negativo"))
    ]


def _dots(x: list[str], y: list[float | None], name: str, color: str, size: int = 7) -> dict[str, Any]:
    return {"type": "scatter", "x": x, "y": y, "name": name, "mode": "markers",
            "marker": {"size": size, "color": color, "line": {"width": 1.5, "color": "@surface"}}}


# ------------------------------------------------------------------ gráficos


def _fitness(a: Analysis, xs: list[str]) -> Chart:
    data = [
        _line(xs, clean((d.ctl for d in a.days), 2), "Fitness", "@ctl", width=2.5),
        _line(xs, clean((d.atl for d in a.days), 2), "Fatiga", "@atl"),
        _line(xs, clean((d.ctl_aerobic for d in a.days), 2), "Fitness aeróbico", "@aerobic", width=1.5, dash="dot"),
        _line(xs, clean((d.ctl_strength for d in a.days), 2), "Fitness fuerza", "@strength", width=1.5, dash="dot"),
    ]
    layout = _layout(230, y={"rangemode": "tozero"}, top=20)
    layout["shapes"] = _marks(a, warmup=True)
    layout["annotations"] = [{"x": day, "y": 1, "xref": "x", "yref": "paper", "yanchor": "bottom", "text": "🏁",
                              "showarrow": False, "font": {"size": 11}} for day, _ in _race_days(a)]
    return Chart(
        "c-ctl", "Fitness y Fatiga", "Tu base de 6 semanas y tu cansancio de la última",
        "Fitness (azul) es tu carga promedio de las últimas 6 semanas: tu base física. Sube despacio si entrenas "
        "constante y baja despacio si paras. Fatiga (naranja) es lo mismo para la última semana y reacciona rápido. "
        "Si la naranja va muy por encima de la azul, acumulas cansancio; si va por debajo, recuperas. Las punteadas "
        "separan el Fitness aeróbico (correr, bici, cinta) del de fuerza y HIIT. Las líneas verticales con 🏁 son "
        "tus carreras, y la franja gris del comienzo es el arranque del modelo: esas semanas valen menos.",
        data, layout,
        [item("Fitness", "ctl", "@ctl", trace=0), item("Fatiga", "atl", "@atl", trace=1),
         item("Aeróbico", "ctla", "@aerobic", mark="dot", trace=2), item("Fuerza", "ctls", "@strength", mark="dot", trace=3)],
    )


def _band_load(a: Analysis, xs: list[str]) -> Chart:
    limits = [franja.limits(d.ctl) for d in a.days]
    band_x, band_y = _band(xs, [low for low, _ in limits], [high for _, high in limits], 1)
    layout = _layout(190, y={"rangemode": "tozero"})
    layout["shapes"] = _marks(a, warmup=True)
    return Chart(
        "c-band", "Tu carga y tu franja", "Tu Fatiga de cada día. La franja es lo que tu cuerpo ya aguanta",
        "La franja sale de tu Fitness: sube si entrenas constante y baja si paras. Con la línea adentro, lo que entrenas calza con lo que "
        "acostumbras. Si la pasa por arriba, llevas bastante más que de costumbre: uno o dos días son normales, pero si sigue, toca bajar el "
        "ritmo. Si queda por debajo, llevas menos: sirve para descansar o para llegar bien a una carrera, y varias semanas así hacen perder "
        "forma. Es la misma idea que la carga aguda de Garmin, con una diferencia: aquí el gimnasio sí cuenta. Salirse un día no quiere decir que te "
        "vayas a lesionar.",
        [{"type": "scatter", "x": band_x, "y": band_y, "name": "Tu franja", "mode": "lines", "fill": "toself",
          "fillcolor": "@ctl@0.14", "line": {"width": 0, "color": "@ctl@0"}, "connectgaps": False},
         _line(xs, clean((d.atl for d in a.days), 2), "Fatiga", "@atl", width=2.25)], layout,
        [item("Fatiga", "atl", "@atl", trace=1), item("Tu franja", ["bandl", "bandh"], "@ctl@0.3", d=0, mark="band", kind="range", trace=0),
         item("Estado", "fatigue", "@ink2", kind="state")],
    )


def _freshness(a: Analysis, days: list[date]) -> Chart:
    layout = _layout(170, y={"zeroline": True, "zerolinecolor": "@axis", "zerolinewidth": 1})
    layout["shapes"] = _marks(a, warmup=True)
    return Chart(
        "c-tsb", "Frescura", "Fitness − Fatiga: arriba descansado de entrenar, abajo cargado",
        "Es tu Fitness menos tu Fatiga. Positiva (azul): estás descansando más de lo que entrenas, buen momento para "
        "competir; a una carrera importante conviene llegar entre +5 y +25. Negativa (roja): estás entrenando fuerte, "
        "lo normal en semanas de carga. El problema es quedarse mucho tiempo muy abajo. Mira solo lo que entrenas: no "
        "sabe cómo dormiste.",
        _signed(days, [d.tsb for d in a.days]), layout,
        [item("Frescura", "tsb", "@pos", s=True, mark="area"), item("Estado", "fatigue", "@ink2", kind="state")],
    )


def _strips(a: Analysis, xs: list[str]) -> Chart:
    data = []
    for field, classes, name, axis in (("phase", states.PHASES, "Fase", "y"), ("fatigue", states.FATIGUE_STATES,
                                                                              "Fatiga", "y2")):
        colors = {k: f"@div{i}" for i, (k, _) in enumerate(classes)}
        values = [getattr(d, field) for d in a.days]
        data.append({"type": "bar", "x": xs, "y": [1 if v else None for v in values], "width": 86_400_000,
                     "yaxis": axis, "name": name, "marker": {"color": [colors.get(v, "@surface") for v in values],
                                                             "line": {"width": 0}}})
    layout = _layout(84, top=6)
    strip = {"range": [0, 1], "showticklabels": False, "showgrid": False, "fixedrange": True, "zeroline": False}
    layout.update(bargap=0, yaxis=dict(layout["yaxis"], domain=[0.54, 1], **strip),
                  yaxis2=dict(layout["yaxis"], domain=[0, 0.46], anchor="x", **strip),
                  xaxis=dict(layout["xaxis"], anchor="y2"), shapes=_marks(a, warmup=False))
    layout["annotations"] = [{
        "text": label, "x": 1, "xref": "paper", "xanchor": "left", "xshift": 6, "y": y, "yref": "paper",
        "showarrow": False, "font": {"size": 10.5, "color": "@ink2"},
    } for label, y in (("Fase", 0.77), ("Fatiga", 0.23))]
    return Chart(
        "c-states", "Fase y Fatiga, día a día", "Arriba, hacia dónde va tu Fitness; abajo, cómo amaneciste",
        "Fase (arriba) compara tu Fitness con el de hace 7 días. Azul: construyendo; el azul intenso es subir más de "
        "10% en una semana, que conviene no sostener mucho tiempo. Gris: mantenimiento. Rojo: bajando; una descarga "
        "corta antes de competir es buena, pero varias semanas en rojo es pérdida de forma. Fatiga (abajo) es tu "
        "Frescura en % de tu Fitness: azul fresco, gris neutral, rojo claro cargado (lo esperable en un bloque de "
        "entrenamiento) y rojo intenso sobrecarga; si se repite varios días seguidos, toca bajar el ritmo.",
        data, layout, [item("Fase", "phase", "@ink2", kind="state"), item("Fatiga", "fatigue", "@ink2", kind="state")],
        fixed=True,
    )


def _daily_load(a: Analysis, xs: list[str]) -> Chart:
    data = [
        {"type": "bar", "x": xs, "y": [round(v) if v > 0 else None for v in (d.load_aerobic for d in a.days)],
         "name": "Aeróbica", "marker": {"color": "@aerobic", "line": {"width": 0}}},
        {"type": "bar", "x": xs, "y": [round(v) if v > 0 else None for v in (d.load_strength for d in a.days)],
         "name": "Fuerza", "marker": {"color": "@strength", "line": {"width": 0}}},
    ]
    layout = _layout(160, y={"rangemode": "tozero"})
    layout["shapes"] = _marks(a, warmup=False)
    return Chart(
        "c-load", "Carga de cada día", "TRIMP: minutos por intensidad, según tu pulso",
        "Cuánto esfuerzo hiciste cada día: los minutos multiplicados por la intensidad según tu pulso, así que el "
        "tiempo a pulso alto pesa mucho más. Las barras altas son fondos largos, competencias o sesiones muy duras; "
        "los días sin barra, descanso.",
        data, layout, [item("Aeróbica", "la", "@aerobic", d=0, mark="bar", trace=0),
                       item("Fuerza", "ls", "@strength", d=0, mark="bar", trace=1)],
    )


def _trend(a: Analysis, days: list[date]) -> Chart:
    layout = _layout(150, y={"range": [-1.05, 1.05], "tickvals": [-1, 0, 1], "zeroline": True,
                             "zerolinecolor": "@axis", "zerolinewidth": 1})
    alone = insights.running_margin(a, a.today.date)
    layout["shapes"] = [{"type": "rect", "xref": "paper", "yref": "y", "x0": 0, "x1": 1, "y0": -alone, "y1": alone, "fillcolor": "@tint", "line": {"width": 0}, "layer": "below"},
                        *_marks(a, warmup=False)]
    return Chart(
        "c-fi", "Tendencia al correr", "Tu eficiencia de las últimas 2 semanas contra las últimas 6",
        "Sobre 0 (azul) avanzas más metros por latido que en las semanas anteriores: estás corriendo mejor. Bajo 0 "
        f"(rojo) te cuesta más de lo normal: cansancio acumulado, {'' if a.heat.runs else 'calor, '}mal sueño, una enfermedad o pérdida de forma. "
        f"{'El calor de cada salida ya está descontado. ' if a.heat.runs else ''}"
        "Va de −1 a +1. La franja gris es lo que se mueve sola, porque ninguna salida sale igual a la anterior: solo fuera de ella hay un cambio claro. Solo cuentan las carreras al aire libre con pulso: en la cinta el "
        "ritmo del reloj no es confiable.",
        _signed(days, [d.trend for d in a.days]), layout, [item("Tendencia", "trend", "@pos", d=2, s=True, mark="area")],
        fixed=True,
    )


def _level(a: Analysis, xs: list[str]) -> Chart:
    runs = [x for x in a.activities if x.ef_adj is not None]
    data = [
        _line(xs, clean((d.level for d in a.days), 4), "Nivel", "@ctl"),
        _dots([r.date for r in runs], clean((r.ef_adj for r in runs), 4), "Cada carrera", "@muted"),
    ]
    layout = _layout(170, y={"tickformat": ".2f"})
    layout["shapes"] = _marks(a, warmup=True)
    return Chart(
        "c-level", "Nivel de corredor", "Metros que avanzas por cada latido sobre tu reposo",
        "Cuántos metros avanzas por cada latido sobre tu pulso de reposo, a una intensidad comparable. Más alto es más "
        "rápido con el mismo esfuerzo. Cada punto gris es una carrera al aire libre; la línea azul es el promedio, que "
        "pesa más lo reciente. Cambia despacio: subir 2 o 3% en un ciclo de entrenamiento ya es mucho.",
        data, layout, [item("Nivel", "level", "@ctl", d=3, trace=0),
                       item("Carrera de ese día", "ef", "@muted", d=3, mark="dot", trace=1)],
    )


def _hrv(a: Analysis, xs: list[str]) -> Chart | None:
    w = [a.wellness.get(x) for x in xs]
    nightly = clean((x.hrv if x else None for x in w), 0)
    if sum(v is not None for v in nightly) < 7:
        return None
    band_x, band_y = _band(xs, [x.hrv_low if x else None for x in w], [x.hrv_high if x else None for x in w])
    data = [
        {"type": "scatter", "x": band_x, "y": band_y, "name": "Tu rango normal", "mode": "lines", "fill": "toself",
         "fillcolor": "@ctl@0.14", "line": {"width": 0, "color": "@ctl@0"}, "connectgaps": False},
        _line(xs, clean((x.hrv_week if x else None for x in w), 0), "Promedio 7 días", "@ctl", width=2.25),
        _dots(xs, nightly, "Anoche", "@muted", size=5),
    ]
    return Chart(
        "c-hrv", "Variabilidad del pulso (VFC)", "En ms, de noche. La franja es tu rango normal",
        "La VFC (HRV en inglés) mide cuánto varía el tiempo entre latidos mientras duermes. Más alta suele indicar que "
        "tu cuerpo está recuperado; cuando el promedio de 7 días (línea azul) cae bajo tu rango normal (la franja), "
        "tu cuerpo está bajo estrés: entrenamiento, poco sueño, alcohol, enfermedad o preocupaciones. Lo que importa "
        "es tu propia tendencia, no compararte con otros. Los puntos son cada noche y varían más que el promedio: uno fuera "
        "de la franja es común, y si es alto suele ser descanso. En corredores recreativos, entrenar fuerte solo los días "
        "con la VFC en su rango dio mejores resultados que seguir un plan fijo.",
        data, _layout(190, y={"rangemode": "normal"}),
        [item("7 días", "hrvw", "@ctl", d=0, u=" ms", trace=1), item("Anoche", "hrv", "@muted", d=0, u=" ms",
                                                                    mark="dot", trace=2),
         item("Tu rango", ["hrvl", "hrvh"], "@ctl@0.3", d=0, u=" ms", mark="band", kind="range", trace=0)],
    )


def _band(xs: Sequence[str], low: Sequence[float | None], high: Sequence[float | None], decimals: int | None = None,
          ) -> tuple[list[str | None], list[float | None]]:
    """Una franja entre dos series: un polígono cerrado por cada tramo de días con ambos valores."""
    out_x: list[str | None] = []
    out_y: list[float | None] = []
    run: list[tuple[str, float, float]] = []

    def close() -> None:
        if len(run) >= 2:
            if out_x:
                out_x.append(None), out_y.append(None)
            out_x.extend([d for d, _, _ in run] + [d for d, _, _ in reversed(run)])
            out_y.extend([h for _, _, h in run] + [lo for _, lo, _ in reversed(run)])
        run.clear()

    for day, lo, hi in zip(xs, low, high):
        if lo is None or hi is None:
            close()
        else:
            run.append((day, round(lo, decimals), round(hi, decimals)))
    close()
    return out_x, out_y


def _resting(a: Analysis, xs: list[str]) -> Chart | None:
    values = clean((w.resting_hr if (w := a.wellness.get(x)) else None for x in xs), 0)
    if sum(v is not None for v in values) < 7:
        return None
    usual = [senales.night(a, date.fromisoformat(x)).get("resting_hr") for x in xs]
    band_x, band_y = _band(xs, [s.low if s else None for s in usual], [s.high if s else None for s in usual], 1)
    return Chart(
        "c-rhr", "Pulso en reposo", "Latidos por minuto, cada mañana. La franja es lo normal en ti",
        "Tu pulso más bajo del día. La línea gruesa es el promedio de 4 semanas, que muestra hacia dónde va. Con buena forma aeróbica tiende a bajar de a poco. Si un día amanece 5 o más "
        "latidos sobre lo habitual, suele ser cansancio, poco sueño, calor, alcohol o el comienzo de un resfrío: "
        "ese día conviene ir suave.",
        [{"type": "scatter", "x": band_x, "y": band_y, "name": "Lo normal en ti", "mode": "lines", "fill": "toself",
          "fillcolor": "@atl@0.14", "line": {"width": 0, "color": "@atl@0"}, "connectgaps": False},
         _line(xs, values, "Pulso en reposo", "@atl@0.55", width=1.25),
         _line(xs, clean(reposo.averages(a, xs), 1), "Promedio 4 semanas", "@atl", width=2.5)], _layout(170, y={"rangemode": "normal"}),
        [item("Reposo", "rhr", "@atl@0.55", d=0, u=" lpm", trace=1), item("4 semanas", "rhrm", "@atl", d=0, u=" lpm", trace=2)],
    )


NIGHT_DAYS = 30  # si el reloj lleva este tiempo sin medir algo, deja de mostrarse
NIGHTLY = {"breath": "resp", "skin_temp": "temp"}  # lo que solo miden algunos relojes -> su columna en ``day_payload``


def records(a: Analysis, key: str) -> bool:
    """Tu reloj mide esto de noche: hay una semana de noches con dato y alguna es reciente."""
    nights = [day for day, w in a.wellness.items() if getattr(w, key) is not None]
    return len(nights) >= 7 and max(nights) >= (a.today.date - timedelta(days=NIGHT_DAYS)).isoformat()


def _nights(a: Analysis, xs: Sequence[str], key: str) -> tuple[list[float | None], list[float | None]]:
    """El valor de cada noche y su promedio de 7 días (con 3 noches o más)."""
    nightly = [getattr(w, key) if (w := a.wellness.get(x)) else None for x in xs]
    week = []
    for i in range(len(nightly)):
        last = [v for v in nightly[max(0, i - 6):i + 1] if v is not None]
        week.append(mean(last) if len(last) >= 3 else None)
    return clean(nightly, 1), clean(week, 2)


def _night_chart(a: Analysis, xs: list[str], key: str, *, title: str, sub: str, info: str, color: str, unit: str,
                 tick: str = "", signed: bool = False) -> Chart | None:
    """Cada noche, su promedio de 7 días y la franja de lo normal en ti. Nada si tu reloj no lo mide."""
    if not records(a, key):
        return None
    nightly, week = _nights(a, xs, key)
    usual = [senales.night(a, date.fromisoformat(x)).get(key) for x in xs]
    band_x, band_y = _band(xs, [s.low if s else None for s in usual], [s.high if s else None for s in usual], 2)
    layout = _layout(170, y={"rangemode": "normal", "ticksuffix": tick, "zeroline": signed, "zerolinecolor": "@axis"})
    name = NIGHTLY[key]
    return Chart(
        f"c-{name}", title, sub, info,
        [{"type": "scatter", "x": band_x, "y": band_y, "name": "Lo normal en ti", "mode": "lines", "fill": "toself",
          "fillcolor": f"{color}@0.14", "line": {"width": 0, "color": f"{color}@0"}, "connectgaps": False},
         _line(xs, week, "Promedio 7 días", color, width=2.25), _dots(xs, nightly, "Anoche", "@muted", size=5)], layout,
        [item("7 días", f"{name}w", color, d=1, s=signed, u=unit, trace=1),
         item("Anoche", name, "@muted", d=1, s=signed, u=unit, mark="dot", trace=2)],
    )


def _respiration(a: Analysis, xs: list[str]) -> Chart | None:
    return _night_chart(
        a, xs, "breath", title="Respiración de noche", sub="Veces por minuto, dormido. La franja es lo normal en ti",
        info="Cuántas veces respiras por minuto mientras duermes. En adultos sanos suele ir de 12 a 19. "
             "Casi no cambia de una noche a otra, así que un aumento se nota: suele subir cuando te estás enfermando, "
             "con fiebre o en altura. Más baja no es mejor ni peor: lo que importa es si se aleja de lo tuyo.",
        color="@ctl", unit=" por min")


def _temperature(a: Analysis, xs: list[str]) -> Chart | None:
    return _night_chart(
        a, xs, "skin_temp", title="Temperatura de la piel",
        sub="En °C, de noche. El 0 es tu nivel de siempre y la franja, lo normal en ti",
        info="Tu reloj mide la temperatura de tu piel mientras duermes y Garmin la compara con la tuya de siempre: +0,5 es medio "
             "grado más que lo habitual. No es la temperatura de tu cuerpo ni sirve para saber si tienes fiebre. Cambia con el "
             "calor de la pieza, la ropa de cama, un entrenamiento tarde, el alcohol o el ciclo menstrual; a veces sube cuando te "
             "estás enfermando. Una noche suelta no dice mucho: fíjate si se mantiene o si coincide con otras señales.",
        color="@atl", unit=" °C", tick="°", signed=True)


def _sleep(a: Analysis, xs: list[str]) -> Chart | None:
    hours = clean((w.sleep_h if (w := a.wellness.get(x)) else None for x in xs), 2)
    if sum(v is not None for v in hours) < 7:
        return None
    layout = _layout(160, y={"rangemode": "tozero", "dtick": 2})
    bars = {"type": "bar", "x": xs, "y": hours, "name": "Sueño", "marker": {"color": "@ctl@0.75", "line": {"width": 0}}}
    legend = [item("Sueño", "sleep", "@ctl", mark="bar", kind="hours")]
    why = ("Dormir es cuando tu cuerpo asimila el entrenamiento. Varias noches cortas seguidas suman cansancio aunque "
           "tu carga de entrenamiento sea baja. ")
    need = clean((w.sleep_need_h if (w := a.wellness.get(x)) else None for x in xs), 2)
    if sum(v is not None for v in need) >= 7:  # tu meta de cada noche, si el reloj la calcula
        line = _line(xs, need, "Necesitabas", "@ink2", width=1.5, dash="dot")
        legend.append(item("Necesitabas", "need", "@ink2", kind="hours"))
        sub = "Horas dormidas cada noche · la línea punteada es lo que necesitabas"
        why += ("La línea punteada es cuánto estima Garmin que necesitabas dormir esa noche, según tu edad, lo que "
                "entrenaste y cómo venías durmiendo. Lo que le falta a la barra para llegar es tu sueño que falta.")
    else:
        line = None
        layout["shapes"] = [{"type": "line", "xref": "paper", "x0": 0, "x1": 1, "yref": "y", "y0": 7, "y1": 7,
                             "line": {"color": "@ink2", "width": 1, "dash": "dash"}}]
        sub = "Horas dormidas cada noche · la línea punteada marca 7 horas"
        why += ("A los adultos se les recomiendan al menos 7 horas (la línea punteada), y a quienes entrenan fuerte, a "
                "menudo más.")
    legend.append(item("Puntaje", "sleeps", "@ink2", d=0, mark="none"))
    return Chart("c-sleep", "Sueño", sub, why, [bars, line] if line else [bars], layout, legend)


def week_starts(a: Analysis) -> list[date]:
    first, last = insights.monday(a.days[0].date), insights.monday(a.days[-1].date)
    return [first + timedelta(weeks=k) for k in range((last - first).days // 7 + 1)]


def _week_x(starts: Sequence[date]) -> list[str]:
    return [f"{(s + timedelta(days=3)).isoformat()} 12:00:00" for s in starts]  # el centro de cada semana


def _volume(a: Analysis, weeks: dict[str, list[Any]]) -> Chart | None:
    if not any(weeks["km"]):
        return None
    x = weeks["x"]
    data = [
        {"type": "bar", "x": x, "y": [v or None for v in weeks["km"]], "width": WEEK_MS, "name": "Kilómetros",
         "marker": {"color": "@ctl", "line": {"width": 0}}},
        _dots(x, [v or None for v in weeks["long"]], "Salida más larga", "@atl", size=8),
    ]
    layout = _layout(180, y={"rangemode": "tozero"})
    layout["shapes"] = _marks(a, warmup=False)
    return Chart(
        "c-volume", "Kilómetros por semana", "Corriendo, de lunes a domingo; el punto es tu salida más larga",
        "Cada barra suma los kilómetros que corriste esa semana y el punto naranjo marca tu salida más larga. "
        "Para progresar sin lesionarte importa sobre todo esa salida: conviene no pasar en más de un 10% la más larga del último mes.",
        data, layout, [item("Semana", "w.km", "@ctl", u=" km", mark="bar", trace=0),
                       item("Más larga", "w.long", "@atl", u=" km", mark="dot", trace=1)],
    )


def _zones(a: Analysis, weeks: dict[str, list[Any]]) -> Chart | None:
    if not any(sum(z) for z in zip(*(weeks[f"z{i}"] for i in range(1, 6)))):
        return None
    data = [{"type": "bar", "x": weeks["x"], "y": [round(v) or None for v in weeks[f"z{i + 1}"]], "width": WEEK_MS,
             "name": f"Zona {i + 1}", "marker": {"color": f"@z{i}", "line": {"width": 0}}} for i in range(5)]
    layout = _layout(190, y={"rangemode": "tozero"})
    layout["shapes"] = _marks(a, warmup=False)
    return Chart(
        "c-zones", "Intensidad por semana", "Minutos en cada zona de pulso de Garmin",
        "Cuánto tiempo pasaste en cada zona de pulso, del más claro (zona 1, muy suave) al más oscuro (zona 5, "
        "máximo). Los corredores de resistencia más rápidos hacen la mayor parte de su tiempo a intensidad baja y "
        "suman volumen sobre todo así; lo duro es una parte chica pero constante. Si casi todo cae en la zona 3, "
        "estás en la «zona gris»: muy fuerte para recuperar y muy suave para mejorar. Tus zonas dependen de cómo las "
        "tengas configuradas en Garmin.",
        data, layout, [item(f"Z{i + 1}", f"w.z{i + 1}", f"@z{i}", d=0, u=" min", mark="bar", trace=i) for i in range(5)],
    )


def _sets(a: Analysis, weeks: dict[str, list[Any]]) -> Chart | None:
    if not any(weeks.get("sets") or ()):
        return None
    layout = _layout(180, y={"rangemode": "tozero"})
    layout["shapes"] = _marks(a, warmup=False)
    return Chart(
        "c-sets", "Series duras por semana", "Gimnasio anotado en Hevy, de lunes a domingo",
        "Cada barra suma tus series efectivas de esa semana con RPE 7 o más (hasta 3 repeticiones en reserva), o sin "
        "RPE anotado; las de calentamiento no cuentan. Para ganar músculo, lo que más pesa es cuántas series cerca "
        "del fallo haces por músculo cada semana; más abajo ves cómo se reparten. Si la barra cae mucho por varias "
        "semanas, estás entrenando menos de lo habitual.",
        [{"type": "bar", "x": weeks["x"], "y": [v or None for v in weeks["sets"]], "width": WEEK_MS,
          "name": "Series duras", "marker": {"color": "@strength", "line": {"width": 0}}}],
        layout, [item("Semana", "w.sets", "@strength", d=0, u=" series", mark="bar", trace=0)],
    )


def _versus(a: Analysis, xs: list[str], chart_id: str, ours: str, garmin: str, our_name: str, garmin_name: str,
            color: str, fields: tuple[str, str]) -> Chart:
    mine, theirs, r = comparison(a, ours, garmin)
    # solo desde que Garmin tiene su par: antes (con Hevy de antes del reloj, por ejemplo) la línea quedaría sola
    first = next((i for i, g in enumerate(theirs) if g is not None), len(theirs))
    mine = [None if i < first else v for i, v in enumerate(mine)]
    sparse = garmin == "vo2max"
    data = [
        _line(xs, clean(theirs, 1), garmin_name, "@muted", mode="lines+markers" if sparse else "lines",
              connectgaps=sparse, marker={"size": 6, "color": "@muted"}),
        _line(xs, clean(mine, 1), our_name, color),
    ]
    layout = _layout(180)
    layout["shapes"] = _marks(a, warmup=True)
    return Chart(
        chart_id, f"{our_name} vs {garmin_name}", f"Índice: 100 = el promedio de cada una · r = {_r(r)}",
        "Garmin calcula con otro método, así que importa que las dos líneas suban y bajen juntas, no que valgan lo "
        "mismo. La correlación r va de −1 a 1: cerca de 1, se mueven igual. No cuenta el arranque del modelo.",
        data, layout, [item(our_name, fields[0], color, d=0, trace=1), item(garmin_name, fields[1], "@muted", d=0,
                                                                          trace=0)],
    )


def _r(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}".replace(".", ",").replace("-", "−")


def _scatter(a: Analysis) -> Chart | None:
    data = []
    for domain, color in ((load.AEROBIC, "@aerobic"), (load.STRENGTH, "@strength")):
        acts = [x for x in a.activities if x.domain == domain and x.trimp is not None and x.garmin_load is not None]
        if acts:
            data.append({
                "type": "scatter", "mode": "markers", "x": [round(x.garmin_load or 0) for x in acts],
                "y": [round(x.trimp or 0) for x in acts], "name": load.DOMAIN_LABELS[domain],
                "customdata": [[html.escape(x.name), x.date] for x in acts],
                "marker": {"size": 8, "color": color, "line": {"width": 1.5, "color": "@surface"}},
                "hovertemplate": "<b>%{customdata[0]}</b><br>%{customdata[1]}<br>TRIMP %{y} · Garmin %{x}<extra></extra>",
            })
    if not data:
        return None
    acts = [x for x in a.activities if x.trimp is not None and x.garmin_load is not None]
    r = pearson([x.trimp for x in acts], [x.garmin_load for x in acts])  # type: ignore[misc]
    small = {"size": 10.5, "color": "@ink2"}
    axis = {"gridcolor": "@grid", "zeroline": False, "tickfont": small, "automargin": True, "rangemode": "tozero"}
    layout = {
        "height": 260, "autosize": True, "margin": {"l": 8, "r": 12, "t": 26, "b": 8},
        "paper_bgcolor": "rgba(0,0,0,0)", "plot_bgcolor": "rgba(0,0,0,0)", "separators": ",.",
        "font": {"family": FONT, "size": 11, "color": "@ink2"}, "hovermode": "closest",
        "hoverlabel": {"bgcolor": "@surface", "bordercolor": "@axis", "font": {"family": FONT, "size": 12, "color": "@ink"}},
        "legend": {"orientation": "h", "x": 0, "y": 1, "yanchor": "bottom", "font": {"size": 11, "color": "@ink2"}},
        "xaxis": dict(axis, title={"text": "Carga de Garmin", "font": small}, showline=True, linecolor="@axis"),
        "yaxis": dict(axis, title={"text": "TRIMP de Pulsar", "font": small}),
    }
    hevy = " y, en las sesiones anotadas en Hevy, también según tu esfuerzo" if a.gym else ""
    return Chart(
        "c-scatter", "Carga de cada actividad: Pulsar vs Garmin", f"Correlación r = {_r(r)}",
        "Cada punto es una actividad. Garmin le da muy poca carga al entrenamiento de fuerza; el TRIMP la calcula "
        f"según tu pulso{hevy}.", data, layout, [], time=False,
    )


# ------------------------------------------------------------------ todo junto


def charts(a: Analysis) -> list[Chart]:
    """Los gráficos de un perfil, en el orden en que se muestran (los que no tienen datos, no van)."""
    days = [d.date for d in a.days]
    xs = [d.isoformat() for d in days]
    weeks = weekly(a)
    built = [
        _fitness(a, xs), _band_load(a, xs), _freshness(a, days), _strips(a, xs), _daily_load(a, xs), _trend(a, days), _level(a, xs),
        _hrv(a, xs), _resting(a, xs), _sleep(a, xs), _respiration(a, xs), _temperature(a, xs),
        _volume(a, weeks), _zones(a, weeks), _sets(a, weeks),
        _versus(a, xs, "c-cmp-atl", "atl", "garmin_acute", "Fatiga", "Garmin aguda", "@atl", ("ia", "iga")),
        _versus(a, xs, "c-cmp-ctl", "ctl", "garmin_chronic", "Fitness", "Garmin crónica", "@ctl", ("ic", "igc")),
        _versus(a, xs, "c-cmp-level", "level", "vo2max", "Nivel", "VO2max de Garmin", "@ctl", ("il", "igl")),
        _scatter(a),
    ]
    return [c for c in built if c is not None]


def weekly(a: Analysis) -> dict[str, list[Any]]:
    """Kilómetros corridos, salida más larga y minutos por zona de cada semana (lunes a domingo)."""
    starts = week_starts(a)
    at = {s: i for i, s in enumerate(starts)}
    km = [0.0] * len(starts)
    longest = [0.0] * len(starts)
    zones = [[0.0] * len(starts) for _ in range(5)]
    for r in insights.runs(a):
        i = at.get(insights.monday(date.fromisoformat(r.date)))
        if i is not None:
            distance = (r.distance_m or 0.0) / 1000
            km[i] += distance
            longest[i] = max(longest[i], distance)
    for x in a.activities:
        i = at.get(insights.monday(date.fromisoformat(x.date)))
        if i is not None and x.zones_s and x.domain == load.AEROBIC:
            for z, seconds in enumerate(x.zones_s):
                zones[z][i] += seconds / 60
    out: dict[str, list[Any]] = {"x": _week_x(starts), "start": [s.isoformat() for s in starts],
                                 "km": clean(km, 1), "long": clean((v or None for v in longest), 1)}
    for z in range(5):
        out[f"z{z + 1}"] = clean(zones[z], 0)
    if a.gym:  # series duras de cada semana, si usa Hevy
        out["sets"] = gym.weekly_hard_sets(a.gym, starts)
    return out


def _pace(seconds: float, meters: float) -> str | None:
    if meters < 500 or seconds <= 0:
        return None
    per_km = round(seconds / meters * 1000)
    return f"{per_km // 60}:{per_km % 60:02d} /km"


def day_payload(a: Analysis) -> dict[str, Any]:
    """Los números de cada día (en columnas), sus actividades y carreras, para «Tu día» y las leyendas."""
    days = a.days
    xs = [d.date.isoformat() for d in days]
    w = [a.wellness.get(x) for x in xs]
    runs_by_day: dict[str, list[float]] = {}
    for x in a.activities:
        if x.ef_adj is not None:
            runs_by_day.setdefault(x.date, []).append(x.ef_adj)
    columns: dict[str, list[float | None]] = {
        "ctl": clean((d.ctl for d in days), 1), "atl": clean((d.atl for d in days), 1),
        "tsb": clean((d.tsb for d in days), 1), "form": clean((d.form for d in days), 0),
        "load": clean((d.load for d in days), 0), "la": clean((d.load_aerobic for d in days), 0),
        "ls": clean((d.load_strength for d in days), 0), "ctla": clean((d.ctl_aerobic for d in days), 1),
        "ctls": clean((d.ctl_strength for d in days), 1), "trend": clean((d.trend for d in days), 2),
        "level": clean((d.level for d in days), 3), "ramp": clean((d.ramp for d in days), 1),
        "ef": clean((mean(runs_by_day[x]) if x in runs_by_day else None for x in xs), 3),
        "hrv": clean((v.hrv if v else None for v in w), 0), "hrvw": clean((v.hrv_week if v else None for v in w), 0),
        "hrvl": clean((v.hrv_low if v else None for v in w), 0), "hrvh": clean((v.hrv_high if v else None for v in w), 0),
        "rhrm": clean(reposo.averages(a, xs), 1),
        "rhr": clean((v.resting_hr if v else None for v in w), 0), "sleep": clean((v.sleep_h if v else None for v in w), 2),
        "sleeps": clean((v.sleep_score if v else None for v in w), 0),
        "need": clean((v.sleep_need_h if v else None for v in w), 2),
    }
    limits = [franja.limits(d.ctl) for d in days]
    columns["bandl"], columns["bandh"] = clean((x for x, _ in limits), 0), clean((x for _, x in limits), 0)
    beyond = [senales.night(a, d.date) for d in days]  # 1 o −1 si esa noche se salió de lo normal en ti
    columns["hrvx"] = [n["hrv"].beyond if "hrv" in n else None for n in beyond]
    for key, name in NIGHTLY.items():
        if records(a, key):  # si tu reloj no lo mide, ni la columna: la página no lo nombra
            columns[name], columns[f"{name}w"] = _nights(a, xs, key)
            columns[f"{name}x"] = [n[key].beyond if key in n else None for n in beyond]
    for keys, ours, garmin in ((("ia", "iga"), "atl", "garmin_acute"), (("ic", "igc"), "ctl", "garmin_chronic"),
                               (("il", "igl"), "level", "vo2max")):
        mine, theirs, _ = comparison(a, ours, garmin)
        columns[keys[0]], columns[keys[1]] = clean(mine, 0), clean(theirs, 0)

    spikes = insights.spikes(a)
    acts: dict[str, list[dict[str, Any]]] = {}
    titles = {w.workout_id: " ".join(w.title.split()) for w in a.gym}  # el nombre de la rutina dice en qué gimnasio fue
    for x in a.activities:
        spike = spikes.get(x.activity_id)
        entry: dict[str, Any] = {
            "n": (titles.get(x.gym.workout_id) if x.gym else None) or x.name, "k": type_label(x.type_key), "d": x.domain,
            "km": round(x.distance_m / 1000, 2) if x.distance_m and x.distance_m >= 100 else None,
            "t": round(x.duration_s or 0), "p": _pace(x.duration_s or 0, x.distance_m or 0) if insights.is_run(x) else None,
            "hr": round(x.avg_hr) if x.avg_hr else None, "trimp": round(x.trimp) if x.trimp is not None else None,
            "spike": [round(spike.pct), spike.level, round(spike.longest_km, 1)] if spike and spike.level else None,
            "drift": round(x.decoupling, 1) if x.decoupling is not None else None,
            "z": [round(s / 60) for s in x.zones_s] if x.zones_s else None,
        }
        if x.gym is not None:  # lo anotado en Hevy: series duras, esfuerzo y cada ejercicio con su mejor serie
            entry["g"] = {"s": x.gym.hard_sets, "e": round(x.gym.effort, 1) if x.gym.effort is not None else None,
                          "f": x.gym.failure, "v": round(x.gym.volume_kg),
                          "m": x.method == analysis.HEVY_ONLY, "x": [list(e) for e in x.gym.exercises[:14]]}
        elif x.method == analysis.TYPICAL:
            entry["est"] = 1  # sesión de fuerza sin Hevy: carga estimada con tu esfuerzo típico
        acts.setdefault(x.date, []).append(entry)
    order = {k: i for i, (k, _) in enumerate(states.PHASES)} | {k: i for i, (k, _) in enumerate(states.FATIGUE_STATES)}
    return {
        "dates": xs, "v": columns, "phase": [d.phase for d in days], "fatigue": [d.fatigue for d in days],
        "labels": dict(states.LABELS), "scale": order, "acts": acts, "races": {d: n for d, n, _ in a.races},
        "w": weekly(a), "warmup": a.warmup_until.isoformat(), "runner": insights.focus(a).runner,
    }


def payload(a: Analysis, drawn: Sequence[Chart] | None = None) -> dict[str, Any]:
    """Todo lo que necesita graficos.js para dibujar los gráficos de un perfil. ``drawn``: los de ``charts``, si ya se hicieron."""
    return {"charts": {c.id: c.payload() for c in (charts(a) if drawn is None else drawn)}, "days": day_payload(a), "themes": THEMES,
            "span": {"first": a.days[0].date.isoformat(), "last": a.days[-1].date.isoformat()}}
