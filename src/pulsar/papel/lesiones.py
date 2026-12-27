# Escrito por Matías Hernán
"""Los números, las figuras y las tablas del paper de lesiones.

``values()`` da los que van en el texto, sacados de las mismas reglas que usa Pulsar, y ``example()`` las hace andar con una persona inventada: le duele una
rodilla, entrena piernas dos días por semana y responde cuánto le molestó. Nadie real sale aquí. La rodilla es la misma que se toca en la app (web/rodilla.js)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .. import molestia, resfrio, rodilla, tendon
from .. import trote as correr
from ..formats import fmt

START = date(2026, 1, 5)
DRAWING = Path(__file__).parent.parent / "web" / "rodilla.js"
RUN_MIN = 45  # la salida de siempre de la figura
# (cuánto molestó, cómo amaneció) en cada sesión de piernas: lunes y jueves
SAID = ((4, "igual"), (3, "igual"), (2, "igual"), (3, "igual"), (2, "mejor"), (5, "igual"), (3, "igual"), (2, "igual"), (6, "peor"), (2, "igual"), (2, "igual"),
        (1, "mejor"), (2, "igual"), (1, "igual"), (1, "igual"), (1, "igual"), (0, "igual"))
EXERCISES = (("Sentadilla con barra", "quadriceps"), ("Prensa de pierna", "quadriceps"), ("Extensión de pierna", "quadriceps"), ("Estocada", "quadriceps"), ("Curl de pierna", "hamstrings"),
             ("Peso muerto rumano", "hamstrings"), ("Hip thrust", "glutes"), ("Elevación de talones", "calves"), ("Press de banca con barra", "chest"), ("Press de hombro", "shoulders"),
             ("Elevación lateral", "shoulders"), ("Dominada", "lats"), ("Remo sentado", "upper_back"), ("Curl con barra", "biceps"), ("Extensión de tríceps", "triceps"))
LOADS = (("Caminar", 0.106), ("Sentadilla a 60°", 0.224), ("Sentadilla búlgara", 0.406), ("Sentadilla completa", 0.428), ("Estocada", 0.471), ("Sentadilla a una pierna", 0.580), ("Saltar con las dos piernas", 0.610),
         ("Correr", 0.612), ("Saltar a una pierna", 0.711))  # Scattone Silva y cols. (2024): el índice de 0 a 1, sin peso encima


# ------------------------------------------------------------------ los números


def pct(x: float) -> str:
    return fmt(x * 100, 0)


def weeks_to(stage: int) -> int:
    """Las semanas que pasan, como mínimo, antes de llegar a esa etapa, partiendo del peso lento."""
    return sum(r.days for r in tendon.RUNGS if 2 <= r.stage < stage) // 7


def values() -> dict[str, str]:
    """Lo que el texto dice de Pulsar, con el nombre que lleva en lesiones.tex."""
    shin, slow, jumps = molestia.RUN_ONLY["canilla"], [r for r in tendon.RUNGS if r.stage == 2], [r for r in tendon.RUNGS if r.jumps]
    one = next(r for r in tendon.RUNGS if r.stage == 1)
    return {
        "facil": str(molestia.EASY), "medio": str(molestia.EASY + 1), "tope": str(molestia.MOST), "mucho": str(molestia.MOST + 1), "buenas": {2: "dos"}[molestia.GOOD], "pasos": {6: "seis"}[molestia.LAST],
        "parte_bajo": pct(molestia.STEPS[1]), "parte_golpe": pct(molestia.STEPS[2]), "parte_medio": pct(molestia.STEPS[3]), "sin_avanzar": str(molestia.SLOW_DAYS), "salto_nuevo": pct(molestia.JUMP - 1),
        "zonas": {12: "doce"}[len(molestia.ZONES)], "series_sano": "dos", "ventaja": {2: "dos"}[rodilla.AHEAD],
        "poco": str(rodilla.LITTLE), "recto": str(rodilla.SQUARE), "cadera_series": str(rodilla.HIP_SETS), "cadera_bajo": str(rodilla.HIP_REPS[0]), "cadera_alto": str(rodilla.HIP_REPS[1]),
        "aguanta": str(tendon.HOLD_S), "aguanta_series": str(one.sets), "tendon_parte": pct(slow[0].part), "tendon_reps": str(slow[0].reps), "tendon_final": str(tendon.RUNGS[-1].reps), "tendon_series": str(slow[0].sets),
        "saltos_1": str(jumps[0].jumps), "saltos_2": str(jumps[-1].jumps), "salto_reps": str(tendon.JUMP_REPS), "prueba": str(tendon.EASY), "hasta_saltos": str(weeks_to(3)), "hasta_rutina": str(weeks_to(4)),
        "consulta_semanas": str(tendon.LONG_DAYS // 7), "repite": str(tendon.AGAIN),
        "parejo": pct(correr.FLAT_SHARE), "canilla_sube": str(shin.easy), "canilla_tope": str(shin.most), "canilla_baja": str(shin.most + 1), "canilla_dias": str(shin.calm), "sale": str(RUN_MIN),
        "resfrio_leve": pct(resfrio.STEPS[2]), "resfrio_vuelta": pct(resfrio.STEPS[1]), "resfrio_dias": str(resfrio.EASIER), "resfrio_semana": str(resfrio.FULL), "resfrio_trote": str(resfrio.JOG[2]),
        "resfrio_trote_corto": str(resfrio.JOG[1]), "resfrio_largo": str(resfrio.LONG),
        "senales_gym": molestia.SIGNS, "senales_correr": correr.SIGNS, "senales_resfrio": resfrio.SIGNS,
    }


def climb() -> list[dict[str, Any]]:
    """Las sesiones de la persona inventada: cuánto le molestó, cómo amaneció y con qué parte de su peso fue cada una."""
    days = [START + timedelta(days=7 * (i // 2) + 3 * (i % 2)) for i in range(len(SAID))]
    log = tuple(molestia.Entry(day, pain, morning) for day, (pain, morning) in zip(days, SAID))
    x = molestia.Ache("rodilla", "izquierda", START, "", SAID[0][0], "poco", log)
    out = []
    for e in log:
        step = x.step_on(e.day)
        out.append({"dia": (e.day - START).days, "dolor": e.pain, "manana": e.morning, "paso": step, "parte": molestia.STEPS[step]})
        if replace(x, log=tuple(o for o in log if o.day <= e.day)).done(e.day):
            break
    return out


def colds() -> dict[str, list[float]]:
    """Con qué parte de tu peso va cada día de un resfrío: uno leve que dura 6 días y uno con fiebre los dos primeros."""
    day = lambda n: START + timedelta(days=n)  # noqa: E731
    mild = resfrio.Cold(START, "", False, (*((day(n), "sigue") for n in range(1, 6)), (day(6), "fue")))
    strong = resfrio.Cold(START, "", True, (*((day(n), "peor") for n in range(1, 3)), (day(3), "sano"), (day(5), "fue")))
    return {"leve": [resfrio.STEPS[mild.step(day(n))] for n in range(12)], "fuerte": [resfrio.STEPS[strong.step(day(n))] for n in range(12)]}


def jogs() -> list[dict[str, int]]:
    """La salida de cada paso, para quien suele correr 45 minutos: la arma el mismo motor."""
    usual = correr.Session("", START, "suave", "", 7.5, RUN_MIN * 60, ({"k": "rodaje", "s": RUN_MIN * 60, "fc": [130, 145]},), 0)
    out = []
    for n, how in correr.STEPS.items():
        made = correr._intervals(None, usual, n, 2.7)  # type: ignore[arg-type]  # el pulso ya viene en la sesión
        out.append({"paso": n, "trota": how.run, "camina": how.walk, "veces": made.steps[1]["x"], "minutos": round(made.seconds / 60)})
    return out


def everything() -> dict[str, Any]:
    return {"valores": values(), "ejemplo": climb(), "resfrio": colds(), "salidas": jogs(),
            "etapas": [[r.stage, r.part, r.sets, r.reps, r.days, r.others, r.jumps] for r in tendon.RUNGS],
            "dobla": {k: [rodilla.bend([k], p) for p in molestia.STEPS[1:]] for k in rodilla.SPOTS},
            "puntos": {k: [s.label, s.may, s.tendon, s.hip] for k, s in rodilla.SPOTS.items()},
            "carga": [[name, *(int(molestia.loads(z, name, muscle)) for z in molestia.ZONES)] for name, muscle in EXERCISES]}


def numbers(data: Mapping[str, Any]) -> dict[str, str]:
    v, seen = dict(data["valores"]), data["ejemplo"]
    down = next(i for i, x in enumerate(seen) if x["dolor"] > molestia.MOST or x["manana"] == "peor")
    same = next(i for i, x in enumerate(seen) if i and molestia.EASY < x["dolor"] <= molestia.MOST)
    return v | {"ej_sesiones": str(len(seen)), "ej_semanas": str(seen[-1]["dia"] // 7 + 1), "ej_baja": str(down + 1), "ej_queda": str(same + 1), "ej_antes": pct(seen[down]["parte"]), "ej_despues": pct(seen[down + 1]["parte"]),
                "ej_parte": pct(seen[0]["parte"]), "ej_dolor": str(seen[0]["dolor"])}


# ------------------------------------------------------------------ las figuras


def _picture(lines: list[str], options: str = "") -> str:
    return f"\\begin{{tikzpicture}}[{options}]\n" + "\n".join(lines) + "\n\\end{tikzpicture}"


def _small(text: str) -> str:
    """Un renglón más, chico y gris: en un nodo cada renglón parte de cero."""
    return rf"\\[-1pt]\scriptsize\color{{suave}}{text}"


def fig_map(v: Mapping[str, str]) -> str:
    """El recorrido completo."""
    return r"""\begin{tikzpicture}[font=\footnotesize,>={Stealth[length=5pt]},
  you/.style={draw=gris,fill=grisclaro,rounded corners=3pt,align=flush center,inner sep=5pt,text width=2.7cm,minimum height=1.95cm},
  app/.style={draw=azul,fill=azulclaro,rounded corners=3pt,align=flush center,inner sep=5pt,text width=2.7cm,minimum height=1.95cm},
  go/.style={->,line width=0.9pt,color=tinta},back/.style={->,line width=1.3pt,color=naranjo}]
\node[you] (say) {\textbf{La molestia}\\[2pt] dónde, de qué lado, cuánto de 0 a 10 y cómo empezó};
\node[app,right=0.65cm of say] (what) {\textbf{Qué se toca}\\[2pt] los ejercicios que cargan esa zona; el resto sigue igual};
\node[app,right=0.65cm of what] (step) {\textbf{El paso}\\[2pt] con qué parte del peso se parte, del """ + v["parte_bajo"] + r""" al 100\%};
\node[app,right=0.65cm of step] (today) {\textbf{La sesión de hoy}\\[2pt] pesos, profundidad y lo que se suma, también en Hevy};
\node[you,right=0.65cm of today] (done) {\textbf{La respuesta}\\[2pt] cuánto molestó y cómo amaneció la zona};
\foreach \a/\b in {say/what,what/step,step/today,today/done}\draw[go] (\a) -- (\b);
\draw[back] (done.south) -- ++(0,-0.55) -| node[pos=0.25,below=1pt,color=tinta] {\textbf{Cada sesión:} ¿sube, se queda o baja?} (step.south);
\end{tikzpicture}"""


def fig_scale(v: Mapping[str, str]) -> str:
    """El dolor de 0 a 10: qué pasa después de cada sesión y de dónde se parte."""
    wide, lines = 0.735, []
    color = lambda n: "azulmedio" if n <= molestia.EASY else "gris" if n <= molestia.MOST else "naranjo"  # noqa: E731
    for n in range(11):
        lines.append(rf"\fill[{color(n)}] ({n * wide:.3f},0) rectangle ({(n + 1) * wide - 0.05:.3f},0.62); \node[font=\small\bfseries] at ({(n + 0.5) * wide - 0.025:.3f},0.31) {{{n}}};")
    groups = ((0, molestia.EASY, "Sube", (f"{v['buenas']} sesiones", "seguidas así"), f"Parte al {v['parte_medio']}\\%"), (molestia.EASY + 1, molestia.MOST, "Se queda", (), f"Parte\\\\al {v['parte_bajo']}\\%"),
              (molestia.MOST + 1, 10, "Baja un paso", ("o si la mañana", "siguiente está peor"), "Esa zona descansa"))
    for a, b, title, more, first in groups:
        x0, x1 = a * wide, (b + 1) * wide - 0.05
        mid = (x0 + x1) / 2
        lines.append(rf"\draw[suave,line width=0.7pt] ({x0:.2f},-0.14) -- ({x1:.2f},-0.14);")
        lines.append(rf"\node[anchor=north,align=center,font=\footnotesize,inner sep=3pt] at ({mid:.2f},-0.16) {{\textbf{{{title}}}" + "".join(_small(m) for m in more) + "};")
        lines.append(rf"\node[anchor=south,align=center,font=\footnotesize,inner sep=3pt] at ({mid:.2f},0.66) {{{first}}};")
    return _picture(lines)


def fig_climb(seen: list[dict[str, Any]]) -> str:
    """La vuelta de la persona inventada, sesión por sesión."""
    step, wide, high, lines = 17.0 / len(seen), 0.72, 2.7, []
    for k in (50, 100):
        lines.append(rf"\draw[grisclaro,line width=0.8pt] (0,{k / 100 * high:.2f}) -- ({step * len(seen):.2f},{k / 100 * high:.2f}); \node[anchor=east,font=\scriptsize,color=suave] at (0,{k / 100 * high:.2f}) {{{k}\%}};")
    for i, x in enumerate(seen):
        mid, bad = step * (i + 0.5), x["dolor"] > molestia.MOST or x["manana"] == "peor"
        color = "naranjo" if bad else "gris" if x["dolor"] > molestia.EASY else "azulmedio"
        lines.append(rf"\fill[azul] ({mid - wide / 2:.2f},0) rectangle ({mid + wide / 2:.2f},{x['parte'] * high:.2f}); \node[anchor=south,font=\scriptsize\bfseries,inner sep=2pt] at ({mid:.2f},{x['parte'] * high:.2f}) {{{pct(x['parte'])}}};")
        lines.append(rf"\node[circle,fill={color},font=\scriptsize\bfseries,inner sep=0pt,minimum size=0.5cm] at ({mid:.2f},-0.42) {{{x['dolor']}}};")
        lines.append(rf"\node[anchor=north,font=\scriptsize,color=suave,inner sep=2pt] at ({mid:.2f},-0.76) {{{i + 1}}};")
    lines.append(rf"\draw[gris,line width=0.6pt] (0,0) -- ({step * len(seen):.2f},0); \node[anchor=east,font=\scriptsize,color=suave] at (0,-0.42) {{dolor}}; \node[anchor=east,font=\scriptsize,color=suave] at (0,-0.93) {{sesión}};")
    x = 0.1
    for color, said, far in (("azul", "parte del peso de siempre", 4.1), ("azulmedio", f"{molestia.EASY} o menos", 2.2), ("gris", f"{molestia.EASY + 1} o {molestia.MOST}", 1.7), ("naranjo", f"{molestia.MOST + 1} o más, o peor al otro día", 0)):
        mark = rf"\fill[{color}] ({x:.2f},3.45) rectangle ++(0.26,0.2);" if color == "azul" else rf"\fill[{color}] ({x + 0.13:.2f},3.55) circle (0.12);"
        lines.append(mark + rf" \node[anchor=west,font=\scriptsize] at ({x + 0.28:.2f},3.55) {{{said}}};")
        x += far
    return _picture(lines)


def fig_zones(rows: list[list[Any]]) -> str:
    """Qué ejercicio carga cada zona."""
    names = [z.label for z in molestia.ZONES.values()]
    wide, tall, lines = 0.405, 0.4, []
    for i, name in enumerate(names):
        x = (i + 0.5) * wide
        lines.append(rf"\node[anchor=west,rotate=60,font=\scriptsize,inner sep=1pt] at ({x:.2f},0.12) {{{name}}};")
    for r, (name, *marks) in enumerate(rows):
        y = -(r + 0.5) * tall
        if r % 2 == 0:
            lines.append(rf"\fill[grisclaro] (-3.35,{y - tall / 2:.2f}) rectangle ({len(names) * wide:.2f},{y + tall / 2:.2f});")
        lines.append(rf"\node[anchor=east,font=\scriptsize,inner sep=2pt] at (-0.02,{y:.2f}) {{{name}}};")
        for i, on in enumerate(marks):
            x = (i + 0.5) * wide
            lines.append(rf"\fill[azul] ({x:.2f},{y:.2f}) circle (0.115);" if on else rf"\fill[gris] ({x:.2f},{y:.2f}) circle (0.025);")
    return _picture(lines)


STYLES = {"kn-skin": "fill=grisclaro,draw=gris,line width=0.5pt", "kn-muscle": "fill=gris!55,draw=white,line width=0.8pt", "kn-fiber": "draw=gris,line width=0.35pt", "kn-bone": "fill=white,draw=gris,line width=0.4pt", "kn-tendon": "fill=white,draw=gris,line width=0.4pt"}
PART = "fill=azulmedio,draw=azul,line width=0.5pt"
NUMBERS = {"arriba": 1, "rotula": 2, "abajo": 3, "afuera": 4, "adentro": 5, "atras": 6}


def _knee(name: str) -> list[tuple[str, str]]:
    """Las piezas de una vista de la rodilla, sacadas del dibujo de la app: (estilo, trazo)."""
    text = DRAWING.read_text(encoding="utf-8")
    inside = re.search(rf"const {name} = `(.*?)`", text, re.S)
    found = re.findall(r'<path class="([\w-]+)"( data-part="\w+")? d="([^"]+)"', inside[1] if inside else "")
    return [(PART if touched else STYLES[css], d) for css, touched, d in found]


def _spots() -> dict[str, tuple[int, int, int]]:
    line = re.search(r"const SPOTS = \{(.*?)\};", DRAWING.read_text(encoding="utf-8"))
    return {k: (int(v), int(x), int(y)) for k, v, x, y in re.findall(r"(\w+): \[(\d), (\d+), (\d+)\]", line[1] if line else "")}


def _leg(x: float, degrees: int, title: str, more: tuple[str, ...]) -> list[str]:
    """La pierna de lado, doblada hasta ahí: en azul lo que se usa y en naranjo lo que no."""
    to = degrees or 120
    bone = lambda d, far: f"({x:.2f}+{far:.2f}*cos({90 - d}),{far:.2f}*sin({90 - d}))"  # noqa: E731
    at = lambda d, far: bone(d, far).replace("(", "({", 1).replace(",", "},{", 1)[:-1] + "})"  # noqa: E731
    out = [rf"\draw[grisclaro,line width=7pt,line cap=round] ({x:.2f},0) -- ({x:.2f},1.25);", rf"\draw[gris,line width=7pt,line cap=round] ({x:.2f},-1.45) -- ({x:.2f},0);",
           rf"\draw[azul,line width=2.2pt] {at(0, 0.72)} arc[start angle=90,end angle={90 - to},radius=0.72];"]
    if degrees:
        out.append(rf"\draw[naranjo,line width=2.2pt,dash pattern=on 2.5pt off 2pt] {at(to, 0.72)} arc[start angle={90 - to},end angle=-40,radius=0.72];")
    out += [rf"\draw[suave,line width=7pt,line cap=round] ({x:.2f},0) -- {at(to, 1.25)};", rf"\fill[white,draw=suave,line width=0.7pt] ({x:.2f},0) circle (0.15);",
            rf"\node[anchor=north,align=center,font=\footnotesize,inner sep=2pt] at ({x + 0.3:.2f},-1.75) {{\textbf{{{title}}}{''.join(_small(m) for m in more)}}};"]
    return out


def fig_knee() -> str:
    """La rodilla de frente y por atrás, con los seis puntos, y hasta dónde se dobla."""
    k, lines, views = 0.0215, [], {0: 0.0, 1: 4.75}
    for view, name in ((0, "FRONT"), (1, "BACK")):
        unit = k / 0.0351459804  # las piezas van en puntos
        lines.append(rf"\begin{{scope}}[shift={{({views[view]:.2f},0)}},xscale={unit:.4f},yscale={-unit:.4f}]\clip (0,3pt) rectangle (200pt,247pt);")
        lines += [rf"\path[{style}] svg {{{d}}};" for style, d in _knee(name)]
        lines.append(r"\end{scope}")
        lines.append(rf"\node[anchor=north,font=\scriptsize,color=suave] at ({views[view] + 100 * k:.2f},{-250 * k - 0.02:.2f}) {{{'La derecha, de frente' if view == 0 else 'Por atrás'}}};")
    for key, (view, x, y) in _spots().items():
        lines.append(rf"\node[circle,fill=white,draw=naranjo,line width=1.1pt,font=\scriptsize\bfseries,inner sep=0pt,minimum size=0.43cm] at ({views[view] + x * k:.2f},{-y * k:.2f}) {{{NUMBERS[key]}}};")
    lines.append(rf"\node[anchor=east,font=\scriptsize,color=suave] at ({26 * k:.2f},{-196 * k:.2f}) {{fuera}}; \node[anchor=west,font=\scriptsize,color=suave] at ({166 * k:.2f},{-196 * k:.2f}) {{dentro}};")
    lines.append(r"\begin{scope}[shift={(10.35,-2.15)}]")
    lines += _leg(0.0, rodilla.LITTLE, f"Hasta {rodilla.LITTLE}°", ("menos que un", "ángulo recto")) + _leg(2.65, rodilla.SQUARE, f"Hasta {rodilla.SQUARE}°", ("un ángulo recto",)) + _leg(5.3, 0, "Como siempre", ("sin límite",))
    lines.append(r"\node[anchor=south,font=\footnotesize\bfseries] at (2.95,1.55) {Hasta dónde se dobla con peso};")
    lines.append(r"\end{scope}")
    return _picture(lines)


def fig_load() -> str:
    """Cuánto carga el tendón de la rótula cada movimiento."""
    lines, scale = [], 5.2
    for i, (name, value) in enumerate(LOADS):
        y, hot = -i * 0.43, any(w in name for w in ("Correr", "Saltar"))
        lines.append(rf"\node[anchor=east,font=\scriptsize,inner sep=0] at (-0.12,{y:.2f}) {{{name}}}; \fill[{'naranjo' if hot else 'azul'}] (0,{y - 0.14:.2f}) rectangle ({value * scale:.2f},{y + 0.14:.2f});")
        lines.append(rf"\node[anchor=west,font=\scriptsize,inner sep=3pt] at ({value * scale:.2f},{y:.2f}) {{{fmt(value, 2)}}};")
    lines.append(rf"\draw[gris,line width=0.5pt] (0,0.25) -- (0,{-(len(LOADS) - 1) * 0.43 - 0.25:.2f});")
    lines.append(r"\fill[azul] (-2.9,0.5) rectangle ++(0.24,0.18); \node[anchor=west,font=\scriptsize] at (-2.64,0.59) {sin saltar}; \fill[naranjo] (-0.9,0.5) rectangle ++(0.24,0.18); \node[anchor=west,font=\scriptsize] at (-0.64,0.59) {con los pies en el aire};")
    return _picture(lines)


def fig_stages(rungs: list[list[Any]]) -> str:
    """Las cuatro etapas en semanas, partiendo del peso quieto: el alto es la parte del peso."""
    colors, days = {1: "gris", 2: "azulmedio", 3: "azul", 4: "naranjo"}, sum(r[4] for r in rungs)
    scale, high, x, lines, starts = 17.0 / days, 2.3, 0.0, [], {}
    for stage, part, sets, reps, long, others, jumps in rungs:
        if not stage:
            continue
        starts.setdefault(stage, x)
        wide, mid = long * scale, x + long * scale / 2
        shown = part if stage < 4 else others
        lines.append(rf"\fill[{colors[stage]}] ({x:.2f},0) rectangle ({x + wide - 0.05:.2f},{shown * high:.2f});")
        dose = f"{sets} $\\times$\\\\{tendon.HOLD_S} s" if stage == 1 else f"{'tu rutina' + chr(92) * 2 + 'y uno lento,' + chr(92) * 2 if stage == 4 else ''}{sets} $\\times$ {reps}"
        ink = "white" if stage == 3 else "tinta"
        more = f"\\\\saltos\\\\{jumps} $\\times$ {tendon.JUMP_REPS}" if jumps else ""
        lines.append(rf"\node[anchor=south,font=\scriptsize\bfseries,inner sep=2pt] at ({mid - 0.025:.2f},{shown * high:.2f}) {{{pct(shown)}\%}};")
        lines.append(rf"\node[anchor=north,align=center,font=\scriptsize,color={ink},inner sep=3pt] at ({mid - 0.025:.2f},{shown * high - 0.05:.2f}) {{{dose}{more}}};")
        lines.append(rf"\node[anchor=north,font=\scriptsize,color=suave,inner sep=3pt] at ({mid - 0.025:.2f},0) {{{long // 7} sem.}};")
        x += wide
    lines.append(rf"\draw[gris,line width=0.6pt] (0,0) -- ({x:.2f},0);")
    edges = [*starts.items(), (5, x)]
    for (stage, a), (_, b) in zip(edges, edges[1:]):
        name = f"{stage}. {tendon.STAGES[stage]}" if stage > 1 else r"1. Peso\\ quieto"
        lines.append(rf"\draw[suave,line width=0.7pt] ({a + 0.03:.2f},-0.52) -- ({b - 0.08:.2f},-0.52); \node[anchor=north,align=center,font=\scriptsize\bfseries,inner sep=3pt] at ({(a + b) / 2:.2f},-0.54) {{{name}}};")
        if stage > 1:
            lines.append(rf"\draw[tinta,line width=0.8pt,dash pattern=on 2pt off 1.6pt] ({a - 0.025:.2f},-0.05) -- ({a - 0.025:.2f},3.05); \node[anchor=south,font=\scriptsize,inner sep=1pt] at ({max(a, 0.4):.2f},3.05) {{prueba}};")
    return _picture(lines)


def fig_breda() -> str:
    """El puntaje de la rodilla en el ensayo que probó las etapas (Breda y cols., 2021)."""
    return r"""\begin{tikzpicture}
\begin{axis}[width=\columnwidth,height=4.7cm,xmin=0,xmax=30,ymin=40,ymax=92,axis x line*=bottom,axis y line*=left,axis line style={gris},tick style={gris},xtick={0,12,24},xticklabels={al partir,12 semanas,24 semanas},
  ytick={40,60,80},tick label style={font=\scriptsize},label style={font=\scriptsize,color=suave},ymajorgrids,grid style={grisclaro},ylabel={Puntos, de 100},clip=false]
\addplot[azul,line width=1.7pt,mark=*,mark size=2.3pt] coordinates {(0,56) (12,72.1) (24,84)};
\addplot[naranjo,line width=1.7pt,mark=square*,mark size=2.1pt] coordinates {(0,57) (12,70.7) (24,75.2)};
\node[font=\scriptsize,anchor=west,align=left] at (axis cs:24.6,84) {\textbf{84}, por\\ etapas};
\node[font=\scriptsize,anchor=west,align=left] at (axis cs:24.6,73.5) {\textbf{75}, con\\ dolor};
\end{axis}
\end{tikzpicture}"""


def fig_jog(rows: list[dict[str, int]]) -> str:
    """Las salidas de cada paso, en minutos."""
    scale, tall, lines = 13.2 / RUN_MIN, 0.36, []
    y, warm = 0.0, correr.WARM_S // 60
    for r in rows:
        x = warm * scale
        lines.append(rf"\node[anchor=east,font=\footnotesize,inner sep=3pt] at (-0.05,{y + tall / 2:.2f}) {{\textbf{{Paso {r['paso']}}}}}; \fill[gris] (0,{y:.2f}) rectangle ({x - 0.03:.2f},{y + tall * 0.55:.2f});")
        for _ in range(r["veces"]):
            a, b = r["trota"] * scale, r["camina"] * scale
            lines.append(rf"\fill[azul] ({x:.2f},{y:.2f}) rectangle ({x + a - 0.03:.2f},{y + tall:.2f}); \fill[gris] ({x + a:.2f},{y:.2f}) rectangle ({x + a + b - 0.03:.2f},{y + tall * 0.55:.2f});")
            x += a + b
        lines.append(rf"\node[anchor=west,font=\scriptsize,inner sep=4pt] at ({x:.2f},{y + tall / 2:.2f}) {{{r['veces']} veces {r['trota']} min y {r['camina']} caminando}};")
        y -= 0.56
    for n, share, color, said in ((correr.FLAT, correr.FLAT_SHARE, "azulmedio", f"seguido y suave, con el {pct(correr.FLAT_SHARE)}\\% de los kilómetros"), (molestia.LAST, 1.0, "naranjo", "todo, también lo rápido")):
        lines.append(rf"\node[anchor=east,font=\footnotesize,inner sep=3pt] at (-0.05,{y + tall / 2:.2f}) {{\textbf{{Paso {n}}}}}; \fill[{color}] (0,{y:.2f}) rectangle ({RUN_MIN * scale * share:.2f},{y + tall:.2f});"
                     rf" \node[anchor=west,font=\scriptsize,inner sep=5pt] at (0,{y + tall / 2:.2f}) {{{said}}};")
        y -= 0.56
    lines += [rf"\fill[{c}] ({x:.2f},0.62) rectangle ++(0.26,0.2); \node[anchor=west,font=\scriptsize] at ({x + 0.28:.2f},0.72) {{{t}}};" for x, c, t in ((0.0, "gris", "caminando"), (2.2, "azul", "trote"), (3.75, "azulmedio", "trote seguido"), (6.2, "naranjo", "el plan de siempre"))]
    return _picture(lines)


def fig_cold(data: Mapping[str, list[float]]) -> str:
    """Con qué parte del peso va cada día de un resfrío."""
    lines, wide, high = [], 0.58, 1.15
    for row, (key, title) in enumerate((("leve", "Nariz o garganta, 6 días"), ("fuerte", "Con fiebre los dos primeros días"))):
        y0 = -row * 2.35
        lines.append(rf"\node[anchor=west,font=\scriptsize\bfseries,inner sep=0] at (0,{y0 + high + 0.52:.2f}) {{{title}}};")
        for i, part in enumerate(data[key]):
            x, color = i * wide, "azul" if part == 1 else "naranjo" if not part else "azulmedio"
            lines.append(rf"\fill[{color}] ({x:.2f},{y0:.2f}) rectangle ({x + wide - 0.06:.2f},{y0 + max(part * high, 0.06):.2f});")
            lines.append(rf"\node[anchor=south,font=\scriptsize,inner sep=1.5pt] at ({x + wide / 2 - 0.03:.2f},{y0 + max(part * high, 0.06):.2f}) {{{pct(part)}}}; \node[anchor=north,font=\scriptsize,color=suave,inner sep=2pt] at ({x + wide / 2 - 0.03:.2f},{y0:.2f}) {{{i + 1}}};")
        lines.append(rf"\draw[gris,line width=0.5pt] (0,{y0:.2f}) -- ({len(data[key]) * wide:.2f},{y0:.2f}); \node[anchor=north west,font=\scriptsize,color=suave,inner sep=2pt] at ({len(data[key]) * wide:.2f},{y0:.2f}) {{día}};")
    return _picture(lines)


# ------------------------------------------------------------------ las tablas


def table_bend(data: Mapping[str, list[int]], spots: Mapping[str, list[Any]]) -> str:
    said = lambda d: f"{d}°" if d else r"\textcolor{suave}{libre}"  # noqa: E731
    return "\n".join(rf"{NUMBERS[k]}. {spots[k][0].replace(' de la rótula', '')} & " + " & ".join(said(d) for d in row) + r" \\" for k, row in data.items())


def pieces(data: Mapping[str, Any], v: dict[str, str]) -> dict[str, str]:
    return {
        "fig_mapa": fig_map(v), "fig_escala": fig_scale(v), "fig_vuelta": fig_climb(data["ejemplo"]), "fig_zonas": fig_zones(data["carga"]), "fig_rodilla": fig_knee(), "fig_carga": fig_load(),
        "fig_etapas": fig_stages(data["etapas"]), "fig_breda": fig_breda(), "fig_correr": fig_jog(data["salidas"]), "fig_resfrio": fig_cold(data["resfrio"]),
        "tabla_dobla": table_bend(data["dobla"], data["puntos"]), "partes": " & ".join(rf"\textbf{{{pct(p)}\%}}" for p in molestia.STEPS[1:]),
    }
