# Escrito por Matías Hernán
"""Los números, las figuras y las tablas del paper de correr.

``values()`` da los que van en el texto, sacados de las mismas reglas que usa Pulsar, y ``example()`` arma con el motor el plan de una persona inventada: corre
25 km por semana, hace 10 km en una hora y tiene 14 semanas hasta una media maratón. Nadie real sale aquí."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from typing import Any

from .. import ajustes, carrera, clima, ejecucion, futuro, insights, molestia
from .. import trote as cuidado
from ..formats import fmt
from .comun import columns, esc

START = date(2026, 1, 5)
WEEKS, DAYS, LONG_DAY = 14, (1, 3, 5, 6), 6
THRESHOLD_HR = 170
RUNNER = carrera.Fitness(3600.0, 25.0, 11.0, 18, 14.0, ("tramos", "pulso", "garmin"))
SHOWN = {"cambios": 1, "umbral": 6, "series": 9, "largo": 9}  # qué sesiones se dibujan: tipo -> semana
QUALITY = ("umbral", "series", "ritmo", "cambios")


# ------------------------------------------------------------------ los números


def pace(v: float) -> str:
    """Minutos por kilómetro."""
    return insights.pace(v).split()[0]


def pct(x: float, digits: int = 0) -> str:
    return fmt(x * 100, digits)


def _hours(seconds: float) -> str:
    """Horas y minutos, al minuto más cercano."""
    minutes = round(seconds / 60)
    return f"{minutes // 60}:{minutes % 60:02d}"


def gained(best: bool, weeks: float) -> float:
    """Cuánto se espera mejorar en ese plazo, con 4 días por semana."""
    return (carrera.BEST_GAIN if best else carrera.GAIN) * (1 - math.exp(-weeks / carrera.GAIN_WEEKS))


def values() -> dict[str, str]:
    """Lo que el texto dice de Pulsar, con el nombre que lleva en trote.tex."""
    two, three = carrera.TAPER[2], carrera.TAPER[3]
    return {
        "riegel": fmt(carrera.RIEGEL, 2), "semanas_tramos": str(carrera.KEPT_DAYS // 7), "semanas_sin_pulso": str(carrera.EFFORT_DAYS // 7), "gana": pct(gained(False, 12), 1), "gana_mejor": pct(gained(True, 12), 1),
        "techo": pct(carrera.GAIN), "techo_mejor": pct(carrera.BEST_GAIN), "semanas_forma": fmt(carrera.GAIN_WEEKS, 0),
        "recargo_maraton": pct(carrera.penalty(carrera.MARATHON, 64)), "recargo_tope": pct(carrera.penalty(carrera.MARATHON, 10)),
        "sube": "10", "sube_poco": "15", "suave_cada": {4: "cuatro"}[carrera.CALM_EVERY], "suave_baja": pct(1 - carrera.CALM), "salto": pct(carrera.WEEK_JUMP - 1),
        "parte_larga": pct(carrera.LONG_SHARE[len(DAYS)]), "larga_mas": pct(insights.SPIKE_SAFE - 1), "tope_media": fmt(carrera.long_cap(carrera.HALF, 9), 0),
        "tope_maraton": fmt(carrera.long_cap(carrera.MARATHON, 9), 0), "tiempo_media": "2 horas y media", "tiempo_maraton": "3 horas y cuarto",
        "conviene_media": fmt(carrera.between(carrera.HALF, carrera.NEED), 0), "conviene_maraton": fmt(carrera.between(carrera.MARATHON, carrera.NEED), 0),
        "meta_media": fmt(carrera.peak_km(carrera.HALF, 6), 0), "meta_maraton": fmt(carrera.peak_km(carrera.MARATHON, 6), 0), "meta_10": fmt(carrera.peak_km(10, 6), 0),
        "suave_bajo": pct(carrera.EASY_LOW), "suave_alto": pct(carrera.EASY_HIGH), "rapido": pct(carrera.FAST_SHARE),
        "baja_1": pct(1 - two[0]), "baja_2": pct(1 - two[1]), "baja_m1": pct(1 - three[0]), "baja_m2": pct(1 - three[1]), "baja_m3": pct(1 - three[2]),
        "dias_calma": str(carrera.CALM_DAYS), "hecho": pct(ejecucion.REP_OK, 1), "bastan": pct(ejecucion.ENOUGH),
        "pausa_dias": str(ajustes.PAUSE_DAYS), "pausa_sesiones": str(ajustes.PAUSE_MISSED), "poco": pct(ajustes.FEW), "carga_dias": str(ajustes.HEAVY_DAYS), "carga_baja": pct(1 - ajustes.LIGHTER),
        "paciencia": str(ajustes.PATIENCE), "paciencia_dias": str(ajustes.PATIENCE_DAYS), "larga_sobra": fmt(ajustes.LONG_LESS, 0), "piso": pct(ajustes.MOST_BELOW),
        "tras_5": str(carrera.RECOVER_DAYS[0][1]), "tras_10": str(carrera.RECOVER_DAYS[1][1]), "tras_media": str(carrera.RECOVER_DAYS[2][1]), "tras_maraton": str(carrera.RECOVER_DAYS[3][1]),
        "mover_dias": str(ajustes.MOVE_DAYS), "record": pct(ajustes.RECORD), "vuelta_1": pct(ajustes.BACK[0][1]), "vuelta_2": pct(ajustes.BACK[1][1]), "exige": pct(ajustes.HARD_ASK), "corrige": pct(ajustes.DAMP),
        "gel_desde": str(futuro.GEL_FROM // 60), "gel_cada": str(futuro.GEL_EVERY), "gel_gramos": str(futuro.GEL_GRAMS), "gel_hora": fmt(futuro.GEL_GRAMS * 60 / futuro.GEL_EVERY, 0),
        "gel_seguido": str(futuro.GEL_LONG_EVERY), "gel_hora_largo": fmt(futuro.GEL_GRAMS * 60 / futuro.GEL_LONG_EVERY, 0), "gel_ultimo": str(futuro.GEL_LAST),
        "dolor_sube": str(molestia.EASY), "dolor_tope": str(molestia.MOST), "dolor_buenas": str(molestia.GOOD), "parejo": pct(cuidado.FLAT_SHARE),
        "calor_desde": fmt(clima.COMFORT, 0), "calor_pulso": fmt(clima.PULSE), "calor_rapido": fmt(clima.EFFORT), "calor_25": pct(clima.Heat().loss(clima.Weather(25.0))),
        "calor_salidas": str(clima.ENOUGH), "calor_calidas": str(clima.ENOUGH_HOT), "calor_calida": fmt(clima.WARM, 0),
    }


def fast_km(steps: Iterable[Mapping[str, Any]]) -> float:
    """Los kilómetros a ritmo: sin el calentamiento, las pausas ni la vuelta a la calma."""
    return sum(fast_km(p["pasos"]) * p["x"] if "x" in p else 0.0 if p["k"] != "rapido" else p["m"] / 1000 if "m" in p else p["s"] * sum(p["v"]) / 2000 for p in steps)


def pieces_of(steps: Iterable[Mapping[str, Any]], easy: float) -> list[list[Any]]:
    """Cada tramo de una sesión: (segundos, velocidad, qué es)."""
    out: list[list[Any]] = []
    for p in steps:
        if "x" in p:
            out += pieces_of(p["pasos"], easy) * p["x"]
            continue
        v = sum(p["v"]) / 2 if "v" in p else easy * 0.85 if p["k"] == "suave" else easy
        out.append([round(p["s"] if "s" in p else p["m"] / v), round(v, 2), "ritmo" if p["k"] == "rapido" else "pausa" if p["k"] == "suave" else "suave"])
    return out


def pacing(km: float, total: float) -> list[tuple[float, float, float, str]]:
    """El reparto del día de la carrera, el mismo de web/futuro.js: (desde, hasta, segundos por km, nombre)."""
    first = max(round(km * 0.14), 1)
    last, end = max(round(km * 0.71), first + 1), 1.0 if km > 30 else 0.992
    slow = total / km * 1.025
    even = (total - first * slow) / (last - first + (km - last) * end)
    return [(0.0, first, slow, "Con calma"), (first, last, even, "Parejo"), (last, km, even * end, "Lo que quede")]


def example() -> dict[str, Any]:
    """El plan que arma Pulsar para la persona inventada, semana por semana."""
    race_day = START + timedelta(weeks=WEEKS, days=-1)
    seen = carrera.outlook(RUNNER, carrera.HALF, WEEKS, len(DAYS))
    target = carrera.nice(seen.likely, carrera.HALF)
    goal = carrera.Goal(race_day, "Media maratón", carrera.HALF, target, DAYS, LONG_DAY)
    hr = (round(THRESHOLD_HR * carrera.EASY_LOW), round(THRESHOLD_HR * carrera.EASY_HIGH))
    sessions, phases, ten_goal = carrera.build(goal, RUNNER, hr, START)
    weeks = []
    for n, phase in enumerate(phases, 1):
        mine = [s for s in sessions if s.week == n]
        runs = [s for s in mine if s.kind != "carrera"]
        fast = sum(fast_km(s.steps) for s in runs)
        long = next((s for s in runs if s.kind == "largo"), None)
        slow_long = long.km - fast_km(long.steps) if long else 0.0
        total = sum(s.km for s in runs)
        weeks.append({"n": n, "fase": phase, "km": round(total, 1), "ritmo": round(fast, 1), "larga": round(slow_long, 1), "suave": round(total - fast - slow_long, 1),
                      "carrera": round(sum(s.km for s in mine) - total, 1), "tiempo_ritmo": round(sum(carrera.paced(s.steps) for s in runs) / max(sum(s.seconds for s in runs), 1), 3),
                      "dias": {str(s.date.weekday()): [s.kind, s.name, s.km, round(fast_km(s.steps), 1)] for s in mine}})
    drawn = {}
    for kind, week in SHOWN.items():
        s = next(x for x in sessions if x.week == week and x.kind == kind)
        drawn[kind] = {"nombre": s.name, "minutos": round(s.seconds / 60), "km": s.km, "tramos": pieces_of(s.steps, RUNNER.easy_speed)}
    speeds = {k: [pace(f(RUNNER.ten_s)), pace(f(ten_goal))] for k, f in
              {"umbral": carrera.threshold_speed, "series": lambda t: carrera.speed(t, 5), "cambios": lambda t: carrera.speed(t, 7)}.items()}
    return {"semanas": weeks, "dibujos": drawn, "ritmos": speeds | {"suave": pace(RUNNER.easy_speed), "carrera": pace(carrera.HALF * 1000 / target)}, "pulso": list(hr),
            "hoy": _hours(seen.now), "razonable": _hours(seen.likely), "ambicioso": _hours(seen.best), "meta": target,
            "diez": [round(RUNNER.ten_s / 60), round(ten_goal / 60)]}


def everything() -> dict[str, Any]:
    return {"valores": values(), "plan": example()}


def numbers(data: Mapping[str, Any]) -> dict[str, str]:
    """Los del código y los del plan inventado."""
    v, plan = dict(data["valores"]), data["plan"]
    weeks = plan["semanas"]
    building = [w for w in weeks if w["fase"] in ("especifica", "puesta")]
    peak = max(weeks, key=lambda w: w["km"])
    share = [w["ritmo"] / w["km"] for w in building]
    longest = max(max((d[2] for d in w["dias"].values() if d[0] == "largo"), default=0.0) for w in weeks)
    v |= {
        "ej_km": fmt(RUNNER.weekly_km, 0), "ej_diez": str(plan["diez"][0]), "ej_diez_meta": str(plan["diez"][1]), "ej_larga": fmt(RUNNER.longest_km, 0), "ej_semanas": str(WEEKS), "ej_hoy": plan["hoy"], "ej_razonable": plan["razonable"],
        "ej_ambicioso": plan["ambicioso"], "ej_meta": _hours(plan["meta"]), "ej_ritmo": plan["ritmos"]["carrera"], "ej_suave": plan["ritmos"]["suave"],
        "ej_pulso_bajo": str(plan["pulso"][0]), "ej_pulso_alto": str(plan["pulso"][1]), "ej_umbral_pulso": str(THRESHOLD_HR),
        "ej_primera": fmt(weeks[0]["km"], 0), "ej_pico": fmt(peak["km"], 0), "ej_pico_semana": str(peak["n"]), "ej_larga_mayor": fmt(longest, 0),
        "ej_ritmo_bajo": pct(min(share)), "ej_ritmo_alto": pct(max(share)), "ej_tiempo_alto": pct(max(w["tiempo_ritmo"] for w in building)),
        "ej_gana": pct(gained(False, WEEKS), 1), "ej_recargo_hoy": pct(carrera.penalty(carrera.HALF, RUNNER.weekly_km)),
        "m_riegel": v["riegel"].replace(",", "{,}"),
    }
    return v


# ------------------------------------------------------------------ las figuras


def fig_map() -> str:
    """El recorrido completo."""
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]},
  you/.style={draw=gris,fill=grisclaro,rounded corners=3pt,align=flush center,inner sep=5pt,text width=2.16cm,minimum height=1.95cm},
  app/.style={draw=azul,fill=azulclaro,rounded corners=3pt,align=flush center,inner sep=5pt,text width=2.16cm,minimum height=1.95cm},
  go/.style={->,line width=0.9pt,color=tinta},back/.style={->,line width=1.3pt,color=naranjo}]
\node[you] (say) {\textbf{La carrera}\\[2pt] distancia, fecha, tiempo que se quiere y días para correr};
\node[app,right=0.6cm of say] (fit) {\textbf{La forma de hoy}\\[2pt] en cuánto se correrían 10 km, según el reloj};
\node[app,right=0.6cm of fit] (weeks) {\textbf{Las semanas}\\[2pt] cuántos kilómetros y qué tan larga la salida larga};
\node[app,right=0.6cm of weeks] (kinds) {\textbf{Las sesiones}\\[2pt] cuáles suaves, cuáles rápidas y qué día va cada una};
\node[app,right=0.6cm of kinds] (today) {\textbf{La sesión de hoy}\\[2pt] pasos, ritmos y pulso, directo al reloj};
\node[you,right=0.6cm of today] (done) {\textbf{Lo que se corre}\\[2pt] el reloj graba ritmo, pulso y distancia};
\foreach \a/\b in {say/fit,fit/weeks,weeks/kinds,kinds/today,today/done}\draw[go] (\a) -- (\b);
\draw[back] (done.south) -- ++(0,-0.5) -| node[pos=0.25,below=1pt,color=tinta,align=center] {\textbf{Cada sesión:} ¿salió al ritmo?} (today.south);
\draw[back] ([xshift=9pt]done.south) -- ++(0,-1.15) -| node[pos=0.25,below=1pt,color=tinta] {\textbf{Cada día:} ¿se corrió lo planeado?, ¿cómo está el cuerpo?} (weeks.south);
\end{tikzpicture}"""


def fig_gains() -> str:
    """Lo que Pulsar espera que se mejore, contra lo que mejoró la gente en los estudios."""
    curve = lambda best: " ".join(f"({w / 2:.1f},{gained(best, w / 2) * 100:.2f})" for w in range(0, 49))  # noqa: E731
    return r"""\begin{tikzpicture}
\begin{axis}[width=\columnwidth,height=5.3cm,xmin=0,xmax=25,ymin=0,ymax=12,axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},
  xtick={0,4,8,12,16,20,24},ytick={0,3,6,9,12},yticklabel={\pgfmathprintnumber{\tick}\%},tick label style={font=\scriptsize},label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},
  xlabel={Semanas de entrenamiento},ylabel={Mejora en 10 km},clip=false]
""" + rf"\addplot[azul,line width=1.7pt] coordinates {{{curve(False)}}};" + "\n" + rf"\addplot[azulmedio,line width=1.7pt] coordinates {{{curve(True)}}};" + r"""
\addplot[only marks,mark=*,mark size=2.6pt,naranjo] coordinates {(12,2.9) (12,6.2)};
\addplot[only marks,mark=square*,mark size=2.4pt,tinta] coordinates {(10,3.5) (10,5.0)};
\node[font=\scriptsize,anchor=south east] at (axis cs:24.5,""" + f"{gained(True, 24) * 100 + 0.35:.2f}" + r""") {ambicioso};
\node[font=\scriptsize,anchor=north east] at (axis cs:24.5,""" + f"{gained(False, 24) * 100 - 0.45:.2f}" + r""") {razonable};
\addplot[only marks,mark=square*,mark size=2.4pt,tinta] coordinates {(1,11.2)}; \node[font=\scriptsize,anchor=west] at (axis cs:1.3,11.2) {Muñoz y cols.};
\addplot[only marks,mark=*,mark size=2.6pt,naranjo] coordinates {(1,10)}; \node[font=\scriptsize,anchor=west] at (axis cs:1.3,10) {Nuuttila y cols.};
\end{axis}
\end{tikzpicture}"""


PHASES = {"base": "Base", "especifica": "Lo que pide la carrera", "puesta": "Puesta a punto"}  # la semana de la carrera es la última de la puesta a punto


def fig_weeks(weeks: list[dict[str, Any]]) -> str:
    """Los kilómetros de cada semana: suaves, larga y a ritmo."""
    step, wide, high = 1.24, 0.8, 0.072
    lines = []
    for k in (20, 40):
        lines.append(rf"\draw[grisclaro,line width=0.8pt] (0,{k * high:.2f}) -- ({step * len(weeks):.2f},{k * high:.2f}); \node[anchor=east,font=\scriptsize,color=suave] at (0,{k * high:.2f}) {{{k}}};")
    lines.append(r"\node[anchor=east,font=\scriptsize,color=suave] at (0,0) {0};")
    for i, w in enumerate(weeks):
        x, y = step * i + (step - wide) / 2, 0.0
        for key, color in (("suave", "azulmedio"), ("larga", "azul"), ("ritmo", "naranjo"), ("carrera", "gris")):
            if w[key] > 0.05:
                lines.append(rf"\fill[{color}] ({x:.2f},{y:.3f}) rectangle ({x + wide:.2f},{y + w[key] * high:.3f});")
                if y:
                    lines.append(rf"\draw[white,line width=0.6pt] ({x:.2f},{y:.3f}) -- ({x + wide:.2f},{y:.3f});")
                y += w[key] * high
        lines.append(rf"\node[anchor=south,font=\scriptsize\bfseries,inner sep=2pt] at ({x + wide / 2:.2f},{y:.3f}) {{{fmt(w['km'] + w['carrera'], 0)}}};")
        lines.append(rf"\node[anchor=north,font=\scriptsize,inner sep=3pt,align=center] at ({x + wide / 2:.2f},0) {{{w['n']}{r'\\ \color{suave}más suave' if w['fase'] == 'suave' else ''}}};")
    lines.append(rf"\draw[gris,line width=0.6pt] (0,0) -- ({step * len(weeks):.2f},0);")
    first = {name: next(i for i, w in enumerate(weeks) if w["fase"] == name) for name in PHASES}
    edges = [*sorted(first.items(), key=lambda x: x[1]), ("", len(weeks))]
    for (name, a), (_, b) in zip(edges, edges[1:]):
        lines.append(rf"\draw[suave,line width=0.7pt] ({step * a + 0.1:.2f},-0.86) -- ({step * b - 0.1:.2f},-0.86); \node[anchor=north,font=\scriptsize\bfseries,inner sep=3pt] at ({step * (a + b) / 2:.2f},-0.86) {{{PHASES[name]}}};")
    keys = (("azulmedio", "suaves"), ("azul", "salida larga"), ("naranjo", "a ritmo"), ("gris", "la carrera"))
    lines += [rf"\fill[{c}] ({0.25 + i * 2.35:.2f},4.05) rectangle ++(0.26,0.2); \node[anchor=west,font=\scriptsize] at ({0.53 + i * 2.35:.2f},4.15) {{{said}}};" for i, (c, said) in enumerate(keys)]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def fig_long() -> str:
    """Lesiones según cuánto pasó la salida a la más larga de los 30 días anteriores (Frandsen y cols., 2025)."""
    rows = [("hasta un\\\\10\\% más", 1.0, "1", "azul"), ("de 10 a\\\\30\\% más", 1.64, "1,64", "azulmedio"), ("de 30 a\\\\100\\% más", 1.52, "1,52", "azulmedio"), ("más del\\\\doble", 2.28, "2,28", "naranjo")]
    return "\\begin{tikzpicture}\n" + "\n".join(columns("Lesiones, contra quien no pasó de un 10\\%", rows, 2.28, 0, gap=2.0, width=1.15, high=2.3)) + "\n\\end{tikzpicture}"


def fig_share(v: Mapping[str, str], weeks: list[dict[str, Any]]) -> str:
    """Qué parte de los kilómetros es suave."""
    mine = [w["ritmo"] / w["km"] for w in weeks if w["fase"] == "especifica"]
    rows = (("Fondistas de élite", 80, "80\\% o más"), ("Planes con más de 90 km", 82, "82\\%"), ("Planes de 65 a 90 km", 76, "76\\%"), ("Planes con menos de 65 km", 78, "78\\%"),
            ("El plan del ejemplo", 100 * (1 - sum(mine) / len(mine)), f"{100 * (1 - sum(mine) / len(mine)):.0f}\\%"))
    lines, scale = [], 0.046
    for i, (name, easy, said) in enumerate(rows):
        y = -i * 0.5 - (0.18 if i == 4 else 0)
        lines.append(rf"\node[anchor=east,font=\scriptsize{r'\bfseries' if i == 4 else ''},inner sep=0] at (-0.12,{y:.2f}) {{{name}}};")
        lines.append(rf"\fill[azul] (0,{y - 0.15:.2f}) rectangle ({easy * scale:.3f},{y + 0.15:.2f}); \fill[naranjo] ({easy * scale + 0.03:.3f},{y - 0.15:.2f}) rectangle ({100 * scale:.3f},{y + 0.15:.2f});")
        lines.append(rf"\node[anchor=west,font=\scriptsize\bfseries,color=white,inner sep=3pt] at (0,{y:.2f}) {{{said}}};")
    lines.append(r"\fill[azul] (0,0.42) rectangle ++(0.24,0.18); \node[anchor=west,font=\scriptsize] at (0.26,0.51) {suave};\fill[naranjo] (1.45,0.42) rectangle ++(0.24,0.18); \node[anchor=west,font=\scriptsize] at (1.71,0.51) {más rápido};")
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def fig_sessions(drawn: Mapping[str, Any], speeds: Mapping[str, Any]) -> str:
    """Cuatro sesiones del plan: el ancho es el tiempo y el alto, la velocidad."""
    said = {"cambios": ("Cambios de ritmo", f"rápido a {speeds['cambios'][0]} por km"), "umbral": ("Umbral", "el ritmo que se aguantaría una hora"),
            "series": ("Series", "el ritmo de una carrera de 5 km"), "largo": ("Salida larga", f"el final a {speeds['carrera']}, el ritmo de la meta")}
    colors = {"suave": "azulmedio", "pausa": "gris", "ritmo": "naranjo"}
    slow, fast = min(p[1] for d in drawn.values() for p in d["tramos"]), max(p[1] for d in drawn.values() for p in d["tramos"])
    lines, wide, gap = [], 4.0, 0.52
    for i, (kind, (title, what)) in enumerate(said.items()):
        d, x0 = drawn[kind], i * (wide + gap)
        total, x = sum(p[0] for p in d["tramos"]), x0
        lines.append(rf"\node[anchor=west,font=\footnotesize\bfseries,inner sep=0] at ({x0:.2f},2.62) {{{title}}}; \node[anchor=west,font=\scriptsize,color=suave,inner sep=0] at ({x0:.2f},2.27) {{{what}}};")
        for seconds, v, what_is in d["tramos"]:
            w, h = seconds / total * wide, 0.42 + 1.4 * (v - slow) / (fast - slow)
            lines.append(rf"\fill[{colors[what_is]}] ({x:.3f},0) rectangle ({x + max(w - 0.015, 0.01):.3f},{h:.3f});")
            x += w
        detail = d["nombre"].replace("Salida larga ", "").replace("Cambios de ritmo ", "").replace("Umbral ", "").replace("Series ", "").replace("×", "$\\times$")
        lines.append(rf"\draw[gris,line width=0.5pt] ({x0:.2f},0) -- ({x0 + wide:.2f},0); \node[anchor=north west,font=\scriptsize,inner sep=0] at ({x0:.2f},-0.12) {{\textbf{{{detail}}}}}; "
                     rf"\node[anchor=north east,font=\scriptsize,color=suave,inner sep=0] at ({x0 + wide:.2f},{-0.44 if kind == 'largo' else -0.12}) {{{_clock(d['minutos'])}}};")
    lines += [rf"\fill[{c}] ({x:.2f},-0.93) rectangle ++(0.26,0.2); \node[anchor=west,font=\scriptsize] at ({x + 0.28:.2f},-0.83) {{{t}}};" for x, c, t in ((0.0, "azulmedio", "suave"), (1.6, "naranjo", "a ritmo"), (3.35, "gris", "pausa"))]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def _clock(minutes: int) -> str:
    return f"{minutes} min" if minutes < 100 else f"{minutes // 60} h {minutes % 60:02d}"


def fig_taper() -> str:
    """Cuánto mejora el rendimiento según lo que baja el volumen antes de competir (Bosquet y cols., 2007)."""
    rows = [("hasta 20\\%", 0.0, "$-$0,02", "gris"), ("21 a 40\\%", 0.27, "0,27", "azulmedio"), ("41 a 60\\%", 0.72, "0,72", "azul"), ("más de 60\\%", 0.27, "0,27", "azulmedio")]
    return "\\begin{tikzpicture}\n" + "\n".join(columns("Mejora al competir (tamaño del efecto)", rows, 0.72, 0, gap=2.0, width=1.15, high=1.9)) + "\n\\end{tikzpicture}"


def fig_race(target: int) -> str:
    """La carrera del ejemplo: tres partes y los geles."""
    parts, scale, lines = pacing(carrera.HALF, target), 17.4 / carrera.HALF, []
    for (a, b, each, name), color, ink in zip(parts, ("azulmedio", "azul", "naranjo"), ("tinta", "white", "tinta")):
        lines.append(rf"\fill[{color}] ({a * scale:.2f},0) rectangle ({b * scale - 0.04:.2f},0.78);")
        lines.append(rf"\node[font=\footnotesize,color={ink},align=center] at ({(a + b) / 2 * scale:.2f},0.39) {{\textbf{{{name}}}\\[-1pt] {int(each // 60)}:{int(each % 60):02d} por km}};")
    for a, _, _, _ in parts:
        lines.append(rf"\node[anchor=south,font=\scriptsize,color=suave,inner sep=2pt] at ({max(a * scale, 0.35):.2f},0.8) {{km {a:.0f}}};")
    lines.append(rf"\node[anchor=south east,font=\scriptsize,color=suave,inner sep=2pt] at (17.4,0.8) {{meta, {_hours(target)}}};")

    def reached(seconds: float) -> float:
        for a, b, each, _ in parts:
            if seconds <= (b - a) * each:
                return a + seconds / each
            seconds -= (b - a) * each
        return carrera.HALF

    every = futuro.GEL_LONG_EVERY if target >= futuro.GEL_LONG else futuro.GEL_EVERY
    for n, minute in enumerate(range(every, (target - futuro.GEL_LAST * 60) // 60 + 1, every), 1):
        km = reached(minute * 60)
        x = km * scale
        lines.append(rf"\draw[tinta,line width=0.8pt] ({x:.2f},-0.04) -- ({x:.2f},-0.3); \node[circle,draw=tinta,line width=0.8pt,fill=white,font=\scriptsize\bfseries,inner sep=1.6pt] at ({x:.2f},-0.5) {{{n}}};")
        lines.append(rf"\node[anchor=west,font=\scriptsize,inner sep=2pt] at ({x + 0.22:.2f},-0.5) {{gel, minuto {minute} (km {fmt(km, 1)})}};")
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def fig_heat() -> str:
    """Cuánto más lento se corre según la temperatura: lo que supone Pulsar y lo medido en dos estudios."""
    line = lambda loss: " ".join(f"({t},{loss(clima.Weather(float(t))) * 100:.2f})" for t in range(5, 36))  # noqa: E731
    return r"""\begin{tikzpicture}
\begin{axis}[width=\columnwidth,height=5.1cm,xmin=5,xmax=36,ymin=0,ymax=12.5,axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},
  xtick={5,10,15,20,25,30,35},ytick={0,3,6,9,12},yticklabel={\pgfmathprintnumber{\tick}\%},tick label style={font=\scriptsize},label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},
  xlabel={Temperatura (°C)},ylabel={Más lento},clip=false]
""" + rf"\addplot[azul,line width=1.7pt] coordinates {{{line(clima.Heat().loss)}}};" + "\n" + rf"\addplot[azulmedio,line width=1.7pt] coordinates {{{line(clima.effort_loss)}}};" + r"""
\addplot[only marks,mark=*,mark size=2.6pt,naranjo] coordinates {(30,7)};
\addplot[only marks,mark=square*,mark size=2.4pt,tinta] coordinates {(34,4)};
\addplot[azul,line width=1.7pt] coordinates {(6,11.8) (7.6,11.8)}; \node[font=\scriptsize,anchor=west] at (axis cs:7.8,11.8) {Pulsar, al mismo pulso};
\addplot[azulmedio,line width=1.7pt] coordinates {(6,10.7) (7.6,10.7)}; \node[font=\scriptsize,anchor=west] at (axis cs:7.8,10.7) {Pulsar, en un tramo rápido};
\addplot[only marks,mark=*,mark size=2.6pt,naranjo] coordinates {(6.8,9.6)}; \node[font=\scriptsize,anchor=west] at (axis cs:7.8,9.6) {Hunter y cols., al mismo esfuerzo suave};
\addplot[only marks,mark=square*,mark size=2.4pt,tinta] coordinates {(6.8,8.5)}; \node[font=\scriptsize,anchor=west] at (axis cs:7.8,8.5) {Leslie y cols., a fondo};
\end{axis}
\end{tikzpicture}"""


def fig_decide(v: Mapping[str, str]) -> str:
    """El orden en que ajustes.py mira el plan cada día."""
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]},
  ask/.style={draw=suave,fill=white,rounded corners=9pt,align=flush center,inner sep=4pt,text width=2.26cm,minimum height=1.62cm},
  act/.style={draw=azul,fill=azulclaro,rounded corners=2pt,align=flush center,inner sep=4pt,text width=2.26cm,minimum height=2.0cm},
  go/.style={->,line width=1pt,color=tinta},side/.style={->,line width=0.9pt,color=azul}]
\node[ask] (a) {¿Toca algo exigente y el cuerpo amaneció mal?};
\node[ask,right=0.54cm of a] (b) {¿""" + v["pausa_dias"] + r""" días o más sin correr?};
\node[ask,right=0.54cm of b] (c) {¿""" + v["carga_dias"] + r""" días con la fatiga muy alta y otra señal?};
\node[ask,right=0.54cm of c] (d) {¿Se saltó la larga o una rápida?};
\node[ask,right=0.54cm of d] (e) {¿No se llegó al ritmo?};
\node[act,right=0.54cm of e,draw=naranjo,fill=naranjoclaro,minimum height=1.62cm] (f) {\textbf{Sigue el plan}\\ y, si sobra, sube un poco};
\node[act,below=0.7cm of a] (a1) {\textbf{Hoy suave}\\ y lo exigente pasa a otro día, si cabe};
\node[act,below=0.7cm of b] (b1) {\textbf{Se rehace}\\ desde lo que se corre hoy};
\node[act,below=0.7cm of c] (c1) {\textbf{Una semana suave}\\ con un """ + v["carga_baja"] + r"""\% menos};
\node[act,below=0.7cm of d] (d1) {\textbf{Se recupera}\\ en un día suave, lejos de otra exigente};
\node[act,below=0.7cm of e] (e1) {\textbf{Ritmos más lentos}\\ si pedían más de lo que hay hoy};
\foreach \f/\t in {a/a1,b/b1,c/c1,d/d1,e/e1}\draw[side] (\f) -- node[right,font=\scriptsize\bfseries,color=azul] {sí} (\t);
\foreach \f/\t in {a/b,b/c,c/d,d/e,e/f}\draw[go] (\f) -- node[above,font=\scriptsize\bfseries] {no} (\t);
\end{tikzpicture}"""


# ------------------------------------------------------------------ las tablas


def table_paces(speeds: Mapping[str, Any], pulse: list[int]) -> str:
    rows = (("Suave", "Se puede conversar", f"{pulse[0]} a {pulse[1]} de pulso (cerca de {speeds['suave']})", ""), ("Ritmo de carrera", "El de la meta", speeds["carrera"], speeds["carrera"]),
            ("Umbral", "Exigente, pero se controla", *speeds["umbral"]), ("Cambios", "Rápido, un minuto", *speeds["cambios"]), ("Series", "Muy exigente", *speeds["series"]))
    return "\n".join(rf"\textbf{{{a}}} & {b} & " + (rf"\multicolumn{{2}}{{p{{2.9cm}}}}{{\raggedright {c}}} \\" if not d else rf"{c} & {d} \\") for a, b, c, d in rows)


def table_plan(weeks: list[dict[str, Any]]) -> str:
    """El plan entero, una fila por semana."""
    def cell(d: list[Any] | None) -> str:
        if d is None:
            return "--"
        kind, name, km, fast = d
        if kind == "carrera":
            return r"\textbf{Media maratón}"
        if kind == "largo":
            return rf"\textbf{{{fmt(km, 1 if km % 1 else 0)} km}}" + (f", {fmt(fast, 0)} a ritmo" if fast else "")
        text = name.replace("Rodaje suave", "Suave").replace("Rodaje con rectas", "Con rectas,").replace("Cambios de ritmo", "Cambios").replace(" a ritmo de carrera", "")
        text = esc(text).replace("×", r"$\times$")
        return rf"\textcolor{{naranjo}}{{\rule[0.15ex]{{0.9ex}}{{0.9ex}}}}~{text}" if kind in QUALITY else text

    return "\n".join(rf"{w['n']}{r'~\nota{suave}' if w['fase'] == 'suave' else ''} & {fmt(w['km'], 0)}{r'~+~carrera' if w['carrera'] else ''} & " + " & ".join(cell(w["dias"].get(str(d))) for d in DAYS) + r" \\" for w in weeks)


def table_back() -> str:
    steps = [rf"{n} & {s.run} min de trote y {s.walk} caminando & {pct(s.share)}\% del tiempo de siempre \\" for n, s in cuidado.STEPS.items()]
    return "\n".join([*steps, rf"{len(steps) + 1} & Seguido y suave & {pct(cuidado.FLAT_SHARE)}\% de los kilómetros \\", rf"{len(steps) + 2} & Todo el plan & Vuelve lo rápido \\"])


def pieces(data: Mapping[str, Any], v: dict[str, str]) -> dict[str, str]:
    plan = data["plan"]
    weeks = plan["semanas"]
    return {
        "fig_mapa": fig_map(), "fig_mejora": fig_gains(), "fig_semanas": fig_weeks(weeks), "fig_larga": fig_long(), "fig_reparto": fig_share(v, weeks), "fig_sesiones": fig_sessions(plan["dibujos"], plan["ritmos"]),
        "fig_puesta": fig_taper(), "fig_carrera": fig_race(plan["meta"]), "fig_calor": fig_heat(), "fig_decide": fig_decide(v), "tabla_ritmos": table_paces(plan["ritmos"], plan["pulso"]), "tabla_plan": table_plan(weeks), "tabla_vuelta": table_back(),
    }
