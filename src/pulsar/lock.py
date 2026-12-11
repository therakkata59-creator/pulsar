# Escrito por Matías Hernán
"""Candado para que dos sincronizaciones no escriban la misma base a la vez."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class AlreadyRunning(RuntimeError):
    """Otro proceso de Pulsar ya está escribiendo esta base de datos."""


def lock_path(db_file: Path) -> Path:
    return db_file.with_name(db_file.name + ".lock")


def _acquire(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _release(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def exclusive(path: Path) -> Iterator[None]:
    """Toma el candado o lanza ``AlreadyRunning``.

    Es un bloqueo del sistema operativo, no un archivo-bandera: si el proceso se
    cae o se cierra la ventana, el candado se libera solo.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if not _acquire(fd):
            raise AlreadyRunning(str(path))
        try:
            yield
        finally:
            _release(fd)
    finally:
        os.close(fd)
