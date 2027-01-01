# Escrito por Matías Hernán
"""El gimnasio en Pulsar: lo que registras en Hevy, convertido en carga y en números simples.

Carga de cada sesión de fuerza (método del esfuerzo de la sesión, Foster 2001):
    esfuerzo = RPE promedio de tus series efectivas (sin calentamiento ni cardio). El RPE de Hevy es el
               esfuerzo de cada serie: 10 = al fallo, 9 = te quedaba 1 repetición, 8 = 2... Una serie sin
               RPE cuenta como 10 si la marcaste «al fallo» o «drop set» y, si no, como tu RPE habitual
               (8 si casi nunca lo anotas). El promedio de las series se parece al esfuerzo que uno le da
               a la sesión completa (Egan y cols., 2006).
    x        = (esfuerzo + 3) / 13: la fracción de la FC de reserva que corresponde a ese esfuerzo según la
               tabla de intensidades del ACSM (moderado ≈ 3 → 46%, muy duro ≈ 7 → 77%, máximo 10 → 100%).
    carga    = cada serie efectiva suma lo que dura (40 s si no tiene tiempo) × x·a·e^(b·x), con x según su
               esfuerzo, y el resto de la sesión (descansos, calentamiento) cuenta según tu pulso: el de esa sesión
               si la grabó el reloj o, si no, el típico de tus sesiones de fuerza. El RPE mide qué tan cerca del
               fallo quedó cada serie, no la hora entera.

Así la carga del gimnasio queda en la misma escala que la del resto y entra a tu Fitness, tu Fatiga y tu
Frescura. Si el pulso de la sesión da una carga mayor (un circuito, por ejemplo), se usa esa.

Series duras, la medida que la evidencia asocia con el crecimiento muscular: series efectivas con RPE 7 o
más (hasta 3 repeticiones en reserva) o sin RPE anotado. Por grupo muscular, una serie suma 1 al músculo
principal del ejercicio y ½ a cada músculo secundario, si Hevy los indica (Pelland y cols., 2024).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from statistics import median
from typing import Any
from urllib.parse import urlsplit

from . import catalogo, load
from .formats import fmt
from .memoria import once

GYM_TYPES = frozenset({"strength_training"})  # sesiones del reloj que son gimnasio
DEFAULT_RPE = 8.0  # sin RPE anotado: 2 repeticiones en reserva, lo típico de una serie de hipertrofia
FAILURE_RPE = 10.0
HARD_RPE = 7.0  # hasta 3 repeticiones en reserva: cuenta como serie dura
MIN_RPE_SETS = 10  # series con RPE necesarias para usar tu RPE habitual en vez de 8
MIN_TYPICAL = 5  # sesiones de Hevy necesarias para estimar tu esfuerzo típico
MAX_MINUTES = 180.0  # más que esto es un cronómetro que quedó corriendo
MIN_MINUTES = 5.0
MINUTES_PER_SET = 3.0  # serie y descanso, para estimar una sesión sin hora de término
OVERLAP = 0.5  # parte de la sesión más corta que deben compartir Hevy y el reloj para ser la misma
E1RM_MAX_REPS = 12  # con más repeticiones la fórmula de Epley ya no es confiable
TARGET_SETS = 10  # series duras semanales por músculo desde las que se gana más (Schoenfeld y cols., 2017)
# Los dos músculos en que los estudios muestran que conviene algo más: en pantorrillas, 12 series hicieron crecer más que
# 6 (Kassiano y cols., 2024); en tríceps, más de 20 contando enteros los presses fueron mejores que 12 a 20 (Baz-Valle y
# cols., 2022). Aquí cada press suma ½, así que 12 es la versión prudente. En los demás no hay base para otra cifra.
TARGETS = {"pantorrillas": 12, "triceps": 12}
DIRECT, PARTIAL = 2, 3.0  # desde cuántas series una sesión cuenta como entrenar un músculo: directas o sumando las ½
SESSION_MAX = 11.0  # series de un músculo en una sesión desde las que las siguientes suman muy poco (Remmert y cols., 2026)

# Grupos musculares de Hevy -> cómo se muestran.
GROUPS: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("pecho", "Pecho", frozenset({"chest"})),
    ("espalda", "Espalda", frozenset({"lats", "upper_back", "lower_back"})),
    ("trapecios", "Trapecios", frozenset({"traps"})),
    ("hombros", "Hombros", frozenset({"shoulders"})),
    ("biceps", "Bíceps", frozenset({"biceps"})),
    ("triceps", "Tríceps", frozenset({"triceps"})),
    ("antebrazos", "Antebrazos", frozenset({"forearms"})),
    ("cuadriceps", "Cuádriceps", frozenset({"quadriceps"})),
    ("isquios", "Isquiotibiales", frozenset({"hamstrings"})),
    ("gluteos", "Glúteos", frozenset({"glutes"})),
    ("abductores", "Abductores", frozenset({"abductors"})),
    ("aductores", "Aductores", frozenset({"adductors"})),
    ("pantorrillas", "Pantorrillas", frozenset({"calves"})),
    ("abdomen", "Abdomen", frozenset({"abdominals"})),
    ("otros", "Otros", frozenset({"neck", "full_body", "other"})),
)
GROUP_OF = {muscle: key for key, _, muscles in GROUPS for muscle in muscles}
PLURAL = frozenset({"trapecios", "hombros", "biceps", "triceps", "antebrazos", "cuadriceps", "isquios", "gluteos", "abductores", "aductores",
                    "pantorrillas"})  # «tus hombros llevan»; los demás, «tu pecho lleva»
GROUP_LABELS = {key: label for key, label, _ in GROUPS}

# Sin la API, el músculo se deduce del nombre del ejercicio (en inglés o en español). Gana la primera regla
# que calza, por eso las específicas («curl femoral») van antes que las generales («curl»).
KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cardio", ("treadmill", "cinta", "elliptical", "eliptica", "bike", "bicicleta", "cycling", "spinning", "stair",
                "escalera", "escaladora", "stepper", "rowing machine", "remo ergometro", "ergometer", "jump rope",
                "saltar la cuerda", "running", "correr", "trote", "walking", "caminata", "caminar", "air bike",
                "assault", "ski erg", "cardio", "hiit")),
    ("calves", ("calf", "calves", "pantorrilla", "gemelo", "soleo", "talon")),
    ("forearms", ("wrist", "muneca", "forearm", "antebrazo", "farmer", "granjero", "grip", "agarre de")),
    ("hamstrings", ("leg curl", "lying curl", "seated curl", "curl femoral", "curl de pierna", "femoral", "hamstring", "isquio",
                    "romanian", "rumano", "stiff leg", "piernas rigidas", "good morning", "buenos dias", "nordic",
                    "nordico", "deadlift", "peso muerto")),
    ("abductors", ("abduct", "abducc")),
    ("glutes", ("hip thrust", "empuje de cadera", "glute", "gluteo", "bridge", "puente", "frog pump")),
    ("adductors", ("adduct", "aduct", "aducc")),
    ("quadriceps", ("squat", "sentadilla", "leg press", "prensa", "press de pierna", "leg extension", "extension de pierna",
                    "extensiones de pierna", "extension de cuadriceps", "extensiones de cuadriceps", "cuadricep",
                    "lunge", "zancada", "estocada", "split squat", "bulgar", "step up", "subida al cajon", "hack",
                    "sissy", "pistol", "wall sit")),
    ("abdominals", ("crunch", "abdominal", "abs", "plank", "plancha", "leg raise", "elevacion de piernas",
                    "elevaciones de piernas", "knee raise", "russian twist", "giro ruso", "ab wheel",
                    "rueda abdominal", "sit up", "situp", "hollow", "dead bug", "pallof", "woodchop", "lenador",
                    "oblicu", "oblique", "flexion lateral", "flexiones laterales", "side bend", "toes to bar", "v up", "mountain climber", "escalador", "core")),
    ("triceps", ("tricep", "pushdown", "skull", "rompecraneos", "frances", "french press", "close grip",
                 "agarre cerrado", "dip", "fondo", "overhead extension", "kickback")),
    ("biceps", ("bicep", "curl")),
    ("traps", ("shrug", "encogimiento", "trapecio", "trap")),
    ("lower_back", ("back extension", "hiperextension", "hyperextension", "extension lumbar", "lumbar", "superman")),
    ("shoulders", ("shoulder", "hombro", "overhead press", "military", "militar", "arnold", "lateral raise",
                   "elevacion lateral", "elevaciones laterales", "vuelos laterales", "laterales", "front raise", "elevacion frontal",
                   "elevaciones frontales", "upright row", "remo al menton", "rear delt", "deltoide", "face pull",
                   "reverse fly", "pajaro", "posterior", "ohp", "landmine press")),
    ("lats", ("pulldown", "jalon", "pull up", "pullup", "dominada", "chin up", "chinup", "pullover", "lat")),
    ("upper_back", ("row", "remo", "t bar", "back")),
    ("chest", ("bench", "banca", "chest", "pecho", "pectoral", "fly", "flye", "apertura", "pec deck", "push up",
               "pushup", "flexion", "crossover", "cruce", "contractora", "incline", "inclinado", "decline",
               "declinado")),
    ("full_body", ("clean", "snatch", "arranque", "cargada", "thruster", "burpee", "swing", "turkish", "wall ball")),
)
_RULES = tuple((muscle, re.compile(r"\b(?:" + "|".join(re.escape(k) for k in words) + r")"))
               for muscle, words in KEYWORDS)


@lru_cache(maxsize=16384)
def plain(text: str) -> str:
    """El texto sin tildes, en minúsculas y con solo letras y números: para comparar nombres."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=2048)
def guess_muscle(exercise: str) -> str:
    """Grupo muscular (los nombres de Hevy) de un ejercicio, por su nombre. «other» si no se reconoce."""
    name = plain(exercise)
    for muscle, rule in _RULES:
        if rule.search(name):
            return muscle
    return "other"


def group_of(muscle: str) -> str:
    return GROUP_OF.get(muscle, "otros")


def target(key: str) -> int:
    """La meta de series duras por semana de un grupo muscular."""
    return TARGETS.get(key, TARGET_SETS)


# Sin la API tampoco llegan los músculos secundarios: en los ejercicios compuestos se deducen del nombre, como los
# indica Hevy en los suyos (un press de pecho también trabaja tríceps y hombros). Reciben ½ serie cada uno.
SECONDARY: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("chest", ("press", "bench", "banca", "push up", "pushup", "flexion", "dip", "fondo"), ("triceps", "shoulders")),
    ("shoulders", ("press", "military", "militar", "ohp", "arnold"), ("triceps",)),
    ("lats", ("pulldown", "jalon", "pull up", "pullup", "dominada", "chin up", "chinup", "row", "remo"), ("biceps",)),
    ("upper_back", ("row", "remo", "pulldown", "jalon", "t bar"), ("biceps", "lats")),
    ("quadriceps", ("squat", "sentadilla", "leg press", "prensa", "press de pierna", "lunge", "zancada", "estocada", "split", "bulgar",
                    "step up", "subida", "hack"), ("glutes", "adductors")),
    ("hamstrings", ("deadlift", "peso muerto", "romanian", "rumano", "stiff", "rigidas", "good morning",
                    "buenos dias"), ("glutes", "lower_back")),
    ("glutes", ("hip thrust", "empuje de cadera", "bridge", "puente"), ("hamstrings",)),
    ("triceps", ("dip", "fondo", "close grip", "agarre cerrado"), ("chest", "shoulders")),
)
_SECONDARY_RULES = tuple((muscle, re.compile(r"\b(?:" + "|".join(re.escape(k) for k in words) + r")"), extra)
                         for muscle, words, extra in SECONDARY)
# Se llaman como un compuesto, pero mueven una sola articulación: el jalón con los brazos rectos, por ejemplo.
_ONE_JOINT = re.compile(r"\b(?:straight arm|brazos? rectos?|brazos? estirados?|brazos? extendidos?|pullover)")


@lru_cache(maxsize=2048)
def guess_secondary(exercise: str, muscle: str) -> tuple[str, ...]:
    """Músculos secundarios de un ejercicio compuesto, por su nombre. Vacío en los ejercicios de aislamiento."""
    name = plain(exercise)
    if _ONE_JOINT.search(name):
        return ()
    for main, rule, extra in _SECONDARY_RULES:
        if main == muscle and rule.search(name):
            return extra
    return ()


# ------------------------------------------------------------------ datos


@dataclass(frozen=True)
class GymSet:
    exercise: str
    muscle: str  # grupo muscular principal, con los nombres de Hevy (chest, quadriceps...)
    secondary: tuple[str, ...]
    set_type: str  # normal | warmup | failure | dropset
    weight_kg: float | None
    reps: float | None
    duration_s: float | None
    distance_m: float | None
    rpe: float | None
    equipment: str | None = None  # lo da la API de Hevy: barbell, dumbbell, machine...
    kind: str | None = None  # tipo de ejercicio en Hevy: weight_reps, bodyweight_reps, duration...
    template_id: str | None = None  # el ejercicio en Hevy (solo con la llave): para mandarle una rutina
    image: str | None = None  # la dirección de su miniatura en Hevy (solo con la llave)
    cared: bool = False  # la hiciste más liviana por cuidar una zona: no dice nada de tu fuerza (molestia.py)
    wrote: tuple[float | None, float | None, str] | None = None  # si se convirtió a la suma de los dos lados: los kilos y repeticiones que anotaste, y cómo (pesos.py)

    @property
    def working(self) -> bool:
        """Serie efectiva: no es de calentamiento ni de un ejercicio de cardio."""
        return self.set_type != "warmup" and self.muscle != "cardio"

    @property
    def hard(self) -> bool:
        return self.working and (self.rpe is None or self.rpe >= HARD_RPE)

    @property
    def to_failure(self) -> bool:
        return self.working and (self.set_type == "failure" or (self.rpe is not None and self.rpe >= 9.5))


@dataclass(frozen=True)
class GymWorkout:
    workout_id: str
    title: str
    date: str
    start: datetime
    end: datetime | None
    source: str  # api | archivo | pulsar
    sets: tuple[GymSet, ...]
    handicap: float = 0.0  # lo que rindes de menos a esa hora, para comparar parejo (rendir.py)

    @property
    def working_sets(self) -> int:
        return sum(1 for s in self.sets if s.working)

    @property
    def hard_sets(self) -> int:
        return sum(1 for s in self.sets if s.hard)

    @property
    def minutes(self) -> float:
        """Duración en minutos: la registrada (con tope) o, si falta o no es creíble, estimada por las series."""
        if self.end is not None:
            logged = (self.end - self.start).total_seconds() / 60
            if MIN_MINUTES <= logged:
                return min(logged, MAX_MINUTES)
        return max(self.working_sets * MINUTES_PER_SET, 10.0)


# De dónde puede cargar imágenes la página: solo los servidores de Hevy.
IMAGE_HOSTS = ("pump-app.s3.eu-west-2.amazonaws.com", "d2l9nsnmtah87f.cloudfront.net", "hevy.com", "hevyapp.com")
IMAGE_CSP = " ".join(f"https://{host} https://*.{host}" for host in IMAGE_HOSTS)


_FIGURE = re.compile(r"^figuras/[a-z0-9-]+\.png$")


@lru_cache(maxsize=4096)
def safe_image(url: str | None) -> str:
    """La misma dirección, si es de Hevy o un dibujo de Pulsar; si no, nada."""
    if url and _FIGURE.match(url):
        return url
    host = (urlsplit(url).hostname or "") if url else ""
    return url if url and any(host == known or host.endswith("." + known) for known in IMAGE_HOSTS) else ""


# Los que puede sumar el cuidado de la rodilla (tendon.py, rodilla.py) aunque nunca los hayas hecho: su nombre, su identificador y su imagen en Hevy
_HEVY_IMAGES = "https://pump-app.s3.eu-west-2.amazonaws.com/exercise-thumbnails/"
ADDED = {"jump squat": ("Jump Squat", "70D4EBBF", f"{_HEVY_IMAGES}05141201-Jump-Squat_Thighs_thumbnail@3x.jpg"),
         "wall sit": ("Wall Sit", "C8706C80", f"{_HEVY_IMAGES}07341201-Sit-(wall)_Thighs_thumbnail_@3x.jpg"),
         "hip abduction machine": ("Hip Abduction (Machine)", "F4B4C6EE", f"{_HEVY_IMAGES}05971201-Lever-Seated-Hip-Abduction_Hips_thumbnail@3x.jpg")}


@once()
def pictures(workouts: Iterable[GymWorkout]) -> dict[str, str]:
    """La miniatura de cada ejercicio, si Hevy la tiene y viene de un sitio conocido."""
    return {k: image for k, (_, _, image) in ADDED.items()} | {plain(s.exercise) or s.exercise: s.image for w in workouts for s in w.sets if s.image and safe_image(s.image)}


@once()
def shown(workouts: Iterable[GymWorkout]) -> tuple[tuple[str, str], ...]:
    """(ejercicio, su imagen en Hevy o ""), del nombre más largo al más corto: para reconocer el que nombra una frase."""
    found = {s.exercise: "" for w in workouts for s in w.sets}
    images = pictures(workouts)
    return tuple(sorted(((name, safe_image(images.get(plain(name) or name))) for name in found), key=lambda x: (-len(x[0]), x[0])))


def names(conn: Any) -> dict[str, str]:
    """Identificador de Hevy -> cómo se llama ese ejercicio: el nombre de la última vez. Hevy puede traducirlo, y entonces el mismo
    ejercicio queda anotado con dos nombres: sin esto, Pulsar lo tomaría por dos y perdería su historial."""
    return {r["template_id"]: r["exercise"] for r in conn.execute(
        "SELECT s.template_id, s.exercise, MAX(w.start_local) FROM hevy_sets s JOIN hevy_workouts w ON w.workout_id = s.workout_id "
        "WHERE s.template_id IS NOT NULL AND s.template_id != '' GROUP BY s.template_id")}


def renamed(conn: Any) -> dict[str, str]:
    """Los nombres que ya no se usan -> el de ahora, sin tildes ni mayúsculas. Para lo que se guardó con el nombre anterior."""
    now = names(conn)
    current = {plain(x) for x in now.values()}
    found: dict[str, set[str]] = defaultdict(set)
    for r in conn.execute("SELECT DISTINCT template_id, exercise FROM hevy_sets WHERE template_id IS NOT NULL AND template_id != ''"):
        found[plain(r["exercise"])].add(plain(now[r["template_id"]]))
    return {old: next(iter(new)) for old, new in found.items() if old not in current and len(new) == 1}


def load_workouts(conn: Any) -> list[GymWorkout]:
    """Los entrenamientos de Hevy del perfil, en orden. Lista vacía si no usa Hevy."""
    templates: dict[str, tuple[str | None, tuple[str, ...], str | None, str | None]] = {}
    for r in conn.execute("SELECT template_id, muscle, secondary, equipment, kind FROM hevy_templates"):
        try:
            secondary = tuple(str(m) for m in json.loads(r["secondary"] or "[]"))
        except ValueError:
            secondary = ()
        templates[r["template_id"]] = (r["muscle"], secondary, r["equipment"], r["kind"])
    own = {k: (r["muscle"], tuple(json.loads(r["secondary"])), r["equipment"], r["kind"]) for k, r in catalogo.by_id().items()}
    images = {**catalogo.pictures(), **{r["template_id"]: r["url"] for r in conn.execute("SELECT template_id, url FROM hevy_images")}}
    called = names(conn)
    sets: dict[str, list[GymSet]] = defaultdict(list)
    for r in conn.execute(
        """SELECT workout_id, exercise, template_id, set_type, weight_kg, reps, distance_m, duration_s, rpe
           FROM hevy_sets ORDER BY workout_id, exercise_idx, set_idx"""
    ):
        muscle, secondary, equipment, kind = templates.get(r["template_id"] or "") or own.get(r["template_id"] or "", (None, (), None, None))
        if not muscle:
            muscle = guess_muscle(r["exercise"])
            secondary = guess_secondary(r["exercise"], muscle)
        sets[r["workout_id"]].append(GymSet(called.get(r["template_id"] or "", r["exercise"]), muscle, secondary, r["set_type"] or "normal",
                                            r["weight_kg"], r["reps"], r["duration_s"], r["distance_m"], r["rpe"],
                                            equipment, kind, r["template_id"] or None, images.get(r["template_id"] or "")))
    out = []
    for r in conn.execute("SELECT workout_id, title, date, start_local, end_local, source FROM hevy_workouts "
                          "ORDER BY start_local"):
        try:
            start = datetime.fromisoformat(r["start_local"])
            end = datetime.fromisoformat(r["end_local"]) if r["end_local"] else None
        except ValueError:
            continue
        out.append(GymWorkout(r["workout_id"], r["title"] or "", r["date"], start, end, r["source"],
                              tuple(sets.get(r["workout_id"], ()))))
    return out


# ------------------------------------------------------------------ esfuerzo y carga


def typical_rpe(workouts: Iterable[GymWorkout]) -> float:
    """Tu RPE habitual (mediana de lo que anotas), para las series sin RPE. 8 si casi nunca lo anotas."""
    logged = [s.rpe for w in workouts for s in w.sets if s.working and s.rpe is not None]
    return float(median(logged)) if len(logged) >= MIN_RPE_SETS else DEFAULT_RPE


def set_effort(s: GymSet, default: float) -> float | None:
    if not s.working:
        return None
    if s.rpe is not None:
        return s.rpe
    if s.set_type in ("failure", "dropset"):
        return FAILURE_RPE
    return default


def session_effort(w: GymWorkout, default: float) -> float | None:
    """Esfuerzo de la sesión (1 a 10): el promedio de sus series efectivas. None si no tiene."""
    values = [e for s in w.sets if (e := set_effort(s, default)) is not None]
    return sum(values) / len(values) if values else None


def reserve_for(effort: float) -> float:
    """Fracción de la FC de reserva que corresponde a un esfuerzo (escala de 0 a 10), según el ACSM."""
    return min(max((effort + 3.0) / 13.0, 0.0), 1.0)


def effort_load(minutes: float, effort: float, model: load.HeartRateModel) -> float:
    return max(minutes, 0.0) * model.per_reserve(reserve_for(effort))


SET_SECONDS = 40.0  # lo que dura una serie sin tiempo anotado
MAX_SET_SECONDS = 180.0  # más que esto no es una serie cerca del fallo: lo que sobra cuenta como descanso
REST_RESERVE = 0.30  # sin pulso: lo que marca el reloj en una sesión de fuerza completa (27 a 34% en datos reales)


def rest_rate(pulse_rates: Sequence[float], model: load.HeartRateModel) -> float:
    """Carga por minuto de tus descansos: la mediana de tus sesiones de fuerza con pulso, o un valor general."""
    return float(median(pulse_rates)) if len(pulse_rates) >= MIN_TYPICAL else model.per_reserve(REST_RESERVE)


def workout_load(w: GymWorkout, minutes: float, default: float, model: load.HeartRateModel,
                 rest: float | None = None) -> float | None:
    """Carga de una sesión: cada serie con su esfuerzo, por lo que dura; el resto del tiempo, según tu pulso.

    ``rest`` es la carga por minuto del pulso de esa sesión (o la típica); sin él se usa REST_RESERVE.

    Tu RPE de Hevy dice qué tan cerca del fallo quedó cada serie, no qué tan dura fue la hora entera: aplicarlo a
    todos los minutos contaba 2 horas de gimnasio como 2 horas corriendo en umbral.
    """
    active, total = 0.0, 0.0
    for s in w.sets:
        effort = set_effort(s, default)
        if effort is None:
            continue
        seconds = min(s.duration_s, MAX_SET_SECONDS) if s.duration_s else SET_SECONDS
        active += seconds / 60
        total += seconds / 60 * model.per_reserve(reserve_for(effort))
    if not active:
        return None
    return total + max(minutes - active, 0.0) * (model.per_reserve(REST_RESERVE) if rest is None else rest)


def typical_per_minute(workouts: Sequence[GymWorkout], model: load.HeartRateModel, default: float,
                       rest: float | None = None) -> float | None:
    """Tu carga por minuto típica en Hevy: para las sesiones de fuerza del reloj que no anotaste."""
    rates = [x / w.minutes for w in workouts
             if w.minutes > 0 and (x := workout_load(w, w.minutes, default, model, rest)) is not None]
    return float(median(rates)) if len(rates) >= MIN_TYPICAL else None


# ------------------------------------------------------------------ emparejar con el reloj


def match(workouts: Sequence[GymWorkout],
          activities: Sequence[tuple[int, str | None, datetime, float | None]]) -> dict[str, int]:
    """Empareja cada entrenamiento de Hevy con la actividad del reloj que comparte su horario.

    ``activities`` = [(id, tipo, inicio local, duración en s)]. Cada uno se empareja con a lo más uno:
    primero las sesiones de fuerza del reloj y, entre ellas, la que más se superpone. Un entrenamiento de Hevy
    que no comparte horario con ninguna se une a la sesión de fuerza del reloj de ese mismo día (la que empezó
    más cerca): un día con Hevy es un día de gimnasio, aunque las horas no calcen (un cronómetro que se quedó
    corriendo, una hora mal anotada).
    """
    pairs = []
    for w in workouts:
        w_end = w.start + timedelta(minutes=w.minutes)
        for activity_id, type_key, a_start, duration in activities:
            a_end = a_start + timedelta(seconds=duration or 0)
            overlap = (min(w_end, a_end) - max(w.start, a_start)).total_seconds()
            shorter = min((w_end - w.start).total_seconds(), (a_end - a_start).total_seconds())
            if overlap > 0 and shorter > 0 and overlap >= OVERLAP * shorter:
                pairs.append((type_key in GYM_TYPES, overlap, w.workout_id, activity_id))
    pairs.sort(key=lambda p: (p[0], p[1]), reverse=True)
    out: dict[str, int] = {}
    used: set[int] = set()
    for _, _, workout_id, activity_id in pairs:
        if workout_id not in out and activity_id not in used:
            out[workout_id] = activity_id
            used.add(activity_id)
    same_day = sorted(
        (abs((w.start - a_start).total_seconds()), w.workout_id, activity_id)
        for w in workouts if w.workout_id not in out
        for activity_id, type_key, a_start, _ in activities
        if type_key in GYM_TYPES and activity_id not in used and a_start.date().isoformat() == w.date)
    for _, workout_id, activity_id in same_day:
        if workout_id not in out and activity_id not in used:
            out[workout_id] = activity_id
            used.add(activity_id)
    return out


# ------------------------------------------------------------------ resúmenes


def kg(value: float) -> str:
    """Un peso en kilos, con los decimales justos: «80», «82,5», «81,25»."""
    for decimals in (0, 1):
        if abs(value * 10 ** decimals - round(value * 10 ** decimals)) < 0.01:
            return fmt(value, decimals)
    return fmt(value, 2)


def clock(seconds: float) -> str:
    total = round(seconds)
    return f"{total // 60}:{total % 60:02d}"


def set_text(s: GymSet) -> str:
    """Una serie en pocas letras: «80×10 @8» (peso × repeticiones @RPE), «12», «1:00» o «1,50 km».

    «F» marca una serie al fallo sin RPE anotado y «drop» un drop set.
    """
    if s.weight_kg and s.weight_kg > 0 and s.reps:
        text = f"{kg(s.weight_kg)}×{fmt(s.reps, 0)}"
    elif s.reps:
        text = fmt(s.reps, 0)
    elif s.distance_m:
        text = f"{fmt(s.distance_m / 1000, 2)} km" + (f" en {clock(s.duration_s)}" if s.duration_s else "")
    elif s.duration_s:
        text = clock(s.duration_s)
    else:
        return ""
    if s.rpe is not None:
        text += f" @{fmt(s.rpe, 0 if s.rpe == int(s.rpe) else 1)}"
    elif s.set_type == "failure":
        text += " F"
    if s.set_type == "dropset":
        text += " drop"
    return text


def sets_text(sets: Iterable[GymSet]) -> str:
    """Unas series, una tras otra: «80×10 @8 · 80×9 @9 · 75×8 F»."""
    return " · ".join(t for s in sets if (t := set_text(s)))


def best_set(sets: Sequence[GymSet]) -> str:
    """La mejor serie de un ejercicio en palabras: «80 kg × 8», «12 reps», «1:30» o «2,0 km»."""
    weighted = [s for s in sets if s.weight_kg and s.weight_kg > 0 and s.reps]
    if weighted:
        top = max(weighted, key=lambda s: (s.weight_kg, s.reps))
        return f"{kg(top.weight_kg or 0)} kg × {fmt(top.reps, 0)}"
    reps = [s.reps for s in sets if s.reps]
    if reps:
        return f"{fmt(max(reps), 0)} reps"
    durations = [s.duration_s for s in sets if s.duration_s]
    if durations:
        return clock(max(durations))
    distances = [s.distance_m for s in sets if s.distance_m]
    if distances:
        return f"{fmt(max(distances) / 1000, 1)} km"
    return ""


@dataclass(frozen=True)
class Summary:
    """Lo que se muestra de una sesión de Hevy."""

    title: str
    hard_sets: int
    working_sets: int
    effort: float | None  # RPE medio de las series donde lo anotaste
    failure: int
    volume_kg: float
    exercises: tuple[tuple[str, int, str, str], ...]  # (ejercicio, series efectivas, mejor serie, cada serie)
    workout_id: str = ""  # el entrenamiento de Hevy del que sale


@once(keep=4096)
def summarize(w: GymWorkout) -> Summary:
    by_exercise: dict[str, list[GymSet]] = {}
    for s in w.sets:
        by_exercise.setdefault(s.exercise, []).append(s)
    exercises = []
    for name, sets in by_exercise.items():
        working = [s for s in sets if s.working] or [s for s in sets if s.muscle == "cardio"]
        if working:
            exercises.append((name, sum(1 for s in sets if s.working), best_set(working), sets_text(working)))
    rpes = [s.rpe for s in w.sets if s.working and s.rpe is not None]
    volume = sum((s.weight_kg or 0) * (s.reps or 0) for s in w.sets if s.working)
    return Summary(w.title, w.hard_sets, w.working_sets, sum(rpes) / len(rpes) if rpes else None,
                   sum(1 for s in w.sets if s.to_failure), volume, tuple(exercises), w.workout_id)


def _between(workouts: Iterable[GymWorkout], start: date, end: date) -> list[GymWorkout]:
    first, last = start.isoformat(), end.isoformat()
    return [w for w in workouts if first <= w.date <= last]


def hard_sets(workouts: Iterable[GymWorkout], start: date, end: date) -> int:
    return sum(w.hard_sets for w in _between(workouts, start, end))


def weekly_hard_sets(workouts: Sequence[GymWorkout], week_starts: Sequence[date]) -> list[int]:
    at = {s: i for i, s in enumerate(week_starts)}
    out = [0] * len(week_starts)
    for w in workouts:
        day = date.fromisoformat(w.date)
        i = at.get(day - timedelta(days=day.weekday()))
        if i is not None:
            out[i] += w.hard_sets
    return out


def helped(main: str, secondary: Iterable[str]) -> list[str]:
    """Los otros grupos que ayuda a trabajar un ejercicio, sin repetir y siempre en el mismo orden: si dos músculos empatan en series, la página
    los nombra igual cada vez (con un conjunto, el orden cambia en cada actualización)."""
    return [g for g in dict.fromkeys(group_of(m) for m in secondary if m != "cardio") if g != main]


def group_sets(workouts: Iterable[GymWorkout], start: date, end: date) -> dict[str, float]:
    """Series duras por grupo muscular: 1 al principal del ejercicio y ½ a cada secundario de otro grupo."""
    out: dict[str, float] = defaultdict(float)
    for w in _between(workouts, start, end):
        for s in w.sets:
            if not s.hard:
                continue
            main = group_of(s.muscle)
            out[main] += 1.0
            for other in helped(main, s.secondary):
                out[other] += 0.5
    return dict(out)


# Los grupos que juntan varios músculos grandes, con su nombre: para lo que los estudios miden en un solo músculo.
MUSCLE_LABELS = {"lats": "dorsales", "upper_back": "espalda alta", "traps": "trapecios", "lower_back": "zona lumbar",
                 "abductors": "abductores"}


def muscle_label(muscle: str) -> str:
    return MUSCLE_LABELS.get(muscle) or GROUP_LABELS[group_of(muscle)].lower()


def session_sets(w: GymWorkout) -> dict[str, float]:
    """Series duras de una sesión por músculo de Hevy (sin juntarlos en grupos): 1 al principal y ½ a cada secundario."""
    out: dict[str, float] = defaultdict(float)
    for s in w.sets:
        if s.hard:
            out[s.muscle] += 1.0
            for other in dict.fromkeys(s.secondary):
                if other not in (s.muscle, "cardio"):
                    out[other] += 0.5
    return {m: v for m, v in out.items() if group_of(m) != "otros"}


def usual_session_sets(workouts: Iterable[GymWorkout], start: date, end: date) -> dict[str, float]:
    """Músculo -> las series que suele llevar en una sesión, entre las que lo entrenan como principal (la mediana)."""
    seen: dict[str, list[float]] = defaultdict(list)
    for w in _between(workouts, start, end):
        main = {s.muscle for s in w.sets if s.hard}
        for muscle, value in session_sets(w).items():
            if muscle in main:
                seen[muscle].append(value)
    return {muscle: float(median(values)) for muscle, values in seen.items()}


def _weeks(workouts: Sequence[GymWorkout], today: date, days: int, out: Collection[date] = ()) -> tuple[date, float]:
    """(desde, semanas) para promediar por semana: las últimas ``days`` o, si usas Hevy hace menos, desde entonces. ``out``: los lunes de las semanas que se
    dejaron fuera a propósito (las de descarga), para no contarlas como semanas en cero."""
    start = today - timedelta(days=days - 1)
    first = min((date.fromisoformat(w.date) for w in workouts), default=start)
    since = max(start, first)
    span = (today - since).days + 1
    span -= sum(1 for k in range(span) if (day := since + timedelta(days=k)) - timedelta(days=day.weekday()) in out) if out else 0
    return start, min(max(span / 7, 1.0), days / 7)


def weekly_group_sets(workouts: Sequence[GymWorkout], today: date, days: int = 28, *, out: Collection[date] = ()) -> dict[str, float]:
    """Series duras por semana de cada grupo muscular: el promedio de las últimas 4 semanas."""
    start, weeks = _weeks(workouts, today, days, out)
    return {key: value / weeks for key, value in group_sets(workouts, start, today).items()}


def group_frequency(workouts: Sequence[GymWorkout], today: date, days: int = 28) -> dict[str, float]:
    """Cuántos días por semana entrenas cada grupo muscular como músculo principal (promedio de 4 semanas)."""
    start, weeks = _weeks(workouts, today, days)
    trained: dict[str, set[str]] = defaultdict(set)
    for w in _between(workouts, start, today):
        for s in w.sets:
            if s.working:
                trained[group_of(s.muscle)].add(w.date)
    return {key: len(dates) / weeks for key, dates in trained.items()}


def often(workouts: Sequence[GymWorkout], today: date, days: int = 28, *, out: Collection[date] = ()) -> dict[str, float]:
    """Cuántos días por semana trabajas de verdad cada grupo: con DIRECT series directas o PARTIAL sumando las ½."""
    start, weeks = _weeks(workouts, today, days, out)
    trained: dict[str, set[str]] = defaultdict(set)
    for w in _between(workouts, start, today):
        total = group_sets([w], start, today)
        direct = Counter(group_of(s.muscle) for s in w.sets if s.hard)
        for key, value in total.items():
            if direct[key] >= DIRECT or value >= PARTIAL:
                trained[key].add(w.date)
    return {key: len(dates) / weeks for key, dates in trained.items()}


def group_days(workouts: Iterable[GymWorkout], start: date, end: date) -> dict[str, int]:
    """Cuántos días entrenaste cada grupo como músculo principal en ese período."""
    trained: dict[str, set[str]] = defaultdict(set)
    for w in _between(workouts, start, end):
        for s in w.sets:
            if s.working:
                trained[group_of(s.muscle)].add(w.date)
    return {key: len(dates) for key, dates in trained.items()}


def group_sources(workouts: Iterable[GymWorkout], start: date, end: date) -> dict[str, list[tuple[str, float]]]:
    """De qué ejercicios vienen las series duras de cada grupo, de más a menos (con ½ por las secundarias)."""
    out: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for w in _between(workouts, start, end):
        for s in w.sets:
            if not s.hard:
                continue
            main = group_of(s.muscle)
            out[main][s.exercise] += 1.0
            for other in helped(main, s.secondary):
                out[other][s.exercise] += 0.5
    return {key: sorted(by.items(), key=lambda kv: -kv[1]) for key, by in out.items()}


@dataclass(frozen=True)
class MuscleWeek:
    """Una semana de lunes a domingo: tus series duras y de qué ejercicios salen las de cada músculo."""

    start: date
    total: int  # series duras de la semana, cada una contada una vez
    sessions: int
    muscles: dict[str, dict[str, tuple[int, int]]]  # grupo -> ejercicio -> (series directas, series en que ayudó: valen ½)

    def sets(self, key: str) -> float:
        return sum(main + other / 2 for main, other in self.muscles.get(key, {}).values())


def muscle_weeks(workouts: Iterable[GymWorkout], today: date, most: int = 52) -> list[MuscleWeek]:
    """Tus semanas, de la primera que anotaste a la de hoy (las últimas ``most``). Una sin entrenar queda en cero: también dice algo."""
    this = today - timedelta(days=today.weekday())
    found: dict[date, tuple[list[GymWorkout], dict[str, dict[str, list[int]]]]] = {}
    for w in workouts:
        day = date.fromisoformat(w.date)
        start = day - timedelta(days=day.weekday())
        if day > today or start <= this - timedelta(weeks=most):
            continue
        done, muscles = found.setdefault(start, ([], defaultdict(lambda: defaultdict(lambda: [0, 0]))))
        done.append(w)
        for s in w.sets:
            if s.hard:
                main = group_of(s.muscle)
                muscles[main][s.exercise][0] += 1
                for other in helped(main, s.secondary):
                    muscles[other][s.exercise][1] += 1
    first, out = min(found, default=this), []
    for k in range((this - first).days // 7 + 1):
        done, muscles = found.get(start := first + timedelta(weeks=k), ([], {}))
        out.append(MuscleWeek(start, sum(w.hard_sets for w in done), len(done), {m: {ex: (n[0], n[1]) for ex, n in by.items()} for m, by in muscles.items()}))
    return out


def effort_stats(workouts: Iterable[GymWorkout], start: date, end: date) -> tuple[float | None, float | None]:
    """(RPE medio anotado, fracción de series efectivas al fallo) en ese período."""
    working = [s for w in _between(workouts, start, end) for s in w.sets if s.working]
    rpes = [s.rpe for s in working if s.rpe is not None]
    return (sum(rpes) / len(rpes) if rpes else None,
            sum(1 for s in working if s.to_failure) / len(working) if working else None)


def e1rm(s: GymSet) -> float | None:
    """1RM estimado de una serie (Epley), con 1 a 12 repeticiones y peso."""
    if not s.working or not s.weight_kg or s.weight_kg <= 0 or not s.reps or not 1 <= s.reps <= E1RM_MAX_REPS:
        return None
    return s.weight_kg if s.reps == 1 else s.weight_kg * (1 + s.reps / 30)


# Lo que va al final del nombre de una rutina: «Tirón (Centro)», «Tirón · Centro», «Tirón @Centro»
_PLACE = re.compile(r"^(.+?)\s*(?:\(([^()]+)\)|[·|@]\s*([^·|@()]+?))\W*$")
_COPY = re.compile(r"\s*\((?:copy|copia)[^()]*\)\W*$", re.IGNORECASE)  # lo agrega Hevy al duplicar una rutina


def places(titles: Iterable[str]) -> dict[str, str]:
    """El gimnasio de cada rutina, según su nombre: {nombre: gimnasio}.

    Cuenta como gimnasio lo que va al final, entre paréntesis o tras un «·», si al menos dos rutinas distintas terminan
    igual: «Tirón (Centro)» y «Empuje (Centro)» son del mismo; «Pierna (cuádriceps)» no dice ninguno. Las que no dicen su
    gimnasio no aparecen, y quien llama las sigue cada una por su lado. A las que sugiere Pulsar («Pulsar Torso A (Centro)») el
    nombre se lo puso Pulsar: ahí basta con una."""
    muscles = {plain(label) for label in GROUP_LABELS.values()}
    found: dict[str, tuple[str, str, str]] = {}
    for title in titles:
        match = _PLACE.match(_COPY.sub("", " ".join(title.split())))
        if match:
            label = (match[2] or match[3]).strip()
            if plain(label) and not muscles & set(plain(label).split()):
                found[title] = (plain(label), plain(match[1]), label)
    routines: dict[str, set[str]] = defaultdict(set)
    labels: dict[str, str] = {}
    for key, routine, label in found.values():
        routines[key].add(routine)
        labels[key] = label
    sure = {key for key, names in routines.items() if len(names) >= 2 or any(n.startswith("pulsar ") for n in names)}
    return {title: labels[key] for title, (key, _, _) in found.items() if key in sure}


def without_place(title: str, place: str) -> str:
    """«Tirón (Centro)» -> «Tirón», para cuando el gimnasio ya se dice al lado."""
    match = _PLACE.match(" ".join(title.split())) if place else None
    return match[1] if match and plain(match[2] or match[3]) == plain(place) else title


def share(value: float | None) -> str:
    return "—" if value is None else f"{fmt(value * 100, 0)}%"
