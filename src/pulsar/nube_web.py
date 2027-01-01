# Escrito por Matías Hernán
"""La página de Pulsar para el iPhone: archivos estáticos para GitHub Pages.

No lleva ningún dato de nadie. Cada persona la conecta con SU repositorio privado de GitHub (la
página misma lo deja listo la primera vez: llave de cifrado, secreto y flujo de trabajo), y lee y
escribe solo ahí, con una llave de GitHub que queda guardada en su dispositivo.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from collections.abc import Mapping
from html import escape
from pathlib import Path

from plotly.offline import get_plotlyjs

from . import __version__, dashboard, gym, papel_vista

WEB = Path(__file__).with_name("web")
NUBE = WEB / "nube"
API = "https://api.github.com"
PRIVATE_REPO = "pulsar-privado"  # el nombre que propone la página para el repositorio de cada persona
CODE_BRANCH = "codigo"  # rama del repositorio público con el código que corre en el GitHub de cada persona
# las acciones van por su versión exacta (commit): una etiqueta como «v6» la puede cambiar su dueño
CHECKOUT = """      - name: Traer Pulsar
        uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803  # v6.1.0
        with:
          persist-credentials: false
"""
APP_CHECKOUT = """      - name: Traer Pulsar (código público de {code})
        uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803  # v6.1.0
        with:
          repository: {code}
          ref: {ref}
          persist-credentials: false
"""

MANIFEST = {
    "name": "Pulsar",
    "short_name": "Pulsar",
    "description": "Tu forma, latido a latido",
    "lang": "es",
    "start_url": "./",
    "scope": "./",
    "display": "standalone",
    "background_color": "#f9f9f9",
    "theme_color": "#1b64be",
    "icons": [
        {"src": "icono-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}

INDEX = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover">
<meta name="author" content="Matías Hernán">
<meta name="pulsar-build" content="{build}">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="referrer" content="no-referrer">
<meta name="robots" content="noindex">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Pulsar">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="theme-color" content="#f9f9f9" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0b0b0b" media="(prefers-color-scheme: dark)">
<title>Pulsar</title>
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="icono.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="icono-180.png">
<script src="{tema}"></script>
<link rel="stylesheet" href="{dashboard_css}">
<link rel="stylesheet" href="{app_css}">
<link rel="stylesheet" href="{nube_css}">
<style>.tarda{{position:fixed;left:24px;right:24px;bottom:18vh;text-align:center;font:16px/1.5 -apple-system,system-ui,sans-serif;visibility:hidden;animation:tarda 0s 9s forwards}}@keyframes tarda{{to{{visibility:visible}}}}</style>
</head>
<body>
<div class="viz-root app" id="app"><div class="boot"><div class="spinner" aria-hidden="true"></div><p class="tarda">Pulsar está tardando en abrir.<br><a href="index.html">Volver a intentar</a></p></div></div>
<noscript>Pulsar necesita JavaScript.</noscript>
<link rel="prefetch" href="{motor_js}" data-motor="js">
<link rel="prefetch" href="{motor_zip}" data-motor="zip">
<script src="{plotly}" defer></script>
<script src="{graficos}" defer></script>
<script src="{sello}" defer></script>
<script src="{nube}" defer></script>
</body>
</html>
"""

README = """# Pulsar · la app

Esta es la página de Pulsar para el iPhone. **No contiene datos personales**: los perfiles, los
gráficos y las sesiones de Garmin de cada persona están en SU repositorio privado de GitHub, y la
página los lee con una llave de GitHub que queda guardada solo en cada dispositivo.

Ábrela en tu iPhone: {site}

¿Quieres usarla con tu propio GitHub? Ábrela, elige «Es mi primera vez» y sigue los pasos: la página
crea tu llave de cifrado en tu navegador, la guarda en los secretos de tu repositorio y deja corriendo
el servidor de Pulsar en tu cuenta (GitHub Actions). Nadie más ve tus datos.

Escrito por Matías Hernán
"""

USER_README = """# Pulsar (privado)

Este repositorio es tuyo y es privado: aquí viven tus datos de Pulsar.

* Rama `datos`: lo que muestra la app (tus perfiles y gráficos ya calculados).
* Release `almacen`: tus bases de datos y la sesión de Garmin, cifradas con tu llave.
* Secreto `PULSAR_CLAVE`: tu llave privada. La creó la página en tu navegador y solo la lee GitHub Actions.
* `.github/workflows/pulsar.yml`: el servidor de Pulsar. Varias veces al día trae lo nuevo de Garmin con el
  código público de `{code}` (rama `{ref}`).

Para dejar de usar Pulsar basta con borrar este repositorio.

Escrito por Matías Hernán
"""


ENGINE_VERSION = "314.0.8"  # de Pyodide (https://pyodide.org, licencia MPL 2.0)


def phone_code() -> bytes:
    """El código de Pulsar que corre en el teléfono, comprimido. Siempre igual si no cambió nada: así no se baja de nuevo."""
    buffer = io.BytesIO()
    here = Path(__file__).parent
    files = [*sorted(here.glob("*.py")), *(WEB / name for name in ("pulsar.css", "graficos.js", "carrera.js", "futuro.js", "entreno.js", "rodilla.js", "molestia.js", "fuerza.js", "historia.js", "papel.js"))]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files:
            z.writestr(zipfile.ZipInfo(f"pulsar/{path.relative_to(here).as_posix()}"), path.read_bytes(), zipfile.ZIP_DEFLATED)
    return buffer.getvalue()


def site_url(owner: str, repo: str) -> str:
    return f"https://{owner.lower()}.github.io/{repo}/"


def csp(api: str) -> str:
    # «wasm-unsafe-eval» solo deja correr el motor del gimnasio (motor.js): el código de otros sitios sigue prohibido
    return (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: "
        f"{gym.IMAGE_CSP}; "
        f"connect-src 'self' {api}; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'"
    )


def site_files(*, owner: str, repo: str, public_key: str, site_repo: str = "pulsar", api: str = API,
               code: str | None = None, engine: Mapping[str, bytes] | None = None) -> dict[str, bytes]:
    """Todos los archivos de la página, listos para subir a la rama main del repositorio público.

    ``owner``/``repo``/``public_key`` son los de quien la publica: sus dispositivos ya conectados los
    siguen usando. ``code`` es el repositorio público con el código para instalar Pulsar en el GitHub
    de otras personas (rama ``codigo``); sin él, la página no ofrece instalarlo.
    """
    assets = {
        "tema.js": f"// Escrito por Matías Hernán\n{dashboard.THEME_BOOT}\n".encode("utf-8"),
        "dashboard.css": dashboard.STYLESHEET.encode("utf-8"),
        "app.css": (WEB / "app.css").read_bytes(),
        "nube.css": (NUBE / "nube.css").read_bytes(),
        "graficos.js": dashboard.CHARTS_JS.encode("utf-8"),
        "sello.js": (NUBE / "sello.js").read_bytes(),
        "nube.js": (NUBE / "nube.js").read_bytes(),
        "plotly.min.js": get_plotlyjs().encode("utf-8"),
        "motor.js": (NUBE / "motor.js").read_bytes(),
        "motor.zip": phone_code(),
    }

    def versioned(name: str) -> str:  # cada cambio cambia el nombre, así el iPhone no usa una copia vieja
        return f"{name}?v={hashlib.sha256(assets[name]).hexdigest()[:10]}"

    # La versión de la página entera. El iPhone deja la app abierta por días: al volver a ella, la página
    # compara la suya con la de config.json y, si se publicó otra, se recarga sola (nube.js).
    build = hashlib.sha256("\n".join([INDEX, *(versioned(name) for name in sorted(assets))]).encode("utf-8"))
    build = build.hexdigest()[:10]
    index = INDEX.format(
        build=build, csp=escape(csp(api.rstrip("/")), quote=True), tema=versioned("tema.js"),
        dashboard_css=versioned("dashboard.css"), app_css=versioned("app.css"), nube_css=versioned("nube.css"),
        plotly=versioned("plotly.min.js"), graficos=versioned("graficos.js"), sello=versioned("sello.js"),
        nube=versioned("nube.js"), motor_js=versioned("motor.js"), motor_zip=versioned("motor.zip"),
    )
    config: dict[str, object] = {"owner": owner, "repo": repo, "clave": public_key, "api": api.rstrip("/"),
                                 "version": __version__, "privado": PRIVATE_REPO, "build": build}
    if engine:  # el intérprete que corre el gimnasio en el teléfono (motor.js)
        config["motor"] = f"motor/{ENGINE_VERSION}/"
    files = dict(assets)
    files.update({f"motor/{ENGINE_VERSION}/{name}": data for name, data in (engine or {}).items()})
    if code:
        config["codigo"] = {"repo": code, "rama": CODE_BRANCH}
        files["flujo.yml"] = app_workflow(code)
        files["leeme-privado.md"] = USER_README.format(code=code, ref=CODE_BRANCH).encode("utf-8")
    files.update({
        "index.html": index.encode("utf-8"),
        "config.json": json.dumps(config, indent=1).encode("utf-8"),
        "sw.js": (NUBE / "sw.js").read_bytes(),
        "manifest.webmanifest": json.dumps(MANIFEST, ensure_ascii=False, indent=1).encode("utf-8"),
        "icono.svg": (WEB / "icono.svg").read_bytes(),
        "icono-180.png": (NUBE / "icono-180.png").read_bytes(),
        "icono-192.png": (NUBE / "icono-192.png").read_bytes(),
        "icono-512.png": (NUBE / "icono-512.png").read_bytes(),
        ".nojekyll": b"",
        **{f"figuras/{p.name}": p.read_bytes() for p in sorted((WEB / "figuras").iterdir())},
        **papel_vista.files(),
        "README.md": README.format(owner=owner, repo=repo, site=site_url(owner, site_repo)).encode("utf-8"),
    })
    return files


def workflow() -> bytes:
    return (NUBE / "pulsar.yml").read_bytes()


def app_workflow(code: str, ref: str = CODE_BRANCH) -> bytes:
    """El mismo flujo, para el GitHub de otra persona: trae el código público en vez de tenerlo copiado."""
    text = workflow().decode("utf-8")
    if CHECKOUT not in text:
        raise RuntimeError("pulsar.yml cambió: revisa el paso «Traer Pulsar».")
    text = text.replace(CHECKOUT, APP_CHECKOUT.format(code=code, ref=ref))
    text = text.replace("(Actualizar, Agregar cuenta, Carreras...). Lo instala y actualiza el comando «pulsar nube».",
                        "(Actualizar, Agregar cuenta, Carreras...). Lo instaló la página de Pulsar en tu repositorio.")
    return text.encode("utf-8")
