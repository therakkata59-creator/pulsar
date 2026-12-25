# Escrito por Matías Hernán
"""Avisos en el teléfono (Web Push), sin librerías ni servicios de por medio.

Son pocos a propósito: cómo te fue en tu entrenamiento, el resumen de la semana (domingo en la tarde), un ajuste de tu plan, «algo
cambió en tu cuerpo» y «Garmin te pide iniciar sesión». Cada uno llega una sola vez y nunca de noche. El de tu ciclo se pide aparte, en
su ventana, llega solo al teléfono que lo pidió y no dice de qué se trata.

Cómo viajan: al activarlos, el teléfono entrega una dirección de su servicio de avisos (la de Apple, en el iPhone)
y una llave. El servidor cifra cada aviso con esa llave (RFC 8291), así que el servicio que lo reparte no puede
leerlo, y lo firma con la suya (VAPID, RFC 8292) para que nadie más pueda mandarte avisos. Esa firma sale de la
misma llave privada de Pulsar: no hay otro secreto que guardar.

Las direcciones de los teléfonos viven en el almacén cifrado (``avisos.json``). El texto de un aviso se ve con el
teléfono bloqueado: por eso no lleva números de salud, solo invita a abrir Pulsar.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF, HKDFExpand

from . import ajustes, carrera, ciclo, entreno, semana, senales
from .analysis import Analysis

log = logging.getLogger("pulsar.avisos")

FILE = "avisos.json"
KINDS = ("entreno", "semana", "plan", "cuerpo", "sesion")
OLD_KINDS = {1: frozenset({"semana", "cuerpo", "sesion"}), 2: frozenset({"entreno", "semana", "cuerpo", "sesion"})}  # los que había en cada versión
PREFS = 3  # versión de lo que eligió cada teléfono
TRAINING_HOURS = 36  # después de esto, contar cómo te fue ya no es novedad
DAY_FROM, DAY_TO = 8, 22  # los avisos llegan entre las 8:00 y las 22:00; lo de la noche espera a la mañana
SUNDAY_HOUR = 18  # el domingo, el resumen espera a que el día esté casi completo
WEEK_LATE_DAYS = 2  # si el domingo faltaban datos, el resumen puede llegar el lunes o el martes
MAX_DEVICES = 10
TTL_S = 24 * 3600  # si el teléfono está apagado más de un día, el aviso ya no sirve
JWT_S = 12 * 3600  # Apple rechaza las firmas que duran más de un día
CONTACT = "https://github.com"  # VAPID pide un contacto del servidor; este no dice de quién es
RECORD = 4096

Transport = Callable[[str, Mapping[str, str], bytes], int]


class BadDevice(ValueError):
    """La dirección que mandó la página no sirve para avisos. El mensaje se puede mostrar."""


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ------------------------------------------------------------ llaves y firma


def signing_key(private: rsa.RSAPrivateKey) -> ec.EllipticCurvePrivateKey:
    """La llave con que se firman los avisos: siempre la misma para la misma llave de Pulsar."""
    der = private.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    seed = HKDF(hashes.SHA256(), 48, salt=b"pulsar", info=b"avisos-vapid-1").derive(der)
    order = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551  # de la curva P-256
    return ec.derive_private_key(int.from_bytes(seed, "big") % (order - 1) + 1, ec.SECP256R1())


def point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key(private: rsa.RSAPrivateKey) -> str:
    """Lo que la página le entrega al teléfono al activar los avisos."""
    return b64u(point(signing_key(private).public_key()))


def authorization(key: ec.EllipticCurvePrivateKey, endpoint: str, now: float) -> str:
    """La cabecera VAPID: quién manda el aviso, firmado, y solo para ese servicio."""
    parts = urlsplit(endpoint)
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(now) + JWT_S, "sub": CONTACT}
    body = f"{head}.{b64u(json.dumps(claims, separators=(',', ':')).encode())}"
    r, s = decode_dss_signature(key.sign(body.encode("ascii"), ec.ECDSA(hashes.SHA256())))
    token = f"{body}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={token}, k={b64u(point(key.public_key()))}"


def check_authorization(header: str, audience: str) -> dict[str, Any]:
    """Revisa una cabecera VAPID como lo haría el servicio de avisos (la usan las pruebas). Devuelve sus datos."""
    found = re.fullmatch(r"vapid t=([\w-]+)\.([\w-]+)\.([\w-]+), k=([\w-]+)", header)
    if not found:
        raise ValueError("cabecera con otro formato")
    head, body, signature, key = found.groups()
    raw = unb64u(signature)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(key))
    try:
        public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                      f"{head}.{body}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as exc:
        raise ValueError("firma que no calza") from exc
    claims = json.loads(unb64u(body))
    if claims["aud"] != audience:
        raise ValueError("firma para otro servicio")
    return {**claims, "k": key}


# ------------------------------------------------------------------- cifrado


def _hmac(key: bytes, data: bytes) -> bytes:
    mac = hmac.HMAC(key, hashes.SHA256())
    mac.update(data)
    return mac.finalize()


def _content_keys(shared: bytes, auth: bytes, theirs: bytes, ours: bytes, salt: bytes) -> tuple[bytes, bytes]:
    ikm = HKDFExpand(hashes.SHA256(), 32, b"WebPush: info\x00" + theirs + ours).derive(_hmac(auth, shared))
    prk = _hmac(salt, ikm)
    return (HKDFExpand(hashes.SHA256(), 16, b"Content-Encoding: aes128gcm\x00").derive(prk),
            HKDFExpand(hashes.SHA256(), 12, b"Content-Encoding: nonce\x00").derive(prk))


def encrypt(message: bytes, p256dh: str, auth: str, *, ours: ec.EllipticCurvePrivateKey | None = None,
            salt: bytes | None = None) -> bytes:
    """Cifra un aviso para un teléfono (RFC 8291, aes128gcm). ``ours`` y ``salt`` se fijan solo en las pruebas."""
    theirs = unb64u(p256dh)
    ours = ours or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    mine = point(ours.public_key())
    shared = ours.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    key, nonce = _content_keys(shared, unb64u(auth), theirs, mine, salt)
    head = salt + RECORD.to_bytes(4, "big") + bytes([len(mine)]) + mine
    return head + AESGCM(key).encrypt(nonce, message + b"\x02", None)


def decrypt(body: bytes, private: ec.EllipticCurvePrivateKey, auth: str) -> bytes:
    """Lo que hace el teléfono al recibirlo (lo usan las pruebas)."""
    salt, size = body[:16], body[20]
    sender, data = body[21:21 + size], body[21 + size:]
    shared = private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))
    key, nonce = _content_keys(shared, unb64u(auth), point(private.public_key()), sender, salt)
    return AESGCM(key).decrypt(nonce, data, None).rstrip(b"\x00")[:-1]


# ------------------------------------------------------------------ teléfonos


def device_id(endpoint: str) -> str:
    """Nombre corto de un teléfono. La página calcula el mismo para saber si sus avisos siguen activos."""
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:16]


def clean_device(value: Any) -> dict[str, str]:
    """Los datos de un teléfono, revisados. BadDevice si no sirven."""
    data = value if isinstance(value, Mapping) else {}
    keys = data.get("keys") if isinstance(data.get("keys"), Mapping) else {}
    endpoint, p256dh, auth = (str(x or "").strip() for x in (data.get("endpoint"), keys.get("p256dh"), keys.get("auth")))
    parts = urlsplit(endpoint)
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(p256dh))
        good = parts.scheme == "https" and bool(parts.hostname) and len(endpoint) <= 1500 and len(unb64u(auth)) == 16
    except ValueError:
        good = False
    if not good:
        raise BadDevice("Tu teléfono entregó una dirección de avisos que Pulsar no reconoce. Vuelve a intentar.")
    return {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}


class Book:
    """Los teléfonos que pidieron avisos, de qué perfil, de qué tipo y qué se les mandó ya."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / FILE
        self.devices: list[dict[str, Any]] = []
        if self.path.is_file():
            try:
                self.devices = list(json.loads(self.path.read_text(encoding="utf-8"))["equipos"])
            except (ValueError, KeyError, TypeError):
                log.warning("avisos.json no se pudo leer: se parte de cero")
        for d in self.devices:  # quien tenía todos los avisos recibe también los que se agregaron después
            for prefs in d.get("perfiles", {}).values():
                if (version := prefs.get("v", 1)) < PREFS:
                    if OLD_KINDS[version] <= set(prefs["tipos"]):
                        prefs["tipos"] = list(KINDS)
                    prefs["v"] = PREFS

    def save(self) -> None:
        if self.devices or self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({"equipos": self.devices}, ensure_ascii=False, indent=1), encoding="utf-8")

    def find(self, identity: str) -> dict[str, Any] | None:
        return next((d for d in self.devices if device_id(d["endpoint"]) == identity), None)

    def subscribe(self, device: Mapping[str, str], profile: str, kinds: Iterable[str], already: Mapping[str, str]) -> None:
        """Activa (o cambia) los avisos de un perfil en un teléfono. Lo que pasó antes (``already``) no se avisa."""
        kinds = [k for k in KINDS if k in set(kinds)]
        found = self.find(device_id(device["endpoint"]))
        if found is None:
            found = {"perfiles": {}}
            self.devices.append(found)
            del self.devices[:-MAX_DEVICES]
        found.update(device)
        sent = found["perfiles"].get(profile, {}).get("mandados", {})
        found["perfiles"][profile] = {"tipos": kinds, "mandados": {**already, **sent}, "v": PREFS}

    def unsubscribe(self, identity: str, profile: str) -> None:
        found = self.find(identity)
        if found is not None:
            found["perfiles"].pop(profile, None)
        self.prune()

    def drop(self, device: Mapping[str, Any]) -> None:
        self.devices = [d for d in self.devices if d is not device]

    def prune(self, profiles: Iterable[str] | None = None) -> None:
        """Quita los perfiles que ya no existen y los teléfonos que quedaron sin ninguno."""
        known = None if profiles is None else set(profiles)
        for d in self.devices:
            d["perfiles"] = {k: v for k, v in d["perfiles"].items() if known is None or k in known}
        self.devices = [d for d in self.devices if d["perfiles"]]

    def for_profile(self, profile: str) -> list[dict[str, Any]]:
        """Lo que necesita la página: qué teléfonos tienen avisos de este perfil (sin sus direcciones)."""
        return [{"id": device_id(d["endpoint"]), "tipos": d["perfiles"][profile]["tipos"]}
                for d in self.devices if profile in d["perfiles"]]

    def wanted(self, profile: str) -> bool:
        return any(profile in d["perfiles"] for d in self.devices)


# --------------------------------------------------------------- qué avisar


@dataclass(frozen=True)
class Notice:
    kind: str
    mark: str  # qué cosa es: el mismo aviso no se manda dos veces
    title: str
    text: str
    to: str = ""  # la parte de Pulsar que abre
    until: datetime | None = None  # hasta cuándo sirve (hora local)
    only: str = ""  # solo para este teléfono (device_id), sin mirar los tipos que eligió

    def message(self, profile: str, who: str = "") -> bytes:
        """Lo que recibe el teléfono (sw.js lo muestra). ``who``: de quién es, si el teléfono sigue varios perfiles."""
        title = f"{who} · {self.title}" if who else self.title
        value = {"titulo": title, "texto": self.text, "perfil": profile, "ver": self.to, "tipo": self.kind}
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def week_notice(a: Analysis) -> Notice | None:
    """El resumen de la última semana cerrada (o de la que termina hoy, si es domingo)."""
    found = semana.weeks(a)
    if not found:
        return None
    w = found[0]
    sessions = next((int(f.value) for f in w.facts if f.label == "Entrenamientos"), 0)
    records = len(w.records) + w.more_records
    parts = [_plural(sessions, "entrenamiento", "entrenamientos") if sessions else "Sin entrenamientos"]
    if records:
        parts.append(_plural(records, "récord", "récords"))
    return Notice("semana", w.start.isoformat(), "Tu semana está lista",
                  f"{' y '.join(parts)}. Toca para ver qué mejoró, qué faltó y un consejo.", "semana")


def body_notice(a: Analysis) -> Notice | None:
    alert = senales.alert(a)
    if alert is None:
        return None
    # Mientras dure la misma racha es el mismo aviso: se marca con el primer día seguido en que apareció.
    first = alert.day
    while (before := senales.check(a, first - timedelta(days=1))) is not None and before.alert:
        first = before.day
    return Notice("cuerpo", first.isoformat(), "Algo cambió en tu cuerpo",
                  "Varias señales se salieron de lo tuyo a la vez. Toca para ver cuáles y qué hacer hoy.", "cuerpo")


TRAINING_TITLES = {"gimnasio": "Así te fue en el gimnasio", "correr": "Así te fue corriendo"}


def training_notice(a: Analysis) -> Notice | None:
    """Tu último entrenamiento ya está revisado. La fuerza que solo vio el reloj no se avisa: hay poco que contar (y, si
    usas Hevy, se espera a que lleguen tus series)."""
    found = next((r for r in entreno.reviews(a, 4) if r.kind != "fuerza"), None)
    if found is None:
        return None
    return Notice("entreno", found.key, TRAINING_TITLES.get(found.kind, "Así te fue en tu entrenamiento"),
                  "No salió como pedía tu plan. Toca para ver qué pudo pasar y qué hacer ahora." if found.lesson else
                  "Ya está revisado. Toca para ver lo mejor, qué corregir y qué sigue.", "entreno",
                  found.end + timedelta(hours=TRAINING_HOURS))


def plan_notice(a: Analysis) -> Notice | None:
    """Conviene cambiar algo de tu plan de carrera. Lo de hoy sirve solo hoy."""
    found = ajustes.proposal(carrera.load(a), a)
    if found is None:
        return None
    if any(r.lesson and r.lesson.change == found.id for r in entreno.reviews(a, 4)):  # ya lo dice el aviso de ese entrenamiento
        return None
    today = found.kind == "cuerpo"
    end = datetime.combine(a.today.date, datetime.min.time()) + timedelta(days=1)
    return Notice("plan", found.id, "Tu sesión de hoy conviene cambiarla" if today else "Tu plan de carrera necesita un ajuste",
                  "Toca para ver por qué y decidir si la cambias." if today else "Toca para ver qué te propongo y decidir.", "plan", end if today else None)


def cycle_notice(a: Analysis) -> Notice | None:
    """El día antes de que empiece el rango de tu próxima regla, si lo pediste. El texto no dice de qué se trata: se ve con el teléfono bloqueado."""
    if not a.cycle_more.notify or a.cycle_more.hormonal or not ciclo.for_woman(a.athlete.gender) or (x := ciclo.ahead(a.cycle_starts, a.today.date)) is None:
        return None
    first = x.day - timedelta(days=x.reach)
    if not 0 <= (first - a.today.date).days <= 1:
        return None
    return Notice("ciclo", a.cycle_starts[-1], "Para estos días", "Ten a mano lo que necesites. Toca para ver más.", "ciclo",
                  datetime.combine(first, datetime.min.time()) + timedelta(days=1), a.cycle_more.notify)


def login_notice(last_sync: str | None) -> Notice:
    return Notice("sesion", last_sync or "nunca", "Garmin te pide iniciar sesión",
                  "Mientras tanto, Pulsar no puede traer tus datos. Toca para entrar de nuevo.", "sesion")


def notices(a: Analysis | None, *, expired: bool, last_sync: str | None) -> list[Notice]:
    """Todo lo que hoy sería un aviso, sin mirar la hora ni si ya se mandó."""
    found = [training_notice(a), week_notice(a), plan_notice(a), body_notice(a), cycle_notice(a)] if a is not None else []
    return [n for n in (*found, login_notice(last_sync) if expired else None) if n is not None]


def _sunday(notice: Notice) -> date:
    return date.fromisoformat(notice.mark) + timedelta(days=6)


def seen(found: Iterable[Notice], now: datetime) -> dict[str, str]:
    """Lo que ya pasó cuando alguien activa los avisos: lo tiene a la vista en Pulsar y no hace falta avisarlo."""
    return {n.kind: n.mark for n in found
            if n.kind != "semana" or (now.date(), now.hour) >= (_sunday(n), SUNDAY_HOUR)}


def on_time(notice: Notice, now: datetime) -> bool:
    """¿Es buena hora para este aviso? Nunca de noche, y el resumen solo al cierre de la semana."""
    if not DAY_FROM <= now.hour < DAY_TO or (notice.until is not None and now.replace(tzinfo=None) > notice.until):
        return False
    if notice.kind != "semana":
        return True
    late = (now.date() - _sunday(notice)).days
    return now.hour >= SUNDAY_HOUR if late == 0 else 0 < late <= WEEK_LATE_DAYS


# ------------------------------------------------------------------- mandar


def urllib_transport(url: str, headers: Mapping[str, str], data: bytes) -> int:
    request = urllib.request.Request(url, data=data, headers=dict(headers), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode("utf-8", "replace")
        log.warning("El servicio de avisos respondió %s: %s", exc.code, detail)  # nunca la dirección del teléfono
        return exc.code
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.warning("No se pudo llegar al servicio de avisos: %s", type(exc).__name__)
        return 0


@dataclass
class Sender:
    key: ec.EllipticCurvePrivateKey
    transport: Transport = urllib_transport
    clock: Callable[[], float] = time.time
    names: Mapping[str, str] = field(default_factory=dict)  # perfil -> cómo se llama

    def send(self, device: Mapping[str, Any], notice: Notice, profile: str) -> str:
        """«ok», «baja» (ese teléfono ya no recibe avisos) o «error» (conviene intentarlo después)."""
        who = self.names.get(profile, "") if len(device.get("perfiles", {})) > 1 else ""
        body = encrypt(notice.message(profile, who), device["p256dh"], device["auth"])
        # Sin «Topic»: Apple rechazaba avisos enteros por él (400 BadWebPushTopic). Que uno nuevo del mismo tipo reemplace al
        # anterior ya lo hace el teléfono con el «tag» de la notificación (sw.js).
        status = self.transport(device["endpoint"], {
            "Authorization": authorization(self.key, device["endpoint"], self.clock()), "TTL": str(TTL_S),
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "Urgency": "normal",
        }, body)
        return "ok" if 200 <= status < 300 else "baja" if status in (404, 410) else "error"


WELCOME = Notice("listo", "", "Listo: los avisos llegan aquí",
                 "Serán pocos: solo cuando haya algo que te sirva saber.")


@dataclass(frozen=True)
class Pending:
    device: dict[str, Any]
    profile: str
    notice: Notice


def pending(book: Book, found: Mapping[str, list[Notice]], now: datetime) -> list[Pending]:
    """Los avisos que tocan ahora y que ese teléfono no ha recibido."""
    return [Pending(d, profile, n) for d in book.devices for profile, prefs in d["perfiles"].items()
            for n in found.get(profile, []) if (n.only == device_id(d["endpoint"]) if n.only else n.kind in prefs["tipos"]) and on_time(n, now)
            and prefs["mandados"].get(n.kind) != n.mark]


def mark(items: Iterable[Pending]) -> None:
    for p in items:
        p.device["perfiles"][p.profile]["mandados"][p.notice.kind] = p.notice.mark


def unmark(items: Iterable[Pending]) -> None:
    for p in items:
        p.device["perfiles"][p.profile]["mandados"].pop(p.notice.kind, None)


def deliver(sender: Sender, book: Book, items: Iterable[Pending]) -> list[Pending]:
    """Manda los avisos. Quita los teléfonos dados de baja y devuelve los que hay que reintentar."""
    retry, gone = [], []
    for p in items:
        if any(p.device is d for d in gone):
            continue
        result = sender.send(p.device, p.notice, p.profile)
        if result == "baja":
            gone.append(p.device)
        elif result == "error":
            retry.append(p)
    for d in gone:
        book.drop(d)
    return retry

