# Escrito por Matías Hernán
"""Tu plan frente a los estudios: los ocho puntos con que se arma un buen entrenamiento de fuerza.

Son los mismos temas en que se apoya Hevy Trainer: cuántas series por músculo, cada cuánto entrenarlo, la sobrecarga
progresiva, la constancia, qué ejercicios elegir, en qué orden, cuántas repeticiones y cuánto descansar. Pulsar mira tus últimas
4 semanas en Hevy y dice cuáles ya cumples y cuáles conviene ajustar. Nunca propone una rutina: habla de músculos y de tipos de
ejercicio, y la rutina la eliges tú.

Lo que dice cada estudio (leídos para esto):

* Series: desde 10 por músculo y semana (Bernárdez-Vázquez y cols., 2022) y hasta unas 20 si ya entrenas hace más de un año
  (Baz-Valle y cols., 2022). Contando ½ las indirectas, de 5 a 10 son las que más rinden; de 11 a 18 siguen sumando y desde 19
  cada vez menos (Pelland y cols., 2026).
* Frecuencia: dos veces por semana hizo crecer más que una (Schoenfeld, Ogborn y Krieger, 2016). Con las mismas series la diferencia para
  crecer es mínima, pero para ganar fuerza dos días rindieron más que uno (Pelland y cols., 2026).
* Constancia: mantener los ejercicios dio la misma fuerza que variarlos, y algo más en una de las pruebas (Costa y cols., 2022).
* Elección: cambiar el ejercicio cambia qué parte del músculo crece (Zabaleta-Korta y cols., 2020; Fonseca y cols., 2014). Ver TYPES.
* Orden: lo que va primero se hace mejor y gana más fuerza, sea un músculo grande o chico (Simão y cols., 2010 y 2012).
  Para crecer el orden casi no importa (Bernárdez-Vázquez y cols., 2022).
* Repeticiones: cerca del fallo, pocas o muchas hacen crecer parecido; para la fuerza máxima sirve más el peso alto, de 8 o menos
  (Lopez y cols., 2021; Swinton y cols., 2024). El fallo, mejor en ejercicios de una articulación (Helms y cols., 2015).
* Descanso: 3 minutos dieron más músculo y fuerza que 1 (Schoenfeld y cols., 2016); de 3 a 5 permiten más repeticiones con pesos
  altos (de Salles y cols., 2009; Rahimi, 2005). Ver progresion.rest.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean, median

from . import gym, musculos, progresion
from .analysis import Analysis
from .formats import fmt, join_words

DAYS = 28
MIN_SESSIONS = 6  # entrenamientos en 4 semanas para poder decir algo
ONCE = 1.25  # menos que esto es «una vez por semana»: 4 días o menos en 4 semanas
KEEP = 0.7  # parte de los ejercicios que se repite de una vez a otra para poder medir si progresas
WEEKS, STEADY = 8, 6  # semanas que se miran y en cuántas hay que haber entrenado 2 veces o más
FAILURE = 0.4  # sobre esto, casi la mitad de tus series termina al fallo
REPS = (6, 30)
SET_MINUTES, REST_MIN = 0.7, 2.0  # lo que dura una serie y el descanso (en minutos) que se busca entre ellas
ORDER_GAP = 0.8  # un músculo se nombra en el orden si hace menos del 80% de su meta

# Los tipos de ejercicio que se complementan en un mismo músculo, porque cada uno trabaja más una parte distinta.
# (músculo, qué falta, cómo se reconoce por el nombre, por qué)
TYPES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("pecho", "un press inclinado, a unos 30°", re.compile(r"\binclin"),
     "El press inclinado hizo crecer más la parte alta del pecho que el plano, en principiantes (Chaves y cols., 2020). A 30° es donde más trabaja "
     "esa zona; pasados los 45° lo hace más el hombro (Rodríguez-Ridao y cols., 2020)."),
    ("pecho", "un press plano o aperturas", re.compile(r"^(?!.*\binclin)"),
     "El press plano reparte el trabajo por todo el pecho (Rodríguez-Ridao y cols., 2020)."),
    ("espalda", "un remo", re.compile(r"\b(?:row|remo|t bar)"),
     "El remo trabaja el centro de la espalda más que el jalón, y los dorsales igual o más (Lehman y cols., 2004)."),
    ("espalda", "un jalón o dominadas", re.compile(r"\b(?:pulldown|jalon|pull ?up|dominada|chin ?up|pullover)"),
     "Con jalones y remos juntos se cubre toda la espalda. El tipo de agarre cambia poco (Lehman y cols., 2004)."),
    ("isquios", "un curl de piernas", re.compile(r"\b(?:curl|femoral|nordic)"),
     "El curl activa más la parte baja de los isquiotibiales que el peso muerto (Schoenfeld y cols., 2015)."),
    ("isquios", "un ejercicio de cadera, como el peso muerto rumano",
     re.compile(r"\b(?:deadlift|peso muerto|romanian|rumano|stiff|rigidas|good morning|buenos dias)"),
     "Doblar la rodilla y extender la cadera trabajan zonas distintas de los isquiotibiales (Schoenfeld y cols., 2015)."),
    ("cuadriceps", "extensiones de pierna", re.compile(r"\bexten"),
     "Haciendo solo sentadillas, una de las cuatro partes del cuádriceps, el recto femoral, no creció (Fonseca y cols., 2014). Los "
     "músculos que cruzan dos articulaciones, como ese, necesitan ejercicios de una sola (Bernárdez-Vázquez y cols., 2022)."),
    ("cuadriceps", "una sentadilla o una prensa",
     re.compile(r"\b(?:squat|sentadilla|press|prensa|hack|lunge|zancada|estocada|split|bulgar|step up|subida)"),
     "Los ejercicios de varias articulaciones mueven muchos músculos a la vez; los de una sola los complementan "
     "(Bernárdez-Vázquez y cols., 2022)."),
    ("triceps", "una extensión de tríceps, en polea o con mancuerna",
     re.compile(r"^(?!.*\b(?:dip|fondo|close grip|agarre cerrado|bench|banca))"),
     "Los presses cargan más una parte del tríceps y las extensiones otra: conviene combinarlos (Baz-Valle y cols., 2022)."),
)
TYPE_MIN = 3.0  # series por semana de un músculo para revisar qué tipos de ejercicio hace


@dataclass(frozen=True)
class Point:
    """Uno de los ocho puntos."""

    key: str
    title: str
    good: bool | None  # None: faltan datos para saberlo
    said: str  # cómo vas
    do: str  # qué cambiar ("" si no hace falta)
    why: str  # el estudio, en una frase


def _recent(a: Analysis, days: int = DAYS) -> list[gym.GymWorkout]:
    since = (a.today.date - timedelta(days=days - 1)).isoformat()
    return [w for w in sorted(a.gym, key=lambda w: w.start) if since <= w.date <= a.today.date.isoformat() and w.working_sets]


def frequency(workouts: Sequence[gym.GymWorkout], key: str, weeks: float = DAYS / 7) -> float:
    """Cuántas veces por semana entrenas un músculo: días con 2 series directas, o 3 contando las indirectas."""
    days = set()
    for w in workouts:
        direct, total, _ = musculos._session(w, key)
        if direct >= musculos.DIRECT or total >= musculos.PARTIAL:
            days.add(w.date)
    return len(days) / weeks


def missing_types(workouts: Sequence[gym.GymWorkout], usual: dict[str, float]) -> list[tuple[str, str, str]]:
    """(músculo, tipo de ejercicio que no has hecho en 4 semanas, por qué)."""
    names: dict[str, set[str]] = {}
    for w in workouts:
        for s in w.sets:
            if s.working:
                names.setdefault(gym.group_of(s.muscle), set()).add(gym.plain(s.exercise))
    return [(key, what, why) for key, what, rule, why in TYPES
            if usual.get(key, 0.0) >= TYPE_MIN and names.get(key) and not any(rule.search(n) for n in names[key])]


def order_hint(groups: Sequence[str], usual: dict[str, float]) -> tuple[str, str] | None:
    """(el músculo que conviene adelantar, el que va antes y ya llega a su meta), mirando el orden de una sesión.

    ``groups``: el músculo de cada ejercicio, en orden. El que va antes tiene que llevar 2 ejercicios o más: unas lumbares en
    el día de pierna no son un día de espalda.

    El abdomen queda fuera: cansarlo primero quita apoyo en los ejercicios grandes."""
    order = [g for g in dict.fromkeys(groups) if g in musculos.MAIN]
    done: str | None = None
    found: list[tuple[float, str, str]] = []
    for key in order:
        share = usual.get(key, 0.0) / gym.target(key)
        if share >= 1:
            done = done or (key if list(groups).count(key) >= 2 else None)
        elif done and share < ORDER_GAP and key != "abdomen":
            found.append((share, key, done))
    return min(found)[1:] if found else None


def _names(keys: Sequence[str]) -> str:
    return musculos.names(gym.GROUP_LABELS[k] for k in keys)


def _sets(a: Analysis, usual: dict[str, float]) -> Point:
    short = sorted((k for k in musculos.MAIN if usual.get(k, 0.0) < gym.target(k) - 0.5), key=lambda k: usual.get(k, 0.0) / gym.target(k))
    packed = musculos.heavy(gym.usual_session_sets(a.gym, a.today.date - timedelta(days=DAYS - 1), a.today.date))
    high = [k for k in musculos.MAIN if usual.get(k, 0.0) > progresion.VOLUME_HIGH]
    why = ("Desde 10 series por semana se crece más (Bernárdez-Vázquez y cols., 2022); en gente entrenada, de 12 a 20 es lo más "
           "recomendado (Baz-Valle y cols., 2022). Pasadas unas 18 cada serie suma menos (Pelland y cols., 2026).")
    if short:
        listed = [f"{gym.GROUP_LABELS[k].lower() if i else gym.GROUP_LABELS[k]} ({fmt(usual.get(k, 0.0), 0)} de {gym.target(k)})"
                  for i, k in enumerate(short)]
        if len(listed) > 4:
            listed = [*listed[:3], f"{len(listed) - 3} músculos más"]
        return Point("series", "Series por músculo", False, f"Les faltan series por semana: {join_words(listed)}.",
                     "Súmales 1 o 2 series por sesión en su ejercicio principal. «Tu próxima sesión» ya te lo propone.", why)
    if packed:
        listed = join_words([f"{gym.muscle_label(m)} ({fmt(v, 0)})" for m, v in packed])
        return Point("series", "Series por músculo", False, f"Muchas en un solo día: {listed}.",
                     "Deja algunas para otro día: pasadas unas 11 por sesión, las siguientes suman muy poco.", why)
    extra = f" {_names(high)} pasa{'n' if len(high) > 1 else ''} de 20: si te cuesta recuperarte, quita alguna." if high else ""
    return Point("series", "Series por músculo", True, f"Todos tus músculos llegan a su meta semanal.{extra}", "", why)


def _often(workouts: Sequence[gym.GymWorkout]) -> Point:
    times = {k: frequency(workouts, k) for k in musculos.MAIN}
    low = [k for k in musculos.MAIN if times[k] < ONCE]
    why = ("Dos días por semana hicieron crecer más que uno (Schoenfeld, Ogborn y Krieger, 2016). Si el total de series es el mismo, para crecer "
           "casi da igual, pero para ganar fuerza dos días rindieron más que uno (Pelland y cols., 2026).")
    if not low:
        return Point("frecuencia", "Veces por semana", True, "Entrenas cada músculo cerca de 2 veces por semana o más.", "", why)
    return Point("frecuencia", "Veces por semana", False,
                 "Entrenas casi todos tus músculos una vez por semana o menos." if len(low) > 6 else
                 f"Una vez por semana o menos: {_names(low).lower()}.",
                 "Reparte sus series en 2 días. Basta con sumar 2 o 3 series de cada uno en otra sesión.", why)


def _progress(a: Analysis) -> Point:
    found = progresion.strength(a.gym, a.today.date, a.same_gear)
    title = "Sobrecarga progresiva"
    why = ("Sumando peso o repeticiones de a poco, personas entrenadas siguieron creciendo sin necesidad de ciclos especiales "
           "(Bernárdez-Vázquez y cols., 2022). Si te estancas, sube las series de a 20% (Krieger, Weightology).")
    if found is None:
        return Point("progresion", title, None, "Faltan ejercicios repetidos para saberlo.", "", why)
    said = f"{found.up} de {len(found.lifts)} ejercicios suben y tu fuerza cambió {fmt(found.change, 1, signed=True)}% en 4 semanas."
    if found.change >= progresion.STRENGTH_STEP:
        return Point("progresion", title, True, said, "", why)
    return Point("progresion", title, False, said, "Busca una repetición más por serie que la última vez; al llegar al tope, sube el peso.", why)


def _steady(a: Analysis) -> Point:
    today = a.today.date
    weeks = [0] * WEEKS
    for w in _recent(a, WEEKS * 7):
        weeks[(today - date.fromisoformat(w.date)).days // 7] += 1
    steady = sum(1 for n in weeks if n >= 2)
    recent = {progresion.routine_key(w.title) for w in _recent(a)}
    h = progresion.history(a.gym)
    kept = [len(set(h.order[r][-1]) & set(h.order[r][-2])) / len(set(h.order[r][-1])) for r in recent
            if len(h.order[r]) >= 2 and h.order[r][-1]]
    share = mean(kept) if kept else None
    why = ("Mantener los ejercicios dio la misma fuerza que ir variándolos, y algo más en una de las pruebas (Costa y cols., 2022). "
           "Además, solo así se puede ver si progresas.")
    said = f"En {steady} de tus últimas {WEEKS} semanas entrenaste 2 veces o más"
    said += f" y repites el {fmt(share * 100, 0)}% de los ejercicios de una vez a otra." if share is not None else "."
    if steady >= STEADY and (share is None or share >= KEEP):
        return Point("constancia", "Constancia", True, said, "", why)
    return Point("constancia", "Constancia", False, said,
                 "Intenta no saltarte semanas: con 2 días cortos ya mantienes lo ganado." if steady < STEADY else
                 "Mantén los ejercicios principales unas 8 semanas antes de cambiarlos.", why)


def _choice(workouts: Sequence[gym.GymWorkout], usual: dict[str, float]) -> Point:
    found = missing_types(workouts, usual)
    title = "Elección de ejercicios"
    if not found:
        return Point("ejercicios", title, True, "Combinas bien los tipos de ejercicio de cada músculo.", "",
                     "Cada ejercicio hace crecer más una parte del músculo (Zabaleta-Korta y cols., 2020). Se revisan pecho, espalda, "
                     "cuádriceps, isquiotibiales y tríceps, los que tienen estudios que lo muestren.")
    listed = join_words([f"{gym.GROUP_LABELS[k].lower() if i else gym.GROUP_LABELS[k]}: {what}" for i, (k, what, _) in enumerate(found[:2])])
    return Point("ejercicios", title, False, f"En 4 semanas no has hecho: {listed}.",
                 "Agrega ese tipo de ejercicio en la sesión en que ya entrenas ese músculo, en vez de otro parecido.",
                 " ".join(why for _, _, why in found[:2]))


def _order(a: Analysis, workouts: Sequence[gym.GymWorkout], usual: dict[str, float]) -> Point:
    last = {progresion.routine_key(w.title): w for w in workouts}
    hints = [(w.title, hint) for w in last.values()
             if (hint := order_hint([gym.group_of(m) for m in {s.exercise: s.muscle for s in w.sets if s.working}.values()], usual))]
    why = ("Lo que va primero se hace con más repeticiones y gana más fuerza, sea un músculo grande o chico (Simão y cols., 2012). Para "
           "crecer el orden casi no importa (Bernárdez-Vázquez y cols., 2022).")
    if not hints:
        return Point("orden", "Orden", True, "Los músculos que más series necesitan no quedan para el final.", "", why)
    title, (late, first) = hints[0]
    return Point("orden", "Orden", False,
                 f"En «{' '.join(title.split())}» haces {gym.GROUP_LABELS[late].lower()} después de {gym.GROUP_LABELS[first].lower()}, que ya llega a su meta.",
                 f"Si quieres darle prioridad a {gym.GROUP_LABELS[late].lower()}, parte por ahí.", why)


def _reps(a: Analysis, workouts: Sequence[gym.GymWorkout]) -> Point | None:
    reps = [s.reps for w in workouts for s in w.sets if s.hard and s.reps]
    if not reps:
        return None
    share = sum(1 for r in reps if REPS[0] <= r <= REPS[1]) / len(reps)
    heavy = sum(1 for r in reps if r <= 8) / len(reps)
    _, failure = gym.effort_stats(a.gym, a.today.date - timedelta(days=DAYS - 1), a.today.date)
    why = ("Llegando cerca del fallo, pocas o muchas repeticiones hacen crecer parecido; para la fuerza máxima sirve más el peso alto, "
           "con 8 o menos (Lopez y cols., 2021). El fallo conviene dejarlo para ejercicios de una articulación (Helms y cols., 2015).")
    said = f"El {fmt(share * 100, 0)}% de tus series va de {REPS[0]} a {REPS[1]} repeticiones, y el {fmt(heavy * 100, 0)}% son de 8 o menos."
    if failure is not None and failure > FAILURE:
        return Point("repeticiones", "Repeticiones y esfuerzo", False,
                     f"{said} Terminas al fallo el {fmt(failure * 100, 0)}%.",
                     "Deja el fallo para la última serie, sobre todo en máquinas y poleas. En las demás, guárdate 1 o 2 repeticiones: "
                     "crece igual y te cansa menos.", why)
    if share < 0.75:
        return Point("repeticiones", "Repeticiones y esfuerzo", False, said,
                     f"Para ganar músculo, lleva la mayoría de tus series a entre {REPS[0]} y {REPS[1]} repeticiones.", why)
    return Point("repeticiones", "Repeticiones y esfuerzo", True, said, "", why)


def _rest(workouts: Sequence[gym.GymWorkout]) -> Point | None:
    pace = [w.minutes / n for w in workouts if w.end is not None and (n := sum(1 for s in w.sets if s.working and s.reps)) >= 8
            and not any(s.muscle == "cardio" for s in w.sets)]
    if len(pace) < 3:
        return None
    usual = median(pace)
    why = ("Descansar 3 minutos dio más músculo y más fuerza que descansar 1 (Schoenfeld y cols., 2016). Con pesos altos, de 3 a 5 minutos "
           "permiten más repeticiones en cada serie (de Salles y cols., 2009).")
    said = f"Cada serie te toma unos {fmt(usual, 1)} minutos, contando el descanso."
    if usual - SET_MINUTES >= REST_MIN:
        return Point("descanso", "Descanso entre series", True, f"{said} Te alcanza para descansar bien.", "", why)
    return Point("descanso", "Descanso entre series", False, said,
                 "Descansa 3 minutos en los ejercicios grandes y 2 en los demás: cada ejercicio de «Tu próxima sesión» dice cuánto.", why)


def review(a: Analysis) -> list[Point]:
    """Los ocho puntos, en el orden en que importan. Vacío si no hay gimnasio anotado suficiente."""
    workouts = _recent(a)
    if len(workouts) < MIN_SESSIONS:
        return []
    usual = gym.weekly_group_sets(a.gym, a.today.date)
    found = [_sets(a, usual), _often(workouts), _progress(a), _steady(a), _choice(workouts, usual), _order(a, workouts, usual),
             _reps(a, workouts), _rest(workouts)]
    return [p for p in found if p is not None]
