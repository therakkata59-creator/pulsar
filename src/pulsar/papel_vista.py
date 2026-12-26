# Escrito por Matías Hernán
"""«Qué hay detrás de Pulsar»: el paper de hipertrofia, para leerlo en la app o descargarlo.

El PDF y sus páginas como imagen ya vienen hechos en web/papel (los arma papel/hacer.py en un computador). Aquí solo está la tarjeta; el visor lo pone
papel.js. Las páginas van como imagen porque la app instalada en el iPhone no sabe mostrar un PDF por dentro."""

from __future__ import annotations

import functools
import html
import json
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "web" / "papel"
AT = "papel/"  # junto a la página, como los dibujos
NAME = "hipertrofia"
FILE = "Pulsar - Cómo se arma tu entrenamiento.pdf"  # el nombre con que se guarda


@functools.lru_cache(maxsize=1)
def info() -> dict[str, Any] | None:
    """Lo que hacer.py anotó del PDF: páginas, versión y huella de cada archivo. None si no viene (el motor del teléfono no lo trae)."""
    try:
        return json.loads((FOLDER / "papel.json").read_text(encoding="utf-8"))[NAME]
    except (OSError, ValueError, KeyError):
        return None


def files() -> dict[str, bytes]:
    """Los archivos que van con la página publicada."""
    return {f"{AT}{p.name}": p.read_bytes() for p in sorted(FOLDER.iterdir()) if p.suffix in (".pdf", ".png")}


def address(name: str) -> str:
    """Con su huella: si el paper cambia, el teléfono no muestra el viejo."""
    return f"{AT}{name}?v={(info() or {})['huellas'][name]}"


def card() -> str:
    about = info()
    if about is None:
        return ""
    pages = [address(f"{NAME}-{n:02d}.png") for n in range(1, about["paginas"] + 1)]
    pdf = address(f"{NAME}.pdf")
    opens = f"data-paper='{html.escape(json.dumps(pages), quote=True)}' data-paper-pdf=\"{pdf}\" data-paper-name=\"{FILE}\""
    return f"""<section class="group paper-group" id="papel"><div class="group-head"><h2>Qué hay detrás de Pulsar</h2>
<p>Un paper con figuras que explica tus rutinas para ganar músculo: las series, las repeticiones, el esfuerzo y cuándo sube el peso.</p></div>
<div class="card paper-card"><button type="button" class="paper-cover" {opens} aria-label="Leer el paper"><img src="{pages[0]}" width="1700" height="2200" alt="" loading="lazy"></button>
<div><h3>Cómo Pulsar arma un entrenamiento para ganar músculo</h3>
<p class="muted">{about["paginas"]} páginas, con los estudios en que se apoya y lo que es regla de Pulsar.</p>
<div class="paper-go"><button type="button" class="cta" {opens}><span class="label">Leer</span></button>
<a class="pill" href="{pdf}" download="{FILE}" data-paper-save>Descargar PDF</a></div></div></div></section>
"""
