# Escrito por Matías Hernán
"""Tu día en palabras simples: qué dicen tus números y qué hacer con ellos.

Son reglas generales del entrenamiento de resistencia y de estudios publicados (ver insights.py),
no consejo médico. Todo sale del análisis: no consulta nada nuevo.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from . import causas, gym, insights, musculos, progresion, senales, states
from .analysis import Analysis, Day
from .formats import clock_words as _bedtime
from .formats import duration as shortage
from .formats import fmt, fmt_short
from .formats import join_words as _join

HIGH_LOAD = frozenset({"cargado", "sobrecarga"})
FRESH = frozenset({"fresco", "muy_fresco"})
LONG_HIGH_LOAD_DAYS = 10  # días seguidos con carga alta que ya merecen un aviso
LOOKBACK_DAYS = 21  # ventana para ver si la eficiencia viene repuntando o cayendo
TURN = 0.15  # cambio de la tendencia fI que cuenta como "viene repuntando"
STALE_RUN_DAYS = 21  # sin carreras medibles en este plazo, la tendencia fI ya no dice nada

# Posición en la escala divergente de los gráficos: 0 = azul intenso ... 4 = rojo intenso.
FATIGUE_SCALE = {"muy_fresco": 0, "fresco": 1, "neutral": 2, "cargado": 3, "sobrecarga": 4}
PHASE_SCALE = {"construccion_fuerte": 0, "construccion": 1, "mantenimiento": 2, "descarga": 3, "desentrenamiento": 4}

Q_TODAY = "¿Traigo cansancio de entrenar?"
Q_TRAINING = "¿Cómo va mi entrenamiento?"
Q_RUNNING = "¿Estoy corriendo mejor?"
Q_RACE = "¿Cómo llego a mi carrera?"
Q_RECOVERY = "¿Dormí y me recuperé bien?"
Q_SLEEP = "¿Cuánto sueño me falta?"
Q_STRENGTH = "¿Estoy más fuerte?"
Q_SESSIONS = "¿Cuánta fuerza estoy haciendo?"  # sin Hevy: lo que sí sabe el reloj
Q_DISTANCE = "¿Cuánto puedo correr?"
Q_MUSCLES = "¿Qué músculos me conviene entrenar {when}?"
RECOVERY_SCALE = {"bien": 1, "atencion": 2, "baja": 3}
SAME_SLEEP_H = 0.25  # hasta aquí, esta semana te falta lo mismo que siempre

# estado de fatiga -> (titular: qué hacer hoy, veredicto: cuánto te pesa lo entrenado, explicación). Mira solo tu
# carga: el sueño y la VFC van aparte (Q_RECOVERY) y el titular junta las dos cosas (read).
TODAY = {
    "muy_fresco": (
        "Día ideal para exigirte o competir", "Casi nada",
        "Llevas días entrenando menos de lo habitual, así que el entrenamiento casi no te pesa. Ideal si compites "
        "estos días; si no, ya puedes volver a entrenar fuerte. Esto mira solo lo que entrenas, no cómo dormiste.",
    ),
    "fresco": (
        "Buen día para exigirte", "Poco",
        "Ya asimilaste lo que entrenaste estos días: puedes hacer series, un fondo largo o una competencia. Esto mira "
        "solo lo que entrenas, no cómo dormiste.",
    ),
    "neutral": (
        "Puedes entrenar normal", "Lo normal",
        "Tu cansancio y tu forma física están parejos. Puedes hacer tu entrenamiento de siempre, incluida una "
        "sesión exigente si te toca.",
    ),
    "cargado": (
        "Hoy toca suave", "Bastante",
        "Vienes de días de mucho entrenamiento: tu cansancio supera a tu forma física. Es normal en un bloque de "
        "entrenamiento, pero hoy no es día de series ni de fondo largo. Mejor descanso o un trote suave, a un ritmo "
        "en que puedas conversar.",
    ),
    "sobrecarga": (
        "Hoy, descanso", "Demasiado",
        "Tu cansancio está muy por encima de tu forma física. Descansa o haz algo muy suave, como caminar. Seguir así "
        "varios días aumenta el riesgo de lesionarte o de enfermarte.",
    ),
}

# Lo mismo para quien sobre todo hace fuerza: cambia solo la explicación.
TODAY_LIFTER = {
    "fresco": "Ya asimilaste lo que entrenaste estos días: puedes buscar una repetición o un poco más de peso. Esto mira "
              "solo lo que entrenas, no cómo dormiste.",
    "cargado": "Vienes de días de mucho entrenamiento: tu cansancio supera a tu forma física. Es normal en un bloque de "
               "entrenamiento, pero hoy no es día de llegar al fallo ni de buscar marcas. Mejor descanso o una sesión "
               "corta, con menos series.",
}


LABELS = {"recuperacion": "Cuerpo", "hoy": "Cansancio", "musculos": "Te conviene entrenar", "distancia": "Puedes correr",
          "fuerza": "Fuerza", "correr": "Al correr", "entrenamiento": "Forma física", "carrera": "Tu carrera"}
SHORT = {"Sí, lo normal en ti": "Normal", "Sí, bien recuperado": "Bien recuperado", "Sí, más fuerte": "Más fuerte",  # caben en un renglón
         "Sí, un poco más": "Algo más fuerte", "Un poco menos": "Algo menos", "Sí, mejorando": "Mejorando", "Mejorando un poco": "Algo mejor",
         "Un poco por debajo": "Un poco peor", "Por debajo de lo normal": "Peor que antes"}


@dataclass(frozen=True)
class Answer:
    """Una respuesta del resumen: la pregunta, el veredicto corto y qué significa."""

    key: str  # "hoy", "recuperacion", "entrenamiento", "musculos", "fuerza", "correr", "distancia" o "carrera"
    question: str
    verdict: str
    text: str
    figures: str  # los números detrás del veredicto, en chico ("" si no hay)
    scale: int | None  # color en la escala divergente de los gráficos; None = sin color
    tab: str = ""  # la pestaña con el detalle (dashboard.TABS); "" si no tiene
    note: str = ""  # una línea que va siempre a la vista: la posible causa, si algo anda mal

    @property
    def label(self) -> str:
        """De qué habla, en el renglón de «Hoy»."""
        return LABELS.get(self.key, self.question)

    @property
    def short(self) -> str:
        """El veredicto sin el tono de respuesta: «Sí, lo normal en ti» es «Normal» al lado de «Cuerpo»."""
        return SHORT.get(self.verdict, self.verdict).replace("sesiones por semana", "por semana").replace("sesión por semana", "por semana")


@dataclass(frozen=True)
class Reading:
    day: date
    headline: str
    summary: str
    answers: tuple[Answer, ...]
    warming_up: bool  # menos de 6 semanas de datos: los números son aproximados
    scale: int  # color del titular, en la misma escala que las respuestas
    odd: senales.Check | None = None  # varias señales de tu cuerpo fuera de lo tuyo a la vez
    why: causas.Why | None = None  # a qué se puede deber lo que se salió de lo tuyo


def last_measured_run(a: Analysis) -> date | None:
    """Fecha de la última carrera al aire libre que sirvió para medir eficiencia."""
    dates = [x.date for x in a.activities if x.ef_adj is not None]
    return date.fromisoformat(max(dates)) if dates else None


def stale_runs(a: Analysis) -> date | None:
    """Si hace más de STALE_RUN_DAYS que no hay carreras medibles, la fecha de la última."""
    last = last_measured_run(a)
    if last is not None and (a.today.date - last).days > STALE_RUN_DAYS:
        return last
    return None


def high_load_streak(a: Analysis) -> int:
    """Días seguidos, hasta hoy, con carga alta (cargado o sobrecarga)."""
    streak = 0
    for day in reversed(a.days):
        if day.fatigue not in HIGH_LOAD:
            break
        streak += 1
    return streak


def _hold_back(d: Day, rec: insights.Recovery | None) -> bool:
    """Tu carga dice que puedes exigirte, pero tu cuerpo amaneció sin recuperarse."""
    return rec is not None and rec.level == "baja" and d.fatigue not in HIGH_LOAD


def _last_night(d: Day, rec: insights.Recovery | None) -> bool:
    """Ya llegó el sueño de anoche (y no solo el de días anteriores)."""
    return rec is not None and rec.day == d.date and rec.sleep_h is not None


def _bad_night(d: Day, rec: insights.Recovery | None) -> str:
    """«poco» o «mal» si anoche dormiste peor que de costumbre. El promedio de la semana no cuenta: ver ``sleep``."""
    return rec.bad_night if rec is not None and _last_night(d, rec) else ""


def _usual_short_night(d: Day, rec: insights.Recovery | None) -> bool:
    """Anoche dormiste poco, pero lo de siempre: no es un aviso, aunque tampoco el día ideal para buscar marcas."""
    return (rec is not None and _last_night(d, rec) and not rec.bad_night and not rec.good_night
            and (rec.sleep_h or 0) < insights.SHORT_SLEEP_H)


def _careful(d: Day, rec: insights.Recovery | None) -> bool:
    """Tu carga dice que puedes exigirte, pero anoche hubo una señal (casi siempre, poco sueño)."""
    return rec is not None and rec.day == d.date and rec.level == "atencion" and d.fatigue not in HIGH_LOAD


def _headline(d: Day, rec: insights.Recovery | None) -> tuple[str, int]:
    """Qué hacer hoy, juntando lo que entrenaste con cómo dormiste anoche, y su color."""
    if _hold_back(d, rec):
        return "Hoy, mejor suave", RECOVERY_SCALE["baja"]
    if _careful(d, rec):
        bad = _bad_night(d, rec)
        return f"Puedes entrenar, pero dormiste {bad}" if bad else "Puedes entrenar, con calma", RECOVERY_SCALE["atencion"]
    if d.fatigue in FRESH and _usual_short_night(d, rec):
        return "Buen día para entrenar", FATIGUE_SCALE["fresco"]
    return TODAY[d.fatigue][0], FATIGUE_SCALE[d.fatigue]


def _today(a: Analysis, d: Day, rec: insights.Recovery | None, who: insights.Focus) -> Answer:
    _, verdict, text = TODAY[d.fatigue]
    if who.strength_first:
        text = TODAY_LIFTER.get(d.fatigue, text)
    streak = high_load_streak(a)
    if streak >= LONG_HIGH_LOAD_DAYS:
        text += f" Ya llevas {streak} días seguidos así: planifica 2 o 3 días tranquilos pronto."
    if d.fatigue in FRESH and _careful(d, rec):
        text = ("Estos días entrenaste menos que lo habitual, así que lo entrenado no te pesa. Eso no es lo mismo que tener "
                "energía: cómo dormiste está en «Cuerpo».")
    if _hold_back(d, rec):
        text = (f"Por tu carga podrías exigirte, pero {_join(rec.flags)}: hoy mejor algo suave. Entrenar fuerte solo "
                "los días en que tu VFC está en su rango normal da mejores resultados.")
    figures = (f"Frescura {fmt(d.tsb, signed=True)} ({fmt(d.form, 0, signed=True)}% de tu Fitness) · "
               f"Fitness {fmt(d.ctl)} · Fatiga {fmt(d.atl)}")
    return Answer("hoy", Q_TODAY, verdict, text, figures, FATIGUE_SCALE[d.fatigue])


def _training(a: Analysis, d: Day) -> Answer:
    if d.phase is None or d.ramp is None:
        return Answer("entrenamiento", Q_TRAINING, "Faltan datos",
                      "Hace falta al menos una semana de datos para ver hacia dónde va tu forma física.", "", None)
    change = fmt(abs(d.ramp), 1, suffix="%")
    texts = {
        "construccion_fuerte": ("Subiendo rápido",
                                f"Tu forma física subió {change} en una semana. Más de un 10% por semana es mucho: si "
                                "se repite, sube el riesgo de lesión. Alterna con semanas más tranquilas."),
        "construccion": ("Construyendo",
                         f"Tu forma física subió {change} en una semana: buen ritmo. Cada 3 o 4 semanas conviene una "
                         "semana más suave para asimilar."),
        "mantenimiento": ("Estable",
                          f"Tu forma física se mantiene ({fmt(d.ramp, 1, signed=True, suffix='%')} en una semana)."),
        "descarga": ("Bajando la carga",
                     f"Tu forma física bajó {change} en una semana. Está bien si es una semana de descanso o si "
                     "compites pronto; si no, retoma de a poco."),
        "desentrenamiento": ("Perdiendo forma",
                             f"Tu forma física bajó {change} en una semana. Una o dos semanas así no es grave, pero si "
                             "sigue empiezas a perder lo ganado."),
    }
    verdict, text = texts[d.phase]
    if d.phase == "construccion" and d.fatigue in HIGH_LOAD:
        text += " El cansancio de estos días es parte de construir: respeta los días suaves."
    elif d.phase == "mantenimiento" and d.fatigue not in HIGH_LOAD:
        text += " Si quieres mejorar, sube la carga de a poco: hasta un 10% por semana."
    week = a.day(d.date - timedelta(days=7))
    figures = f"Fitness {fmt(d.ctl)} hoy · {fmt(week.ctl)} hace 7 días" if week else ""
    return Answer("entrenamiento", Q_TRAINING, verdict, text, figures, PHASE_SCALE[d.phase])


def _turn(a: Analysis, d: Day) -> str:
    """Si la eficiencia viene saliendo de un pozo, o cayendo desde un pico, en las últimas semanas."""
    if d.trend is None:
        return ""
    recent = [(x.trend, x.date) for x in a.days[-LOOKBACK_DAYS:] if x.trend is not None and x.date < d.date]
    if not recent:
        return ""
    low, high = min(recent), max(recent)
    if low[0] <= -0.2 and d.trend - low[0] >= TURN:
        return f"Lo bueno: tu eficiencia viene repuntando desde el {fmt_short(low[1], d.date)}."
    if high[0] >= 0.2 and high[0] - d.trend >= TURN:
        return f"Ojo: tu eficiencia viene bajando desde el {fmt_short(high[1], d.date)}."
    return ""


def _running(a: Analysis, d: Day) -> Answer:
    if d.trend is None:
        return Answer("correr", Q_RUNNING, "Faltan carreras",
                      "Para medir tu eficiencia hacen falta al menos 3 carreras al aire libre con pulso en las últimas "
                      "semanas. Las de cinta no cuentan.", "", None)
    stale = stale_runs(a)
    if stale is not None:
        figures = f"Último nivel medido: {fmt(d.level, 2)} m por latido" if d.level is not None else ""
        return Answer("correr", Q_RUNNING, "Sin carreras recientes",
                      f"Tu última carrera al aire libre con pulso fue el {fmt_short(stale, d.date)}, hace "
                      f"{(d.date - stale).days} días, así que no hay datos recientes para medirlo. Las carreras en "
                      "cinta y los otros deportes no cuentan para esto.", figures, None)
    t = d.trend
    if t >= 0.3:
        verdict, scale, text = "Sí, mejorando", 0, (
            "Estas semanas corres más rápido con el mismo pulso que antes: tu entrenamiento está funcionando.")
    elif t >= 0.1:
        verdict, scale, text = "Mejorando un poco", 1, (
            "Estas semanas corres un poco más eficiente que antes: vas por buen camino.")
    elif t > -0.1:
        verdict, scale, text = "Estable", 2, (
            "Tu eficiencia al correr se mantiene: ni mejor ni peor que en las semanas anteriores.")
    elif t > -0.3:
        verdict, scale, text = "Un poco por debajo", 3, (
            "Estas semanas necesitas algo más de pulso para el mismo ritmo. Suele pasar con cansancio acumulado, "
            f"{'' if a.heat.runs else 'calor, '}mal sueño o un resfrío; si dura poco, no es pérdida de forma.")
    else:
        verdict, scale, text = "Por debajo de lo normal", 4, (
            "Estas semanas te cuesta bastante más que antes correr al mismo ritmo. Si además vienes con carga alta, "
            "es una señal clara para descansar unos días.")
    turn = _turn(a, d)
    if turn:
        text += " " + turn
    figures = f"Tendencia {fmt(t, 2, signed=True)} (va de −1 a +1)"
    if d.level is not None:
        figures += f" · avanzas {fmt(d.level, 2)} m por latido"
        before = a.day(d.date - timedelta(days=42))
        if before and before.level:
            figures += f" ({fmt((d.level / before.level - 1) * 100, 1, signed=True)}% vs hace 6 semanas)"
    return Answer("correr", Q_RUNNING, verdict, text, figures, scale)


def _hours(h: float) -> str:
    hours, minutes = divmod(round(h * 60), 60)
    return f"{hours} h {minutes:02d}"


def sleep(debt: insights.SleepDebt) -> Answer:
    """Tu sueño de la semana, para la pestaña Recuperación. Es información de fondo: no cambia el consejo de hoy."""
    text = f"Duermes {_hours(debt.slept_h)} por noche y Garmin estima que necesitas {_hours(debt.need_h)}."
    if debt.month_h is not None:
        diff = debt.missing_h - debt.month_h
        month = (f"te faltaron {shortage(debt.month_h)} por noche" if debt.month_h >= insights.SLEEP_FINE_H
                 else "no te faltó casi nada")
        text += (f" En tus últimas 4 semanas {month}: "
                 + ("vas parecido." if abs(diff) < SAME_SLEEP_H else "esta va peor." if diff > 0 else "esta va mejor."))
    if debt.missing_h < insights.SLEEP_FINE_H:
        return Answer("sueno", Q_SLEEP, "Casi nada", text, "", None)
    text += " No hace falta llegar a esa meta de golpe: acostarte 30 minutos antes ya suma"
    text += f" (sueles dormirte cerca de {_bedtime(debt.bed_h)})." if debt.bed_h is not None else "."
    return Answer("sueno", Q_SLEEP, f"{shortage(debt.missing_h)} por noche", text, "", None)


def _strength(a: Analysis, d: Day, who: insights.Focus) -> Answer:
    """Con Hevy, si tus ejercicios van subiendo; solo con el reloj, cada cuánto entrenas fuerza."""
    if not a.gym:
        return _strength_by_watch(a, d)
    trend = progresion.strength(a.gym, d.date, a.same_gear)
    last = date.fromisoformat(a.gym[-1].date)
    if trend is None:
        if (d.date - last).days > progresion.STRENGTH_RECENT:
            return Answer("fuerza", Q_STRENGTH, "Sin datos recientes",
                          f"Lo último que llegó de Hevy es del {fmt_short(last, d.date)}. Cuando anotes o importes tus "
                          "entrenamientos nuevos, aquí verás si tus pesos van subiendo.", "", None)
        return Answer("fuerza", Q_STRENGTH, "Falta historial",
                      "Para saberlo hacen falta al menos 3 ejercicios repetidos 3 veces o más en la misma rutina, "
                      "durante un par de semanas. Sigue anotando tus series en Hevy.", "", None)
    change = trend.change
    step = progresion.STRENGTH_STEP
    if change >= step:
        verdict, scale = ("Sí, más fuerte", 0) if change >= 2 * step else ("Sí, un poco más", 1)
        text = "Estas semanas mueves más que antes: tu entrenamiento está funcionando."
    elif change > -step:
        verdict, scale = "Estable", 2
        text = ("Tus pesos se mantienen. Para volver a subir, suma una repetición por serie o una serie más en los "
                "músculos que hacen menos de 10 por semana.")
    else:
        verdict, scale = ("Un poco menos", 3) if change > -3 * step else ("Menos que antes", 4)
        text = ("Estas semanas mueves menos que antes. Suele pasar con cansancio acumulado, poco sueño, comer poco o "
                "después de una pausa.")
    total = len(trend.lifts)
    text += f" De tus {total} ejercicios con historial, {trend.up} {'sube' if trend.up == 1 else 'suben'}"
    text += f" y {trend.down} {'baja' if trend.down == 1 else 'bajan'}." if trend.down else "."
    figures = f"Fuerza estimada {fmt(change, 1, signed=True)}% en 6 semanas"
    top, low = (trend.solid[0], trend.solid[-1]) if trend.solid else (("", 0.0), ("", 0.0))
    if top[1] >= progresion.STRENGTH_STEP:
        figures += f" · el que más sube: {top[0]} ({fmt(top[1], 0, signed=True)}%)"
    if low[1] <= -progresion.STRENGTH_STEP:
        figures += f" · el que más baja: {low[0]} ({fmt(low[1], 0, signed=True)}%)"
    return Answer("fuerza", Q_STRENGTH, verdict, text, figures, scale, tab="gimnasio")


def _muscles(a: Analysis, *, easy: bool = False) -> Answer | None:
    """Los grupos musculares que más lo necesitan hoy (o mañana, si hoy ya entrenaste). Nunca una rutina.

    ``easy``: el resto del resumen pide suave o descanso, y esto no puede decir lo contrario."""
    found = musculos.advice(a)
    if found is None or found.pause:
        return None
    question = Q_MUSCLES.format(when="mañana" if found.tomorrow else "hoy")
    top = found.now[:musculos.TOP]
    if not top:
        resting = bool(found.waiting)
        return Answer("musculos", question, "Ninguno con apuro",
                      ("Los que no están al día todavía se recuperan. " if resting else "Todos llegaron a su meta de la "
                       "semana. ") + "Es buen momento para descansar o hacer algo suave.", "", 2, tab="gimnasio")
    short = [m for m in top if round(m.usual) < m.target]
    one = len(top) == 1
    text = (f"{'Es el que' if one else 'Son los que'} más series {'necesita' if one else 'necesitan'} esta semana y ya "
            f"{'descansó' if one else 'descansaron'}."
            + (f" {musculos.names(m.label for m in short)} suele{'n' if len(short) > 1 or short[0].key in gym.PLURAL else ''} "
               "quedar bajo la meta." if short and len(short) < len(top) else "")
            + (f" {musculos.EASY}" if easy and not found.tomorrow else " La rutina la eliges tú."))
    figures = "Series en 7 días: " + " · ".join(f"{m.label.lower()} {fmt(m.week, 0)} de {m.target}" for m in top)
    return Answer("musculos", question, musculos.names(m.label for m in top), text,
                  figures, 2 if easy and not found.tomorrow else 1, tab="gimnasio")


def _strength_by_watch(a: Analysis, d: Day) -> Answer:
    def per_week(start: int, days: int) -> float:
        first, last = d.date - timedelta(days=start + days - 1), d.date - timedelta(days=start)
        return sum(1 for x in a.activities
                   if insights.is_strength(x) and first.isoformat() <= x.date <= last.isoformat()) / (days / 7)

    def number(value: float) -> str:
        return fmt(value, 0 if round(value, 1) == round(value) else 1)

    now, before = per_week(0, 42), per_week(42, 56)
    if not now:
        return Answer("fuerza", Q_SESSIONS, "Ninguna sesión en 6 semanas",
                      f"Las 8 semanas anteriores hacías {number(before)} por semana.", "", None, tab="gimnasio")
    text = "Es tu promedio de las últimas 6 semanas"
    if before:
        change = now - before
        text += (f", {'más' if change > 0 else 'menos'} que antes: " if abs(change) >= 0.5 else ", parecido a lo de antes: ")
        text += f"las 8 semanas anteriores hacías {number(before)}"
    return Answer("fuerza", Q_SESSIONS, f"{number(now)} {'sesión' if now == 1 else 'sesiones'} por semana", f"{text}.", "", None,
                  tab="gimnasio")


def _body(d: Day, night: dict[str, senales.Signal], usual_short: bool) -> str:
    """Cómo amaneció tu cuerpo cuando no hay nada que avisar. Una VFC de anoche atípica se nombra, hacia el lado que sea."""
    ready = "puedes entrenar como siempre." if usual_short else "tu cuerpo está listo para entrenar."
    hrv, rhr = night.get("hrv"), night.get("resting_hr")
    if hrv is None or not hrv.beyond:
        return f"Tu VFC y tu pulso en reposo están dentro de lo normal para ti: {ready}"
    said = (f"Tu VFC de anoche fue un valor atípico: {hrv.text(hrv.value)} ms, más {'alta' if hrv.beyond > 0 else 'baja'} que lo "
            f"normal en ti ({hrv.band}).")
    if hrv.beyond < 0:
        return (f"{said} Una noche baja suelta no cambia el plan: cuenta más tu promedio de 7 días, que sigue en tu rango.")
    if d.fatigue in HIGH_LOAD:
        return (f"{said} Suele ser descanso, pero con tanta carga encima no siempre lo es: guíate por cómo te sientes.")
    if rhr is not None and rhr.beyond < 0:
        return f"{said} Tu pulso en reposo también está más bajo que de costumbre. Las dos cosas suelen ser buena señal: {ready}"
    return f"{said} Suele ser buena señal: {ready}"


def _recovery(rec: insights.Recovery, d: Day, night: dict[str, senales.Signal] | None = None,
              why: causas.Why | None = None) -> Answer:
    night = night or {}
    cause = f" Una posible causa: {why.seen[0]}." if why and why.seen else ""
    note = f"{why.seen[0].split('. ')[0][:1].upper()}{why.seen[0].split('. ')[0][1:]}." if why and why.seen else ""
    parts = []
    if rec.hrv is not None:
        odd = f" ({night['hrv'].state.lower()})" if "hrv" in night and night["hrv"].beyond else ""
        parts.append(f"VFC anoche {fmt(rec.hrv, 0)} ms{odd}")
    if rec.hrv_week is not None:
        band = (f" (tu rango: {fmt(rec.hrv_low, 0)}–{fmt(rec.hrv_high, 0)})"
                if rec.hrv_low is not None and rec.hrv_high is not None else "")
        parts.append(f"promedio de VFC en 7 días {fmt(rec.hrv_week, 0)} ms{band}")
    if rec.rhr is not None:
        parts.append(f"reposo {fmt(rec.rhr, 0)} lpm" + (f" (normal {fmt(rec.rhr_usual, 0)})" if rec.rhr_usual else ""))
    if rec.sleep_h is not None:
        parts.append(f"sueño {_hours(rec.sleep_h)}")
        if rec.sleep_week_h is not None:
            parts.append(f"{_hours(rec.sleep_week_h)} de promedio en 7 días")
    for key, name, unit in (("breath", "respiración de noche", ""), ("skin_temp", "temperatura de la piel", " °C")):
        if key in night and night[key].beyond:  # lo normal está en Recuperación: aquí, solo si se salió de lo tuyo
            parts.append(f"{name} {night[key].text(night[key].value)}{unit} ({night[key].state.lower()})")
    figures = " · ".join(parts)
    if rec.day != d.date:
        figures += f" · datos del {fmt_short(rec.day, d.date)}"
    if rec.level == "bien":
        usual_short = _usual_short_night(d, rec)
        slept = ""
        if _last_night(d, rec):
            score = (f", con {rec.sleep_score:.0f} puntos de 100 (noche {insights.night_label(rec.sleep_score)})"
                     if rec.good_night and rec.sleep_score is not None else ", parecido a lo tuyo" if usual_short else "")
            slept = f"Dormiste {_hours(rec.sleep_h or 0)}{score}. "
        return Answer("recuperacion", Q_RECOVERY, "Sí, lo normal en ti" if usual_short else "Sí, bien recuperado",
                      slept + _body(d, night, usual_short), figures, RECOVERY_SCALE["bien"])
    if rec.level == "atencion":
        return Answer("recuperacion", Q_RECOVERY, "A medias",
                      f"Ojo: {_join(rec.flags)}.{cause} Puedes entrenar, pero escucha a tu cuerpo y no fuerces si te cuesta.",
                      figures, RECOVERY_SCALE["atencion"], note=note)
    return Answer("recuperacion", Q_RECOVERY, "Poco recuperado",
                  f"{_join(rec.flags)[:1].upper()}{_join(rec.flags)[1:]}.{cause} Tu cuerpo todavía está asimilando: hoy descanso o algo muy suave. "
                  "Si te sientes enfermo o dura varios días, para.", figures, RECOVERY_SCALE["baja"], note=note)


def _distance(a: Analysis, d: Day) -> Answer | None:
    limit = insights.run_limit(a)
    if limit is None:
        return None
    last_spike = next((s for s in sorted(insights.spikes(a).values(), key=lambda s: s.date, reverse=True)
                       if s.level and (d.date - date.fromisoformat(s.date)).days <= 3), None)
    text = (f"Tu salida más larga del último mes fue de {fmt(limit.longest_km)} km "
            f"({fmt_short(date.fromisoformat(limit.longest_date), d.date)}). Pasarla en más de un 10% de una sola "
            "vez se asocia a más lesiones. Para ir más lejos, súbelo de a poco, semana a semana.")
    if last_spike:
        text = (f"Tu salida del {fmt_short(date.fromisoformat(last_spike.date), d.date)} fue un "
                f"{fmt(last_spike.pct, 0)}% más larga que tu máximo del mes anterior: date unos días suaves para "
                "asimilarla. ") + text
    return Answer("distancia", Q_DISTANCE, f"Hasta {fmt(limit.limit_km)} km", text,
                  f"Máximo de los últimos 30 días: {fmt(limit.longest_km)} km · +10% = {fmt(limit.limit_km)} km", None)


def _race(a: Analysis, d: Day, races_hint: str) -> Answer:
    upcoming = sorted(
        (date.fromisoformat(day), name) for day, name, _ in a.races if date.fromisoformat(day) >= d.date
    )
    if not upcoming:
        return Answer("carrera", Q_RACE, "Sin carrera próxima",
                      f"Si tienes una carrera en el calendario, márcala {races_hint}: aquí verás cuántos días faltan "
                      "y cómo llegar con las piernas descansadas.", "", None)
    when, name = upcoming[0]
    left = (when - d.date).days
    verdict = "¡Es hoy!" if left == 0 else (f"Falta {left} día" if left == 1 else f"Faltan {left} días")
    plan = insights.taper(a)
    if a.race_plan and left > 0:
        text = "Tu plan te lleva hasta ese día, semana a semana."
        return Answer("carrera", Q_RACE, verdict, text, f"{name} · {fmt_short(when, d.date)}", None, tab="correr")
    if left == 0:
        text = "Hoy es tu carrera: calienta bien, parte a un ritmo que puedas sostener y disfrútala."
    elif plan is not None:
        arrive = f"Frescura {fmt(plan.tapered.tsb, signed=True)}, {states.LABELS[plan.tapered.state].lower()}"
        same = f"{fmt(plan.same.tsb, signed=True)}, {states.LABELS[plan.same.state].lower()}"
        if d.date < plan.start:
            text = (f"Sigue con tu entrenamiento hasta el {fmt_short(plan.start, d.date)}. Desde ahí, puesta a punto: "
                    "esa semana entrena cerca del 65% de lo habitual y la última cerca del 35%, con los mismos días de "
                    f"entrenamiento y algún tramo rápido corto. Así llegarías con {arrive}; sin bajar, con {same}.")
        else:
            share = 65 if (when - d.date).days > 7 else 35
            text = (f"Estás en la puesta a punto: esta semana entrena cerca del {share}% de lo habitual, sin dejar los "
                    f"tramos rápidos cortos. Así llegarías con {arrive}.")
    elif left <= 7:
        text = ("Semana de llegada: entrena poco y suave, con algún tramo corto a ritmo de carrera. La meta es llegar "
                f"con la Frescura en positivo, entre +5 y +25; hoy está en {fmt(d.tsb, signed=True)}.")
    elif left <= 21:
        text = ("Haz ahora tus últimos entrenamientos exigentes y empieza a bajar la carga unos 7 a 10 días antes, "
                "para llegar con la Frescura en positivo.")
    else:
        text = "Todavía es tiempo de construir. Deja la bajada de carga para las últimas 1 o 2 semanas."
    return Answer("carrera", Q_RACE, verdict, text, f"{name} · {fmt_short(when, d.date)}", None, tab="correr")


def _summary(d: Day, trend: float | None, warming_up: bool, rec: insights.Recovery | None = None) -> str:
    """Una frase que junta el cansancio de hoy con cómo dormiste y cómo vienes corriendo (``trend`` None = sin datos)."""
    flags = _join(rec.flags) if rec is not None and rec.flags else ""
    slept = " y anoche dormiste bien" if rec is not None and _last_night(d, rec) and rec.good_night else ""
    if _hold_back(d, rec):
        text = "Tu carga está bien, pero tu cuerpo amaneció sin recuperarse: hoy prioriza descansar y dormir bien."
    elif _bad_night(d, rec) and _careful(d, rec):
        text = (f"Por lo que has entrenado podrías exigirte, pero {flags}. Entrena normal y, si te cuesta "
                "más de la cuenta, baja la intensidad: después de una mala noche se rinde menos.")
    elif _careful(d, rec):
        text = (f"Por lo que has entrenado podrías exigirte, pero {flags}: entrena normal y no fuerces si "
                "te cuesta.")
    elif d.fatigue in HIGH_LOAD and rec is not None and rec.level == "baja":
        text = "Carga alta y poca recuperación: descansa hoy y retoma cuando tu VFC vuelva a su rango."
    elif d.fatigue in HIGH_LOAD and trend is not None and trend <= -0.1:
        text = "Tu cuerpo acumula cansancio y se nota al correr: prioriza descansar y dormir bien unos días."
    elif d.fatigue in HIGH_LOAD and trend is not None:
        text = "Vienes con carga alta, pero tu eficiencia aguanta: estás asimilando bien el entrenamiento."
    elif d.fatigue in HIGH_LOAD:
        text = "Vienes con carga alta: equilibra con días suaves."
    elif d.fatigue in FRESH and _usual_short_night(d, rec):
        text = "El entrenamiento no te pesa y amaneciste como siempre: haz tu sesión normal."
    elif d.fatigue in FRESH and trend is not None and trend >= 0.1:
        text = "El entrenamiento no te pesa y estás corriendo mejor: buen momento para exigirte o competir."
    elif d.fatigue in FRESH:
        text = f"El entrenamiento no te pesa{slept}: aprovecha para una sesión de calidad."
    else:
        text = f"Tu entrenamiento está en equilibrio{slept}: sigue con tu plan."
    if d.fatigue in FRESH and not _last_night(d, rec) and not _hold_back(d, rec):
        text += " Falta el dato de tu sueño de anoche: si dormiste poco, tómatelo con más calma."
    if warming_up:
        text += " Pulsar todavía te está conociendo: con menos de 6 semanas de datos, estos números son aproximados."
    return text


def _odd_answer(x: Answer, d: Day, rec: insights.Recovery | None) -> Answer:
    """Con varias señales fuera de lo tuyo, ninguna respuesta puede decir que estás listo para exigirte."""
    if x.key == "hoy" and d.fatigue not in HIGH_LOAD:
        return replace(x, text="Por tu carga podrías exigirte, pero varias señales de tu cuerpo cambiaron a la vez: hoy mejor "
                               "algo suave.")
    if x.key == "recuperacion" and rec is not None and rec.level != "baja":
        return replace(x, verdict="No del todo", scale=RECOVERY_SCALE["baja"],
                       text="Varias señales se salieron de lo tuyo a la vez. Mira el aviso de arriba: hoy ve suave.")
    return x


def read(a: Analysis, *, races_hint: str = "con el botón «Carreras»") -> Reading:
    """El resumen de hoy: un titular, una frase y unas pocas respuestas, según lo que entrenas."""
    d = a.today
    warming_up = d.date < a.warmup_until
    rec = insights.recovery(a)
    who = insights.focus(a)
    answers = [_today(a, d, rec, who)]
    why = causas.why(a, rec)
    if rec is not None:
        answers.append(replace(_recovery(rec, d, senales.night(a, rec.day), why), tab="recuperacion"))
    odd = senales.alert(a)
    easy = odd is not None or d.fatigue in HIGH_LOAD or (rec is not None and rec.level == "baja")
    if who.lifter and a.gym and (muscles := _muscles(a, easy=easy)) is not None:
        answers.append(muscles)
    answers.append(_training(a, d))
    strength = [_strength(a, d, who)] if who.lifter else []
    running = []
    if who.runner:
        running = [replace(x, tab="correr") for x in (_running(a, d), _distance(a, d)) if x is not None]
    answers += strength + running if who.strength_first else running + strength
    if who.runner or any(date.fromisoformat(day) >= d.date for day, _, _ in a.races):
        answers.append(_race(a, d, races_hint))
    headline, scale = _headline(d, rec)
    summary = _summary(d, None if stale_runs(a) or not who.runner else d.trend, warming_up, rec)
    if odd is not None:
        answers = [_odd_answer(x, d, rec) for x in answers]
        if d.fatigue not in HIGH_LOAD:  # con carga alta el titular ya pide suave o descanso
            headline, scale = "Hoy, mejor suave", RECOVERY_SCALE["baja"]
            summary = "Varias señales de tu cuerpo cambiaron a la vez: hoy prioriza descansar y dormir bien."
    return Reading(
        day=d.date,
        headline=headline,
        summary=summary,
        answers=tuple(answers),
        warming_up=warming_up,
        scale=scale,
        odd=odd,
        why=causas.find(a, odd.day, {s.key for s in odd.out}, ()) if odd is not None else why,
    )
