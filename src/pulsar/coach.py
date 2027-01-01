# Escrito por Matías Hernán
"""Tu día en palabras simples: qué dicen tus números y qué hacer con ellos.

Son reglas generales del entrenamiento de resistencia y de estudios publicados (ver insights.py),
no consejo médico. Todo sale del análisis: no consulta nada nuevo.

Tu carga se lee contra lo que Pulsar te pidió (``asked``): con un plan de carrera o tus rutinas en marcha, venir cargado es parte del plan y nunca un
motivo para no hacerlo; y si tu forma baja en tu semana suave o en la puesta a punto, es porque tocaba.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from statistics import mean

from . import ajustes, avance, carrera, causas, gym, insights, musculos, progresion, resfrio, senales, states
from .analysis import Analysis, Day
from .formats import clock_words as _bedtime
from .formats import duration as shortage
from .formats import fmt, fmt_short
from .formats import join_words as _join
from .memoria import once

HIGH_LOAD = frozenset({"cargado", "sobrecarga"})
FRESH = frozenset({"fresco", "muy_fresco"})
LONG_HIGH_LOAD_DAYS = 10  # días seguidos con carga alta que ya merecen un aviso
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
SESSION_WEEKS = 5  # las semanas completas de ese promedio: con la de ahora son las 6 que se dibujan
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
        "Tu cansancio está muy por encima de tu forma física. Descansa o haz algo muy suave, como caminar. Uno o dos días así son "
        "normales; si sigue, el cansancio tapa lo que vas ganando.",
    ),
}
READY = "Puedes entrenar, con algo de cansancio"  # vienes cargado, pero sigues tu plan o tus rutinas
CALMER = "Buen día para entrenar"  # estás fresco, pero no es el día de exigirte más
NO_MORE = "Sigue tu plan, sin sumar nada"  # muy cansado, por la carga que pide tu plan de carrera

# Lo mismo para quien sobre todo hace fuerza: cambia solo la explicación.
TODAY_LIFTER = {
    "fresco": "Ya asimilaste lo que entrenaste estos días: puedes buscar una repetición o un poco más de peso. Esto mira "
              "solo lo que entrenas, no cómo dormiste.",
    "cargado": "Vienes de días de mucho entrenamiento: tu cansancio supera a tu forma física. Es normal en un bloque de "
               "entrenamiento, pero hoy no es día de buscar marcas. Mejor descanso o una sesión corta, con menos series.",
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
    cause: str = ""  # la frase completa de esa causa, tal como va en ``text``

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


@dataclass(frozen=True)
class Asked:
    """Lo que Pulsar te pide en estos días: contra eso se lee tu carga."""

    race: bool = False  # tienes un plan de carrera en marcha
    big_day: bool = False  # hoy es la carrera
    gym: bool = False  # tienes rutinas, y Pulsar te dice cuánto hacer en cada una
    extra: str = ""  # «corriste 49 km en dos semanas y tu plan pedía 41», si hiciste de más
    calm: date | None = None  # cuándo parte la próxima semana suave de tu plan de carrera
    lighter: str = ""  # por qué tocaba bajar en los últimos 7 días; "" si no tocaba
    deload: bool = False  # es tu semana de descarga en el gimnasio
    behind: bool | None = None  # corriste menos de lo que pedía tu plan en estas dos semanas; None: tu plan recién parte
    goes_on: bool = False  # tu VFC sigue baja, pero el plan ya no la toma como motivo para aflojar hoy
    raced: tuple[date, date] | None = None  # (el día de tu última carrera, hasta cuándo te recuperas de ella)

    @property
    def plan(self) -> bool:
        return self.race or self.gym


AS_PLANNED = "Es lo que trae tu plan en estas semanas."
LIGHT = {"suave": "tu semana suave: ahí tu cuerpo asimila lo entrenado.", "puesta": "la puesta a punto: así llegas con las piernas descansadas.",
         "carrera": "la puesta a punto: así llegas con las piernas descansadas.", "descarga": "tu semana de descarga: ahí tu cuerpo asimila lo entrenado."}
SICK = "Te estabas recuperando: eso era lo primero."
AFTER = "Recupérate de tu carrera"


@once()
def asked(a: Analysis) -> Asked:
    """Lo que te piden tu plan de carrera y tus rutinas hoy y en los últimos 7 días."""
    today, week = a.today.date, [a.today.date - timedelta(days=k) for k in range(7)]
    deloads, plan = avance.deload_weeks(a.program, today), carrera.load(a)
    if plan is not None and not plan.start <= today <= plan.goal.date:
        plan = None
    raced = carrera.raced(a) if plan is None or today == plan.goal.date else None  # con un plan en marcha, esos días ya vienen suaves

    def light(day: date) -> str:
        """Por qué esa semana iba más liviana a propósito."""
        n = plan.week_of(day) if plan else 0
        phase = plan.phases[n - 1] if plan and 1 <= n <= plan.weeks else ""
        return phase if phase in LIGHT else "descarga" if insights.monday(day) in deloads else ""

    sick = resfrio.between(a.ache, week[-1], today) or bool(
        plan and plan.unwell and plan.unwell["desde"] <= today.isoformat() and week[-1].isoformat() <= plan.unwell["hasta"])
    seen = ajustes.follow(plan, a) if plan else []
    kept = ajustes.kept(plan, a, seen) if plan else None
    found = next(((d, x) for d in week if (x := light(d))), None)
    lighter = (SICK if sick else f"{'Es' if insights.monday(found[0]) == insights.monday(today) else 'Vienes de'} {LIGHT[found[1]]}" if found else
               AS_PLANNED if kept else "Vienes de tu carrera: bajar estos días es parte de recuperarte." if raced else "")
    ahead = (insights.monday(today) + timedelta(weeks=k) for k in range(1, plan.weeks if plan else 1))
    return Asked(race=plan is not None, big_day=plan is not None and today == plan.goal.date, gym=bool(a.gym) and insights.focus(a).lifter,
                 extra=ajustes.over(plan, a, seen) if plan else "", calm=next((d for d in ahead if light(d)), None), lighter=lighter,
                 deload=insights.monday(today) in deloads, behind=None if kept is None else not kept,
                 goes_on=plan is not None and ajustes.goes_on(plan, a, seen), raced=raced)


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


def _can(d: Day, ask: Asked) -> bool:
    """¿Tu carga te deja entrenar normal? Venir cargado es lo esperable en un bloque de entrenamiento: si sigues un plan, no es motivo para saltárselo."""
    return d.fatigue not in HIGH_LOAD or ask.race or (d.fatigue == "cargado" and ask.gym)


def _pushes(d: Day, ask: Asked) -> bool:
    """¿Estás descansado y además puedes elegir cuánto exigirte? Con un plan de carrera, o en tu semana de descarga, eso ya está decidido."""
    return d.fatigue in FRESH and not ask.deload and (not ask.race or ask.big_day)


def _hold_back(d: Day, rec: insights.Recovery | None, ask: Asked = Asked()) -> bool:
    """Tu carga dice que puedes exigirte, pero tu cuerpo amaneció sin recuperarse."""
    return rec is not None and rec.level == "baja" and _can(d, ask) and not ask.goes_on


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


def _careful(d: Day, rec: insights.Recovery | None, ask: Asked = Asked()) -> bool:
    """Tu carga dice que puedes exigirte, pero anoche hubo una señal (casi siempre, poco sueño)."""
    return rec is not None and rec.day == d.date and (rec.level == "atencion" or (rec.level == "baja" and ask.goes_on)) and _can(d, ask)


def _headline(d: Day, rec: insights.Recovery | None, ask: Asked = Asked()) -> tuple[str, int]:
    """Qué hacer hoy, juntando lo que entrenaste con cómo dormiste anoche, y su color."""
    if _hold_back(d, rec, ask):
        return "Hoy, mejor suave", RECOVERY_SCALE["baja"]
    if ask.raced:
        return AFTER, RECOVERY_SCALE["atencion"]
    if d.fatigue == "sobrecarga" and ask.race:
        return NO_MORE, FATIGUE_SCALE["cargado"]
    if _careful(d, rec, ask):
        bad = _bad_night(d, rec)
        return f"Puedes entrenar, pero dormiste {bad}" if bad else "Puedes entrenar, con calma", RECOVERY_SCALE["atencion"]
    if d.fatigue == "cargado" and ask.plan:
        return READY, RECOVERY_SCALE["atencion"]
    if d.fatigue in FRESH and (not _pushes(d, ask) or _usual_short_night(d, rec)):
        return CALMER, FATIGUE_SCALE["fresco"]
    return TODAY[d.fatigue][0], FATIGUE_SCALE[d.fatigue]


FIRST_SET = "Si la primera serie se siente pesada, quédate con el peso de la última vez."


def _loaded(d: Day, ask: Asked, streak: int) -> str:
    """Vienes cargado y sigues un plan o tus rutinas: qué significa, sin contradecir lo que te toca."""
    if d.fatigue == "cargado":
        text = "Vienes de días de mucho entrenamiento: tu cansancio supera a tu forma física. Es lo normal en un bloque de entrenamiento, y sigues dentro de tu franja. "
        text += ("Tu plan ya cuenta con eso: haz lo que toca. Si al calentar las piernas no responden, cámbialo por un trote suave."
                 + (f" En el gimnasio, {FIRST_SET[:1].lower()}{FIRST_SET[1:]}" if ask.gym else "") if ask.race else f"Haz tu rutina. {FIRST_SET}")
    elif ask.race:
        text = "Tu cansancio está muy por encima de tu forma física" + (
            f": {ask.extra}. Quédate con lo que trae tu plan, sin sumar nada." if ask.extra else
            ". Es la carga que pide tu plan en estas semanas: haz lo que toca, sin sumar nada. Si tu VFC o tu pulso en reposo empeoran, Pulsar te propone aflojar.")
        text += " En el gimnasio, repite los pesos de la última vez." if ask.gym else ""
    else:
        text = ("Tu cansancio está muy por encima de tu forma física. Descansa hoy; si entrenas, repite los pesos de la última vez, sin buscar más. Uno o dos días así "
                "son normales; si sigue, el cansancio tapa lo que vas ganando.")
    if streak < LONG_HIGH_LOAD_DAYS:
        return text
    if ask.race:
        return f"{text} Ya llevas {streak} días seguidos así{f'; tu próxima semana suave parte el {fmt_short(ask.calm, d.date)}' if ask.calm else ''}."
    return f"{text} Ya llevas {streak} días seguidos así: planifica 2 o 3 días tranquilos pronto."


def _today(a: Analysis, d: Day, rec: insights.Recovery | None, who: insights.Focus, ask: Asked = Asked()) -> Answer:
    _, verdict, text = TODAY[d.fatigue]
    if who.strength_first:
        text = TODAY_LIFTER.get(d.fatigue, text)
    streak = high_load_streak(a)
    if ask.raced:
        text = (f"Esto mira solo lo que entrenas: aunque {'sea lo normal después de competir' if d.fatigue in HIGH_LOAD else 'el entrenamiento ya no te pese'}, "
                f"tus piernas todavía se recuperan de la carrera del {fmt_short(ask.raced[0], d.date)}.")
    elif d.fatigue in HIGH_LOAD and ask.plan:
        text = _loaded(d, ask, streak)
    elif streak >= LONG_HIGH_LOAD_DAYS:
        text += f" Ya llevas {streak} días seguidos así: planifica 2 o 3 días tranquilos pronto."
    elif d.fatigue in FRESH and ask.deload:
        text = "Entrenaste menos a propósito, así que el entrenamiento casi no te pesa. Es tu semana de descarga: aunque te sientas con ganas, haz la rutina tal como viene."
    elif d.fatigue in FRESH and ask.race and not ask.big_day:
        text = "Ya asimilaste lo que entrenaste estos días. Haz lo que trae tu plan, sin sumar nada. Esto mira solo lo que entrenas, no cómo dormiste."
    if d.fatigue in FRESH and _careful(d, rec, ask) and not ask.raced:
        text = ("Estos días entrenaste menos que lo habitual, así que lo entrenado no te pesa. Eso no es lo mismo que tener "
                "energía: cómo dormiste está en «Cuerpo».")
    if _hold_back(d, rec, ask):
        text = (f"{'Vienes con carga y además' if d.fatigue in HIGH_LOAD else 'Por tu carga podrías exigirte, pero'} {_join(rec.flags)}: hoy mejor algo suave. Entrenar fuerte solo "
                "los días en que tu VFC está en su rango normal da mejores resultados.")
    figures = (f"Frescura {fmt(d.tsb, signed=True)} ({fmt(d.form, 0, signed=True)}% de tu Fitness) · "
               f"Fitness {fmt(d.ctl)} · Fatiga {fmt(d.atl)}")
    return Answer("hoy", Q_TODAY, verdict, text, figures, FATIGUE_SCALE[d.fatigue])


def _training(a: Analysis, d: Day, who: insights.Focus, ask: Asked = Asked()) -> Answer:
    if d.phase is None or d.ramp is None:
        return Answer("entrenamiento", Q_TRAINING, "Faltan datos",
                      "Hace falta al menos una semana de datos para ver hacia dónde va tu forma física.", "", None)
    change = fmt(abs(d.ramp), 1, suffix="%")
    texts = {
        "construccion_fuerte": ("Subiendo rápido",
                                f"Tu forma física subió {change} en una semana. "
                                + (f"Es bastante: {ask.extra}. Quédate con lo que trae tu plan, sin sumar nada." if ask.race and ask.extra else
                                   "Es bastante, pero es lo que pide tu plan en estas semanas: haz lo que trae, sin sumar nada." if ask.race else
                                   "Es subir rápido: si se repite varias semanas, cuesta recuperarse. Alterna con semanas más tranquilas.")),
        "construccion": ("Construyendo",
                         f"Tu forma física subió {change} en una semana: buen ritmo. "
                         + ("Las semanas suaves para asimilar ya vienen en tu plan." if ask.race else
                            "Cada 3 o 4 semanas conviene una semana más suave para asimilar.")),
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
    if d.phase in ("descarga", "desentrenamiento") and ask.lighter:  # bajó porque tocaba: no es perder forma
        verdict, text = "Bajando la carga", f"Tu forma física bajó {change} en una semana. {ask.lighter}"
    elif d.phase in ("descarga", "desentrenamiento") and ask.race:
        text = f"Tu forma física bajó {change} en una semana" + (
            ": corriste menos de lo que pedía tu plan. No hace falta recuperar lo que te saltaste, sigue con lo que toca." if ask.behind else
            ". Tu plan parte desde lo que corres hoy y la vuelve a subir de a poco.")
    elif d.phase == "construccion" and d.fatigue in HIGH_LOAD:
        text += " El cansancio de estos días es parte de construir: respeta los días suaves."
    elif d.phase == "mantenimiento" and d.fatigue not in HIGH_LOAD and not (ask.race or ask.lighter or who.strength_first):
        text += " Si quieres mejorar, sube la carga de a poco, sin saltos grandes de una semana a otra."
    week = a.day(d.date - timedelta(days=7))
    figures = f"Fitness {fmt(d.ctl)} hoy · {fmt(week.ctl)} hace 7 días" if week else ""
    return Answer("entrenamiento", Q_TRAINING, verdict, text, figures, PHASE_SCALE["descarga" if verdict == "Bajando la carga" else d.phase])


def _running(a: Analysis, d: Day, ask: Asked = Asked()) -> Answer:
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
    t, sure = d.trend, insights.running_change(a, d)
    if sure > 0 and t >= 0.3:
        verdict, scale, text = "Sí, mejorando", 0, (
            "Estas semanas corres más rápido con el mismo pulso que antes: tu entrenamiento está funcionando.")
    elif sure > 0:
        verdict, scale, text = "Mejorando un poco", 1, (
            "Estas semanas corres un poco más eficiente que antes: vas por buen camino.")
    elif not sure:  # sin esto, de alguien que corre siempre igual se diría «mejorando» o «peor» seis de cada diez días
        verdict, scale, text = "Estable", 2, "Tu eficiencia al correr se mantiene: " + (
            "ni mejor ni peor que en las semanas anteriores." if abs(t) < 0.1 else "lo que se movió estas semanas es lo normal de una salida a otra.")
    elif t > -0.3:
        verdict, scale, text = "Un poco por debajo", 3, (
            "Estas semanas necesitas algo más de pulso para el mismo ritmo. Suele pasar con cansancio acumulado, "
            f"{'' if a.heat.runs else 'calor, '}mal sueño o un resfrío; si dura poco, no es pérdida de forma.")
    else:
        verdict, scale, text = "Por debajo de lo normal", 4, (
            "Estas semanas te cuesta bastante más que antes correr al mismo ritmo. " + (
                "Si además te sientes sin fuerzas, dilo en tu plan, en «No me siento bien»: bajas unos días y vuelves de a poco." if ask.race else
                "Si además vienes con carga alta, es una señal clara para descansar unos días."))
    figures = f"Tendencia {fmt(t, 2, signed=True)} (va de −1 a +1; en ti, un cambio claro es desde {fmt(insights.running_margin(a, d.date), 2)})"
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
    trend = avance.strength(a, d.date)
    last = date.fromisoformat(a.gym[-1].date)
    if trend is None:
        if (d.date - last).days > progresion.STRENGTH_RECENT:
            return Answer("fuerza", Q_STRENGTH, "Sin datos recientes",
                          f"Lo último que llegó de Hevy es del {fmt_short(last, d.date)}. Cuando anotes o importes tus "
                          "entrenamientos nuevos, aquí verás si tus pesos van subiendo.", "", None)
        return Answer("fuerza", Q_STRENGTH, "Falta historial",
                      "Para saberlo hacen falta al menos 3 ejercicios repetidos 3 veces o más en la misma rutina, "
                      "durante un par de semanas. Sigue anotando tus series en Hevy.", "", None)
    change, step = trend.change, progresion.STRENGTH_STEP
    if trend.way == progresion.UP:
        verdict, scale = ("Sí, más fuerte", 0) if change >= 2 * step else ("Sí, un poco más", 1)
        text = "Estas semanas mueves más que antes: tu entrenamiento está funcionando."
    elif trend.way == progresion.SAME:
        verdict, scale = "Estable", 2
        text = "Tus pesos se mantienen: lo que cambió es menos de lo que tus sesiones varían de un día a otro. Cuándo sumar una repetición o subir el peso ya va en tu próxima sesión."
    else:
        verdict, scale = ("Un poco menos", 3) if change > -3 * step else ("Menos que antes", 4)
        text = ("Estas semanas mueves menos que antes. Suele pasar con cansancio acumulado, poco sueño, comer poco o "
                "después de una pausa.")
    text += f" De tus {trend.known} ejercicios con sesiones suficientes, {trend.up} {'sube' if trend.up == 1 else 'suben'}" if trend.known else ""
    text += (f" y {trend.down} {'baja' if trend.down == 1 else 'bajan'}." if trend.down else ".") if trend.known else ""
    figures = f"Fuerza estimada {fmt(change, 1, signed=True)}% en 6 semanas"
    top, low = next((x for x in trend.lifts if x.way == progresion.UP), None), next((x for x in reversed(trend.lifts) if x.way == progresion.DOWN), None)
    if top:
        figures += f" · el que más sube: {top.exercise} ({fmt(top.change or 0, 0, signed=True)}%)"
    if low:
        figures += f" · el que más baja: {low.exercise} ({fmt(low.change or 0, 0, signed=True)}%)"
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
    text = (f"{'Es el que' if one else 'Son los que'} más series {'necesita' if one else 'necesitan'} {found.span} y ya "
            f"{'descansó' if one else 'descansaron'}."
            + (f" {musculos.names(m.label for m in short)} suele{'n' if len(short) > 1 or short[0].key in gym.PLURAL else ''} "
               "quedar bajo la meta." if short and len(short) < len(top) else "")
            + (f" {musculos.EASY}" if easy and not found.tomorrow else " La rutina la eliges tú."))
    figures = f"Series {found.span}: " + " · ".join(f"{m.label.lower()} {fmt(m.week, 0)} de {m.target}" for m in top)
    return Answer("musculos", question, musculos.names(m.label for m in top), text,
                  figures, 2 if easy and not found.tomorrow else 1, tab="gimnasio")


def _strength_by_watch(a: Analysis, d: Day) -> Answer:
    def number(value: float) -> str:
        return fmt(value, 0 if round(value, 1) == round(value) else 1)

    *past, current = insights.strength_weeks(a, SESSION_WEEKS + 9)  # de lunes a domingo; la de ahora no ha terminado y no entra en el promedio
    now, before = mean(past[-SESSION_WEEKS:]), mean(past[:-SESSION_WEEKS])
    if not now:
        back = f"Vuelves después de {SESSION_WEEKS} semanas sin hacer fuerza. " if current else ""
        return Answer("fuerza", Q_SESSIONS, f"{current} esta semana" if current else f"Ninguna sesión en {SESSION_WEEKS} semanas",
                      f"{back}Las 8 semanas anteriores hacías {number(before)} por semana." if before else "Estás empezando: en unas semanas verás aquí tu promedio.",
                      "", None, tab="gimnasio")
    text = f"Es tu promedio de las últimas {SESSION_WEEKS} semanas completas"
    if before:
        change = now - before
        text += (f", {'más' if change > 0 else 'menos'} que antes: " if abs(change) >= 0.5 else ", parecido a lo de antes: ")
        text += f"las 8 semanas anteriores hacías {number(before)}"
    return Answer("fuerza", Q_SESSIONS, f"{number(now)} {'sesión' if now == 1 else 'sesiones'} por semana", f"{text}.", "", None,
                  tab="gimnasio")


def _body(d: Day, night: dict[str, senales.Signal], usual_short: bool, ask: Asked = Asked()) -> str:
    """Cómo amaneció tu cuerpo cuando no hay nada que avisar. Una VFC de anoche atípica se nombra, hacia el lado que sea."""
    ready = ("por ese lado estás bien; tus piernas todavía se recuperan de la carrera." if ask.raced else
             "por ese lado estás bien; lo que pide calma es todo lo que has entrenado." if not _can(d, ask) else  # si no, diría lo contrario del titular
             "puedes entrenar como siempre." if usual_short else "tu cuerpo está listo para entrenar.")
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
              why: causas.Why | None = None, ask: Asked = Asked()) -> Answer:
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
                      slept + _body(d, night, usual_short, ask), figures, RECOVERY_SCALE["bien"])
    if rec.level == "atencion":
        return Answer("recuperacion", Q_RECOVERY, "A medias",
                      f"Ojo: {_join(rec.flags)}.{cause} Puedes entrenar, pero escucha a tu cuerpo y no fuerces si te cuesta.",
                      figures, RECOVERY_SCALE["atencion"], note=note, cause=cause)
    if ask.goes_on:
        return Answer("recuperacion", Q_RECOVERY, "A medias",
                      f"{_join(rec.flags)[:1].upper()}{_join(rec.flags)[1:]}, y ya van varios días.{cause} Tu plan no puede aflojar siempre: haz lo que toca y, si te cuesta más de "
                      "la cuenta, cámbialo por un trote suave.", figures, RECOVERY_SCALE["atencion"], note=note, cause=cause)
    return Answer("recuperacion", Q_RECOVERY, "Poco recuperado",
                  f"{_join(rec.flags)[:1].upper()}{_join(rec.flags)[1:]}.{cause} Tu cuerpo todavía está asimilando: hoy descanso o algo muy suave. "
                  "Si te sientes enfermo o dura varios días, para.", figures, RECOVERY_SCALE["baja"], note=note, cause=cause)


def _distance(a: Analysis, d: Day, ask: Asked = Asked()) -> Answer | None:
    limit = insights.run_limit(a)
    if limit is None:
        return None
    last_spike = next((s for s in sorted(insights.spikes(a).values(), key=lambda s: s.date, reverse=True)
                       if s.level and (d.date - date.fromisoformat(s.date)).days <= 3), None)
    text = (f"Tu salida más larga del último mes fue de {fmt(limit.longest_km)} km "
            f"({fmt_short(date.fromisoformat(limit.longest_date), d.date)}). Pasarla en más de {'un 10%' if limit.more == '+10%' else 'medio kilómetro'} de una sola "
            "vez se asocia a más lesiones. Para ir más lejos, súbelo de a poco, semana a semana.")
    if ask.raced:
        text = "Eso es para cuando te hayas recuperado de tu carrera: estos días, trotes cortos. " + text
    elif last_spike:
        text = (f"Tu salida del {fmt_short(date.fromisoformat(last_spike.date), d.date)} fue un "
                f"{fmt(last_spike.pct, 0)}% más larga que tu máximo del mes anterior: date unos días suaves para "
                "asimilarla. ") + text
    return Answer("distancia", Q_DISTANCE, f"Hasta {limit.said} km", text,
                  f"Máximo de los últimos 30 días: {fmt(limit.longest_km)} km · {limit.more} = {fmt(limit.limit_km)} km", None)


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


def _summary(d: Day, moved: int | None, warming_up: bool, rec: insights.Recovery | None = None, ask: Asked = Asked()) -> str:
    """Una frase que junta el cansancio de hoy con cómo dormiste y cómo vienes corriendo (``moved``: 1 mejor, −1 peor, 0 igual; None = sin datos)."""
    flags = _join(rec.flags) if rec is not None and rec.flags else ""
    slept = " y anoche dormiste bien" if rec is not None and _last_night(d, rec) and rec.good_night else ""
    if _hold_back(d, rec, ask):
        text = ("Vienes con carga y tu cuerpo amaneció sin recuperarse: hoy prioriza descansar y dormir bien." if d.fatigue in HIGH_LOAD else
                "Tu carga está bien, pero tu cuerpo amaneció sin recuperarse: hoy prioriza descansar y dormir bien.")
    elif ask.raced:
        text = (f"Hasta el {fmt_short(ask.raced[1], d.date)}: descansa los primeros días y después solo trotes suaves y cortos, nada rápido."
                + (f" Anoche {flags}." if flags.startswith("dormiste") else ""))
    elif d.fatigue == "cargado" and _careful(d, rec, ask):
        text = f"Vienes con algo de carga y {flags}: entrena normal y, si te cuesta más de la cuenta, baja la intensidad."
    elif d.fatigue == "sobrecarga" and ask.race:
        text = (f"Llevas bastante más que de costumbre: {ask.extra}." if ask.extra else "Llevas bastante más que de costumbre, y es la carga de tu plan en estas semanas.") + (
            f" Hoy {flags}: si te cuesta más de la cuenta, baja la intensidad." if flags else "")
    elif d.fatigue == "cargado" and ask.plan:
        text = f"Llevas algo más que de costumbre, y es lo normal en un bloque de entrenamiento. {FIRST_SET if ask.gym else 'Haz lo que trae tu plan.'}"
    elif d.fatigue in FRESH and ask.deload:
        text = "Es tu semana de descarga: aunque te sientas con ganas, haz la rutina tal como viene."
    elif d.fatigue in FRESH and not _pushes(d, ask) and not _careful(d, rec):
        text = f"El entrenamiento no te pesa{slept}: haz lo que trae tu plan, sin sumar nada."
    elif _bad_night(d, rec) and _careful(d, rec):
        text = (f"Por lo que has entrenado podrías exigirte, pero {flags}. Entrena normal y, si te cuesta "
                "más de la cuenta, baja la intensidad: después de una mala noche se rinde menos.")
    elif _careful(d, rec):
        text = (f"Por lo que has entrenado podrías exigirte, pero {flags}: entrena normal y no fuerces si "
                "te cuesta.")
    elif d.fatigue in HIGH_LOAD and rec is not None and rec.level == "baja" and not ask.goes_on:
        text = (f"Carga alta y poca recuperación: {'descansa hoy' if d.fatigue == 'sobrecarga' else 'hoy descansa o haz algo suave'} y retoma "
                f"{'cuando tu VFC vuelva a su rango' if any('VFC' in f for f in rec.flags) else 'cuando amanezcas como siempre'}.")
    elif d.fatigue in HIGH_LOAD and moved is not None and moved < 0:
        text = "Tu cuerpo acumula cansancio y se nota al correr: prioriza descansar y dormir bien unos días."
    elif d.fatigue in HIGH_LOAD and moved is not None:
        text = "Vienes con carga alta, pero tu eficiencia aguanta: estás asimilando bien el entrenamiento."
    elif d.fatigue in HIGH_LOAD:
        text = "Vienes con carga alta: equilibra con días suaves."
    elif d.fatigue in FRESH and _usual_short_night(d, rec):
        text = "El entrenamiento no te pesa y amaneciste como siempre: haz tu sesión normal."
    elif d.fatigue in FRESH and moved is not None and moved > 0:
        text = "El entrenamiento no te pesa y estás corriendo mejor: buen momento para exigirte o competir."
    elif d.fatigue in FRESH:
        text = f"El entrenamiento no te pesa{slept}: aprovecha para una sesión de calidad."
    else:
        text = f"Tu entrenamiento está en equilibrio{slept}: sigue con tu plan."
    if _pushes(d, ask) and not _last_night(d, rec) and not _hold_back(d, rec) and not ask.raced:
        text += " Falta el dato de tu sueño de anoche: si dormiste poco, tómatelo con más calma."
    if warming_up:
        text += " Pulsar todavía te está conociendo: con menos de 6 semanas de datos, estos números son aproximados."
    return text


def _odd_answer(x: Answer, d: Day, rec: insights.Recovery | None) -> Answer:
    """Con varias señales fuera de lo tuyo, ninguna respuesta puede decir que estás listo para exigirte."""
    if x.key == "hoy" and d.fatigue != "sobrecarga":
        return replace(x, text=f"{'Vienes con carga y además' if d.fatigue in HIGH_LOAD else 'Por tu carga podrías exigirte, pero'} varias señales de tu cuerpo cambiaron a la vez: hoy mejor "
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
    who, ask = insights.focus(a), asked(a)
    answers = [_today(a, d, rec, who, ask)]
    why = causas.why(a, rec)
    if rec is not None:
        answers.append(replace(_recovery(rec, d, senales.night(a, rec.day), why, ask), tab="recuperacion"))
    odd = senales.alert(a)
    easy = odd is not None or d.fatigue == "sobrecarga" or not _can(d, ask) or (rec is not None and rec.level == "baja" and not ask.goes_on)
    if who.lifter and a.gym and (muscles := _muscles(a, easy=easy)) is not None:
        answers.append(muscles)
    answers.append(_training(a, d, who, ask))
    strength = [_strength(a, d, who)] if who.lifter else []
    running = []
    if who.runner:
        running = [replace(x, tab="correr") for x in (_running(a, d, ask), _distance(a, d, ask)) if x is not None]
    answers += strength + running if who.strength_first else running + strength
    if who.runner or any(date.fromisoformat(day) >= d.date for day, _, _ in a.races):
        answers.append(_race(a, d, races_hint))
    headline, scale = _headline(d, rec, ask)
    summary = _summary(d, None if stale_runs(a) or not who.runner or d.trend is None else insights.running_change(a, d), warming_up, rec, ask)
    if odd is not None:
        answers = [_odd_answer(x, d, rec) for x in answers]
        if headline != TODAY["sobrecarga"][0]:  # ahí el titular ya pide descanso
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
