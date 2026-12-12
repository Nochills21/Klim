"""Optional Cloudflare backup of the attendance book.

Everything Klim records lives in this machine's encrypted SQLite database. When a
Cloudflare API token and account id are configured, the same roster, shift policy,
day corrections and punches are mirrored into a D1 database as an off-machine copy,
so a lost or damaged PC does not take the attendance history with it.

Face data never leaves this PC. Exemplar descriptors, profile photos and meshes are
encrypted with Windows DPAPI, which only this Windows account can open, so an upload
would be unreadable anywhere else; the backup carries who was booked in and when,
not the biometrics that recognised them.

The backup is optional and one-way: Klim works exactly as before with no token, with
no network, and while Cloudflare is unreachable.
"""
from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

TOKEN_VARS = ("KLIM_CLOUDFLARE_TOKEN", "CLOUDFLARE_API_TOKEN")
ACCOUNT_VARS = ("KLIM_CLOUDFLARE_ACCOUNT", "CLOUDFLARE_ACCOUNT_ID")
API_BASE = "https://api.cloudflare.com/client/v4"
DEFAULT_DB = "klim"
DEFAULT_TIMEOUT_MS = 8000
DEFAULT_EVERY_MIN = 15.0
SCHEMA = 1
EVENT_BATCH = 500
ROWS_PER_INSERT = 8
AUDIT_KEEP = 200
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

SCHEMA_SQL = (
    """CREATE TABLE IF NOT EXISTS snapshots (
        device TEXT PRIMARY KEY,
        taken_at TEXT NOT NULL,
        schema_version INTEGER NOT NULL,
        doc TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        device TEXT NOT NULL,
        event INTEGER NOT NULL,
        person INTEGER,
        name TEXT,
        code TEXT,
        kind TEXT,
        at TEXT,
        feed INTEGER,
        source TEXT,
        score REAL,
        auto INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX IF NOT EXISTS events_device_event ON events (device, event)",
)
SNAPSHOT_SQL = """INSERT INTO snapshots (device, taken_at, schema_version, doc) VALUES (?, ?, ?, ?)
    ON CONFLICT(device) DO UPDATE SET taken_at=excluded.taken_at,
    schema_version=excluded.schema_version, doc=excluded.doc"""
EVENT_COLUMNS = "id, device, event, person, name, code, kind, at, feed, source, score, auto"
EVENT_UPSERT = f""" ON CONFLICT(id) DO UPDATE SET device=excluded.device, event=excluded.event,
    person=excluded.person, name=excluded.name, code=excluded.code, kind=excluded.kind,
    at=excluded.at, feed=excluded.feed, source=excluded.source, score=excluded.score,
    auto=excluded.auto"""


class CloudError(Exception):
    """Something the operator can fix: no token, bad permission, server unreachable."""


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = str(os.environ.get(name, "")).strip()
        if value:
            return value
    return default


def _timeout_ms() -> int:
    try:
        value = int(float(os.environ.get("KLIM_CLOUD_TIMEOUT_MS", DEFAULT_TIMEOUT_MS)))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_MS
    return max(500, min(120_000, value))


def every_minutes() -> float:
    """How often the console backs itself up, in minutes (KLIM_CLOUD_EVERY)."""
    try:
        value = float(os.environ.get("KLIM_CLOUD_EVERY", DEFAULT_EVERY_MIN))
    except (TypeError, ValueError):
        return DEFAULT_EVERY_MIN
    return max(1.0, min(1440.0, value))


def _utc(t: float) -> datetime:
    return datetime.fromtimestamp(float(t or 0), timezone.utc)


def _ts(value) -> float | None:
    """The epoch back from an ISO timestamp stored in the snapshot. None when unreadable."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _iso(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return "" if value is None else str(value)


def _ago(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"


def _message(e: Exception) -> str:
    text = (" ".join(str(e).split()) or type(e).__name__)[:220]
    if any(word in text.lower() for word in ("timed out", "timeout", "refused", "reach", "certificate")):
        text += " (check this computer's connection and any proxy or firewall)"
    return text


def _int_param(value):
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return None


def _float_param(value):
    try:
        return f"{float(value):.6f}"
    except (TypeError, ValueError):
        return None


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def _api_error(e: urllib.error.HTTPError) -> str:
    detail = ""
    try:
        payload = json.loads(e.read().decode("utf-8", "replace") or "{}")
        errors = payload.get("errors") or []
        if errors:
            detail = str(errors[0].get("message") or "").strip()
    except (ValueError, OSError, AttributeError, IndexError, TypeError):
        detail = ""
    text = detail or f"Cloudflare returned HTTP {getattr(e, 'code', '?')}."
    if getattr(e, "code", 0) in (401, 403):
        text = f"{text} Check that KLIM_CLOUDFLARE_TOKEN is valid and has D1 Edit permission."
    return text[:300]


def _net_error(e: Exception) -> str:
    reason = getattr(e, "reason", None) or e
    text = " ".join(str(reason).split()) or type(e).__name__
    return f"Could not reach Cloudflare: {text}"[:260]


def _has_table(db, name: str) -> bool:
    try:
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
    except sqlite3.Error:
        return False


def _live(clause: str, db, alias: str = "") -> str:
    """Add `superseded=0` only when the column exists (older book before migration)."""
    try:
        cols = {r[1] for r in db.execute("PRAGMA table_info(attendance_events)")}
    except sqlite3.Error:
        return clause
    return f"{clause} AND {alias}superseded=0" if "superseded" in cols else clause


RESTORE_ROLES = ("in", "out", "sight")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
EVENT_KINDS = ("in", "out")


class SnapshotError(ValueError):
    """The Cloudflare copy is not a snapshot this build can apply."""


def _clean(value, limit: int = 200) -> str:
    """A snapshot string with control characters removed and a length cap."""
    if value is None:
        return ""
    return "".join(ch for ch in str(value) if ch >= " " or ch in "\n\t").strip()[:limit]


def _whole(value, default=None, low: int | None = None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if low is None else max(low, number)


def _minutes(value):
    """A shift boundary as minutes past midnight, from an int or an "HH:MM" text."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = int(value)
        return number if 0 <= number <= 1440 else None
    text = _clean(value, 5)
    if CLOCK_RE.match(text):
        hour, minute = text.split(":")
        return int(hour) * 60 + int(minute)
    return None


def _weekdays(value):
    """Working days as sorted weekday numbers, from a list or a "0,1,2,3" text.

    The book stores them as text; a snapshot may carry either. None when unusable.
    """
    if isinstance(value, str):
        parts = [part.strip() for part in value.replace(";", ",").split(",")]
    elif isinstance(value, (list, tuple)):
        parts = [str(part).strip() for part in value]
    else:
        return None
    days = []
    for part in parts:
        if not part:
            continue
        number = _whole(part, -1)
        if not 0 <= number <= 6:
            return None
        days.append(number)
    return sorted(set(days)) or None


def _score(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number:                     # NaN
        return 0.0
    return min(1.0, max(0.0, number))


def _merge_prompt(local: dict) -> str:
    parts = []
    for key, one, many in (("people", "person", "people"), ("events", "punch", "punches"),
                           ("corrections", "corrected day", "corrected days"),
                           ("holidays", "holiday", "holidays")):
        count = int(local.get(key) or 0)
        if count:
            parts.append(f"{count} {one if count == 1 else many}")
    held = ", ".join(parts) or "entries"
    return (f"This book already holds {held}. Restoring merges the Cloudflare copy into it: "
            f"missing people, punches, corrections and holidays are added and nothing local is "
            f"removed. Type :restore confirm to go ahead.")


def read_snapshot(doc) -> dict:
    """Validate a backup document and return only the parts restore will use.

    Raises SnapshotError when the document as a whole cannot be applied. Rows that are
    merely unusable are dropped here and counted in `skipped`, so one damaged punch
    cannot stop a recovery of everything else.
    """
    if not isinstance(doc, dict) or not doc:
        raise SnapshotError("The Cloudflare copy is not a snapshot document.")
    device = _clean(doc.get("_id"), 64)
    if not device:
        raise SnapshotError("The Cloudflare snapshot has no device id, so its punches cannot be found.")
    if doc.get("schema") is not None:
        version = _whole(doc.get("schema"), -1)
        if version < 0:
            raise SnapshotError(f"The Cloudflare snapshot's schema is unreadable: {doc.get('schema')!r}.")
        if version > SCHEMA:
            raise SnapshotError(f"The Cloudflare snapshot was written by a newer Klim (schema {version}); "
                                f"this build reads up to {SCHEMA}.")
    for key, kind, name in (("people", list, "list"), ("corrections", list, "list"),
                            ("roles", dict, "object"), ("holidays", dict, "object"),
                            ("settings", dict, "object")):
        value = doc.get(key)
        if value is not None and not isinstance(value, kind):
            raise SnapshotError(f"The Cloudflare snapshot's {key} is a {type(value).__name__}, "
                                f"not a {name}.")

    skipped = {"people": 0, "corrections": 0, "holidays": 0, "roles": 0, "settings": 0}
    people = []
    for entry in doc.get("people") or []:
        if not isinstance(entry, dict):
            skipped["people"] += 1
            continue
        code = _clean(entry.get("code"), 64)
        if not code:
            skipped["people"] += 1
            continue
        people.append({"ref": entry.get("id"), "code": code,
                       "label": _clean(entry.get("label") or entry.get("name"), 120) or code,
                       "department": _clean(entry.get("department"), 80),
                       "notes": _clean(entry.get("notes"), 500),
                       "alert": bool(entry.get("alert")),
                       "created": _ts(entry.get("created")) or 0.0,
                       "first_seen": _ts(entry.get("first_seen")) or 0.0,
                       "last_seen": _ts(entry.get("last_seen")) or 0.0})

    roles = {}
    for feed, role in (doc.get("roles") or {}).items():
        number = _whole(feed, None)
        role = _clean(role, 12).lower()
        if number is None or number < 0 or role not in RESTORE_ROLES:
            skipped["roles"] += 1
            continue
        roles[number] = role

    holidays = {}
    for day, name in (doc.get("holidays") or {}).items():
        key = _clean(day, 10)
        if not DAY_RE.match(key):
            skipped["holidays"] += 1
            continue
        holidays[key] = _clean(name, 60) or "Holiday"

    settings = None
    raw = doc.get("settings")
    if isinstance(raw, dict) and raw:
        start, end = _minutes(raw.get("start")), _minutes(raw.get("end"))
        days = _weekdays(raw.get("days"))
        if start is not None and end is not None and start < end and days:
            settings = {**raw, "start": start, "end": end}
        else:
            skipped["settings"] += 1

    corrections = []
    for entry in doc.get("corrections") or []:
        if not isinstance(entry, dict):
            skipped["corrections"] += 1
            continue
        day = _clean(entry.get("day"), 10)
        code = _clean(entry.get("code"), 64)
        ref = code or entry.get("person")
        if not DAY_RE.match(day) or ref in (None, ""):
            skipped["corrections"] += 1
            continue
        corrections.append({"ref": ref, "day": day,
                            "leave": _clean(entry.get("leave"), 20),
                            "note": _clean(entry.get("note"), 200),
                            "in_at": _ts(entry.get("in_at")),
                            "out_at": _ts(entry.get("out_at")),
                            "updated": _ts(entry.get("updated"))})

    return {"device": device, "taken_at": _clean(doc.get("taken_at"), 40), "people": people,
            "roles": roles, "holidays": holidays, "corrections": corrections,
            "settings": settings, "skipped": skipped}


def read_events(rows) -> tuple[list, int]:
    """Validated punch rows, oldest first, plus how many were unusable."""
    events, skipped = [], 0
    for row in rows or []:
        if not isinstance(row, dict):
            skipped += 1
            continue
        kind = _clean(row.get("kind"), 8).lower()
        at = _ts(row.get("at"))
        ref = _clean(row.get("code"), 64) or row.get("person")
        if kind not in EVENT_KINDS or at is None or ref in (None, ""):
            skipped += 1
            continue
        events.append({"ref": ref, "kind": kind, "at": at, "feed": _whole(row.get("feed"), 0, 0),
                       "source": _clean(row.get("source"), 80), "score": _score(row.get("score")),
                       "auto": bool(row.get("auto"))})
    events.sort(key=lambda event: event["at"])
    return events, skipped



class Writer:
    """The only place Cloudflare is touched. A stand-in can be injected in tests."""

    def __init__(self, token: str, account: str, database: str = "", timeout_ms: int | None = None,
                 base: str = API_BASE):
        self.token = str(token or "").strip()
        self.account = str(account or "").strip()
        self.database = str(database or "").strip() or DEFAULT_DB
        self.timeout_ms = _timeout_ms() if timeout_ms is None else int(timeout_ms)
        self.base = str(base or API_BASE).rstrip("/")
        self._id = ""
        self._ready = False

    # ------------------------------------------------------------- transport
    @property
    def database_id(self) -> str:
        if not self._id:
            self._id = self._resolve()
        return self._id

    def _call(self, method: str, path: str, body: dict | None = None):
        url = f"{self.base}/accounts/{urllib.parse.quote(self.account)}{path}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
            "Accept": "application/json", "User-Agent": "klim"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_ms / 1000.0) as response:
                raw = response.read()
        except urllib.error.HTTPError as e:
            raise CloudError(_api_error(e)) from None
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise CloudError(_net_error(e)) from None
        try:
            payload = json.loads(raw.decode("utf-8", "replace") or "{}")
        except ValueError:
            raise CloudError("Cloudflare returned a response Klim could not read.") from None
        if not isinstance(payload, dict) or payload.get("success") is False:
            errors = payload.get("errors") if isinstance(payload, dict) else None
            detail = str((errors or [{}])[0].get("message") or "").strip()
            raise CloudError(detail or "Cloudflare refused the request.")
        # Query and list return arrays; create returns one object. Callers keep both.
        return payload.get("result")

    def _query(self, sql: str, params: list | None = None) -> list:
        body = {"sql": sql}
        if params:
            body["params"] = params
        return self._checked(self._call("POST", f"/d1/database/{self.database_id}/query", body))

    def _batch(self, statements: list) -> list:
        return self._checked(self._call("POST", f"/d1/database/{self.database_id}/query", {"batch": statements}))

    @staticmethod
    def _checked(result) -> list:
        result = result if isinstance(result, list) else []
        for row in result:
            if isinstance(row, dict) and row.get("success") is False:
                raise CloudError(str(row.get("error") or "D1 rejected the statement.")[:260])
        return result

    # --------------------------------------------------------------- database
    def _resolve(self) -> str:
        name = self.database
        if _is_uuid(name):
            return name
        if not NAME_RE.match(name):
            raise CloudError(f"KLIM_D1_DATABASE must be a database name or id, not {name!r}.")
        listed = self._call("GET", f"/d1/database?name={urllib.parse.quote(name)}")
        listed = listed if isinstance(listed, list) else []
        for row in listed:
            if isinstance(row, dict) and str(row.get("name") or "") == name and row.get("uuid"):
                return str(row["uuid"])
        if listed and isinstance(listed[0], dict) and listed[0].get("uuid"):
            return str(listed[0]["uuid"])
        made = self._call("POST", "/d1/database", {"name": name})
        if not isinstance(made, dict):
            made = made[0] if made and isinstance(made[0], dict) else {}
        value = str(made.get("uuid") or "")
        if not value:
            raise CloudError(f"Cloudflare did not return an id for the new database {name!r}.")
        return value

    def _ensure_schema(self):
        if self._ready:
            return
        self._batch([{"sql": statement} for statement in SCHEMA_SQL])
        self._ready = True

    # ------------------------------------------------------------------ verbs
    def ping(self):
        self._query("SELECT 1 AS ok")

    def replace_snapshot(self, doc: dict):
        self._ensure_schema()
        self._query(SNAPSHOT_SQL, [str(doc.get("_id") or ""), _iso(doc.get("taken_at")),
                                   str(int(doc.get("schema") or SCHEMA)),
                                   json.dumps(doc, separators=(",", ":"), default=str)])

    @staticmethod
    def _rows(result) -> list:
        """The rows of the first statement: D1 answers one {success, results} per statement."""
        if not result:
            return []
        first = result[0]
        if isinstance(first, dict) and isinstance(first.get("results"), list):
            return [row for row in first["results"] if isinstance(row, dict)]
        return [row for row in result if isinstance(row, dict)]

    def fetch_snapshot(self, device: str | None = None) -> dict | None:
        """The newest backup document, as JSON. None when there is nothing to restore."""
        self._ensure_schema()
        if device:
            rows = self._rows(self._query(
                "SELECT doc FROM snapshots WHERE device=? ORDER BY taken_at DESC LIMIT 1", [device]))
        else:
            rows = self._rows(self._query(
                "SELECT doc FROM snapshots ORDER BY taken_at DESC LIMIT 1"))
        for row in rows:
            try:
                doc = json.loads(row.get("doc") or "{}")
            except ValueError:
                continue
            if isinstance(doc, dict) and doc:
                return doc
        return None

    def fetch_events(self, device: str) -> list:
        """Every punch the backup holds for this device, oldest first."""
        self._ensure_schema()
        return self._rows(self._query(
            "SELECT %s FROM events WHERE device=? ORDER BY event" % EVENT_COLUMNS, [device]))

    def upsert_events(self, docs: list) -> int:
        if not docs:
            return 0
        self._ensure_schema()
        statements = []
        for start in range(0, len(docs), ROWS_PER_INSERT):
            chunk = docs[start:start + ROWS_PER_INSERT]
            values = ", ".join("(?,?,?,?,?,?,?,?,?,?,?,?)" for _ in chunk)
            params = []
            for d in chunk:
                params.extend([str(d.get("_id") or ""), str(d.get("device") or ""), _int_param(d.get("event")),
                               _int_param(d.get("person")), str(d.get("name") or ""), str(d.get("code") or ""),
                               str(d.get("kind") or ""), _iso(d.get("at")), _int_param(d.get("feed")),
                               str(d.get("source") or ""), _float_param(d.get("score")),
                               1 if d.get("auto") else 0])
            statements.append({"sql": f"INSERT INTO events ({EVENT_COLUMNS}) VALUES {values}{EVENT_UPSERT}",
                               "params": params})
        self._batch(statements)
        return len(docs)

    def close(self):
        self._id = ""
        self._ready = False


class CloudBackup:
    """Mirrors the book to Cloudflare D1. Never raises out of `sync`: it reports."""

    def __init__(self, memory, writer: Writer | None = None, token: str | None = None,
                 account: str | None = None):
        self.memory = memory
        self._writer = writer
        self._token = _env(*TOKEN_VARS) if token is None else str(token or "").strip()
        self._account = _env(*ACCOUNT_VARS) if account is None else str(account or "").strip()
        self._lock = threading.Lock()
        self._state = self._load_state()
        self._pending = None
        self._own = None

    # ---------------------------------------------------------------- config
    @property
    def configured(self) -> bool:
        return self._writer is not None or bool(self._token and self._account)

    def device(self) -> str:
        value = str(self._state.get("device") or self._meta_get("device_id") or "").strip()
        if not value:
            value = uuid.uuid4().hex[:12]
            self._meta_set("device_id", value)
        if self._state.get("device") != value:
            self._state = {**self._state, "device": value}
        return value

    def _meta_get(self, key: str):
        with self.memory._lock:
            row = self.memory.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def _meta_set(self, key: str, value: str):
        with self.memory._lock:
            self.memory.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, str(value)))

    def _load_state(self) -> dict:
        try:
            raw = self._meta_get("cloud_sync")
            data = json.loads(raw or "{}")
        except (TypeError, ValueError, sqlite3.Error):
            data = {}
        return data if isinstance(data, dict) else {}

    def _save_state(self):
        self._meta_set("cloud_sync", json.dumps(self._state, separators=(",", ":"), sort_keys=True))

    # ------------------------------------------------------------------ view
    def pending(self) -> int:
        if not self.configured:
            return 0
        now = time.monotonic()
        if self._pending and now - self._pending[0] < 1.0:
            return self._pending[1]
        last = int(self._state.get("last_event_id") or 0)
        try:
            with self.memory._lock:
                where = _live("WHERE id > ?", self.memory.db)
                row = self.memory.db.execute(f"SELECT COUNT(*) FROM attendance_events {where}",
                                             (last,)).fetchone()
            count = int(row[0] or 0)
        except sqlite3.Error:
            count = 0
        self._pending = (now, count)
        return count

    def status(self) -> dict:
        last = float(self._state.get("last_ok") or 0.0)
        return {"configured": self.configured, "device": str(self._state.get("device") or ""),
                "last_ok": last, "last_error": str(self._state.get("last_error") or ""),
                "people": int(self._state.get("people") or 0), "events": int(self._state.get("events") or 0),
                "pending": self.pending(), "label": _ago(time.time() - last) if last else "never"}

    # ------------------------------------------------------------- the sync
    def sync(self, now: float | None = None) -> dict:
        now = time.time() if now is None else float(now)
        if not self.configured:
            return self._failed("Cloud backup is off. Set KLIM_CLOUDFLARE_TOKEN and KLIM_CLOUDFLARE_ACCOUNT to a "
                                "Cloudflare API token and account id, then restart Klim.", now)
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "configured": True, "seconds": 0.0,
                    "error": "A backup is already running."}
        started = time.time()
        try:
            if self._writer is None and self._own is None:
                self._own = Writer(self._token, self._account, _env("KLIM_D1_DATABASE"), _timeout_ms())
            writer = self._writer or self._own
            writer.ping()
            snap = self.snapshot(now)
            pushed = 0
            while True:
                batch = self._next_events(snap["_id"], EVENT_BATCH)
                if not batch:
                    break
                writer.upsert_events([doc for _, doc in batch])
                pushed += len(batch)
                # Advance only once the batch is on the server, so a dropped link repeats, never skips.
                self._state = {**self._state, "last_event_id": batch[-1][0]}
                self._save_state()
            # The snapshot is the commit marker: it goes last, after the events it counts.
            writer.replace_snapshot(snap)
            counts = snap["counts"]
            self._state = {**self._state, "last_ok": now, "last_failed": 0.0, "last_error": "",
                           "people": counts["people"], "events": counts["events"], "pushed": pushed}
            self._save_state()
            self._pending = None
            return {"ok": True, "device": snap["_id"], "people": counts["people"], "events": counts["events"],
                    "pushed": pushed, "seconds": round(time.time() - started, 2), "configured": True}
        except Exception as e:
            return self._failed(_message(e), now, started)
        finally:
            self._lock.release()

    def _failed(self, message: str, now: float, started: float | None = None) -> dict:
        self._state = {**self._state, "last_error": message, "last_failed": now}
        try:
            self._save_state()
        except Exception:
            pass
        return {"ok": False, "error": message, "configured": self.configured,
                "seconds": round(time.time() - (started or now), 2)}

    # -------------------------------------------------------------- restore
    def local_totals(self) -> dict:
        """What this book already holds, for deciding whether a restore is a merge."""
        totals = {"people": 0, "events": 0, "corrections": 0, "holidays": 0, "roles": 0, "settings": 0}
        with self.memory._lock:
            db = self.memory.db
            for key, table in (("people", "persons"), ("events", "attendance_events"),
                               ("corrections", "attendance_days"), ("holidays", "attendance_holidays"),
                               ("roles", "attendance_roles"), ("settings", "attendance_settings")):
                if _has_table(db, table):
                    totals[key] = int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] or 0)
        return totals

    def restore(self, now: float | None = None, confirm: bool = False) -> dict:
        """Pull the Cloudflare copy back into this book.

        The merge direction matters: the local book wins. Restoring is for a fresh or
        damaged install, so it fills what is missing and never deletes or overwrites what
        this machine already has. Because that is true, a book that already holds
        attendance is only merged when the caller confirms it. Faces are not restored -
        the backup never carried them - so restored people have to be re-learned here.
        """
        now = time.time() if now is None else float(now)
        if not self.configured:
            return {"ok": False, "error": "Cloud backup is off. Set KLIM_CLOUDFLARE_TOKEN and "
                              "KLIM_CLOUDFLARE_ACCOUNT to restore from it.", "configured": False,
                    "seconds": 0.0}
        local = self.local_totals()
        if not confirm and any(local[key] for key in ("people", "events", "corrections", "holidays")):
            return {"ok": False, "needs_confirmation": True, "local": local, "configured": True,
                    "seconds": 0.0, "error": _merge_prompt(local)}
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "configured": True, "seconds": 0.0,
                    "error": "A backup is already running."}
        started = time.time()
        try:
            if self._writer is None and self._own is None:
                self._own = Writer(self._token, self._account, _env("KLIM_D1_DATABASE"), _timeout_ms())
            writer = self._writer or self._own
            writer.ping()
            doc = writer.fetch_snapshot()
            if not doc:
                return {"ok": False, "error": "There is no Cloudflare backup to restore yet.",
                        "configured": True, "seconds": round(time.time() - started, 2)}
            snapshot = read_snapshot(doc)
            events, events_skipped = read_events(writer.fetch_events(snapshot["device"]))
            counts = self._apply_restore(snapshot, events)
            counts["events_skipped"] += events_skipped
            counts.update({"ok": True, "restored": True, "configured": True,
                           "seconds": round(time.time() - started, 2), "local": local,
                           "taken_at": snapshot["taken_at"],
                           "faces": "none restored - faces have to be re-learned on this PC"})
            return counts
        except Exception as e:
            message = _message(e)
            if not isinstance(e, SnapshotError):
                message = (message + " Nothing in this book was changed.")[:260]
            return {"ok": False, "error": message, "configured": True, "unchanged": True,
                    "seconds": round(time.time() - started, 2)}
        finally:
            self._lock.release()

    def _apply_restore(self, doc: dict, events: list) -> dict:
        """Write a validated snapshot in one transaction: all of it lands, or none of it.

        The connection runs in autocommit, so the transaction is opened explicitly; a
        failure anywhere in the merge rolls the whole thing back and the local book is
        exactly as it was.
        """
        db = self.memory.db
        skipped = doc["skipped"]
        counts = {"people": 0, "people_reused": 0, "people_skipped": skipped["people"],
                  "events": 0, "events_skipped": 0,
                  "corrections": 0, "corrections_skipped": skipped["corrections"],
                  "holidays": 0, "holidays_skipped": skipped["holidays"],
                  "roles": 0, "roles_skipped": skipped["roles"],
                  "settings": False, "settings_skipped": skipped["settings"]}
        with self.memory._lock:
            already = bool(db.in_transaction)
            db.execute("SAVEPOINT klim_restore" if already else "BEGIN IMMEDIATE")
            try:
                self._fill_from_snapshot(db, doc, events, counts)
                db.execute("RELEASE klim_restore" if already else "COMMIT")
            except BaseException:
                try:
                    db.execute("ROLLBACK TO klim_restore" if already else "ROLLBACK")
                    if already:
                        db.execute("RELEASE klim_restore")
                except sqlite3.Error:
                    pass
                raise
        return counts

    def _fill_from_snapshot(self, db, doc: dict, events: list, counts: dict):
        """The merge itself. Runs inside the caller's transaction."""
        by_code = {}

        def remember(ref, local: int) -> int:
            if ref not in (None, ""):
                by_code[_clean(ref, 64)] = local
            return local

        # people by employee code: an existing person keeps their local id.
        for person in doc["people"]:
            code = person["code"]
            row = db.execute("SELECT id FROM persons WHERE emp_code=?", (code,)).fetchone()
            if row:
                by_code[code] = remember(person["ref"], int(row[0]))
                counts["people_reused"] += 1
                continue
            cursor = db.execute(
                "INSERT INTO persons(label, created, first_seen, last_seen, emp_code, department, "
                "notes, alert) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (person["label"], person["created"], person["first_seen"], person["last_seen"],
                 code, person["department"], person["notes"], 1 if person["alert"] else 0))
            by_code[code] = remember(person["ref"], int(cursor.lastrowid))
            counts["people"] += 1

        def local_id(ref):
            if ref is None:
                return None
            key = _clean(ref, 64)
            if key in by_code:
                return by_code[key]
            return by_code.get(int(key)) if key.lstrip("-").isdigit() else None

        # shift policy only when this book has none of its own
        if doc["settings"]:
            has = db.execute("SELECT 1 FROM attendance_settings WHERE key='shift'").fetchone()
            if not has:
                db.execute("INSERT OR REPLACE INTO attendance_settings(key, value) VALUES('shift', ?)",
                           (json.dumps(doc["settings"], separators=(",", ":"), sort_keys=True),))
                counts["settings"] = True

        for feed, role in doc["roles"].items():
            db.execute("INSERT OR IGNORE INTO attendance_roles(feed_id, role) VALUES(?, ?)", (feed, role))
            counts["roles"] += 1

        for day, name in doc["holidays"].items():
            db.execute("INSERT OR IGNORE INTO attendance_holidays(day, name) VALUES(?, ?)", (day, name))
            counts["holidays"] += 1

        for entry in doc["corrections"]:
            pid = local_id(entry["ref"])
            if pid is None:
                counts["corrections_skipped"] += 1
                continue
            existing = db.execute("SELECT updated FROM attendance_days WHERE person_id=? AND day=?",
                                  (pid, entry["day"])).fetchone()
            incoming = entry["updated"]
            if existing and incoming is not None and float(existing[0] or 0) > incoming:
                continue            # this machine's correction is newer
            db.execute("INSERT OR REPLACE INTO attendance_days(person_id, day, leave, note, in_at, "
                       "out_at, updated) VALUES(?, ?, ?, ?, ?, ?, ?)",
                       (pid, entry["day"], entry["leave"], entry["note"], entry["in_at"],
                        entry["out_at"], incoming or 0.0))
            counts["corrections"] += 1

        for event in events:
            pid = local_id(event["ref"])
            if pid is None:
                counts["events_skipped"] += 1
                continue
            dup = db.execute("SELECT 1 FROM attendance_events WHERE person_id=? AND kind=? "
                             "AND feed_id=? AND ABS(at - ?) < 1.0",
                             (pid, event["kind"], event["feed"], event["at"])).fetchone()
            if dup:
                counts["events_skipped"] += 1
                continue
            db.execute("INSERT INTO attendance_events(person_id, kind, at, feed_id, source, score, auto) "
                       "VALUES(?, ?, ?, ?, ?, ?, ?)",
                       (pid, event["kind"], event["at"], event["feed"], event["source"],
                        event["score"], 1 if event["auto"] else 0))
            counts["events"] += 1

    def _next_events(self, device: str, limit: int) -> list:
        last = int(self._state.get("last_event_id") or 0)
        with self.memory._lock:
            db = self.memory.db
            if not _has_table(db, "attendance_events"):
                return []
            where = _live("WHERE a.id > ?", db, "a.")
            rows = db.execute(f"""
                SELECT a.id, a.person_id, COALESCE(p.label, ''), COALESCE(p.emp_code, ''), a.kind, a.at,
                       a.feed_id, COALESCE(a.source, ''), COALESCE(a.score, 0), COALESCE(a.auto, 0)
                FROM attendance_events a LEFT JOIN persons p ON p.id = a.person_id
                {where} ORDER BY a.id LIMIT ?""", (last, int(limit))).fetchall()
        return [(int(r[0]), {
            "_id": f"{device}:{int(r[0])}", "device": device, "event": int(r[0]), "person": r[1],
            "name": r[2] or "", "code": r[3] or "", "kind": r[4], "at": _utc(r[5]),
            "feed": r[6], "source": r[7] or "", "score": round(float(r[8] or 0), 3), "auto": bool(r[9]),
        }) for r in rows]

    # ------------------------------------------------------------- snapshot
    def snapshot(self, now: float | None = None) -> dict:
        now = time.time() if now is None else float(now)
        device = self.device()
        with self.memory._lock:
            db = self.memory.db
            has = lambda name: _has_table(db, name)
            people = []
            if has("persons"):
                rows = db.execute("""
                    SELECT p.id, COALESCE(p.label, ''), COALESCE(p.emp_code, ''), COALESCE(p.department, ''),
                           COALESCE(p.notes, ''), COALESCE(p.alert, 0), p.created, p.first_seen, p.last_seen,
                           COALESCE(s.n, 0), COALESCE(e.n, 0)
                    FROM persons p
                    LEFT JOIN (SELECT person_id, COUNT(*) n FROM sightings GROUP BY person_id) s ON s.person_id = p.id
                    LEFT JOIN (SELECT person_id, COUNT(*) n FROM exemplars GROUP BY person_id) e ON e.person_id = p.id
                    WHERE COALESCE(p.emp_code, '') <> ''
                    ORDER BY p.emp_code""").fetchall()
                people = [{"id": r[0], "name": r[1] or r[2], "label": r[1] or "", "code": r[2],
                           "department": r[3] or "", "notes": r[4] or "", "alert": bool(r[5]),
                           "created": _utc(r[6]) if r[6] else None, "first_seen": _utc(r[7]) if r[7] else None,
                           "last_seen": _utc(r[8]) if r[8] else None,
                           "sightings": int(r[9] or 0), "views": int(r[10] or 0)} for r in rows]
            settings = None
            if has("attendance_settings"):
                row = db.execute("SELECT value FROM attendance_settings WHERE key='shift'").fetchone()
                if row:
                    try:
                        parsed = json.loads(row[0])
                        settings = parsed if isinstance(parsed, dict) else None
                    except (TypeError, ValueError):
                        settings = None
            roles = {}
            if has("attendance_roles"):
                roles = {str(r[0]): r[1] for r in db.execute("SELECT feed_id, role FROM attendance_roles")}
            holidays = {}
            if has("attendance_holidays"):
                holidays = {r[0]: r[1] or "Holiday" for r in db.execute("SELECT day, name FROM attendance_holidays")}
            corrections = []
            if has("attendance_days"):
                corrections = [{"person": r[0], "code": r[1] or "", "day": r[2], "leave": r[3] or "",
                                "note": r[4] or "", "in_at": _utc(r[5]) if r[5] else None,
                                "out_at": _utc(r[6]) if r[6] else None, "updated": _utc(r[7]) if r[7] else None}
                               for r in db.execute("""
                                   SELECT d.person_id, COALESCE(p.emp_code, ''), d.day, COALESCE(d.leave, ''),
                                          COALESCE(d.note, ''), d.in_at, d.out_at, d.updated
                                   FROM attendance_days d LEFT JOIN persons p ON p.id = d.person_id
                                   ORDER BY d.day, d.person_id""")]
            audit = []
            if has("attendance_audit"):
                audit = [{"at": _utc(r[0]), "action": r[1], "detail": r[2] or ""}
                         for r in db.execute("SELECT at, action, detail FROM attendance_audit "
                                             "ORDER BY id DESC LIMIT ?", (AUDIT_KEEP,))]
            events = 0
            if has("attendance_events"):
                events = int(db.execute("SELECT COUNT(*) FROM attendance_events").fetchone()[0])
            recogniser = ""
            row = db.execute("SELECT value FROM meta WHERE key='embed_model'").fetchone()
            if row:
                recogniser = row[0] or ""
        return {"_id": device, "schema": SCHEMA, "app": "klim", "taken_at": _utc(now),
                "device": {"id": device, "host": socket.gethostname()[:60], "platform": sys.platform},
                "recogniser": recogniser,
                "counts": {"people": len(people), "events": events, "corrections": len(corrections),
                           "holidays": len(holidays)},
                "people": people, "settings": settings, "roles": roles, "holidays": holidays,
                "corrections": corrections, "audit": audit,
                "last_event_id": int(self._state.get("last_event_id") or 0)}

    def close(self):
        for writer in (self._own, self._writer):
            if writer is not None:
                try:
                    writer.close()
                except Exception:
                    pass
        self._own = None
