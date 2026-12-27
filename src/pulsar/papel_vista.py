# Escrito por Matías Hernán
"""«Qué hay detrás de Pulsar»: los papers de ganar músculo, de correr y de lesiones, para leerlos en la app o descargarlos.

Los PDF y sus páginas como imagen ya vienen hechos en web/papel (los arma papel/hacer.py en un computador). Aquí solo están las tarjetas; el visor lo pone
papel.js. Las páginas van como imagen porque la app instalada en el iPhone no sabe mostrar un PDF por dentro."""

from __future__ import annotations

import functools
import html
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "web" / "papel"
AT = "papel/"  # junto a la página, como los dibujos


@dataclass(frozen=True)
class Paper:
    title: str
    about: str
    file: str  # el nombre con que se guarda


PAPERS = {
    "hipertrofia": Paper("Cómo Pulsar arma un entrenamiento para ganar músculo", "Las series, las repeticiones, el esfuerzo y cuándo sube el peso.",
                         "Pulsar - Cómo se arma tu entrenamiento.pdf"),
    "trote": Paper("Cómo Pulsar prepara una carrera", "Los kilómetros, la salida larga, los ritmos y qué pasa cuando algo no sale.", "Pulsar - Cómo se prepara una carrera.pdf"),
    "lesiones": Paper("Cómo Pulsar trabaja con una lesión", "Qué baja cuando algo duele, la rodilla punto por punto y cómo se vuelve.", "Pulsar - Cómo se trabaja con una lesión.pdf"),
}


@functools.lru_cache(maxsize=1)
def _built() -> dict[str, Any]:
    try:
        return json.loads((FOLDER / "papel.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def info(name: str) -> dict[str, Any] | None:
    """Lo que hacer.py anotó del PDF: páginas, versión y huella de cada archivo. None si no viene (el motor del teléfono no los trae)."""
    return _built().get(name)


def files() -> dict[str, bytes]:
    """Los archivos que van con la página publicada."""
    return {f"{AT}{p.name}": p.read_bytes() for p in sorted(FOLDER.iterdir()) if p.suffix in (".pdf", ".png")}


def card(name: str) -> str:
    about, paper = info(name), PAPERS[name]
    if about is None:
        return ""

    def address(file: str) -> str:
        """Con su huella: si el paper cambia, el teléfono no muestra el viejo."""
        return f"{AT}{file}?v={about['huellas'][file]}"

    pages = [address(f"{name}-{n:02d}.png") for n in range(1, about["paginas"] + 1)]
    pdf = address(f"{name}.pdf")
    opens = f"data-paper='{html.escape(json.dumps(pages), quote=True)}' data-paper-pdf=\"{pdf}\" data-paper-name=\"{paper.file}\" data-paper-title=\"{paper.title}\""
    return f"""<div class="card paper-card"><button type="button" class="paper-cover" {opens} aria-label="Leer «{paper.title}»"><img src="{pages[0]}" width="1700" height="2200" alt="" loading="lazy"></button>
<div><h3>{paper.title}</h3>
<p class="muted">{paper.about} {about["paginas"]} páginas.</p>
<div class="paper-go"><button type="button" class="cta" {opens}><span class="label">Leer</span></button>
<a class="pill" href="{pdf}" download="{paper.file}" data-paper-save>Descargar PDF</a></div></div></div>
"""


def cards(running: bool) -> str:
    """Los tres: primero el de lo que tú haces y después el de lesiones."""
    inside = "".join(card(name) for name in (("trote", "lesiones", "hipertrofia") if running else ("hipertrofia", "lesiones", "trote")))
    return inside and f"""<section class="group paper-group" id="papel"><div class="group-head"><h2>Qué hay detrás de Pulsar</h2>
<p>Tres papers con figuras: qué hace Pulsar, en qué estudios se apoya y qué parte es una regla propia.</p></div>
{inside}</section>
"""
