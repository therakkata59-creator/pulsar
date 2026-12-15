# Escrito por Matías Hernán
"""Línea de comandos de Pulsar. Sin argumentos, ``pulsar.cmd`` abre la app.

Cada comando trabaja sobre un perfil: el último que se usó, o el que se indique
con ``--perfil`` (su id o su nombre).
"""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import shutil
import sqlite3
import sys
import webbrowser
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from garminconnect import (
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from . import __version__, analysis, dashboard, db, garmin, hevy, lock, progresion, rutinas
from .profiles import PLACEHOLDER_NAME, Profile, ProfileStore, masked_email, now_iso
from .sync import SyncReport, rebuild, run_sync

DAILY_FIELDS = {
    "resting_hr": "FC en reposo",
    "hrv_last_night": "VFC",
    "sleep_s": "Sueño",
    "bb_high": "Body Battery",
    "steps": "Pasos",
    "readiness_score": "Readiness",
    "garmin_chronic_load": "Carga crónica Garmin",
    "vo2max": "VO2max",
}
ATHLETE_LABELS = {
    "hr_max": ("FC máx", " lpm"),
    "hr_rest": ("FC reposo", " lpm"),
    "lthr": ("FC umbral", " lpm"),
    "hr_zone_method": ("método de zonas", ""),
    "vo2max_running": ("VO2max", ""),
}


def _out(message: str = "") -> None:
    print(message, flush=True)


def _launcher() -> str:
    return os.environ.get("PULSAR_LAUNCHER", "pulsar")


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"fecha inválida '{value}' (usa AAAA-MM-DD)") from exc


# ---------------------------------------------------------------- perfiles


def _store() -> ProfileStore:
    return ProfileStore()


def _no_profiles() -> str:
    return (f"Todavía no hay perfiles. Abre la app con  {_launcher()}  y agrega tu cuenta de Garmin, "
            f"o corre:  {_launcher()} login")


def _find(store: ProfileStore, wanted: str) -> Profile | None:
    wanted = wanted.strip()
    return next((p for p in store.list() if wanted in (p.id, p.name) or p.name.lower() == wanted.lower()), None)


def _profile(store: ProfileStore, args: argparse.Namespace) -> Profile | None:
    """El perfil pedido con --perfil, o el último usado. Explica qué hacer si no hay."""
    wanted = getattr(args, "perfil", None)
    if wanted:
        profile = _find(store, wanted)
        if profile is None:
            _out(f"No existe el perfil «{wanted}». Para verlos:  {_launcher()} perfiles")
        return profile
    profile = store.active()
    if profile is None:
        _out(_no_profiles())
    return profile


def _flag(profile: Profile, store: ProfileStore) -> str:
    return f" --perfil {profile.id}" if len(store.list()) > 1 else ""


# ------------------------------------------------------------------ login


def cmd_login(args: argparse.Namespace) -> int:
    store = _store()
    target = None
    if args.perfil:
        target = _find(store, args.perfil)
        if target is None:
            _out(f"No existe el perfil «{args.perfil}». Para verlos:  {_launcher()} perfiles")
            return 1
    staging = store.sessions_dir / f".nuevo-{secrets.token_hex(4)}"
    _out("Inicia sesión con tu cuenta de Garmin Connect.")
    _out("La contraseña no se guarda: se usa solo ahora para obtener un permiso de acceso (token)")
    _out(f"que queda en {store.sessions_dir}")
    _out()
    try:
        try:
            session = garmin.interactive_login(staging)
        except GarminConnectTooManyRequestsError:
            _out("Garmin bloqueó por un rato los intentos de login. Espera unos minutos y vuelve a intentar.")
            return 1
        except GarminConnectAuthenticationError as exc:
            _out(f"No se pudo iniciar sesión: {exc}")
            return 1
        except GarminConnectConnectionError as exc:
            _out(f"Error de conexión con Garmin: {exc}")
            return 1
        except (KeyboardInterrupt, EOFError):
            _out("\nLogin cancelado.")
            return 130
        try:
            name = session.get_full_name() or session.display_name
        except Exception:
            name = None
        email = str(getattr(session, "username", "") or "")
        garmin_id = getattr(session, "profile_id", None)
        garmin_id = garmin_id if isinstance(garmin_id, int) else None
        if target is not None and target.garmin_id and garmin_id and target.garmin_id != garmin_id:
            _out(f"Esa cuenta de Garmin no es la del perfil «{target.name}». "
                 f"Para sumarla como otro perfil, corre:  {_launcher()} login")
            return 1
        profile = target or store.find_by_garmin_id(garmin_id) or store.find_by_email(email)
        if profile is None:
            profile = store.create(name or PLACEHOLDER_NAME, email, garmin_id=garmin_id, auto_name=not name)
        store.install_session(profile.id, staging)
        changes: dict[str, Any] = {"email": email or profile.email, "garmin_id": garmin_id or profile.garmin_id}
        if profile.auto_name and name:
            changes.update(name=name, auto_name=False)
        profile = store.update(profile.id, **changes)
        store.set_active(profile.id)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    _out()
    _out(f"Sesión iniciada como: {name or '(sin nombre)'}  →  perfil «{profile.name}» (id: {profile.id})")
    _out(f"Siguiente paso:  {_launcher()} sync{_flag(profile, store)}")
    return 0


def cmd_logout(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 1
    if garmin.clear_tokens(store.token_dir(profile.id)):
        _out(f"Sesión de Garmin del perfil «{profile.name}» borrada de este equipo. Sus datos se conservan.")
    else:
        _out(f"El perfil «{profile.name}» no tenía sesión guardada.")
    return 0


def cmd_profiles(args: argparse.Namespace) -> int:
    store = _store()
    profiles = store.list()
    if not profiles:
        _out(_no_profiles())
        return 0
    active = store.active()
    for p in profiles:
        mark = "*" if active and p.id == active.id else " "
        session = "con sesión" if store.has_session(p.id) else "sin sesión"
        synced = (p.last_sync or "nunca").replace("T", " ")[:16]
        account = masked_email(p.email)
        _out(f" {mark} {p.id:<16} {p.name:<24} {account:<24} {session:<11} última sync: {synced}")
    _out()
    _out(f"* = el que usan los comandos por defecto. Para otro:  {_launcher()} status --perfil ID")
    return 0


# ------------------------------------------------------------------- sync


def _print_report(report: SyncReport) -> None:
    _out()
    _out("Resumen de la sincronización")
    _out(f"  Actividades revisadas: {report.activities_seen} ({report.activities_new} nuevas)")
    if report.details_ok or report.details_without_data:
        _out(f"  Detalles descargados: {report.details_ok} (sin datos: {report.details_without_data})")
    _out(f"  Consultas a Garmin: {report.api_calls}")
    if report.errors:
        _out(f"  Avisos ({len(report.errors)}), se reintentan en la próxima sincronización:")
        for error in report.errors[:10]:
            _out(f"    - {error}")
        if len(report.errors) > 10:
            _out(f"    ... y {len(report.errors) - 10} más")


def _with_db_lock(db_file: Path, action: Callable[[], int]) -> int:
    """Una sola sincronización o reconstrucción a la vez sobre la misma base."""
    try:
        with lock.exclusive(lock.lock_path(db_file)):
            return action()
    except lock.AlreadyRunning:
        _out("Ya hay una sincronización o reconstrucción corriendo en otra ventana. "
             "Espera a que termine y vuelve a intentar.")
        return 1


def cmd_sync(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 2
    try:
        session = garmin.open_session(store.token_dir(profile.id))
    except garmin.NotLoggedIn as exc:
        _out(f"{exc} Primero corre:  {_launcher()} login{_flag(profile, store)}")
        return 2
    except GarminConnectTooManyRequestsError:
        _out("Garmin está limitando las consultas. Prueba de nuevo en unos minutos.")
        return 1
    except GarminConnectConnectionError as exc:
        _out(f"Error de conexión con Garmin: {exc}")
        return 1
    return _with_db_lock(store.db_path(profile.id), lambda: _sync(args, session, store, profile))


def _sync(args: argparse.Namespace, session: Any, store: ProfileStore, profile: Profile) -> int:
    _out(f"Perfil: {profile.name}")
    conn = db.connect(store.db_path(profile.id))
    api = garmin.GarminApi(session, delay=args.delay, log=_out)
    try:
        report = run_sync(
            conn,
            api,
            since=args.since,
            full=args.full,
            details=not args.no_details,
            daily=not args.no_daily,
            log=_out,
        )
        store.update(profile.id, last_sync=now_iso(), last_status="ok" if not report.errors else "ok con avisos")
        _print_report(report)
        _sync_hevy(conn, store.token_dir(profile.id))
        _out()
        _print_status(conn)
        return 0
    except KeyboardInterrupt:
        _out("\nSincronización interrumpida. Lo descargado quedó guardado; vuelve a correr sync para seguir.")
        return 130
    except GarminConnectTooManyRequestsError:
        _out("Garmin sigue limitando las consultas. Lo descargado quedó guardado; prueba de nuevo en un rato.")
        return 1
    except GarminConnectAuthenticationError:
        _out(f"Garmin rechazó la sesión. Vuelve a iniciarla con:  {_launcher()} login{_flag(profile, store)}")
        return 2
    finally:
        conn.close()


# ----------------------------------------------------------------- status


def _fmt(value: Any, suffix: str = "") -> str:
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return value + suffix
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"{value}{suffix}"


def _print_status(conn: sqlite3.Connection) -> None:
    n_act, first, last = conn.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM activities").fetchone()
    if not n_act:
        _out(f"Actividades: ninguna todavía. Corre:  {_launcher()} sync")
    else:
        _out(f"Actividades: {n_act}  ({first} a {last})")
        types = conn.execute(
            "SELECT COALESCE(type_key, '?') AS t, COUNT(*) AS n FROM activities GROUP BY t ORDER BY n DESC"
        ).fetchall()
        _out("  " + ", ".join(f"{r['t']} {r['n']}" for r in types))
        with_detail = conn.execute(
            "SELECT COUNT(*) FROM activity_details WHERE status = 'ok'"
        ).fetchone()[0]
        _out(f"  Con detalle segundo a segundo: {with_detail} de {n_act}")

    n_days, d_first, d_last = conn.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM daily").fetchone()
    if n_days:
        _out(f"Datos diarios: {n_days} días  ({d_first} a {d_last})")
        counts = conn.execute(
            "SELECT " + ", ".join(f"COUNT({c})" for c in DAILY_FIELDS) + " FROM daily"
        ).fetchone()
        _out("  " + " | ".join(f"{label} {counts[i]}" for i, label in enumerate(DAILY_FIELDS.values())))
    else:
        _out("Datos diarios: ninguno todavía.")

    params = db.athlete_params(conn)
    shown = [f"{label} {_fmt(params[k], suffix)}" for k, (label, suffix) in ATHLETE_LABELS.items() if params.get(k)]
    if shown:
        _out("Atleta: " + " | ".join(shown))

    last_sync = conn.execute(
        "SELECT started_at, status FROM sync_log ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if last_sync:
        _out(f"Última sincronización: {last_sync['started_at'].replace('T', ' ')} ({last_sync['status']})")


def cmd_status(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 0
    path = store.db_path(profile.id)
    _out(f"Perfil: {profile.name} (id: {profile.id})")
    _out(f"Sesión de Garmin: {'guardada' if store.has_session(profile.id) else 'no iniciada'}")
    if not path.exists():
        _out(f"Todavía no hay datos. Corre:  {_launcher()} sync{_flag(profile, store)}")
        return 0
    _out(f"Base de datos: {path}")
    conn = db.connect(path)
    try:
        _print_status(conn)
        status = hevy.status(conn, store.token_dir(profile.id))
        if status.connected or status.workouts:
            _out(_hevy_line(status))
    finally:
        conn.close()
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 0
    path = store.db_path(profile.id)
    if not path.exists():
        _out("No hay base de datos todavía; no hay nada que reconstruir.")
        return 0

    def _rebuild() -> int:
        conn = db.connect(path)
        try:
            counts = rebuild(conn, samples=True)
        finally:
            conn.close()
        _out(
            f"Reconstruido «{profile.name}» desde los datos crudos: "
            f"{counts['activities']} actividades, {counts.get('details', 0)} detalles, "
            f"{counts['daily']} días, {counts['athlete']} parámetros del atleta."
        )
        return 0

    return _with_db_lock(path, _rebuild)


# -------------------------------------------------------- dashboard y carreras


def cmd_dashboard(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 1
    path = store.db_path(profile.id)
    if not path.exists():
        _out(f"Todavía no hay datos de «{profile.name}». Corre:  {_launcher()} sync{_flag(profile, store)}")
        return 1
    conn = db.connect(path)
    try:
        result = analysis.analyze(conn)
    finally:
        conn.close()
    if result is None:
        _out(f"No hay actividades en la base. Corre:  {_launcher()} sync{_flag(profile, store)}")
        return 1
    out = Path(args.salida) if args.salida else store.profile_dir(profile.id) / "dashboard.html"
    dashboard.write_dashboard(result, out)
    _out(f"Dashboard de «{profile.name}»: {out.resolve()}")
    _out(dashboard.summary_line(result))
    if not args.no_abrir:
        webbrowser.open(out.resolve().as_uri())
    return 0


def cmd_race(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 1
    conn = db.connect(store.db_path(profile.id))
    try:
        if args.fecha is None:
            found = db.races(conn)
            if not found:
                _out(f'No hay carreras marcadas. Para marcar una:  {_launcher()} carrera AAAA-MM-DD "Nombre"')
            for day, name, source in found:
                _out(f"  {day}  {name}" + ("  (marcada en Garmin)" if source == "garmin" else ""))
            return 0
        day = args.fecha.isoformat()
        if args.borrar:
            if db.remove_race(conn, day):
                _out(f"Desmarcada la carrera del {day}.")
            else:
                _out(f"No había una carrera marcada a mano el {day}.")
            return 0
        name = args.nombre
        if not name:
            row = conn.execute(
                "SELECT name FROM activities WHERE date = ? ORDER BY distance_m DESC LIMIT 1", (day,)
            ).fetchone()
            name = row["name"] if row and row["name"] else "Carrera"
        db.add_race(conn, day, name)
        _out(f"Marcada: {day}  {name}. Aparece en los gráficos de «{profile.name}».")
        return 0
    finally:
        conn.close()


# ------------------------------------------------------------------- hevy
# Escrito por Matías Hernán


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count != 1 else ''}"


def _hevy_line(status: hevy.Status) -> str:
    if status.connected:
        how = "conectado con tu llave (se actualiza con cada sync)"
    elif status.source == "api":
        how = "sin llave (se guardó lo que ya se había traído)"
    else:
        how = "importado del archivo"
    span = f" ({status.first} a {status.last})" if status.first and status.last else ""
    problem = f"\n  Aviso: {status.problem}" if status.problem else ""
    return f"Hevy: {how}, {_plural(status.workouts, 'entrenamiento')}{span}.{problem}"


def _hevy_progress(done: int, total: int) -> None:
    if total and (done == total or done % 50 == 0):
        _out(f"  Hevy: {done} de {total} entrenamientos")


def _sync_hevy(conn: sqlite3.Connection, token_dir: Path) -> None:
    """Después de Garmin, lo nuevo de Hevy (solo si el perfil tiene llave)."""
    if not hevy.has_key(token_dir):
        return
    result, problem = hevy.sync_with_key(conn, token_dir, transport=hevy.urllib_transport, progress=_hevy_progress)
    if problem:
        _out(f"  Hevy: {problem}")
    elif result is not None:
        _out(f"  Hevy: {_plural(result.new, 'entrenamiento nuevo')}" if result.new else "  Hevy: al día")


def _hevy_status(conn: sqlite3.Connection, store: ProfileStore, profile: Profile) -> int:
    status = hevy.status(conn, store.token_dir(profile.id))
    if status.connected or status.workouts:
        _out(_hevy_line(status))
        return 0
    _out(f"«{profile.name}» todavía no tiene entrenamientos de Hevy. Dos formas de traerlos:")
    _out(f"  Con Hevy Pro (se actualiza solo):  {_launcher()} hevy conectar{_flag(profile, store)}")
    _out("     la llave se crea en hevy.com → Settings → Developer.")
    _out(f"  Sin Pro (cuando quieras):           {_launcher()} hevy importar ARCHIVO.csv{_flag(profile, store)}")
    _out("     el archivo sale de la app de Hevy: Perfil → Ajustes → Exportar e importar datos → Exportar entrenamientos.")
    return 0


def _hevy_connect(conn: sqlite3.Connection, store: ProfileStore, profile: Profile) -> int:
    key = getpass.getpass("Pega tu llave de Hevy (no se verá mientras escribes) y presiona Enter: ")
    _out("Probando la llave y trayendo tus entrenamientos…")
    try:
        result = hevy.connect(conn, store.token_dir(profile.id), key, transport=hevy.urllib_transport,
                              progress=_hevy_progress)
    except hevy.HevyError as exc:
        _out(str(exc))
        return 1
    _out(f"Hevy conectado en «{profile.name}»: {_plural(result.new, 'entrenamiento')}. "
         f"Desde ahora llegan solos con cada  {_launcher()} sync.")
    return 0


def _hevy_import(conn: sqlite3.Connection, args: argparse.Namespace) -> int:
    if not args.archivo:
        _out(f"Falta el archivo. Ejemplo:  {_launcher()} hevy importar \"C:\\Descargas\\workouts.csv\"")
        return 2
    path = Path(args.archivo).expanduser()
    try:
        data = path.read_bytes()
    except OSError:
        _out(f"No se pudo abrir «{path}». Revisa la ruta.")
        return 1
    try:
        result = hevy.import_export(conn, hevy.decode_export(data))
    except hevy.FileError as exc:
        _out(str(exc))
        return 1
    from .app import import_message  # el mismo mensaje que la app

    _out(import_message(result))
    return 0


def _hevy_send(conn: sqlite3.Connection, store: ProfileStore, profile: Profile, wanted: str | None) -> int:
    """Tu próxima sesión, como rutina en Hevy. Sin nombre, muestra las rutinas para elegir."""
    a = analysis.analyze(conn)
    routines = progresion.plans(a.gym, a.today.date, same=a.same_gear) if a else []
    if not routines:
        _out("Todavía no hay entrenamientos de Hevy para armar tu próxima sesión.")
        return 1
    key = progresion.routine_key(wanted) if wanted else ""
    if not any(p.key == key for p in routines):
        _out(f"No encontré la rutina «{wanted}». Las tuyas son:" if wanted else "¿Cuál? Escribe el nombre entre comillas:")
        for p in routines:
            _out(f"  {_launcher()} hevy mandar \"{p.title}\"{_flag(profile, store)}")
        return 1
    try:
        _out(rutinas.send_from(conn, store.token_dir(profile.id), key, transport=hevy.urllib_transport).message)
    except hevy.HevyError as exc:
        _out(str(exc))
        return 1
    return 0


def cmd_hevy(args: argparse.Namespace) -> int:
    store = _store()
    profile = _profile(store, args)
    if profile is None:
        return 1
    path = store.db_path(profile.id)
    token_dir = store.token_dir(profile.id)

    def act() -> int:
        conn = db.connect(path)
        try:
            if args.accion == "conectar":
                return _hevy_connect(conn, store, profile)
            if args.accion == "importar":
                return _hevy_import(conn, args)
            if args.accion == "actualizar":
                if not hevy.has_key(token_dir):
                    _out(f"«{profile.name}» no tiene llave de Hevy. Para conectarla:  {_launcher()} hevy conectar"
                         f"{_flag(profile, store)}")
                    return 1
                _sync_hevy(conn, token_dir)
                return 0
            if args.accion == "desconectar":
                had_key = hevy.has_key(token_dir)
                hevy.disconnect(conn, token_dir, forget=args.borrar)
                if args.borrar:
                    _out(f"Listo: {hevy.forgotten_message(had_key)}")
                elif had_key:
                    _out("Listo: se quitó la llave. Lo que ya se trajo de Hevy se mantiene.")
                else:
                    _out("Este perfil no tenía llave de Hevy. Para borrar lo importado:  "
                         f"{_launcher()} hevy desconectar --borrar{_flag(profile, store)}")
                return 0
            if args.accion == "mandar":
                return _hevy_send(conn, store, profile, args.archivo)
            return _hevy_status(conn, store, profile)
        finally:
            conn.close()

    if args.accion in (None, "estado"):
        return act()
    return _with_db_lock(path, act)


def cmd_app(args: argparse.Namespace) -> int:
    from .app import serve  # importa el servidor solo cuando se usa

    return serve(ProfileStore(), port=args.puerto, open_browser=not args.no_abrir, out=_out)


def cmd_cloud(args: argparse.Namespace) -> int:
    if args.accion == "ejecutar":  # lo corre GitHub Actions, no tú
        from .nube import main_from_env

        return main_from_env()
    from .nube_instalar import GhCli, Options, SetupError, install

    options = Options(private=args.privado, public=args.publico, zone=args.zona, wait=not args.no_esperar,
                      upload=not args.sin_perfiles, share=True if args.compartir_codigo else None)
    try:
        install(options, store=_store(), gh_cli=GhCli(), out=_out)
    except SetupError as exc:
        _out(f"\n{exc}")
        return 1
    return 0


# ----------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulsar",
        description="Pulsar: tus datos de Garmin en este computador, con tu Fitness, tu Fatiga, tu Frescura y tu recuperación.",
    )
    parser.add_argument("--version", action="version", version=f"pulsar {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="comando")
    profile_arg = argparse.ArgumentParser(add_help=False)
    profile_arg.add_argument("--perfil", metavar="PERFIL", help="perfil a usar (id o nombre; por defecto el último usado)")

    p = sub.add_parser("app", help="abrir la app (lo mismo que doble clic en pulsar.cmd)")
    p.add_argument("--puerto", type=int, default=8737, help="puerto local (8737)")
    p.add_argument("--no-abrir", action="store_true", help="no abrir la ventana")
    p.set_defaults(func=cmd_app)

    p = sub.add_parser("login", help="agregar una cuenta de Garmin (o renovar la de --perfil)")
    p.add_argument("--perfil", metavar="PERFIL", help="renovar la sesión de este perfil en vez de crear otro")
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("perfiles", help="ver los perfiles guardados")
    p.set_defaults(func=cmd_profiles)

    p = sub.add_parser("logout", parents=[profile_arg], help="borrar la sesión de Garmin de un perfil")
    p.set_defaults(func=cmd_logout)

    p = sub.add_parser("sync", parents=[profile_arg], help="descargar lo nuevo de Garmin a la base local")
    p.add_argument("--full", action="store_true", help="volver a descargar todo desde cero")
    p.add_argument("--since", type=_iso_date, metavar="AAAA-MM-DD", help="traer datos diarios desde esta fecha")
    p.add_argument("--no-details", action="store_true", help="no descargar el detalle segundo a segundo")
    p.add_argument("--no-daily", action="store_true", help="no descargar datos diarios (sueño, VFC, etc.)")
    p.add_argument("--delay", type=float, default=0.3, help="pausa entre consultas en segundos (0.3)")
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser("status", parents=[profile_arg], help="ver qué datos hay en la base local")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("rebuild", parents=[profile_arg], help="reinterpretar los datos guardados sin volver a descargar")
    p.set_defaults(func=cmd_rebuild)

    p = sub.add_parser("dashboard", parents=[profile_arg], help="exportar los gráficos a un archivo HTML y abrirlo")
    p.add_argument("--salida", metavar="ARCHIVO", help="dónde guardar el HTML (por defecto, en la carpeta del perfil)")
    p.add_argument("--no-abrir", action="store_true", help="no abrir el navegador")
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser("carrera", parents=[profile_arg], help="marcar, desmarcar o listar carreras (líneas de los gráficos)")
    p.add_argument("fecha", nargs="?", type=_iso_date, metavar="AAAA-MM-DD", help="día de la carrera")
    p.add_argument("nombre", nargs="?", help="nombre (por defecto, el de la actividad de ese día)")
    p.add_argument("--borrar", action="store_true", help="desmarcar la carrera de esa fecha")
    p.set_defaults(func=cmd_race)

    p = sub.add_parser("hevy", parents=[profile_arg], help="traer tus entrenamientos de gimnasio de Hevy")
    p.add_argument("accion", nargs="?",
                   choices=("estado", "conectar", "importar", "actualizar", "mandar", "desconectar"),
                   help="conectar (llave de Hevy Pro), importar ARCHIVO (sin Pro), actualizar, mandar RUTINA (deja tu "
                        "próxima sesión en Hevy), desconectar o estado")
    p.add_argument("archivo", nargs="?", metavar="ARCHIVO|RUTINA",
                   help="el .csv exportado desde la app de Hevy (para importar) o el nombre de la rutina (para mandar)")
    p.add_argument("--borrar", action="store_true", help="al desconectar, borrar también los entrenamientos de Hevy")
    p.set_defaults(func=cmd_hevy)

    p = sub.add_parser("nube", help="dejar Pulsar en tu GitHub para usarlo desde el iPhone (o actualizarlo)")
    p.add_argument("accion", nargs="?", choices=("instalar", "ejecutar"), default="instalar",
                   help=argparse.SUPPRESS)
    p.add_argument("--privado", default="pulsar-privado", metavar="NOMBRE",
                   help="repositorio privado para el código y tus datos (pulsar-privado)")
    p.add_argument("--publico", default="pulsar", metavar="NOMBRE",
                   help="repositorio público para la página del iPhone, sin datos (pulsar)")
    p.add_argument("--zona", metavar="ZONA", help="zona horaria del servidor, p. ej. America/Santiago "
                                                 "(por defecto, la de este PC)")
    p.add_argument("--no-esperar", action="store_true", help="no esperar a que termine la primera actualización")
    p.add_argument("--sin-perfiles", action="store_true", help="no subir los perfiles de este PC")
    p.add_argument("--compartir-codigo", action="store_true",
                   help="publicar el código (nunca tus datos) para que otras personas instalen Pulsar en su GitHub")
    p.set_defaults(func=cmd_cloud)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        try:
            reconfigure(errors="replace")
        except (OSError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return int(args.func(args) or 0)
