# Escrito por Matías Hernán
"""Conexión con Garmin Connect mediante la librería no oficial ``garminconnect``.

La contraseña nunca se guarda: se usa una sola vez para obtener tokens, que
quedan en una carpeta local (una por perfil, en ``~/.pulsar/sesiones``) y la
librería renueva sola.
"""

from __future__ import annotations

import getpass
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectNotFoundError,
    GarminConnectTooManyRequestsError,
)

TOKEN_FILE = "garmin_tokens.json"

# Errores que cortan la sincronización completa: sesión inválida, o Garmin
# sigue limitando las consultas después de esperar. Lo ya guardado se conserva.
STOP_ERRORS: tuple[type[BaseException], ...] = (
    GarminConnectAuthenticationError,
    GarminConnectTooManyRequestsError,
)


class NotLoggedIn(RuntimeError):
    """No hay sesión válida: hay que iniciarla de nuevo (en la app o con ``pulsar login``)."""


def login_error_message(exc: BaseException, *, mfa: bool = False) -> str:
    """Explica en palabras simples por qué no se pudo iniciar sesión (sin repetir datos de la cuenta)."""
    if isinstance(exc, GarminConnectTooManyRequestsError):
        return "Garmin bloqueó por un rato los intentos de inicio de sesión. Espera unos minutos y vuelve a intentar."
    if isinstance(exc, GarminConnectAuthenticationError):
        return ("Garmin no aceptó el código. Revisa que sea el último que te llegó."
                if mfa else "Garmin no aceptó el email o la contraseña.")
    if isinstance(exc, GarminConnectConnectionError):
        return "No se pudo conectar con Garmin. Revisa tu conexión a internet y vuelve a intentar."
    return f"No se pudo iniciar sesión ({type(exc).__name__})."


def has_tokens(token_dir: Path) -> bool:
    return (token_dir / TOKEN_FILE).is_file()


def clear_tokens(token_dir: Path) -> bool:
    """Borra los tokens guardados. Devuelve True si había algo que borrar."""
    token_file = token_dir / TOKEN_FILE
    if token_file.is_file():
        token_file.unlink()
        return True
    return False


def interactive_login(
    token_dir: Path,
    *,
    input_fn: Callable[[str], str] = input,
    getpass_fn: Callable[[str], str] = getpass.getpass,
    garmin_cls: type = Garmin,
) -> Any:
    """Pide email, contraseña (y código MFA si Garmin lo exige) y guarda los tokens."""
    email = input_fn("Email de tu cuenta Garmin: ").strip()
    password = getpass_fn("Contraseña de Garmin (no se ve al escribir): ")
    if not email or not password:
        raise GarminConnectAuthenticationError("Faltan el email o la contraseña.")

    clear_tokens(token_dir)  # login explícito: empezar de cero
    token_dir.mkdir(parents=True, exist_ok=True)
    garmin = garmin_cls(
        email=email,
        password=password,
        prompt_mfa=lambda: input_fn("Código de verificación que te envió Garmin: ").strip(),
    )
    garmin.login(str(token_dir))
    if not has_tokens(token_dir):  # la librería ya los guarda; esto es por si acaso
        garmin.client.dump(str(token_dir))
    return garmin


def open_session(token_dir: Path, *, garmin_cls: type = Garmin) -> Any:
    """Retoma la sesión con los tokens guardados."""
    if not has_tokens(token_dir):
        raise NotLoggedIn("No hay sesión de Garmin guardada.")
    garmin = garmin_cls()
    try:
        garmin.login(str(token_dir))
    except GarminConnectAuthenticationError as exc:
        raise NotLoggedIn("La sesión guardada de Garmin ya no es válida.") from exc
    return garmin


class GarminApi:
    """Envoltorio de llamadas: pausa entre pedidos y espera si Garmin pide bajar el ritmo."""

    def __init__(
        self,
        garmin: Any,
        *,
        delay: float = 0.3,
        rate_limit_waits: tuple[int, ...] = (60, 120, 300),
        sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] = print,
    ) -> None:
        self._garmin = garmin
        self._delay = delay
        self._waits = rate_limit_waits
        self._sleep = sleep
        self._log = log
        self.calls = 0

    def call(self, method: str, *args: Any, missing: Any = None, **kwargs: Any) -> Any:
        """Llama ``garmin.<method>``. Devuelve ``missing`` si Garmin responde 404 (sin datos)."""
        fn = getattr(self._garmin, method)
        attempt = 0
        while True:
            try:
                self.calls += 1
                result = fn(*args, **kwargs)
            except GarminConnectNotFoundError:
                result = missing
            except GarminConnectTooManyRequestsError:
                if attempt >= len(self._waits):
                    raise
                wait = self._waits[attempt]
                attempt += 1
                self._log(f"  Garmin pidió bajar el ritmo; espero {wait} s y reintento...")
                self._sleep(wait)
                continue
            if self._delay:
                self._sleep(self._delay)
            return result
