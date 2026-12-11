# Escrito por Matías Hernán
"""Cifrado de Pulsar en la nube.

Un par de llaves RSA de 3072 bits:
  * la privada vive en los secretos de GitHub Actions (y una copia en tu PC, fuera de OneDrive);
  * la pública va en la página del iPhone, que con ella cifra tu contraseña de Garmin y los
    códigos de verificación antes de mandarlos. Solo el servidor de GitHub Actions puede leerlos.

Cada mensaje usa una llave AES-256-GCM nueva, cifrada a su vez con RSA-OAEP (SHA-256). La página
hace exactamente lo mismo con WebCrypto. El almacén (bases de datos y sesiones de Garmin) se
guarda con el mismo esquema, en formato binario.
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_BITS = 3072
TEXT_PREFIX = "p1"
BLOB_MAGIC = b"PULSAR1\n"
NONCE_BYTES = 12


class DecryptError(ValueError):
    """El mensaje no se pudo descifrar: está dañado o se cifró con otra llave."""


def _oaep() -> padding.OAEP:
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def new_private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=KEY_BITS)


def private_pem(key: rsa.RSAPrivateKey) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode("ascii")


def load_private(pem: str | bytes) -> rsa.RSAPrivateKey:
    data = pem.encode("ascii") if isinstance(pem, str) else pem
    key = serialization.load_pem_private_key(data.strip() + b"\n", password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError("La llave de Pulsar debe ser RSA.")
    return key


def public_b64(key: rsa.RSAPrivateKey | rsa.RSAPublicKey) -> str:
    """Llave pública en el formato que entiende WebCrypto (SPKI en base64)."""
    public = key.public_key() if isinstance(key, rsa.RSAPrivateKey) else key
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(der).decode("ascii")


def load_public(b64: str) -> rsa.RSAPublicKey:
    key = serialization.load_der_public_key(base64.b64decode(b64))
    if not isinstance(key, rsa.RSAPublicKey):
        raise ValueError("La llave pública de Pulsar debe ser RSA.")
    return key


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public(key: rsa.RSAPrivateKey | rsa.RSAPublicKey) -> rsa.RSAPublicKey:
    return key.public_key() if isinstance(key, rsa.RSAPrivateKey) else key


# ------------------------------------------------------------- mensajes cortos


def seal_text(key: rsa.RSAPrivateKey | rsa.RSAPublicKey, plaintext: bytes) -> str:
    """Cifra un mensaje corto como texto: ``p1.<llave>.<nonce>.<datos>`` (base64url)."""
    aes_key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(aes_key).encrypt(nonce, plaintext, None)
    wrapped = _public(key).encrypt(aes_key, _oaep())
    return ".".join((TEXT_PREFIX, _b64u(wrapped), _b64u(nonce), _b64u(sealed)))


def open_text(key: rsa.RSAPrivateKey, sealed: str) -> bytes:
    parts = sealed.strip().split(".")
    if len(parts) != 4 or parts[0] != TEXT_PREFIX:
        raise DecryptError("Mensaje con formato desconocido.")
    try:
        aes_key = key.decrypt(_unb64u(parts[1]), _oaep())
        return AESGCM(aes_key).decrypt(_unb64u(parts[2]), _unb64u(parts[3]), None)
    except Exception as exc:  # llave equivocada, datos alterados o base64 inválido
        raise DecryptError("No se pudo descifrar el mensaje.") from exc


def seal_json(key: rsa.RSAPrivateKey | rsa.RSAPublicKey, value: Any) -> str:
    return seal_text(key, json.dumps(value, ensure_ascii=False).encode("utf-8"))


def open_json(key: rsa.RSAPrivateKey, sealed: str) -> Any:
    try:
        return json.loads(open_text(key, sealed).decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        if isinstance(exc, DecryptError):
            raise
        raise DecryptError("El mensaje descifrado no es JSON.") from exc


# ------------------------------------------------------------------ archivos


def seal_blob(key: rsa.RSAPrivateKey | rsa.RSAPublicKey, data: bytes) -> bytes:
    """Cifra un archivo: ``PULSAR1\\n`` + largo de la llave (2 bytes) + llave + nonce + datos."""
    aes_key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(NONCE_BYTES)
    wrapped = _public(key).encrypt(aes_key, _oaep())
    return BLOB_MAGIC + len(wrapped).to_bytes(2, "big") + wrapped + nonce + AESGCM(aes_key).encrypt(nonce, data, None)


def open_blob(key: rsa.RSAPrivateKey, blob: bytes) -> bytes:
    if not blob.startswith(BLOB_MAGIC):
        raise DecryptError("Este archivo no es un almacén de Pulsar.")
    start = len(BLOB_MAGIC)
    size = int.from_bytes(blob[start:start + 2], "big")
    wrapped = blob[start + 2:start + 2 + size]
    nonce = blob[start + 2 + size:start + 2 + size + NONCE_BYTES]
    body = blob[start + 2 + size + NONCE_BYTES:]
    try:
        aes_key = key.decrypt(wrapped, _oaep())
        return AESGCM(aes_key).decrypt(nonce, body, None)
    except Exception as exc:
        raise DecryptError("No se pudo descifrar el almacén (¿cambió la llave?).") from exc
