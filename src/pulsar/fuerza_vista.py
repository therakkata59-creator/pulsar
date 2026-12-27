# Escrito por Matías Hernán
"""Cómo se ve el foco de fuerza (fuerza.py): elegir el ejercicio en Ajustes, la serie pesada en tu sesión y cómo vas subiendo en Progreso.

Las imágenes son las de Hevy, las mismas del resto de la app. Los kilos son siempre los de una serie que hiciste; lo calculado se dice en %.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable, Sequence
from datetime import date

from . import fuerza, gym, progresion, programa
from .analysis import Analysis
from .formats import fmt

Face = Callable[[str], str]
FAMILIES = ("banca", "inclinado", "remo", "bisagra", "pierna", "hombro", "jalon", "cadera")  # uno de cada uno, en este orden
TILES = 6
W, H, LEFT, RIGHT, TOP, LOW = 340, 226, 34, 14, 30, 178  # el gráfico: ancho, alto y márgenes


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def short(name: str) -> str:
    """«Press de Banca (Barra)» -> «Press de Banca»: al lado va la imagen."""
    return re.sub(r"\s*\([^)]*\)$", "", name) or name


def _data(value: object) -> str:
    return _e(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


# ------------------------------------------------------------------ elegir


def _family(x: programa.Option) -> str:
    if programa._hinge(x):
        return "bisagra"
    if x.muscle == "chest":
        return "inclinado" if re.search(r"\b(incline|inclinad[oa])\b", x.key) else "banca"
    if x.muscle in ("upper_back", "lats"):
        return "remo" if re.search(r"\b(rows?|remo)\b", x.key) else "jalon"
    return {"quadriceps": "pierna", "shoulders": "hombro", "glutes": "cadera"}.get(x.muscle, "")


def _done(a: Analysis) -> dict[str, tuple[int, str]]:
    """Ejercicio -> (cuántas sesiones en el último año, tu serie más pesada de la última vez)."""
    since, names, count, last = date.fromordinal(a.today.date.toordinal() - 365).isoformat(), programa._aliases(a.gym), {}, {}
    for w in a.gym:
        if w.date < since:
            continue
        here: dict[str, list[gym.GymSet]] = {}
        for s in w.sets:
            if s.working and s.weight_kg and s.reps:
                key = gym.plain(s.exercise) or s.exercise
                here.setdefault(names.get(s.template_id, key) if s.template_id else key, []).append(s)
        for key, sets in here.items():
            top = max(sets, key=lambda s: (s.weight_kg or 0, s.reps or 0))
            count[key], last[key] = count.get(key, 0) + 1, f"{gym.kg(top.weight_kg or 0)} kg × {int(top.reps or 0)}"
    return {k: (n, last[k]) for k, n in count.items()}


def _tiles(found: Sequence[tuple[programa.Option, int]], done: dict[str, tuple[int, str]]) -> list[tuple[programa.Option, int]]:
    """Seis para partir: el que más haces de cada tipo o, si también lo haces seguido con barra, ese: sus saltos de peso son más chicos."""
    best: dict[str, tuple[programa.Option, int]] = {}
    most_done: dict[str, int] = {}
    for x, _ in found:
        most_done[_family(x)] = max(most_done.get(_family(x), 0), done.get(x.key, (0, ""))[0])

    def score(x: programa.Option) -> tuple[bool, bool, int, int]:
        n = done.get(x.key, (0, ""))[0]
        return n > 0, x.equipment == "barbell" and n * 4 >= most_done[_family(x)], n, -len(x.key)

    for x, most in found:
        if (kind := _family(x)) and (kind not in best or score(x) > score(best[kind][0])):
            best[kind] = x, most
    order = sorted(best, key=lambda k: (best[k][0].key not in done, FAMILIES.index(k)))[:TILES]
    return [best[k] for k in sorted(order, key=FAMILIES.index)]


def _tile(face: Face, image: str, name: str, said: str, attrs: str, *, on: bool = False) -> str:
    return f"<button type='button' class='fz-tile' {attrs} aria-pressed='{str(on).lower()}'>{face(gym.safe_image(image))}<b>{_e(name)}</b><small>{_e(said)}</small></button>"


def options(a: Analysis, routines: Sequence[progresion.RoutinePlan]) -> list[tuple[programa.Option, int]]:
    """(ejercicio, en cuántos días de tu semana cabe) de los que sirven para un foco."""
    fit = [x for x in programa.every_exercise(a.exercise_list, a.gym) if fuerza.fits(x.name, x.muscle, x.equipment, x.kind)]
    if (a.program or {}).get("modo") == "pulsar":
        return programa.focus_options(a, fit)
    mine = {gym.plain(e.exercise) or e.exercise for p in routines for e in p.exercises}
    return [(x, n) for x in fit if x.key in mine and (n := fuerza.own_days(routines, x.key))]


def choose(a: Analysis, face: Face, routines: Sequence[progresion.RoutinePlan]) -> str:
    """Qué ejercicio subir, cuántos días y cuántas semanas."""
    found, done = options(a, routines), _done(a)
    if not found:
        return ""
    images = gym.pictures(a.gym)

    def tile(x: programa.Option, most: int, on: bool) -> str:
        return _tile(face, x.image or images.get(x.key, ""), short(x.name), done.get(x.key, (0, "Todavía no lo haces"))[1],
                     f"data-fz-lift='{_e(x.key)}' data-most='{most}' aria-label='{_e(x.name)}'", on=on)

    tiles = "".join(tile(x, most, not i) for i, (x, most) in enumerate(_tiles(found, done)))

    def seg(name: str, values: Sequence[int], on: int) -> str:
        return (f"<div class='fz-seg' role='group' aria-label='{name}'>"
                + "".join(f"<button type='button' data-fz-{'days' if name.startswith('D') else 'weeks'}='{v}' aria-pressed='{str(v == on).lower()}'>{v}</button>" for v in values) + "</div>")

    before = [x for x in fuerza.past(a.focus) if "cambio" in x]
    past = "".join(f"<li>{face(gym.safe_image(str(x.get('i') or '')))}<span><b>{_e(short(str(x['n'])))}</b><small>{gym.kg(x['antes'][0])} kg × {x['antes'][1]} → {gym.kg(x['despues'][0])} kg × {x['despues'][1]}</small></span>"
                   f"<strong>{_pct(x['cambio'])}</strong></li>" for x in reversed(before[-4:]))
    return (f"<div class='fz' data-fz data-keys='{_data({x.key: n for x, n in found})}'><p class='muted'>Elige un ejercicio. Lo demás de tu rutina sigue igual.</p>"
            f"<h4>¿Cuál quieres subir?</h4><div class='fz-grid'>{tiles}</div><button type='button' class='fz-find' data-fz-find>Buscar otro ejercicio</button>"
            f"<h4>Días por semana</h4>{seg('Días por semana', fuerza.DAYS, 2)}<p class='muted' data-fz-said data-usual='Con 2 se gana más que con 1. Un tercero suma poco.'>Con 2 se gana más que con 1. Un tercero suma poco.</p>"
            f"<h4>Semanas</h4>{seg('Semanas', fuerza.WEEKS, 8)}<button type='button' class='fz-go' data-fz-start>Empezar</button>"
            + (f"<h4>Los que ya hiciste</h4><ul class='fz-past'>{past}</ul>" if past else "") + "</div>")


def _where(a: Analysis, x: fuerza.Now, routines: Sequence[progresion.RoutinePlan]) -> list[tuple[str, str]]:
    """(«Día pesado», «Empuje A») de cada día en que va el foco."""
    found: dict[str, str] = {}
    for p in programa.programs(a):
        found.update({p.names[d]: s.force for d, day in enumerate(p.routines) for s in day if s.force})
    if not programa.programs(a):
        found = {gym.without_place(p.title, gym.places([q.title for q in routines]).get(p.title, "")): x.focus.where.get(p.key, fuerza.MEDIUM) for p in routines for e in p.exercises if e.force}
    return [("Día pesado" if kind == fuerza.HEAVY else "Día liviano", name) for name, kind in sorted(found.items(), key=lambda f: (f[1] != fuerza.HEAVY, f[0]))]


def _out(a: Analysis) -> list[str]:
    """Los ejercicios que salen mientras dura el foco."""
    return list(dict.fromkeys(s.instead for p in programa.programs(a) for day in p.routines for s in day if s.instead))


def running(a: Analysis, x: fuerza.Now, face: Face, routines: Sequence[progresion.RoutinePlan]) -> str:
    """El foco que llevas: dónde va, qué salió por mientras y cómo dejarlo."""
    f, days, out = x.focus, _where(a, x, routines), _out(a)
    rows = "".join(f"<li><span>{kind}</span><b>{_e(name)}</b></li>" for kind, name in days)
    images = gym.pictures(a.gym)
    left = "".join(f"<li>{face(gym.safe_image(images.get(gym.plain(n) or n)))}<span>{_e(n)}</span></li>" for n in out) if out and days and not x.hold else ""
    if x.hold:
        said = f"En pausa mientras cuidas {_e(x.hold)}. Tu rutina es la de siempre y el foco te espera."
    elif not days:
        said = "Ahora no está en ninguna de tus rutinas: revisa tu equipo o si lo vetaste."
    elif out:
        said = f"Mientras dura, {'sale' if len(out) == 1 else 'salen'} de tu rutina. Al terminar, todo vuelve solo."
    else:
        said = "Va primero esos días, con el cuerpo fresco. Lo demás sigue igual."
    return (f"<div class='fz' data-fz-on><div class='fz-top'>{face(gym.safe_image(f.image))}<div><span class='fz-tag'>Semana {x.week} de {f.weeks}</span><b>{_e(short(f.name))}</b></div></div>"
            f"{f'<ul class=fz-days>{rows}</ul>' if rows else ''}<p class='muted'>{said}</p>{f"<ul class='ex-named'>{left}</ul>" if left else ''}<button type='button' class='fz-stop' data-fz-stop>Dejar el foco</button></div>")


def settings(a: Analysis, face: Face, routines: Sequence[progresion.RoutinePlan]) -> tuple[str, str]:
    """Lo que va en Ajustes: (lo de adentro, lo que dice cerrado). Vacías si no hay ningún ejercicio que sirva."""
    x = fuerza.now(a)
    if x is not None and x.ended is None:
        return running(a, x, face, routines), "en pausa" if x.hold else f"{short(x.focus.name)}, semana {x.week} de {x.focus.weeks}"
    inner = choose(a, face, routines)
    return inner, "sube la fuerza en un ejercicio" if inner else ""


# ------------------------------------------------------------------ en tu sesión


SPARE = {fuerza.HEAVY: ("te sobran 2", "te sobran 4"), fuerza.MEDIUM: ("te sobran 4",), fuerza.LIGHT: ("fácil",), fuerza.TEST: ("te sobra 1",)}


def _rest(seconds: int) -> str:
    return f"{seconds // 60} min" + (f" {seconds % 60} s" if seconds % 60 else "")


def head(x: progresion.Advice, face: str) -> str:
    """La cara del ejercicio del foco en tu rutina: qué hacer en cada serie, sin abrir nada."""
    name = f"<b>{_e(x.exercise)}</b>"
    if x.force == fuerza.WAIT:
        return f"{face}<div><span class='fz-tag'>Fuerza · hoy no va</span>{name}<small>{_e(x.why)}</small></div>"
    left = SPARE[x.force]
    rows = "".join(f"<span><i>{n} {'serie' if n == 1 else 'series'}</i><strong>{f'{gym.kg(kg)} kg × {reps}' if kg else f'{reps} repeticiones'}</strong><em>{left[min(i, len(left) - 1)]}</em></span>"
                   for i, (n, kg, reps) in enumerate(fuerza.groups(x.series)))
    rest = f"<span><i>Descanso</i><strong>{_rest(x.rest)}</strong><em></em></span>" if x.rest and len(x.series) > 1 else ""
    each = f"<span class='fz-say'>Son {_e(x.each)}.</span>" if x.each else ""
    return f"{face}<div><span class='fz-tag'>{_e(fuerza.SAYS[x.force])}</span>{name}</div><div class='fz-sets'>{rows}{rest}{each}{''.join(f'<span class=fz-say>{_e(n)}</span>' for n in x.notes)}</div>"


def after(x: progresion.Advice, slot: programa.Slot | None, face: Callable[[str], str]) -> str:
    """Bajo el ejercicio del foco: qué salió de tu rutina y dónde se deja."""
    said = f"<b>{_e(slot.instead)} sale mientras tanto.</b> Así no sumas series de más." if slot and slot.instead else ""
    return f"<div class='fz-out'>{face(slot.instead)}<p>{said}</p></div>" if said and slot else ""


# ------------------------------------------------------------------ cómo vas


def _pct(value: float) -> str:
    return f"{'+' if value > 0 else '−' if value < 0 else ''}{fmt(abs(value), 0)}%"


def _weeks(x: fuerza.Now, home: str) -> dict[int, fuerza.Done]:
    """Semana -> tu serie más pesada, en ese gimnasio. Un día liviano no cuenta, salvo que toda la semana lo sea."""
    out: dict[int, fuerza.Done] = {}
    for d in x.done:
        if d.home == home and (d.tells or d.stage == fuerza.LIGHT) and (d.week not in out or d.weight > out[d.week].weight or d.stage == fuerza.TEST):
            out[d.week] = d
    return out


def _ticks(low: float, high: float) -> list[float]:
    step = next((s for s in (2.5, 5, 10, 20, 25, 50, 100) if (high - low) / s <= 4), 200)
    first = -(-low // step) * step
    return [first + i * step for i in range(int((high - first) // step) + 1)]


def chart(x: fuerza.Now, done: dict[int, fuerza.Done], ahead: Sequence[tuple[int, float, int]]) -> str:
    """Los kilos de tu serie más pesada, semana a semana, y en punteado lo que viene."""
    f = x.focus
    kilos = [d.weight for d in done.values()] + [k for _, k, _ in ahead]
    low, high = min(kilos), max(kilos)
    room = max((high - low) * 0.12, high * 0.02, 1)
    low, high = low - room, high + room
    tight = f.weeks > 8

    def px(week: int) -> float:
        return LEFT + 12 + (week - 1) * (W - LEFT - RIGHT - 24) / (f.weeks - 1)

    def py(kg: float) -> float:
        return LOW - (kg - low) / (high - low) * (LOW - TOP)

    grid = "".join(f"<line x1='{LEFT}' x2='{W}' y1='{py(k):.1f}' y2='{py(k):.1f}' class='g'/><text x='0' y='{py(k) + 4:.1f}' class='q'>{gym.kg(k)}</text>" for k in _ticks(low, high))
    real = [(w, d.weight, d.reps) for w, d in sorted(done.items())]
    lines = f"<polyline class='l' points='{' '.join(f'{px(w):.1f},{py(k):.1f}' for w, k, _ in real)}'/>" if len(real) > 1 else ""
    if ahead:
        lines += f"<polyline class='l n' points='{' '.join(f'{px(w):.1f},{py(k):.1f}' for w, k, _ in (*real[-1:], *ahead))}'/>"
    dots, every = "", [*real, *ahead]
    for i, (w, k, reps) in enumerate(every):
        coming, light = i >= len(real), f.stage(w) == fuerza.LIGHT
        dots += f"<circle cx='{px(w):.1f}' cy='{py(k):.1f}' r='5' class='{'n' if coming else 's' if light else 'd'}'/>"
        if tight and not (i in (0, len(real) - 1, len(every) - 1) or light and not coming):  # en 12 semanas, solo los que dicen algo
            continue
        near = [n for j in (i - 1, i + 1) if 0 <= j < len(every) for n in [every[j][1]]]
        under = bool(near) and all(k < n for n in near)  # en un valle, los números van abajo
        first, second = (20, 33) if under else (-22, -10)
        dots += (f"<text x='{px(w):.1f}' y='{py(k) + first:.1f}' class='v{' n' if coming else ''}'>{gym.kg(k)}</text><text x='{px(w):.1f}' y='{py(k) + second:.1f}' class='r'>×{reps}</text>")
    now = max(done, default=0)
    axis = "".join(f"<text x='{px(w):.1f}' y='{H - 6}' class='w{' on' if w == now else ''}'>{w}</text>" for w in range(1, f.weeks + 1))
    said = ", ".join(f"semana {w}: {gym.kg(k)} kg por {r}" for w, k, r in real)
    return f"<svg class='fz-chart' viewBox='0 0 {W} {H}' role='img' aria-label='Tu serie más pesada de cada semana: {_e(said)}'>{grid}{lines}{dots}{axis}</svg>"


def _verdict(change: float) -> tuple[str, str]:
    if change >= fuerza.NOISE:
        return "Vas bien", "Un cambio de hasta 4% puede ser solo un buen día. El tuyo ya es más que eso."
    if change <= -fuerza.NOISE:
        return "Vienes más abajo que al partir", "Suele ser cansancio o dormir poco. El peso ya baja solo; si sigue así dos semanas, deja el foco y retómalo después."
    return "Todavía es pronto", "Un cambio de hasta 4% puede ser solo un buen día. Sigue: se nota con las semanas."


def _others(gains: Sequence[fuerza.Gain]) -> str:
    """Tus otros gimnasios, cada uno contra sí mismo."""
    rows = "".join(f"<li><span>{_e(g.label or 'En otra rutina')}</span><b>{g.last.said}</b><strong>{_pct(g.change) if g.first is not g.last else 'recién partes'}</strong></li>" for g in gains)
    return f"<ul class='fz-days fz-gyms'>{rows}</ul>" if rows else ""


def progress(a: Analysis, face: Face, step: float, first: progresion.Advice | None, routines: Sequence[progresion.RoutinePlan]) -> tuple[str, str]:
    """Lo que va en Progreso: (la tarjeta, lo que dice cerrada). ``step``: cuánto salta el peso. ``first``: lo que toca en tu próximo día pesado."""
    x = fuerza.now(a)
    if x is None:
        return "", ""
    f, gains = x.focus, fuerza.gains(x)
    top = f"<div class='fz-top'>{face(gym.safe_image(f.image))}<div><span class='fz-tag'>{'Terminaste' if x.ended else f'Semana {x.week} de {f.weeks}'}</span><b>{_e(short(f.name))}</b></div></div>"
    if x.ended:
        return top + _end(a, x, gains, face, routines), "terminaste"
    said = f"semana {x.week} de {f.weeks}"
    if x.hold:
        top += f"<p class='muted'>En pausa mientras cuidas {_e(x.hold)}. Esas semanas no cuentan: el foco te espera.</p>"
    if not gains:
        start = f" Parte con {gym.kg(first.weight)} kg × {(first.reps or (0,))[0]}." if first and first.weight else ""
        return f"<div class='fz'>{top}<p class='fz-lead'>Aquí verás cómo sube tu serie más pesada, semana a semana.</p><p class='muted'>Todavía no haces tu primer día pesado.{start}</p></div>", said
    g = gains[0]
    done = _weeks(x, g.last.home)
    ahead = [] if x.hold else fuerza.forecast(x, g.last.home, step)
    several = len({d.home for d in x.done}) > 1
    change = f"<p class='fz-gain'><b class='{'up' if g.change > 0 else ''}'>{_pct(g.change)} de fuerza</b> desde que partiste</p>" if g.first is not g.last else ""
    light = [w for w in done if f.stage(w) == fuerza.LIGHT]
    foot = "Kilos y repeticiones de cada semana." + (f" La {light[-1]} fue la suave." if light else "") + (" Punteado, lo que viene si subes a un ritmo normal." if ahead else "")
    title, why = _verdict(g.change) if g.first is not g.last else ("Buen comienzo", "Con tu próximo día pesado sabrás si subes.")
    coming = "".join(f"<div><small>Semana {w}</small><b>{'Prueba' if f.stage(w) == fuerza.TEST else f'{gym.kg(k)} × {r}'}</b>{'<i>suave</i>' if f.stage(w) == fuerza.LIGHT else ''}</div>" for w, k, r in ahead[:2])
    return (f"<div class='fz'>{top}<p class='muted'>Tu última serie pesada{f' en {_e(g.label)}' if several and g.label else ''}</p><p class='fz-big'>{g.last.said}</p>{change}"
            f"{chart(x, done, ahead)}<p class='muted'>{foot}</p>{_others(gains[1:])}<div class='fz-note'><b>{title}</b><p>{why}</p></div>"
            f"{f'<div class=fz-note><b>Qué viene</b><div class=fz-next>{coming}</div></div>' if coming else ''}</div>"), said


def _end(a: Analysis, x: fuerza.Now, gains: Sequence[fuerza.Gain], face: Face, routines: Sequence[progresion.RoutinePlan]) -> str:
    f, g, test = x.focus, gains[0], x.done[-1]
    up = g.first is not g.last
    typical = "En press de banca, gente entrenada suele ganar de 8 a 10%." if f.weeks == 8 and f.equipment == "barbell" and f.muscle == "chest" and up else ""
    if up and x.again:  # la segunda vez ya no se sube lo mismo
        typical = "Ya habías hecho este foco: lo normal es subir menos que la primera vez."
    elif up and abs(g.change) < fuerza.NOISE:
        typical = "Es un cambio chico: hasta 4% puede ser solo un buen o mal día."
    slower = "<p class='muted'>Si repites el mismo, lo normal es subir más lento que esta vez.</p>" if up and g.change >= fuerza.NOISE and not x.again else ""
    last = [d for d in x.done if d is not test]
    rest = (test.day - last[-1].day).days if last else 0
    came = f"La última semana hiciste menos series y dejaste {rest} días sin hacerlo, para llegar con fuerzas." if rest else ""
    done, found = _done(a), options(a, routines)
    images = gym.pictures(a.gym)
    others = [t for t, _ in _tiles(found, done) if t.key != f.key and t.key in done and _family(t) != next((_family(o) for o, _ in found if o.key == f.key), "")][:2]
    again = "".join([_tile(face, f.image, f"Otras {f.weeks} semanas", "desde tu peso nuevo", f"data-fz-again='{_e(f.key)}'"),
                     *(_tile(face, t.image or images.get(t.key, ""), short(t.name), done[t.key][1], f"data-fz-again='{_e(t.key)}' aria-label='{_e(t.name)}'") for t in others)])
    gain = f"<p class='fz-gain'><b class='fz-pct{' up' if g.change > 0 else ''}'>{_pct(g.change)}</b> de fuerza en {f.weeks} semanas</p>" if up else ""
    return (f"<div class='fz'><div class='fz-from'><div><small>Partiste con</small><b>{gym.kg(g.first.weight)} × {g.first.reps}</b></div><i aria-hidden='true'>→</i><div><small>Terminas con</small><b>{gym.kg(g.last.weight)} × {g.last.reps}</b></div></div>"
            f"{gain}"
            f"{f'<p class=muted>{typical}</p>' if typical else ''}{_others(gains[1:])}{f'<div class=fz-note><b>Cómo llegaste a la prueba</b><p>{came}</p></div>' if came else ''}"
            f"<h4>¿Y ahora?</h4>{slower}<div class='fz-grid'>{again}</div><button type='button' class='fz-stop' data-gym-set='{_data({'foco': {'cerrar': True}})}'>Volver a mi rutina normal</button></div>")
