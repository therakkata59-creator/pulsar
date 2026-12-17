# Escrito por Matías Hernán
"""El mapa del cuerpo: cada músculo pintado según sus series duras de la semana.

Dos figuras, de frente y de espalda. Se dibuja solo la mitad (x = 0 es el centro del cuerpo) y la otra es su espejo.
El color va del gris (nada) al amarillo, el naranja, el rojo y el granate (15 series o más); los cortes son los de la evidencia que usa el
resto de Pulsar: desde unas 10 series semanales por músculo se gana más, y sobre 20 cada vez menos.
"""

from __future__ import annotations

from collections.abc import Mapping
from html import escape

from . import gym
from .formats import fmt

LEVELS = ((0.0, "0"), (0.01, "1–4"), (5.0, "5–9"), (10.0, "10–14"), (15.0, "15 o más"))  # (desde, etiqueta)

BODY = ("M0 38 L9.5 38 C9 52 10 59 16 63 C24 67 36 66 44 69 C54 73 58 83 58 95 C61 106 65 121 66 140 C71 156 79 177 80 "
        "199 C83 208 84 221 79 230 C75 233 70 226 69 214 C65 199 56 176 50 155 C46 143 42 130 40 117 C37 132 32 146 32 "
        "158 C33 170 38 180 40 192 C45 214 45 240 39 264 C36 278 34 284 34 292 C38 306 37 328 31 350 C28 362 27 370 27 "
        "378 C30 384 34 389 34 393 C28 397 18 397 14 393 C13 387 14 380 14 374 C12 358 5 340 5 316 C4 302 9 292 9 284 "
        "C6 262 1 236 0 206 Z")

DELTOID = "M31 70 C43 66 55 76 55 92 C55 101 53 107 49 111 C43 104 41 95 36 87 C32 81 30 76 31 70 Z"
FOREARM = "M51 150 C56 155 62 154 65 149 C71 161 76 179 76 197 C73 201 70 201 67 198 C61 184 53 168 51 150 Z"

FRONT: tuple[tuple[str, str], ...] = (
    ("espalda", "M9 56 C10 61 15 64 21 66 C24 67 26 67 28 68 C22 71 14 71 6 71 C8 66 9 61 9 56 Z"),
    ("hombros", DELTOID),
    ("pecho", "M1.5 74 C12 72 24 71 29 76 C34 84 38 93 40 101 C33 112 16 115 1.5 109 Z"),
    ("biceps", "M42 106 C45 113 52 115 56 107 C61 119 64 133 62 145 C58 150 53 149 50 143 C46 132 43 119 42 106 Z"),
    ("antebrazos", FOREARM),
    ("abdomen", "M1.5 113 C9 116 17 115 22 113 C23 130 22 150 20 166 C16 182 8 193 1.5 198 Z"),
    ("abdomen", "M25 112 C31 109 36 106 38 105 C37 121 31 137 29.5 151 C30 161 33 169 35 176 C30 180 25 184 21 188 "
                "C24 170 26 142 25 112 Z"),
    ("cuadriceps", "M36 183 C42 204 43 234 37 260 C35 270 31 279 27 281 C21 283 16 279 15 271 C13 250 15 222 21 "
                   "200 C26 194 32 189 36 183 Z"),
    ("aductores", "M2 206 C8 203 13 202 18 201 C13 221 11 243 12 264 C7 247 3 226 2 206 Z"),
    ("pantorrillas", "M28 295 C34 309 33 329 28 346 C26 354 25 362 24 369 C21 350 22 321 24 299 Z"),
    ("pantorrillas", "M13 297 C8 311 9 328 13 345 C15 353 16 360 17 367 C19 348 19 321 17 300 Z"),
)
BACK: tuple[tuple[str, str], ...] = (
    ("espalda", "M1.5 51 C6 55 8 62 15 65 C22 68 28 68 32 70 C28 82 14 92 1.5 129 Z"),
    ("espalda", "M33 73 C33 80 37 86 38 91 C29 93 20 101 13 110 C18 96 25 84 33 73 Z"),
    ("espalda", "M39 94 C42 100 41 110 39 118 C36 135 31 149 27 159 C18 152 8 142 3 134 C12 113 24 98 39 94 Z"),
    ("espalda", "M1.5 138 C8 145 18 154 27 163 C28 171 30 177 31 181 C20 181 9 186 1.5 193 Z"),
    ("hombros", DELTOID),
    ("triceps", "M42 106 C45 113 52 115 56 107 C61 119 64 133 62 145 C58 150 53 149 50 143 C46 132 43 119 42 106 Z"),
    ("antebrazos", FOREARM),
    ("gluteos", "M1.5 197 C8 188 21 183 33 184 C41 194 43 209 39 219 C30 228 12 230 2 220 Z"),
    ("isquios", "M22 230 C30 230 36 227 40 223 C42 244 37 266 32 284 C27 282 24 275 23 265 C21 252 21 240 22 230 Z"),
    ("isquios", "M3 225 C8 229 13 231 18.5 231 C18 246 20 262 19 277 C17 283 14 285 11 284 C7 267 4 245 3 225 Z"),
    ("pantorrillas", "M21.5 293 C28 290 34 301 34 315 C33 328 28 340 23 346 C21 330 20.5 310 21.5 293 Z"),
    ("pantorrillas", "M18 293 C11 290 7 302 8 315 C9 328 13 340 19.5 346 C20 330 19 309 18 293 Z"),
    ("pantorrillas", "M13 347 C17 352 26 352 30 345 C28 356 25 365 24.5 373 L16 373 C15.5 364 14.5 356 13 347 Z"),
)
# Las líneas finas que separan los abdominales y marcan el centro: solo dibujo.
FRONT_LINES = "M2 130 H21 M2 147 H21 M2 164 H20"


def level(sets: float) -> int:
    """0 (nada) a 4 (15 series por semana o más)."""
    return max(i for i, (since, _) in enumerate(LEVELS) if sets >= since)


def _figure(name: str, shapes: tuple[tuple[str, str], ...], values: Mapping[str, Mapping[str, float]], x: int,
            lines: str = "") -> str:
    half = f"<path class='bm-body' d='{BODY}'/>"
    parts = [f"<g transform='translate({x} 0)'><ellipse class='bm-body' cx='0' cy='27' rx='15' ry='20'/>", half,
             half.replace("/>", " transform='scale(-1 1)'/>")]
    groups: dict[str, list[str]] = {}
    for muscle, d in shapes:
        groups.setdefault(muscle, []).append(f"<path d='{d}'/><path d='{d}' transform='scale(-1 1)'/>")
    for muscle, paths in groups.items():
        marks = "".join(f" data-l{period}='{level(by.get(muscle, 0.0))}'" for period, by in values.items())
        tip = ", ".join(f"{fmt(by.get(muscle, 0.0), 1 if by.get(muscle, 0.0) % 1 else 0)} {text}" for by, text in
                        zip(values.values(), ("series en 7 días", "por semana en promedio")))
        parts.append(f"<g class='bm-m' data-m='{muscle}'{marks}><title>{escape(gym.GROUP_LABELS[muscle])}: {tip}"
                     f"</title>{''.join(paths)}</g>")
    if lines:
        parts.append(f"<path class='bm-lines' d='{lines}'/><path class='bm-lines' d='{lines}' transform='scale(-1 1)'/>")
    parts.append(f"<text x='0' y='416' text-anchor='middle'>{name}</text></g>")
    return "".join(parts)


def svg(week: Mapping[str, float], month: Mapping[str, float]) -> str:
    """Las dos figuras. ``week``: series de los últimos 7 días; ``month``: promedio semanal de 4 semanas."""
    values = {"7": week, "28": month}
    # los colores van en el CSS; estos atributos son el respaldo si la página guardada es de una versión anterior
    return ("<svg class='body-map' viewBox='0 0 372 422' fill='#b9c0c9' stroke='#ffffff' stroke-width='0' role='img' aria-label='Mapa del cuerpo, de frente y de espalda: "
            "cada músculo pintado según sus series duras. Los números están en la lista.'>"
            + _figure("De frente", FRONT, values, 92, FRONT_LINES) + _figure("De espalda", BACK, values, 280) + "</svg>")


# Las figuras chicas (una por rutina, una por ejercicio) se dibujan una sola vez y se repiten con <use>; el color de cada músculo
# llega por una variable.
SESSION = (0.01, 2.0, 3.5, 6.0)  # series de una sesión desde las que sube el color
FROM_BEHIND = frozenset({"espalda", "triceps", "gluteos", "isquios", "pantorrillas"})
LOWER = frozenset({"cuadriceps", "isquios", "gluteos", "aductores", "pantorrillas"})


def symbols() -> str:
    def half(name: str, shapes: tuple[tuple[str, str], ...]) -> str:
        muscles = "".join(f"<path d='{d}' style='fill:var(--g-{muscle},var(--m0))'/>" for muscle, d in shapes)
        side = f"<path class='bm-body' d='{BODY}'/>{muscles}"
        return (f"<symbol id='{name}' viewBox='-92 0 184 410'><ellipse class='bm-body' cx='0' cy='27' rx='15' ry='20'/>{side}"
                f"<g transform='scale(-1 1)'>{side}</g></symbol>")
    return f"<svg class='bm-defs' width='0' height='0' aria-hidden='true'>{half('bm-f', FRONT)}{half('bm-b', BACK)}</svg>"


def _colors(sets: Mapping[str, float]) -> str:
    found = {g: sum(v >= since for since in SESSION) for g, v in sets.items()}
    return ";".join(f"--g-{g}:var(--m{n})" for g, n in found.items() if n and g in gym.GROUP_LABELS)


def mini(sets: Mapping[str, float]) -> str:
    """El cuerpo de frente y de espalda, con lo que trabaja una sesión. Es un adorno: los números van escritos al lado."""
    return (f"<svg class='bm-mini' viewBox='0 0 372 410' aria-hidden='true' style='{_colors(sets)}'><use href='#bm-f' width='184' height='410'/>"
            "<use href='#bm-b' x='188' width='184' height='410'/></svg>")


def icon(muscle: str) -> str:
    """El músculo de un ejercicio, de cerca: la parte del cuerpo donde está."""
    view = "-4 178 192 192" if muscle in LOWER else "2 14 180 180"
    side = "bm-b" if muscle in FROM_BEHIND else "bm-f"
    return (f"<svg class='bm-icon' viewBox='{view}' aria-hidden='true' style='--g-{muscle}:var(--m3)'>"
            f"<use href='#{side}' width='184' height='410'/></svg>")


def legend() -> str:
    items = "".join(f"<li><i data-l='{i}'></i>{label}</li>" for i, (_, label) in enumerate(LEVELS))
    return f"<ul class='bm-legend' aria-label='Series duras por semana'>{items}</ul>"
