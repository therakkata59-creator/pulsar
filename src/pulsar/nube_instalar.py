# Escrito por Matías Hernán
"""``pulsar nube``: deja Pulsar funcionando en tu GitHub (o lo actualiza si ya estaba).

Crea dos repositorios en tu cuenta:
  * uno privado (``pulsar-privado``) con el código, el flujo de trabajo que corre varias veces al día y tus
    datos cifrados;
  * uno público (``pulsar``) con la página para el iPhone, que no tiene ningún dato tuyo.

Con ``--compartir-codigo`` deja además el código (nunca datos) en la rama ``codigo`` del repositorio
público: así otras personas pueden abrir la página e instalar Pulsar en SU propio GitHub.

Los perfiles de este PC que tienen sesión de Garmin se suben cifrados y su sesión se muda a la nube:
se borra de aquí para que el PC y la nube no usen el mismo permiso a la vez. Si vuelves a usar
Pulsar en el PC, te pedirá iniciar sesión otra vez.

Necesita la herramienta de GitHub (``gh``) con tu sesión iniciada. El token de ``gh`` nunca se
imprime ni se guarda en otro lado.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from . import __version__, cifrado, config, garmin, hevy, nube, nube_web
from .github import GitHub, GitHubError
from .profiles import ProfileStore

PRIVATE_REPO = "pulsar-privado"
PUBLIC_REPO = "pulsar"
WORKFLOW_PATH = ".github/workflows/pulsar.yml"
KEY_FILE = "llave_privada.pem"
STATE_FILE = "nube.json"
CODE_FILES = ("pyproject.toml", "uv.lock", "README.md", ".gitignore", "pulsar.cmd")
CODE_DIRS = ("src",)  # el servidor no necesita los tests
SKIP_DIRS = {"__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".db", ".lock", ".tmp")
DISPATCH_WAIT_S = 90
RUN_WAIT_S = 25 * 60
POLL_S = 10.0
SITE_WAIT_S = 5 * 60  # lo que GitHub puede tardar en entregar la página nueva (guarda la vieja hasta 10 min)
SITE_ROUNDS = 3  # cuántas veces se le pide publicar de nuevo si entrega archivos incompletos
SITE_CLEAN = 2  # revisiones seguidas sin problemas para darla por buena (no todos sus servidores van a la vez)
SITE_HIDDEN = (".nojekyll", "README.md")  # lo que no usa la app

# Zonas horarias de Windows -> nombres que entiende el servidor (Linux).
WINDOWS_ZONES = {
    "Pacific SA Standard Time": "America/Santiago",
    "Magallanes Standard Time": "America/Punta_Arenas",
    "Easter Island Standard Time": "Pacific/Easter",
    "Argentina Standard Time": "America/Argentina/Buenos_Aires",
    "SA Pacific Standard Time": "America/Bogota",
    "SA Western Standard Time": "America/La_Paz",
    "SA Eastern Standard Time": "America/Cayenne",
    "E. South America Standard Time": "America/Sao_Paulo",
    "Montevideo Standard Time": "America/Montevideo",
    "Paraguay Standard Time": "America/Asuncion",
    "Venezuela Standard Time": "America/Caracas",
    "Central Standard Time (Mexico)": "America/Mexico_City",
    "Central America Standard Time": "America/Guatemala",
    "Eastern Standard Time (Mexico)": "America/Cancun",
    "Pacific Standard Time (Mexico)": "America/Tijuana",
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "Romance Standard Time": "Europe/Madrid",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "UTC": "UTC",
}


class SetupError(RuntimeError):
    """Algo que tienes que resolver tú; el mensaje dice cómo."""


def nube_dir() -> Path:
    return config.sessions_dir().parent / "nube"


# ------------------------------------------------------------ herramienta gh


def find_gh() -> str | None:
    found = shutil.which("gh")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidate = Path(base) / "GitHub CLI" / "gh.exe"
            if candidate.is_file():
                return str(candidate)
    return None


class GhCli:
    """La herramienta oficial de GitHub: da el token de tu sesión y guarda el secreto cifrado."""

    def __init__(self, exe: str | None = None, runner: Callable[..., Any] = subprocess.run) -> None:
        self.exe = exe if exe is not None else find_gh()
        self._run = runner

    def token(self) -> str:
        if not self.exe:
            raise SetupError(
                "Falta la herramienta de GitHub. Instálala con este comando y vuelve a intentar en una ventana nueva:\n"
                "  winget install --id GitHub.cli"
            )
        result = self._run([self.exe, "auth", "token"], capture_output=True, text=True)
        token = (result.stdout or "").strip()
        if result.returncode != 0 or not token:
            raise SetupError("Todavía no iniciaste sesión en GitHub. Corre esto y sigue los pasos:\n  gh auth login")
        return token

    def set_secret(self, repo: str, name: str, value: str) -> None:
        # El valor va por la entrada estándar: nunca aparece en la línea de comandos.
        result = self._run([self.exe, "secret", "set", name, "--repo", repo], input=value, capture_output=True, text=True)
        if result.returncode != 0:
            raise SetupError(f"No se pudo guardar el secreto {name} en {repo}: {(result.stderr or '').strip()[:300]}")


# ------------------------------------------------------------------ helpers


def local_zone() -> str:
    wanted = os.environ.get("PULSAR_ZONA", "")
    if "/" in wanted or wanted == "UTC":
        return wanted
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation") as key:
                name = str(winreg.QueryValueEx(key, "TimeZoneKeyName")[0]).strip("\x00 ")
            return WINDOWS_ZONES.get(name, "UTC")
        except OSError:
            return "UTC"
    try:
        return os.readlink("/etc/localtime").split("zoneinfo/", 1)[1]
    except (OSError, IndexError):
        return "UTC"


def code_files(root: Path) -> dict[str, bytes]:
    """El código que necesita el servidor. Nunca tus datos: ni ``data/`` ni bases ni sesiones."""
    files: dict[str, bytes] = {}
    for name in CODE_FILES:
        path = root / name
        if path.is_file():
            files[name] = path.read_bytes()
    for folder in CODE_DIRS:
        for path in sorted((root / folder).rglob("*")):
            relative = path.relative_to(root)
            if path.is_file() and not (SKIP_DIRS & set(relative.parts)) and not path.name.endswith(SKIP_SUFFIXES):
                files[relative.as_posix()] = path.read_bytes()
    files[WORKFLOW_PATH] = nube_web.workflow()
    return files


def public_code_files(root: Path) -> dict[str, bytes]:
    """El código que corre en el GitHub de otras personas: sin flujo de trabajo (así el repositorio
    público nunca corre nada por su cuenta) y, como siempre, sin ningún dato."""
    files = code_files(root)
    files.pop(WORKFLOW_PATH, None)
    files.pop("pulsar.cmd", None)
    return files


# (url, codificación) -> el contenido, o None si no se pudo traer. Los tests lo reemplazan.
Fetch = Callable[[str, str], "bytes | None"]


def fetch_site(url: str, encoding: str) -> bytes | None:
    try:
        with urlopen(Request(url, headers={"Accept-Encoding": encoding}), timeout=40) as answer:  # noqa: S310
            data = answer.read()
            packed = answer.headers.get("Content-Encoding") == "gzip"
        return gzip.decompress(data) if packed and data else data
    except (URLError, OSError, EOFError):
        return None


ENGINE_FILES = {  # los de Pyodide que usa el teléfono, con su huella: se revisan al bajarlos
    "pyodide.mjs": "1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
}


def engine_files(folder: Path, fetch: Fetch = fetch_site) -> dict[str, bytes]:
    """Los archivos del intérprete, de esta carpeta o bajados una sola vez. Vacío si no se pudo: la página sale sin él."""
    folder.mkdir(parents=True, exist_ok=True)
    found = {}
    for name, sha in ENGINE_FILES.items():
        path = folder / name
        data = path.read_bytes() if path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != sha:
            data = fetch(f"https://cdn.jsdelivr.net/pyodide/v{nube_web.ENGINE_VERSION}/full/{name}", "gzip") or b""
            if hashlib.sha256(data).hexdigest() != sha:
                return {}
            path.write_bytes(data)
        found[name] = data
    return found


def broken_files(site: str, files: Mapping[str, bytes], fetch: Fetch) -> list[str]:
    """Los archivos que la página no está entregando completos, comprimidos o sin comprimir (los que pide el iPhone y
    los demás navegadores salen de copias distintas, y pueden fallar por separado). Los dibujos de los ejercicios, el
    paper y el motor del gimnasio no se revisan: son muchos o pesados y, si uno falla, la app igual abre."""
    return [name for name in sorted(files, key=lambda n: len(files[n])) if name not in SITE_HIDDEN and not name.startswith(("figuras/", "motor/", "papel/"))
            and any(fetch(site.rstrip("/") + "/" + name, encoding) != files[name] for encoding in ("gzip", "identity"))]


def check_site(public: GitHub, site: str, files: Mapping[str, bytes], *, fetch: Fetch, out: Callable[[str], None],
               sleep: Callable[[float], None], clock: Callable[[], float]) -> bool:
    """Comprueba que la página publicada llegue completa. GitHub a veces entrega archivos vacíos después de publicar
    (la app se abre en blanco): si pasa, le pide publicarla de nuevo."""
    broken: list[str] = []
    for round_ in range(SITE_ROUNDS):
        deadline, clean = clock() + SITE_WAIT_S, 0
        while True:
            broken = broken_files(site, files, fetch)
            clean = 0 if broken else clean + 1
            if clean >= SITE_CLEAN:
                out("    la página llega completa")
                return True
            if clock() >= deadline:
                break
            sleep(POLL_S)
        if round_ < SITE_ROUNDS - 1:
            out(f"    GitHub está entregando archivos incompletos ({', '.join(broken[:3])}): le pido publicarla de nuevo…")
            public.rebuild_pages()
    out("    Ojo: GitHub sigue entregando archivos incompletos de la página y la app podría abrirse en blanco. Vuelve a "
        "correr «pulsar nube» en un rato.")
    return False


def check_key(private: GitHub, key: Any, key_path: Path) -> None:
    """Si en GitHub ya hay datos cifrados, la llave de este PC tiene que abrirlos: con otra, se perderían para siempre."""
    release = nube.store_release(private, create=False)
    stored = [a for a in private.assets(release["id"]) if a["name"] in (nube.STORE_ASSET, nube.STORE_ASSET_NEW)
              and a.get("state", "uploaded") == "uploaded"] if release else []
    if not stored:
        return
    if key is not None:
        newest = max(stored, key=lambda a: (a.get("created_at") or "", a["id"]))
        try:
            cifrado.open_blob(key, private.download_asset(newest["id"]))
            return
        except cifrado.DecryptError:
            pass
    raise SetupError(
        f"En {private.repo} ya hay datos de Pulsar cifrados con una llave que {'no es la de' if key else 'no está en'} este PC. "
        "No se cambió nada: con otra llave esos datos se perderían.\n"
        f"Copia el archivo {KEY_FILE} del PC donde instalaste Pulsar a {key_path} y vuelve a correr «pulsar nube».\n"
        "Si ya no tienes esa llave y quieres empezar de cero, borra la publicación «Almacén de Pulsar» en "
        f"https://github.com/{private.repo}/releases y vuelve a correrlo.")


def request_id() -> str:
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyz"
    stamp, value = "", int(time.time() * 1000)
    while value:
        value, digit = divmod(value, 36)
        stamp = alphabet[digit] + stamp
    return f"{stamp}-{''.join(secrets.choice(alphabet) for _ in range(10))}"


def import_bundle(store: ProfileStore, profile_ids: list[str], workdir: Path) -> bytes:
    """Empaqueta perfiles de este PC (índice, base y sesión) para el almacén de la nube."""
    staging = ProfileStore(workdir / "data", workdir / "sesiones")
    for profile in store.list():
        if profile.id not in profile_ids:
            continue
        staging.add(profile)
        source = store.db_path(profile.id)
        if source.is_file():
            target = staging.db_path(profile.id)
            target.parent.mkdir(parents=True, exist_ok=True)
            src, dst = sqlite3.connect(source), sqlite3.connect(target)
            try:
                src.backup(dst)  # copia consistente aunque la app esté abierta
            finally:
                dst.close()
                src.close()
        for name in (garmin.TOKEN_FILE, hevy.KEY_FILE):  # la sesión de Garmin y la llave de Hevy (todo va cifrado)
            source_file = store.token_dir(profile.id) / name
            if source_file.is_file():
                staging.token_dir(profile.id).mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_file, staging.token_dir(profile.id) / name)
    return nube.pack(workdir)


@dataclass
class Options:
    private: str = PRIVATE_REPO
    public: str = PUBLIC_REPO
    zone: str | None = None
    wait: bool = True
    upload: bool = True
    share: bool | None = None  # compartir el código para que otros lo instalen (None: lo mismo que la vez anterior)


# ------------------------------------------------------------------- instalar


def install(
    options: Options,
    *,
    store: ProfileStore,
    gh_cli: GhCli,
    github: Callable[[str], GitHub] = GitHub,
    out: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.time,
    fetch: Fetch = fetch_site,
    root: Path = config.PROJECT_ROOT,
    state_dir: Path | None = None,
    with_engine: bool = False,
) -> dict[str, Any]:
    state_dir = state_dir or nube_dir()
    out("Pulsar en la nube · Escrito por Matías Hernán\n")
    try:
        before = json.loads((state_dir / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = {}
    share = bool(before.get("codigo")) if options.share is None else options.share

    # 1. Sesión de GitHub
    out("1/6 Revisando tu sesión de GitHub…")
    api = github(gh_cli.token())
    try:
        user, scopes = api.user()
    except GitHubError as exc:
        raise SetupError(f"GitHub no aceptó tu sesión ({exc.status}). Corre «gh auth login» de nuevo.") from exc
    login, user_id = str(user["login"]), user.get("id")
    if scopes and "workflow" not in scopes:
        raise SetupError("A tu sesión de GitHub le falta un permiso. Corre esto y vuelve a intentar:\n"
                         "  gh auth refresh -s workflow")
    author = {"name": nube.AUTHOR_NAME,
              "email": f"{user_id}+{login}@users.noreply.github.com" if user_id else f"{login}@users.noreply.github.com"}
    out(f"    listo: usuario {login}")

    # 2. Repositorio privado con el código
    private = api.for_repo(f"{login}/{options.private}")
    info = private.repo_info()
    if info is None:
        api.create_repo(options.private, private=True,
                        description="Pulsar: tus datos de Garmin y el servidor que los actualiza (privado).")
        _wait_for(lambda: private.branch_head("main"), sleep, "el repositorio privado")
        out(f"2/6 Repositorio privado {login}/{options.private}: creado")
    elif not info.get("private"):
        raise SetupError(f"El repositorio {login}/{options.private} existe y es PÚBLICO. Pulsar no va a guardar tus "
                         "datos ahí: hazlo privado en GitHub (Settings → General → Danger Zone) o usa otro nombre "
                         "con «--privado».")
    else:
        out(f"2/6 Repositorio privado {login}/{options.private}: ya existía")
    key_path = state_dir / KEY_FILE
    key = cifrado.load_private(key_path.read_text(encoding="ascii")) if key_path.is_file() else None
    if info is not None:
        check_key(private, key, key_path)  # antes de cambiar nada
    private.commit_files("main", code_files(root), message=f"Pulsar {__version__}", author=author)
    out("    código y flujo de trabajo al día")

    # 3. Llave de cifrado (la privada: secretos de GitHub y una copia en este PC, fuera de OneDrive)
    state_dir.mkdir(parents=True, exist_ok=True)
    if key is not None:
        key_note = "la de siempre"
    else:
        key = cifrado.new_private_key()
        key_path.write_text(cifrado.private_pem(key), encoding="ascii")
        key_note = "nueva"
    gh_cli.set_secret(f"{login}/{options.private}", "PULSAR_CLAVE", cifrado.private_pem(key))
    zone = options.zone or local_zone()
    private.set_variable("PULSAR_ZONA", zone)
    out(f"3/6 Llave de cifrado ({key_note}) guardada en los secretos de GitHub · zona horaria {zone}")

    # 4. Perfiles de este PC (con su sesión de Garmin) al almacén cifrado
    release = nube.store_release(private, create=True)
    uploaded: list[str] = []
    if options.upload:
        with_session = [p.id for p in store.list() if store.has_session(p.id)]
        if with_session:
            with tempfile.TemporaryDirectory(prefix="pulsar-importar-") as tmp:
                bundle = import_bundle(store, with_session, Path(tmp))
            blob = cifrado.seal_blob(key, bundle)
            name = f"{nube.IMPORT_PREFIX}{time.strftime('%Y%m%d-%H%M%S')}.bin"
            private.upload_asset(release, name, blob)
            for profile_id in with_session:  # la sesión se muda: el PC y la nube no deben compartirla
                garmin.clear_tokens(store.token_dir(profile_id))
            uploaded = with_session
            names = ", ".join(p.name for p in store.list() if p.id in uploaded)
            out(f"4/6 Subí {len(uploaded)} perfil{'es' if len(uploaded) != 1 else ''} cifrado{'s' if len(uploaded) != 1 else ''}: {names}")
        else:
            out("4/6 No hay perfiles con sesión de Garmin en este PC para subir (los agregas desde el iPhone)")
    else:
        out("4/6 Sin subir perfiles (opción --sin-perfiles)")

    # 5. Página pública para el iPhone (sin datos)
    public = api.for_repo(f"{login}/{options.public}")
    public_info = public.repo_info()
    if public_info is None:
        api.create_repo(options.public, private=False,
                        description="Pulsar: la app para el iPhone. No contiene datos personales.")
        _wait_for(lambda: public.branch_head("main"), sleep, "el repositorio de la página")
    elif public_info.get("private"):
        raise SetupError(f"El repositorio {login}/{options.public} es privado: con la cuenta gratuita, GitHub solo "
                         "publica páginas de repositorios públicos. Usa otro nombre con «--publico».")
    code = f"{login}/{options.public}" if share else None
    if code:  # el código va en su propia rama: la página (main) no cambia de forma
        public.commit_files(nube_web.CODE_BRANCH, public_code_files(root), message=f"Pulsar {__version__}: código",
                            author=author)
    engine = engine_files(state_dir / "motor" / nube_web.ENGINE_VERSION) if with_engine else {}
    if with_engine and not engine:
        out("    Ojo: no se pudo bajar el motor del gimnasio; los cambios se harán en el servidor, como antes")
    page = nube_web.site_files(owner=login, repo=options.private, public_key=cifrado.public_b64(key),
                               site_repo=options.public, code=code, engine=engine)
    changed = not public.has_exactly("main", page)
    if changed:  # publicar dos veces seguidas lo mismo solo le da a GitHub otra ocasión de equivocarse
        public.commit_files("main", page, message=f"Pulsar {__version__}: página", author=author)
    pages = public.enable_pages("main")
    site = str(pages.get("html_url") or nube_web.site_url(login, options.public))
    out(f"5/6 Página {'publicada' if changed else 'al día (no cambió)'}: {site}")
    if code:
        out(f"    código compartido en la rama «{nube_web.CODE_BRANCH}»: otras personas pueden instalar Pulsar en su GitHub")

    # 6. Primera actualización en el servidor
    rid = request_id()
    _dispatch(private, {"accion": "importar" if uploaded else "actualizar", "solicitud": rid}, sleep, clock)
    state = {"owner": login, "privado": options.private, "publico": options.public, "sitio": site, "zona": zone,
             "codigo": bool(code)}
    (state_dir / STATE_FILE).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    result = {"site": site, "owner": login, "uploaded": uploaded, "finished": None, "complete": None}
    if options.wait:
        out("6/6 El servidor está preparando tus datos (la primera vez tarda unos minutos)…")
        result["finished"] = _follow(private, rid, out, sleep, clock)
        out("    Revisando que la página llegue completa a tu teléfono…")
        result["complete"] = check_site(public, site, page, fetch=fetch, out=out, sleep=sleep, clock=clock)
    else:
        out("6/6 El servidor quedó preparando tus datos; en unos minutos aparecen en la app.")
    _instructions(out, site, login, options, uploaded, shared=bool(code))
    return result


def _wait_for(check: Callable[[], Any], sleep: Callable[[float], None], what: str) -> None:
    for _ in range(30):
        if check():
            return
        sleep(2)
    raise SetupError(f"GitHub tardó demasiado en crear {what}. Vuelve a correr «pulsar nube».")


def _dispatch(repo: GitHub, inputs: dict[str, str], sleep: Callable[[float], None], clock: Callable[[], float]) -> None:
    deadline = clock() + DISPATCH_WAIT_S
    while True:
        try:
            repo.dispatch(nube.WORKFLOW, ref="main", inputs=inputs)
            return
        except GitHubError as exc:  # recién subido, GitHub tarda unos segundos en ver el flujo de trabajo
            if exc.status not in (404, 422) or clock() >= deadline:
                raise SetupError(f"No se pudo iniciar el servidor de Pulsar ({exc.status}). Revisa en GitHub que "
                                 "Actions esté activado en el repositorio privado y vuelve a correr «pulsar nube».") from exc
            sleep(5)


def _follow(repo: GitHub, rid: str, out: Callable[[str], None], sleep: Callable[[float], None],
            clock: Callable[[], float]) -> str | None:
    """Sigue la primera ejecución hasta que termine. Devuelve el resultado ("listo", "error"...) o None."""
    started = clock()
    run_id = None
    last = ""
    while clock() - started < RUN_WAIT_S:
        sleep(POLL_S)
        if run_id is None:
            run_id = next((r["id"] for r in repo.runs(nube.WORKFLOW) if rid in str(r.get("display_title", ""))), None)
        note_raw = repo.read_file(f"{nube.MAILBOX_DIR}/{rid}.json", nube.MAILBOX_BRANCH)
        note = json.loads(note_raw) if note_raw else {}
        stage = str(note.get("etapa") or "")
        minutes = int((clock() - started) // 60)
        if note.get("estado") == "trabajando" and stage and stage != last:
            last = stage
            out(f"    {minutes} min · {stage}")
        if note.get("estado") in ("listo", "error", "login"):
            out(f"    {note['estado']}" + (f": {note.get('mensaje')}" if note.get("mensaje") else ""))
            return str(note["estado"])
        if run_id is not None:
            run = repo.run(run_id)
            if run.get("status") == "completed":
                conclusion = str(run.get("conclusion"))
                out(f"    terminó ({'bien' if conclusion == 'success' else conclusion})")
                return "listo" if conclusion == "success" else "error"
    out("    sigue trabajando en GitHub; puedes cerrar esta ventana, la app se actualiza sola.")
    return None


def _instructions(out: Callable[[str], None], site: str, login: str, options: Options, uploaded: list[str],
                  *, shared: bool = False) -> None:
    out("")
    out("Listo. Pulsar quedó en tu GitHub y se actualiza solo varias veces al día.")
    out("")
    out("En tu iPhone:")
    out(f"  1. Abre en Safari: {site}")
    out("     (si dice «404», espera un minuto: GitHub está publicando la página)")
    out("  2. Toca Compartir y luego «Agregar a inicio». Abre Pulsar desde ese ícono.")
    out(f"  3. Elige «Ya tengo Pulsar», toca «Crear la llave», marca el repositorio {options.private}, crea la llave y pégala.")
    if shared:
        out("")
        out("Para que otra persona lo use con SU GitHub: que abra la misma página, elija «Es mi primera vez» y")
        out("siga los pasos. Sus datos quedan en su cuenta: tú no ves los suyos, y esa persona tampoco ve los tuyos.")
    if uploaded:
        out("")
        out("Las sesiones de Garmin de esos perfiles se mudaron a la nube. Si vuelves a usar Pulsar en este PC,")
        out("te pedirá iniciar sesión otra vez (y esa sesión del PC será aparte).")
    out("")
    out("Para actualizar la nube cuando cambie Pulsar, vuelve a correr: .\\pulsar.cmd nube")
