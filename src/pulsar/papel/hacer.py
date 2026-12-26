# Escrito por Matías Hernán
"""Arma el PDF del paper y sus páginas como imagen, y los deja en web/papel.

    python -m pulsar.papel.hacer

Necesita LaTeX (pdflatex) y pdftoppm, que vienen con MiKTeX o TeX Live, y Pillow para achicar las imágenes. Solo se usa al cambiar el texto o una regla:
Pulsar no lo necesita para funcionar."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any

from ..formats import fmt
from . import cuentas

HERE = Path(__file__).parent
OUT = HERE.parent / "web" / "papel"
NAME = "hipertrofia"
VERSION = "1.0"
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
CHECKED = 87  # los estudios del gimnasio que se revisaron uno por uno en diciembre de 2026
DPI = 200


def esc(text: str) -> str:
    return re.sub(r"([&%$#_{}])", r"\\\1", text).replace("<", r"\textless{}").replace(">", r"\textgreater{}")


# ------------------------------------------------------------------ las figuras


def fig_map() -> str:
    """El recorrido completo."""
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]},
  you/.style={draw=gris,fill=grisclaro,rounded corners=3pt,align=flush center,inner sep=5pt,text width=2.16cm,minimum height=1.95cm},
  app/.style={draw=azul,fill=azulclaro,rounded corners=3pt,align=flush center,inner sep=5pt,text width=2.16cm,minimum height=1.95cm},
  go/.style={->,line width=0.9pt,color=tinta},back/.style={->,line width=1.3pt,color=naranjo}]
\node[you] (say) {\textbf{Lo que se dice}\\[2pt] días, tiempo, experiencia, equipo y músculos que importan};
\node[app,right=0.6cm of say] (week) {\textbf{La semana}\\[2pt] qué días y qué huecos tiene cada uno};
\node[app,right=0.6cm of week] (ex) {\textbf{Los ejercicios}\\[2pt] uno por hueco, sin dejar partes fuera};
\node[app,right=0.6cm of ex] (sets) {\textbf{Las series}\\[2pt] hasta la meta de cada músculo};
\node[app,right=0.6cm of sets] (today) {\textbf{La sesión de hoy}\\[2pt] peso, repeticiones, esfuerzo y descanso};
\node[you,right=0.6cm of today] (done) {\textbf{Lo que se hace}\\[2pt] se anotan kilos, repeticiones y RPE};
\foreach \a/\b in {say/week,week/ex,ex/sets,sets/today,today/done}\draw[go] (\a) -- (\b);
\draw[back] (done.south) -- ++(0,-0.5) -| node[pos=0.25,below=1pt,color=tinta,align=center] {\textbf{Cada sesión:} ¿sube el peso?} (today.south);
\draw[back] ([xshift=9pt]done.south) -- ++(0,-1.15) -| node[pos=0.25,below=1pt,color=tinta] {\textbf{Cada lunes:} ¿las series de cada músculo alcanzan?} (sets.south);
\end{tikzpicture}"""


# (músculo, el que hizo crecer más, %, el otro, %, estudio)
PAIRS = (
    ("Isquiotibiales", "curl sentado", 14.1, "curl acostado", 9.3, "maeo21"),
    ("Tríceps", "sobre la cabeza", 19.9, "brazos abajo", 13.9, "maeo23"),
    ("Pantorrilla (gemelo lateral)", "de pie", 12.4, "sentado", 1.7, "kinoshita23"),
    ("Recto femoral", "extensión de pierna", 13.2, "prensa", 1.1, "kinoshita26"),
    ("Glúteo mayor", "prensa", 15.4, "extensión de pierna", 0.2, "kinoshita26"),
    ("Brazo (parte de adelante)", "curl", 11.1, "remo", 5.2, "mannarino21"),
)


def fig_parts() -> str:
    lines, y, scale = [], 0.0, 0.205
    for muscle, best, high, other, low, key in PAIRS:
        lines.append(rf"\node[anchor=west,font=\footnotesize\bfseries,inner sep=0] at (0,{y:.2f}) {{{esc(muscle)}~\normalfont\cite{{{key}}}}};")
        for n, (name, value, color) in enumerate(((best, high, "azul"), (other, low, "gris"))):
            at = y - 0.36 - n * 0.31
            lines.append(rf"\fill[{color}] (2.75,{at - 0.11:.2f}) rectangle ({2.75 + value * scale:.3f},{at + 0.11:.2f});")
            lines.append(rf"\node[anchor=east,font=\scriptsize,color=suave,inner sep=0] at (2.65,{at:.2f}) {{{esc(name)}}};")
            lines.append(rf"\node[anchor=west,font=\scriptsize,inner sep=0] at ({2.75 + value * scale + 0.08:.3f},{at:.2f}) {{+{fmt(value)}\%}};")
        y -= 1.14
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def fig_count() -> str:
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]}]
\node[draw=gris,fill=grisclaro,rounded corners=3pt,align=center,inner sep=6pt] (ex) at (0,0) {\textbf{Press de banca}\\ 4 series duras};
\foreach \y/\name/\sets/\c in {0.95/Pecho/4/azul,0/Tríceps/2/azulmedio,-0.95/Hombros/2/azulmedio}{
  \node[anchor=west,inner sep=2pt] (m) at (3.35,\y) {\textbf{\name}};
  \draw[->,line width=0.8pt,color=tinta] (ex.east) -- (3.25,\y);
  \foreach \n in {1,...,\sets}\fill[\c] (4.75+\n*0.34,\y-0.13) rectangle ++(0.26,0.26);
  \node[anchor=west] at (6.5,\y) {\sets};}
\node[color=suave,font=\scriptsize,anchor=south] at (2.35,0.75) {\(\times\,1\)};
\node[color=suave,font=\scriptsize,anchor=south] at (2.55,-0.02) {\(\times\,\frac12\)};
\node[color=suave,font=\scriptsize,anchor=south] at (2.35,-1.35) {\(\times\,\frac12\)};
\end{tikzpicture}"""


def fig_volume(v: dict[str, str]) -> str:
    bars = ((5, 10, 6), (11, 18, 8.5), (19, 29, 10.75), (30, 42, 12.5))  # tramo de series y cuántas extra pide cada aumento
    shades = ("azul", "azul!78!white", "azul!56!white", "azul!36!white")
    parts = []
    for (a, b, extra), shade in zip(bars, shades):
        ink = "white" if a < 19 else "tinta"
        parts.append(rf"\fill[{shade}] (axis cs:{a - 0.35},0) rectangle (axis cs:{b + 0.35},{extra});")
        parts.append(rf"\node[font=\footnotesize\bfseries,color={ink}] at (axis cs:{(a + b) / 2},{extra - 1.1}) {{{fmt(extra, 2 if extra == 10.75 else 1 if extra % 1 else 0)}}};")
        parts.append(rf"\node[font=\scriptsize,anchor=north,color=suave] at (axis cs:{(a + b) / 2},-0.1) {{{a} a {b}}};")
    for key, high in (("meta_nuevo", 6), ("meta_medio", 6), ("meta_avanzado", 8.5)):
        parts.append(rf"\draw[tinta,densely dashed,line width=0.7pt] (axis cs:{v[key]},{high + 0.15}) -- (axis cs:{v[key]},14.2); \node[font=\scriptsize\bfseries,anchor=south] at (axis cs:{v[key]},14.1) {{{v[key]}}};")
    top = v["tope_semana"]
    parts.append(rf"\draw[naranjo,line width=1.3pt] (axis cs:{top},10.9) -- (axis cs:{top},14.2); \node[font=\scriptsize\bfseries,anchor=south] at (axis cs:{top},14.1) {{{top}}};")
    parts.append(r"\node[font=\scriptsize,anchor=south,color=suave] at (axis cs:11,15.5) {metas de Pulsar};\node[font=\scriptsize,anchor=south,color=suave] at (axis cs:20.6,15.5) {tope};")
    return r"""\begin{tikzpicture}
\begin{axis}[width=\columnwidth,height=5.5cm,xmin=3.5,xmax=43,ymin=0,ymax=17,axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},
  xtick=\empty,ytick={0,4,8,12},tick label style={font=\scriptsize},label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},
  xlabel={Series por músculo a la semana},xlabel style={yshift=-10pt},ylabel={Series extra por cada aumento},clip=false]
""" + "\n".join(parts) + "\n\\end{axis}\n\\end{tikzpicture}"


def fig_week(week: list[list[Any]]) -> str:
    lines, scale = [], 0.36
    for i, (name, sets, goal) in enumerate(sorted(week, key=lambda x: -x[1] / x[2])):
        y, short = -i * 0.42, sets < goal - 0.5
        lines.append(rf"\node[anchor=east,font=\footnotesize,inner sep=0] at (-0.12,{y:.2f}) {{{esc(name)}}};")
        lines.append(rf"\fill[{'naranjo' if short else 'azul'}] (0,{y - 0.13:.2f}) rectangle ({sets * scale:.2f},{y + 0.13:.2f});")
        lines.append(rf"\draw[tinta,line width=1.1pt] ({goal * scale:.2f},{y - 0.19:.2f}) -- ({goal * scale:.2f},{y + 0.19:.2f});")
        lines.append(rf"\node[anchor=west,font=\scriptsize,inner sep=0] at (4.75,{y:.2f}) {{{fmt(sets, 1 if sets % 1 else 0)} de {fmt(goal, 0)}}};")
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def fig_rpe() -> str:
    lines = [r"\fill[azulclaro] (5.02,-0.42) rectangle (7.06,1.28);"]
    for i, rpe in enumerate((5, 6, 7, 8, 9, 10)):
        x, left = i * 1.02 + 2.48, 10 - rpe
        ink = "azul" if rpe in (8, 9) else "tinta"
        lines.append(rf"\node[font=\normalsize\bfseries,color={ink}] at ({x:.2f},0.98) {{{rpe}}};")
        for n in range(left):
            lines.append(rf"\draw[{'azul' if rpe in (8, 9) else 'suave'},line width=0.8pt] ({x - (left - 1) * 0.095 + n * 0.19:.3f},0.46) circle (0.07);")
        lines.append(rf"\node[font=\footnotesize,color={ink}] at ({x:.2f},0) {{{left or 'al fallo'}}};")
    lines += [r"\node[font=\footnotesize,color=suave,anchor=west,inner sep=0] at (0,0.98) {RPE};", r"\node[font=\footnotesize,color=suave,anchor=west,inner sep=0] at (0,0) {En reserva};",
              r"\node[font=\scriptsize\bfseries,color=azul,anchor=south] at (6.04,1.28) {meta de Pulsar};",
              r"\draw[suave,line width=0.7pt] (4.05,-0.62) -- (8.05,-0.62) (4.05,-0.55) -- (4.05,-0.69) (8.05,-0.55) -- (8.05,-0.69);",
              r"\node[font=\scriptsize,color=suave] at (6.05,-0.86) {cuentan como series duras};"]
    return "\\begin{tikzpicture}\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def _columns(title: str, rows: list[tuple[str, float, str, str]], top: float, x0: float, *, width: float = 0.62, high: float = 1.75, gap: float = 1.0, y0: float = 0.0) -> list[str]:
    """Columnas con su valor encima: (nombre, valor, texto, color)."""
    out = [rf"\node[anchor=west,font=\scriptsize\bfseries,inner sep=0] at ({x0:.2f},{y0 + high + 0.62:.2f}) {{{title}}};",
           rf"\draw[gris,line width=0.5pt] ({x0:.2f},{y0:.2f}) -- ({x0 + gap * len(rows):.2f},{y0:.2f});"]
    for i, (name, value, said, color) in enumerate(rows):
        x = x0 + gap * (i + 0.5)
        out.append(rf"\fill[{color}] ({x - width / 2:.2f},{y0:.2f}) rectangle ({x + width / 2:.2f},{y0 + value / top * high:.2f});")
        out.append(rf"\node[anchor=south,font=\scriptsize,inner sep=2pt] at ({x:.2f},{y0 + value / top * high:.2f}) {{{said}}};")
        out.append(rf"\node[anchor=north,font=\scriptsize,color=suave,align=center,inner sep=3pt] at ({x:.2f},{y0:.2f}) {{{name}}};")
    return out


def fig_tired() -> str:
    names, colors = (r"al fallo", r"a 1 del fallo", r"a 3 del fallo"), ("naranjo", "azul", "azulmedio")
    speed = _columns(r"Velocidad perdida a los 4 minutos", [(n, v, f"$-${v}\\%", c) for n, v, c in zip(names, (25, 13, 8), colors)], 25, 0, gap=2.55, width=1.3, high=1.5, y0=3.0)
    reps = _columns(r"Repeticiones que se caen de la serie 1 a la 6", [(n, v, f"$-${fmt(v)}", c) for n, v, c in zip(names, (7.6, 5.1, 2.8), colors)], 7.6, 0, gap=2.55, width=1.3, high=1.5)
    return "\\begin{tikzpicture}\n" + "\n".join(speed + reps) + "\n\\end{tikzpicture}"


def fig_rest() -> str:
    data = (("5 minutos", (7.35, 6.70, 6.00, 4.65), "azul", "solid"), ("2 minutos", (7.35, 5.40, 4.45, 3.20), "azulmedio", "solid"), ("1 minuto", (7.70, 4.80, 3.50, 2.20), "naranjo", "solid"))
    lines = []
    for name, reps, color, _ in data:
        points = " ".join(f"({i + 1},{r})" for i, r in enumerate(reps))
        lines.append(rf"\addplot[{color},line width=1.5pt,mark=*,mark size=2pt] coordinates {{{points}}};")
        lines.append(rf"\node[anchor=west,font=\scriptsize,inner sep=5pt] at (axis cs:4,{reps[-1]}) {{{name}: {fmt(reps[-1])}}};")
    return r"""\begin{tikzpicture}
\begin{axis}[width=0.8\columnwidth,height=4.6cm,xmin=0.8,xmax=4.1,ymin=0,ymax=8.6,axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},
  xtick={1,2,3,4},ytick={0,2,4,6,8},tick label style={font=\scriptsize},label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},
  xlabel={Serie},ylabel={Repeticiones},clip=false]
""" + "\n".join(lines) + "\n\\end{axis}\n\\end{tikzpicture}"


def fig_decide(v: dict[str, str]) -> str:
    """El orden en que progresion.py lo decide: retomar, bajar, seguir, aguantar o subir."""
    top, low = v["tope_grandes"], v["base_grandes"]
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]},
  ask/.style={draw=suave,fill=white,rounded corners=9pt,align=flush center,inner sep=5pt,text width=2.68cm,minimum height=1.35cm},
  act/.style={draw=azul,fill=azulclaro,rounded corners=2pt,align=flush center,inner sep=5pt,text width=2.68cm,minimum height=1.3cm},
  go/.style={->,line width=1pt,color=tinta},side/.style={->,line width=0.9pt,color=azul}]
\node[ask] (a) {¿""" + v["pausa_semanas"] + r""" semanas o más sin hacerlo?};
\node[ask,right=0.7cm of a] (b) {¿Bajo """ + low + r""" en dos sesiones seguidas?};
\node[ask,right=0.7cm of b] (c) {¿Todas llegaron a """ + top + r""", o sobró mucho?};
\node[ask,right=0.7cm of c] (d) {¿Amaneció mal hoy?};
\node[act,right=0.7cm of d,draw=naranjo,fill=naranjoclaro] (e) {\textbf{Sube}\\ hasta un """ + v["sube_max"] + r"""\% o un salto, y vuelve cerca de """ + low + r"""};
\node[act,below=0.75cm of a] (a1) {\textbf{Retoma}\\ 5 a 15\% más liviano};
\node[act,below=0.75cm of b] (b1) {\textbf{Baja}\\ y vuelve a subir desde ahí};
\node[act,below=0.75cm of c] (c1) {\textbf{Mismo peso}\\ a buscar una repetición más};
\node[act,below=0.75cm of d] (d1) {\textbf{Aguanta}\\ mismo peso, sin forzar};
\foreach \f/\t/\w in {a/a1/sí,b/b1/sí,c/c1/no,d/d1/sí}\draw[side] (\f) -- node[right,font=\scriptsize\bfseries,color=azul] {\w} (\t);
\foreach \f/\t/\w in {a/b/no,b/c/no,c/d/sí,d/e/no}\draw[go] (\f) -- node[above,font=\scriptsize\bfseries] {\w} (\t);
\end{tikzpicture}"""


def fig_climb(steps: list[dict[str, Any]], v: dict[str, str]) -> str:
    top, low, n = int(v["tope_grandes"]), int(v["base_grandes"]), len(steps)
    kilos = [x["kg"] for x in steps]
    stairs = [f"({i + 0.5},{k})" for i, k in enumerate(kilos)] + [f"({n + 0.5},{kilos[-1]})"]
    lines, first = [], True
    for i, x in enumerate(steps):
        if x["sube"] or first:
            lines.append(rf"\node[anchor=south west,font=\footnotesize\bfseries,inner sep=2pt] at (axis cs:{i + 0.5},{x['kg']}) {{{fmt(x['kg'], 0)} kg}};")
            first = False
    full = [x["sesion"] for x in steps if min(x["reps"]) >= top]
    usual = " ".join(f"({x['sesion']},{min(x['reps'])})" for x in steps if x["sesion"] not in full)
    best = " ".join(f"({s},{top})" for s in full)
    common = (r"width=0.965\textwidth,xmin=0.4,xmax=" + f"{n + 0.6}" + r",axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},tick label style={font=\scriptsize},"
              r"label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},clip=false,ylabel style={align=center}")
    return (r"\begin{tikzpicture}" + "\n" + rf"\begin{{axis}}[name=kilos,{common},height=3.7cm,ymin={min(kilos) - 4:.0f},ymax={max(kilos) + 5:.0f},xtick=\empty,ytick={{50,55,60}},ylabel={{Peso (kg)}}]" + "\n"
            + rf"\addplot[const plot,azul,line width=1.8pt] coordinates {{{' '.join(stairs)}}};" + "\n" + "\n".join(lines) + "\n\\end{axis}\n"
            + rf"\begin{{axis}}[at={{(kilos.below south west)}},anchor=north west,yshift=-0.15cm,{common},height=4.3cm,ymin=0,ymax={top + 2.2},ytick={{0,4,{low},{top}}},"
            + rf"xtick={{1,{','.join(str(i) for i in range(2, n + 1, 2))}}},ybar,bar width=8.5pt,bar shift=0pt,xlabel={{Sesión (dos por semana)}},ylabel={{Repeticiones\\(serie más floja)}}]" + "\n"
            + rf"\addplot[fill=azulmedio,draw=none] coordinates {{{usual}}};" + "\n" + rf"\addplot[fill=naranjo,draw=none] coordinates {{{best}}};" + "\n"
            + rf"\draw[tinta,densely dashed,line width=0.6pt] (axis cs:0.4,{top}) -- (axis cs:{n + 0.6},{top});" + "\n"
            + "\n".join(rf"\node[anchor=south,font=\scriptsize,inner sep=2pt] at (axis cs:{s},{top}) {{\textbf{{las 3 a {top}}}}};" for s in full) + "\n\\end{axis}\n\\end{tikzpicture}")


def fig_trend(steps: list[dict[str, Any]], v: dict[str, str]) -> str:
    """El 1RM estimado de cada sesión y su tendencia: la mediana de las pendientes entre todos los pares."""
    points = [(x["dia"] / 7, x["rm"]) for x in steps]
    slope = median((y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(points) for x2, y2 in points[i + 1:])
    base = median(y - slope * x for x, y in points)
    last = points[-1][0]
    dots = " ".join(f"({x:.2f},{y:.2f})" for x, y in points)
    low, high = min(y for _, y in points), max(y for _, y in points)
    return r"""\begin{tikzpicture}
\begin{axis}[width=\columnwidth,height=5cm,xmin=-0.4,xmax=""" + f"{last + 0.5:.1f},ymin={low - 3:.0f},ymax={high + 4:.0f}" + r""",axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},
  xtick={0,2,...,12},tick label style={font=\scriptsize},label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},xlabel={Semana},ylabel={1RM estimado (kg)},clip=false]
""" + rf"\addplot[naranjo,line width=1.6pt] coordinates {{(0,{base:.2f}) ({last:.2f},{base + slope * last:.2f})}};" + "\n" + rf"\addplot[only marks,mark=*,mark size=1.9pt,azul] coordinates {{{dots}}};" + "\n" + (
        rf"\node[font=\footnotesize,anchor=south east,align=right] at (axis cs:{last * 0.6:.1f},{high - 1.5:.1f}) {{Tendencia: \textbf{{+{v['ej_tendencia']}\%}}\\ en {v['tendencia_semanas']} semanas}};") + "\n\\end{axis}\n\\end{tikzpicture}"


def fig_monday(v: dict[str, str]) -> str:
    more, cap = v["prueba_series"], v["tope_semana"]
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]},
  ask/.style={draw=suave,fill=white,rounded corners=9pt,align=flush center,inner sep=4pt,text width=2.9cm,minimum height=0.98cm},
  act/.style={draw=azul,fill=azulclaro,rounded corners=2pt,align=flush center,inner sep=4pt,text width=3.55cm,minimum height=0.98cm},
  yes/.style={->,line width=1pt,color=azul},no/.style={->,line width=0.8pt,color=suave}]
\node[ask] (a) {¿La fuerza sube?};
\node[ask,below=0.5cm of a] (b) {¿Faltan series para llegar a la meta?};
\node[ask,below=0.5cm of b] (c) {¿La fuerza baja?};
\node[act,draw=naranjo,fill=naranjoclaro,below=0.5cm of c] (d) {\textbf{Prueba con """ + more + r""" más}\\ una vez, sin pasar de """ + cap + r"""};
\node[act,right=0.72cm of a] (a1) {\textbf{Le alcanza}\\ si otro va atrás, le cede """ + more + r"""};
\node[act,right=0.72cm of b] (b1) {\textbf{La meta no se mueve}\\ primero hay que llegar};
\node[act,right=0.72cm of c] (c1) {\textbf{No suma}\\ suele ser cansancio};
\foreach \f/\t in {a/a1,b/b1,c/c1}\draw[yes] (\f) -- node[above,font=\scriptsize\bfseries,color=azul] {sí} (\t);
\foreach \f/\t in {a/b,b/c}\draw[no] (\f) -- node[right,font=\scriptsize,color=suave] {no} (\t);
\draw[no] (c) -- node[right,font=\scriptsize,color=suave] {no, sigue igual} (d);
\end{tikzpicture}"""


def fig_more() -> str:
    left = _columns("Grosor (cm)", [("sigue\\\\en 12", 1.00, "+1,00", "azul"), ("sube\\\\a 19", 0.73, "+0,73", "gris"), ("sube\\\\a 25", 0.87, "+0,87", "gris")], 1.0, 0, gap=1.2, width=0.72)
    right = _columns("Tamaño (cm²)", [("sigue\\\\en 22", 1.6, "+1,6", "azul"), ("sube\\\\a 42", 3.8, "+3,8", "gris"), ("sube\\\\a 52", 4.3, "+4,3", "gris")], 4.3, 4.45, gap=1.2, width=0.72)
    return "\\begin{tikzpicture}\n" + "\n".join(left + right) + "\n\\end{tikzpicture}"


# ------------------------------------------------------------------ las tablas y las referencias

TIMES = {"completo": lambda d: d, "torso-pierna": lambda d: d // 2, "empuje-tiron-pierna": lambda d: d // 3, "mixta": lambda d: 2}


def table_split() -> str:
    from .. import programa
    return "\n".join(rf"{d} & {esc(programa.SPLITS[programa.BY_DAYS[d][0]])} & {TIMES[programa.BY_DAYS[d][0]](d)} \\" for d in sorted(programa.BY_DAYS))


def table_goals(v: dict[str, str]) -> str:
    from .. import avance
    why = {"meta_nuevo": ("Menos de 1 año", "En la zona donde cada serie rinde más"), "meta_medio": ("1 a 3 años", "Con 10 o más se vio algo más de músculo que con menos"),
           "meta_avanzado": ("Más de 3 años", "Dentro de las 12 a 20 que se recomiendan a gente entrenada")}
    return "\n".join(rf"{who} & {v[k]} & {fmt(float(v[k]) * avance.FOCUS_MORE, 0)} & {said} \\" for k, (who, said) in why.items())


def table_week(days: list[dict[str, Any]]) -> str:
    def cell(day: dict[str, Any]) -> str:
        rows = r"\\ ".join(rf"\textbf{{{n}}} & {esc(name)}" for n, name, _, _ in day["ejercicios"])
        return rf"\begin{{tabular}}[t]{{@{{}}r@{{\hspace{{4pt}}}}>{{\raggedright\arraybackslash}}p{{3.98cm}}@{{}}}} {rows} \end{{tabular}}"

    head = " & ".join(rf"\textbf{{{esc(d['nombre'])}}} \nota{{({d['minutos']} min)}}" for d in days)
    return r"\begin{tabular*}{\textwidth}{@{}l@{\extracolsep{\fill}}lll@{}} \toprule " + head + r" \\ \midrule " + " & ".join(map(cell, days)) + r" \\ \bottomrule \end{tabular*}"


def references(order: list[str], partial: set[str]) -> str:
    """Las referencias en el orden en que se citan, con sus títulos originales (referencias.json, sacado de PubMed y Crossref)."""
    known = json.loads((HERE / "referencias.json").read_text(encoding="utf-8"))
    out = []
    for key in order:
        x = known[key]
        who = ", ".join(x["a"][:3]) + (", et al" if len(x["a"]) > 3 else "")
        number = f"({x['i']})" if x.get("i") else ""
        place = esc(f" {x['y']};{x['v']}{number}" + (f":{x['p']}" if x.get("p") else "") + ".") if x.get("v") else f" {x['y']}, publicado en línea." if x.get("y") else ""
        link = f"https://doi.org/{x['doi']}" if x.get("doi") else x.get("url", "")
        url = link.replace("<", "%3C").replace(">", "%3E").replace("%", r"\%").replace("#", r"\#")
        tail = f"doi:{x['doi']}" if x.get("doi") else re.sub(r"^https?://", "", link)
        title = esc(x["t"]) + ("" if x["t"].endswith(("?", ".")) else ".")
        shown = r"\allowbreak ".join(esc(piece) for piece in re.split(r"(?<=[/.\-])", tail))
        out.append(rf"\bibitem{{{key}}}{'*' if key in partial else ''} {esc(who)}. {title} \emph{{{esc(x['j'])}}}.{place}" + (f" {x['nota']}" if x.get("nota") else "")
                   + (rf" \href{{{url}}}{{{shown}}}" if link else ""))
    return "\n".join(out)


def partial_keys() -> set[str]:
    """Los que Pulsar marca «Solo el resumen»."""
    from .. import dashboard
    return {k for k, (text, _) in dashboard.GYM_REFS.items() if text.startswith(dashboard.SUMMARY_ONLY)}


# ------------------------------------------------------------------ armarlo


def tex(data: dict[str, Any], day: date) -> str:
    text = (HERE / f"{NAME}.tex").read_text(encoding="utf-8")
    v = dict(data["valores"])
    v["ej_suma"] = fmt(float(v["ej_reps"]) + float(v["ej_reserva"].replace(",", ".")), 1)
    for name, source in (("m_suma", "ej_suma"), ("m_rm", "ej_rm"), ("m_exacto", "ej_exacto")):
        v[name] = v[source].replace(",", "{,}")  # dentro de una fórmula la coma decimal no lleva espacio
    v["ej_divide"] = str(int(v["ej_meta"]) + int(v["reserva"]))
    pieces = {
        "fig_mapa": fig_map(), "fig_partes": fig_parts(), "fig_cuenta": fig_count(), "fig_volumen": fig_volume(v), "fig_semana": fig_week(data["semana"]["semana"]),
        "fig_rpe": fig_rpe(), "fig_cansancio": fig_tired(), "fig_descanso": fig_rest(), "fig_decide": fig_decide(v), "fig_subida": fig_climb(data["subida"], v),
        "fig_tendencia": fig_trend(data["subida"], v), "fig_lunes": fig_monday(v), "fig_sumar": fig_more(), "tabla_division": table_split(), "tabla_metas": table_goals(v), "tabla_semana": table_week(data["semana"]["dias"]),
    }
    for key, piece in pieces.items():
        text = text.replace(f"<<{key}>>", piece)
    order: list[str] = []
    for group in re.findall(r"\\cite\{([^}]+)\}", text):
        order += [k for k in group.split(",") if k not in order]
    partial = partial_keys() & set(order)
    v |= {"version": VERSION, "fecha": f"{day.day} de {MONTHS[day.month - 1]} de {day.year}", "huella": cuentas.rules(data), "revisados": str(CHECKED),
          "estudios": str(len(order)), "resumenes": str(len(partial)), "completos": str(len(order) - len(partial)), "referencias": references(order, partial)}
    text = re.sub(r"<<(\w+)>>", lambda m: v[m[1]], text)
    return text.replace("²", r"\textsuperscript{2}").replace("½", r"\textonehalf{}").replace("¿", r"\textquestiondown{}").replace("«", r"\guillemotleft{}").replace("»", r"\guillemotright{}").replace("·", r"\textperiodcentered{}")


def build(day: date | None = None, keep: Path | None = None) -> dict[str, Any]:
    data, day = cuentas.everything(), day or date.today()
    # sin la hora ni la zona de este computador: solo el día
    fixed = os.environ | {"SOURCE_DATE_EPOCH": str(int(datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc).timestamp())), "FORCE_SOURCE_DATE": "1"}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        folder = keep or Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{NAME}.tex").write_text(tex(data, day), encoding="utf-8", newline="\n")
        for _ in range(3):  # las citas y las figuras quedan en su lugar a la tercera
            done = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{NAME}.tex"], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace", env=fixed)
            if done.returncode:
                raise SystemExit("LaTeX no pudo armar el paper:\n" + done.stdout[-3000:])
        log = (folder / f"{NAME}.log").read_text(encoding="utf-8", errors="replace")
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", f"{NAME}.pdf", "pagina"], cwd=folder, check=True, capture_output=True)
        pages = sorted(folder.glob("pagina-*.png"))
        OUT.mkdir(parents=True, exist_ok=True)
        for old in OUT.glob(f"{NAME}*"):
            old.unlink()
        shutil.copyfile(folder / f"{NAME}.pdf", OUT / f"{NAME}.pdf")
        for n, page in enumerate(pages, 1):
            shrink(page, OUT / f"{NAME}-{n:02d}.png")
        info = {"paginas": len(pages), "reglas": cuentas.rules(data), "fecha": day.isoformat(), "version": VERSION,
                "huellas": {f.name: hashlib.sha256(f.read_bytes()).hexdigest()[:10] for f in sorted(OUT.glob(f"{NAME}*"))}}
        (OUT / "papel.json").write_text(json.dumps({NAME: info}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        return info | {"avisos": re.findall(r"(?:Overfull \\hbox.*|LaTeX Warning: (?:Citation|Reference).*)", log)}


INKS = ((25, 25, 25), (91, 96, 106), (167, 173, 184), (23, 87, 172), (132, 185, 243), (244, 114, 48))  # los colores del paper


def shrink(page: Path, out: Path) -> None:
    """La página con sus propios colores y los pasos hasta el blanco: pesa la cuarta parte y se ve igual."""
    from PIL import Image
    papers = ((255, 255, 255), (233, 241, 251), (253, 235, 225), (242, 243, 245))
    steps = [tuple(round(c + (w - c) * k / 9) for c, w in zip(ink, (255, 255, 255))) for ink in INKS for k in range(9)]
    colors = list(dict.fromkeys([*papers, *steps]))
    chart = Image.new("P", (1, 1))
    chart.putpalette([c for color in colors for c in color] + [255] * (3 * (256 - len(colors))))
    with Image.open(page) as image:
        image.convert("RGB").quantize(palette=chart, dither=Image.Dither.NONE).save(out, optimize=True)


if __name__ == "__main__":
    print(json.dumps(build(keep=Path(sys.argv[1]) if len(sys.argv) > 1 else None), ensure_ascii=False, indent=1))
