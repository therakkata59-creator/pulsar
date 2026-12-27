# Escrito por Matías Hernán
"""El plan de 4 etapas para el tendón de la rodilla (el que duele justo bajo o sobre la rótula, hace meses), dentro de «Tengo una molestia».

Bajar el peso y volver a subirlo (molestia.py) sirve para una molestia de días. Un tendón que duele hace meses necesita carga, y en un orden:

1. Peso quieto: aguantar 45 segundos sin mover.
2. Peso lento: 3 segundos al bajar y 3 al subir, primero 15 repeticiones y cada vez menos, con más peso.
3. Saltos de a poco, además del peso lento.
4. Tu rutina de siempre, con un ejercicio lento que se mantiene.

Las etapas y la prueba para pasar de una a otra (una sentadilla a una pierna con 3 o menos de 10, y al menos una semana) salen de Breda y cols. (2021). Las
repeticiones, las semanas y el ritmo del peso lento, de Kongsgaard y cols. (2009). Que 5 de 10 de dolor se acepte si se va a la mañana siguiente, de los
mismos estudios. Qué parte de tu peso va en cada peldaño es una regla de Pulsar, y así se dice en «Cómo se calcula»: con el 55% del máximo resultó igual que
con el 90% (Agergaard y cols., 2021), así que no hace falta afinar más.

Aquí viven los peldaños, cuándo se sube o se baja y qué ejercicios van. Lo que se guarda, los pesos y la página son los de molestia.py.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from . import gym, progresion, rodilla
from .formats import fmt_short

if TYPE_CHECKING:
    from .molestia import Ache, Entry

ZONE = "rodilla"
NAME = "tendon"  # cómo se guarda
HOLD_S = 45
EASY, MOST = 3, 5  # la prueba se pasa con 3 o menos; al entrenar se acepta hasta 5
GOOD = 2  # sesiones buenas para subir
AGAIN = 7  # días para repetir la prueba, si todavía molesta
LONG_DAYS = 84  # sin llegar a la etapa 3 en 12 semanas, conviene consultar
SLOW, HOLD, JUMP = "lento", "quieto", "salto"  # progresion.TAGS

STAGES = ("", "Peso quieto", "Peso lento", "Saltos de a poco", "Tu rutina de siempre")


@dataclass(frozen=True)
class Rung:
    stage: int  # 0: descansa
    part: float = 0.0  # de tu peso, en los que van lentos
    sets: int = 0
    reps: int = 0
    days: int = 0  # lo mínimo que se queda aquí
    others: float = 0.0  # de tu peso, en los demás que cargan la rodilla; 0: esperan
    jumps: int = 0  # series de 10 saltos


# 15 repeticiones una semana, 12 dos, 10 dos, 8 tres y 6 desde ahí: Kongsgaard y cols. (2009)
RUNGS = (Rung(0), Rung(1, 0.7, 5, 1, 7), Rung(2, 0.7, 4, 15, 7), Rung(2, 0.8, 4, 12, 14), Rung(2, 0.9, 4, 10, 14), Rung(2, 0.95, 4, 8, 21),
         Rung(3, 1.0, 4, 6, 14, jumps=3), Rung(3, 1.0, 4, 6, 14, jumps=6), Rung(4, 1.0, 4, 6, 14, others=0.9), Rung(4, 1.0, 4, 6, 14, others=1.0))
LAST = len(RUNGS) - 1
JUMP_REPS = 10
START = {n: next(i for i, r in enumerate(RUNGS) if r.stage == n) for n in range(1, len(STAGES))}  # etapa -> su primer peldaño

TEST = "Haz una sentadilla a una pierna, despacio"
TEST_IMAGE = "https://pump-app.s3.eu-west-2.amazonaws.com/exercise-thumbnails/17621201-Single-Leg-Squat-with-Support-(pistol)_Thighs_thumbnail_@3x.jpg"
PAIN = f"Hasta {MOST} de 10 de molestia está bien. Si molesta más, para ahí."
LONG = "<p class='mo-slow'>Llevas 12 semanas sin llegar a los saltos: conviene que la vea un kinesiólogo o médico.</p>"


# ------------------------------------------------------------------ por dónde vas


@dataclass(frozen=True)
class Place:
    step: int  # el peldaño
    good: int  # sesiones buenas en él
    since: date  # desde cuándo estás en el peldaño
    stage_since: date  # y en la etapa
    due: bool  # toca la prueba para pasar de etapa
    again: date | None = None  # la prueba molestó: cuándo se repite

    @property
    def rung(self) -> Rung:
        return RUNGS[self.step]

    def week(self, today: date) -> int:
        return max((today - self.stage_since).days, 0) // 7 + 1


def first(level: int) -> int:
    """De dónde se parte: con 3 o menos, moviendo el peso; con 4 o 5, sin mover; con más, descansa."""
    return 0 if level > MOST else START[1] if level > EASY else START[2]


def _ladder(jumps: bool) -> list[int]:
    return [i for i, r in enumerate(RUNGS) if jumps or not r.jumps]


def follow(x: Ache, today: date, log: Sequence[Entry] | None = None) -> Place:
    """Por dónde vas según lo que respondiste. Dentro de una etapa se sube solo; para pasar a la que sigue se hace la prueba."""
    ladder = _ladder(x.jumps)

    def fit(n: int) -> int:
        return next(i for i in ladder if i >= n)

    def beside(n: int, by: int) -> int:
        return ladder[min(max(ladder.index(n) + by, 0), len(ladder) - 1)]

    step, good = fit(first(x.level)), 0
    since = stage_since = last = x.start
    wait: date | None = None  # la prueba molestó: hasta cuándo no se repite

    def to(n: int, day: date) -> None:
        nonlocal step, good, since, stage_since, wait
        if RUNGS[n].stage != RUNGS[step].stage:
            stage_since = day
        step, good, since, wait = n, 0, day, None

    def ready(day: date) -> bool:
        return 0 < step < LAST and good >= GOOD and (day - since).days >= RUNGS[step].days

    def changes_stage() -> bool:
        return RUNGS[beside(step, 1)].stage != RUNGS[step].stage

    def settle(day: date) -> None:
        if ready(day) and not changes_stage():
            to(beside(step, 1), max(last, since + timedelta(days=RUNGS[step].days)))

    def due(day: date) -> bool:
        return ready(day) and changes_stage() and (wait is None or day >= wait)

    for e in x.log if log is None else log:
        settle(e.day)
        if e.step is not None:
            to(fit(e.step), e.day)
        elif e.test is not None:
            if due(e.day):
                if e.test <= EASY:
                    to(beside(step, 1), e.day)
                else:
                    wait = e.day + timedelta(days=AGAIN)
        elif e.resting:
            if step == 0 and e.pain is not None and e.pain <= MOST:
                to(1, e.day)
        elif (e.pain or 0) > MOST or e.morning == "peor":
            to(beside(step, -1), e.day)
        elif step and (e.morning or e.day < today):  # la de hoy cuenta recién cuando se sabe cómo amaneciste
            good, last = good + 1, e.day
    settle(today)
    return Place(step, good, since, stage_since, due(today), wait if ready(today) and wait and wait > today else None)


def done(x: Ache, today: date) -> bool:
    """Ya entrenaste dos semanas con tu peso de siempre, sin molestias que te frenen."""
    at = follow(x, today)
    return at.step == LAST and at.good >= GOOD and (today - at.since).days >= RUNGS[LAST].days


def slow(x: Ache, today: date) -> bool:
    return (today - x.start).days >= LONG_DAYS and follow(x, today).rung.stage < 3


# ------------------------------------------------------------------ cómo se dice


def dose(rung: Rung) -> str:
    """«4 × 12», «5 × 45 s»."""
    return f"{rung.sets} × {HOLD_S} s" if rung.stage == 1 else f"{rung.sets} × {rung.reps}"


def said(rung: Rung) -> str:
    """«peso lento, 4 × 12»."""
    if rung.stage == 0:
        return "esa zona descansa"
    if rung.stage == 3:
        return f"peso lento y saltos, {rung.jumps} × {JUMP_REPS}"
    return f"{'peso quieto' if rung.stage == 1 else 'peso lento'}, {dose(rung)}" if rung.stage < 4 else f"tu rutina, al {rung.others:.0%} de tu peso"


def moved(before: int, after: int) -> str:
    """Qué decir cuando cambias de peldaño."""
    old, new = RUNGS[before], RUNGS[after]
    if new.stage == 0:
        return f"Mejor descansa la zona hasta que moleste {MOST} o menos."
    text = said(new)
    if new.stage != old.stage:
        return f"{'Pasas' if after > before else 'Vuelves'} a la etapa {new.stage}: {text}."
    return f"{'Subes' if after > before else 'Bajas'} a {dose(new)}, al {new.part:.0%} de tu peso." if new.stage == 2 else f"{'Subes' if after > before else 'Bajas'}: {text}."


# ------------------------------------------------------------------ qué ejercicios van


def _has(key: str, *words: str) -> bool:
    return all(w in key for w in words)


def _order(key: str, muscle: str, kind: str, hold: bool) -> tuple[bool, int] | None:
    """(si mueve solo la rodilla, qué tan bien sirve: menos es mejor). None: no sirve para esto. Los estudios usaron extensión, prensa, hack y sentadilla."""
    if any(w in key for w in ("jump", "salto", "lunge", "zancada", "estocada", "split", "bulgar", "pistol", "sissy", "step up")):
        return None  # a una pierna y con el cuerpo encima cargan mucho más el tendón: vuelven en la última etapa
    if _has(key, "extension") and muscle == "quadriceps" and not progresion.compound(key, muscle):
        return True, 0 if any(w in key for w in ("una pierna", "single", "unilateral")) else 1
    if kind == "tiempo":
        return (False, 1) if hold and _has(key, "wall") else None
    machine = 0 if _has(key, "press") and any(w in key for w in ("leg", "pierna")) or "prensa" in key else 2 if "hack" in key else None
    if machine is None and any(w in key for w in ("squat", "sentadilla")):
        machine = 3 if any(w in key for w in ("smith", "maquina", "machine")) else None if hold else 4 if any(w in key for w in ("barbell", "barra")) else 5  # sin mover, solo donde la máquina sostiene el peso
    return None if machine is None else (False, machine)


def pick(found: Sequence[tuple[str, str, str]], rung: Rung, changes: Mapping[str, str] | None) -> frozenset[str]:
    """Cuáles de los que cargan la rodilla van lentos (o quietos) en una sesión: una prensa o sentadilla y una extensión; en la primera y la última etapa, uno.
    ``found``: (ejercicio, músculo, tipo). Los que elegiste tú van siempre."""
    changes, hold = changes or {}, rung.stage == 1
    mine = [k for k, _, _ in found if changes.get(k) == "cuidar"]
    ranked = sorted(((o, i, k) for i, (k, muscle, kind) in enumerate(found) if k not in mine and (o := _order(k, muscle, kind, hold)) is not None), key=lambda f: (f[0][1], f[1]))
    alone, pressed = [k for o, _, k in ranked if o[0]], [k for o, _, k in ranked if not o[0]]
    if rung.stage in (1, 4):
        best = (alone or pressed)[:1]
    else:
        best = [*pressed[:1], *alone[:1]]
        best += [k for _, _, k in ranked if k not in best][:2 - len(best)]
    room = max((1 if rung.stage in (1, 4) else 2) - len(mine), 0)
    return frozenset([*mine, *best[:room]])


def limit(rung: Rung, spots: Sequence[str]) -> int:
    """Hasta cuántos grados doblarla en un ejercicio lento. 0: como siempre. El tendón de arriba de la rótula se carga más mientras más se dobla: parte poco y
    llega al fondo recién con tu peso completo."""
    if "arriba" not in spots:
        return rodilla.SQUARE
    return rodilla.bend(("arriba",), rung.part) or (rodilla.SQUARE if "abajo" in spots else 0)


def _depth(rung: Rung, spots: Sequence[str]) -> str:
    if rung.stage == 1:
        return " poco doblada" if "arriba" in spots else " a medio doblar"
    degrees = limit(rung, spots)
    return f", doblando la rodilla hasta unos {degrees}°" if degrees == rodilla.LITTLE else f", sin doblar la rodilla más de {degrees}°" if degrees else ", y ya puedes doblarla como siempre"


def slowly(e: progresion.Advice, rung: Rung, weight: float | None, base: float | None, spots: Sequence[str] = ()) -> progresion.Advice:
    """Un ejercicio con peso lento o quieto. ``e`` ya trae lo que es igual en todos los que se cuidan (molestia._calm)."""
    hold, reps, depth = rung.stage == 1, (rung.reps, rung.reps), _depth(rung, spots)
    of = "" if not weight or e.kind != "peso" else ", con tu peso de siempre" if rung.part == 1 else f", al {rung.part:.0%} de tu peso"
    why = (f"Etapa 4 de 4: este sigue lento{of}, para que el tendón no pierda lo ganado." if rung.stage == 4 else
           f"Etapa {rung.stage} de 4: {'peso quieto' if hold else 'peso lento'}{of}.")
    how = (f"1 repetición son {HOLD_S} segundos sin mover, con la rodilla{depth}." if hold else f"Cuenta 3 segundos al bajar y 3 al subir{depth}.")
    calm = replace(e, action=HOLD if hold else SLOW, why=why, notes=(how, PAIN), effort="RPE 7–8 · respira, sin aguantar el aire" if hold else "RPE 7–8 · sin llegar al fallo", rest=120 if hold else 150, sets=rung.sets, reps=reps)
    if e.kind == "tiempo":
        return replace(calm, notes=(f"Sin mover, con la rodilla{depth}.", PAIN), series=tuple(progresion.SetPlan("normal", None, None, HOLD_S) for _ in range(rung.sets)), plan=dose(rung), reps=None)
    series = tuple(progresion.SetPlan("normal", weight, reps) for _ in range(rung.sets))
    if weight and base:
        return replace(calm, weight=weight, scale=weight / base, series=series, plan=f"{gym.kg(weight)} kg · {dose(rung)}{' sin mover' if hold else ' lento'}")
    first = "" if e.kind != "peso" else " Elige un peso con el que llegues bien, sin que el dolor pase de 5."
    return replace(calm, weight=None, series=series, plan=f"{dose(rung)}{' sin mover' if hold else ' lento'}", why=why + first)


def added(rung: Rung, name: str, key: str, care: str, today: date) -> progresion.Advice:
    """Un ejercicio que suma el plan y no está en tu rutina: los saltos o, si no hay con qué aguantar el peso quieto, la sentadilla contra la pared."""
    jump = key == "jump squat"
    series = (tuple(progresion.SetPlan("normal", None, (JUMP_REPS, JUMP_REPS)) for _ in range(rung.jumps)) if jump else
              tuple(progresion.SetPlan("normal", None, None, HOLD_S) for _ in range(rung.sets)))
    return progresion.Advice(
        exercise=name, group="cuadriceps", kind="reps" if jump else "tiempo", action=JUMP if jump else HOLD, plan=f"{rung.jumps} × {JUMP_REPS} saltos, sin peso" if jump else f"{dose(rung)} sin mover",
        effort="Tranquilo · cada salto, bien hecho" if jump else "RPE 7–8 · respira, sin aguantar el aire",
        why=f"Etapa {rung.stage} de 4: {'el tendón se vuelve a acostumbrar a saltar' if jump else 'peso quieto'}. No está en tu rutina: lo suma el plan.",
        notes=("Con las dos piernas. Cae suave y con las rodillas dobladas." if jump else "Con la espalda en la pared y la rodilla a medio doblar.", PAIN),
        last="", last_day=today, sessions=0, weight=None, sets=len(series), reps=(JUMP_REPS, JUMP_REPS) if jump else None, learned=False, e1rm=None, change=None, status=None, best="", best_now=False,
        spark=(), series=series, muscle="quadriceps", rest=120, care=care, added=True)


def extra(rung: Rung, slow_ones: Iterable[str], knee: bool) -> str:
    """Qué suma el plan a una sesión que carga la rodilla. Vacío: nada."""
    if not knee:
        return ""
    return "jump squat" if rung.jumps else "wall sit" if rung.stage == 1 and not list(slow_ones) else ""


def _shown(key: str) -> tuple[str, str]:
    """(nombre, imagen) de un ejercicio que suma el plan."""
    name, _, image = gym.ADDED[key]
    return name, image


def brief(x: progresion.Advice) -> str:
    """Un ejercicio del plan en pocas palabras, para una lista. Vacío: no es del plan."""
    return {SLOW: "Lento, 3 s al bajar y 3 al subir", HOLD: f"Sin mover, {HOLD_S} s cada vez", JUMP: "Lo suma el plan de tu rodilla"}.get(x.action, "")


# ------------------------------------------------------------------ la hoja


def data(x: Ache, today: date, exercises: Sequence[tuple[str, str, str, str]]) -> dict[str, Any]:
    """Las 4 etapas para web/molestia.js. ``exercises``: los tuyos que cargan la rodilla (nombre, músculo, tipo, imagen), sin repetir."""
    at, ladder = follow(x, today), _ladder(x.jumps)
    keyed = [((gym.plain(n) or n), m, k) for n, m, k, _ in exercises]
    shown = {gym.plain(n) or n: (n, image) for n, _, _, image in exercises}
    cards = []
    for stage, name in enumerate(STAGES[1:], 1):
        rung = at.rung if at.rung.stage == stage else RUNGS[START[stage]]
        slow_ones = pick(keyed, rung, x.changes)
        rows = [[*shown[k], dose(rung) + (" sin mover" if stage == 1 else " lento")] for k, _, _ in keyed if k in slow_ones][:2]
        if stage == 3:
            low, high = (r.jumps for r in RUNGS if r.jumps)
            rows = [[*_shown("jump squat"), f"{rung.jumps} × {JUMP_REPS} sin peso" if at.rung.stage == 3 else f"de {low} × {JUMP_REPS} a {high} × {JUMP_REPS}, sin peso"]]
        elif stage == 1 and not rows:
            rows = [[*_shown("wall sit"), f"{dose(rung)} sin mover"]]
        elif stage == 4:
            busy = pick(keyed, RUNGS[START[2]], x.changes)  # mejor uno de los que esperaban y, entre ellos, una sentadilla o prensa
            back = min((k for k, _, _ in keyed if k not in slow_ones), key=lambda k: (k in busy, "extension" in k), default=None)
            rows = [[*shown[back], "vuelve con el 90% de tu peso"]] * bool(back) + [[n, image, "sigue lento, 4 × 6"] for n, image, _ in rows[:1]]
        cards.append({"n": name, "s": {1: f"Aguantas {HOLD_S} segundos sin mover", 2: "3 segundos al bajar y 3 al subir", 3: "Además del peso lento, cada 3 días o más", 4: "Vuelve todo, y un ejercicio sigue lento"}[stage],
                      "e": rows, "to": START[stage], "off": int(START[stage] not in ladder)})
    return {"stage": at.rung.stage, "week": at.week(today), "said": said(at.rung), "next": _next(at, x, today), "due": int(at.due), "jumps": int(x.jumps), "c": cards}


def _next(at: Place, x: Ache, today: date) -> str:
    """Qué falta para subir, en una frase."""
    rung = at.rung
    if rung.stage == 0:
        return f"Partes con peso quieto cuando moleste {MOST} o menos."
    if at.due:
        return "Haz la prueba para pasar de etapa."
    days, sessions = max(rung.days - (today - at.since).days, 0), max(GOOD - at.good, 0)
    left = " y ".join([*([f"{sessions} sesión buena" if sessions == 1 else f"{sessions} sesiones buenas"] if sessions else []), *(["1 día" if days == 1 else f"{days} días"] if days else [])])
    if at.step == LAST:
        return f"Se cierra solo en {left}." if left else "Se cierra solo con la próxima sesión buena."
    ladder = _ladder(x.jumps)
    after = RUNGS[ladder[ladder.index(at.step) + 1]]
    goal = "hacer la prueba y pasar de etapa" if after.stage != rung.stage else f"subir a {after.jumps} × {JUMP_REPS} saltos" if after.jumps else f"subir a {dose(after)}" if after.stage == 2 else "volver a tu peso"
    if at.again:
        return f"La prueba todavía molestó: la repites el {fmt_short(at.again, today)}."
    return f"Te falta{'n' if sessions > 1 or days > 1 or sessions and days else ''} {left} para {goal}."
