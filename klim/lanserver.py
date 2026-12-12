"""The phone console: a small read-only web server for tracking the book over Wi-Fi.

Klim runs at the door. This serves the tracking page and the numbers behind it to any
browser on the office network, so a phone can show who is on site, today's punches and
the month's timesheet without touching the workstation.

It is read-only and it never returns face data: only roster fields, day states and
punch times. The PIN, generated once and kept in face memory, is entered once and
exchanged at POST /api/session for a token tied to that phone's address; every read
carries the token. The PIN never appears in a URL or in a request header, so it stays
out of browser history, proxy logs and Wi-Fi captures, and a token expires on its own.

It serves HTTPS only, with a certificate it makes for itself (see lancert), so the token
and the roster cannot be read off the Wi-Fi by anyone with a capture. A phone accepts
the certificate once on its first visit; /klim-lan.pem offers the same certificate as a
file, so it can be installed on the phone instead of clicked through every time.
"""
from __future__ import annotations

import hmac
import json
import os
import random
import secrets
import socket
import ssl
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import lancert
from .attendance import AttendanceError, clock, day_bounds
from .memory import secure

WEB = Path(__file__).resolve().parent / "ui" / "web"
MOBILE = WEB / "mobile"
FONTS = WEB / "fonts"
DEFAULT_PORT = 8710
CERT_PATH = "/klim-lan.pem"
PIN_KEY = "lan_pin"
PIN_TRIES = 5
PIN_LOCK_S = 120.0
TOKEN_TTL_S = 8 * 3600.0     # a phone has to sign in again after a shift
TOKEN_TRIES = 10             # bad tokens from one address before it is barred
MAX_BODY = 4096              # the only POST body is {"pin": "..."}; anything bigger is refused
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".webmanifest": "application/manifest+json; charset=utf-8", ".png": "image/png",
        ".svg": "image/svg+xml", ".ico": "image/x-icon", ".woff2": "font/woff2"}
CSP = ("default-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self'; "
       "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")


def _env_port() -> int:
    try:
        value = int(os.environ.get("KLIM_LAN_PORT", DEFAULT_PORT))
    except (TypeError, ValueError):
        return DEFAULT_PORT
    return value if 0 <= value <= 65535 else DEFAULT_PORT


def _env_host() -> str:
    return str(os.environ.get("KLIM_LAN_HOST", "")).strip() or "0.0.0.0"


def lan_address() -> str:
    """This machine's address on the office network, best effort."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _hhmm(value) -> str:
    return clock(float(value)) if value else ""


class LanServer:
    """Serves the mobile tracking page and its JSON. Never raises out of `start`."""

    def __init__(self, attendance, host: str | None = None, port: int | None = None,
                 pin: str | None = None, root: Path | None = None):
        self.attendance = attendance
        self.host = _env_host() if host is None else host
        self.port = _env_port() if port is None else int(port)
        self.root = Path(root) if root is not None else MOBILE
        self.pin = self._load_pin() if pin is None else str(pin).strip()
        self.error = ""
        self.started = 0.0
        self._httpd = None
        self._thread = None
        self.cert = None
        self._fails: dict[str, list] = {}
        self._sessions: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------- pin
    _PIN_TAG = b"klim-pin-v1:"

    @classmethod
    def _decode_pin(cls, stored) -> str | None:
        if isinstance(stored, str):
            return stored.strip() or None
        raw = bytes(stored)
        if not raw.startswith(cls._PIN_TAG):
            return raw.decode("utf-8", "ignore").strip() or None
        try:
            return secure.unprotect(raw[len(cls._PIN_TAG):]).decode("utf-8").strip() or None
        except Exception:
            return None

    def _store_pin(self, pin: str):
        blob = self._PIN_TAG + secure.protect(pin.encode())
        with self.attendance.memory._lock:
            self.attendance.memory.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)",
                                              (PIN_KEY, blob))

    def _load_pin(self) -> str:
        forced = str(os.environ.get("KLIM_LAN_PIN", "")).strip()
        if forced:
            return forced[:12]
        try:
            with self.attendance.memory._lock:
                row = self.attendance.memory.db.execute("SELECT value FROM meta WHERE key=?", (PIN_KEY,)).fetchone()
            stored = row[0] if row else None
            pin = self._decode_pin(stored) if stored else None
            encrypted = isinstance(stored, bytes) and bytes(stored).startswith(self._PIN_TAG)
            if pin is None:
                pin = f"{random.SystemRandom().randrange(1000, 10000)}"
            if not encrypted:
                self._store_pin(pin)
            return pin
        except Exception:
            return f"{random.SystemRandom().randrange(1000, 10000)}"

    def check(self, client: str, given: str) -> bool:
        """True when the PIN is right; five wrong tries from one address pause it."""
        if not self.pin:
            return True
        now = time.monotonic()
        with self._lock:
            tries, until = self._fails.get(client, [0, 0.0])
            if now < until:
                return False
            ok = bool(self.pin) and hmac.compare_digest(given.strip().encode(), self.pin.encode())
            self._fails[client] = [0, 0.0] if ok else [tries + 1, now + PIN_LOCK_S if tries + 1 >= PIN_TRIES else 0.0]
            return ok

    # --------------------------------------------------------------- sessions
    def locked_for(self, client: str) -> float:
        """Seconds this address is still barred from trying again (0 when open)."""
        with self._lock:
            _tries, until = self._fails.get(client, [0, 0.0])
            return max(0.0, until - time.monotonic())

    def new_session(self, client: str, pin: str) -> str | None:
        """Trade the PIN for a token. None when the PIN is wrong or the address is barred."""
        if not self.check(client, pin):
            return None
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._lock:
            self._prune(now)
            self._sessions[token] = {"ip": client, "expires": now + TOKEN_TTL_S}
        return token

    def authorised(self, client: str, token: str) -> bool:
        """A live token issued to this address; using it slides its expiry."""
        if not token:
            return False
        now = time.time()
        with self._lock:
            self._prune(now)
            row = self._sessions.get(token)
            if not row or row["ip"] != client or row["expires"] < now:
                return False
            row["expires"] = now + TOKEN_TTL_S
            return True

    def strike(self, client: str) -> None:
        """Count a bad token, so guessing tokens is throttled like guessing the PIN."""
        now = time.monotonic()
        with self._lock:
            tries, _until = self._fails.get(client, [0, 0.0])
            tries += 1
            self._fails[client] = [tries, now + PIN_LOCK_S if tries >= TOKEN_TRIES else 0.0]

    def end_session(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)

    def _prune(self, now: float) -> None:
        for token in [t for t, row in self._sessions.items() if row["expires"] < now]:
            self._sessions.pop(token, None)

    # ---------------------------------------------------------------- static
    def _file(self, path: str) -> Path | None:
        clean = urllib.parse.unquote(path.split("?", 1)[0])
        if "\x00" in clean or "\\" in clean:
            return None
        parts = [p for p in clean.split("/") if p not in ("", ".")]
        if any(p == ".." or p.startswith(".") for p in parts):
            return None
        if parts and parts[0] == "fonts":
            base, parts = FONTS, parts[1:]
        else:
            base = self.root
        target = base.joinpath(*parts) if parts else base / "index.html"
        try:
            target = target.resolve()
            if base.resolve() not in target.parents and target.parent != base.resolve():
                return None
        except OSError:
            return None
        return target if target.is_file() else None

    # ------------------------------------------------------------------- api
    def overview(self, now: float | None = None) -> dict:
        now = time.time() if now is None else float(now)
        state = self.attendance.state()
        day = state["day"]
        people = [{"id": e["id"], "code": e["code"], "name": e["name"], "department": e["department"],
                   "status": e["status"], "on_site": bool(e["on_site"]), "since": e["since"] or 0,
                   "in": _hhmm(e.get("today_in")), "out": _hhmm(e.get("today_out")),
                   "hours": round(float(e.get("hours") or 0) / 3600.0, 2),
                   "late": int(e.get("late") or 0), "note": e.get("note") or ""}
                  for e in state["employees"]]
        people.sort(key=lambda p: (not p["on_site"], p["name"].lower()))
        start, _ = day_bounds(now)
        log = [{"id": ev["id"], "person": ev["person"], "name": ev["name"], "code": ev["code"],
                "kind": ev["kind"], "at": ev["at"], "clock": ev["clock"], "feed": ev["feed"],
                "auto": ev["auto"]} for ev in self.attendance.events(since=start)]
        statuses = [p["status"] for p in people]
        return {"app": "klim", "kind": "overview", "day": day, "now": now,
                "shift": state["settings"], "holiday": bool(state["holiday"]),
                "counts": {"on_site": int(state["on_site"]), "enrolled": int(state["enrolled"]),
                           "in": int(state["today_in"]), "out": int(state["today_out"]),
                           "late": statuses.count("late"), "absent": statuses.count("absent"),
                           "leave": statuses.count("leave")},
                "people": people, "log": log}

    def month(self, month: str) -> dict:
        data = self.attendance.report(month)
        rows = [{"id": r["id"], "code": r["code"], "name": r["name"], "department": r["department"],
                 "scheduled": r["scheduled"], "present": r["present"], "late": r["late"],
                 "absent": r["absent"], "leave": r["leave"], "off": r["off"], "extra": r["extra"],
                 "hours": round(float(r["worked"]) / 3600.0, 2),
                 "overtime": round(float(r["overtime"]) / 3600.0, 2)} for r in data["rows"]]
        totals = {k: (round(float(v) / 3600.0, 2) if k in ("worked", "overtime") else v)
                  for k, v in data["totals"].items()}
        totals["hours"] = totals.pop("worked")
        totals["overtime_hours"] = totals.pop("overtime")
        return {"app": "klim", "kind": "month", "month": data["month"], "label": data["label"],
                "days": data["days"], "rows": rows, "totals": totals}

    def health(self) -> dict:
        return {"ok": True, "app": "klim", "running": self.running, "day": time.strftime("%Y-%m-%d")}

    # ------------------------------------------------------------- lifecycle
    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def url(self) -> str:
        port = self._httpd.server_address[1] if self._httpd is not None else self.port
        host = lan_address() if self.host in ("0.0.0.0", "", "::") else self.host
        return f"https://{host}:{port}/"

    def status(self) -> dict:
        return {"running": self.running, "url": self.url if self.running else "", "pin": self.pin,
                "error": self.error, "clients": 0, "tls": self.cert is not None}

    def start(self) -> str:
        """Serve the console over HTTPS. Empty string and `error` set when it cannot."""
        if self._httpd is not None:
            return self.url
        try:
            self.cert = lancert.ensure()
            context = lancert.context(self.cert)
        except Exception as e:
            self.cert = None
            self.error = f"phone tracking could not make its certificate: {e}"
            return ""
        handler = _handler(self)
        try:
            httpd = _Server((self.host, self.port), handler)
        except OSError as e:
            self.error = f"phone tracking could not start on port {self.port}: {e}"
            return ""
        try:
            httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
        except Exception as e:
            httpd.server_close()
            self.error = f"phone tracking could not serve HTTPS on port {self.port}: {e}"
            return ""
        self._httpd = httpd
        self.started = time.time()
        self.error = ""
        self._thread = threading.Thread(target=httpd.serve_forever, name="klim-lan", daemon=True)
        self._thread.start()
        return self.url

    def stop(self):
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        self._thread = None


class _Server(ThreadingHTTPServer):
    """Threaded, quiet about the routine noise a phone makes on a TLS port."""

    daemon_threads = True

    def handle_error(self, request, client_address):
        # a phone that points plain HTTP here, or hangs up mid-handshake, is not a bug
        if isinstance(sys.exc_info()[1], (ssl.SSLError, OSError)):
            return


def _handler(app: LanServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "Klim"

        def log_message(self, *args):
            pass

        # ------------------------------------------------------------ output
        def _send(self, code: int, body: bytes, mime: str, head: bool = False, cache: str = "no-store",
                  extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Permissions-Policy",
                             "camera=(), microphone=(), geolocation=(), usb=(), payment=()")
            if mime.startswith("text/html"):
                self.send_header("Content-Security-Policy", CSP)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if not head:
                self.wfile.write(body)

        def _json(self, code: int, payload: dict, head: bool = False):
            self._send(code, json.dumps(payload, separators=(",", ":")).encode(), "application/json; charset=utf-8",
                       head=head)

        # -------------------------------------------------------------- auth
        def _token(self) -> str:
            """The session token, from a header only - never from the URL."""
            given = (self.headers.get("X-Klim-Token") or "").strip()
            if not given:
                auth = (self.headers.get("Authorization") or "").strip()
                if auth.lower().startswith("bearer "):
                    given = auth[7:].strip()
            return given

        def _refuse(self, wait: float):
            if wait > 0:
                self._json(429, {"ok": False, "error": "too many tries", "retry": int(wait) + 1})
            else:
                self._json(401, {"ok": False, "need": "token"})

        def _authorised(self) -> bool:
            client = self.client_address[0]
            if app.authorised(client, self._token()):
                return True
            if self._token():
                app.strike(client)
            self._refuse(app.locked_for(client))
            return False

        # ------------------------------------------------------------ routing
        def do_GET(self):
            self._route(head=False)

        def do_HEAD(self):
            self._route(head=True)

        def _route(self, head: bool):
            split = urllib.parse.urlsplit(self.path)
            path = split.path
            try:
                if path == "/api/health":
                    self._json(200, app.health(), head)
                    return
                if path in ("/api/overview", "/api/today"):
                    if not self._authorised():
                        return
                    self._json(200, app.overview(), head)
                    return
                if path == "/api/month":
                    if not self._authorised():
                        return
                    month = (urllib.parse.parse_qs(split.query).get("month") or [""])[0]
                    try:
                        payload = app.month(month)
                    except AttendanceError as e:
                        self._json(400, {"ok": False, "error": str(e)})
                        return
                    self._json(200, payload, head)
                    return
                if path == CERT_PATH:
                    cert = app.cert
                    if cert is None:
                        self._json(404, {"ok": False, "error": "not found"}, head)
                        return
                    self._send(200, cert.pem, "application/x-pem-file", head=head)
                    return
                if path.startswith("/api/"):
                    self._json(404, {"ok": False, "error": "no such endpoint"})
                    return
                target = app._file(path)
                if target is None:
                    self._json(404, {"ok": False, "error": "not found"}, head)
                    return
                mime = MIME.get(target.suffix.lower(), "application/octet-stream")
                cache = "public, max-age=86400" if target.suffix.lower() in (".png", ".woff2", ".ico") else "no-cache"
                self._send(200, target.read_bytes(), mime, head=head, cache=cache)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                try:
                    self._json(500, {"ok": False, "error": " ".join(str(e).split())[:200]})
                except Exception:
                    pass

        def _body_length(self) -> int | None:
            """A bounded, non-negative Content-Length, or None when the request is not usable.

            A missing header means an empty body. A negative or oversized value is refused
            before a single byte is read, so a bad request cannot make the server wait.
            """
            raw = self.headers.get("Content-Length")
            if raw is None or raw.strip() == "":
                return 0
            try:
                length = int(raw.strip())
            except ValueError:
                return None
            return length if 0 <= length <= MAX_BODY else None

        def do_POST(self):
            split = urllib.parse.urlsplit(self.path)
            if split.path != "/api/session":
                self._json(405, {"ok": False, "error": "read-only"})
                return
            client = self.client_address[0]
            wait = app.locked_for(client)
            if wait > 0:
                self._refuse(wait)
                return
            length = self._body_length()
            if length is None:
                self.close_connection = True
                self._json(413, {"ok": False, "error": "request body must be 0-4096 bytes"})
                return
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict) or "pin" not in body:
                    raise ValueError("no pin")
                pin = str(body.get("pin") or "").strip()
            except Exception:
                self._json(400, {"ok": False, "error": "expected a JSON body: {\"pin\": \"...\"}"})
                return
            token = app.new_session(client, pin)
            if token is None:
                self._refuse(app.locked_for(client))
                return
            self._json(200, {"ok": True, "token": token, "ttl": int(TOKEN_TTL_S)})

        def do_PUT(self):
            self._json(405, {"ok": False, "error": "read-only"})

        def do_DELETE(self):
            self._json(405, {"ok": False, "error": "read-only"})

    return Handler
