# Escrito por Matías Hernán
"""Perfiles: varias cuentas de Garmin en el mismo computador.

Cada perfil tiene su propia base de datos y su propia sesión de Garmin (los
tokens, nunca la contraseña), así que se pasa de una cuenta a otra sin volver a
iniciar sesión. El índice vive en ``<datos>/perfiles.json``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any

from . import config, garmin

INDEX_FILE = "perfiles.json"
DB_FILE = "datos.db"
COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#8e5cd9", "#d63c8f", "#2a9d8f", "#c2410c")
PLACEHOLDER_NAME = "Mi perfil"


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


@dataclass
class Profile:
    id: str
    name: str
    email: str = ""
    color: str = COLORS[0]
    created_at: str = ""
    last_sync: str | None = None
    last_status: str | None = None
    garmin_id: int | None = None
    auto_name: bool = False  # el nombre se completa con el de Garmin en cuanto se pueda

    @property
    def initials(self) -> str:
        words = [w for w in re.split(r"[\s._-]+", self.name) if w]
        if not words:
            return "?"
        letters = words[0][0] + (words[1][0] if len(words) > 1 else "")
        return letters.upper()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Profile:
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def masked_email(email: str) -> str:
    """``ana.perez@gmail.com`` -> ``an•••@gmail.com``: alcanza para reconocer la cuenta."""
    user, at, domain = email.partition("@")
    if not at:
        return ""
    return f"{user[:2]}•••@{domain}"


def slugify(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
    return slug[:32].strip("-") or "perfil"


class ProfileStore:
    """Índice de perfiles y rutas de cada uno. Seguro para usar desde varios hilos."""

    def __init__(self, data_dir: Path | None = None, sessions_dir: Path | None = None) -> None:
        self.data_dir = data_dir or config.data_dir()
        self.sessions_dir = sessions_dir or config.sessions_dir()
        self._lock = threading.RLock()

    # ------------------------------------------------------------ rutas

    @property
    def index_path(self) -> Path:
        return self.data_dir / INDEX_FILE

    def profile_dir(self, profile_id: str) -> Path:
        return self.data_dir / "perfiles" / profile_id

    def db_path(self, profile_id: str) -> Path:
        return self.profile_dir(profile_id) / DB_FILE

    def token_dir(self, profile_id: str) -> Path:
        return self.sessions_dir / profile_id

    def has_session(self, profile_id: str) -> bool:
        return garmin.has_tokens(self.token_dir(profile_id))

    def install_session(self, profile_id: str, source_dir: Path) -> None:
        """Deja como sesión del perfil los tokens recién obtenidos en ``source_dir``."""
        target = self.token_dir(profile_id)
        target.mkdir(parents=True, exist_ok=True)
        os.replace(source_dir / garmin.TOKEN_FILE, target / garmin.TOKEN_FILE)

    def has_data(self, profile_id: str) -> bool:
        path = self.db_path(profile_id)
        if not path.exists():
            return False
        conn = sqlite3.connect(path)
        try:
            return bool(conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0])
        except sqlite3.Error:
            return False
        finally:
            conn.close()

    # ----------------------------------------------------------- índice

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"activo": None, "perfiles": []}
        if not isinstance(data, dict) or not isinstance(data.get("perfiles"), list):
            raise ValueError(f"{self.index_path} no tiene el formato esperado")
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(5):  # en Windows, otro proceso (OneDrive, antivirus) puede tenerlo abierto un instante
            try:
                os.replace(tmp, self.index_path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.2)

    def list(self) -> list[Profile]:
        with self._lock:
            return [Profile.from_dict(p) for p in self._read()["perfiles"]]

    def get(self, profile_id: str) -> Profile | None:
        return next((p for p in self.list() if p.id == profile_id), None)

    def active(self) -> Profile | None:
        with self._lock:
            data = self._read()
            profiles = [Profile.from_dict(p) for p in data["perfiles"]]
        return next((p for p in profiles if p.id == data.get("activo")), profiles[0] if profiles else None)

    def set_active(self, profile_id: str) -> None:
        with self._lock:
            data = self._read()
            if any(p["id"] == profile_id for p in data["perfiles"]) and data.get("activo") != profile_id:
                data["activo"] = profile_id
                self._write(data)

    def find_by_email(self, email: str) -> Profile | None:
        email = email.strip().lower()
        return next((p for p in self.list() if email and p.email.lower() == email), None)

    def find_by_garmin_id(self, garmin_id: int | None) -> Profile | None:
        return next((p for p in self.list() if garmin_id and p.garmin_id == garmin_id), None)

    def create(self, name: str, email: str = "", *, garmin_id: int | None = None, auto_name: bool = False) -> Profile:
        with self._lock:
            data = self._read()
            taken = {p["id"] for p in data["perfiles"]}
            base = slugify(name)
            profile_id, n = base, 2
            while profile_id in taken or self.profile_dir(profile_id).exists():
                profile_id, n = f"{base}-{n}", n + 1
            used = {p.get("color") for p in data["perfiles"]}
            color = next((c for c in COLORS if c not in used), COLORS[len(data["perfiles"]) % len(COLORS)])
            profile = Profile(
                id=profile_id, name=name.strip() or PLACEHOLDER_NAME, email=email.strip(), color=color,
                created_at=now_iso(), garmin_id=garmin_id, auto_name=auto_name,
            )
            data["perfiles"].append(asdict(profile))
            data["activo"] = data.get("activo") or profile_id
            self._write(data)
            self.profile_dir(profile_id).mkdir(parents=True, exist_ok=True)
            return profile

    def add(self, profile: Profile) -> Profile:
        """Agrega un perfil que viene de otro lugar (por ejemplo, del PC a la nube) con su mismo id."""
        with self._lock:
            data = self._read()
            if any(p["id"] == profile.id for p in data["perfiles"]):
                raise ValueError(f"Ya existe un perfil con el id {profile.id}")
            data["perfiles"].append(asdict(profile))
            data["activo"] = data.get("activo") or profile.id
            self._write(data)
            self.profile_dir(profile.id).mkdir(parents=True, exist_ok=True)
            return profile

    def save(self, profile: Profile) -> None:
        with self._lock:
            data = self._read()
            for i, current in enumerate(data["perfiles"]):
                if current["id"] == profile.id:
                    data["perfiles"][i] = asdict(profile)
                    self._write(data)
                    return
            raise KeyError(profile.id)

    def update(self, profile_id: str, **changes: Any) -> Profile:
        with self._lock:
            profile = self.get(profile_id)
            if profile is None:
                raise KeyError(profile_id)
            for key, value in changes.items():
                setattr(profile, key, value)
            self.save(profile)
            return profile

    def rename(self, profile_id: str, name: str) -> Profile:
        name = " ".join(name.split())[:60]
        if not name:
            raise ValueError("El nombre no puede quedar vacío.")
        return self.update(profile_id, name=name, auto_name=False)

    def delete(self, profile_id: str) -> bool:
        """Borra el perfil: su base de datos y su sesión de Garmin en este computador."""
        with self._lock:
            data = self._read()
            remaining = [p for p in data["perfiles"] if p["id"] != profile_id]
            if len(remaining) == len(data["perfiles"]):
                return False
            for folder, root in ((self.profile_dir(profile_id), self.data_dir), (self.token_dir(profile_id), self.sessions_dir)):
                if folder.exists() and folder.resolve().is_relative_to(root.resolve()) and folder.resolve() != root.resolve():
                    shutil.rmtree(folder)
            data["perfiles"] = remaining
            if data.get("activo") == profile_id:
                data["activo"] = remaining[0]["id"] if remaining else None
            self._write(data)
            return True
