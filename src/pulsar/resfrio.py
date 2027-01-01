# Escrito por Matías Hernán
"""«Tengo una molestia», cuando es un resfrío: bajar mientras dura y volver de a poco.

Es de todo el cuerpo, así que es uno solo para el gimnasio y para correr: se guarda junto a la zona que cuidas (molestia.py). Dices cómo te sientes y, cada
día, cómo sigue:

* Nariz o garganta, sin fiebre y con ánimo: sigues con el 80% de tu peso y una serie menos, o con trotes suaves de 30 minutos, mientras dure. Al pasar, lo de siempre.
* Fiebre, pecho, dolor de cuerpo o de cabeza fuerte, o mucho cansancio: descansas hasta pasar un día entero sin eso. Después, 3 días al 60%, hasta completar una semana al 80%, y lo de siempre.

Lo que sale de los estudios: hacer ejercicio moderado con un resfrío no lo empeoró ni lo alargó (Weidner y cols., 1998), los síntomas duran unos 7 días
(Snyders y cols., 2022) y con fiebre o malestar general no se entrena, y se vuelve de a poco (Dick y Diehl, 2014). Separar solo por el cuello no quedó
respaldado: en 84 deportistas, la fiebre, el dolor de cabeza y el cansancio fuerte fueron con volver más tarde, un dato temprano (Snyders y cols., 2022). Los porcentajes y los días, no: son una regla de Pulsar.

Lo que levantas más liviano esos días no cuenta para tu fuerza (molestia.mark). Con un plan de carrera, las salidas las baja «No me siento bien» (ajustes.unwell).
"""

from __future__ import annotations

import html
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from .formats import fmt_short

if TYPE_CHECKING:
    from .analysis import Analysis

NOW, PAST = "resfrio", "resfrios"  # dentro de lo que se guarda en molestia.KEY
BAD = "No se entendió. Recarga la página."
STEPS = (0.0, 0.6, 0.8, 1.0)  # paso -> parte de tu peso; 0: descansas
JOG = (0, 20, 30, 0)  # y minutos de trote suave, como mucho
LAST = len(STEPS) - 1
EASIER, FULL = 3, 7  # tras un día sin fiebre: hasta cuándo va el 60% y desde cuándo, lo de siempre
LONG = 10  # días: con más, conviene consultar; y si no dices nada en ese tiempo, se da por pasado
USUAL_DAYS = 5  # con un plan: por cuántos días se bajan tus salidas, si no lo eliges
KEEP, ENTRIES = 10, 60
KINDS = ("leve", "fuerte")
SAID = ("sigue", "peor", "sano", "fue")  # sigue igual, con fiebre, un día entero sin fiebre, ya pasó
NAME = "un resfrío"  # por qué baja un ejercicio (progresion.Advice.care)
SIGNS = "te duele el pecho, te falta el aire, sientes el corazón acelerado o la fiebre no baja"


@dataclass(frozen=True)
class Cold:
    start: date
    since: str  # cuándo partió tu último entrenamiento de antes
    strong: bool  # con fiebre o malestar en todo el cuerpo
    log: tuple[tuple[date, str], ...] = ()
    end: date | None = None
    until: str = ""  # cuándo partió el último entrenamiento antes de cerrarlo

    def _read(self, day: date) -> tuple[bool, date | None, bool]:
        """(¿descansas?, desde cuándo vuelves, ¿ya pasó?), con lo que dijiste hasta ese día."""
        rest, back, gone = self.strong, None, False
        for when, said in self.log:
            if when > day:
                break
            if said == "peor":
                rest, back, gone = True, None, False
            elif said in ("sano", "fue"):
                back = when if rest else back
                rest, gone = False, gone or said == "fue"
        return rest, back, gone

    def back(self, day: date) -> date | None:
        """Desde cuándo vuelves de a poco, si tuviste que descansar."""
        return self._read(day)[1]

    def step(self, day: date) -> int:
        rest, back, gone = self._read(day)
        if rest:
            return 0
        heard = max([self.start, *(d for d, _ in self.log if d <= day)])
        gone = gone or (day - heard).days >= LONG
        if back is not None and (day - back).days < FULL:
            return 1 if (day - back).days < EASIER else 2
        return LAST if gone else 2

    def on(self, day: date) -> int:
        """El paso con que entrenaste ese día: lo que respondiste ese mismo día, salvo que ya no tenías fiebre, no cambia lo que hiciste."""
        return replace(self, log=tuple((d, said) for d, said in self.log if d != day or said == "sano")).step(day)

    def during(self, start: str, day: date) -> bool:
        """¿Ese entrenamiento fue con el resfrío, o volviendo de él?"""
        return start > self.since and self.start <= day + timedelta(days=1) and (self.end is None or start <= self.until) and self.on(max(day, self.start)) < LAST

    def asks(self, today: date) -> str:
        """Lo que falta saber hoy: «fiebre», «sigue» o nada."""
        rest, _, gone = self._read(today)
        if today <= self.start or any(d == today for d, _ in self.log):
            return ""
        return "fiebre" if rest else "" if gone else "sigue"

    def long(self, today: date) -> bool:
        return (today - self.start).days >= LONG and not self._read(today)[2]


def read(value: Any) -> Cold | None:
    """Un resfrío guardado. None si se dañó."""
    try:
        if value.get("como") not in KINDS:
            return None
        log = sorted(((date.fromisoformat(x["dia"]), x["como"]) for x in value.get("registros") or [] if x["como"] in SAID), key=lambda x: x[0])
        end = value.get("fin")
        return Cold(date.fromisoformat(value["inicio"]), str(value.get("desde") or ""), value["como"] == "fuerte", tuple(log), date.fromisoformat(end) if end else None, str(value.get("hasta") or ""))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def saved(value: Mapping[str, Any], today: date) -> Cold | None:
    """El que tienes ahora, si todavía cambia algo."""
    x = read(value.get(NOW)) if value.get(NOW) else None
    return x if x and x.step(today) < LAST else None


def current(a: Analysis) -> Cold | None:
    return saved(a.ache, a.today.date)


def every(value: Mapping[str, Any]) -> list[Cold]:
    past = value.get(PAST)
    return [x for v in (*(past if isinstance(past, list) else []), value.get(NOW)) if v and (x := read(v))]


def between(value: Mapping[str, Any], start: date, end: date) -> bool:
    """¿Estabas resfriado, o volviendo de un resfrío, alguno de esos días?"""
    days = [start + timedelta(days=k) for k in range((end - start).days + 1)]
    return any(x.start <= d and (x.end is None or d <= x.end) and x.step(d) < LAST for x in every(value) for d in days)


def kept(value: Mapping[str, Any]) -> dict[str, Any]:
    """Lo del resfrío, para no perderlo al guardar la zona que cuidas."""
    return {k: value[k] for k in (NOW, PAST) if k in value}


def change(value: Mapping[str, Any], told: Any, today: date, latest: str) -> tuple[dict[str, Any], str]:
    """Lo guardado con lo que dijiste, y qué responder. ``latest``: cuándo partió tu último entrenamiento. ValueError, con un mensaje, si no se puede."""
    if not isinstance(told, Mapping):
        raise ValueError(BAD)
    out, past = dict(value), [x for x in value.get(PAST) or [] if read(x)] if isinstance(value.get(PAST), list) else []
    now = saved(value, today)
    if "empezar" in told:
        if told["empezar"] not in KINDS:
            raise ValueError(BAD)
        if now is None:
            if read(value.get(NOW)):  # uno que se dio por pasado solo
                past.append({**value[NOW], "fin": today.isoformat(), "hasta": latest})
            out |= {NOW: {"inicio": today.isoformat(), "desde": latest, "como": told["empezar"], "registros": []}, PAST: past[-KEEP:]}
            return out, _text(saved(out, today), today)
        told = {"como": "peor" if told["empezar"] == "fuerte" else "sigue"}  # ya lo tenías: es cómo sigue
    if now is None:
        raise ValueError("Ese resfrío ya está cerrado. Recarga la página.")
    if told.get("fin") is True or told.get("como") in SAID:
        log = [x for x in value[NOW].get("registros") or [] if x.get("dia") != today.isoformat()]
        if told.get("fin") is not True:
            log.append({"dia": today.isoformat(), "como": told["como"]})
        fresh = {**value[NOW], "registros": log[-ENTRIES:]}
        x = read(fresh)
        if told.get("fin") is True or x.step(today) == LAST:
            out.pop(NOW)
            out[PAST] = [*past, {**fresh, "fin": today.isoformat(), "hasta": latest}][-KEEP:]
            return out, "Qué bueno. Vuelves a lo de siempre."
        out[NOW] = fresh
        return out, "Anotado." if x.step(today) == now.step(today) and told.get("como") != "fue" else _text(x, today)
    raise ValueError(BAD)


def _text(x: Cold, today: date) -> str:
    step = x.step(today)
    return ("Listo: descansa hasta pasar un día entero sin fiebre ni malestar." if step == 0 else "Listo: vuelves de a poco." if x.back(today) else "Listo: bajo la carga mientras dure el resfrío.")


# ------------------------------------------------------------------ cómo se ve

ICON = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M14 14.2V5.4a2 2 0 1 0-4 0v8.8a4 4 0 1 0 4 0ZM12 9.5v7'/></svg>"


def pct(step: int) -> str:
    return f"{round(STEPS[step] * 100)}%"


def _dose(step: int, run: bool) -> str:
    return f"Trotes suaves, de {JOG[step]} min o menos" if run else f"{pct(step)} de tu peso y una serie menos"


def _till(x: Cold, today: date) -> str:
    step, back = x.step(today), x.back(today)
    if step == 0:
        return "hasta pasar un día sin fiebre ni malestar"
    if back is None or (today - back).days >= FULL:
        return "mientras dure"
    return f"hasta el {fmt_short(back + timedelta(days=(EASIER if step == 1 else FULL) - 1), today)}"


def status(x: Cold, today: date, run: bool = False) -> str:
    """En una línea: qué haces hoy y hasta cuándo."""
    step = x.step(today)
    return f"{_dose(step, run)}, {_till(x, today)}" if step else f"Descansa {_till(x, today)}"


def strip(x: Cold, today: date, put: Callable[[Mapping[str, Any]], str], *, run: bool = False) -> str:
    """Mientras dura: qué haces hoy y cómo sigue. ``put``: el atributo con que se guarda cada respuesta."""
    step, asks = x.step(today), x.asks(today)
    bar = "".join(f"<i{' class=on' if n <= step else ''}></i>" for n in range(1, LAST + 1))
    asked, options = (("¿Pasaste un día entero sin fiebre ni malestar?", (("sano", "Sí"), ("sigue", "Todavía no"))) if asks == "fiebre"
                      else ("¿Cómo sigue el resfrío?", (("fue", "Ya pasó"), ("sigue", "Igual"), ("peor", "Empeoró"))))
    buttons = "".join(f"<button type='button' {put({'resfrio': {'como': k}})}>{v}</button>" for k, v in options)
    long = "<p class='mo-slow'>Lleva más de 10 días: conviene que te vea un médico.</p>" if x.long(today) else ""
    return (f"<div class='mo mo-cold'><button type='button' class='mo-top' data-ache-open='{'correr' if run else ''}' data-ache-tab='resfrio'>{ICON}<span><b>Con un resfrío</b>"
            f"<small>{html.escape(status(x, today, run))}</small><span class='mo-bar' aria-hidden='true'>{bar}</span></span></button>"
            f"{f'<div class=mo-ask><b>{asked}</b><div class=mo-how>{buttons}</div></div>' if asks else ''}{long}</div>")


def data(x: Cold | None, today: date, *, run: bool = False) -> dict[str, Any]:
    """Lo que necesita la hoja (web/molestia.js)."""
    out: dict[str, Any] = {"sig": SIGNS, "st": [round(p * 100) for p in STEPS], "jog": list(JOG)}
    if x:
        till = _till(x, today)
        out["on"] = {"step": x.step(today), "say": f"{till[0].upper()}{till[1:]}.", "back": x.back(today) is not None}
    return out
