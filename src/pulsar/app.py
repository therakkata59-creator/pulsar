# Escrito por Matías Hernán
"""Pulsar como aplicación: un servidor local, solo para este computador, que se abre en una
ventana tipo app (Edge o Chrome en modo ``--app``).

Seguridad, porque por aquí pasa la contraseña de Garmin y datos de salud:
  * escucha solo en 127.0.0.1 y rechaza otros nombres de host (evita el "DNS rebinding");
  * cada arranque genera un token secreto que la página manda en cada llamada a la API, así
    otra página abierta en el navegador no puede usarla;
  * no permite que otra página la muestre dentro de un marco;
  * la contraseña se usa una vez para pedir los tokens y no se guarda ni se registra.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from . import __version__, analysis, carrera, dashboard, db, diario, entrenador, garmin, gym, hevy, iguales, lock, piloto, plan_semanal, programa, registro, rutinas, sugerencias, ui
from .formats import fmt_short
from .profiles import PLACEHOLDER_NAME, Profile, ProfileStore, masked_email, now_iso
from .sync import run_sync

log = logging.getLogger("pulsar")

DEFAULT_PORT = 8737
WEB_DIR = Path(__file__).with_name("web")
STATIC = {"app.js": "text/javascript", "app.css": "text/css", "icono.svg": "image/svg+xml"}
LOGIN_TTL_S = 15 * 60
AUTO_SYNC_AFTER = timedelta(hours=6)
MAX_BODY = 64 * 1024
MAX_UPLOAD = 40 * 1024 * 1024  # el archivo de Hevy con años de entrenamientos
APP_RACES_HINT = "las que agregues con el botón <b>Carreras</b>"
PROFILE_PAGE = re.compile(r"^/p/([a-z0-9-]{1,40})$")
FIGURE = re.compile(r"^(?:/p)?/figuras/([a-z0-9-]+\.png)$")  # la página pide sus dibujos con una dirección relativa
PAPER = re.compile(r"^(?:/p)?/papel/([a-z0-9-]+\.(?:png|pdf))$")  # el paper y sus páginas (papel_vista.py)
PROFILE_API = re.compile(
    r"^/api/perfiles/([a-z0-9-]{1,40})/(sync|nombre|eliminar|carreras|carreras/borrar|hevy/llave|hevy/archivo|"
    r"hevy/desconectar|hevy/rutina|plan-semana|iguales|programa|plan-carrera|entreno|diario)$")
CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    f"img-src 'self' data: {gym.IMAGE_CSP}; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)

PHASES = {  # fase de la sincronización -> (desde %, hasta %, texto)
    "inicio": (0, 1, "Conectando con Garmin"),
    "perfil": (1, 3, "Leyendo tu perfil y tus zonas de pulso"),
    "actividades": (3, 8, "Buscando actividades nuevas"),
    "detalles": (8, 62, "Descargando el detalle de cada actividad"),
    "diarios": (62, 80, "Descargando sueño, VFC y datos diarios"),
    "estado": (80, 95, "Descargando la carga diaria de Garmin"),
    "ordenando": (95, 96, "Calculando tus métricas"),
    "hevy": (96, 99, "Trayendo tus entrenamientos de Hevy"),
    "listo": (100, 100, "Listo"),
}


@dataclass
class SyncJob:
    profile_id: str
    first: bool  # primera descarga: al terminar, la página se recarga con los gráficos
    state: str = "running"  # running | done | error | login
    phase: str = "inicio"
    percent: float = 0.0
    detail: str = ""
    message: str = ""
    new_activities: int = 0
    warnings: int = 0
    hevy_new: int = 0  # entrenamientos nuevos o cambiados en Hevy
    hevy_problem: str = ""  # por qué no se pudo traer lo de Hevy ("" si anduvo o no usa Hevy)
    started: float = field(default_factory=time.time)
    finished: float | None = None

    def progress(self, phase: str, done: int, total: int) -> None:
        low, high, _ = PHASES.get(phase, (self.percent, self.percent, ""))
        fraction = min(done / total, 1.0) if total else 1.0
        self.phase = phase
        self.percent = max(self.percent, low + (high - low) * fraction)
        self.detail = f"({done} de {total})" if phase in ("detalles", "estado", "hevy") and total > 1 else ""

    def log(self, text: str) -> None:
        log.info("[%s] %s", self.profile_id, text.strip())

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state, "phase": self.phase, "label": PHASES.get(self.phase, (0, 0, ""))[2],
            "detail": self.detail, "percent": round(self.percent), "message": self.message,
            "first": self.first, "new_activities": self.new_activities, "warnings": self.warnings,
            "hevy_new": self.hevy_new, "hevy": self.hevy_problem,
        }


def _login_error(exc: BaseException, *, mfa: bool = False) -> dict[str, Any]:
    log.info("Login fallido: %s", type(exc).__name__)  # nunca el email ni la contraseña
    return {"status": "error", "message": garmin.login_error_message(exc, mfa=mfa)}


class App:
    """Estado de la app: perfiles, logins a medio camino (código MFA) y sincronizaciones."""

    def __init__(
        self,
        store: ProfileStore,
        *,
        garmin_factory: Callable[..., Any] = Garmin,
        session_opener: Callable[[Path], Any] = garmin.open_session,
        delay: float = 0.3,
        hevy_transport: hevy.Transport = hevy.urllib_transport,
        hevy_sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.store = store
        self.hevy_transport = hevy_transport
        self.hevy_sleep = hevy_sleep
        self.secret = secrets.token_urlsafe(32)
        self.garmin_factory = garmin_factory
        self.session_opener = session_opener
        self.delay = delay
        self.port = 0
        self._lock = threading.Lock()
        self._logins: dict[str, tuple[Any, Any, str, str | None, float]] = {}
        self._jobs: dict[str, SyncJob] = {}
        self._identity: dict[str, threading.Thread] = {}
        self._cache: dict[str, tuple[tuple[Any, ...], dashboard.Parts]] = {}

    # ------------------------------------------------------------- login

    def login(self, email: str, password: str, profile_id: str | None = None) -> dict[str, Any]:
        email = email.strip()
        if not email or not password:
            return {"status": "error", "message": "Escribe tu email y tu contraseña de Garmin."}
        if profile_id and self.store.get(profile_id) is None:
            return {"status": "error", "message": "Ese perfil ya no existe."}
        session = self.garmin_factory(email=email, password=password, return_on_mfa=True)
        try:
            status, state = session.login()
        except Exception as exc:
            return _login_error(exc)
        if status == "needs_mfa":
            login_id = secrets.token_urlsafe(16)
            with self._lock:
                self._prune_logins()
                self._logins[login_id] = (session, state, email, profile_id, time.time())
            return {"status": "mfa", "login_id": login_id}
        return self._finish_login(session, email, profile_id)

    def login_mfa(self, login_id: str, code: str) -> dict[str, Any]:
        with self._lock:
            self._prune_logins()
            pending = self._logins.get(login_id)
        if pending is None:
            return {"status": "error", "restart": True,
                    "message": "Pasó mucho rato y el código expiró. Vuelve a escribir tu contraseña."}
        code = re.sub(r"\s+", "", code)
        if not code:
            return {"status": "error", "message": "Escribe el código que te envió Garmin."}
        session, state, email, profile_id, _ = pending
        try:
            session.resume_login(state, code)
        except Exception as exc:
            return _login_error(exc, mfa=True)
        with self._lock:
            self._logins.pop(login_id, None)
        return self._finish_login(session, email, profile_id)

    def _prune_logins(self) -> None:
        limit = time.time() - LOGIN_TTL_S
        for key in [k for k, v in self._logins.items() if v[4] < limit]:
            del self._logins[key]

    def _finish_login(self, session: Any, email: str, profile_id: str | None) -> dict[str, Any]:
        store = self.store
        name = str(getattr(session, "full_name", "") or getattr(session, "display_name", "") or "").strip()
        garmin_id = getattr(session, "profile_id", None)
        garmin_id = garmin_id if isinstance(garmin_id, int) else None
        if profile_id:
            profile = store.get(profile_id)
            if profile is None:
                return {"status": "error", "message": "Ese perfil ya no existe."}
            if profile.garmin_id and garmin_id and profile.garmin_id != garmin_id:
                return {"status": "error", "message": f"Esa cuenta de Garmin no es la del perfil «{profile.name}». "
                                                      "Para sumarla, usa «Agregar cuenta»."}
        else:
            profile = store.find_by_garmin_id(garmin_id) or store.find_by_email(email)
        if profile is None:
            profile = store.create(name or PLACEHOLDER_NAME, email, garmin_id=garmin_id, auto_name=not name)
        token_dir = store.token_dir(profile.id)
        token_dir.mkdir(parents=True, exist_ok=True)
        garmin.clear_tokens(token_dir)
        session.client.dump(str(token_dir))
        changes: dict[str, Any] = {"email": email, "garmin_id": garmin_id or profile.garmin_id}
        if profile.auto_name and name:
            changes.update(name=name, auto_name=False)
        profile = store.update(profile.id, **changes)
        store.set_active(profile.id)
        log.info("Sesión guardada para el perfil %s", profile.id)
        self.start_sync(profile.id)
        return {"status": "ok", "profile": profile.id, "url": f"/p/{profile.id}"}

    # -------------------------------------------------------- identidad

    def refresh_identities(self) -> None:
        """Completa en segundo plano el nombre de los perfiles que aún no lo tienen."""
        for profile in self.store.list():
            if (profile.auto_name or not profile.garmin_id) and self.store.has_session(profile.id):
                thread = threading.Thread(target=self._identity_job, args=(profile.id,), daemon=True)
                self._identity[profile.id] = thread
                thread.start()

    def _identity_job(self, profile_id: str) -> None:
        try:
            self._remember_identity(profile_id, self.session_opener(self.store.token_dir(profile_id)))
        except Exception as exc:
            log.info("No se pudo leer el nombre del perfil %s: %s", profile_id, type(exc).__name__)

    def _remember_identity(self, profile_id: str, session: Any) -> None:
        profile = self.store.get(profile_id)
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
            self.store.update(profile_id, **changes)

    # ------------------------------------------------------ sincronizar

    def job(self, profile_id: str) -> SyncJob | None:
        with self._lock:
            return self._jobs.get(profile_id)

    def start_sync(self, profile_id: str) -> SyncJob:
        with self._lock:
            current = self._jobs.get(profile_id)
            if current and current.state == "running":
                return current
            job = SyncJob(profile_id, first=not self.store.has_data(profile_id))
            self._jobs[profile_id] = job
        threading.Thread(target=self._run_sync, args=(job,), name=f"sync-{profile_id}", daemon=True).start()
        return job

    def _run_sync(self, job: SyncJob) -> None:
        store, pid = self.store, job.profile_id
        identity = self._identity.pop(pid, None)
        if identity is not None:
            identity.join(timeout=60)  # que no usen la misma sesión a la vez
        state, message = "done", ""
        try:
            try:
                session = self.session_opener(store.token_dir(pid))
                self._remember_identity(pid, session)
                db_file = store.db_path(pid)
                with lock.exclusive(lock.lock_path(db_file)):
                    conn = db.connect(db_file)
                    try:
                        api = garmin.GarminApi(session, delay=self.delay, log=job.log)
                        report = run_sync(conn, api, log=job.log, progress=job.progress)
                    finally:
                        conn.close()
                job.new_activities = report.activities_new
                job.warnings = len(report.errors)
                store.update(pid, last_sync=now_iso(), last_status="ok" if not report.errors else "ok con avisos")
            except lock.AlreadyRunning:
                job.state, job.message = "error", "Este perfil ya se está actualizando en otra ventana. Espera a que termine."
                return
            except (garmin.NotLoggedIn, GarminConnectAuthenticationError):
                state, message = "login", "La sesión de Garmin de este perfil expiró. Vuelve a ingresar tu contraseña."
            except GarminConnectTooManyRequestsError:
                state, message = "error", ("Garmin está limitando las consultas. Lo descargado quedó guardado; "
                                           "prueba de nuevo en unos minutos.")
            except GarminConnectConnectionError:
                state, message = "error", "No se pudo conectar con Garmin. Revisa tu conexión y vuelve a intentar."
            except Exception as exc:
                log.exception("Error al sincronizar el perfil %s", pid)
                state, message = "error", (f"Algo falló al actualizar ({type(exc).__name__}). "
                                           "Lo descargado quedó guardado.")
            self._sync_hevy(job)  # Hevy va aparte: aunque Garmin falle, trae lo nuevo del gimnasio
            self._autopilot(pid)
            if state == "done":
                job.phase, job.percent, job.detail = "listo", 100.0, ""
            job.state, job.message = state, message
        finally:
            job.finished = time.time()
            with self._lock:
                self._cache.pop(pid, None)

    def _sync_hevy(self, job: SyncJob) -> None:
        """Si el perfil conectó su llave de Hevy, trae lo nuevo. Un problema queda como aviso, no como error."""
        token_dir, db_file = self.store.token_dir(job.profile_id), self.store.db_path(job.profile_id)
        if not hevy.has_key(token_dir) or not db_file.exists():
            return
        job.progress("hevy", 0, 1)
        try:
            with lock.exclusive(lock.lock_path(db_file)):
                conn = db.connect(db_file)
                try:
                    result, problem = hevy.sync_with_key(
                        conn, token_dir, transport=self.hevy_transport, sleep=self.hevy_sleep,
                        progress=lambda done, total: job.progress("hevy", done, total))
                finally:
                    conn.close()
        except lock.AlreadyRunning:
            result, problem = None, "Hevy no se actualizó: el perfil está ocupado en otra ventana."
        except Exception as exc:
            log.exception("Error al traer Hevy del perfil %s", job.profile_id)
            result, problem = None, f"Algo falló al traer tus entrenamientos de Hevy ({type(exc).__name__})."
        if result is not None:
            job.hevy_new = result.changed
        job.hevy_problem = problem

    def _autopilot(self, profile_id: str) -> None:
        """Con el piloto encendido, deja en Hevy la rutina que sigue (piloto.py). Un problema queda en su tarjeta."""
        store = self.store
        if not hevy.has_key(store.token_dir(profile_id)) or not store.db_path(profile_id).exists():
            return
        try:
            with lock.exclusive(lock.lock_path(store.db_path(profile_id))):
                conn = db.connect(store.db_path(profile_id))
                try:
                    if analysis.saved_json(conn, analysis.PILOT_KEY).get("encendido") is True and (a := analysis.analyze(conn)):
                        piloto.fly(conn, store.token_dir(profile_id), a, transport=self.hevy_transport, sleep=self.hevy_sleep)
                finally:
                    conn.close()
        except lock.AlreadyRunning:
            pass  # lo hará la próxima actualización
        except Exception:
            log.exception("El piloto automático falló en el perfil %s", profile_id)

    # ----------------------------------------------------------- páginas

    def parts(self, profile_id: str) -> dashboard.Parts | None:
        """Dashboard del perfil; se recalcula solo si cambió la base o el día."""
        path = self.store.db_path(profile_id)
        if not path.exists():
            return None
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size, date.today().isoformat())
        with self._lock:
            cached = self._cache.get(profile_id)
        if cached and cached[0] == key:
            return cached[1]
        conn = db.connect(path)
        try:
            programa.upgrade(conn)
            result = analysis.analyze(conn)
        finally:
            conn.close()
        if result is None:
            return None
        built = dashboard.render_parts(result, races_hint=APP_RACES_HINT, in_app=True)
        with self._lock:
            self._cache[profile_id] = (key, built)
        return built

    def races(self, profile_id: str) -> list[tuple[str, str, str]]:
        path = self.store.db_path(profile_id)
        if not path.exists():
            return []
        conn = db.connect(path)
        try:
            return db.races(conn)
        finally:
            conn.close()

    def profile_page(self, profile: Profile) -> str:
        store = self.store
        self.store.set_active(profile.id)
        job = self.job(profile.id)
        running = bool(job and job.state == "running")
        has_session = store.has_session(profile.id)
        parts = self.parts(profile.id)
        stale = True
        if profile.last_sync:
            try:
                stale = datetime.now() - datetime.fromisoformat(profile.last_sync) > AUTO_SYNC_AFTER
            except ValueError:
                stale = True
        recent_job = job if job and (running or job.state in ("error", "login")) else None
        data = {
            "page": "profile",
            "profile": {"id": profile.id, "name": profile.name, "account": masked_email(profile.email),
                        "has_session": has_session, "has_data": parts is not None,
                        "hevy_key": hevy.has_key(store.token_dir(profile.id))},
            "job": recent_job.snapshot() if recent_job else None,
            "auto_sync": has_session and not running and stale and recent_job is None,
        }
        return ui.profile_page(
            token=self.secret, profiles=store.list(), profile=store.get(profile.id) or profile, parts=parts,
            has_session=has_session, running=running, races=self.races(profile.id), data=data,
            hevy_status=self.hevy_status(profile.id),
        )

    # -------------------------------------------------------- acciones

    def rename(self, profile_id: str, name: str) -> dict[str, Any]:
        try:
            profile = self.store.rename(profile_id, name)
        except ValueError as exc:
            return {"status": "error", "message": str(exc)}
        return {"status": "ok", "name": profile.name}

    def delete(self, profile_id: str) -> dict[str, Any]:
        job = self.job(profile_id)
        if job and job.state == "running":
            return {"status": "error", "message": "Espera a que termine la actualización para eliminar el perfil."}
        with self._lock:
            self._cache.pop(profile_id, None)
            self._jobs.pop(profile_id, None)
        try:
            removed = self.store.delete(profile_id)
        except OSError:
            log.exception("No se pudo borrar el perfil %s", profile_id)
            return {"status": "error", "message": "No se pudo borrar: algún archivo del perfil está en uso. "
                                                  "Cierra otras ventanas de Pulsar y vuelve a intentar."}
        return {"status": "ok" if removed else "error", "message": "" if removed else "Ese perfil no existe."}

    def add_race(self, profile_id: str, day: str, name: str) -> dict[str, Any]:
        try:
            day = date.fromisoformat(day).isoformat()
        except (TypeError, ValueError):
            return {"status": "error", "message": "Elige la fecha de la carrera."}
        path = self.store.db_path(profile_id)
        conn = db.connect(path)
        try:
            name = " ".join(name.split())[:80]
            if not name:
                row = conn.execute(
                    "SELECT name FROM activities WHERE date = ? ORDER BY distance_m DESC LIMIT 1", (day,)
                ).fetchone()
                name = row["name"] if row and row["name"] else "Carrera"
            db.add_race(conn, day, name)
        finally:
            conn.close()
        return {"status": "ok"}

    # -------------------------------------------------------------- Hevy

    def hevy_status(self, profile_id: str) -> hevy.Status:
        token_dir, path = self.store.token_dir(profile_id), self.store.db_path(profile_id)
        if not path.exists():
            return hevy.Status(hevy.has_key(token_dir), 0, None, None, None, None, None, "")
        conn = db.connect(path)
        try:
            return hevy.status(conn, token_dir)
        finally:
            conn.close()

    def _with_db(self, profile_id: str, work: Callable[[Any], dict[str, Any]]) -> dict[str, Any]:
        """Hace ``work(conn)`` con la base del perfil tomada, para no chocar con una actualización."""
        job = self.job(profile_id)
        if job and job.state == "running":
            return {"status": "error", "message": "Espera a que termine la actualización y vuelve a intentar."}
        db_file = self.store.db_path(profile_id)
        try:
            with lock.exclusive(lock.lock_path(db_file)):
                conn = db.connect(db_file)
                try:
                    return work(conn)
                finally:
                    conn.close()
        except lock.AlreadyRunning:
            return {"status": "error", "message": "Este perfil se está actualizando en otra ventana. Espera a que termine."}
        finally:
            with self._lock:
                self._cache.pop(profile_id, None)

    def hevy_connect(self, profile_id: str, key: str) -> dict[str, Any]:
        token_dir = self.store.token_dir(profile_id)

        def work(conn: Any) -> dict[str, Any]:
            try:
                hevy.connect(conn, token_dir, key, transport=self.hevy_transport, sleep=self.hevy_sleep)
            except hevy.HevyError as exc:
                return {"status": "error", "message": str(exc)}
            total = hevy.status(conn, token_dir).workouts
            log.info("Hevy conectado para el perfil %s", profile_id)  # nunca la llave
            return {"status": "ok", "message": f"Hevy conectado: {total} entrenamiento{'s' if total != 1 else ''}. "
                                               "Desde ahora se actualiza solo."}

        return self._with_db(profile_id, work)

    def hevy_import(self, profile_id: str, text: str) -> dict[str, Any]:
        def work(conn: Any) -> dict[str, Any]:
            try:
                result = hevy.import_export(conn, text)
            except hevy.FileError as exc:
                return {"status": "error", "message": str(exc)}
            return {"status": "ok", "message": import_message(result)}

        return self._with_db(profile_id, work)

    def workout(self, profile_id: str, data: Any) -> dict[str, Any]:
        """Un entrenamiento hecho en Pulsar: guardarlo, mandarlo a Hevy o borrarlo."""
        token_dir = self.store.token_dir(profile_id)

        def work(conn: Any) -> dict[str, Any]:
            try:
                return {"status": "ok", "message": registro.act(conn, token_dir, data, transport=self.hevy_transport, sleep=self.hevy_sleep)}
            except (ValueError, hevy.HevyError) as exc:
                return {"status": "error", "message": str(exc)}

        return self._with_db(profile_id, work)

    def hevy_disconnect(self, profile_id: str, forget: bool) -> dict[str, Any]:
        token_dir = self.store.token_dir(profile_id)

        def work(conn: Any) -> dict[str, Any]:
            had_key = hevy.has_key(token_dir)
            hevy.disconnect(conn, token_dir, forget=forget)
            return {"status": "ok", "message": f"Listo: {hevy.forgotten_message(had_key)}" if forget
                    else "Listo: Pulsar ya no trae lo nuevo de Hevy. Lo que ya estaba se mantiene."}

        return self._with_db(profile_id, work)

    def hevy_send(self, profile_id: str, key: str, add: Any = None) -> dict[str, Any]:
        """«Mandar a Hevy»: la próxima sesión de una rutina, como rutina de la carpeta «Pulsar». ``add``: los sugeridos que marcaste."""
        token_dir = self.store.token_dir(profile_id)

        def work(conn: Any) -> dict[str, Any]:
            try:
                sent = rutinas.send_from(conn, token_dir, key, sugerencias.keys(add), transport=self.hevy_transport, sleep=self.hevy_sleep)
            except hevy.HevyError as exc:
                return {"status": "error", "message": str(exc)}
            return {"status": "ok", "message": sent}

        return self._with_db(profile_id, work)

    def save_week_plan(self, profile_id: str, days: Any) -> dict[str, Any]:
        """«Tu semana de gimnasio»: la rutina que elegiste para cada día."""
        def work(conn: Any) -> dict[str, Any]:
            try:
                return {"status": "ok", "message": plan_semanal.message(plan_semanal.save(conn, days))}
            except ValueError as exc:
                return {"status": "error", "message": str(exc)}

        return self._with_db(profile_id, work)

    def journal(self, profile_id: str, data: Any) -> dict[str, Any]:
        """Tu diario de hábitos (y tu ciclo)."""
        def work(conn: Any) -> dict[str, Any]:
            try:
                return {"status": "ok", "message": diario.act(conn, data, date.today())}
            except ValueError as exc:
                return {"status": "error", "message": str(exc)}

        return self._with_db(profile_id, work)

    def race_plan(self, profile_id: str, data: Any) -> dict[str, Any]:
        """Tu plan de carrera: crearlo, responder a un cambio, mandarlo al reloj o quitarlo."""
        token_dir = self.store.token_dir(profile_id)

        def work(conn: Any) -> dict[str, Any]:
            try:
                return {"status": "ok", "message": entrenador.act(conn, token_dir, data, opener=self.session_opener, sleep=self.hevy_sleep)}
            except (carrera.BadGoal, entrenador.WatchError) as exc:
                return {"status": "error", "message": str(exc)}

        return self._with_db(profile_id, work)

    def save_same(self, profile_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """«¿Es el mismo en tus gimnasios?»: lo que respondiste de cada ejercicio."""
        def work(conn: Any) -> dict[str, Any]:
            try:
                return {"status": "ok", "message": iguales.act(conn, data)}
            except ValueError as exc:
                return {"status": "error", "message": str(exc)}

        return self._with_db(profile_id, work)

    def save_program(self, profile_id: str, answer: Any) -> dict[str, Any]:
        """«¿Quién arma tus rutinas?»: tú, o las que sugiere Pulsar."""
        def work(conn: Any) -> dict[str, Any]:
            try:
                return {"status": "ok", "message": piloto.choose(conn, answer)}
            except ValueError as exc:
                return {"status": "error", "message": str(exc)}

        done = self._with_db(profile_id, work)
        if done["status"] == "ok" and isinstance(answer, dict) and "piloto" in answer:
            self._autopilot(profile_id)
        return done

    def remove_race(self, profile_id: str, day: str) -> dict[str, Any]:
        conn = db.connect(self.store.db_path(profile_id))
        try:
            removed = db.remove_race(conn, str(day))
        finally:
            conn.close()
        return {"status": "ok" if removed else "error", "message": "" if removed else "Esa carrera no estaba marcada."}


def import_message(result: hevy.ImportResult) -> str:
    """«Listo: 164 entrenamientos de Hevy, del 3 ene 2025 al 9 dic.»"""
    if not result.workouts:
        return "Listo: todo lo del archivo ya estaba, traído con tu llave de Hevy."
    today = date.today()
    span = ""
    if result.first and result.last:
        span = (f", del {fmt_short(date.fromisoformat(result.first), today)} al "
                f"{fmt_short(date.fromisoformat(result.last), today)}")
    extra = f" ({result.skipped} ya estaban con tu llave)" if result.skipped else ""
    return f"Listo: {result.workouts} entrenamiento{'s' if result.workouts != 1 else ''} de Hevy{span}{extra}."


# ------------------------------------------------------------- servidor HTTP


_plotly_bytes: bytes | None = None


def _plotly() -> bytes:
    global _plotly_bytes
    if _plotly_bytes is None:
        from plotly.offline import get_plotlyjs

        _plotly_bytes = get_plotlyjs().encode("utf-8")
    return _plotly_bytes


class Handler(BaseHTTPRequestHandler):
    server_version = "Pulsar"
    sys_version = ""

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - firma de la clase base
        log.debug("%s %s", self.address_string(), format % args)

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    # ------------------------------------------------------- respuestas

    def _send(self, status: int, body: bytes, content_type: str, *, cache: str = "no-store",
              headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _html(self, text: str, status: int = 200) -> None:
        self._send(status, text.encode("utf-8"), "text/html; charset=utf-8")

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _text(self, text: str, status: int) -> None:
        self._send(status, text.encode("utf-8"), "text/plain; charset=utf-8")

    def _redirect(self, location: str) -> None:
        self._send(302, b"", "text/plain; charset=utf-8", headers={"Location": location})

    # --------------------------------------------------------- controles

    def _origins(self) -> set[str]:
        port = self.app.port
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") in self._origins()

    def _token_ok(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Pulsar-Token", ""), self.app.secret)

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {f"http://{o}" for o in self._origins()}:
            return False
        return self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")

    def _body(self, limit: int = MAX_BODY) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length < 0 or length > limit:
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    # ------------------------------------------------------------ rutas

    def _handle(self, method: str) -> None:
        try:
            if not self._host_ok():
                return self._text("Pulsar solo responde en este computador.", 403)
            path = urlsplit(self.path).path
            if path.startswith("/api/"):
                if not self._token_ok() or not self._same_origin():
                    return self._json({"status": "error", "message": "Sin permiso."}, 403)
                return self._api(method, path)
            if method != "GET":
                return self._text("Método no permitido.", 405)
            return self._page(path)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return None
        except Exception:
            log.exception("Error atendiendo %s %s", method, self.path)
            try:
                self._text("Algo falló en Pulsar. Revisa data/pulsar.log.", 500)
            except OSError:
                pass

    def _page(self, path: str) -> None:
        app = self.app
        if path == "/":
            active = app.store.active()
            if active is None:
                return self._html(ui.welcome_page(app.secret))
            return self._redirect(f"/p/{active.id}")
        match = PROFILE_PAGE.match(path)
        if match:
            profile = app.store.get(match.group(1))
            if profile is None:
                return self._redirect("/")
            return self._html(app.profile_page(profile))
        if path == "/static/plotly.js":
            return self._send(200, _plotly(), "text/javascript; charset=utf-8", cache="max-age=604800, immutable")
        if path.startswith("/static/") and path[len("/static/"):] in STATIC:
            name = path[len("/static/"):]
            return self._send(200, (WEB_DIR / name).read_bytes(), f"{STATIC[name]}; charset=utf-8", cache="no-cache")
        figure = FIGURE.match(path)
        if figure and (WEB_DIR / "figuras" / figure[1]).is_file():
            return self._send(200, (WEB_DIR / "figuras" / figure[1]).read_bytes(), "image/png", cache="max-age=604800")
        paper = PAPER.match(path)
        if paper and (WEB_DIR / "papel" / paper[1]).is_file():
            return self._send(200, (WEB_DIR / "papel" / paper[1]).read_bytes(), "application/pdf" if paper[1].endswith(".pdf") else "image/png", cache="no-cache")
        if path == "/ping":
            return self._json({"app": "pulsar", "version": __version__})
        return self._text("No existe esa página.", 404)

    def _api(self, method: str, path: str) -> None:
        app = self.app
        if method == "POST":
            upload = path.endswith("/hevy/archivo")
            body = self._body(MAX_UPLOAD if upload else MAX_BODY)
            if body is None:
                message = ("El archivo es demasiado grande (más de 40 MB)." if upload else "Pedido inválido.")
                return self._json({"status": "error", "message": message}, 400)
        else:
            body = {}
        if path == "/api/login" and method == "POST":
            return self._json(app.login(str(body.get("email") or ""), str(body.get("password") or ""),
                                        str(body.get("profile_id") or "") or None))
        if path == "/api/login/mfa" and method == "POST":
            return self._json(app.login_mfa(str(body.get("login_id") or ""), str(body.get("code") or "")))
        match = PROFILE_API.match(path)
        if not match:
            return self._json({"status": "error", "message": "No existe."}, 404)
        profile_id, action = match.groups()
        if app.store.get(profile_id) is None:
            return self._json({"status": "error", "message": "Ese perfil no existe."}, 404)
        if action == "sync":
            if method == "POST":
                if not app.store.has_session(profile_id):
                    return self._json({"status": "login", "message": "Este perfil no tiene sesión de Garmin.",
                                       "job": {"state": "login", "message": "Inicia sesión para descargar sus datos."}})
                return self._json({"status": "ok", "job": app.start_sync(profile_id).snapshot()})
            job = app.job(profile_id)
            return self._json({"status": "ok", "job": job.snapshot() if job else None})
        if method != "POST":
            return self._json({"status": "error", "message": "Método no permitido."}, 405)
        if action == "nombre":
            return self._json(app.rename(profile_id, str(body.get("name") or "")))
        if action == "eliminar":
            return self._json(app.delete(profile_id))
        if action == "carreras":
            return self._json(app.add_race(profile_id, str(body.get("date") or ""), str(body.get("name") or "")))
        if action == "hevy/llave":
            return self._json(app.hevy_connect(profile_id, str(body.get("key") or "")))
        if action == "hevy/archivo":
            return self._json(app.hevy_import(profile_id, str(body.get("csv") or "")))
        if action == "hevy/desconectar":
            return self._json(app.hevy_disconnect(profile_id, bool(body.get("forget"))))
        if action == "hevy/rutina":
            return self._json(app.hevy_send(profile_id, str(body.get("key") or ""), body.get("sumar")))
        if action == "iguales":
            return self._json(app.save_same(profile_id, body))
        if action == "programa":
            return self._json(app.save_program(profile_id, body.get("programa")))
        if action == "entreno":
            return self._json(app.workout(profile_id, body))
        if action == "plan-carrera":
            return self._json(app.race_plan(profile_id, body))
        if action == "plan-semana":
            return self._json(app.save_week_plan(profile_id, body.get("dias")))
        if action == "diario":
            return self._json(app.journal(profile_id, body))
        return self._json(app.remove_race(profile_id, str(body.get("date") or "")))


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # en Windows, reusar la dirección permitiría dos servidores en el mismo puerto

    def __init__(self, address: tuple[str, int], app: App) -> None:
        super().__init__(address, Handler)
        self.app = app
        app.port = self.server_address[1]


# --------------------------------------------------------------- arranque


def _browsers() -> list[Path]:
    """Edge o Chrome, que pueden abrir una ventana sin barra de direcciones (modo app)."""
    if sys.platform != "win32":
        return []
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    found = []
    for relative in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        for root in roots:
            if root and (Path(root) / relative).is_file():
                found.append(Path(root) / relative)
                break
    return found


def open_window(url: str) -> None:
    for exe in _browsers():
        try:
            # cwd fuera del proyecto: así el navegador no deja "en uso" la carpeta de Pulsar
            subprocess.Popen([str(exe), f"--app={url}", "--window-size=1440,960"], cwd=Path.home(),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue
    webbrowser.open(url)


def _running(state_file: Path) -> str | None:
    """URL de otra Pulsar ya abierta en este computador, si la hay."""
    try:
        port = int(json.loads(state_file.read_text(encoding="utf-8"))["port"])
        url = f"http://127.0.0.1:{port}/"
        with urlopen(Request(url + "ping"), timeout=1.5) as response:  # noqa: S310 - solo localhost
            if json.loads(response.read()).get("app") == "pulsar":
                return url
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def _setup_logging(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 1_000_000:
        path.unlink()
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def serve(
    store: ProfileStore | None = None,
    *,
    port: int = DEFAULT_PORT,
    open_browser: bool = True,
    out: Callable[[str], None] = print,
) -> int:
    store = store or ProfileStore()
    state_file = store.data_dir / "app.json"
    running = _running(state_file)
    if running:
        out(f"Pulsar ya estaba abierto: {running}")
        if open_browser:
            open_window(running)
        return 0
    _setup_logging(store.data_dir / "pulsar.log")
    app = App(store)
    try:
        httpd = Server(("127.0.0.1", port), app)
    except OSError:  # puerto ocupado por otro programa: cualquiera libre
        httpd = Server(("127.0.0.1", 0), app)
    url = f"http://127.0.0.1:{app.port}/"
    state_file.write_text(json.dumps({"port": app.port, "pid": os.getpid()}), encoding="utf-8")
    app.refresh_identities()
    out(f"Pulsar está abierto en {url}")
    out("Deja esta ventana abierta mientras usas la app. Ciérrala (o Ctrl+C) para salir.")
    log.info("Pulsar %s escuchando en %s", __version__, url)
    if open_browser:
        open_window(url)
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        out("Cerrando Pulsar...")
    finally:
        httpd.server_close()
        try:
            if json.loads(state_file.read_text(encoding="utf-8")).get("pid") == os.getpid():
                state_file.unlink()
        except (OSError, ValueError):
            pass
    return 0
