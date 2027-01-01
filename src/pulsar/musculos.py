# Escrito por Matías Hernán
"""Qué músculos te conviene entrenar hoy. La rutina la eliges tú: entrenas en varios gimnasios y solo tú sabes en cuál
vas a estar, así que Pulsar habla de grupos musculares y nunca de rutinas.

De cada músculo se miran dos cosas, con las series duras que anotas en Hevy (1 al principal, ½ a los secundarios):

* cuánto le falta: sus series de la semana, de lunes a domingo, contra la meta de 10, y también su promedio de 4 semanas, para que
  pese más el que siempre queda corto que el que solo tiene su día pendiente. Crecer más con más series, cada vez
  menos, es lo que muestran 35 estudios (Pelland y cols., 2026; la marca de 10, Schoenfeld y cols., 2017). En
  pantorrillas y tríceps la meta común es 12 (ver gym.TARGETS); con tu plan o tu avance cambia (avance.goals);
* si ya descansó: 2 días desde la última vez, o 3 si esa vez terminó casi todo al fallo. En personas entrenadas, a las
  24 h todavía se levantaba más lento y a las 48 h ya no se notaba (Refalo y cols., 2023); en 10
  hombres muy entrenados, llegar al fallo en todas las series atrasó la recuperación de 24 a 48 h, y el salto recién
  volvió a lo de antes a las 72 h (Morán-Navarro y cols., 2017). Son estudios chicos: es una regla práctica, no una prohibición.

En cuántos días se reparten las series importa poco para crecer (Schoenfeld y cols., 2019), pero pasadas unas 11 en
una misma sesión las siguientes suman muy poco (Remmert y cols., 2026): por eso no conviene dejarlas todas para un día.

Además, la dosis que le sirve a cada uno es distinta: partir de lo que esa persona ya hacía sirvió más que darles a todos las
mismas 22 series (Scarpelli y cols., 2022). Por eso ``doses`` mira cómo va tu fuerza en cada músculo con las series que haces. Sumar
sobre la meta no es seguro que ayude (Barsuhn y cols., 2025): eso lo prueba avance.py, 2 series y una sola vez.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from . import avance, gym, insights, molestia
from .analysis import Analysis
from .formats import join_words

# Trapecios, antebrazos, abductores y aductores quedan fuera: casi siempre trabajan de paso con otros. Siguen en el mapa del cuerpo.
MAIN = ("pecho", "espalda", "hombros", "biceps", "triceps", "cuadriceps", "isquios", "gluteos", "pantorrillas", "abdomen")
DIRECT, PARTIAL, SESSION_MAX = gym.DIRECT, gym.PARTIAL, gym.SESSION_MAX
REST_DAYS, REST_FAILURE = 2, 3  # días hasta volver a entrenarlo; el segundo, si terminó casi todo al fallo
MIN_FAILURE = 3  # series al fallo desde las que ese músculo descansa un día más
PAUSE_DAYS = 14  # sin gimnasio desde hace tanto, ningún músculo viene cansado ni hay semana que completar
TOP = 3  # los que se nombran primero
EASY = "Hoy tu cuerpo pide ir suave: si entrenas, haz menos series, o déjalo para mañana."  # si amaneciste mal o cargado


@dataclass(frozen=True)
class Muscle:
    key: str
    week: float  # series duras de la semana de ese día, desde el lunes
    usual: float  # series duras por semana, promedio de las últimas 4 completas
    last: date | None  # la última vez que lo entrenaste (None: no en los datos)
    ready: date | None  # desde qué día ya descansó
    state: str  # conviene | al-dia | espera
    goal: float = 0.0  # la meta de la semana (avance.goals); sin eso, gym.target

    @property
    def label(self) -> str:
        return gym.GROUP_LABELS[self.key]

    @property
    def missing(self) -> int:
        """Series que le faltan para la meta de la semana."""
        return max(round(self.target - self.week), 0)

    @property
    def target(self) -> int:
        return round(self.goal or gym.target(self.key))

    @property
    def need(self) -> float:
        """Cuánto conviene priorizarlo, de 0 a 2: lo que le falta esta semana más lo que le falta siempre."""
        return sum(max(self.target - sets, 0.0) / self.target for sets in (self.week, self.usual))


@dataclass(frozen=True)
class Advice:
    day: date  # para qué día es el consejo
    tomorrow: bool  # hoy ya entrenaste: el consejo es para mañana
    last: date  # tu último entrenamiento
    pause: int  # días sin gimnasio, si son muchos (0 si no)
    muscles: tuple[Muscle, ...]  # de más a menos prioridad

    @property
    def span(self) -> str:
        """Qué semana se cuenta: si el consejo es para mañana y mañana es lunes, es la que recién parte."""
        return "en la semana que parte mañana" if self.tomorrow and self.day.weekday() == 0 else "esta semana"

    def _in(self, state: str) -> tuple[Muscle, ...]:
        return tuple(m for m in self.muscles if m.state == state)

    @property
    def now(self) -> tuple[Muscle, ...]:
        return self._in("conviene")

    @property
    def done(self) -> tuple[Muscle, ...]:
        return self._in("al-dia")

    @property
    def waiting(self) -> tuple[Muscle, ...]:
        return tuple(sorted(self._in("espera"), key=lambda m: (m.ready or self.day, MAIN.index(m.key))))


def names(labels: Iterable[str]) -> str:
    """«Espalda, glúteos e isquiotibiales»."""
    items = [x if i == 0 else x.lower() for i, x in enumerate(labels)]
    return join_words(items) if items else ""


def _session(w: gym.GymWorkout, key: str) -> tuple[int, float, int]:
    """(series directas, series contando las ½, directas al fallo) de un músculo en una sesión."""
    direct = [s for s in w.sets if s.hard and gym.group_of(s.muscle) == key]
    partial = sum(0.5 for s in w.sets if s.hard and gym.group_of(s.muscle) != key
                  and key in {gym.group_of(m) for m in s.secondary if m != "cardio"})
    return len(direct), len(direct) + partial, sum(1 for s in direct if s.to_failure)


def _last(workouts: Sequence[gym.GymWorkout], key: str) -> tuple[date | None, date | None]:
    """(la última vez que entrenaste ese músculo, desde qué día ya descansó)."""
    for w in sorted(workouts, key=lambda w: w.start, reverse=True):
        direct, total, failed = _session(w, key)
        if direct >= DIRECT or total >= PARTIAL:
            day = date.fromisoformat(w.date)
            hard = failed >= MIN_FAILURE and failed * 2 >= total
            return day, day + timedelta(days=REST_FAILURE if hard else REST_DAYS)
    return None, None


def advice(a: Analysis) -> Advice | None:
    """None si no hay gimnasio anotado con series duras."""
    workouts = [w for w in a.gym if w.hard_sets]
    if not workouts:
        return None
    today = a.today.date
    last = max(date.fromisoformat(w.date) for w in workouts)
    tomorrow = last >= today
    day = today + timedelta(days=1) if tomorrow else today
    week, usual = gym.group_sets(workouts, insights.monday(day), day), {t.key: t.usual for t in avance.trends(a)}
    no, goals = avance.skipped(a) | molestia.groups(a), avance.goals(a)  # los que dijiste que no te interesan, o que estás cuidando, no se te recomiendan
    found = []
    for key in (k for k in MAIN if k not in no):
        sets, (trained, ready) = week.get(key, 0.0), _last(workouts, key)
        if ready is not None and ready > day:
            state = "espera"
        else:
            state = "conviene" if round(sets) < round(goals.get(key) or gym.target(key)) else "al-dia"
        found.append(Muscle(key, sets, usual.get(key, 0.0), trained, ready, state, goals.get(key, 0.0)))
    found.sort(key=lambda m: (-m.need, m.last or date.min))
    pause = (today - last).days
    return Advice(day, tomorrow, last, pause if pause >= PAUSE_DAYS else 0, tuple(found))


@dataclass(frozen=True)
class Dose:
    """Las series que haces de un músculo y cómo va tu fuerza con ellas."""

    key: str
    usual: float  # series duras por semana, promedio de 4 semanas
    change: float | None  # % de tu 1RM estimado en 6 semanas, con todos sus ejercicios (None: faltan sesiones)
    goal: float = 0.0  # la meta de la semana (avance.goals)
    state: str = avance.UNKNOWN  # sube | igual | baja | sin-datos (avance.Trend)
    planned: float | None = None  # con las rutinas de Pulsar, las series que ya lleva tu plan en la semana
    cared: bool = False  # lo estás cuidando (molestia.py)

    @property
    def target(self) -> int:
        return round(self.goal or gym.target(self.key))

    @property
    def next(self) -> tuple[str, str]:
        """(qué hacer en dos palabras, por qué). Si las rutinas las arma Pulsar, nunca pide sumar a mano: las series ya van en ellas."""
        goal, low = self.target, self.usual < self.target - 0.5
        if self.cared:
            return "Sigue igual", "Lo estás cuidando: no le sumo series."
        how = {avance.MORE: "Mejora", avance.LESS: "Viene bajando", avance.FLAT: "Se mantiene"}.get(self.state, "")
        if self.planned is not None and low:
            n = round(self.planned)
            short = n < goal
            said = f"En tus rutinas van {n}{': es lo que cabe en tu tiempo' if short else ''}."
            return "Sigue tu plan", f"{how}. {said}" if how else said
        if self.state == avance.MORE:
            return "Sigue igual", ("Mejora incluso con menos de la meta." if low else "Mejora con las que haces.")
        if low:
            return f"Llega a {goal}", {avance.LESS: "Viene bajando y está bajo la meta.", avance.FLAT: "Se mantiene y está bajo la meta."}.get(self.state, "Está bajo la meta.")
        if self.state == avance.UNKNOWN:
            return "Sigue igual", "Faltan sesiones para ver tu fuerza."
        if self.state == avance.LESS:
            return "No sumes más", "Viene bajando: suele ser cansancio. Descansa mejor o quita algunas 1 o 2 semanas."
        return "No sumes más", "Se mantiene, y es normal si llevas años. Ya hace las de su meta: antes que más series, prueba otro ejercicio o rango."


def doses(a: Analysis) -> list[Dose]:
    """Cada músculo con sus series y tu fuerza, del que más series hace al que menos: lo mismo que mira tu meta (avance.trends). Sin los que no te interesan."""
    from . import programa  # programa usa este módulo: arriba se importarían en círculo
    goals, no, cared = avance.goals(a), avance.skipped(a), molestia.groups(a)
    plan = programa.programs(a)
    given = programa.given(plan) if plan else None
    found = [Dose(t.key, t.usual, t.change, goals.get(t.key, 0.0), t.state, given.get(t.key, 0.0) if given is not None else None, t.key in cared)
             for t in avance.trends(a) if t.key in MAIN and t.key not in no and (t.usual or t.change is not None)]
    return sorted(found, key=lambda d: -d.usual)


@dataclass(frozen=True)
class Fit:
    """Cómo calza una rutina que tú elegiste con lo que necesitan tus músculos."""

    good: tuple[str, ...]  # los que conviene entrenar
    waiting: tuple[str, ...]  # los que todavía se recuperan
    heavy: tuple[tuple[str, float], ...]  # (músculo de Hevy, series) de los que pasan de unas 11 en esa sesión


def heavy(sets: Mapping[str, float]) -> tuple[tuple[str, float], ...]:
    """Los músculos que pasan de unas 11 series en una sesión. Por músculo y no por grupo: 15 series de espalda pueden ser
    8 de dorsales y 7 de espalda alta, y eso no es demasiado para ninguno."""
    return tuple(sorted(((m, v) for m, v in sets.items() if v > SESSION_MAX + 0.5), key=lambda mv: -mv[1]))


def fit(found: Advice | None, sets: Iterable[tuple[str, float]], session: Mapping[str, float] | None = None) -> Fit:
    """``sets``: (grupo, series duras) de la rutina; ``session``: lo mismo por músculo de Hevy."""
    trained = [(key, value) for key, value in sets if key in MAIN and value >= DIRECT]
    state = {m.key: m.state for m in found.muscles} if found and not found.pause else {}
    return Fit(tuple(k for k, _ in trained if state.get(k) == "conviene"),
               tuple(k for k, _ in trained if state.get(k) == "espera"),
               heavy(session or {}))
