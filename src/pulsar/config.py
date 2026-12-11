# Escrito por Matías Hernán
"""Rutas de Pulsar.

Se pueden cambiar con variables de entorno:
  PULSAR_DATA      carpeta de datos (por defecto: <proyecto>/data): el índice de
                   perfiles y una base SQLite por perfil
  PULSAR_SESSIONS  carpeta con la sesión de Garmin de cada perfil (solo tokens,
                   nunca la contraseña). Por defecto ~/.pulsar/sesiones, fuera de OneDrive.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    env = os.environ.get("PULSAR_DATA")
    return Path(env).expanduser() if env else PROJECT_ROOT / "data"


def sessions_dir() -> Path:
    env = os.environ.get("PULSAR_SESSIONS")
    return Path(env).expanduser() if env else Path.home() / ".pulsar" / "sesiones"

