# Escrito por Matías Hernán
"""El clima de tus salidas: qué temperatura había y cuánto te frenó.

De dónde sale: tu reloj guarda dónde partió cada salida y Open-Meteo (gratis, sin cuenta) sabe qué temperatura hubo ahí cada hora. Se le
manda solo el lugar redondeado a unos 10 km, la altura redondeada a 50 m y meses completos: nunca tu nombre, tu recorrido ni qué días corriste. Lo
pide quien actualiza tus datos (sync.py), nunca el teléfono, y una sola vez por salida. Contra 11 aeropuertos se equivocó cerca de 1 °C (2 en uno); en
el viento falla mucho más, así que el viento no se usa.

Cuánto frena, al mismo pulso: nada hasta ``COMFORT`` °C y, desde ahí, un tanto por ciento por grado. Los estudios dan el punto de partida
(``PULSE`` ± ``PULSE_SD``):

* 14 personas pedaleando 45 min al 70%: el pulso subió cerca de 1 latido por °C (Jenkins y cols., 2023), un 0,7% de los latidos sobre el reposo.
* 10 personas entrenadas, a 30 °C y no a 19: un 7% más lentas en el umbral aeróbico, con casi el mismo pulso (Hunter y cols., 2026).
* 1.258 competencias: lo mejor se corre entre 10 y 17,5 °C, y por cada °C fuera de ahí se pierde de 0,3 a 0,4% (Mantzios y cols., 2022).
* A fondo, 15 aficionados perdieron un 4% entre 21 y 34 °C (Leslie y cols., 2024): de ahí ``EFFORT``, lo que cuesta un tramo rápido.

Después manda lo tuyo: con tus salidas se mide tu propio tanto por ciento, sin mezclarlo con lo que mejoraste en esos meses ni con lo fuerte que
corriste, y los dos se promedian según cuánto se sabe de cada uno (``learn``). Con pocas salidas calurosas pesan los estudios; con muchas, las tuyas.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any
from urllib.request import Request, urlopen

from . import db
from .efficiency import EFFICIENCY_TYPES
from .formats import fmt

KEY = "clima"  # en meta: {"apagado": true} si no quieres que se pregunte
SOURCE = "Open-Meteo.com"
RECENT = "https://historical-forecast-api.open-meteo.com/v1/forecast"
OLD, OLD_UNTIL = "https://archive-api.open-meteo.com/v1/archive", date(2022, 1, 1)
AGENT = "app-de-entrenamiento"  # genérico: no dice de quién es
PLACE, HEIGHT = 1, 50.0  # decimales de la latitud y la longitud (unos 10 km), y metros de la altura
JOIN_DAYS = 62  # dos temporadas en el mismo lugar se piden juntas si las separa menos que esto
BATCH, MOST = 10, 4  # lugares por pedido y pedidos por actualización
RETRY = (3, 8)  # segundos: si no contesta, se espera eso y se insiste
GIVE_UP = 5  # días: si para entonces no hay dato, no se vuelve a preguntar
STAMP = "%Y-%m-%dT%H:00"  # así nombra el servicio cada hora
MOMENTS = 5  # cuántos momentos de la salida se promedian

COMFORT, HOTTEST = 15.0, 35.0  # °C: hasta ahí no frena, y desde ahí ya no se calcula más
PULSE, PULSE_SD = 0.5, 0.3  # % más lento por °C, al mismo pulso
EFFORT = 0.3  # % por °C, en un tramo a fondo
DRY, WET, FULL_WET = 12.3, 0.4, 25.0  # hPa de humedad que ya no se notan; °C que suma cada hPa de más, y desde qué temperatura pesa entero
COLD, WARM, HOT = 5.0, 20.0, 25.0  # °C que se sienten: hasta ahí, mucho frío; desde ahí, cálido y caluroso
HUMID, MOVED = 1.5, 4.0  # °C: desde cuánto se nombra la humedad, y un cambio de temperatura durante la salida
KNOT_DAYS = 60  # tu forma puede cambiar de rumbo cada dos meses: eso no se confunde con el calor
ENOUGH, ENOUGH_HOT = 20, 5  # salidas, y de ellas cálidas, para medir lo tuyo
OWN = 0.5  # desde qué peso manda lo tuyo

Post = Callable[[str, bytes], Any]


@dataclass(frozen=True)
class Weather:
    """El aire de una salida."""

    temp: float  # °C, el promedio
    dew: float | None = None  # punto de rocío: la humedad que de verdad estorba al sudor
    first: float | None = None  # al partir y al terminar
    last: float | None = None

    @property
    def damp(self) -> float:
        """Cuántos °C suma la humedad. En un ensayo, 20 hPa más de vapor costaron lo mismo que unos 9 °C (Jenkins y cols., 2023), a 36 °C: con menos
        calor pesa menos."""
        if self.dew is None or self.temp <= COMFORT:
            return 0.0
        vapour = 6.105 * math.exp(17.27 * self.dew / (237.7 + self.dew))
        return max(0.0, vapour - DRY) * WET * min(1.0, (self.temp - COMFORT) / (FULL_WET - COMFORT))

    @property
    def felt(self) -> float:
        return self.temp + self.damp

    @property
    def excess(self) -> float:
        """Los °C que frenan."""
        return max(0.0, min(self.felt, HOTTEST) - COMFORT)

    @property
    def word(self) -> str:
        return next(word for top, word in ((COLD, "mucho frío"), (COMFORT, "fresco"), (WARM, "templado"), (HOT, "cálido"), (30, "caluroso"), (99, "mucho calor")) if self.felt < top)

    @property
    def warm(self) -> bool:
        return self.felt >= WARM

    @property
    def said(self) -> str:
        """«27 °C» o, si la humedad pesó, «27 °C y húmedo»."""
        return f"{fmt(self.temp, 0)} °C{' y húmedo' if self.damp >= HUMID else ''}"

    @property
    def note(self) -> str:
        """Lo que va al lado: «caluroso; partiste con 22 y terminaste con 29»."""
        moved = self.first is not None and self.last is not None and abs(self.last - self.first) >= MOVED
        return self.word + (f"; partiste con {fmt(self.first, 0)} y terminaste con {fmt(self.last, 0)}" if moved else "")


@dataclass(frozen=True)
class Heat:
    """Cuánto te frena el calor, al mismo pulso."""

    slope: float = PULSE  # % por °C sobre COMFORT: lo que se usa
    own: float | None = None  # lo que dicen solo tus salidas, y su margen
    margin: float | None = None
    runs: int = 0  # salidas con temperatura
    warm: int = 0  # y de ellas, cálidas

    @property
    def share(self) -> float:
        """Cuánto pesa lo tuyo, de 0 a 1."""
        return 0.0 if not self.margin else (1 / self.margin**2) / (1 / self.margin**2 + 1 / PULSE_SD**2)

    @property
    def mine(self) -> bool:
        return self.share >= OWN

    def loss(self, w: Weather | None) -> float:
        """Qué parte de tu velocidad se llevó el calor, al mismo pulso."""
        return self.at(w.excess) if w is not None else 0.0

    def at(self, excess: float) -> float:
        return self.slope * excess / 100


def effort_loss(w: Weather | None) -> float:
    """Lo mismo en un tramo rápido, donde aprietas igual."""
    return EFFORT * w.excess / 100 if w is not None else 0.0


def seconds(speed: float, loss: float) -> int:
    """Esa pérdida, en segundos por km de quien va a esa velocidad."""
    return round(1000 / speed * loss) if speed > 0 else 0


# ------------------------------------------------------------------ cuánto te frena a ti


def _solve(rows: Sequence[Sequence[float]], ys: Sequence[float]) -> tuple[list[float], list[float], list[float]] | None:
    """Mínimos cuadrados: (coeficientes, sus márgenes, lo que falta explicar). None si las columnas se repiten."""
    k, n = len(rows[0]), len(rows)
    if n <= k + 2:
        return None
    size = [math.sqrt(sum(r[i] ** 2 for r in rows)) or 1.0 for i in range(k)]
    grid = [[sum(r[i] * r[j] for r in rows) / size[i] / size[j] for j in range(k)] + [float(i == j) for j in range(k)] for i in range(k)]
    for i in range(k):
        best = max(range(i, k), key=lambda r: abs(grid[r][i]))
        if abs(grid[best][i]) < 1e-9:
            return None
        grid[i], grid[best] = grid[best], grid[i]
        grid[i] = [v / grid[i][i] for v in grid[i]]
        for r in range(k):
            if r != i and grid[r][i]:
                grid[r] = [a - grid[r][i] * b for a, b in zip(grid[r], grid[i])]
    inverse = [row[k:] for row in grid]
    right = [sum(r[i] * y for r, y in zip(rows, ys)) / size[i] for i in range(k)]
    found = [sum(inverse[i][j] * right[j] for j in range(k)) / size[i] for i in range(k)]
    left = [y - sum(b * v for b, v in zip(found, r)) for r, y in zip(rows, ys)]
    spread = sum(e * e for e in left) / (n - k)
    return found, [math.sqrt(max(spread * inverse[i][i], 0.0)) / size[i] for i in range(k)], left


def learn(runs: Sequence[tuple[date, float, float, Weather | None]]) -> Heat:
    """Tu tanto por ciento, con (día, metros por latido, pulso, clima) de cada salida."""
    known = sorted((r for r in runs if r[3] is not None and r[1] > 0), key=lambda r: r[0])
    warm = sum(w.warm for *_, w in known if w)
    base = Heat(runs=len(known), warm=warm)
    if len(known) < ENOUGH or warm < ENOUGH_HOT:
        return base
    first, beat = known[0][0], median(r[2] for r in known)
    span = (known[-1][0] - first).days
    knots = [span * i / n for n in (max(1, round(span / KNOT_DAYS)),) for i in range(n)]
    rows = [[1.0, hr - beat, w.excess, *(max(0.0, (day - first).days - k) for k in knots)] for day, _, hr, w in known if w]
    ys = [math.log(ef) for _, ef, _, _ in known]
    found = _solve(rows, ys)
    if found is None:
        return base
    noise = 1.4826 * median(abs(e) for e in found[2])  # una salida rara (un trote con el perro) no manda
    keep = [i for i, e in enumerate(found[2]) if abs(e) <= 3 * noise] if noise else list(range(len(ys)))
    if len(keep) < len(ys):
        found = _solve([rows[i] for i in keep], [ys[i] for i in keep]) or found
    own, margin = -100 * found[0][2], 100 * found[1][2]
    if not margin > 0:
        return base
    mine, theirs = 1 / margin**2, 1 / PULSE_SD**2
    return Heat(min(max((own * mine + PULSE * theirs) / (mine + theirs), 0.0), 1.2), own, margin, len(known), warm)


# ------------------------------------------------------------------ guardar y leer


def on(conn: sqlite3.Connection) -> bool:
    try:
        return not (json.loads(db.get_meta(conn, KEY) or "{}") or {}).get("apagado")
    except (ValueError, AttributeError):
        return True


def switch(conn: sqlite3.Connection, active: bool) -> None:
    db.set_meta(conn, KEY, json.dumps({} if active else {"apagado": True}))
    conn.commit()


def load(conn: sqlite3.Connection) -> dict[int, Weather]:
    """El clima guardado de cada salida. Vacío si lo apagaste."""
    if not on(conn):
        return {}
    try:
        rows = conn.execute("SELECT activity_id, temp, dew, first, last FROM weather WHERE temp IS NOT NULL").fetchall()
    except sqlite3.OperationalError:  # una base de antes, abierta sin db.connect
        return {}
    return {r[0]: Weather(r[1], r[2], r[3], r[4]) for r in rows}


# ------------------------------------------------------------------ traerlo


@dataclass(frozen=True)
class Outing:
    activity_id: int
    start: datetime  # UTC
    seconds: float
    place: tuple[float, float]  # ya redondeado
    height: float | None

    @property
    def end(self) -> datetime:
        return self.start + timedelta(seconds=self.seconds)


def urllib_post(url: str, data: bytes) -> Any:
    request = Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": AGENT}, method="POST")  # el lugar va adentro, no en la dirección
    for wait in (*RETRY, None):
        try:
            with urlopen(request, timeout=20) as response:  # noqa: S310 - dirección fija
                return json.loads(response.read().decode("utf-8"))
        except OSError as exc:  # sin conexión, demora o una respuesta de error
            code = getattr(exc, "code", 503)
            if wait is None or (code < 500 and code != 429):  # lo que está mal pedido no mejora insistiendo
                raise
            time.sleep(wait)
    raise AssertionError("no se llega aquí")


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def pending(conn: sqlite3.Connection) -> list[Outing]:
    """Las salidas al aire libre, con lugar, que todavía no tienen clima. La más nueva primero."""
    return _outings(conn, "activity_id NOT IN (SELECT activity_id FROM weather)")


def last_place(conn: sqlite3.Connection, since: date) -> Outing | None:
    """Tu última salida al aire libre desde ese día: ahí es donde corres."""
    return next(iter(_outings(conn, "start_gmt >= ?", since.isoformat())), None)


def rounded(height: float) -> float:
    return round(height / HEIGHT) * HEIGHT


def _outings(conn: sqlite3.Connection, only: str, *values: str) -> list[Outing]:
    marks = ", ".join("?" * len(EFFICIENCY_TYPES))
    rows = conn.execute(f"SELECT activity_id, start_gmt, duration_s, raw_json FROM activities WHERE type_key IN ({marks}) AND start_gmt IS NOT NULL "
                        f"AND {only} ORDER BY start_gmt DESC", [*sorted(EFFICIENCY_TYPES), *values]).fetchall()
    out = []
    for r in rows:
        raw = json.loads(r["raw_json"] or "{}")
        lat, lon = _number(raw.get("startLatitude")), _number(raw.get("startLongitude"))
        if lat is None or lon is None or (not lat and not lon):
            continue
        height = _number(raw.get("minElevation"))
        out.append(Outing(r["activity_id"], datetime.fromisoformat(r["start_gmt"][:19]), max(r["duration_s"] or 0.0, 60.0),
                          (round(lat, PLACE) + 0.0, round(lon, PLACE) + 0.0), height))
    return out


def _month(day: date, last: bool) -> date:
    """El primer o el último día de ese mes."""
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1) if last else day.replace(day=1)


@dataclass(frozen=True)
class Ask:
    """Un lugar y unos meses completos."""

    url: str
    place: tuple[float, float]
    height: float | None
    since: date
    until: date
    outings: tuple[Outing, ...]


def asks(found: Sequence[Outing], today: date) -> list[Ask]:
    """Lo que hay que preguntar: por lugar y por temporada, y siempre meses enteros."""
    groups: dict[tuple[str, tuple[float, float]], list[Outing]] = defaultdict(list)
    for o in found:
        groups[OLD if o.end.date() < OLD_UNTIL else RECENT, o.place].append(o)
    out = []
    for (url, place), items in groups.items():
        items.sort(key=lambda o: o.start)
        seasons = [[items[0]]]
        for o in items[1:]:
            if (o.start - seasons[-1][-1].start).days <= JOIN_DAYS:
                seasons[-1].append(o)
            else:
                seasons.append([o])
        for season in seasons:
            heights = [o.height for o in season if o.height is not None]
            until = _month(season[-1].end.date(), True)
            out.append(Ask(url, place, rounded(median(heights)) if heights else None, _month(season[0].start.date(), False),
                           min(until, today + timedelta(days=1)), tuple(season)))  # mañana: de noche, en UTC ya es el otro día
    return sorted(out, key=lambda x: x.outings[-1].start, reverse=True)


def _body(items: Sequence[Ask]) -> bytes:
    data: dict[str, Any] = {"latitude": [x.place[0] for x in items], "longitude": [x.place[1] for x in items], "hourly": ["temperature_2m", "dew_point_2m"],
                            "start_date": [x.since.isoformat() for x in items], "end_date": [x.until.isoformat() for x in items]}
    if all(x.height is not None for x in items):
        data["elevation"] = [x.height for x in items]
    return json.dumps(data).encode()


def _between(hours: Mapping[str, tuple[float, float | None]], at: datetime) -> tuple[float, float | None] | None:
    """La temperatura y el rocío a esa hora, entre una medida y la que sigue."""
    base = at.replace(minute=0, second=0, microsecond=0)
    a, b = (hours.get(x.strftime(STAMP)) for x in (base, base + timedelta(hours=1)))
    if a is None or b is None:
        return a or b
    part = (at - base).total_seconds() / 3600
    return a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part if a[1] is not None and b[1] is not None else None


def column(answer: Any, name: str) -> dict[str, float]:
    """Una de las medidas que contestó el servicio, por hora."""
    hourly = answer.get("hourly") if isinstance(answer, Mapping) else None
    if not isinstance(hourly, Mapping):
        return {}
    return {str(t): v for t, x in zip(hourly.get("time") or [], hourly.get(name) or []) if (v := _number(x)) is not None}


def by_hour(answer: Any) -> dict[str, tuple[float, float | None]]:
    """La temperatura y el punto de rocío de cada hora."""
    dews = column(answer, "dew_point_2m")
    return {t: (v, dews.get(t)) for t, v in column(answer, "temperature_2m").items()}


def read(answer: Any, outing: Outing) -> Weather | None:
    """El clima de una salida, con lo que contestó el servicio para su lugar."""
    return average(by_hour(answer), outing.start, outing.seconds)


def average(hours: Mapping[str, tuple[float, float | None]], start: datetime, seconds: float) -> Weather | None:
    """El aire que hubo, o que habrá, en ese rato."""
    seen = [_between(hours, start + timedelta(seconds=seconds * i / (MOMENTS - 1))) for i in range(MOMENTS)]
    if any(x is None for x in seen):
        return None
    dew = [d for _, d in seen if d is not None]  # type: ignore[misc]
    return Weather(round(sum(t for t, _ in seen) / MOMENTS, 1), round(sum(dew) / len(dew), 1) if len(dew) == MOMENTS else None,  # type: ignore[misc]
                   round(seen[0][0], 1), round(seen[-1][0], 1))  # type: ignore[index]


def refresh(conn: sqlite3.Connection, today: date, *, post: Post | None = None) -> int:
    """Pregunta el clima de las salidas que no lo tienen y lo guarda. Devuelve cuántas quedaron con clima."""
    if not on(conn) or not (waiting := pending(conn)):
        return 0
    post, done = post or urllib_post, 0
    by_url: dict[str, list[Ask]] = defaultdict(list)
    for x in asks(waiting, today):
        # sin altura no se puede mezclar con las que la traen: van en otro pedido
        by_url[f"{x.url} {x.height is None}"].append(x)
    batches = [items[i:i + BATCH] for items in by_url.values() for i in range(0, len(items), BATCH)]
    for batch in batches[:MOST]:
        answer = post(batch[0].url, _body(batch))
        places = answer if isinstance(answer, list) else [answer]
        if len(places) != len(batch):
            raise ValueError("el servicio del clima contestó otra cantidad de lugares")
        for ask, found in zip(batch, places):
            for o in ask.outings:
                w = read(found, o)
                if w is None and (today - o.end.date()).days < GIVE_UP:
                    continue  # todavía puede llegar
                db.upsert(conn, "weather", {"activity_id": o.activity_id, "temp": w.temp if w else None, "dew": w.dew if w else None, "first": w.first if w else None,
                                            "last": w.last if w else None, "fetched_at": db.now_iso()}, "activity_id")
                done += w is not None
        conn.commit()
    return done
