# Escrito por Matías Hernán
"""Hevy: tus entrenamientos de gimnasio (series, pesos y esfuerzo) dentro de Pulsar.

Dos formas de traerlos, para cada perfil:
  * con la llave de la API de Hevy (necesita Hevy Pro; se crea en hevy.com → Settings → Developer):
    Pulsar trae lo nuevo solo, cada vez que actualiza;
  * importando el archivo que exporta la app de Hevy (Perfil → Ajustes → Exportar e importar datos →
    Exportar entrenamientos), sin Hevy Pro. Cada archivo nuevo reemplaza al anterior.

Si un entrenamiento llega por las dos vías, queda el de la API. La llave se guarda junto a la sesión de
Garmin del perfil (fuera de OneDrive; en la nube, dentro del almacén cifrado) y nunca se registra.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from . import catalogo, db, gym

API = "https://api.hevyapp.com"
KEY_FILE = "hevy.json"
USER_AGENT = "Pulsar"
PAGE_SIZE = 10  # el máximo que acepta la API para entrenamientos y cambios
TEMPLATE_PAGE_SIZE = 100
TEMPLATE_DAYS = 1
META_TEMPLATES = "hevy_ejercicios"  # cuándo se pidió la lista de ejercicios
TIMEOUT_S = 30
RETRIES = 3
EVENTS_MARGIN = timedelta(days=1)  # se repiten los cambios del último día: guardar dos veces no daña
SAME_WORKOUT = timedelta(minutes=3)  # dos registros que empiezan con esta diferencia son el mismo entrenamiento
LBS = 0.45359237
MILE = 1609.344
KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{15,79}$")

META_SINCE = "hevy_desde"  # desde cuándo pedir cambios a la API (UTC)
META_SYNCED = "hevy_actualizado"  # última vez que se trajo algo (hora local)
META_PROBLEM = "hevy_problema"  # por qué falló la última vez con la llave ("" si anduvo)
META_FILE = "hevy_archivo"  # cuándo se importó el último archivo

SET_TYPES = {
    "normal": "normal", "warmup": "warmup", "warm_up": "warmup", "warm-up": "warmup", "calentamiento": "warmup",
    "failure": "failure", "fallo": "failure", "dropset": "dropset", "drop_set": "dropset", "drop set": "dropset",
}
MONTHS = {
    "jan": 1, "january": 1, "ene": 1, "enero": 1,
    "feb": 2, "february": 2, "febrero": 2,
    "mar": 3, "march": 3, "marzo": 3,
    "apr": 4, "april": 4, "abr": 4, "abril": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "june": 6, "junio": 6,
    "jul": 7, "july": 7, "julio": 7,
    "aug": 8, "august": 8, "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "september": 9, "set": 9, "septiembre": 9, "setiembre": 9,
    "oct": 10, "october": 10, "octubre": 10,
    "nov": 11, "november": 11, "noviembre": 11,
    "dec": 12, "december": 12, "dic": 12, "diciembre": 12,
}
_CLOCK = r"(\d{1,2}):(\d{2})(?::\d{2})?(?:\s?([ap])\s?m)?$"
_DATE_PATTERNS = (
    ("iso", re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})[ t](\d{1,2}):(\d{2})(?::(\d{2}))?")),
    ("dmy", re.compile(r"^(\d{1,2}) ([a-z]+),? (\d{4}),? " + _CLOCK)),  # 8 Dec 2023, 18:03 (el formato actual)
    ("mdy", re.compile(r"^([a-z]+) (\d{1,2}),? (\d{4}),? " + _CLOCK)),  # Dec 8, 2023, 6:03 PM (exportaciones antiguas)
    ("num", re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4}),? " + _CLOCK)),
)

REJECTED = ("Hevy no aceptó la llave. Revisa que la copiaste completa: se crea en hevy.com → Settings → Developer y "
            "necesita Hevy Pro.")
NOT_A_KEY = "Esa no parece una llave de Hevy. Cópiala completa desde hevy.com → Settings → Developer."
NOT_AN_EXPORT = ("Este archivo no parece una exportación de entrenamientos de Hevy. En la app de Hevy: Perfil → "
                 "Ajustes → Exportar e importar datos → Exportar entrenamientos.")


class HevyError(RuntimeError):
    """Algo falló al hablar con Hevy. El mensaje se puede mostrar tal cual."""


class KeyRejected(HevyError):
    """Hevy no aceptó la llave (equivocada, borrada o sin Hevy Pro)."""


class FileError(ValueError):
    """El archivo no es una exportación de Hevy que Pulsar entienda. El mensaje se puede mostrar tal cual."""


# ------------------------------------------------------------------ la API

# (url, cabeceras) para leer; (url, cabeceras, método, cuerpo) para escribir una rutina
Transport = Callable[..., tuple[int, bytes, Mapping[str, str]]]


def urllib_transport(url: str, headers: Mapping[str, str], method: str = "GET",
                     data: bytes | None = None) -> tuple[int, bytes, Mapping[str, str]]:
    try:
        request = Request(url, data=data, headers=dict(headers), method=method)
        with urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310 - URL fija
            return response.status, response.read(), dict(response.headers)
    except HTTPError as exc:
        return exc.code, exc.read() or b"", dict(exc.headers or {})


def _retry_after(headers: Mapping[str, str]) -> float | None:
    for name, value in headers.items():
        if name.lower() == "retry-after":
            try:
                return max(float(value), 0.0)
            except ValueError:
                return None
    return None


class HevyApi:
    """Lo que Pulsar le pide a la API pública de Hevy (https://developers.hevy.com/docs): leer tus entrenamientos y,
    solo cuando lo pides, guardar una rutina en la carpeta «Pulsar»."""

    def __init__(self, key: str, *, transport: Transport = urllib_transport, sleep: Callable[[float], None] = time.sleep,
                 base: str = API) -> None:
        self._key = key
        self.transport = transport
        self.sleep = sleep
        self.base = base.rstrip("/")

    def __repr__(self) -> str:  # que la llave no aparezca nunca en un registro
        return "HevyApi(llave oculta)"

    def get(self, path: str, **query: Any) -> Any:
        url = f"{self.base}{path}" + (f"?{urlencode(query)}" if query else "")
        headers = {"api-key": self._key, "Accept": "application/json", "User-Agent": USER_AGENT}
        for attempt in range(RETRIES + 1):
            try:
                status, body, answer = self.transport(url, headers)
            except (URLError, OSError) as exc:
                if attempt < RETRIES:
                    self.sleep(2.0 * 2 ** attempt)
                    continue
                raise HevyError("No se pudo conectar con Hevy. Revisa tu conexión y vuelve a intentar.") from exc
            if status == 200:
                try:
                    return json.loads(body or b"null")
                except ValueError as exc:
                    raise HevyError("Hevy respondió algo que Pulsar no entiende. Vuelve a intentar más tarde.") from exc
            if status in (401, 403):
                raise KeyRejected(REJECTED)
            if status == 404:
                return None
            if status == 429 or status >= 500:
                if attempt < RETRIES:
                    self.sleep(min(_retry_after(answer) or 2.0 * 2 ** attempt, 60.0))
                    continue
                raise HevyError("Hevy está limitando las consultas. Vuelve a intentar en unos minutos." if status == 429
                                else "Hevy tiene problemas en este momento. Vuelve a intentar en un rato.")
            raise HevyError(f"Hevy respondió {status}. Vuelve a intentar más tarde.")
        raise HevyError("No se pudo conectar con Hevy.")  # no se llega aquí

    def _write(self, method: str, path: str, body: Mapping[str, Any], what: str = "la rutina") -> Any:
        """Crea (POST) o reemplaza (PUT) algo en Hevy. Crear no se repite a ciegas: podría quedar duplicado."""
        headers = {"api-key": self._key, "Accept": "application/json", "Content-Type": "application/json",
                   "User-Agent": USER_AGENT}
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        for attempt in range(RETRIES + 1):
            try:
                status, raw, answer = self.transport(f"{self.base}{path}", headers, method, data)
            except (URLError, OSError) as exc:
                if method == "PUT" and attempt < RETRIES:
                    self.sleep(2.0 * 2 ** attempt)
                    continue
                raise HevyError(f"Se cortó la conexión con Hevy. Mira en Hevy si {what} llegó y, si no, vuelve a "
                                "intentar.") from exc
            try:
                found = json.loads(raw or b"null")
            except ValueError:
                found = None
            if status in (200, 201):
                return found if found is not None else {}  # a veces confirma sin devolver la rutina
            detail = found if isinstance(found, dict) else {}
            if status == 403 and "limit" in str(detail.get("error", "")):
                raise HevyError("Llegaste al máximo de rutinas de tu cuenta de Hevy: sin Pro son 4. Borra una en Hevy y "
                                "vuelve a intentar.")
            if status in (401, 403):
                raise KeyRejected(REJECTED)
            if status == 404:
                return None
            if (status == 429 or (status >= 500 and method == "PUT")) and attempt < RETRIES:
                self.sleep(min(_retry_after(answer) or 2.0 * 2 ** attempt, 60.0))
                continue
            if status == 429 or status >= 500:
                raise HevyError("Hevy está ocupado en este momento. Vuelve a intentar en unos minutos.")
            reason = str(detail.get("error") or detail.get("message") or "").strip()[:200]
            raise HevyError(f"Hevy no aceptó {what} ({status}{': ' + reason if reason else ''}).")
        raise HevyError("No se pudo conectar con Hevy.")  # no se llega aquí

    def _pages(self, path: str, key: str, size: int, **query: Any) -> Iterator[dict[str, Any]]:
        page = 1
        while True:
            data = self.get(path, page=page, pageSize=size, **query)
            items = data.get(key) if isinstance(data, dict) else None
            if not items:
                return
            yield from (item for item in items if isinstance(item, dict))
            if page >= int(data.get("page_count") or 0):
                return
            page += 1

    def workout_count(self) -> int:
        data = self.get("/v1/workouts/count")
        return int(data.get("workout_count") or 0) if isinstance(data, dict) else 0

    def workouts(self) -> Iterator[dict[str, Any]]:
        return self._pages("/v1/workouts", "workouts", PAGE_SIZE)

    def events(self, since: str) -> Iterator[dict[str, Any]]:
        return self._pages("/v1/workouts/events", "events", PAGE_SIZE, since=since)

    def templates(self) -> Iterator[dict[str, Any]]:
        return self._pages("/v1/exercise_templates", "exercise_templates", TEMPLATE_PAGE_SIZE)

    # Rutinas: solo las usa «Mandar a Hevy» (rutinas.py).

    def routines(self) -> Iterator[dict[str, Any]]:
        return self._pages("/v1/routines", "routines", PAGE_SIZE)

    def folders(self) -> Iterator[dict[str, Any]]:
        return self._pages("/v1/routine_folders", "routine_folders", PAGE_SIZE)

    def create_folder(self, title: str) -> Any:
        """Crea una carpeta de rutinas y devuelve su número."""
        answer = self._write("POST", "/v1/routine_folders", {"routine_folder": {"title": title}})
        folder = answer.get("routine_folder", answer) if isinstance(answer, dict) else {}
        if folder.get("id") is None:
            raise HevyError("Hevy no devolvió la carpeta nueva. Vuelve a intentar.")
        return folder["id"]

    def create_workout(self, workout: Mapping[str, Any]) -> None:
        """Deja en Hevy un entrenamiento ya hecho (registro.py)."""
        if self._write("POST", "/v1/workouts", {"workout": workout}, "el entrenamiento") is None:
            raise HevyError("Hevy no aceptó el entrenamiento.")

    def create_routine(self, routine: Mapping[str, Any]) -> None:
        if self._write("POST", "/v1/routines", {"routine": routine}) is None:
            raise HevyError("Hevy no aceptó la rutina.")

    def update_routine(self, routine_id: str, routine: Mapping[str, Any]) -> bool:
        """Reemplaza una rutina. False si ya no existe (la borraste en Hevy)."""
        return self._write("PUT", f"/v1/routines/{quote(routine_id, safe='')}", {"routine": routine}) is not None


# Lo que Hevy entregaba de un entrenamiento al escribir esto. Si aparece algo más (por ejemplo, tu pulso), conviene saberlo.
KNOWN_FIELDS = frozenset({
    "id", "title", "routine_id", "description", "start_time", "end_time", "updated_at", "created_at", "exercises",
    "exercises.index", "exercises.title", "exercises.notes", "exercises.exercise_template_id", "exercises.superset_id",
    "exercises.sets", "exercises.sets.index", "exercises.sets.type", "exercises.sets.weight_kg", "exercises.sets.reps",
    "exercises.sets.distance_meters", "exercises.sets.duration_seconds", "exercises.sets.rpe", "exercises.sets.custom_metric"})


def fields(value: Any, prefix: str = "") -> set[str]:
    """Los nombres de los campos de una respuesta, nunca sus valores."""
    if isinstance(value, Mapping):
        found = set()
        for key, inner in value.items():
            name = f"{prefix}{str(key)[:40]}"
            found |= {name} | fields(inner, name + ".")
        return found
    return set().union(*(fields(x, prefix) for x in value)) if isinstance(value, list) else set()


def new_fields(api: HevyApi) -> tuple[str, list[str]]:
    """(día, campos que Pulsar no conoce) de tu último entrenamiento, en la lista y en su detalle."""
    last = next(iter(api.workouts()), None)
    if last is None:
        return "", []
    detail = api.get(f"/v1/workouts/{quote(str(last.get('id') or ''), safe='')}")
    if isinstance(detail, Mapping) and isinstance(detail.get("workout"), Mapping):
        detail = detail["workout"]
    return str(last.get("start_time") or "")[:10], sorted((fields(last) | fields(detail)) - KNOWN_FIELDS)


# ------------------------------------------------------------------ la llave


def key_file(token_dir: Path) -> Path:
    return token_dir / KEY_FILE


def clean_key(text: str | None) -> str | None:
    key = re.sub(r"\s+", "", str(text or "")).strip("'\"")
    return key if KEY_PATTERN.match(key) else None


def read_key(token_dir: Path) -> str | None:
    try:
        data = json.loads(key_file(token_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return clean_key(data.get("llave")) if isinstance(data, dict) else None


def has_key(token_dir: Path) -> bool:
    return read_key(token_dir) is not None


def save_key(token_dir: Path, key: str) -> None:
    token_dir.mkdir(parents=True, exist_ok=True)
    target = key_file(token_dir)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps({"llave": key, "desde": datetime.now().isoformat(timespec="seconds")}),
                         encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, target)


def remove_key(token_dir: Path) -> bool:
    path = key_file(token_dir)
    if path.is_file():
        path.unlink()
        return True
    return False


# --------------------------------------------------------------- guardar


@dataclass(frozen=True)
class SetRow:
    exercise_idx: int
    set_idx: int
    exercise: str
    template_id: str | None
    set_type: str
    weight_kg: float | None
    reps: float | None
    distance_m: float | None
    duration_s: float | None
    rpe: float | None


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    text = str(value).strip().replace(" ", "").replace(" ", "")
    if not text:
        return None
    if "," in text and "." in text:  # 1.234,5 o 1,234.5
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _rpe(value: Any) -> float | None:
    number = _num(value)
    return number if number is not None and 1.0 <= number <= 10.0 else None


def _set_type(value: Any) -> str:
    return SET_TYPES.get(str(value or "").strip().lower(), "normal")


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _utc(text: Any) -> datetime | None:
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _local(moment: datetime) -> datetime:
    """Hora local de este computador (en la nube, la zona del flujo de trabajo), sin zona."""
    return moment.astimezone().replace(tzinfo=None)


def _write(conn: Any, *, workout_id: str, title: str, start: datetime, end: datetime | None, start_utc: str | None,
           source: str, updated_at: str | None, sets: Iterable[SetRow]) -> int:
    db.upsert(conn, "hevy_workouts", {
        "workout_id": workout_id, "title": title, "date": start.date().isoformat(), "start_local": _iso(start),
        "end_local": _iso(end) if end else None, "start_utc": start_utc, "source": source, "updated_at": updated_at,
        "synced_at": db.now_iso(),
    }, "workout_id")
    conn.execute("DELETE FROM hevy_sets WHERE workout_id = ?", (workout_id,))
    rows = [(workout_id, s.exercise_idx, s.set_idx, s.exercise, s.template_id, s.set_type, s.weight_kg, s.reps,
             s.distance_m, s.duration_s, s.rpe) for s in sets]
    conn.executemany(
        "INSERT INTO hevy_sets (workout_id, exercise_idx, set_idx, exercise, template_id, set_type, weight_kg, reps, "
        "distance_m, duration_s, rpe) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return len(rows)


def _near(start: datetime) -> tuple[str, str]:
    return _iso(start - SAME_WORKOUT), _iso(start + SAME_WORKOUT)


def store_api_workout(conn: Any, workout: Mapping[str, Any]) -> bool | None:
    """Guarda (o reemplaza) un entrenamiento que llegó por la API. True si es nuevo; None si no se pudo leer."""
    workout_id = str(workout.get("id") or "").strip()
    start_utc = _utc(workout.get("start_time"))
    if not workout_id or start_utc is None:
        return None
    end_utc = _utc(workout.get("end_time"))
    start = _local(start_utc)
    new = conn.execute("SELECT 1 FROM hevy_workouts WHERE workout_id = ?", (workout_id,)).fetchone() is None
    # si ese mismo entrenamiento ya estaba importado del archivo, o lo hiciste en Pulsar y lo mandaste, queda solo esta versión
    conn.execute("DELETE FROM hevy_workouts WHERE source IN ('archivo', 'pulsar') AND start_local BETWEEN ? AND ?", _near(start))
    sets: list[SetRow] = []
    for e, exercise in enumerate(workout.get("exercises") or []):
        if not isinstance(exercise, Mapping):
            continue
        name = " ".join(str(exercise.get("title") or "").split()) or "Ejercicio"
        template = str(exercise.get("exercise_template_id") or "") or None
        for s, item in enumerate(exercise.get("sets") or []):
            if isinstance(item, Mapping):
                sets.append(SetRow(e, s, name, template, _set_type(item.get("type")), _num(item.get("weight_kg")),
                                   _num(item.get("reps")), _num(item.get("distance_meters")),
                                   _num(item.get("duration_seconds")), _rpe(item.get("rpe"))))
    _write(conn, workout_id=workout_id, title=" ".join(str(workout.get("title") or "").split()), start=start,
           end=_local(end_utc) if end_utc else None, start_utc=_iso(start_utc.astimezone(timezone.utc)),
           source="api", updated_at=str(workout.get("updated_at") or "") or None, sets=sets)
    return new


def delete_workout(conn: Any, workout_id: str) -> int:
    return conn.execute("DELETE FROM hevy_workouts WHERE workout_id = ?", (workout_id,)).rowcount


def clear(conn: Any, source: str | None = None) -> int:
    """Borra los entrenamientos de Hevy del perfil (todos, o solo los de una fuente)."""
    if source:
        removed = conn.execute("DELETE FROM hevy_workouts WHERE source = ?", (source,)).rowcount
    else:
        removed = conn.execute("DELETE FROM hevy_workouts WHERE source != 'pulsar'").rowcount  # los que hiciste en Pulsar son tuyos
    conn.commit()
    return removed


def store_templates(conn: Any, templates: Iterable[Mapping[str, Any]]) -> int:
    count = 0
    for t in templates:
        template_id = str(t.get("id") or "").strip()
        if not template_id:
            continue
        secondary = [str(m) for m in (t.get("secondary_muscle_groups") or []) if m]
        db.upsert(conn, "hevy_templates", {
            "template_id": template_id, "title": str(t.get("title") or ""), "kind": str(t.get("type") or "") or None,
            "muscle": str(t.get("primary_muscle_group") or "") or None, "secondary": json.dumps(secondary),
            "equipment": str(t.get("equipment") or "") or None, "is_custom": 1 if t.get("is_custom") else 0,
        }, "template_id")
        url = str(t.get("thumbnail_url") or "")
        if url.startswith("https://"):
            db.upsert(conn, "hevy_images", {"template_id": template_id, "url": url}, "template_id")
        else:
            conn.execute("DELETE FROM hevy_images WHERE template_id = ?", (template_id,))
        count += 1
    db.set_meta(conn, META_TEMPLATES, date.today().isoformat())
    return count


def figures(conn: Any) -> dict[str, str]:
    """Las figuras de Hevy que trajo la llave de este perfil, para los ejercicios de la lista de Pulsar (catalogo.py)."""
    found = {gym.plain(r["title"] or ""): r["url"] for r in conn.execute(
        "SELECT t.title, i.url FROM hevy_templates t JOIN hevy_images i ON i.template_id = t.template_id WHERE t.is_custom = 0") if gym.safe_image(r["url"])}
    return {own: next(found[n] for n in names if n in found) for own, names in catalogo.in_hevy().items() if any(n in found for n in names)}


def use_figures(conn: Any, found: Mapping[str, str]) -> None:
    """Deja esas figuras en otro perfil tuyo que no usa Hevy. Son solo direcciones de imágenes: ni la llave ni tus entrenamientos."""
    with conn:
        for own, url in found.items():
            db.upsert(conn, "hevy_images", {"template_id": own, "url": url}, "template_id")


def old_templates(conn: Any) -> bool:
    """Los ejercicios (y sus imágenes) se vuelven a pedir una vez al día: así llega una foto que cambiaste."""
    return (db.get_meta(conn, META_TEMPLATES) or "") <= (date.today() - timedelta(days=TEMPLATE_DAYS)).isoformat()


def missing_templates(conn: Any) -> bool:
    return conn.execute(
        """SELECT 1 FROM hevy_sets s LEFT JOIN hevy_templates t ON t.template_id = s.template_id
           WHERE s.template_id IS NOT NULL AND s.template_id NOT LIKE 'pulsar-%' AND t.template_id IS NULL LIMIT 1""").fetchone() is not None


def missing_pictures(conn: Any) -> bool:
    """¿Hay un ejercicio creado por ti, que has hecho, sin foto? Se vuelve a preguntar en cada actualización: aparece apenas se la pones."""
    return conn.execute(
        """SELECT 1 FROM hevy_templates t JOIN hevy_sets s ON s.template_id = t.template_id
           LEFT JOIN hevy_images i ON i.template_id = t.template_id WHERE t.is_custom = 1 AND i.template_id IS NULL LIMIT 1""").fetchone() is not None


# ------------------------------------------------------------ sincronizar


@dataclass
class SyncResult:
    new: int = 0
    updated: int = 0
    deleted: int = 0

    @property
    def changed(self) -> int:
        return self.new + self.updated + self.deleted


def _no_progress(done: int, total: int) -> None:
    return None


def _utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sync(conn: Any, api: HevyApi, *, progress: Callable[[int, int], None] = _no_progress,
         now: datetime | None = None) -> SyncResult:
    """Trae lo nuevo de Hevy: la primera vez todo el historial; después solo los cambios."""
    started = now or datetime.now(timezone.utc)
    since = _utc(db.get_meta(conn, META_SINCE))
    result = SyncResult()

    def count(stored: bool | None) -> None:
        if stored is True:
            result.new += 1
        elif stored is False:
            result.updated += 1

    if since is not None:
        # Hevy los manda del más nuevo al más antiguo: aplicados en ese orden, una versión vieja pisaría a la nueva y un borrado
        # reaparecería. Se juntan primero: de cada entrenamiento queda su última versión, y lo borrado se va.
        latest: dict[str, Mapping[str, Any]] = {}
        gone: set[str] = set()
        for event in api.events(_utc_text(since - EVENTS_MARGIN)):
            kind = str(event.get("type") or "")
            if kind == "updated" and isinstance(event.get("workout"), Mapping):
                key = str(event["workout"].get("id") or "")
                if key not in latest or str(event["workout"].get("updated_at") or "") > str(latest[key].get("updated_at") or ""):
                    latest[key] = event["workout"]
            elif kind == "deleted" and event.get("id"):
                gone.add(str(event["id"]))
        for key, workout in latest.items():
            if key not in gone:
                count(store_api_workout(conn, workout))
        for key in gone:
            result.deleted += delete_workout(conn, key)
    else:
        total = api.workout_count()
        seen: set[str] = set()
        for done, workout in enumerate(api.workouts(), 1):
            count(store_api_workout(conn, workout))
            seen.add(str(workout.get("id") or ""))
            progress(done, max(total, done))
            if done % 50 == 0:
                conn.commit()  # lo descargado queda guardado aunque se corte
        # un historial completo: lo que ya no está en Hevy se borró allá
        for (workout_id,) in conn.execute("SELECT workout_id FROM hevy_workouts WHERE source = 'api'").fetchall():
            if workout_id not in seen:
                result.deleted += delete_workout(conn, workout_id)
    if missing_templates(conn) or old_templates(conn) or missing_pictures(conn):
        store_templates(conn, api.templates())
    db.set_meta(conn, META_SINCE, _utc_text(started))
    db.set_meta(conn, META_SYNCED, db.now_iso())
    db.set_meta(conn, META_PROBLEM, "")
    conn.commit()
    return result


def sync_with_key(conn: Any, token_dir: Path, *, transport: Transport = urllib_transport,
                  sleep: Callable[[float], None] = time.sleep,
                  progress: Callable[[int, int], None] = _no_progress) -> tuple[SyncResult | None, str]:
    """Si el perfil tiene llave de Hevy, trae lo nuevo. Devuelve (resultado, problema para mostrar o "")."""
    key = read_key(token_dir)
    if key is None:
        return None, ""
    try:
        return sync(conn, HevyApi(key, transport=transport, sleep=sleep), progress=progress), ""
    except HevyError as exc:
        conn.rollback()
        db.set_meta(conn, META_PROBLEM, str(exc))
        conn.commit()
        return None, str(exc)


def connect(conn: Any, token_dir: Path, raw_key: str, *, transport: Transport = urllib_transport,
            sleep: Callable[[float], None] = time.sleep,
            progress: Callable[[int, int], None] = _no_progress) -> SyncResult:
    """Prueba la llave con Hevy, la guarda y trae todo el historial. HevyError si algo falla."""
    key = clean_key(raw_key)
    if key is None:
        raise HevyError(NOT_A_KEY)
    api = HevyApi(key, transport=transport, sleep=sleep)
    api.workout_count()  # KeyRejected si Hevy no la acepta: así no se guarda una llave que no sirve
    save_key(token_dir, key)
    db.set_meta(conn, META_SINCE, "")  # llave nueva: se trae todo de nuevo
    conn.commit()
    try:
        return sync(conn, api, progress=progress)
    except HevyError as exc:
        conn.rollback()
        db.set_meta(conn, META_PROBLEM, str(exc))
        conn.commit()
        raise HevyError(f"La llave quedó guardada, pero no se pudo traer todo: {exc} Pulsar lo reintentará cada vez "
                        "que actualices.") from exc


def forgotten_message(had_key: bool) -> str:
    """Qué se borró al «borrar todo lo de Hevy» (la llave, solo si había una)."""
    return ("Se borraron la llave y los entrenamientos de Hevy de este perfil (en Hevy no se borra nada)." if had_key
            else "Se borraron los entrenamientos de Hevy de este perfil (en Hevy no se borra nada).")


def disconnect(conn: Any, token_dir: Path, *, forget: bool = False) -> None:
    """Borra la llave (Pulsar deja de traer lo nuevo). Con ``forget``, también los entrenamientos de Hevy."""
    remove_key(token_dir)
    db.set_meta(conn, META_SINCE, "")
    db.set_meta(conn, META_PROBLEM, "")
    conn.commit()
    if forget:
        from . import registro  # registro usa este módulo: se importa aquí

        clear(conn)
        registro.restore(conn)  # los que hiciste en Pulsar se quedan, aunque los hayas mandado a Hevy


# ------------------------------------------------------- el archivo de Hevy


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _hour(hour: int, half: str | None) -> int:
    if half == "p" and hour < 12:
        return hour + 12
    if half == "a" and hour == 12:
        return 0
    return hour


def parse_when(text: str | None) -> datetime | None:
    """Fecha y hora del archivo de Hevy (hora local). Entiende los formatos de distintas versiones e idiomas."""
    if not text:
        return None
    clean = re.sub(r"\s+", " ", _plain(str(text)).lower().replace(".", "").replace(" de ", " ")).strip()
    for kind, pattern in _DATE_PATTERNS:
        m = pattern.match(clean)
        if not m:
            continue
        try:
            if kind == "iso":
                return datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]), int(m[6] or 0))
            if kind == "dmy" and m[2] in MONTHS:
                return datetime(int(m[3]), MONTHS[m[2]], int(m[1]), _hour(int(m[4]), m[6]), int(m[5]))
            if kind == "mdy" and m[1] in MONTHS:
                return datetime(int(m[3]), MONTHS[m[1]], int(m[2]), _hour(int(m[4]), m[6]), int(m[5]))
            if kind == "num":
                first, second = int(m[1]), int(m[2])
                day, month = (second, first) if second > 12 else (first, second)  # día primero, salvo que no pueda
                return datetime(int(m[3]), month, day, _hour(int(m[4]), m[6]), int(m[5]))
        except ValueError:
            return None
    return None


@dataclass
class FileWorkout:
    title: str
    start: datetime
    end: datetime | None
    sets: list[SetRow] = field(default_factory=list)
    _exercise: tuple[str, str] | None = None
    _exercise_idx: int = -1
    _set_idx: int = 0


def _header(name: str | None) -> str:
    return re.sub(r"[\s-]+", "_", (name or "").strip().strip('"').lower())


def _reader(text: str) -> tuple[csv.DictReader, dict[str, str]]:
    for delimiter in (",", ";", "\t"):
        reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
        fields = {_header(name): name for name in reader.fieldnames or []}
        if {"title", "start_time", "exercise_title"} <= set(fields):
            return reader, fields
    raise FileError(NOT_AN_EXPORT)


def parse_export(text: str) -> list[FileWorkout]:
    """Lee el archivo de entrenamientos de Hevy: una fila por serie. Devuelve los entrenamientos en orden."""
    reader, fields = _reader(text.lstrip("﻿"))
    weight = next(((name, factor) for name, factor in (("weight_kg", 1.0), ("weight_lbs", LBS), ("weight", 1.0))
                   if name in fields), None)
    distance = next(((name, factor) for name, factor in (("distance_km", 1000.0), ("distance_miles", MILE),
                                                         ("distance_meters", 1.0), ("distance_m", 1.0))
                     if name in fields), None)
    workouts: dict[tuple[str, str, str], FileWorkout] = {}
    unreadable = 0

    def get(row: Mapping[str, Any], name: str) -> str:
        column = fields.get(name)
        return str(row.get(column) or "").strip() if column else ""

    def scaled(row: Mapping[str, Any], spec: tuple[str, float] | None) -> float | None:
        number = _num(get(row, spec[0])) if spec else None
        return number * spec[1] if number is not None and spec else None

    for row in reader:
        start = parse_when(get(row, "start_time"))
        if start is None:
            unreadable += 1
            continue
        key = (get(row, "title"), get(row, "start_time"), get(row, "end_time"))
        workout = workouts.get(key)
        if workout is None:
            workout = workouts[key] = FileWorkout(" ".join(key[0].split()), start, parse_when(key[2]))
        exercise = " ".join(get(row, "exercise_title").split()) or "Ejercicio"
        identity = (exercise, get(row, "superset_id"))
        if identity != workout._exercise:  # cambió el ejercicio: empieza uno nuevo
            workout._exercise, workout._exercise_idx, workout._set_idx = identity, workout._exercise_idx + 1, 0
        workout.sets.append(SetRow(
            workout._exercise_idx, workout._set_idx, exercise, None, _set_type(get(row, "set_type")),
            scaled(row, weight), _num(get(row, "reps")), scaled(row, distance), _num(get(row, "duration_seconds")),
            _rpe(get(row, "rpe")),
        ))
        workout._set_idx += 1
    if not workouts:
        raise FileError("No pude leer las fechas de los entrenamientos del archivo." if unreadable
                        else "El archivo no tiene entrenamientos.")
    return sorted(workouts.values(), key=lambda w: w.start)


@dataclass(frozen=True)
class ImportResult:
    workouts: int
    sets: int
    skipped: int  # ya estaban por la API
    first: str | None
    last: str | None


def import_export(conn: Any, text: str) -> ImportResult:
    """Reemplaza lo importado antes por lo de este archivo (que siempre trae el historial completo)."""
    workouts = parse_export(text)
    conn.execute("DELETE FROM hevy_workouts WHERE source = 'archivo'")
    used: set[str] = set()
    stored = skipped = sets = 0
    for w in workouts:
        if conn.execute("SELECT 1 FROM hevy_workouts WHERE source IN ('api', 'pulsar') AND start_local BETWEEN ? AND ? LIMIT 1",
                        _near(w.start)).fetchone():
            skipped += 1
            continue
        base = "archivo-" + hashlib.sha1(f"{_iso(w.start)}|{w.title}".encode()).hexdigest()[:20]
        workout_id, n = base, 1
        while workout_id in used:
            n += 1
            workout_id = f"{base}-{n}"
        used.add(workout_id)
        sets += _write(conn, workout_id=workout_id, title=w.title, start=w.start, end=w.end, start_utc=None,
                       source="archivo", updated_at=None, sets=w.sets)
        stored += 1
    db.set_meta(conn, META_FILE, db.now_iso())
    conn.commit()
    return ImportResult(stored, sets, skipped, workouts[0].start.date().isoformat(),
                        workouts[-1].start.date().isoformat())


def decode_export(data: bytes) -> str:
    """El archivo tal como llega (quizás comprimido con gzip) como texto."""
    if data[:2] == b"\x1f\x8b":
        import gzip

        try:
            data = gzip.decompress(data)
        except (OSError, EOFError) as exc:
            raise FileError(NOT_AN_EXPORT) from exc
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileError(NOT_AN_EXPORT)


# ------------------------------------------------------------------ estado


@dataclass(frozen=True)
class Status:
    connected: bool  # hay llave: se actualiza solo
    workouts: int
    first: str | None
    last: str | None
    source: str | None  # "api", "archivo" o None si no hay nada
    synced: str | None
    imported: str | None
    problem: str

    def to_dict(self) -> dict[str, Any]:
        return {"conectado": self.connected, "entrenamientos": self.workouts, "primero": self.first,
                "ultimo": self.last, "fuente": self.source, "actualizado": self.synced, "importado": self.imported,
                "problema": self.problem}


def status(conn: Any, token_dir: Path) -> Status:
    row = conn.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM hevy_workouts WHERE source != 'pulsar'").fetchone()
    sources = [r[0] for r in conn.execute("SELECT DISTINCT source FROM hevy_workouts WHERE source != 'pulsar'")]
    connected = has_key(token_dir)
    source = "api" if "api" in sources else ("archivo" if sources else None)
    return Status(connected, int(row[0] or 0), row[1], row[2], source, db.get_meta(conn, META_SYNCED) or None,
                  db.get_meta(conn, META_FILE) or None, (db.get_meta(conn, META_PROBLEM) or "") if connected else "")
