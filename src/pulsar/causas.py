# Escrito por Matías Hernán
"""A qué se puede deber que algo esté fuera de lo normal en ti.

Primero, lo que se ve en tus datos: cuánto y a qué hora entrenaste, cuánto dormiste, a qué hora te acostaste y el estrés del día
anterior. Después, lo que el reloj no puede saber. Son posibles causas, nunca un diagnóstico: los estudios muestran que van juntas,
no que una provoque la otra en tu caso.

* Entrenar fuerte y tarde: en 4 millones de noches, cuanto más fuerte y más cerca de dormirse, pulso más alto y VFC más baja; si se
  termina 4 horas antes o más, el sueño no cambia y el pulso sube apenas (Leota y cols., 2025).
* Acostarse más tarde que de costumbre: desde 30 minutos ya sube el pulso en reposo de esa noche y del día siguiente (Faust y cols., 2020).
* Alcohol: sube el pulso y baja la VFC de la noche, según la dosis, también con poco (Pietilä y cols., 2018).
* Pieza calurosa: sobre 24 °C, más pulso y menos VFC, en personas de 65 años o más (O'Connor y cols., 2025).
* Enfermarse: la respiración de noche sube; se midió con COVID-19 (Natarajan y cols., 2021).
* Segunda mitad del ciclo menstrual: suben la temperatura de la piel, el pulso y la respiración (Goodale y cols., 2019; Alzueta y cols.,
  2022). En la VFC los estudios no coinciden, así que ahí no se nombra. Solo se nombra si tu perfil de Garmin dice que eres mujer.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean, median

from . import ciclo, insights, senales
from .analysis import ActivityMetrics, Analysis
from .formats import fmt, fmt_short, join_words

HARD, HARD_MIN = 1.5, 60.0  # un día duro: 1,5 veces tu carga habitual, y nunca menos que esto
LATE_H = 4.0  # entrenar terminando a menos de 4 horas de dormirte
LATE_LOAD = 0.5  # y que la sesión pese algo: la mitad de tu carga diaria habitual
BED_H, BED_WEEK_H = 1.0, 0.75  # acostarse más tarde que de costumbre: una noche, y en promedio de 7
SLEEP_H, SLEEP_WEEK_H = 1.0, 0.5  # dormir menos
WEEK_MORE = 1.3  # entrenar un 30% más que las 4 semanas anteriores
BASE = 30  # noches anteriores para saber qué es «de costumbre»
MIN_NIGHTS = 14
BODY = frozenset({"hrv", "resting_hr", "stress"})  # lo que cambia con el entrenamiento y los horarios
AIR = frozenset({"breath", "respiration", "skin_temp"})

# Lo que el reloj no puede saber -> en qué datos se nota
UNSEEN: tuple[tuple[str, frozenset[str]], ...] = (
    ("si te estás resfriando", frozenset({"breath", "respiration", "skin_temp", "hrv", "resting_hr"})),
    ("si tomaste alcohol", frozenset({"hrv", "resting_hr", "stress"})),
    ("si hacía calor en la pieza", frozenset({"hrv", "resting_hr", "skin_temp"})),
    ("si tienes muchas preocupaciones", frozenset({"hrv", "stress", "sleep_h"})),
    ("si tomaste café tarde", frozenset({"sleep_h"})),
    ("si estás en altura", frozenset({"breath", "respiration"})),
)
CYCLE = ("si estás en la segunda mitad del ciclo menstrual", frozenset({"breath", "respiration", "skin_temp", "resting_hr"}))
MOST = 4  # lo más que se muestra de cada lista


@dataclass(frozen=True)
class Why:
    """Las posibles causas, listas para mostrar."""

    seen: tuple[str, ...]  # lo que se ve en tus datos: «te dormiste 1 h 20 más tarde que de costumbre»
    unseen: tuple[str, ...]  # lo que el reloj no sabe: «si tomaste alcohol»
    checked: bool  # había con qué buscar en tus datos (si no hay pistas, se puede decir)
    sick: bool  # la combinación que a veces anuncia un resfrío
    short: bool = False  # lo que se salió fue el sueño: «dormiste menos» no es una pista

    @property
    def nothing(self) -> str:
        """Si se buscó y no hay pistas, también sirve saberlo."""
        if self.seen or not self.checked:
            return ""
        return ("no entrenaste de más ni te acostaste más tarde que de costumbre." if self.short else
                "no entrenaste de más, ni dormiste menos, ni te acostaste más tarde que de costumbre.")

    @property
    def unknown(self) -> str:
        """«si tomaste alcohol, si hacía calor en la pieza o si te estás resfriando»."""
        return " o ".join([", ".join(self.unseen[:-1]), self.unseen[-1]] if len(self.unseen) > 1 else self.unseen)


def _span(hours: float) -> str:
    minutes = round(hours * 60 / 10) * 10
    whole, rest = divmod(minutes, 60)
    return f"{whole} h {rest:02d}" if whole and rest else f"{whole} h" if whole else f"{rest} min"


def _named(sessions: Sequence[ActivityMetrics]) -> str:
    """« (Empuje y Zona 2)»: qué hiciste, si los nombres son cortos. Garmin antepone la ciudad: «Ciudad - Largo 8 km»."""
    names = [re.sub(r"^[^-]{2,30} - ", "", " ".join(x.name.split())) for x in sorted(sessions, key=lambda x: -(x.trimp or 0))[:2]]
    return f" ({join_words(names)})" if names and all(0 < len(n) <= 32 for n in names) else ""


def _before(a: Analysis, day: date, key: str, days: int = BASE, skip: int = 1) -> list[float]:
    """Los valores de las noches anteriores."""
    return [v for k in range(skip, skip + days) if (w := a.wellness.get((day - timedelta(days=k)).isoformat()))
            and (v := getattr(w, key)) is not None]


def _loads(a: Analysis, end: date, days: int) -> list[float]:
    return [d.load for k in range(days) if (d := a.day(end - timedelta(days=k)))]


def night(a: Analysis, day: date, *, sleep: bool = True) -> list[str]:
    """Lo que pasó antes de esa noche (la que termina ese día). ``sleep``: nombrar también que dormiste menos."""
    recent = day == a.today.date
    eve_, night_ = ("ayer", "anoche") if recent else ("el día anterior", "esa noche")
    w, eve = a.wellness.get(day.isoformat()), day - timedelta(days=1)
    before, found = a.day(eve), []
    if before is None:
        return []
    sessions = [x for x in a.activities if x.date == eve.isoformat() and x.trimp]
    if before.load >= max(HARD * before.ctl, HARD_MIN) and sessions:
        found.append(f"{eve_} entrenaste más que de costumbre{_named(sessions)}")
    if w is None:
        return found
    if w.bed_h is not None:
        asleep = datetime.combine(day, datetime.min.time()) + timedelta(hours=w.bed_h)
        gaps = [(asleep - datetime.fromisoformat(x.start) - timedelta(seconds=x.duration_s or 0)).total_seconds() / 3600
                for x in a.activities if x.start and x.date in (eve.isoformat(), day.isoformat()) and (x.trimp or 0) >= LATE_LOAD * before.ctl]
        close = [g for g in gaps if 0 <= g < LATE_H]
        if close:
            found.append(f"{night_} terminaste de entrenar {_span(min(close))} antes de dormirte" if min(close) >= 0.5 else
                         f"{night_} entrenaste justo antes de dormirte")
        usual = _before(a, day, "bed_h")
        if len(usual) >= MIN_NIGHTS and (late := w.bed_h - median(usual)) >= BED_H:
            found.append(f"{night_} te dormiste {_span(late)} más tarde que de costumbre")
    usual = _before(a, day, "sleep_h")
    if sleep and w.sleep_h is not None and len(usual) >= MIN_NIGHTS and (less := median(usual) - w.sleep_h) >= SLEEP_H:
        found.append(f"{night_} dormiste {_span(less)} menos que de costumbre")
    stress = senales.night(a, eve).get("stress")
    if stress is not None and stress.out:
        found.append(f"{eve_} tuviste más estrés que de costumbre")
    return found


def week(a: Analysis, day: date, keys: Collection[str]) -> list[str]:
    """Lo que cambió en los últimos 7 días."""
    found = []
    now, usual = _loads(a, day, 7), _loads(a, day - timedelta(days=7), 28)
    if len(now) == 7 and len(usual) == 28 and mean(usual) > 5 and (ratio := mean(now) / mean(usual)) >= WEEK_MORE:
        found.append(f"esta semana entrenaste un {fmt((ratio - 1) * 100, 0)}% más que las 4 anteriores" if ratio < 2 else
                     "esta semana entrenaste más del doble que las 4 anteriores")
    sleep, slept = _before(a, day, "sleep_h", 7, 0), _before(a, day, "sleep_h", BASE, 7)
    if "sleep_h" not in keys and len(sleep) >= 4 and len(slept) >= MIN_NIGHTS and (less := mean(slept) - mean(sleep)) >= SLEEP_WEEK_H:
        found.append(f"esta semana duermes {_span(less)} menos por noche")
    bed, beds = _before(a, day, "bed_h", 7, 0), _before(a, day, "bed_h", BASE, 7)
    if len(bed) >= 4 and len(beds) >= MIN_NIGHTS and (late := mean(bed) - mean(beds)) >= BED_WEEK_H:
        found.append(f"esta semana te duermes {_span(late)} más tarde")
    stress = senales.week(a, day).get("stress")
    if "stress" not in keys and stress is not None and stress.out:
        found.append("esta semana tienes más estrés que de costumbre")
    if "hrv" in keys:
        low = [(s.value, d) for k in range(7) if (s := senales.night(a, d := day - timedelta(days=k)).get("hrv")) and s.out]
        if low:
            value, when = min(low)
            why = night(a, when) if when != day else []
            found.insert(0, f"una noche muy baja arrastra tu promedio de VFC: {fmt(value, 0)} ms, el {fmt_short(when, a.today.date)}"
                         + (f". {why[0][:1].upper()}{why[0][1:]}" if why else ""))
    return found


def outside(a: Analysis, rec: insights.Recovery) -> tuple[set[str], set[str]]:
    """(lo que se salió hacia el lado malo en la última noche, lo que lleva 7 días así)."""
    night_ = senales.night(a, rec.day)
    today = {key for key, s in night_.items() if s.out}
    if rec.rhr is not None and rec.rhr_usual and rec.rhr - rec.rhr_usual >= insights.RHR_HIGH:
        today.add("resting_hr")
    if rec.bad_night:
        today.add("sleep_h")
    lasting = {key for key, s in senales.week(a, rec.day).items() if s.out and (key in night_ or key == "sleep_h")}
    if rec.hrv_state in ("baja", "muy baja", "desequilibrada"):
        lasting.add("hrv")
    return today, lasting


def why(a: Analysis, rec: insights.Recovery | None) -> Why | None:
    """Las posibles causas de lo que está fuera de lo normal hoy; None si no hay nada que explicar."""
    if rec is None:
        return None
    today, lasting = outside(a, rec)
    return find(a, rec.day, today, lasting) if today or lasting else None


ANSWERED = ("alcohol", "café")  # las dudas que responde tu diario (si anotaste ese día, ya se sabe)


def _cycle(a: Analysis, day: date) -> ciclo.Cycle | None:
    """Tu ciclo, si sirve para explicar algo: con anticonceptivos hormonales las fases no son las mismas, y si lo ocultaste no se nombra fuera de su ventana."""
    if not ciclo.for_woman(a.athlete.gender) or a.cycle_more.private or a.cycle_more.hormonal:
        return None
    return ciclo.cycle(a.cycle_starts, day)


def _noted(a: Analysis, day: date, out: Collection[str]) -> list[str]:
    """Lo que anotaste: tu diario del día anterior y la fase de tu ciclo, si explica lo que se salió."""
    found = []
    marks = a.journal.get((day - timedelta(days=1)).isoformat(), ())
    words = {"alcohol": "tomaste alcohol", "cena": "cenaste tarde", "cafe": "tomaste café de tarde", "estres": "tuviste mucho estrés",
             "pantallas": "usaste pantallas en la cama", "viaje": "viajaste"}
    said = [words[m] for m in marks if m in words]
    if said and out & (BODY | {"sleep_h", "breath", "skin_temp"}):
        found.append(f"anotaste que {'ayer' if day == a.today.date else 'el día anterior'} " + (said[0] if len(said) == 1 else ", ".join(said[:-1]) + " y " + said[-1]))
    now = _cycle(a, day)
    if now is not None and now.phase == "lutea" and out & CYCLE[1]:
        found.append(f"estás en la segunda mitad de tu ciclo (día {now.day}), cuando es normal que suban el pulso y la temperatura")
    return found


def find(a: Analysis, day: date, today: Collection[str], lasting: Collection[str]) -> Why:
    """Las posibles causas de lo que se salió: ``today`` en la última noche, ``lasting`` en los últimos 7 días."""
    out = {*today, *lasting}
    seen: list[str] = []
    if out & (BODY | {"sleep_h"}):
        if {*today} & (BODY | {"sleep_h"}):
            seen += night(a, day, sleep="sleep_h" not in today)
        if {*lasting} & (BODY | {"sleep_h"}):
            seen += week(a, day, lasting)
    options = [*UNSEEN, *([CYCLE] if (a.athlete.gender or "").upper() == "FEMALE" else [])]
    seen += _noted(a, day, out)
    eve = (day - timedelta(days=1)).isoformat()
    if eve in a.journal:  # lo que anotaste ese día ya no es una duda
        options = [o for o in options if not any(word in o[0] for word in ANSWERED)]
    now = _cycle(a, day)
    if now is not None:
        options = [o for o in options if o is not CYCLE]
    # primero lo que explica más de lo que se salió; con muchas opciones la lista deja de servir
    unseen = [text for text, where in sorted(options, key=lambda o: -len(out & o[1])) if out & where][:MOST]
    w = a.wellness.get(day.isoformat())
    checked = bool(out & (BODY | {"sleep_h"})) and w is not None and w.bed_h is not None and len(_before(a, day, "bed_h")) >= MIN_NIGHTS
    return Why(tuple(dict.fromkeys(seen))[:MOST], tuple(unseen), checked, bool(out & AIR) and bool(out & {"hrv", "resting_hr"}),
               "sleep_h" in out)
