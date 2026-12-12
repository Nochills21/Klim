"""A certificate the phone console can serve, made here without installing anything.

There is no `openssl` on a stock Windows box and the app must not grow a dependency for
this, so the key and the certificate are built in Python: a 2048-bit RSA key and an
X.509 v3 certificate that is its own authority, good for ten years and carrying the
names a phone will actually type - `localhost`, this machine's name, the office
address, `127.0.0.1` and `::1`.

It lives in %LOCALAPPDATA%\\Klim\\lan and is only made again when a name it covers
changes (a new DHCP address, a renamed machine) or it is close to expiry. The phone can
fetch it from the console itself, so it can be installed instead of clicked through.
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import ipaddress
import json
import os
import secrets
import socket
import ssl
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .memory import secure

CERT_NAME = "lan-cert.pem"
KEY_NAME = "lan-key.pem"            # only ever seen while upgrading an older build
SEALED_NAME = "lan-key.sealed"
META_NAME = "lan-cert.json"
KEY_TAG = b"klim-lankey-v1:"        # marks a DPAPI blob, the way the PIN's tag does
DAYS = 3650                 # ten years: a phone should accept this once, not yearly
RENEW_DAYS = 30             # remake this long before it lapses

# PKCS#1 v1.5 DigestInfo for SHA-256, the prefix OpenSSL expects in front of the digest.
_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


class CertError(Exception):
    pass


@dataclass(frozen=True)
class Identity:
    cert: Path
    sealed: Path
    pem: bytes
    dns: list
    ips: list
    not_after: float

    @property
    def expires(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(self.not_after))


def cert_dir() -> Path:
    forced = str(os.environ.get("KLIM_LAN_CERT_DIR", "")).strip()
    if forced:
        return Path(forced)
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) / "Klim" / "lan") if base else (Path.home() / ".klim" / "lan")


def _lan_ip() -> str:
    """This machine's address on the office network, best effort - same trick as the server."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def cert_names(ips=()) -> tuple[list[str], list[str]]:
    """The names the certificate has to cover: DNS names first, then addresses."""
    dns = ["localhost"]
    host = socket.gethostname().strip().lower().rstrip(".")
    for name in (host, host + ".local"):
        if name and name not in dns:
            dns.append(name)
    found = ["127.0.0.1", "::1"]
    lan = _lan_ip()
    if lan:
        found.append(lan)
    for ip in ips:
        ip = str(ip or "").strip()
        if not ip:
            continue
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            continue
        found.append(ip)
    addrs = []
    for ip in found:
        if ip not in addrs:
            addrs.append(ip)
    return dns, addrs


# --------------------------------------------------------------------- numbers
_SMALL = [p for p in range(3, 2000) if all(p % d for d in range(2, int(p ** 0.5) + 1))]


def _probable_prime(n: int, rounds: int = 24) -> bool:
    if n < 2:
        return False
    for p in _SMALL:
        if n % p == 0:
            return n == p
    d, shifts = n - 1, 0
    while d % 2 == 0:
        d //= 2
        shifts += 1
    for base in (2, 3, 5, 7):
        if not _witness(n, d, shifts, base):
            return False
    for _ in range(rounds):
        if not _witness(n, d, shifts, secrets.randbelow(n - 3) + 2):
            return False
    return True


def _witness(n: int, d: int, shifts: int, base: int) -> bool:
    """False when `base` proves n composite."""
    x = pow(base, d, n)
    if x in (1, n - 1):
        return True
    for _ in range(shifts - 1):
        x = pow(x, 2, n)
        if x == n - 1:
            return True
    return False


def _prime(bits: int) -> int:
    while True:
        candidate = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if _probable_prime(candidate):
            return candidate


def _key(bits: int = 2048, e: int = 65537) -> dict:
    while True:
        p, q = _prime(bits // 2), _prime(bits // 2)
        if p == q:
            continue
        phi = (p - 1) * (q - 1)
        if phi % e == 0:
            continue
        n = p * q
        if n.bit_length() != bits:
            continue
        d = pow(e, -1, phi)
        # the pair has to work, or the handshake fails on the phone hours later
        if pow(pow(1234567, e, n), d, n) == 1234567:
            return {"n": n, "e": e, "d": d, "p": p, "q": q}


# ------------------------------------------------------------------------- DER
def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    body = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(body)]) + body


def _tlv(tag: int, body: bytes) -> bytes:
    return bytes([tag]) + _der_len(len(body)) + body


def _int(value: int) -> bytes:
    if value == 0:
        return _tlv(0x02, b"\x00")
    return _tlv(0x02, value.to_bytes((value.bit_length() + 8) // 8, "big"))


def _seq(*items: bytes) -> bytes:
    return _tlv(0x30, b"".join(items))


def _set(*items: bytes) -> bytes:
    return _tlv(0x31, b"".join(sorted(items)))


def _bool(value: bool) -> bytes:
    return _tlv(0x01, b"\xff" if value else b"\x00")


def _null() -> bytes:
    return b"\x05\x00"


def _octets(body: bytes) -> bytes:
    return _tlv(0x04, body)


def _bitstr(body: bytes, unused: int = 0) -> bytes:
    return _tlv(0x03, bytes([unused]) + body)


def _utf8(text: str) -> bytes:
    return _tlv(0x0c, text.encode("utf-8"))


def _explicit(tag: int, body: bytes) -> bytes:
    return _tlv(0xa0 | tag, body)


def _time(moment: _dt.datetime) -> bytes:
    if moment.year < 2050:
        return _tlv(0x17, moment.strftime("%y%m%d%H%M%SZ").encode())
    return _tlv(0x18, moment.strftime("%Y%m%d%H%M%SZ").encode())


def _oid(dotted: str) -> bytes:
    parts = [int(p) for p in dotted.split(".")]
    body = bytearray([40 * parts[0] + parts[1]])
    for value in parts[2:]:
        chunk = [value & 0x7f]
        value >>= 7
        while value:
            chunk.append((value & 0x7f) | 0x80)
            value >>= 7
        body += bytes(reversed(chunk))
    return _tlv(0x06, bytes(body))


def _sign(key: dict, data: bytes) -> bytes:
    size = (key["n"].bit_length() + 7) // 8
    digest = _DIGEST_INFO + hashlib.sha256(data).digest()
    if len(digest) + 11 > size:
        raise CertError("the key is too small to sign with SHA-256")
    padded = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return pow(int.from_bytes(padded, "big"), key["d"], key["n"]).to_bytes(size, "big")


def _ip_raw(ip: str) -> bytes:
    return ipaddress.ip_address(ip).packed


def _name() -> bytes:
    return _seq(_set(_seq(_oid("2.5.4.10"), _utf8("Klim"))),
                _set(_seq(_oid("2.5.4.3"), _utf8("Klim phone console"))))


def _certificate(key: dict, dns: list, ips: list, days: int) -> tuple[bytes, float, int]:
    now = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    start, end = now - _dt.timedelta(days=1), now + _dt.timedelta(days=days)
    serial = int.from_bytes(secrets.token_bytes(8), "big") | 1
    algorithm = _seq(_oid("1.2.840.113549.1.1.11"), _null())
    subject = _name()
    san = _seq(*[_tlv(0x82, name.encode("ascii")) for name in dns],
               *[_tlv(0x87, _ip_raw(ip)) for ip in ips])
    extensions = _seq(
        # its own authority, which is what a manually trusted local certificate has to be
        _seq(_oid("2.5.29.19"), _bool(True), _octets(_seq(_bool(True)))),
        _seq(_oid("2.5.29.15"), _bool(True), _octets(_bitstr(b"\xa4", 2))),   # sign + encipher + certSign
        _seq(_oid("2.5.29.37"), _octets(_seq(_oid("1.3.6.1.5.5.7.3.1")))),     # serverAuth
        _seq(_oid("2.5.29.17"), _octets(san)),
    )
    public = _seq(_int(key["n"]), _int(key["e"]))
    spki = _seq(_seq(_oid("1.2.840.113549.1.1.1"), _null()), _bitstr(public))
    tbs = _seq(_explicit(0, _int(2)), _int(serial), algorithm, subject,
               _seq(_time(start), _time(end)), subject, spki, _explicit(3, extensions))
    return _seq(tbs, algorithm, _bitstr(_sign(key, tbs))), end.timestamp(), serial


def _key_der(key: dict) -> bytes:
    return _seq(*[_int(value) for value in (0, key["n"], key["e"], key["d"], key["p"], key["q"],
                                            key["d"] % (key["p"] - 1), key["d"] % (key["q"] - 1),
                                            pow(key["q"], -1, key["p"]))])


def _pem(label: str, der: bytes) -> bytes:
    body = base64.b64encode(der).decode()
    lines = "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN {label}-----\n{lines}\n-----END {label}-----\n".encode()


def _seal(pem: bytes) -> bytes:
    """DPAPI-sealed key bytes, only openable by the Windows account that made them."""
    return KEY_TAG + secure.protect(pem)


def _unseal(path: Path) -> bytes:
    raw = path.read_bytes()
    if not raw.startswith(KEY_TAG):
        raise CertError("%s is not a sealed key" % path.name)
    try:
        return secure.unprotect(raw[len(KEY_TAG):])
    except Exception as e:
        raise CertError("the sealed key cannot be opened by this Windows account: %s" % e)


def _seal_legacy_key(folder: Path):
    """A build before this one left the key as a plain PEM: seal it and drop that copy."""
    legacy = folder / KEY_NAME
    if not legacy.is_file():
        return
    try:
        pem = legacy.read_bytes()
        if pem.startswith(b"-----BEGIN"):
            _write(folder / SEALED_NAME, _seal(pem), 0o600)
        legacy.unlink()
    except OSError:
        pass


def _discard(path: Path):
    for _ in range(3):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.05)


def context(identity: Identity, minimum=ssl.TLSVersion.TLSv1_2) -> ssl.SSLContext:
    """A server context for this identity. The key is unsealed into memory, not onto disk.

    OpenSSL only loads keys from a path, so the sealed bytes go to a throwaway file with
    owner-only permissions, are loaded into the context, and are removed before the caller
    gets it: in the clear for a few milliseconds at startup, never at rest.
    """
    pem = _unseal(identity.sealed)
    handle, path = tempfile.mkstemp(prefix="lan-key-", suffix=".tmp",
                                    dir=str(identity.sealed.parent))
    try:
        os.chmod(path, 0o600)
        os.write(handle, pem)
    finally:
        os.close(handle)
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = minimum
        ctx.load_cert_chain(str(identity.cert), path)
    finally:
        _discard(Path(path))
    return ctx


def _write(path: Path, data: bytes, mode: int | None = None):
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(data)
    if mode is not None:
        try:
            os.chmod(temp, mode)
        except OSError:
            pass
    os.replace(temp, path)


def _reuse(cert: Path, sealed: Path, meta: Path, dns: list, ips: list) -> Identity | None:
    """The cached certificate, when it still covers every current name and its key unseals."""
    try:
        info = json.loads(meta.read_text("utf-8"))
        not_after = float(info["not_after"])
        if not_after - time.time() < RENEW_DAYS * 86400:
            return None
        if not {n.lower() for n in dns} <= {str(v).lower() for v in info["dns"]}:
            return None
        if not set(ips) <= {str(v) for v in info["ips"]}:
            return None
        identity = Identity(cert=cert, sealed=sealed, pem=cert.read_bytes(), dns=list(info["dns"]),
                            ips=list(info["ips"]), not_after=not_after)
        context(identity)               # the key has to unseal and match this certificate
        return identity
    except Exception:
        return None


def ensure(directory: Path | str | None = None, ips=(), force: bool = False) -> Identity:
    """The certificate to serve: the cached one when it still fits, else a fresh one."""
    folder = Path(directory) if directory is not None else cert_dir()
    cert_path, meta_path = folder / CERT_NAME, folder / META_NAME
    sealed_path = folder / SEALED_NAME
    dns, addrs = cert_names(ips)
    folder.mkdir(parents=True, exist_ok=True)
    _seal_legacy_key(folder)
    if not force:
        cached = _reuse(cert_path, sealed_path, meta_path, dns, addrs)
        if cached is not None:
            return cached
    key = _key()
    der, not_after, serial = _certificate(key, dns, addrs, DAYS)
    cert_pem = _pem("CERTIFICATE", der)
    _write(sealed_path, _seal(_pem("RSA PRIVATE KEY", _key_der(key))), 0o600)
    _write(cert_path, cert_pem)
    _write(meta_path, json.dumps({"dns": dns, "ips": addrs,
                                  "not_after": not_after, "serial": "%x" % serial},
                                 indent=2).encode())
    identity = Identity(cert=cert_path, sealed=sealed_path, pem=cert_pem, dns=dns, ips=addrs,
                        not_after=not_after)
    # never hand out a pair the TLS stack will not load
    try:
        context(identity)
    except Exception as e:
        raise CertError(f"the certificate it just made will not load: {e}")
    return identity
