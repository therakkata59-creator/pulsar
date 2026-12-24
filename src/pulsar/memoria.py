# Escrito por Matías Hernán
"""Lo que ya se calculó no se vuelve a calcular.

Dibujar la página pide lo mismo muchas veces (tu programa, 50; cómo va tu fuerza, 20), y en el teléfono eso se nota en cada cambio del gimnasio.
``once`` recuerda el resultado mientras el primer dato sea el mismo objeto, no uno igual: apenas algo cambia, el análisis es otro y se calcula de
nuevo. Por eso solo recuerda con datos que no cambian por dentro (el análisis, un entrenamiento, una tupla); con una lista o un generador, calcula
siempre.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import date
from functools import wraps
from typing import Any

PLAIN = (str, int, float, date, type(None))  # se comparan por su valor; lo demás, por ser el mismo objeto


def _fixed(x: Any) -> bool:
    params = getattr(type(x), "__dataclass_params__", None)
    return type(x) is tuple or bool(params and params.frozen)


def _own(value: Any) -> Any:
    """Una copia por fuera: si quien la pidió la ordena o le agrega algo, lo recordado no cambia."""
    return value.copy() if type(value) in (list, dict) else value


def once(keep: int = 4) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """``keep``: de cuántos datos distintos se acuerda a la vez; el más antiguo se olvida."""
    def wrap(f: Callable[..., Any]) -> Callable[..., Any]:
        kept: dict[int, tuple[Any, dict[Any, Any]]] = {}
        lock = threading.Lock()  # el Pulsar del PC atiende varias páginas a la vez

        @wraps(f)
        def found(first: Any, *rest: Any, **named: Any) -> Any:
            if not _fixed(first):
                return f(first, *rest, **named)
            given = (*rest, *(x for pair in sorted(named.items()) for x in pair))
            key = (len(rest), *((type(x), x) if isinstance(x, PLAIN) else id(x) for x in given))
            with lock:
                known = kept.get(id(first))
                if known is None:
                    while len(kept) >= keep:
                        kept.pop(next(iter(kept)))
                    known = kept[id(first)] = (first, {})  # se guarda también el dato: mientras exista, su id no es de otro
            if key not in known[1]:
                known[1][key] = (given, f(first, *rest, **named))
            return _own(known[1][key][1])

        return found
    return wrap
