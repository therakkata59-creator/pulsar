# Escrito por Matías Hernán
"""La huella de una sesión de correr: un dibujo propio para cada una.

Cada bloque es un pedazo de la sesión: más ancho, más tiempo; más alto, más rápido. Azul es suave, naranjo es rápido y gris es una pausa. Lo lleno ya lo
corriste; lo punteado es lo que toca o lo que quedó sin hacer. En grande va en la salida abierta y en «Cómo te fue», con el ritmo de cada serie encima, y en chico en cada
fila de «Semana» (carrera_vista.py).

Debajo de la huella grande van tu pulso, pegado a los mismos bloques, y los números de cada serie; al tocar un bloque se leen los suyos (graficos.js).

Si la sesión tenía tramos a ritmo y tu reloj los grabó, los bloques son los de verdad (``ejecucion.trail``). Si no, la forma que pedía el plan, tan larga
como lo que corriste.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from html import escape
from statistics import median
from typing import Any

from . import ajustes, ejecucion
from .ejecucion import Check
from .formats import fmt, join_words

SPREAD = 150.0  # segundos por km entre el bloque más alto y el suelo, por lo menos: 10 segundos de diferencia no pueden parecer muchos
LOWEST, REST, WALK = 0.3, 0.22, 0.14  # lo más bajo que se dibuja un trote, un descanso trotando y uno caminando
TALL = {"calentamiento": 0.42, "vuelta": 0.36, "rodaje": 0.46, "suave": REST, "caminar": WALK, "recta": 0.88, "rapido": 0.95}
FAST = ("rapido", "recta")
RUN_SPEED = 2.2  # m/s: con qué velocidad se calcula cuánto dura un paso que se pide en metros y sin ritmo
WIDE, GAP, LABEL = 300.0, 3.0, 33.0  # píxeles: el ancho del dibujo en un teléfono, el aire entre bloques y lo que ocupa un ritmo escrito
COOLED = 0.4  # si trotaste menos que esta parte de la vuelta a la calma, el resto se dibuja sin hacer
BEATS = 30.0  # pulsaciones entre lo más alto y lo más bajo del pulso, por lo menos
MANY = 6  # con más series que estas, sus números van plegados
THIRDS = ("Al principio", "Al medio", "Al final")
TONES = {"ritmo": "", "rapida": "", "cerca": "ojo", "lenta": "mal"}


@dataclass(frozen=True)
class Block:
    kind: str  # suave | fuerte | pausa
    seconds: float
    height: float  # de 0 a 1
    done: bool = True
    text: str = ""  # el ritmo, o «no»
    tone: str = ""  # ojo | mal: más lento de lo pedido
    pace: float | None = None  # segundos por km de un trote
    joined: bool = False  # sigue al de antes, sin pausa
    name: str = ""  # qué es, con todas sus letras
    beats: tuple[float, ...] = ()  # tu pulso, en partes iguales
    peak: float | None = None
    rested: float | None = None  # hasta dónde bajó tu pulso

    @property
    def beat(self) -> float | None:
        return sum(self.beats) / len(self.beats) if self.beats else None


@dataclass(frozen=True)
class Trace:
    blocks: tuple[Block, ...]
    names: tuple[str, str, str] = ("", "", "")  # qué hay al principio, al medio y al final
    band: tuple[float, float] | None = None  # la franja que pedía el plan, de 0 a 1
    said: str = ""  # lo mismo, dicho entero para quien no ve el dibujo
    asked: str = ""  # entre qué ritmos lo pedía
    each: str = ""  # cómo se llama cada tramo: Serie | Tramo | Parte

    @property
    def seconds(self) -> float:
        return sum(b.seconds for b in self.blocks)


def _clock(pace: float) -> str:
    total = round(pace)
    return f"{total // 60}:{total % 60:02d}"


def _flat(steps: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [q for p in steps for q in (p["pasos"] * p["x"] if "x" in p else [p])]


def _seconds(p: Mapping[str, Any]) -> float:
    return p.get("s") or p["m"] / (sum(p["v"]) / 2 if "v" in p else RUN_SPEED)


def planned(steps: Sequence[Mapping[str, Any]], seconds: float, *, done: bool = False) -> Trace:
    """La forma que pide el plan. ``seconds``: cuánto dura la sesión entera."""
    flat = _flat(steps)
    if len(flat) < 2:
        return Trace((Block("suave", seconds, TALL["rodaje"], done),))
    whole = sum(map(_seconds, flat)) or 1.0
    return Trace(tuple(Block("fuerte" if p["k"] in FAST else "pausa" if p["k"] in ("caminar", "suave") else "suave", _seconds(p) * seconds / whole, TALL.get(p["k"], 0.46), done)
                       for p in flat))


def size(steps: Sequence[Mapping[str, Any]]) -> str:
    """De qué son los tramos rápidos: «de 1 km», «de 6 min». "" si no son todos iguales."""
    found = {("m", p["m"]) if p.get("m") and not p.get("s") else ("s", p.get("s")) for p in _flat(steps) if "v" in p}
    if len(found) != 1:
        return ""
    unit, n = found.pop()
    if unit == "m":
        return f"de {fmt(n / 1000, 0 if n % 1000 == 0 else 1)} km" if n >= 1000 else f"de {fmt(n, 0)} m"
    return f"de {fmt(n / 60, 0 if n % 60 == 0 else 1)} min" if n >= 60 else f"de {fmt(n, 0)} s"


def measured(kind: str, steps: Sequence[Mapping[str, Any]], c: Check) -> Trace | None:
    """Lo que corriste de verdad, pedazo a pedazo, con cada tramo contra lo que pedía. None si no hubo tramos que medir."""
    if not c.reps or not c.trail or not c.asked:
        return None
    low, high = 1000 / c.asked[1], 1000 / c.asked[0]
    ran = [1000 / t.speed for t in c.trail if not t.walked and t.kind in ("antes", "despues") and t.speed]
    fast = min([low, *(1000 / t.speed for t in c.trail if t.kind == "tramo" and t.speed)])
    wide = max(SPREAD, (median(ran) - fast) / (1 - LOWEST - 0.1) if ran else 0.0)

    def tall(pace: float) -> float:
        return max(LOWEST, 1 - (pace - fast) / wide)

    she, whole = kind == "series", len(c.reps) == 1
    before, reps, after = [], [], []
    for t in c.trail:
        pace, felt = 1000 / t.speed if t.speed else 0.0, {"beats": t.beats, "peak": t.peak, "rested": t.rested}
        if t.kind == "tramo":
            r = c.reps[t.rep]
            rows = [(v, ejecucion.state(v, *r.asked)) for v in r.thirds] if len(c.reps) == 1 and r.thirds else [(r.speed or 0.0, r.state)]
            for i, (v, state) in enumerate(rows):
                tone = "ojo" if state == "rapida" and c.story == "apuro" else TONES[state]
                n = len(t.beats) // len(rows)
                part = t.beats[i * n:(i + 1) * n]
                reps.append(Block("fuerte", t.seconds / len(rows), tall(1000 / v), text=_clock(1000 / v), tone=tone, joined=bool(i),
                                  name=THIRDS[i] if len(rows) == 3 else "Tu tramo" if whole else f"{t.rep + 1}ª serie" if she else f"Tramo {t.rep + 1}",
                                  beats=part, peak=t.peak if len(rows) == 1 else max(part, default=None)))
        elif t.walked or t.kind == "entre":
            (before if t.kind == "antes" else reps if t.kind == "entre" else after).append(
                Block("pausa", t.seconds, WALK if t.walked else REST, name="Caminando" if t.walked else "Descanso", **felt))
        else:
            (before if t.kind == "antes" else after).append(
                Block("suave", t.seconds, tall(pace), name="Calentamiento" if t.kind == "antes" else "Vuelta a la calma", pace=pace, **felt))
    gone = [Block("fuerte", r.seconds, tall(2000 / sum(r.asked)), False, "no", name="Tu tramo" if whole else f"{n}ª serie" if she else f"Tramo {n}")
            for n, r in enumerate(c.reps, 1) if r.speed is None]
    if gone:  # primero lo que corriste, en su orden; lo que quedó sin hacer, al final
        last = _flat(steps)[-1]
        asked, cooled = _seconds(last) if last["k"] == "vuelta" else 0.0, sum(b.seconds for b in after if b.kind == "suave")
        after += gone + ([Block("suave", asked - cooled, TALL["vuelta"], False, name="Vuelta a la calma")] if cooled < asked * COOLED else [])
    noun, many = "series" if kind == "series" else "tramos", len(c.reps) > 1
    each = size(steps)
    name = f"tus {noun}" if many else "tu tramo a ritmo"
    names = ("calentamiento" if before else "", f"{name} {each}".strip(), "sin hacer" if gone else "vuelta a la calma" if any(b.kind == "suave" for b in after) else "")
    said = f"{name[:1].upper()}{name[1:]}: {join_words([b.text for b in reps if b.text])} por km" if any(b.text for b in reps) else f"No se ven {name}"
    return Trace(tuple(before + reps + after), names, (tall(high), tall(low)), said + (f"; {len(gone)} sin hacer." if gone else "."),
                 f"{_clock(low)} a {_clock(high)}", "Parte" if whole else "Serie" if she else "Tramo")


def of(f: ajustes.Followed) -> Trace | None:
    """La huella de una sesión del plan: lo que corriste o, si todavía no, lo que pide. None si ese día no se corre o es tu carrera."""
    s = f.session
    if s.kind in ("descanso", "carrera", "preparacion"):
        return None
    if f.run is None:
        return planned(s.steps, s.seconds)
    if f.check is not None and (found := measured(s.kind, s.steps, f.check)):
        return found
    seconds, km = f.run.duration_s or s.seconds, ajustes.km_of(f.run)
    out = planned(s.steps, seconds, done=True)
    if f.check is not None and f.check.level == "corta" and km < s.km:
        out = replace(out, blocks=(*out.blocks, Block("suave", seconds * (s.km / max(km, 0.5) - 1), TALL["rodaje"], False)))
    return out


# ------------------------------------------------------------------ cómo se ve


def _read(b: Block) -> str:
    """Lo que se lee al tocar un bloque."""
    if not b.done:
        return f"{b.name}: sin hacer" if b.name else ""
    pace = b.text or (_clock(b.pace) if b.pace else "")
    beat = (f"tu pulso bajó a {fmt(b.rested, 0)}" if b.kind == "pausa" and b.rested else
            f"pulso {fmt(b.beat, 0)}" if b.beat else "")
    return " · ".join(x for x in (b.name, _long(b.seconds), f"{pace}/km" if pace else "", beat) if x) if b.name else ""


def _long(seconds: float) -> str:
    return f"{_clock(seconds)} min" if round(seconds) >= 60 else f"{round(seconds)} s"


def _bars(t: Trace, named: Mapping[int, str], read: bool = False) -> str:
    out = []
    for i, b in enumerate(t.blocks):
        css = f"hu-{b.kind}{'' if b.done else ' is-gone'}{' is-joined' if b.joined else ''}"
        out.append(f"<i class='{css}' style='flex-grow:{max(b.seconds, 1):.0f};height:{b.height * 100:.0f}%'{f' data-t="{escape(_read(b), quote=True)}"' if read and b.name else ''}>" + (f"<b{f' class=g-{b.tone}' if b.tone else ''}>{b.text}</b>" if i in named else "") + "</i>")
    return "".join(out)


def _places(t: Trace) -> list[tuple[float, float]]:
    """Dónde empieza cada bloque y cuánto ocupa, en píxeles de un teléfono."""
    unit = (WIDE - GAP * (len(t.blocks) - 1)) / (t.seconds or 1.0)
    x, out = 0.0, []
    for b in t.blocks:
        out.append((x, max(b.seconds * unit, 2.0)))
        x += out[-1][1] + GAP
    return out


def _named(t: Trace) -> dict[int, str]:
    """Qué ritmos se escriben, sin que se tapen: primero el más rápido y el más lento, después los demás en orden."""
    middle = {i: x + wide / 2 for i, (x, wide) in enumerate(_places(t))}
    texts = [i for i, b in enumerate(t.blocks) if b.text]
    run = [i for i in texts if t.blocks[i].done]
    first = [max(run, key=lambda i: t.blocks[i].height), min(run, key=lambda i: t.blocks[i].height)] if run else []
    out: dict[int, str] = {}
    for i in dict.fromkeys([*first, *texts]):
        if all(abs(middle[i] - middle[j]) >= LABEL for j in out):
            out[i] = t.blocks[i].text
    return out


def _pulse(t: Trace) -> str:
    """Tu pulso, pegado a los bloques: sube en cada serie y baja en cada descanso."""
    points = [((x + wide * (k + 0.5) / len(b.beats)) / WIDE * 100, h) for b, (x, wide) in zip(t.blocks, _places(t)) for k, h in enumerate(b.beats)]
    if len(points) < 6:
        return ""
    peak = max(b.peak or 0 for b in t.blocks)
    high, low = max(h for _, h in points), min(h for _, h in points)
    low = min(low, high - BEATS)
    line = [(x, 6 + (high - h) / (high - low) * 88) for x, h in points]
    timed = [(b.beat, b.seconds) for b in t.blocks if b.beat]
    mean = sum(h * s for h, s in timed) / sum(s for _, s in timed)
    end = max(x + wide for b, (x, wide) in zip(t.blocks, _places(t)) if b.beats) / WIDE * 100
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in [(0.0, line[0][1]), *line, (end, line[-1][1])])
    return (f"<p class='cv-title'>Tu pulso<span>promedio {fmt(mean, 0)}{f' · máximo {fmt(peak, 0)}' if peak else ''}</span></p>"
            f"<div class='hu-pulse' aria-hidden='true'><svg viewBox='0 0 100 100' preserveAspectRatio='none'><polygon points='0,100 {path} {end:.1f},100'/>"
            f"<polyline points='{path}'/></svg></div>")


def numbers(t: Trace, fold: bool = True) -> str:
    """Los números de cada serie: cuánto duró, a qué ritmo, con qué pulso y cuánto descansaste después. ``fold``: si son muchas, plegados."""
    rows = []
    for i, b in enumerate(t.blocks):
        if b.kind != "fuerte":
            continue
        short = b.name.removesuffix(" serie").removeprefix("Tramo ").removeprefix("Al ").capitalize()
        rest = t.blocks[i + 1] if i + 1 < len(t.blocks) and any(x.kind == "fuerte" for x in t.blocks[i + 1:]) and t.blocks[i + 1].kind == "pausa" else None
        rows.append((short, b, rest))
    if len(rows) < 2:
        return ""
    peaks, rests = any(b.peak for _, b, _ in rows), any(rest for *_, rest in rows)
    body = "".join(f"<tr><th scope='row'>{escape(short)}</th>" + (
        f"<td>{_clock(b.seconds)}</td><td class='hu-pace{f' g-{b.tone}' if b.tone else ''}'>{b.text}</td>"
        + (f"<td>{fmt(b.beat, 0) if b.beat else '–'}</td><td>{fmt(b.peak, 0) if b.peak else '–'}</td>" if peaks else "") + (f"<td>{_clock(rest.seconds) if rest else '–'}</td>" if rests else "")
        if b.done else f"<td class='hu-gone' colspan='{2 + 2 * peaks + rests}'>sin hacer</td>") + "</tr>" for short, b, rest in rows)
    table = (f"<table class='hu-table'><thead><tr><th scope='col'>{t.each}</th><th scope='col'>Tiempo</th><th scope='col'>Ritmo</th>"
             + ("<th scope='col'>Pulso</th><th scope='col'>Máx.</th>" if peaks else "") + ("<th scope='col'>Pausa</th>" if rests else "") + f"</tr></thead><tbody>{body}</tbody></table>")
    return table if len(rows) <= MANY or not fold else f"<details class='km-all'><summary>Ver los números de {'cada serie' if t.each == 'Serie' else 'cada tramo'}</summary>{table}</details>"


def big(t: Trace, full: bool = False, brief: bool = False) -> str:
    """En grande: el ritmo sobre cada tramo, y debajo qué es cada parte. ``full``: además tu pulso y los números de cada serie. ``brief``: tu pulso, pero
    los números van aparte (``numbers``), en el detalle de «Cómo te fue»."""
    band = f"<em style='bottom:{t.band[0] * 100:.0f}%;height:{max((t.band[1] - t.band[0]) * 100, 3):.0f}%'></em>" if t.band else ""
    names = "".join(f"<span>{escape(x)}</span>" for x in t.names)
    colours = {"suave": "Suave", "fuerte": "A ritmo", "pausa": "Descanso"}
    kinds = {b.kind for b in t.blocks if b.done}
    key = "".join(f"<li class='hu-{k}'>{name}</li>" for k, name in colours.items() if k in kinds)
    said = "Más ancho, más tiempo; más alto, más rápido." + (f" La franja ({t.asked}) es lo que pedía tu plan." if t.band else "") + ("" if brief else " Toca un bloque para ver sus números.")
    return (f"<div class='hu' data-hu><div class='hu-bars' role='img' aria-label='{escape(t.said, quote=True)}'>{band}{_bars(t, _named(t), True)}</div>"
            f"<p class='hu-names' aria-hidden='true'>{names}</p><ul class='cv-key is-row' aria-hidden='true'>{key}</ul>{_pulse(t) if full or brief else ''}<p class='hu-note'>{said}</p>{numbers(t) if full else ''}</div>")


def small(t: Trace, longest: float) -> str:
    """En chico, para una fila: tan ancha como duró, contra la más larga de la semana."""
    share = min(max(t.seconds / longest, 0.22), 1.0) * 100 if longest else 100.0
    return f"<span class='hu-mini' aria-hidden='true'><span style='width:{share:.0f}%'>{_bars(t, {})}</span></span>"
