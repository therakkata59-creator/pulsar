# Escrito por Matías Hernán
"""Pulsar en la nube: lo que corre en GitHub Actions (``pulsar nube ejecutar``).

Dónde vive cada cosa, todo dentro de tu repositorio privado:
  * rama ``main``: el flujo de trabajo que corre Pulsar varias veces al día (y el código, si lo instaló
    «pulsar nube»; si lo instaló la página, el flujo trae el código público de Pulsar en cada vuelta);
  * release ``almacen`` (archivo ``pulsar.bin``): tus bases de datos y las sesiones de Garmin,
    cifradas con la llave que guardan los secretos de GitHub Actions;
  * rama ``datos``: lo que muestra la página del iPhone (perfiles y dashboards ya calculados);
  * rama ``buzon``: notas cortas entre la página y el servidor mientras trabaja (el progreso, o
    el código de verificación de Garmin, que también va cifrado).

Al final de cada vuelta, si alguien los activó, manda los avisos al teléfono (avisos.py).

La página del iPhone pide cada acción (actualizar, agregar una cuenta, carreras, Hevy...) lanzando este
flujo de trabajo con un número de solicitud, y lee el resultado en el buzón. El archivo de Hevy, que no
cabe en los datos de la solicitud, la página lo deja cifrado en el buzón antes de pedir la importación.
"""

from __future__ import annotations

import base64
import gzip
import io
import json
import logging
import os
import re
import shutil
import tarfile
import time
from collections import Counter
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)
from plotly.utils import PlotlyJSONEncoder

from . import analysis, avisos, carrera, cifrado, dashboard, db, diario, entrenador, garmin, hevy, iguales, movil, piloto, plan_semanal, programa, registro, rutinas, sugerencias
from .app import APP_RACES_HINT, PHASES, import_message
from .github import GitHub, GitHubError
from .profiles import PLACEHOLDER_NAME, Profile, ProfileStore, masked_email, now_iso
from .sync import run_sync

log = logging.getLogger("pulsar.nube")

WORKFLOW = "pulsar.yml"
DATA_BRANCH = "datos"
MAILBOX_BRANCH = "buzon"
MAILBOX_DIR = "buzon"
STORE_TAG = "almacen"
STORE_ASSET = "pulsar.bin"
STORE_ASSET_NEW = "pulsar-nuevo.bin"
IMPORT_PREFIX = "importar-"
ACTIONS = ("actualizar", "agregar", "carrera", "quitar-carrera", "renombrar", "quitar", "importar", "hevy",
           "hevy-archivo", "hevy-rutina", "plan-semana", "iguales", "programa", "avisos", "plan-carrera", "entreno", "lote", "diario")
PROFILE_ACTIONS = ("carrera", "quitar-carrera", "renombrar", "quitar", "hevy", "hevy-archivo", "hevy-rutina",
                   "plan-semana", "iguales", "programa", "avisos", "plan-carrera", "entreno", "lote", "diario")
QUICK = frozenset({"diario", "lote", "programa", "entreno", "iguales", "plan-semana", "plan-carrera"})  # cambian un solo perfil
AUTHOR_NAME = "Matías Hernán"
CODE_WAIT_S = 10 * 60
CODE_TRIES = 3
POLL_S = 3.0
PROGRESS_EVERY_S = 8.0
MAILBOX_TTL_S = 3 * 3600
LOGIN_SURE_S = 5 * 3600  # la sesión de Garmin se da por vencida para avisar si falló dos vueltas seguidas
FORMAT_VERSION = 2  # 2: gráficos por tarjeta y los números de cada día (graficos.js)

REQUEST_ID = re.compile(r"^[a-z0-9]{4,16}-[a-z0-9]{4,32}$")
PROFILE_ID = re.compile(r"^[a-z0-9-]{1,40}$")

# last_status de cada perfil -> lo que dice la página.
STATUS_LOGIN = "sesión vencida"
STATUS_LIMITED = "limitado por Garmin"
STATUS_OFFLINE = "sin conexión"
STATUS_ERROR = "error"
STATUS_MESSAGES = {
    STATUS_LOGIN: "La sesión de Garmin de este perfil venció. Vuelve a iniciar sesión.",
    STATUS_LIMITED: "Garmin está limitando las consultas. Pulsar vuelve a intentar en la próxima actualización.",
    STATUS_OFFLINE: "No se pudo conectar con Garmin desde el servidor. Pulsar vuelve a intentar en la próxima "
                    "actualización.",
    STATUS_ERROR: "La última actualización falló. Pulsar vuelve a intentar en la próxima.",
}
NO_SESSION_MESSAGE = "Este perfil no tiene sesión de Garmin en la nube. Inicia sesión para que se actualice solo."

DATA_README = """# Datos de Pulsar para la página del iPhone

Esta rama la escribe el servidor de Pulsar en cada actualización (no la edites): son tus perfiles y
dashboards ya calculados. Se reemplaza entera cada vez, sin historia.

Escrito por Matías Hernán
"""
MAILBOX_README = """# Buzón de Pulsar

Avisos cortos entre la página del iPhone y el servidor mientras trabaja (progreso, y el código de
verificación de Garmin, que va cifrado). Se limpia solo.

Escrito por Matías Hernán
"""


@dataclass
class Request:
    action: str = "actualizar"
    profile: str = ""
    request_id: str = ""
    payload: str = ""  # cifrado con la llave pública

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Request:
        return cls(
            action=(env.get("PULSAR_ACCION") or "actualizar").strip(),
            profile=(env.get("PULSAR_PERFIL") or "").strip(),
            request_id=(env.get("PULSAR_SOLICITUD") or "").strip(),
            payload=(env.get("PULSAR_DATOS") or "").strip(),
        )

    def problem(self) -> str | None:
        if self.action not in ACTIONS:
            return f"Acción desconocida: {self.action!r}"
        if self.request_id and not REQUEST_ID.match(self.request_id):
            return "Número de solicitud con formato inválido."
        if self.profile and not PROFILE_ID.match(self.profile):
            return "Perfil con formato inválido."
        if self.action in PROFILE_ACTIONS and not self.profile:
            return f"La acción {self.action!r} necesita un perfil."
        if self.action == "hevy-archivo" and not self.request_id:
            return "La importación de Hevy necesita un número de solicitud."
        return None


@dataclass
class Outcome:
    state: str  # listo | error | login
    message: str = ""
    profile: str = ""
    new_activities: int = 0
    hevy_problem: str = ""  # por qué no se pudo traer lo de Hevy ("" si anduvo o no usa Hevy)


@dataclass
class Cloud:
    """Todo lo que necesita el servidor; los tests reemplazan GitHub y Garmin por versiones falsas."""

    gh: GitHub
    key: Any
    workdir: Path
    author: dict[str, str]
    garmin_factory: Callable[..., Any] = Garmin
    session_opener: Callable[[Path], Any] = garmin.open_session
    delay: float = 0.3
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    say: Callable[[str], None] = print
    hevy_transport: Any = hevy.urllib_transport
    push_transport: avisos.Transport = avisos.urllib_transport
    now: Callable[[], datetime] = datetime.now  # la hora de quien usa Pulsar (TZ del flujo)
    store: ProfileStore = field(init=False)

    def __post_init__(self) -> None:
        self.store = ProfileStore(self.workdir / "data", self.workdir / "sesiones")


def aware(iso: str | None = None) -> str:
    """Fecha y hora con zona horaria (la del servidor, que el flujo fija con la variable TZ)."""
    moment = datetime.fromisoformat(iso) if iso else datetime.now()
    return moment.astimezone().replace(microsecond=0).isoformat()


def request_age(name: str, now: float) -> float | None:
    """Antigüedad en segundos de un archivo del buzón, según la hora que va en su número de solicitud."""
    stamp = name.split("-", 1)[0]
    try:
        return now - int(stamp, 36) / 1000
    except ValueError:
        return None


# ------------------------------------------------------------------ buzón


class Mailbox:
    """Avisos del servidor a la página y, de la página al servidor, el código de verificación."""

    def __init__(self, cloud: Cloud, request_id: str) -> None:
        self.cloud = cloud
        self.id = request_id
        self.path = f"{MAILBOX_DIR}/{request_id}.json"
        self.code_path = f"{MAILBOX_DIR}/{request_id}-codigo.json"
        self._sha: str | None = None
        self._last = 0.0
        self._last_state = ""

    def post(self, state: str, *, force: bool = False, **fields: Any) -> None:
        if not self.id:
            return
        now = self.cloud.clock()
        if not force and state == self._last_state and now - self._last < PROGRESS_EVERY_S:
            return
        content = json.dumps({"estado": state, "hora": aware(), **fields}, ensure_ascii=False).encode("utf-8")
        gh = self.cloud.gh
        for attempt in range(2):
            try:
                self._sha = gh.put_file(self.path, content, message=f"Pulsar: {state}", branch=MAILBOX_BRANCH,
                                        sha=self._sha, author=self.cloud.author)
                break
            except GitHubError as exc:
                if exc.status in (409, 422) and attempt == 0:  # el archivo cambió: se relee su versión
                    meta = gh.file_meta(self.path, MAILBOX_BRANCH)
                    self._sha = meta["sha"] if meta else None
                    continue
                log.warning("No se pudo escribir en el buzón: %s", exc)  # el buzón es solo un aviso
                return
        self._last, self._last_state = now, state

    def wait_code(self, timeout: float) -> str | None:
        """Espera el código cifrado que deja la página. Lo borra al leerlo."""
        gh, clock = self.cloud.gh, self.cloud.clock
        deadline = clock() + timeout
        while True:
            meta = gh.file_meta(self.code_path, MAILBOX_BRANCH)
            if meta and meta.get("content") is not None:
                sealed = base64.b64decode(meta["content"]).decode("utf-8").strip()
                try:
                    gh.delete_file(self.code_path, sha=meta["sha"], message="Pulsar: código recibido",
                                   branch=MAILBOX_BRANCH)
                except GitHubError as exc:
                    log.warning("No se pudo borrar el código del buzón: %s", exc)
                return sealed
            if clock() >= deadline:
                return None
            self.cloud.sleep(POLL_S)


def ensure_branch(cloud: Cloud, branch: str, readme: str) -> None:
    if cloud.gh.branch_head(branch) is None:
        cloud.gh.commit_files(branch, {"LEEME.md": readme.encode("utf-8")}, message="Pulsar: rama creada",
                              author=cloud.author, keep_history=False)


def clean_mailbox(cloud: Cloud) -> None:
    now = cloud.clock()
    for entry in cloud.gh.list_dir(MAILBOX_DIR, MAILBOX_BRANCH):
        age = request_age(str(entry.get("name", "")), now)
        if entry.get("type") == "file" and age is not None and age > MAILBOX_TTL_S:
            try:
                cloud.gh.delete_file(entry["path"], sha=entry["sha"], message="Pulsar: limpia el buzón",
                                     branch=MAILBOX_BRANCH)
            except GitHubError as exc:
                log.warning("No se pudo limpiar %s: %s", entry.get("name"), exc)


# ---------------------------------------------------------------- almacén


def pack(root: Path) -> bytes:
    """Empaqueta la carpeta (bases y sesiones) en un .tar.gz en memoria."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", compresslevel=1) as tar:
        for path in sorted(root.rglob("*")):
            if path.is_file() and not path.name.endswith((".lock", "-journal", "-wal", "-shm", ".tmp")):
                tar.add(path, arcname=path.relative_to(root).as_posix(), recursive=False)
    return buffer.getvalue()


def unpack(data: bytes, root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        tar.extractall(root, filter="data")  # el filtro "data" impide escribir fuera de la carpeta


def store_release(gh: GitHub, *, create: bool) -> dict[str, Any] | None:
    """El release privado donde vive el almacén (se crea la primera vez)."""
    release = gh.release(STORE_TAG)
    if release is None and create:
        release = gh.create_release(
            STORE_TAG, name="Almacén de Pulsar (no borrar)",
            body="Tus datos y sesiones de Garmin, cifrados. Los usa el servidor de Pulsar. Escrito por Matías Hernán.",
        )
    return release


class Vault:
    """El almacén cifrado, como archivo de un release privado de tu repositorio."""

    def __init__(self, cloud: Cloud) -> None:
        self.cloud = cloud
        self._release: dict[str, Any] | None = None

    def release(self, *, create: bool) -> dict[str, Any] | None:
        if self._release is None:
            self._release = store_release(self.cloud.gh, create=create)
        return self._release

    def load(self) -> bool:
        """Baja y descifra el almacén. Devuelve False si todavía no existe."""
        release = self.release(create=False)
        if release is None:
            return False
        assets = [a for a in self.cloud.gh.assets(release["id"])
                  if a["name"] in (STORE_ASSET, STORE_ASSET_NEW) and a.get("state", "uploaded") == "uploaded"]
        if not assets:
            return False
        newest = max(assets, key=lambda a: (a.get("created_at") or "", a["id"]))
        blob = self.cloud.gh.download_asset(newest["id"])
        unpack(cifrado.open_blob(self.cloud.key, blob), self.cloud.workdir)
        return True

    def save(self) -> None:
        self.upload(pack(self.cloud.workdir))

    def upload(self, packed: bytes) -> None:
        gh = self.cloud.gh
        blob = cifrado.seal_blob(self.cloud.key, packed)
        release = self.release(create=True)
        assert release is not None
        old = gh.assets(release["id"])
        for asset in old:
            if asset["name"] == STORE_ASSET_NEW:  # resto de una vez que se cortó a la mitad
                gh.delete_asset(asset["id"])
        new = gh.upload_asset(release, STORE_ASSET_NEW, blob)
        for asset in old:
            if asset["name"] == STORE_ASSET:
                gh.delete_asset(asset["id"])
        gh.rename_asset(new["id"], STORE_ASSET)

    def pending_imports(self) -> list[dict[str, Any]]:
        release = self.release(create=False)
        if release is None:
            return []
        return sorted((a for a in self.cloud.gh.assets(release["id"]) if a["name"].startswith(IMPORT_PREFIX)),
                      key=lambda a: a["name"])

    def read_import(self, asset: Mapping[str, Any], staging: Path) -> ProfileStore:
        blob = self.cloud.gh.download_asset(int(asset["id"]))
        unpack(cifrado.open_blob(self.cloud.key, blob), staging)
        return ProfileStore(staging / "data", staging / "sesiones")


def merge_import(store: ProfileStore, incoming: ProfileStore) -> list[str]:
    """Suma a la nube los perfiles que vienen del PC. Devuelve los ids que quedaron en la nube.

    Una cuenta que ya está en la nube recibe la sesión nueva (y su historial, si la nube no tenía);
    una nueva entra con todo: sus datos y su sesión.
    """
    merged = []
    for profile in incoming.list():
        existing = store.find_by_garmin_id(profile.garmin_id) or store.find_by_email(profile.email)
        source_db = incoming.db_path(profile.id)
        source_tokens = incoming.token_dir(profile.id) / garmin.TOKEN_FILE
        source_hevy = hevy.key_file(incoming.token_dir(profile.id))
        if existing is None:
            target = profile if store.get(profile.id) is None and not store.profile_dir(profile.id).exists() \
                else store.create(profile.name, profile.email, garmin_id=profile.garmin_id, auto_name=profile.auto_name)
            if target is profile:
                store.add(profile)
            store.update(target.id, color=profile.color, last_sync=profile.last_sync, last_status=profile.last_status)
            existing = store.get(target.id)
            assert existing is not None
            if source_db.is_file():
                store.db_path(existing.id).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_db, store.db_path(existing.id))
        elif source_db.is_file() and not store.has_data(existing.id):
            store.db_path(existing.id).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_db, store.db_path(existing.id))
        if source_tokens.is_file():
            token_dir = store.token_dir(existing.id)
            token_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_tokens, token_dir / garmin.TOKEN_FILE)
            store.update(existing.id, last_status="ok" if existing.last_status == STATUS_LOGIN else existing.last_status)
        if source_hevy.is_file():
            token_dir = store.token_dir(existing.id)
            token_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_hevy, hevy.key_file(token_dir))
        merged.append(existing.id)
    return merged


# --------------------------------------------------------------- acciones


class Progress:
    """Convierte el avance de la sincronización en avisos del buzón (cada pocos segundos)."""

    def __init__(self, mailbox: Mailbox, profile: Profile, *, prefix: str = "") -> None:
        self.mailbox = mailbox
        self.profile = profile
        self.prefix = prefix
        self.percent = 0.0

    def __call__(self, phase: str, done: int, total: int) -> None:
        low, high, label = PHASES.get(phase, (self.percent, self.percent, ""))
        fraction = min(done / total, 1.0) if total else 1.0
        self.percent = max(self.percent, low + (high - low) * fraction)
        detail = f"({done} de {total})" if phase in ("detalles", "estado") and total > 1 else ""
        self.mailbox.post("trabajando", etapa=f"{self.prefix}{label}", detalle=detail,
                          porcentaje=round(self.percent), perfil=self.profile.id)


def remember_identity(store: ProfileStore, profile_id: str, session: Any) -> None:
    profile = store.get(profile_id)
    if profile is None:
        return
    changes: dict[str, Any] = {}
    name = str(getattr(session, "full_name", "") or getattr(session, "display_name", "") or "").strip()
    if profile.auto_name and name:
        changes.update(name=name, auto_name=False)
    garmin_id = getattr(session, "profile_id", None)
    if not profile.garmin_id and isinstance(garmin_id, int):
        changes["garmin_id"] = garmin_id
    if changes:
        store.update(profile_id, **changes)


def sync_profile(cloud: Cloud, mailbox: Mailbox, profile_id: str, *, prefix: str = "") -> Outcome:
    """Actualiza un perfil: Garmin y, si conectó su llave, Hevy (aunque Garmin falle)."""
    outcome = _sync_garmin(cloud, mailbox, profile_id, prefix=prefix)
    if cloud.store.get(profile_id) is not None:
        changed, outcome.hevy_problem = sync_hevy(cloud, mailbox, profile_id, prefix=prefix)
        if changed:
            cloud.say(f"  Hevy: {changed} {'entrenamiento nuevo o cambiado' if changed == 1 else 'entrenamientos nuevos o cambiados'}")
            cloud.say(f"  Imágenes de ejercicios: {image_hosts(cloud, profile_id)}")
    return outcome


def image_hosts(cloud: Cloud, profile_id: str) -> str:
    """Cuántas miniaturas dio Hevy y de qué sitio vienen (si cambia de sitio, la página no las muestra: gym.IMAGE_HOSTS)."""
    conn = db.connect(cloud.store.db_path(profile_id))
    try:
        hosts = Counter(urlsplit(r[0]).hostname or "?" for r in conn.execute("SELECT url FROM hevy_images"))
    finally:
        conn.close()
    return ", ".join(f"{n} de {host}" for host, n in hosts.most_common()) or "ninguna"


def sync_hevy(cloud: Cloud, mailbox: Mailbox, profile_id: str, *, prefix: str = "") -> tuple[int, str]:
    """Trae lo nuevo de Hevy si el perfil tiene llave. Devuelve (cambios, problema para mostrar o "")."""
    store = cloud.store
    token_dir, path = store.token_dir(profile_id), store.db_path(profile_id)
    if not hevy.has_key(token_dir) or not path.exists():
        return 0, ""
    mailbox.post("trabajando", force=True, etapa=f"{prefix}Trayendo tus entrenamientos de Hevy", perfil=profile_id)
    conn = db.connect(path)
    try:
        result, problem = hevy.sync_with_key(
            conn, token_dir, transport=cloud.hevy_transport, sleep=cloud.sleep,
            progress=lambda done, total: mailbox.post(
                "trabajando", etapa=f"{prefix}Trayendo tus entrenamientos de Hevy", detalle=f"({done} de {total})",
                perfil=profile_id))
        if result is not None and result.changed:
            day, extra = hevy.new_fields(hevy.HevyApi(hevy.read_key(token_dir), transport=cloud.hevy_transport, sleep=cloud.sleep))
            cloud.say(f"  Campos de Hevy que Pulsar no usa ({day}): {', '.join(extra)[:1500] or 'ninguno'}")
    except Exception as exc:
        log.exception("Error al traer Hevy del perfil %s", profile_id)
        result, problem = None, f"Algo falló al traer tus entrenamientos de Hevy ({type(exc).__name__})."
    finally:
        conn.close()
    if problem:
        cloud.say(f"  Hevy sin actualizar: {problem}")
    return (result.changed if result else 0), problem


def _sync_garmin(cloud: Cloud, mailbox: Mailbox, profile_id: str, *, prefix: str = "") -> Outcome:
    store = cloud.store
    profile = store.get(profile_id)
    if profile is None:
        return Outcome("error", "Ese perfil ya no existe.")
    if not store.has_session(profile_id):
        store.update(profile_id, last_status=STATUS_LOGIN)
        return Outcome("login", STATUS_MESSAGES[STATUS_LOGIN], profile_id)
    cloud.say(f"Actualizando el perfil {profile_id}…")
    try:
        session = cloud.session_opener(store.token_dir(profile_id))
        remember_identity(store, profile_id, session)
        conn = db.connect(store.db_path(profile_id))
        try:
            api = garmin.GarminApi(session, delay=cloud.delay, sleep=cloud.sleep, log=lambda text: None)
            report = run_sync(conn, api, log=lambda text: None, progress=Progress(mailbox, profile, prefix=prefix))
        finally:
            conn.close()
    except (garmin.NotLoggedIn, GarminConnectAuthenticationError):
        status = STATUS_LOGIN
    except GarminConnectTooManyRequestsError:
        status = STATUS_LIMITED
    except GarminConnectConnectionError:
        status = STATUS_OFFLINE
    except Exception as exc:
        log.exception("Error al actualizar el perfil %s", profile_id)
        cloud.say(f"  falló: {type(exc).__name__}")
        status = STATUS_ERROR
    else:
        store.update(profile_id, last_sync=now_iso(), last_status="ok" if not report.errors else "ok con avisos")
        cloud.say(f"  listo: {report.activities_new} actividades nuevas")
        if report.weather:
            cloud.say(f"  {report.weather}")
        return Outcome("listo", "", profile_id, report.activities_new)
    store.update(profile_id, last_status=status)
    cloud.say(f"  sin actualizar: {status}")
    return Outcome("login" if status == STATUS_LOGIN else "error", STATUS_MESSAGES[status], profile_id)


def sync_many(cloud: Cloud, mailbox: Mailbox, profile_ids: list[str]) -> Outcome:
    results = []
    for i, profile_id in enumerate(profile_ids):
        prefix = f"{cloud.store.get(profile_id).name}: " if len(profile_ids) > 1 else ""  # type: ignore[union-attr]
        results.append(sync_profile(cloud, mailbox, profile_id, prefix=prefix))
    if not results:
        return Outcome("listo", "No hay perfiles para actualizar.")
    failed = [r for r in results if r.state != "listo"]
    if len(results) == 1:
        return results[0]
    new = sum(r.new_activities for r in results)
    hevy_problem = next((f"{_name(cloud, r.profile)}: {r.hevy_problem}" for r in results if r.hevy_problem), "")
    if not failed:
        return Outcome("listo", "", "", new, hevy_problem)
    names = ", ".join(_name(cloud, r.profile) for r in failed if cloud.store.get(r.profile))
    return Outcome("error", f"No se pudo actualizar: {names}. {failed[0].message}", failed[0].profile, new,
                   hevy_problem)


def _name(cloud: Cloud, profile_id: str) -> str:
    profile = cloud.store.get(profile_id)
    return profile.name if profile else profile_id


def _payload(cloud: Cloud, request: Request) -> dict[str, Any]:
    if not request.payload:
        return {}
    value = cifrado.open_json(cloud.key, request.payload)
    if not isinstance(value, dict):
        raise cifrado.DecryptError("Datos con formato inesperado.")
    return value


def login(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Inicia sesión en Garmin desde el servidor; si Garmin pide código, lo espera en el buzón."""
    store = cloud.store
    try:
        credentials = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer tus datos de inicio de sesión. Cierra y vuelve a abrir Pulsar.")
    email = str(credentials.pop("email", "")).strip()
    password = str(credentials.pop("password", ""))
    profile_id = request.profile or None
    if not email or not password:
        return Outcome("error", "Escribe tu email y tu contraseña de Garmin.")
    if profile_id and store.get(profile_id) is None:
        return Outcome("error", "Ese perfil ya no existe.")
    mailbox.post("trabajando", force=True, etapa="Iniciando sesión en Garmin")
    cloud.say("Iniciando sesión en Garmin…")  # nunca el email ni la contraseña
    session = cloud.garmin_factory(email=email, password=password, return_on_mfa=True)
    del password
    try:
        status, state = session.login()
    except Exception as exc:
        cloud.say(f"  no se pudo: {type(exc).__name__}")
        return Outcome("error", _cloud_login_message(exc))
    if status == "needs_mfa":
        problem = ""
        for _ in range(CODE_TRIES):
            mailbox.post("codigo", force=True, mensaje=problem)
            cloud.say("Garmin pidió un código de verificación; espero que lo escribas en la página…")
            sealed = mailbox.wait_code(CODE_WAIT_S)
            if sealed is None:
                return Outcome("error", "No llegó el código de verificación a tiempo. Vuelve a intentar.")
            try:
                code = re.sub(r"\s+", "", str(cifrado.open_json(cloud.key, sealed).get("codigo", "")))
            except (cifrado.DecryptError, AttributeError):
                problem = "No se pudo leer el código. Escríbelo otra vez."
                continue
            if not code:
                problem = "Escribe el código que te envió Garmin."
                continue
            mailbox.post("trabajando", force=True, etapa="Verificando el código")
            try:
                session.resume_login(state, code)
                break
            except GarminConnectAuthenticationError as exc:
                problem = garmin.login_error_message(exc, mfa=True)
            except Exception as exc:
                return Outcome("error", garmin.login_error_message(exc, mfa=True))
        else:
            return Outcome("error", "Garmin no aceptó el código. Vuelve a intentar desde el principio.")
    return finish_login(cloud, mailbox, session, email, profile_id)


def _cloud_login_message(exc: BaseException) -> str:
    if isinstance(exc, GarminConnectConnectionError):  # en la nube, casi siempre es Garmin rechazando el servidor
        return ("Garmin no dejó iniciar sesión desde el servidor de GitHub. Prueba de nuevo en un rato; si sigue "
                "pasando, agrega la cuenta en Pulsar en tu PC y súbela con «pulsar nube».")
    return garmin.login_error_message(exc)


def finish_login(cloud: Cloud, mailbox: Mailbox, session: Any, email: str, profile_id: str | None) -> Outcome:
    store = cloud.store
    name = str(getattr(session, "full_name", "") or getattr(session, "display_name", "") or "").strip()
    garmin_id = getattr(session, "profile_id", None)
    garmin_id = garmin_id if isinstance(garmin_id, int) else None
    if profile_id:
        profile = store.get(profile_id)
        if profile is None:
            return Outcome("error", "Ese perfil ya no existe.")
        if profile.garmin_id and garmin_id and profile.garmin_id != garmin_id:
            return Outcome("error", f"Esa cuenta de Garmin no es la del perfil «{profile.name}». "
                                    "Para sumarla, usa «Agregar cuenta».")
    else:
        profile = store.find_by_garmin_id(garmin_id) or store.find_by_email(email)
    if profile is None:
        profile = store.create(name or PLACEHOLDER_NAME, email, garmin_id=garmin_id, auto_name=not name)
    token_dir = store.token_dir(profile.id)
    token_dir.mkdir(parents=True, exist_ok=True)
    garmin.clear_tokens(token_dir)
    session.client.dump(str(token_dir))
    changes: dict[str, Any] = {"email": email, "garmin_id": garmin_id or profile.garmin_id, "last_status": "ok"}
    if profile.auto_name and name:
        changes.update(name=name, auto_name=False)
    profile = store.update(profile.id, **changes)
    cloud.say(f"Sesión guardada para el perfil {profile.id}")
    first = not store.has_data(profile.id)
    outcome = sync_profile(cloud, mailbox, profile.id,
                           prefix="Primera descarga: " if first else "")
    outcome.profile = profile.id
    return outcome


def simple_action(cloud: Cloud, request: Request) -> Outcome:
    """Carreras, nombre y quitar perfil: cambios chicos en la base o en el índice."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None:
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.")
    if request.action == "renombrar":
        try:
            store.rename(profile.id, str(data.get("nombre", "")))
        except ValueError as exc:
            return Outcome("error", str(exc), profile.id)
        return Outcome("listo", "Nombre cambiado.", profile.id)
    if request.action == "quitar":
        store.delete(profile.id)
        return Outcome("listo", f"Se quitó el perfil «{profile.name}».")
    try:
        day = date.fromisoformat(str(data.get("fecha", ""))).isoformat()
    except ValueError:
        return Outcome("error", "Elige la fecha de la carrera.", profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        if request.action == "quitar-carrera":
            removed = db.remove_race(conn, day)
            return Outcome("listo" if removed else "error",
                           "Carrera quitada." if removed else "Esa carrera no estaba marcada.", profile.id)
        name = " ".join(str(data.get("nombre", "")).split())[:80]
        if not name:
            row = conn.execute(
                "SELECT name FROM activities WHERE date = ? ORDER BY distance_m DESC LIMIT 1", (day,)
            ).fetchone()
            name = row["name"] if row and row["name"] else "Carrera"
        db.add_race(conn, day, name)
    finally:
        conn.close()
    return Outcome("listo", "Carrera guardada.", profile.id)


def hevy_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Conectar la llave de Hevy (y traer todo) o desconectarla, con o sin borrar lo que ya trajo."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None:
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    token_dir = store.token_dir(profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        if data.get("quitar"):
            forget, had_key = bool(data.get("borrar")), hevy.has_key(token_dir)
            hevy.disconnect(conn, token_dir, forget=forget)
            return Outcome("listo", hevy.forgotten_message(had_key) if forget
                           else "Pulsar ya no trae lo nuevo de Hevy. Lo que ya estaba se mantiene.", profile.id)
        mailbox.post("trabajando", force=True, etapa="Conectando con Hevy", perfil=profile.id)
        cloud.say("Conectando con Hevy…")  # nunca la llave
        try:
            hevy.connect(conn, token_dir, str(data.get("llave", "")), transport=cloud.hevy_transport,
                         sleep=cloud.sleep, progress=lambda done, total: mailbox.post(
                             "trabajando", etapa="Trayendo tus entrenamientos de Hevy", detalle=f"({done} de {total})",
                             perfil=profile.id))
        except hevy.HevyError as exc:
            return Outcome("error", str(exc), profile.id)
        total = hevy.status(conn, token_dir).workouts
        return Outcome("listo", f"Hevy conectado: {total} entrenamiento{'s' if total != 1 else ''}. Desde ahora se "
                                "actualiza solo.", profile.id)
    finally:
        conn.close()


def hevy_file_path(request_id: str) -> str:
    return f"{MAILBOX_DIR}/{request_id}-hevy.txt"


def hevy_file_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Importa el archivo de Hevy que la página dejó cifrado en el buzón (y lo borra de ahí)."""
    store, gh = cloud.store, cloud.gh
    profile = store.get(request.profile)
    if profile is None:
        return Outcome("error", "Ese perfil ya no existe.")
    path = hevy_file_path(request.request_id)
    try:
        meta = gh.file_meta(path, MAILBOX_BRANCH)
        raw = gh.read_file(path, MAILBOX_BRANCH) if meta else None
    except GitHubError as exc:
        log.warning("No se pudo leer el archivo de Hevy: %s", exc)
        return Outcome("error", "No se pudo leer el archivo desde tu GitHub. Vuelve a intentar.", profile.id)
    if not raw or not meta:
        return Outcome("error", "No llegó el archivo de Hevy. Vuelve a intentar.", profile.id)
    try:
        gh.delete_file(path, sha=meta["sha"], message="Pulsar: archivo de Hevy recibido", branch=MAILBOX_BRANCH)
    except GitHubError as exc:
        log.warning("No se pudo borrar el archivo de Hevy del buzón: %s", exc)  # el buzón se limpia solo después
    mailbox.post("trabajando", force=True, etapa="Leyendo tus entrenamientos de Hevy", perfil=profile.id)
    try:
        text = hevy.decode_export(cifrado.open_text(cloud.key, raw.decode("ascii", "replace")))
    except cifrado.DecryptError:
        return Outcome("error", "No se pudo leer el archivo. Cierra y vuelve a abrir Pulsar.", profile.id)
    except hevy.FileError as exc:
        return Outcome("error", str(exc), profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        result = hevy.import_export(conn, text)
    except hevy.FileError as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    cloud.say(f"Hevy: {result.workouts} entrenamientos importados del archivo")
    return Outcome("listo", import_message(result), profile.id)


def hevy_routine_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """«Mandar a Hevy»: la próxima sesión de una rutina, como rutina de la carpeta «Pulsar»."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    mailbox.post("trabajando", force=True, etapa="Mandando tu rutina a Hevy", perfil=profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        sent = rutinas.send_from(conn, store.token_dir(profile.id), str(data.get("rutina") or ""), sugerencias.keys(data.get("sumar")),
                                 transport=cloud.hevy_transport, sleep=cloud.sleep)
    except hevy.HevyError as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    cloud.say("Hevy: rutina mandada")  # sin el nombre: es tuyo
    return Outcome("listo", sent, profile.id)


def week_plan_action(cloud: Cloud, request: Request) -> Outcome:
    """Guarda la rutina que elegiste para cada día de la semana."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        days = plan_semanal.save(conn, data.get("dias"))
    except ValueError as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    return Outcome("listo", plan_semanal.message(days), profile.id)


def journal_action(cloud: Cloud, request: Request) -> Outcome:
    """Tu diario de hábitos (y tu ciclo): un dato chico que se anota sin esperar nada."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        said = diario.act(conn, data, date.today())
    except ValueError as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    return Outcome("listo", said, profile.id)


def race_plan_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Tu plan de carrera: crearlo, responder a un cambio, mandarlo al reloj o quitarlo."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    stage = entrenador.stage(data)
    mailbox.post("trabajando", force=True, etapa=stage, perfil=profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        message = entrenador.act(conn, store.token_dir(profile.id), data, opener=cloud.session_opener, sleep=cloud.sleep,
                                 progress=lambda done, total: mailbox.post("trabajando", etapa=stage, detalle=f"({done + 1} de {total})",
                                                                           porcentaje=round(done / total * 100), perfil=profile.id))
    except (carrera.BadGoal, entrenador.WatchError) as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    cloud.say("Plan de carrera: listo")  # sin la carrera ni la meta: son tuyas
    return Outcome("listo", message, profile.id)


def same_action(cloud: Cloud, request: Request) -> Outcome:
    """Guarda qué ejercicios son iguales en tus gimnasios, o cómo anotas sus pesos."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        said = iguales.act(conn, data)
    except ValueError as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    return Outcome("listo", said, profile.id)


def program_action(cloud: Cloud, request: Request) -> Outcome:
    """Guarda quién arma tus rutinas y, si las sugiere Pulsar, tus respuestas o los ejercicios que cambiaste."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        message = piloto.choose(conn, data.get("programa"))
    except ValueError as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    return Outcome("listo", message, profile.id)


MAX_STEPS = 100


def batch_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Varios cambios que el teléfono ya aplicó (movil.py), en orden y de una sola vez. Uno que no se puede no detiene a los demás."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    steps = data.get("pasos")
    if not isinstance(steps, list) or not 0 < len(steps) <= MAX_STEPS:
        return Outcome("error", "No se entendieron los cambios.", profile.id)
    conn = db.connect(store.db_path(profile.id))
    said, problems = [], []
    try:
        for step in steps:
            action, inside = (step.get("accion"), step.get("datos")) if isinstance(step, Mapping) else (None, None)
            try:
                if action not in movil.ACTIONS or not isinstance(inside, Mapping):
                    raise ValueError("No se entendió uno de los cambios.")
                said.append(registro.act(conn, store.token_dir(profile.id), inside, transport=cloud.hevy_transport, sleep=cloud.sleep)
                            if action == "entreno" else movil.act(conn, action, inside))
            except (ValueError, hevy.HevyError) as exc:
                problems.append(str(exc))
    finally:
        conn.close()
    cloud.say(f"Cambios: {len(said)} de {len(steps)}")
    text = said[-1] if len(said) == 1 else f"Listo: {len(said)} cambios guardados." if said else ""
    if problems:
        text = f"Se guardaron {len(said)} de {len(steps)} cambios."
    return Outcome("listo", " ".join([*([text] if text else []), *dict.fromkeys(problems)]), profile.id)


def workout_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Un entrenamiento hecho en Pulsar: guardarlo, mandarlo a Hevy o borrarlo."""
    store = cloud.store
    profile = store.get(request.profile)
    if profile is None or not store.db_path(request.profile).exists():
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    mailbox.post("trabajando", force=True, etapa="Guardando tu entrenamiento", perfil=profile.id)
    conn = db.connect(store.db_path(profile.id))
    try:
        message = registro.act(conn, store.token_dir(profile.id), data, transport=cloud.hevy_transport, sleep=cloud.sleep)
    except (ValueError, hevy.HevyError) as exc:
        return Outcome("error", str(exc), profile.id)
    finally:
        conn.close()
    cloud.say("Entrenamiento: listo")  # sin el nombre: es tuyo
    return Outcome("listo", message, profile.id)


# ------------------------------------------------------- avisos en el teléfono


def push_sender(cloud: Cloud) -> avisos.Sender:
    return avisos.Sender(avisos.signing_key(cloud.key), cloud.push_transport, cloud.clock,
                         {p.id: p.name for p in cloud.store.list()})


def profile_notices(cloud: Cloud, profile: Profile, result: analysis.Analysis | None) -> list[avisos.Notice]:
    """Lo que habría que avisar hoy de un perfil."""
    expired = profile.last_status == STATUS_LOGIN
    if expired and profile.last_sync:  # una falla suelta de Garmin no es una sesión vencida: espera otra vuelta
        expired = (cloud.now() - datetime.fromisoformat(profile.last_sync)).total_seconds() >= LOGIN_SURE_S
    return avisos.notices(result, expired=expired, last_sync=profile.last_sync)


def notices_action(cloud: Cloud, mailbox: Mailbox, request: Request) -> Outcome:
    """Activar los avisos de un perfil en un teléfono (con uno de bienvenida), cambiarlos o apagarlos."""
    profile = cloud.store.get(request.profile)
    if profile is None:
        return Outcome("error", "Ese perfil ya no existe.")
    try:
        data = _payload(cloud, request)
    except cifrado.DecryptError:
        return Outcome("error", "No se pudieron leer los datos. Cierra y vuelve a abrir Pulsar.", profile.id)
    book = avisos.Book(cloud.workdir)
    if data.get("quitar"):
        book.unsubscribe(str(data["quitar"]), profile.id)
        book.save()
        return Outcome("listo", "Avisos apagados en este teléfono.", profile.id)
    kinds = [k for k in avisos.KINDS if k in (data.get("tipos") or [])]
    if not kinds:
        return Outcome("error", "Elige al menos un aviso.", profile.id)
    try:
        device = avisos.clean_device(data.get("equipo"))
    except avisos.BadDevice as exc:
        return Outcome("error", str(exc), profile.id)
    new = not any(d["id"] == avisos.device_id(device["endpoint"]) for d in book.for_profile(profile.id))
    if new:
        mailbox.post("trabajando", force=True, etapa="Mandando el primer aviso", perfil=profile.id)
        if push_sender(cloud).send(device, avisos.WELCOME, profile.id) != "ok":
            return Outcome("error", "Tu teléfono no recibió el aviso de prueba. Vuelve a intentar en un rato.", profile.id)
    found = profile_notices(cloud, profile, analyze(cloud.store, profile))
    book.subscribe(device, profile.id, kinds, avisos.seen(found, cloud.now()))
    book.save()
    cloud.say("Avisos activados en un teléfono" if new else "Avisos cambiados en un teléfono")
    return Outcome("listo", "Avisos activados: te mandé uno de prueba." if new else "Avisos guardados.", profile.id)


def due_notices(cloud: Cloud, results: Mapping[str, analysis.Analysis | None]) -> tuple[avisos.Book, list[avisos.Pending]]:
    """Los avisos que tocan en esta vuelta, ya anotados como mandados (así, si algo se corta, no se repiten)."""
    book = avisos.Book(cloud.workdir)
    book.prune(p.id for p in cloud.store.list())
    due: list[avisos.Pending] = []
    if book.devices:
        try:
            found = {p.id: profile_notices(cloud, p, results.get(p.id)) for p in cloud.store.list() if p.id in results and book.wanted(p.id)}
            due = avisos.pending(book, found, cloud.now())
            avisos.mark(due)
        except Exception:  # un aviso nunca puede impedir que se guarden y publiquen tus datos
            log.exception("No se pudieron preparar los avisos")
            due = []
    book.save()
    return book, due


def send_notices(cloud: Cloud, vault: Vault, book: avisos.Book, due: list[avisos.Pending]) -> None:
    """Manda los avisos cuando los datos ya están publicados. Los que fallan se intentan en la próxima vuelta."""
    if not due:
        return
    before = len(book.devices)
    try:
        retry = avisos.deliver(push_sender(cloud), book, due)
        cloud.say(f"Avisos: {len(due) - len(retry)} de {len(due)} entregados")  # nunca de quién ni qué decían
        if retry or len(book.devices) != before:
            avisos.unmark(retry)
            book.save()
            vault.save()
    except Exception:
        log.exception("No se pudieron mandar los avisos")


def hevy_info(store: ProfileStore, profile: Profile) -> dict[str, Any]:
    """Lo que muestra la página sobre Hevy (sin la llave, claro)."""
    token_dir, path = store.token_dir(profile.id), store.db_path(profile.id)
    if path.exists():
        conn = db.connect(path)
        try:
            info = hevy.status(conn, token_dir).to_dict()
        finally:
            conn.close()
    else:
        info = hevy.Status(hevy.has_key(token_dir), 0, None, None, None, None, None, "").to_dict()
    for key in ("actualizado", "importado"):
        if info.get(key):
            info[key] = aware(info[key])
    return info


# ------------------------------------------------------- página del iPhone


def analyze(store: ProfileStore, profile: Profile) -> analysis.Analysis | None:
    path = store.db_path(profile.id)
    if not path.exists():
        return None
    conn = db.connect(path)
    try:
        programa.upgrade(conn)
        return analysis.analyze(conn)
    finally:
        conn.close()


def share_figures(store: ProfileStore) -> int:
    """Los perfiles sin llave de Hevy usan las figuras que trajo la de otro perfil de este mismo Pulsar. Devuelve cuántas."""
    found: dict[str, str] = {}
    for profile in store.list():
        if store.db_path(profile.id).exists() and hevy.has_key(store.token_dir(profile.id)):
            conn = db.connect(store.db_path(profile.id))
            try:
                found = {**hevy.figures(conn), **found}
            finally:
                conn.close()
    for profile in store.list() if found else ():
        if store.db_path(profile.id).exists() and not hevy.has_key(store.token_dir(profile.id)):
            conn = db.connect(store.db_path(profile.id))
            try:
                hevy.use_figures(conn, found)
            finally:
                conn.close()
    return len(found)


NEWS_DAYS = 14


def news(a: analysis.Analysis) -> list[str]:
    """Lo que merece un «llegó algo nuevo»: tus entrenamientos y el sueño de cada noche. Los números que avanzan solos, como la Frescura, no."""
    since = (a.today.date - timedelta(days=NEWS_DAYS)).isoformat()
    trained = [f"entreno:{x.activity_id}" for x in a.activities if x.date >= since and x.activity_id > 0]
    lifted = [f"gimnasio:{w.workout_id}" for w in a.gym if w.date >= since]
    slept = [f"sueno:{day}" for day, w in a.wellness.items() if day >= since and w.sleep_h]
    return sorted([*trained, *lifted, *slept])


def render_view(store: ProfileStore, profile: Profile, result: analysis.Analysis | None) -> dict[str, Any] | None:
    path = store.db_path(profile.id)
    if not path.exists():
        return None
    conn = db.connect(path)
    try:
        races = [list(r) for r in db.races(conn)]
    finally:
        conn.close()
    view: dict[str, Any] = {"version": FORMAT_VERSION, "id": profile.id, "generado": aware(), "races": races,
                            "estilo": dashboard.STYLE, "summary": None, "body": None, "graficos": None, "novedades": []}
    if result is not None:
        parts = dashboard.render_parts(result, races_hint=APP_RACES_HINT, in_app=True)
        view.update(summary=parts.summary, body=parts.body, graficos=parts.payload, novedades=news(result))
    return view


def last_published(cloud: Cloud) -> tuple[dict[str, Any], dict[str, str]] | None:
    """(el índice publicado, ruta -> sha) si se puede reutilizar: de hoy y con la misma versión de la página. Si no, None."""
    try:
        index = json.loads(cloud.gh.read_file("perfiles.json", DATA_BRANCH) or b"{}")
        if index.get("estilo") == dashboard.STYLE and index.get("dia") == date.today().isoformat():
            return index, cloud.gh.files_of(DATA_BRANCH)
    except (GitHubError, ValueError, KeyError, TypeError, AttributeError) as exc:
        log.warning("Se dibujan todos los perfiles: %s", exc)
    return None


def phone_pack(store: ProfileStore, profile: Profile, result: analysis.Analysis | None) -> bytes | None:
    """Lo que el teléfono necesita para calcular el gimnasio (movil.py). Sin eso la página funciona igual, con el servidor."""
    if result is None:
        return None
    conn = db.connect(store.db_path(profile.id))
    try:
        return movil.guardar(conn, result)
    except Exception:
        log.exception("No se pudo preparar el gimnasio para el teléfono")
        return None
    finally:
        conn.close()


def autopilot(cloud: Cloud, results: dict[str, analysis.Analysis | None]) -> None:
    """Deja en Hevy la rutina que sigue de quien encendió el piloto (piloto.py). Si algo falla, la actualización sigue igual."""
    for profile in cloud.store.list():
        a = results.get(profile.id)
        if a is None or not piloto.is_on(a):
            continue
        conn = db.connect(cloud.store.db_path(profile.id))
        try:
            state = piloto.fly(conn, cloud.store.token_dir(profile.id), a, transport=cloud.hevy_transport, sleep=cloud.sleep)
        except Exception:
            log.exception("El piloto automático falló")
            continue
        finally:
            conn.close()
        if state != a.pilot:
            cloud.say("Piloto automático: " + ("con problemas" if state.get("problema") else "rutina al día en Hevy"))
            results[profile.id] = replace(a, pilot=state)


def draw(cloud: Cloud, results: Mapping[str, analysis.Analysis | None], book: avisos.Book,
         last: tuple[dict[str, Any], dict[str, str]] | None = None) -> tuple[dict[str, bytes], dict[str, str]]:
    """(los archivos de la rama de datos, los que siguen igual). Con ``last`` solo se dibujan los perfiles que están en ``results``."""
    store = cloud.store
    active = store.active()
    index: dict[str, Any] = {"version": FORMAT_VERSION, "generado": aware(), "estilo": dashboard.STYLE, "dia": date.today().isoformat(),
                             "activo": active.id if active else None, "perfiles": [],
                             # la llave pública: con ella cada dispositivo cifra tu contraseña de Garmin
                             "clave": cifrado.public_b64(cloud.key),
                             # y la de los avisos: el teléfono la pide para saber quién se los va a mandar
                             "avisos": avisos.public_key(cloud.key)}
    files: dict[str, bytes] = {"LEEME.md": DATA_README.encode("utf-8")}
    before = {x["id"]: x for x in last[0]["perfiles"]} if last else {}
    kept: dict[str, str] = {}
    for profile in store.list():
        path = f"perfiles/{profile.id}.json.gz"
        if last and profile.id not in results and path in last[1] and profile.id in before:
            kept.update({k: last[1][k] for k in (path, f"perfiles/{profile.id}.motor") if k in last[1]})
            index["perfiles"].append(before[profile.id])
            continue
        view = render_view(store, profile, results.get(profile.id))
        if view is not None:
            raw = json.dumps(view, cls=PlotlyJSONEncoder, ensure_ascii=False, separators=(",", ":"))
            files[path] = gzip.compress(raw.encode("utf-8"), 6, mtime=0)
        if packed := phone_pack(store, profile, results.get(profile.id)):
            files[f"perfiles/{profile.id}.motor"] = packed
        status = profile.last_status or ""
        session = store.has_session(profile.id)
        message = STATUS_MESSAGES.get(status, "") or ("" if session else NO_SESSION_MESSAGE)
        index["perfiles"].append({
            "id": profile.id, "name": profile.name, "initials": profile.initials, "color": profile.color,
            "account": masked_email(profile.email),
            "last_sync": aware(profile.last_sync) if profile.last_sync else None,
            "last_status": status, "message": message,
            "has_session": session,
            "has_data": bool(view and view["body"]),
            "generado": view["generado"] if view else None,  # qué datos son: el teléfono sabe si los que guardó siguen al día
            "summary": view["summary"] if view else None,
            "hevy": hevy_info(store, profile),
            "avisos": book.for_profile(profile.id),
        })
    files["perfiles.json"] = json.dumps(index, ensure_ascii=False, indent=1).encode("utf-8")
    return files, kept


def publish(cloud: Cloud, files: Mapping[str, bytes], kept: Mapping[str, str]) -> None:
    """Deja la rama de datos con la foto de hoy."""
    cloud.gh.commit_files(DATA_BRANCH, files, message=f"Pulsar: datos al {date.today().isoformat()}",
                          author=cloud.author, keep_history=False, kept=kept)


# ---------------------------------------------------------------- servidor


def run(cloud: Cloud, request: Request) -> int:
    problem = request.problem()
    if problem:
        cloud.say(f"Pedido inválido: {problem}")
        return 2
    mailbox = Mailbox(cloud, request.request_id)
    if request.request_id:
        ensure_branch(cloud, MAILBOX_BRANCH, MAILBOX_README)
        mailbox.post("trabajando", force=True, etapa="Preparando tus datos", accion=request.action,
                     perfil=request.profile)

    vault = Vault(cloud)
    try:
        restored = vault.load()
    except (GitHubError, cifrado.DecryptError, tarfile.TarError) as exc:
        # Sin el almacén no se puede seguir: guardar ahora borraría tus datos.
        cloud.say(f"No se pudo abrir el almacén: {exc}")
        mailbox.post("error", force=True, mensaje="El servidor no pudo abrir tus datos guardados. "
                                                  "Vuelve a intentar en un rato.")
        return 1
    cloud.say("Almacén abierto." if restored else "Almacén vacío: es la primera vez.")

    store = cloud.store
    imported_assets: list[int] = []
    imported_ids: list[str] = []
    for asset in vault.pending_imports():
        staging = cloud.workdir.parent / f"{cloud.workdir.name}-importar-{asset['id']}"
        try:
            ids = merge_import(store, vault.read_import(asset, staging))
        except (GitHubError, cifrado.DecryptError, tarfile.TarError, ValueError) as exc:
            cloud.say(f"No se pudo importar {asset['name']}: {exc}")
            continue
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        imported_assets.append(int(asset["id"]))
        imported_ids += [i for i in ids if i not in imported_ids]
        cloud.say(f"Importados desde el PC: {', '.join(ids) or 'nada'}")

    failure: BaseException | None = None
    try:
        if request.action == "agregar":
            outcome = login(cloud, mailbox, request)
        elif request.action in ("carrera", "quitar-carrera", "renombrar", "quitar"):
            outcome = simple_action(cloud, request)
        elif request.action == "hevy":
            outcome = hevy_action(cloud, mailbox, request)
        elif request.action == "hevy-archivo":
            outcome = hevy_file_action(cloud, mailbox, request)
        elif request.action == "hevy-rutina":
            outcome = hevy_routine_action(cloud, mailbox, request)
        elif request.action == "iguales":
            outcome = same_action(cloud, request)
        elif request.action == "programa":
            outcome = program_action(cloud, request)
        elif request.action == "lote":
            outcome = batch_action(cloud, mailbox, request)
        elif request.action == "entreno":
            outcome = workout_action(cloud, mailbox, request)
        elif request.action == "plan-carrera":
            outcome = race_plan_action(cloud, mailbox, request)
        elif request.action == "plan-semana":
            outcome = week_plan_action(cloud, request)
        elif request.action == "diario":
            outcome = journal_action(cloud, request)
        elif request.action == "avisos":
            outcome = notices_action(cloud, mailbox, request)
        elif request.action == "importar":
            outcome = sync_many(cloud, mailbox, imported_ids or [p.id for p in store.list()])
        elif request.profile:
            outcome = sync_profile(cloud, mailbox, request.profile)
        else:
            outcome = sync_many(cloud, mailbox, [p.id for p in store.list() if store.has_session(p.id)])
    except Exception as exc:
        log.exception("Error en la acción %s", request.action)
        failure = exc
        outcome = Outcome("error", f"Algo falló en el servidor ({type(exc).__name__}). Vuelve a intentar.")

    if request.action == "hevy-rutina" and not failure and not imported_ids:  # solo se mandó a Hevy: aquí no cambió nada
        return finish(cloud, mailbox, request, outcome)
    # Un cambio tuyo en un solo perfil: se rehace ese, y los demás quedan como estaban. Así demora menos.
    last = last_published(cloud) if request.action in QUICK and not failure and not imported_ids else None
    if last is None:
        mailbox.post("trabajando", force=True, etapa="Guardando", perfil=outcome.profile)
    results: dict[str, analysis.Analysis | None] = {}
    problem: Exception | None = None
    try:
        if last is None:
            share_figures(store)
    except Exception as exc:  # sin ellas se ven los dibujos de Pulsar
        log.warning("No se pudieron compartir las figuras: %s", exc)
    try:
        results = {p.id: analyze(store, p) for p in store.list() if last is None or p.id == request.profile}
    except Exception as exc:  # primero se guarda lo que llegó de Garmin; recién después se reclama
        problem = exc
    autopilot(cloud, results)
    book, due = due_notices(cloud, results)
    with ThreadPoolExecutor(1) as pool:
        # tus datos suben mientras se dibuja la página; nada se publica hasta que estén guardados
        saving = pool.submit(vault.upload, pack(cloud.workdir)) if restored or store.list() or imported_assets else None
        files, kept = {}, {}
        try:
            if not problem:
                files, kept = draw(cloud, results, book, last)
        except Exception as exc:
            problem = exc
        if saving:
            saving.result()
    for asset_id in imported_assets:
        cloud.gh.delete_asset(asset_id)
    try:
        if problem:
            raise problem
        publish(cloud, files, kept)
    except Exception:
        if due:  # nada se mandó todavía: quedan pendientes para la próxima vuelta
            avisos.unmark(due)
            book.save()
            vault.save()
        raise
    mailbox.post(outcome.state, force=True, mensaje=outcome.message, perfil=outcome.profile,
                 nuevas=outcome.new_activities, hevy=outcome.hevy_problem)
    send_notices(cloud, vault, book, due)
    finish(cloud, mailbox, request, outcome, posted=True)
    return 1 if failure else 0


def finish(cloud: Cloud, mailbox: Mailbox, request: Request, outcome: Outcome, *, posted: bool = False) -> int:
    """La respuesta a la página y, ya sin nadie esperando, la limpieza del buzón."""
    if not posted:
        mailbox.post(outcome.state, force=True, mensaje=outcome.message, perfil=outcome.profile)
    cloud.say(f"Resultado: {outcome.state}" + (f" · {outcome.message}" if outcome.message else ""))
    if request.request_id:
        try:
            clean_mailbox(cloud)
        except GitHubError as exc:
            log.warning("No se pudo limpiar el buzón: %s", exc)
    return 0


def main_from_env(env: Mapping[str, str] = os.environ) -> int:
    """Punto de entrada en GitHub Actions: toma todo de las variables de entorno del flujo."""
    import tempfile

    token = env.get("GH_TOKEN") or env.get("GITHUB_TOKEN") or ""
    repo = env.get("GITHUB_REPOSITORY", "")
    secret = env.get("PULSAR_CLAVE", "")
    if not (token and repo and secret):
        print("Faltan GH_TOKEN, GITHUB_REPOSITORY o PULSAR_CLAVE: este comando corre en GitHub Actions.")
        return 2
    actor, actor_id = env.get("GITHUB_ACTOR", "pulsar"), env.get("GITHUB_ACTOR_ID", "")
    author = {"name": AUTHOR_NAME,
              "email": f"{actor_id}+{actor}@users.noreply.github.com" if actor_id else f"{actor}@users.noreply.github.com"}
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    with tempfile.TemporaryDirectory(prefix="pulsar-") as tmp:
        workdir = Path(tmp) / "almacen"
        workdir.mkdir()
        cloud = Cloud(GitHub(token, repo), cifrado.load_private(secret), workdir, author)
        return run(cloud, Request.from_env(env))
