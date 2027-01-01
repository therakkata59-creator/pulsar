# Escrito por Matías Hernán
"""Pruebas de 4 semanas: una semana de una forma y la siguiente de la otra, para saber qué te sirve a ti.

Mirar tus datos viejos (rendir.py) dice qué cosas van juntas, pero no cuál causa cuál: quizás partiste al fallo justo los días en que venías
cansado. Alternar por semanas, decidido de antemano, separa una cosa de la otra. Se hace una prueba a la vez.

* ``fallo``: en los ejercicios de un solo músculo, la primera serie se deja a 1 o 2 repeticiones del fallo o se lleva al fallo. Se comparan las tres
  primeras series de cada ejercicio, en el mismo gimnasio. Los compuestos quedan fuera: ahí no se busca el fallo.
* ``dormir``: acostarte antes de cierta hora, o como siempre. Se compara cuánto duermes.

Solo cuentan las series y las noches en que de verdad hiciste lo que tocaba. Si la diferencia puede ser casualidad, se dice «dio lo mismo».
"""

from __future__ import annotations

import html
import json
import random
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean, median
from typing import Any

from . import db, insights, progresion, rendir
from .analysis import TRIAL_KEY, Analysis, saved_json
from .formats import clock, clock_words, fmt, fmt_short

BAD = "No se entendió la prueba. Recarga la página."
WEEKS = 4
KEEP = 6  # las que quedan en el historial
STOPPED, FAILED = 9.0, 9.5  # RPE de la primera serie: hasta aquí te quedaba 1; desde aquí, fue al fallo
MIN_EXERCISES = 6
MIN_NIGHTS = 8
WORTH_SLEEP = 0.25  # horas de sueño que ya valen la pena
CALM = {"sube", "repite"}
SAYS = {"fallo": ("En la primera serie, deja 1 o 2 repeticiones sin hacer.", "Haz la primera serie al fallo."), "dormir": ("Acuéstate antes de {hora}.", "Acuéstate como siempre.")}
SHORT = {"fallo": ("dejas 1 o 2", "al fallo"), "dormir": ("temprano", "como siempre")}
TITLE = {"fallo": "¿Te conviene partir al fallo?", "dormir": "¿Te sirve acostarte antes de {hora}?"}


@dataclass(frozen=True)
class Trial:
    key: str
    start: date  # un lunes
    hour: float = 1.0  # la hora de acostarse, contada desde la medianoche

    def week(self, day: date) -> int:
        """En qué semana cae: 0 a 3; negativa si no ha partido; 4 o más si terminó."""
        return (day - self.start).days // 7

    @property
    def end(self) -> date:
        return self.start + timedelta(weeks=WEEKS)

    def text(self, text: str) -> str:
        return text.format(hora=clock_words(self.hour))


def _trial(value: Any) -> Trial | None:
    try:
        found = Trial(str(value["clave"]), date.fromisoformat(value["inicio"]), float(value.get("hora", 1.0)))
    except (KeyError, TypeError, ValueError):
        return None
    return found if found.key in SAYS and found.start.weekday() == 0 else None


def current(a: Analysis) -> Trial | None:
    return _trial(a.trial.get("actual"))


def save(conn: sqlite3.Connection, value: Any, today: date) -> str:
    """``empezar``: cuál, desde el próximo lunes. ``quitar``: dejarla."""
    if not isinstance(value, Mapping):
        raise ValueError(BAD)
    now = saved_json(conn, TRIAL_KEY)
    past, going = [x for x in now.get("hechas") or [] if _trial(x)], _trial(now.get("actual"))
    if going and going.end <= today:
        past.append(now["actual"])
    if value.get("quitar") is True:
        fresh, said = {"hechas": past[-KEEP:]}, "Listo: dejamos la prueba."
    elif value.get("empezar") in SAYS:
        if going and going.end > today:
            raise ValueError("Ya tienes una prueba en curso: de a una se sabe qué fue lo que funcionó.")
        start = insights.monday(today + timedelta(days=6))  # hoy mismo, si es lunes
        made = {"clave": value["empezar"], "inicio": start.isoformat()}
        if made["clave"] == "dormir":
            hour = value.get("hora")
            if isinstance(hour, bool) or not isinstance(hour, (int, float)) or not -3 <= hour <= 5:
                raise ValueError(BAD)
            made["hora"] = round(hour * 2) / 2
        fresh, said = {"actual": made, "hechas": past[-KEEP:]}, f"Listo: la prueba parte el lunes {_day(start)}." if start > today else "Listo: la prueba parte hoy."
    else:
        raise ValueError(BAD)
    with conn:
        db.set_meta(conn, TRIAL_KEY, json.dumps(fresh, ensure_ascii=False))
    return said


# ------------------------------------------------------------------ lo que se te pide


def _single(x: progresion.Advice) -> bool:
    return x.kind == "peso" and x.action in CALM and not progresion.compound(x.exercise, x.muscle) and sum(s.kind == "normal" for s in x.series) >= 3


def mark(a: Analysis, advice: Sequence[progresion.Advice]) -> tuple[progresion.Advice, ...]:
    """Los ejercicios de tu sesión, con lo que pide la prueba esta semana. Va en la nota: en Pulsar y en Hevy."""
    t = current(a)
    week = t.week(a.today.date) if t and t.key == "fallo" else -1
    if not 0 <= week < WEEKS:
        return tuple(advice)
    said = f"Prueba, semana {week + 1} de {WEEKS}: {SAYS['fallo'][week % 2][:1].lower()}{SAYS['fallo'][week % 2][1:]}"
    return tuple(replace(x, notes=(said, *x.notes)) if _single(x) else x for x in advice)


def to_failure(a: Analysis, day: date) -> bool:
    """¿Ese día una prueba pedía llevar al fallo la primera serie?"""
    every = [t for x in (a.trial.get("actual"), *(a.trial.get("hechas") or [])) if (t := _trial(x)) and t.key == "fallo"]
    return any(0 <= t.week(day) < WEEKS and t.week(day) % 2 == 1 for t in every)


# ------------------------------------------------------------------ qué ganó


@dataclass(frozen=True)
class Result:
    title: str
    text: str


def result(a: Analysis, t: Trial) -> Result:
    return _failure(a, t) if t.key == "fallo" else _sleep(a, t)


def _failure(a: Analysis, t: Trial) -> Result:
    done = [w for w in a.gym if t.start.isoformat() <= w.date < t.end.isoformat()]
    h, gaps = progresion.history(done, a.same_gear), []
    for ex in h.exercises:
        for sessions in h.by_gym(ex).values():
            sides: tuple[list[float], list[float]] = ([], [])
            for x in sessions:
                sets, late = progresion.straight(x.sets)[:3], t.week(x.day) % 2
                if len(sets) < 3 or sets[0].rpe is None or progresion.compound(h.names[ex], sets[0].muscle) or (sets[0].rpe < FAILED if late else sets[0].rpe > STOPPED):
                    continue
                values = [e for s in sets if (e := progresion.estimate(s.weight_kg or 0, s.reps or 0))]
                if len(values) == 3:
                    sides[late].append(mean(values))
            if sides[0] and sides[1]:
                gaps.append((mean(sides[0]) / mean(sides[1]) - 1) * 100)
    if len(gaps) < MIN_EXERCISES:
        return Result("Faltaron datos", (f"Solo se pudieron comparar {len(gaps)} ejercicios" if len(gaps) > 1 else "Casi no hubo ejercicios que comparar") + f": hacen falta {MIN_EXERCISES}, hechos de las dos formas y con el RPE de la primera serie.")
    rnd = random.Random(7)
    x = rendir.effect(mean(gaps), [mean(rnd.choices(gaps, k=len(gaps))) for _ in range(rendir.TRIES)], len(gaps))
    if not x.clear:
        return Result("Dio lo mismo", f"En {x.n} ejercicios la diferencia fue de {fmt(abs(x.value))}%: puede ser casualidad. Hazlo como prefieras.")
    return Result("Ganó dejar 1 o 2" if x.value > 0 else "Ganó partir al fallo", f"Rendiste {fmt(abs(x.value))}% más en las tres series, en {x.n} ejercicios.")


def _nights(a: Analysis) -> dict[date, tuple[float, float]]:
    """La noche en que te acostaste -> (a qué hora te dormiste, cuánto dormiste)."""
    return {date.fromisoformat(d) - timedelta(days=1): (w.bed_h, w.sleep_h) for d, w in a.wellness.items() if w.bed_h is not None and w.sleep_h}


def _sleep(a: Analysis, t: Trial) -> Result:
    early, usual, kept = [], [], 0
    for night, (bed, slept) in _nights(a).items():
        if 0 <= (week := t.week(night)) < WEEKS:
            (usual if week % 2 else early).append(slept)
            kept += week % 2 == 0 and bed <= t.hour + 0.25
    if min(len(early), len(usual)) < MIN_NIGHTS or kept < MIN_NIGHTS:
        return Result("Faltaron noches", f"Te acostaste a la hora en {kept} de {len(early)} noches: no alcanza para saberlo.")
    gap = mean(early) - mean(usual)
    if abs(gap) < WORTH_SLEEP:
        return Result("Dio casi lo mismo", f"Dormiste {rendir.hours(mean(early))} las semanas temprano y {rendir.hours(mean(usual))} las de siempre.")
    return Result("Sí te sirve" if gap > 0 else "No te sirvió", f"Dormiste {round(abs(gap) * 60)} min {'más' if gap > 0 else 'menos'} por noche las semanas en que te acostaste temprano.")


# ------------------------------------------------------------------ cómo se ve


def _set(value: Mapping[str, Any]) -> str:
    return f"data-gym-set='{html.escape(json.dumps({'prueba': value}, separators=(',', ':')), quote=True)}'"


def _day(day: date) -> str:
    return fmt_short(day, day)  # sin el año: son las próximas semanas


def _chips(t: Trial, today: date) -> str:
    now = t.week(today)
    return "<ul class='pr-weeks'>" + "".join(
        f"<li class='{'is-a' if n % 2 == 0 else ''}{' is-now' if n == now else ''}'><b>{_day(t.start + timedelta(weeks=n))}</b>{SHORT[t.key][n % 2]}</li>" for n in range(WEEKS)) + "</ul>"


def bed_offer(a: Analysis) -> tuple[float, float, float] | None:
    """(la hora que se propone, lo que duermes antes de ella, lo que duermes si te acuestas 2 horas después). None si no hay de dónde sacarlo."""
    nights = list(_nights(a).values())
    if len(nights) < 40:
        return None
    hour = (median(b for b, _ in nights) - 0.5) // 0.5 * 0.5
    early, late = [s for b, s in nights if b < hour], [s for b, s in nights if b >= hour + 2]
    return (hour, mean(early), mean(late)) if min(len(early), len(late)) >= MIN_NIGHTS and mean(early) - mean(late) >= WORTH_SLEEP else None


def _offer(a: Analysis, key: str, start: date, hour: float = 1.0) -> str:
    t = Trial(key, start, hour)
    known = a.study.failure if a.study and a.study.failure and a.study.failure.clear and a.study.failure.value < 0 else None
    why = ("En tus datos parece que no, pero puede ser que esos días ya venías cansado. Así salimos de la duda." if known else "Con unos funciona y con otros no. Así sabemos qué te pasa a ti.")
    return (f"<h3>{t.text(TITLE[key])}</h3><p class='sub muted'>{why}</p>{_chips(t, a.today.date)}<ol class='pr-steps'><li>Pulsar te dice en cada ejercicio cómo hacer la primera serie. Si lo mandas a Hevy, va en la nota.</li>"
            f"<li>Tú entrenas igual que siempre y anotas el RPE.</li><li>El {_day(t.end)} te digo qué ganó, o si dio lo mismo.</li></ol>"
            f"<button type='button' class='pr-go' {_set({'empezar': key})}>{'Empezar hoy' if start == a.today.date else 'Empezar el lunes'}</button>"
            "<p class='fine'>Solo en ejercicios de un músculo. En los pesados, como sentadilla o press, no se busca el fallo.</p>")


def _other(a: Analysis) -> str:
    found = bed_offer(a)
    if not found:
        return ""
    hour, early, late = found
    return (f"<section class='rd-card pr-other'><h3>Otra que vale la pena</h3><div><p><b>Acostarte antes de {clock_words(hour)}</b><small>Esas noches duermes {rendir.hours(early)}; pasadas las {clock(hour + 2)}, "
            f"{rendir.hours(late)}</small></p><button type='button' {_set({'empezar': 'dormir', 'hora': hour})}>Empezar</button></div></section>")


def card(a: Analysis) -> tuple[str, str]:
    """(la tarjeta, lo que dice cerrada). Vacías si todavía hay poco historial para comparar."""
    today, t = a.today.date, current(a)
    start = insights.monday(today + timedelta(days=6))
    past = [x for v in a.trial.get("hechas") or [] if (x := _trial(v))]
    if t and t.end <= today:
        past, t = [*past, t], None
    done = "".join(f"<li><b>{r.title}</b><small>{x.text(TITLE[x.key])} · {fmt_short(x.start, today)}. {r.text}</small></li>" for x in reversed(past[-3:]) for r in [result(a, x)])
    before = f"<section class='rd-card pr-done'><h3>Lo que ya probaste</h3><ul>{done}</ul></section>" if done else ""
    if t:
        week = t.week(today)
        said = t.text(SAYS[t.key][week % 2]) if week >= 0 else f"Parte el lunes {_day(t.start)}. Hasta entonces, como siempre."
        return (f"<section class='rd-card'><h3>{t.text(TITLE[t.key])}</h3><p class='rd-do'>{'<b>Esta semana:</b> ' if week >= 0 else ''}{said}</p>{_chips(t, today)}<p class='fine'>El {_day(t.end)} te digo qué ganó.</p>"
                f"<button type='button' class='pr-stop' {_set({'quitar': True})}>Dejar la prueba</button></section>{before}", f"semana {week + 1} de {WEEKS}" if week >= 0 else f"parte el {_day(t.start)}")
    if len(a.gym) < 20 and not past:
        return "", ""
    fresh = _result_first(past, today)
    return f"{before if fresh else ''}<section class='rd-card'>{_offer(a, 'fallo', start)}</section>{_other(a)}{'' if fresh else before}<p class='fine'>Una a la vez, para saber qué fue lo que funcionó.</p>", "ya hay resultado" if fresh else "¿partir al fallo?"


def _result_first(past: Sequence[Trial], today: date) -> bool:
    """Una que terminó hace menos de dos semanas va arriba."""
    return bool(past) and (today - past[-1].end).days < 14

