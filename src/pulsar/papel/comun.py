# Escrito por Matías Hernán
"""Lo que comparten los dibujos de los dos papers."""

from __future__ import annotations

import re
from collections.abc import Sequence


def esc(text: str) -> str:
    return re.sub(r"([&%$#_{}])", r"\\\1", text).replace("<", r"\textless{}").replace(">", r"\textgreater{}")


def columns(title: str, rows: Sequence[tuple[str, float, str, str]], top: float, x0: float, *, width: float = 0.62, high: float = 1.75, gap: float = 1.0, y0: float = 0.0) -> list[str]:
    """Columnas con su valor encima: (nombre, valor, texto, color)."""
    out = [rf"\node[anchor=west,font=\scriptsize\bfseries,inner sep=0] at ({x0:.2f},{y0 + high + 0.62:.2f}) {{{title}}};",
           rf"\draw[gris,line width=0.5pt] ({x0:.2f},{y0:.2f}) -- ({x0 + gap * len(rows):.2f},{y0:.2f});"]
    for i, (name, value, said, color) in enumerate(rows):
        x = x0 + gap * (i + 0.5)
        out.append(rf"\fill[{color}] ({x - width / 2:.2f},{y0:.2f}) rectangle ({x + width / 2:.2f},{y0 + value / top * high:.2f});")
        out.append(rf"\node[anchor=south,font=\scriptsize,inner sep=2pt] at ({x:.2f},{y0 + value / top * high:.2f}) {{{said}}};")
        out.append(rf"\node[anchor=north,font=\scriptsize,color=suave,align=center,inner sep=3pt] at ({x:.2f},{y0:.2f}) {{{name}}};")
    return out
