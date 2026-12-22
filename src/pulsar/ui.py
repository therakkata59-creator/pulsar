# Escrito por Matías Hernán
"""HTML de la app: estructura (barra lateral con perfiles), pantallas y diálogos.

Todo texto que viene de Garmin o del usuario pasa por ``esc``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, datetime
from html import escape
from typing import Any

from . import dashboard, hevy
from .formats import fmt_short
from .profiles import Profile, masked_email

LOGO = (
    '<svg class="logo" viewBox="0 0 32 32" aria-hidden="true">'
    '<rect width="32" height="32" rx="9" fill="currentColor"/>'
    '<path d="M5 17h5l2.5-6 4 12 3-9 1.8 3H27" fill="none" stroke="#fff" stroke-width="2.6" '
    'stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
REFRESH_ICON = (
    '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M16 10a6 6 0 1 1-1.8-4.3M16 3.5v3.7h-3.7" '
    'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
PRIVACY = (
    "Tu contraseña no se guarda: se usa una sola vez para que Garmin le dé a Pulsar un permiso de acceso, "
    "que queda guardado solo en este computador."
)


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def ago(iso: str | None, now: datetime | None = None) -> str:
    """'hace 3 h', 'ayer'... para mostrar cuándo se actualizó un perfil."""
    if not iso:
        return "sin actualizar"
    try:
        then = datetime.fromisoformat(iso)
    except ValueError:
        return "sin actualizar"
    now = now or datetime.now()
    seconds = (now - then).total_seconds()
    if seconds < 90:
        return "recién"
    if seconds < 3600:
        return f"hace {round(seconds / 60)} min"
    if seconds < 86400 and now.date() == then.date():
        return f"hace {round(seconds / 3600)} h"
    days = (now.date() - then.date()).days
    if days <= 1:
        return "ayer"
    if days < 30:
        return f"hace {days} días"
    return then.strftime("%d-%m-%Y")


def page(*, title: str, body: str, token: str, data: dict[str, Any] | None = None, scripts: str = "") -> str:
    payload = dashboard.script_safe(json.dumps(data or {}, ensure_ascii=False))
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<meta name="author" content="Matías Hernán">
<meta name="pulsar-token" content="{esc(token)}">
<title>{esc(title)}</title>
<link rel="icon" href="/static/icono.svg" type="image/svg+xml">
<script>{dashboard.THEME_BOOT}</script>
<style>{dashboard.CSS}</style>
<link rel="stylesheet" href="/static/app.css">
</head>
<body>
<div class="viz-root app">
{body}
</div>
<script type="application/json" id="pulsar-data">{payload}</script>
<script src="/static/app.js"></script>
{scripts}
</body>
</html>
"""


def login_form(*, in_dialog: bool) -> str:
    cancel = '<button type="button" data-close>Cancelar</button>' if in_dialog else ""
    return f"""
<form class="login-form" data-login novalidate>
  <input type="hidden" name="profile_id" value="">
  <div class="step step-credentials">
    <label>Email de Garmin Connect
      <input type="email" name="email" autocomplete="username" spellcheck="false" required></label>
    <label>Contraseña de Garmin
      <input type="password" name="password" autocomplete="current-password" required></label>
  </div>
  <div class="step step-mfa" hidden>
    <p>Garmin te envió un código de verificación (por correo o SMS). Escríbelo aquí:</p>
    <label>Código de verificación
      <input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="12"></label>
  </div>
  <p class="form-error" role="alert" hidden></p>
  <div class="form-actions">{cancel}
    <button type="submit" class="primary"><span class="label">Conectar con Garmin</span></button>
  </div>
  <p class="fine"><span aria-hidden="true">🔒</span> {PRIVACY}</p>
</form>"""


def welcome_page(token: str) -> str:
    body = f"""
<div class="welcome">
  <div class="welcome-card">
    <div class="brand big">{LOGO}<span>Pulsar</span></div>
    <h1>Tu forma, latido a latido</h1>
    <p class="lead">Conecta tu cuenta de Garmin y Pulsar calcula tu Fitness, tu Fatiga, tu Frescura y tu nivel
    como corredor, con gráficos para ver cómo vas y cómo llegas a cada carrera.</p>
    {login_form(in_dialog=False)}
    <p class="fine">Después puedes agregar más cuentas y pasar de una a otra sin volver a iniciar sesión.</p>
  </div>
  <p class="signature">Escrito por Matías Hernán</p>
</div>"""
    return page(title="Pulsar · Conecta tu cuenta", body=body, token=token, data={"page": "welcome"})


def sidebar(profiles: Sequence[Profile], active_id: str | None, now: datetime | None = None) -> str:
    items = []
    for p in profiles:
        current = p.id == active_id
        items.append(
            f'<a class="profile{" active" if current else ""}" href="/p/{esc(p.id)}"'
            f'{" aria-current=page" if current else ""}>'
            f'<span class="avatar" style="--c:{esc(p.color)}">{esc(p.initials)}</span>'
            f'<span class="who"><b>{esc(p.name)}</b><small>{esc(ago(p.last_sync, now))}</small></span></a>'
        )
    return f"""
<aside class="sidebar">
  <a class="brand" href="/">{LOGO}<span>Pulsar</span></a>
  <p class="side-label">Perfiles</p>
  <nav class="profiles" aria-label="Perfiles">{''.join(items)}</nav>
  <button type="button" class="add" data-action="add-account"><span aria-hidden="true">＋</span> Agregar cuenta</button>
  <div class="side-foot">Tus datos se guardan solo en este computador.<br>Escrito por Matías Hernán</div>
</aside>"""


def _first_sync_card() -> str:
    return """
<section class="card state-card" id="first-sync">
  <div class="spinner" aria-hidden="true"></div>
  <h2>Descargando tu historial de Garmin</h2>
  <p class="muted">La primera vez trae todas tus actividades con su detalle segundo a segundo. Puede tardar
  varios minutos; deja esta ventana abierta.</p>
  <div class="progress big"><div class="bar"></div></div>
  <p class="progress-text"><span data-label>Conectando con Garmin</span> <span data-detail></span>
  · <span data-percent>0%</span></p>
</section>"""


def _no_session_card() -> str:
    return """
<section class="card state-card">
  <h2>Este perfil no tiene sesión de Garmin</h2>
  <p class="muted">Inicia sesión otra vez con la cuenta de este perfil para descargar sus datos.</p>
  <button type="button" class="primary" data-action="relogin">Iniciar sesión</button>
</section>"""


def _no_activities_card() -> str:
    return """
<section class="card state-card">
  <h2>Todavía no hay actividades</h2>
  <p class="muted">Garmin no tiene actividades registradas en esta cuenta. Cuando grabes una con tu reloj,
  toca «Actualizar».</p>
</section>"""


def _race_rows(races: Sequence[tuple[str, str, str]]) -> str:
    if not races:
        return '<li class="empty">No hay carreras marcadas todavía.</li>'
    rows = []
    for day, name, source in races:
        when = dashboard.fmt_date(date.fromisoformat(day))
        action = (
            '<small class="muted">marcada en Garmin</small>' if source == "garmin"
            else f'<button type="button" class="link" data-race-delete="{esc(day)}">Quitar</button>'
        )
        rows.append(f'<li><span class="date">{esc(when)}</span><span class="name">{esc(name)}</span>{action}</li>')
    return "".join(rows)


HEVY_KEY_STEPS = ("Entra a hevy.com → Settings → Developer, crea tu llave (API key) y pégala aquí. Pulsar lee "
                  "tus entrenamientos y solo escribe en Hevy cuando tocas «Mandar a Hevy».")
HEVY_FILE_STEPS = ("En la app de Hevy: Perfil → Ajustes → Exportar e importar datos → Exportar entrenamientos. Elige "
                   "aquí ese archivo (.csv). Para sumar lo nuevo, vuelve a importarlo: reemplaza al anterior.")


def hevy_state(status: hevy.Status | None, *, today: date | None = None) -> str:
    """Qué hay de Hevy en el perfil, en una línea."""
    if status is None or (not status.connected and not status.workouts):
        return "<div class='hevy-state'><p>Todavía no hay entrenamientos de Hevy en este perfil.</p></div>"
    today = today or date.today()
    count = f"{status.workouts} entrenamiento{'s' if status.workouts != 1 else ''}"
    if status.first and status.last:
        count += (f", del {fmt_short(date.fromisoformat(status.first), today)} al "
                  f"{fmt_short(date.fromisoformat(status.last), today)}")
    if status.connected:
        head = "<b>Conectado con tu llave</b>: se actualiza solo cada vez que actualizas."
    elif status.source == "api":
        head = "<b>Sin llave</b>: se guardó lo que ya se había traído, pero ya no se actualiza."
    else:
        head = "<b>Importado del archivo</b>" + (f" {esc(ago(status.imported))}." if status.imported else ".")
    problem = f"<p class='hevy-problem'>{esc(status.problem)}</p>" if status.problem else ""
    return f"<div class='hevy-state'><p>{head} {esc(count)}.</p>{problem}</div>"


def hevy_dialog(status: hevy.Status | None) -> str:
    connected = bool(status and status.connected)
    manage = ""
    if connected or (status and status.workouts):
        keep = '<button type="button" data-hevy-off="keep">Quitar la llave</button>' if connected else ""
        manage = f"""
  <section class="hevy-way">
    <h3>Desconectar</h3>
    <p class="muted small">{"Sin la llave, Pulsar deja de traer lo nuevo y mantiene lo que ya trajo. " if connected else ""}
    Borrar todo quita de Pulsar los entrenamientos de Hevy de este perfil; en Hevy no se borra nada.</p>
    <div class="row-actions">{keep}<button type="button" class="danger-soft" data-hevy-off="forget">Borrar todo lo de Hevy…</button></div>
  </section>"""
    return f"""
<dialog id="dlg-hevy" class="dlg wide" aria-labelledby="dlg-hevy-title">
  <h2 id="dlg-hevy-title">Hevy: tu gimnasio en Pulsar</h2>
  <p class="muted">Si anotas tus series en Hevy, Pulsar cuenta tu esfuerzo real en el gimnasio (series, peso y RPE) y no
  solo tu pulso, que en las pesas sube poco. Si no usas Hevy, no necesitas hacer nada.</p>
  {hevy_state(status)}
  <section class="hevy-way">
    <h3>{"Cambiar la llave" if connected else "Con Hevy Pro: se actualiza solo"}</h3>
    <p class="muted small">{HEVY_KEY_STEPS}</p>
    <form data-hevy-key class="race-add" novalidate>
      <label class="grow">Llave de Hevy <input type="password" name="key" autocomplete="off" spellcheck="false"
        placeholder="Pega tu llave"></label>
      <button type="submit" class="primary"><span class="label">Conectar</span></button>
    </form>
  </section>
  <section class="hevy-way">
    <h3>Sin Hevy Pro: importa tu archivo</h3>
    <p class="muted small">{HEVY_FILE_STEPS}</p>
    <form data-hevy-file class="race-add" novalidate>
      <label class="grow">Archivo de Hevy <input type="file" name="file" accept=".csv,text/csv,text/plain"></label>
      <button type="submit" class="primary"><span class="label">Importar</span></button>
    </form>
  </section>{manage}
  <p class="form-error" role="alert" hidden></p>
  <div class="form-actions"><button type="button" data-close>Listo</button></div>
</dialog>"""


def dialogs(profile: Profile | None, races: Sequence[tuple[str, str, str]],
            hevy_status: hevy.Status | None = None) -> str:
    login = f"""
<dialog id="dlg-login" class="dlg" aria-labelledby="dlg-login-title">
  <h2 id="dlg-login-title" data-title>Agregar cuenta de Garmin</h2>
  <p class="muted" data-subtitle>Cada cuenta queda como un perfil. Después pasas de uno a otro sin volver a
  iniciar sesión.</p>
  {login_form(in_dialog=True)}
</dialog>"""
    if profile is None:
        return login
    return login + f"""
<dialog id="dlg-rename" class="dlg" aria-labelledby="dlg-rename-title">
  <form data-rename novalidate>
    <h2 id="dlg-rename-title">Cambiar nombre</h2>
    <label>Nombre del perfil <input name="name" maxlength="60" required value="{esc(profile.name)}"></label>
    <p class="form-error" role="alert" hidden></p>
    <div class="form-actions"><button type="button" data-close>Cancelar</button>
      <button type="submit" class="primary">Guardar</button></div>
  </form>
</dialog>
<dialog id="dlg-delete" class="dlg" aria-labelledby="dlg-delete-title">
  <form data-delete>
    <h2 id="dlg-delete-title">¿Eliminar el perfil «{esc(profile.name)}»?</h2>
    <p>Se borran de este computador sus datos descargados y su sesión de Garmin. En Garmin Connect no se borra
    nada. No se puede deshacer.</p>
    <p class="form-error" role="alert" hidden></p>
    <div class="form-actions"><button type="button" data-close>Cancelar</button>
      <button type="submit" class="danger">Eliminar perfil</button></div>
  </form>
</dialog>
<dialog id="dlg-races" class="dlg wide" aria-labelledby="dlg-races-title">
  <h2 id="dlg-races-title" tabindex="-1" autofocus>Carreras</h2>
  <div class="race-plan"><div><b>Prepararme para una carrera</b><p class="muted">Dices qué día es y Pulsar te arma el plan hasta ese día.</p></div>
    <button type="button" class="primary" data-race-open>Armar mi plan</button></div>
  <h3 class="race-sub">Tus carreras</h3>
  <ul class="race-list">{_race_rows(races)}</ul>
  <details class="race-past"><summary>Anotar una carrera que ya corriste</summary>
  <p class="muted small">Solo la marca con una línea en tus gráficos.</p>
  <form data-race-add class="race-add" novalidate>
    <label>¿Qué día la corriste? <span class="date-pick is-empty"><input type="date" name="date" max="{date.today().isoformat()}" required></span></label>
    <label class="grow">Nombre <input name="name" maxlength="80" placeholder="Si lo dejas vacío, se usa el de la actividad"></label>
    <button type="submit">Anotar</button>
  </form></details>
  <p class="form-error" role="alert" hidden></p>
  <div class="form-actions"><button type="button" data-close>Listo</button></div>
</dialog>""" + hevy_dialog(hevy_status)


def profile_page(
    *,
    token: str,
    profiles: Sequence[Profile],
    profile: Profile,
    parts: dashboard.Parts | None,
    has_session: bool,
    running: bool,
    races: Sequence[tuple[str, str, str]],
    data: dict[str, Any],
    hevy_status: hevy.Status | None = None,
) -> str:
    if parts is not None:
        content, summary = parts.body, parts.summary
    elif running or (has_session and not profile.last_sync):
        content, summary = _first_sync_card(), "Preparando tus datos"
    elif not has_session:
        content, summary = _no_session_card(), "Sin sesión de Garmin"
    else:
        content, summary = _no_activities_card(), "Sin actividades"
    account = masked_email(profile.email)
    # sin Hevy, el botón no ocupa la barra: queda en el menú ⋯, por si algún día quiere conectarlo
    uses_hevy = bool(hevy_status and (hevy_status.connected or hevy_status.workouts))
    hevy_button = ('<button type="button" data-action="hevy" title="Tu gimnasio anotado en Hevy">Hevy</button>'
                   if uses_hevy else "")
    hevy_item = "" if uses_hevy else '<button type="button" role="menuitem" data-action="hevy">Conectar Hevy…</button>'
    status = ago(profile.last_sync)
    status_text = "Actualizado " + status if profile.last_sync else "Sin actualizar"
    body = f"""
<div class="shell">
{sidebar(profiles, profile.id)}
<main class="content">
  <header class="topbar">
    <div class="title">
      <h1>{esc(profile.name)}</h1>
      <p class="muted">{esc(summary)}{f" · {esc(account)}" if account else ""}</p>
    </div>
    <div class="actions">
      <span class="sync-status" id="sync-status">{esc(status_text)}</span>
      <button type="button" class="primary" data-action="sync">{REFRESH_ICON}<span>Actualizar</span></button>
      <button type="button" data-action="races">Carreras</button>
      {hevy_button}
      <div class="menu">
        <button type="button" class="icon" data-action="menu" aria-haspopup="menu" aria-expanded="false"
          aria-label="Más opciones">⋯</button>
        <div class="menu-items" role="menu" hidden>
          <button type="button" role="menuitem" data-action="rename">Cambiar nombre</button>
          <button type="button" role="menuitem" data-action="relogin">Volver a iniciar sesión</button>
          {hevy_item}
          <button type="button" role="menuitem" class="danger-text" data-action="delete">Eliminar perfil…</button>
        </div>
      </div>
    </div>
  </header>
  <div class="banner" id="banner" role="status" hidden>
    <div class="banner-row"><span class="banner-text"><b data-label>Actualizando con Garmin</b>
      <span data-detail></span></span><span class="banner-side"></span></div>
    <div class="progress"><div class="bar"></div></div>
  </div>
  {content}
  <footer>Pulsar · tus datos de Garmin, en este computador · Escrito por Matías Hernán</footer>
</main>
</div>
{dialogs(profile, races, hevy_status)}
<div class="toast" id="toast" role="status" hidden></div>"""
    scripts = (
        f'<script src="/static/plotly.js"></script>\n<script>{parts.script}</script>' if parts is not None else ""
    )
    return page(title=f"{profile.name} · Pulsar", body=body, token=token, data=data, scripts=scripts)
