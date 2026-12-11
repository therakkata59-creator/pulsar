# Escrito por Matías Hernán
"""Tu día en palabras simples: qué dicen tus números y qué hacer con ellos.

Son reglas generales del entrenamiento de resistencia y de estudios publicados (ver insights.py),
no consejo médico. Todo sale del análisis: no consulta nada nuevo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from . import insights, states
from .analysis import Analysis, Day
from .formats import fmt, fmt_short

HIGH_LOAD = frozenset({"cargado", "sobrecarga"})
FRESH = frozenset({"fresco", "muy_fresco"})
LONG_HIGH_LOAD_DAYS = 10  # días seguidos con carga alta que ya merecen un aviso
LOOKBACK_DAYS = 21  # ventana para ver si la eficiencia viene repuntando o cayendo
TURN = 0.15  # cambio de la tendencia fI que cuenta como "viene repuntando"
STALE_RUN_DAYS = 21  # sin carreras medibles en este plazo, la tendencia fI ya no dice nada

# Posición en la escala divergente de los gráficos: 0 = azul intenso ... 4 = rojo intenso.
FATIGUE_SCALE = {"muy_fresco": 0, "fresco": 1, "neutral": 2, "cargado": 3, "sobrecarga": 4}
PHASE_SCALE = {"construccion_fuerte": 0, "construccion": 1, "mantenimiento": 2, "descarga": 3, "desentrenamiento": 4}

Q_TODAY = "¿Cómo estoy hoy?"
Q_TRAINING = "¿Cómo va mi entrenamiento?"
Q_RUNNING = "¿Estoy corriendo mejor?"
Q_RACE = "¿Cómo llego a mi carrera?"
Q_RECOVERY = "¿Recuperaste bien?"
Q_DISTANCE = "¿Cuánto puedo correr?"
RECOVERY_SCALE = {"bien": 1, "atencion": 2, "baja": 3}

# estado de fatiga -> (titular: qué hacer hoy, veredicto: cómo estás, explicación)
TODAY = {
    "muy_fresco": (
        "Día ideal para exigirte o competir", "Mucha energía",
        "Llevas días entrenando menos de lo habitual, así que tu cuerpo está muy recuperado. Ideal si compites "
        "estos días; si no, ya puedes volver a entrenar fuerte.",
    ),
    "fresco": (
        "Buen día para exigirte", "Con energía",
        "Tu cuerpo está recuperado. Buen día para series, un fondo largo o una competencia.",
    ),
    "neutral": (
        "Puedes entrenar normal", "En equilibrio",
        "Tu cansancio y tu forma física están parejos. Puedes hacer tu entrenamiento de siempre, incluida una "
        "sesión exigente si te toca.",
    ),
    "cargado": (
        "Hoy toca suave", "Carga alta",
        "Vienes de días de mucho entrenamiento: tu cansancio supera a tu forma física. Es normal en un bloque de "
        "entrenamiento, pero hoy no es día de series ni de fondo largo. Mejor descanso o un trote suave, a un ritmo "
        "en que puedas conversar.",
    ),
    "sobrecarga": (
        "Hoy, descanso", "Sobrecarga",
        "Tu cansancio está muy por encima de tu forma física. Descansa o haz algo muy suave, como caminar. Seguir así "
        "varios días aumenta el riesgo de lesionarte o de enfermarte.",
    ),
}


@dataclass(frozen=True)
class Answer:
    """Una respuesta del resumen: la pregunta, el veredicto corto y qué significa."""

    key: str  # "hoy", "recuperacion", "entrenamiento", "correr", "distancia" o "carrera"
    question: str
    verdict: str
    text: str
    figures: str  # los números detrás del veredicto, en chico ("" si no hay)
    scale: int | None  # color en la escala divergente de los gráficos; None = sin color


@dataclass(frozen=True)
class Reading:
    day: date
    headline: str
    summary: str
    answers: tuple[Answer, ...]
    warming_up: bool  # menos de 6 semanas de datos: los números son aproximados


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


def _today(a: Analysis, d: Day, rec: insights.Recovery | None = None) -> Answer:
    _, verdict, text = TODAY[d.fatigue]
    streak = high_load_streak(a)
    if streak >= LONG_HIGH_LOAD_DAYS:
        text += f" Ya llevas {streak} días seguidos así: planifica 2 o 3 días tranquilos pronto."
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
                     f"Tu forma física bajó {change} en una semana. Está bien si es una semana de descanso o la previa "
                     "de una carrera; si no, retoma de a poco."),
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
            "calor, mal sueño o un resfrío; si dura poco, no es pérdida de forma.")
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


def _join(parts: tuple[str, ...]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " y " + parts[-1]


def _hours(h: float) -> str:
    hours, minutes = divmod(round(h * 60), 60)
    return f"{hours} h {minutes:02d}"


def _recovery(rec: insights.Recovery, d: Day) -> Answer:
    parts = []
    if rec.hrv_week is not None:
        band = (f" (tu rango: {fmt(rec.hrv_low, 0)}–{fmt(rec.hrv_high, 0)})"
                if rec.hrv_low is not None and rec.hrv_high is not None else "")
        parts.append(f"VFC 7 días {fmt(rec.hrv_week, 0)} ms{band}")
    if rec.rhr is not None:
        parts.append(f"reposo {fmt(rec.rhr, 0)} lpm" + (f" (normal {fmt(rec.rhr_usual, 0)})" if rec.rhr_usual else ""))
    if rec.sleep_h is not None:
        parts.append(f"sueño {_hours(rec.sleep_h)}")
    figures = " · ".join(parts)
    if rec.day != d.date:
        figures += f" · datos del {fmt_short(rec.day, d.date)}"
    if rec.level == "bien":
        return Answer("recuperacion", Q_RECOVERY, "Sí, bien recuperado",
                      "Tu VFC, tu pulso en reposo y tu sueño están dentro de lo normal para ti: tu cuerpo está listo "
                      "para entrenar.", figures, RECOVERY_SCALE["bien"])
    if rec.level == "atencion":
        return Answer("recuperacion", Q_RECOVERY, "A medias",
                      f"Ojo: {_join(rec.flags)}. Puedes entrenar, pero escucha a tu cuerpo y no fuerces si te cuesta.",
                      figures, RECOVERY_SCALE["atencion"])
    return Answer("recuperacion", Q_RECOVERY, "Poco recuperado",
                  f"{_join(rec.flags).capitalize()}. Tu cuerpo todavía está asimilando: hoy descanso o algo muy suave. "
                  "Si te sientes enfermo o dura varios días, para.", figures, RECOVERY_SCALE["baja"])


def _distance(a: Analysis, d: Day) -> Answer | None:
    limit = insights.run_limit(a)
    if limit is None:
        return None
    last_spike = next((s for s in sorted(insights.spikes(a).values(), key=lambda s: s.date, reverse=True)
                       if s.level and (d.date - date.fromisoformat(s.date)).days <= 3), None)
    text = (f"Tu salida más larga del último mes fue de {fmt(limit.longest_km)} km "
            f"({fmt_short(date.fromisoformat(limit.longest_date), d.date)}). Correr más de un 10% por sobre eso en una "
            "sola salida se asoció a más lesiones en un estudio con más de 5.000 corredores. Para ir más lejos, súbelo "
            "de a poco, semana a semana.")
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
                      "y cómo llegar con energía.", "", None)
    when, name = upcoming[0]
    left = (when - d.date).days
    verdict = "¡Es hoy!" if left == 0 else (f"Falta {left} día" if left == 1 else f"Faltan {left} días")
    plan = insights.taper(a)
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
    return Answer("carrera", Q_RACE, verdict, text, f"{name} · {fmt_short(when, d.date)}", None)


def _summary(d: Day, trend: float | None, warming_up: bool, rec: insights.Recovery | None = None) -> str:
    """Una frase que junta el cansancio de hoy con cómo vienes corriendo (``trend`` None = sin datos recientes)."""
    if _hold_back(d, rec):
        text = "Tu carga está bien, pero tu cuerpo amaneció sin recuperarse: hoy prioriza descansar y dormir bien."
    elif d.fatigue in HIGH_LOAD and rec is not None and rec.level == "baja":
        text = "Carga alta y poca recuperación: descansa hoy y retoma cuando tu VFC vuelva a su rango."
    elif d.fatigue in HIGH_LOAD and trend is not None and trend <= -0.1:
        text = "Tu cuerpo acumula cansancio y se nota al correr: prioriza descansar y dormir bien unos días."
    elif d.fatigue in HIGH_LOAD and trend is not None:
        text = "Vienes con carga alta, pero tu eficiencia aguanta: estás asimilando bien el entrenamiento."
    elif d.fatigue in HIGH_LOAD:
        text = "Vienes con carga alta: equilibra con días suaves."
    elif d.fatigue in FRESH and trend is not None and trend >= 0.1:
        text = "Con energía y corriendo mejor: buen momento para exigirte o competir."
    elif d.fatigue in FRESH:
        text = "Tu cuerpo está recuperado: aprovecha para un entrenamiento de calidad."
    else:
        text = "Todo en equilibrio: sigue con tu plan."
    if warming_up:
        text += " Pulsar todavía te está conociendo: con menos de 6 semanas de datos, estos números son aproximados."
    return text


def read(a: Analysis, *, races_hint: str = "con el botón «Carreras»") -> Reading:
    """El resumen de hoy: un titular, una frase y cuatro respuestas simples."""
    d = a.today
    warming_up = d.date < a.warmup_until
    rec = insights.recovery(a)
    answers = [_today(a, d, rec)]
    if rec is not None:
        answers.append(_recovery(rec, d))
    answers += [_training(a, d), _running(a, d)]
    distance = _distance(a, d)
    if distance is not None:
        answers.append(distance)
    answers.append(_race(a, d, races_hint))
    return Reading(
        day=d.date,
        headline="Hoy, mejor suave" if _hold_back(d, rec) else TODAY[d.fatigue][0],
        summary=_summary(d, None if stale_runs(a) else d.trend, warming_up, rec),
        answers=tuple(answers),
        warming_up=warming_up,
    )
