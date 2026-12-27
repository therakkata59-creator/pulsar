# Escrito por Matías Hernán
"""Lo que viene: qué pasa con tu Fitness si paras los días que tú digas, cómo llegas a tu carrera si cumples el plan y cómo correr ese día.

* ``pause``: los datos de «¿Y si paro unos días?». Los días los eliges tú en la página, así que la cuenta y el dibujo son de futuro.js.
* ``arrival``: tu Fitness y tu Frescura hasta la mañana de la carrera, con las sesiones que te quedan en el plan.
* ``race_day``: los datos de «El día de la carrera»: a qué ritmo ir, en cuánto pasar y cuándo tomar cada gel (también lo arma futuro.js).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from html import escape
from statistics import mean
from typing import Any

from . import carrera, charts, insights, load, progresion, states
from .ajustes import Followed
from .analysis import Analysis
from .carrera import Plan
from .formats import MONTHS, WEEKDAYS, fmt

SEEN = 42  # días hacia atrás que se dibujan
USUAL = 28  # de cuándo sale lo que entrenas de costumbre
LEAST_FITNESS = 10.0  # con menos, no hay de dónde bajar
STOP_DAYS, MOST_DAYS, SLIDE_DAYS = 14, 365, 60  # con cuántos días parte, hasta cuántos puedes escribir y hasta dónde llega la barra
HOLDS_WEEKS = 4  # cuánto se mantiene la fuerza sin entrenar (Mujika y Padilla, 2001)
NOTICE_DAYS = 14  # desde cuándo baja la resistencia (Neufer, 1989)
RATE_DAYS = 56  # tus salidas con que se calcula cuánto pesa un kilómetro
LEAST_RUNS = 3
GEL_FROM = 75 * 60  # desde qué duración hacen falta geles
GEL_EVERY, GEL_LIMITS, GEL_LAST = 35, (20, 60), 15  # cada cuántos minutos; entre cuáles puedes elegir, y ninguno en los últimos 15
GEL_GRAMS = 25  # lo que trae un gel corriente
GEL_LONG, GEL_LONG_EVERY = 150 * 60, 25  # desde dos horas y media, 60 g por hora: lo máximo que se aprovecha con un solo tipo de azúcar


def _esc(value: object) -> str:
    return escape(str(value), quote=True)


def _data(value: Any) -> str:
    return _esc(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _on(day: date) -> str:
    """«7 mar»: el año sobra, porque siempre es la próxima."""
    return f"{day.day} {MONTHS[day.month - 1]}"


def _settled(a: Analysis) -> list[float]:
    """Tu carga de cada uno de los últimos 28 días. Hoy cuenta solo si ya entrenaste."""
    days = a.days if a.today.load else a.days[:-1]
    return [d.load for d in days[-USUAL:]]


# ------------------------------------------------------------ ¿y si paro?


def after(ctl: float, daily: float, days: int) -> float:
    """Tu Fitness después de esos días con esa carga diaria."""
    return daily + (ctl - daily) * (1 - 1 / load.CTL_DAYS) ** days


def _said(a: Analysis, racing: bool) -> list[dict[str, Any]]:
    """Qué significa parar, según cuántos días: hasta cuándo vale cada texto. Una cosa es el número y otra lo que tu cuerpo pierde.
    ``racing``: preparas una carrera, así que importa la resistencia aunque hagas más fuerza."""
    month = HOLDS_WEEKS * 7
    if insights.focus(a).strength_first and not racing:
        back = f" Desde {progresion.BREAK_DAYS // 7} semanas sin un ejercicio, Pulsar te baja un poco el peso al volver." if a.gym else ""
        return [
            {"hasta": 7, "t": "Descansa sin miedo", "x": "El número baja porque cuenta cuánto entrenas. Tu fuerza no se va en una semana."},
            {"hasta": progresion.BREAK_DAYS - 1, "t": "Tu fuerza aguanta", "x": f"Se mantiene hasta unas {HOLDS_WEEKS} semanas. Lo que baja antes es la resistencia: por eso al volver te puedes cansar más rápido."},
            {"hasta": month, "t": "Tu fuerza aguanta", "x": f"Se mantiene hasta unas {HOLDS_WEEKS} semanas. La resistencia ya baja.{back}"},
            {"hasta": MOST_DAYS, "t": "Mejor no parar del todo", "x": f"Pasadas unas {HOLDS_WEEKS} semanas la fuerza también empieza a bajar, de a poco. Con un tercio de tus series, al mismo peso, se mantiene casi todo."},
        ]
    return [
        {"hasta": 7, "t": "Descansa sin miedo", "x": "El número baja porque cuenta cuánto entrenas. Tu resistencia casi no lo nota en una semana."},
        {"hasta": NOTICE_DAYS, "t": "Todavía se nota poco", "x": "La resistencia empieza a bajar de verdad entre la segunda y la cuarta semana."},
        {"hasta": month, "t": "Aquí se empieza a notar", "x": "Entre la segunda y la cuarta semana baja tu resistencia. Si puedes, corre menos pero a tu ritmo de siempre: así casi no se pierde."},
        {"hasta": MOST_DAYS, "t": "Mejor no parar del todo", "x": "Es una pausa larga y tu resistencia baja bastante. Mantén algo de ejercicio y vuelve de a poco, con salidas cortas y suaves."},
    ]


def pause(a: Analysis, coming: Sequence[date] = ()) -> str:
    """«¿Y si paro unos días?»: eliges cuántos y ves tu Fitness si sigues igual, haces la mitad o paras. ``coming``: los días en que tienes
    salidas del plan."""
    if len(a.days) < SEEN or a.today.ctl < LEAST_FITNESS or not (usual := mean(_settled(a))):
        return ""
    today = a.today.date
    data = {"hoy": today.isoformat(), "antes": [round(d.ctl, 2) for d in a.days[-SEEN:]], "carga": round(usual, 2), "tau": load.CTL_DAYS,
            "dice": _said(a, bool(coming)), "salidas": sorted((d - today).days for d in coming if d >= today)}
    return (f"<section class='fu-stop' data-fu-stop='{_data(data)}'><h4>¿Y si paro unos días?</h4>"
            f"<div class='fu-days'><button type='button' data-fu-step='-1' aria-label='Un día menos'>−</button>"
            f"<label><input type='number' inputmode='numeric' min='1' max='{MOST_DAYS}' value='{STOP_DAYS}' aria-label='Cuántos días paras' data-fu-n><span data-fu-word>días</span></label>"
            f"<button type='button' data-fu-step='1' aria-label='Un día más'>+</button></div>"
            f"<input type='range' min='1' max='{SLIDE_DAYS}' value='{STOP_DAYS}' aria-label='Cuántos días paras' data-fu-slide>"
            "<p class='fu-back' data-fu-back></p><div class='fu-plot' data-fu-plot></div><dl class='fu-ends' data-fu-ends></dl>"
            "<p class='fu-said' data-fu-said aria-live='polite'></p></section>")


# ------------------------------------------------------------ cómo llegas a tu carrera


@dataclass(frozen=True)
class Arrival:
    past: tuple[float, ...]  # tu Fitness de las últimas 6 semanas, hasta hoy
    ahead: tuple[float, ...]  # hoy y cómo cerraría cada día hasta la víspera
    top: int  # a cuántos días de hoy está lo más alto
    ctl: float  # cómo amaneces el día de la carrera
    tsb: float
    state: str


def _per_km(a: Analysis) -> float | None:
    """Cuánta carga te deja un kilómetro, en tus salidas de 8 semanas."""
    since = (a.today.date - timedelta(days=RATE_DAYS - 1)).isoformat()
    runs = [r for r in insights.runs(a) if r.date >= since and r.trimp and r.distance_m]
    return sum(r.trimp for r in runs) / (sum(r.distance_m for r in runs) / 1000) if len(runs) >= LEAST_RUNS else None


def arrival(a: Analysis, plan: Plan, seen: Sequence[Followed]) -> Arrival | None:
    """Tu Fitness hasta la carrera si haces lo que queda del plan y, en lo demás, sigues como vienes (bajando al final)."""
    today, race = a.today.date, plan.goal.date
    rate = _per_km(a)
    if rate is None or not plan.goal.race or race <= today or len(a.days) < SEEN:
        return None
    planned: dict[date, float] = {}
    for f in seen:
        if not f.done and today <= f.session.date < race and f.session.kind != "descanso":
            planned[f.session.date] = planned.get(f.session.date, 0.0) + f.session.km * rate
    since = (today - timedelta(days=USUAL - 1)).isoformat()
    other = sum(x.trimp or 0.0 for x in a.activities if x.date >= since and not insights.is_run(x)) / USUAL

    def daily(day: date) -> float:
        left = (race - day).days
        share = 1.0 if left > insights.TAPER_DAYS else insights.TAPER_WEEKS[0 if left > 7 else 1]
        return planned.get(day, 0.0) + other * share

    # hoy no ha terminado: se parte de como cerraste ayer y hoy cuenta entero, con lo que ya hiciste y la salida que te falte
    ctl, atl = a.days[-2].ctl, a.days[-2].atl
    line, day = [], today
    while day < race:
        load_ = a.today.load + planned.get(day, 0.0) if day == today and a.today.load else daily(day)
        ctl += (load_ - ctl) / load.CTL_DAYS
        atl += (load_ - atl) / load.ATL_DAYS
        line.append(ctl)
        day += timedelta(days=1)
    line[0] = a.today.ctl
    top = max(range(len(line)), key=line.__getitem__)
    return Arrival(tuple(d.ctl for d in a.days[-SEEN:]), tuple(line), top, ctl, ctl - atl, states.fatigue(states.form_pct(ctl - atl, ctl)))


def _arrival_text(x: Arrival, now: float) -> str:
    gain = x.ctl - now
    base = ("con más base que hoy" if gain >= 3 else "con algo menos de base que hoy" if gain <= -3 else "con la misma base que hoy")
    legs = {"muy_fresco": "con las piernas descansadas", "fresco": "con las piernas descansadas", "neutral": "con las piernas a medio descansar"}.get(x.state, "todavía con algo de cansancio")
    return f"Llegarías {base} y {legs}. Si te saltas salidas o haces de más, la línea se mueve."


def arrival_card(a: Analysis, plan: Plan, seen: Sequence[Followed]) -> str:
    """«Cómo llegas a tu carrera»: tu Fitness hasta hoy, lo que viene si cumples el plan y con qué Frescura amaneces."""
    x = arrival(a, plan, seen)
    if x is None:
        return ""
    today, race = a.today.date, plan.goal.date
    now, back, left = x.ahead[0], len(x.past) - 1, len(x.ahead)
    span = back + left
    values = [*x.past, *x.ahead]
    high, low = max(values), min(values)
    room = max(high - low, 8.0)

    def at(day: int, v: float) -> tuple[float, float]:
        return (back + day) / span * 100, 12 + (high - v) / room * 74

    def line(points: Sequence[tuple[float, float]]) -> str:
        return " ".join(f"{px:.2f},{py:.1f}" for px, py in points)

    past = [at(i - back, v) for i, v in enumerate(x.past)]
    past[-1] = at(0, now)
    ahead = [*(at(i, v) for i, v in enumerate(x.ahead)), at(left, x.ctl)]
    blue, orange = (charts.resolve(t, "dark") for t in ("@ctl", "@atl"))
    (hx, hy), (tx, ty), (ex, ey) = past[-1], at(x.top, x.ahead[x.top]), ahead[-1]
    peaked = x.top >= 7 and x.ahead[x.top] - now >= 3
    marks = f"<i style='left:{hx:.1f}%;top:{hy:.1f}%;background:{blue}'></i><i class='rc-flag' style='left:{ex:.1f}%;top:{ey:.1f}%;background:{orange}'></i>"
    ticks = [(hy, now), (ey, x.ctl)] if abs(hy - ey) > 11 else [(ey, x.ctl)]
    words = "".join(f"<u style='top:{y:.0f}%'>{fmt(v, 0)}</u>" for y, v in ticks)
    if peaked:
        side = "right:" + f"{100 - tx + 2:.1f}%" if tx > 45 else "left:" + f"{tx + 2:.1f}%"
        marks += f"<i class='fu-top' style='left:{tx:.1f}%;top:{ty:.1f}%;background:{blue}'></i>"
        words += f"<b class='fu-topped' style='{side};top:{ty:.1f}%'>lo más alto: {fmt(x.ahead[x.top], 0)}</b>"
    floor = f"{ahead[-1][0]:.2f},100 {hx:.2f},100"
    peak_day = today + timedelta(days=x.top)
    middle = (f"<div><dt>Aflojas desde</dt><dd>{_on(peak_day)}<small>para descansar</small></dd></div>" if peaked
              else f"<div><dt>Faltan</dt><dd>{left} {'día' if left == 1 else 'días'}<small>{_on(race)}</small></dd></div>")
    facts = (f"<dl class='wk-facts rc-facts'><div><dt>Fitness</dt><dd>{fmt(now, 0)} → {fmt(x.ctl, 0)}<small>de hoy a ese día</small></dd></div>{middle}"
             f"<div><dt>Frescura</dt><dd>{fmt(x.tsb, 0, signed=True)}<small>{states.LABELS[x.state].lower()}</small></dd></div></dl>")
    # las fechas de los bordes salen solo si no chocan con «hoy»
    when = (f"<span>{_on(today - timedelta(days=back)) if hx > 20 else ''}</span><span style='left:{hx:.1f}%'>hoy</span><span>{_on(race) if hx < 80 else ''}</span>")
    return (f"<section class='card race-card rw-aim fu-road'><div class='rc-road'><h4>Cómo llegas a tu carrera</h4><p class='sub muted'>Tu Fitness, si cumples lo que queda del plan. Es una estimación.</p>"
            f"<div class='rc-road-plot'><svg viewBox='0 0 100 100' preserveAspectRatio='none' aria-hidden='true'>"
            f"<polygon points='{line(past)} {hx:.2f},100 0,100' fill='{blue}' opacity='.24'/><polygon points='{line(ahead)} {floor}' fill='{blue}' opacity='.09'/>"
            f"<polyline points='{line(past)}' fill='none' stroke='{blue}' stroke-width='2.5' vector-effect='non-scaling-stroke' stroke-linejoin='round'/>"
            f"<polyline points='{line(ahead)}' fill='none' stroke='{blue}' stroke-width='2.5' stroke-dasharray='5 4' vector-effect='non-scaling-stroke' stroke-linejoin='round'/></svg>{marks}{words}</div>"
            f"<p class='rc-ends fu-when'>{when}</p></div>"
            f"{facts}<p class='rc-said'>{_arrival_text(x, now)}</p></section>")


# ------------------------------------------------------------ el día de la carrera


def step(km: float) -> int:
    """De a cuántos segundos se mueve la meta."""
    return 10 if km <= 5 else 30 if km <= 12 else 60


def race_day_data(a: Analysis, plan: Plan, seen: Sequence[Followed]) -> dict[str, Any] | None:
    goal, today = plan.goal, a.today.date
    fit = carrera.fitness(a)
    if fit is None or not goal.race or goal.date < today:
        return None
    o = carrera.outlook(fit, goal.km, max(carrera.weeks_to(goal.date, today), 0.2), len(goal.days))
    likely, now = carrera.nice(o.likely, goal.km), carrera.nice(o.now, goal.km)
    picks: list[tuple[str, int]] = []
    for word, seconds in (("Mi meta", goal.target), ("Lo razonable", likely), ("Como hoy", now)):
        if seconds and all(seconds != s for _, s in picks):
            picks.append((word, seconds))
    longs = [f.session for f in seen if not f.done and f.session.date >= today and f.session.kind not in ("carrera", "descanso") and f.session.seconds >= GEL_FROM]
    practice = ""
    if longs:
        first = longs[0]
        when = f"{WEEKDAYS[first.date.weekday()]} {_on(first.date)}"
        practice = (f"Pruébalos antes: tienes {len(longs)} salidas largas para practicar. La primera es el {when}." if len(longs) > 1
                    else f"Pruébalos antes, en tu salida larga del {when}.")
    return {"km": goal.km, "nombre": goal.name, "fecha": goal.date.isoformat(), "opciones": picks, "parte": max(goal.target or likely, likely),
            "razonable": likely, "hoy": now, "paso": step(goal.km), "gel": {"desde": GEL_FROM, "cada": GEL_EVERY, "entre": GEL_LIMITS, "ultimo": GEL_LAST, "gramos": GEL_GRAMS, "largo": GEL_LONG, "seguido": GEL_LONG_EVERY},
            "practica": practice}


def race_day(a: Analysis, plan: Plan, seen: Sequence[Followed]) -> str:
    """«El día de la carrera»: eliges tu tiempo y ves el camino con tus ritmos, tus pasos y tus geles."""
    data = race_day_data(a, plan, seen)
    if data is None:
        return ""
    picks = "".join(f"<button type='button' data-fd-pick='{s}' aria-pressed='false'><b>{insights.clock(s)}</b><small>{w}</small></button>" for w, s in data["opciones"])
    km = fmt(plan.goal.km, 0 if plan.goal.km % 1 == 0 else 1)
    return (f"<section class='card race-card fd' data-fd='{_data(data)}'><div class='rc-hero fd-hero'><h3>El día de la carrera</h3>"
            f"<p class='sub muted'>{km} km · {WEEKDAYS[plan.goal.date.weekday()]} {_on(plan.goal.date)}</p>"
            f"<div class='fd-time'><button type='button' data-fd-step='-1' aria-label='Más rápido'>−</button><p><b data-fd-goal>{insights.clock(data['parte'])}</b><span data-fd-pace></span></p>"
            f"<button type='button' data-fd-step='1' aria-label='Más lento'>+</button></div><div class='fd-picks'>{picks}</div></div>"
            "<div class='fd-road' data-fd-road></div><div class='fd-paces' data-fd-paces></div><p class='fd-word' data-fd-word aria-live='polite'></p>"
            "<div class='fd-gels' data-fd-gels></div>"
            "<button type='button' class='cta' data-fd-save><span class='label'>Guardar como imagen</span></button></section>")


def explain() -> Mapping[str, str]:
    """Para «Cómo se calcula»: de dónde sale cada cosa."""
    return {
        "pausa": f"""<section><h3>¿Y si paro unos días?</h3>
<p>Usa la misma fórmula del Fitness, día a día, con tres cargas: la que llevas de promedio en {USUAL} días, la mitad y ninguna. El número siempre baja rápido, porque solo cuenta cuánto
entrenas; lo que tu cuerpo pierde es otra cosa. La fuerza se mantiene en general hasta unas {HOLDS_WEEKS} semanas sin entrenar (Mujika y Padilla, 2001). La resistencia aguanta menos: el VO2max
baja de forma clara entre la segunda y la cuarta semana (Neufer, 1989): cerca de un 4% en pausas de menos de un mes y un 9% en las más largas (Zheng y cols., 2022).</p>
<p>Lo que mejor la cuida es hacer menos sin bajar la intensidad: con uno o dos tercios menos de entrenamiento, el VO2max se mantuvo 15 semanas; al bajar el ritmo, no (Neufer, 1989). Seguir
haciendo algo de ejercicio ayudó en las pausas de más de un mes; en las cortas no se notó, quizá porque era muy suave (Zheng y cols., 2022). Con las pesas, un tercio de las series, con el mismo peso y una vez por semana, mantuvo la fuerza durante 32 semanas en personas que
recién habían empezado; los mayores de 60 también la mantuvieron, pero perdieron el músculo que habían ganado (Bickel y cols., 2011).</p></section>""",
        "carrera": f"""<p><b>Cómo llegas a tu carrera.</b> Se suman tus sesiones que faltan, con lo que te pesa un kilómetro en tus salidas de {RATE_DAYS // 7} semanas, y tu fuerza y lo demás como vienes haciéndolo en
{USUAL} días, que baja al {fmt(insights.TAPER_WEEKS[0] * 100, 0)}% y al {fmt(insights.TAPER_WEEKS[1] * 100, 0)}% en las dos últimas semanas. Es una estimación: cambia con lo que hagas.</p>
<p><b>El día de la carrera.</b> Tu tiempo se reparte en tres partes: el primer 14% de la distancia, un 2,5% más lento que tu ritmo promedio; el medio, parejo; y el final, apenas más rápido (en
maratón, igual). En 133.268 llegadas a la meta de una media maratón, todos los niveles terminaron en promedio más lento de lo que partieron, y los más rápidos llevaron el ritmo más parejo (Ristanović y cols., 2023).
Partir con calma es una regla práctica para lograrlo: ningún estudio la probó con estos porcentajes, que son míos. No considera cerros ni calor.</p>
<p><b>Los geles.</b> La guía deportiva de 2016 pide de 30 a 60 gramos de carbohidratos por hora si el esfuerzo dura entre una hora y dos y media, y hasta 90 si dura más; una revisión de 2026 sube ese tope a 120, solo para gente entrenada (Morton y cols., 2026). Cerca de una hora basta con muy poco (Jeukendrup, 2014). Por eso aparecen si vas a
correr {GEL_FROM // 60} minutos o más: uno cada {GEL_EVERY}, que son unos {round(GEL_GRAMS * 60 / GEL_EVERY)} gramos por hora si cada gel trae {GEL_GRAMS}.
Desde {fmt(GEL_LONG / 3600)} horas, uno cada {GEL_LONG_EVERY}: {round(GEL_GRAMS * 60 / GEL_LONG_EVERY)} por hora. Sobre 60 solo se aprovecha si el gel mezcla glucosa y fructosa (Jeukendrup, 2014), y no hay pruebas de que a un aficionado le sirva pasar de 90 (Plews y cols., 2026). Puedes cambiarlo. Ninguno va en los últimos {GEL_LAST} minutos, que es una regla práctica. El estómago
también se entrena: por eso conviene probarlos antes en tus salidas largas (Jeukendrup, 2017).</p>""",
    }


REFS = {
    "mujika01": ("Mujika y Padilla (2001). Qué pasa con los músculos al dejar de entrenar. Med Sci Sports Exerc 33:1297–1303.", "https://doi.org/10.1097/00005768-200108000-00009"),
    "neufer89": ("Neufer (1989). Dejar de entrenar o entrenar menos: qué se pierde de resistencia. Sports Med 8:302–320.", "https://doi.org/10.2165/00007256-198908050-00004"),
    "zheng22": ("Zheng y cols. (2022). Cuánto baja el VO2max al dejar de entrenar: metaanálisis de 21 estudios. Biomed Res Int 2022:2130993.", "https://doi.org/10.1155/2022/2130993"),
    "bickel11": ("Bickel y cols. (2011). Cuánto entrenamiento basta para mantener el músculo y la fuerza. Med Sci Sports Exerc 43:1177–1187.", "https://doi.org/10.1249/mss.0b013e318207c15d"),
    "ristanovic23": ("Ristanović y cols. (2023). El ritmo en maratón y media maratón según el nivel. Front Psychol 14:1273451.", "https://doi.org/10.3389/fpsyg.2023.1273451"),
    "jeukendrup14": ("Jeukendrup (2014). Cuántos carbohidratos tomar durante el ejercicio. Sports Med 44:S25–S33.", "https://doi.org/10.1007/s40279-014-0148-z"),
    "jeukendrup17": ("Jeukendrup (2017). El estómago también se entrena. Sports Med 47:101–110.", "https://doi.org/10.1007/s40279-017-0690-6"),
    "morton26": ("Morton y cols. (2026). Cuántos carbohidratos conviene comer y tomar en los deportes de resistencia. J Nutr 156:101442.", "https://doi.org/10.1016/j.tjnut.2026.101442"),
    "plews26": ("Plews y cols. (2026). Tomar muchísimos carbohidratos al competir: qué está probado y qué no. Sports Med 56:2367–2388.", "https://doi.org/10.1007/s40279-026-02462-z"),
}
