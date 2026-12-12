"""Attendance: employees, a shift policy and the day book.

Klim's recognition engine already decides who is who. This module turns that
into attendance: an operator enrols an employee with a code, cameras given an
entry or exit role move the book, and a shift policy decides what the day means —
on time, late, early, absent, on leave or on a day off. An operator can correct a
broken punch, mark leave or a holiday, and the month can be read as a timesheet or
exported as CSV. A person left in after `auto_out` seconds without being seen is
closed out automatically, so a missed exit never leaves the site open.
"""
from __future__ import annotations

import base64
import calendar
import csv
import json
import re
import time
from pathlib import Path

ROLES = ("in", "out", "sight")
ROLE_NAME = {"in": "Entry", "out": "Exit", "sight": "Sighting only"}
DEFAULT_AUTO_OUT = 4 * 3600.0
DEFAULT_SHIFT_START = 9 * 60
DEFAULT_SHIFT_END = 17 * 60 + 30
DEFAULT_GRACE = 10
DEFAULT_DAYS = "0,1,2,3,4"
LEAVE_KINDS = ("leave", "sick")
STATUSES = ("present", "absent", "leave", "off", "extra", "pending")
MIN_SCORE = 0.40
MAX_CODE = 24
MAX_NAME = 48
MAX_DEPT = 40
MAX_NOTE = 120
# An observation older than this, compared with the person's last punch, is treated as a
# delayed frame: it is recorded in the audit trail, never applied to attendance state.
LATE_TOLERANCE_S = 2.0
# Entry and exit cameras on the same doorway see a person within a second of each other.
# An opposite-kind punch inside this window is the same moment seen twice, not a real
# change of state, so it is not booked.
MIN_FLIP_S = 2.0
MIN_REASON = 3


class AttendanceError(Exception):
    """Something the operator can fix: a bad code, a person with no face, a clash."""


def day_bounds(now: float | None = None) -> tuple[float, float]:
    day = _day_of(time.time() if now is None else now)
    return _midnight(day), _next_midnight(day)


def clock(t: float) -> str:
    return time.strftime("%H:%M", time.localtime(t))


def _clean(value: str | None, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _thumb(jpeg: bytes | None) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode() if jpeg else ""


def _parse_hm(text) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(text or ""))
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    return None if hh > 23 or mm > 59 else hh * 60 + mm


def _hm(minutes) -> str:
    return "%02d:%02d" % (int(minutes) // 60, int(minutes) % 60)


def _midnight(day: str) -> float:
    return time.mktime(time.strptime(day + " 00:00:00", "%Y-%m-%d %H:%M:%S"))


def _next_midnight(day: str) -> float:
    """Start of the following local day, so a 23- or 25-hour DST day stays whole."""
    st = time.strptime(str(day), "%Y-%m-%d")
    return time.mktime((st.tm_year, st.tm_mon, st.tm_mday + 1, 0, 0, 0, 0, 0, -1))


def _csv_safe(value) -> str:
    """Keep a spreadsheet from treating a name or note as a formula."""
    text = str(value or "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _day_of(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _clean_day(day) -> str:
    text = str(day or "").strip()
    try:
        time.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise AttendanceError("Dates must look like 2026-11-25.")
    return text


def _clean_month(month) -> tuple[int, int]:
    text = str(month or "").strip()
    try:
        parsed = time.strptime(text + "-01", "%Y-%m-%d")
    except ValueError:
        raise AttendanceError("Months must look like 2026-11.")
    return parsed.tm_year, parsed.tm_mon


def _parse_days(days) -> list[int]:
    parts = [p.strip() for p in str(days if isinstance(days, str) else ",".join(str(d) for d in days)).replace(";", ",").split(",")]
    picked = []
    for p in parts:
        if not p:
            continue
        if not p.isdigit() or not 0 <= int(p) <= 6:
            raise AttendanceError("Working days are weekday numbers 0 (Monday) to 6 (Sunday).")
        picked.append(int(p))
    return sorted(set(picked))


class Attendance:
    def __init__(self, memory, auto_out: float = DEFAULT_AUTO_OUT):
        self.memory = memory
        self.auto_out = max(600.0, float(auto_out))
        self._lock = memory._lock
        self.version = 0
        self._report_month = None
        self._report_person = None
        self._report_cache = (None, None)
        self._migrate()
        self._restore()

    # ---------------------------------------------------------------- schema
    def _migrate(self):
        with self._lock:
            db = self.memory.db
            cols = {r[1] for r in db.execute("PRAGMA table_info(persons)")}
            for col, ddl in (("emp_code", "TEXT DEFAULT ''"), ("department", "TEXT DEFAULT ''")):
                if col not in cols:
                    db.execute(f"ALTER TABLE persons ADD COLUMN {col} {ddl}")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS attendance_events(
                    id INTEGER PRIMARY KEY, person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE,
                    kind TEXT, at REAL, feed_id INTEGER, source TEXT DEFAULT '', score REAL DEFAULT 0,
                    auto INTEGER DEFAULT 0);
                CREATE INDEX IF NOT EXISTS ix_ae_person ON attendance_events(person_id, at);
                CREATE INDEX IF NOT EXISTS ix_ae_at ON attendance_events(at);
                CREATE TABLE IF NOT EXISTS attendance_roles(
                    feed_id INTEGER PRIMARY KEY, role TEXT DEFAULT 'sight');
                CREATE TABLE IF NOT EXISTS attendance_camera_roles(
                    camera TEXT PRIMARY KEY, role TEXT DEFAULT 'sight');
                CREATE UNIQUE INDEX IF NOT EXISTS ux_emp_code ON persons(emp_code) WHERE emp_code <> '';
                CREATE TABLE IF NOT EXISTS attendance_settings(
                    key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE IF NOT EXISTS attendance_holidays(
                    day TEXT PRIMARY KEY, name TEXT DEFAULT '');
                CREATE TABLE IF NOT EXISTS attendance_days(
                    person_id INTEGER REFERENCES persons(id) ON DELETE CASCADE, day TEXT,
                    leave TEXT DEFAULT '', note TEXT DEFAULT '', in_at REAL, out_at REAL, updated REAL DEFAULT 0,
                    PRIMARY KEY(person_id, day));
                CREATE TABLE IF NOT EXISTS attendance_audit(
                    id INTEGER PRIMARY KEY, at REAL, action TEXT, detail TEXT DEFAULT '');
            """)
            cols = {r[1] for r in db.execute("PRAGMA table_info(attendance_events)")}
            for col, ddl in (("manual", "INTEGER DEFAULT 0"), ("operator", "TEXT DEFAULT ''"),
                             ("reason", "TEXT DEFAULT ''"), ("superseded", "INTEGER DEFAULT 0"),
                             ("camera", "TEXT DEFAULT ''"), ("created", "REAL DEFAULT 0")):
                if col not in cols:
                    db.execute(f"ALTER TABLE attendance_events ADD COLUMN {col} {ddl}")
            cols = {r[1] for r in db.execute("PRAGMA table_info(attendance_audit)")}
            for col, ddl in (("operator", "TEXT DEFAULT ''"), ("reason", "TEXT DEFAULT ''")):
                if col not in cols:
                    db.execute(f"ALTER TABLE attendance_audit ADD COLUMN {col} {ddl}")
            db.execute("CREATE INDEX IF NOT EXISTS ix_ae_live ON attendance_events(person_id, at, id) "
                       "WHERE superseded=0")

    def _restore(self):
        raw = self._raw_settings()
        value = raw.get("auto_out")
        if isinstance(value, (int, float)):
            self.auto_out = max(1800.0, min(86400.0, float(value)))

    def _audit(self, action: str, detail: str = "", operator: str = "", reason: str = "", db=None):
        """Append to the audit trail. Callers that write other rows pass the same db/txn."""
        (db or self.memory.db).execute(
            "INSERT INTO attendance_audit(at, action, detail, operator, reason) VALUES(?,?,?,?,?)",
            (time.time(), action, detail[:400], _clean(operator, MAX_NAME), _clean(reason, MAX_NOTE)))

    # ------------------------------------------------------------------ roles
    def role(self, feed_id: int) -> str:
        with self._lock:
            r = self.memory.db.execute("SELECT role FROM attendance_roles WHERE feed_id=?", (int(feed_id),)).fetchone()
        return r[0] if r and r[0] in ROLES else "sight"

    def role_for(self, feed_id: int, camera: str = "") -> str:
        """The role for a feed, preferring the camera's name over its session id.

        Feed ids are handed out in the order cameras connect, so they can move between
        restarts. A camera name (the source label) survives that, and wins when it has
        a role of its own.
        """
        name = str(camera or "").strip()
        if name:
            with self._lock:
                r = self.memory.db.execute("SELECT role FROM attendance_camera_roles WHERE camera=?",
                                           (name,)).fetchone()
            if r and r[0] in ROLES:
                return r[0]
        return self.role(feed_id)

    def roles(self) -> dict:
        with self._lock:
            rows = self.memory.db.execute("SELECT feed_id, role FROM attendance_roles").fetchall()
        return {int(fid): (role if role in ROLES else "sight") for fid, role in rows}

    def set_role(self, feed_id: int, role: str, operator: str = "", camera: str = "") -> str:
        role = str(role or "").strip().lower()
        if role not in ROLES:
            raise AttendanceError(f"unknown camera role {role!r}")
        fid, name = int(feed_id), _clean(camera, 80)
        with self.memory.transaction() as db:
            row = db.execute("SELECT role FROM attendance_roles WHERE feed_id=?", (fid,)).fetchone()
            old = row[0] if row else "sight"
            db.execute("INSERT INTO attendance_roles(feed_id, role) VALUES(?,?)"
                       "ON CONFLICT(feed_id) DO UPDATE SET role=excluded.role", (fid, role))
            if name:
                db.execute("INSERT INTO attendance_camera_roles(camera, role) VALUES(?,?)"
                           "ON CONFLICT(camera) DO UPDATE SET role=excluded.role", (name, role))
            if old != role:
                where = f"FEED-{fid:02d}" + (f" ({name})" if name else "")
                self._audit("role-changed", f"{where} {old} -> {role}", operator, db)
        self.version += 1
        return role

    def first_run_entry(self, feed_ids) -> int | None:
        """Make the first camera the entry door on a book that has no roles at all.

        Only for a fresh book: once any role row exists (entry, exit or even an
        explicit sighting) the operator has spoken, so nothing is touched. Returns
        the feed id it set, or None when it left the roles alone."""
        ids = sorted({int(f) for f in feed_ids or ()})
        if not ids or self.roles():
            return None
        self.set_role(ids[0], "in")
        return ids[0]

    # -------------------------------------------------------------- employees
    def employ(self, person_id: int) -> str:
        with self._lock:
            r = self.memory.db.execute("SELECT emp_code FROM persons WHERE id=?", (int(person_id),)).fetchone()
        return r[0] if r and r[0] else ""

    def _emp_rows(self):
        with self._lock:
            return self.memory.db.execute("""
                SELECT p.id, p.label, p.first_seen, p.last_seen, p.emp_code, p.department,
                       COALESCE(s.n, 0), COALESCE(e.n, 0), le.kind, le.at
                FROM persons p
                LEFT JOIN (SELECT person_id, COUNT(*) n FROM sightings GROUP BY person_id) s ON s.person_id = p.id
                LEFT JOIN (SELECT person_id, COUNT(*) n FROM exemplars GROUP BY person_id) e ON e.person_id = p.id
                LEFT JOIN attendance_events le ON le.id =
                    (SELECT a.id FROM attendance_events a WHERE a.person_id = p.id AND a.superseded = 0
                     ORDER BY a.at DESC, a.id DESC LIMIT 1)
                WHERE p.emp_code <> '' ORDER BY p.emp_code""").fetchall()

    def _last_event(self, pid: int):
        """The newest live punch. Superseded rows are history, not state."""
        with self._lock:
            return self.memory.db.execute("SELECT kind, at, feed_id, auto FROM attendance_events "
                                          "WHERE person_id=? AND superseded=0 "
                                          "ORDER BY at DESC, id DESC LIMIT 1", (int(pid),)).fetchone()

    def employees(self) -> list[dict]:
        out = []
        for pid, label, first_seen, last_seen, code, dept, sightings, views, kind, last_at in self._emp_rows():
            since = last_at if kind == "in" else None
            out.append({"id": pid, "name": label or code, "label": label or "", "code": code,
                        "department": dept or "", "first_seen": first_seen or 0, "last_seen": last_seen or 0,
                        "sightings": sightings, "views": views, "on_site": bool(since), "since": since})
        return out

    def candidates(self, limit: int = 40) -> list[dict]:
        with self._lock:
            rows = self.memory.db.execute("""
                SELECT p.id, p.label, COALESCE(e.n, 0), COALESCE(s.n, 0), p.last_seen, p.thumb
                FROM persons p
                LEFT JOIN (SELECT person_id, COUNT(*) n FROM exemplars GROUP BY person_id) e ON e.person_id = p.id
                LEFT JOIN (SELECT person_id, COUNT(*) n FROM sightings GROUP BY person_id) s ON s.person_id = p.id
                WHERE p.emp_code = '' AND e.n > 0 ORDER BY p.last_seen DESC LIMIT ?""", (int(limit),)).fetchall()
        return [{"id": pid, "name": label or f"P-{pid:04d}", "label": label or "", "code": f"P-{pid:04d}",
                 "views": views, "sightings": sightings, "last_seen": last_seen or 0,
                 "thumb": _thumb(self.memory.thumb(pid) if thumb else None)} for pid, label, views, sightings, last_seen, thumb in rows]

    def enrol(self, person_id: int, name: str, code: str, department: str = "") -> dict:
        person_id = int(person_id)
        name, code, department = _clean(name, MAX_NAME), _clean(code, MAX_CODE), _clean(department, MAX_DEPT)
        if not code:
            raise AttendanceError("An employee code is required.")
        if not name:
            raise AttendanceError("A name is required.")
        with self._lock:
            row = self.memory.db.execute("SELECT label FROM persons WHERE id=?", (person_id,)).fetchone()
            if row is None:
                raise AttendanceError("That person is not in Klim's memory.")
            views = self.memory.db.execute("SELECT COUNT(*) FROM exemplars WHERE person_id=?", (person_id,)).fetchone()[0]
            if views <= 0:
                raise AttendanceError("That profile has no learned face yet. Let Klim see them first.")
            clash = self.memory.db.execute("SELECT id FROM persons WHERE emp_code=? AND id<>?",
                                           (code, person_id)).fetchone()
            if clash is not None:
                raise AttendanceError(f"Employee code {code} is already used by P-{clash[0]:04d}.")
            self.memory.db.execute("UPDATE persons SET label=?, emp_code=?, department=? WHERE id=?",
                                   (name, code, department, person_id))
            self.memory.version += 1
        self.version += 1
        return {"id": person_id, "name": name, "code": code, "department": department}

    def unenrol(self, person_id: int) -> None:
        with self._lock:
            self.memory.db.execute("UPDATE persons SET emp_code='', department='' WHERE id=?", (int(person_id),))
            self.memory.version += 1
        self.version += 1

    # --------------------------------------------------------------- settings
    def _raw_settings(self) -> dict:
        with self._lock:
            row = self.memory.db.execute("SELECT value FROM attendance_settings WHERE key='shift'").fetchone()
        if not row:
            return {}
        try:
            raw = json.loads(row[0])
        except (TypeError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def settings(self) -> dict:
        raw = self._raw_settings()

        def number(key, default):
            value = raw.get(key)
            return int(value) if isinstance(value, (int, float)) else default

        start, end = number("start", DEFAULT_SHIFT_START), number("end", DEFAULT_SHIFT_END)
        if not 0 <= start < end <= 24 * 60:
            start, end = DEFAULT_SHIFT_START, DEFAULT_SHIFT_END
        try:
            days = _parse_days(raw.get("days", DEFAULT_DAYS)) if raw.get("days") else _parse_days(DEFAULT_DAYS)
        except AttendanceError:
            days = _parse_days(DEFAULT_DAYS)
        if not days:
            days = _parse_days(DEFAULT_DAYS)
        auto = raw.get("auto_out")
        auto_out = float(auto) if isinstance(auto, (int, float)) else self.auto_out
        return {"start": start, "end": end, "grace": min(180, max(0, number("grace", DEFAULT_GRACE))),
                "days": days, "auto_out": max(1800.0, min(86400.0, auto_out)),
                "start_text": _hm(start), "end_text": _hm(end),
                "shift_hours": round((end - start) / 60.0, 2)}

    def save_settings(self, start, end, grace, days, auto_out) -> dict:
        start_min, end_min = _parse_hm(start), _parse_hm(end)
        if start_min is None or end_min is None:
            raise AttendanceError("Shift times must look like 09:00 and 17:30.")
        if end_min <= start_min:
            raise AttendanceError("The shift must end after it starts.")
        try:
            grace_min = int(grace)
        except (TypeError, ValueError):
            raise AttendanceError("Grace must be a whole number of minutes.")
        if not 0 <= grace_min <= 180:
            raise AttendanceError("Grace must be between 0 and 180 minutes.")
        try:
            auto_sec = float(auto_out) * 3600.0
        except (TypeError, ValueError):
            raise AttendanceError("Auto check-out must be a number of hours.")
        if not 1800.0 <= auto_sec <= 86400.0:
            raise AttendanceError("Auto check-out must be between 0.5 and 24 hours.")
        picked = _parse_days(days)
        if not picked:
            raise AttendanceError("Pick at least one working day.")
        blob = json.dumps({"start": start_min, "end": end_min, "grace": grace_min,
                           "days": ",".join(str(d) for d in picked), "auto_out": auto_sec})
        with self._lock:
            self.memory.db.execute("INSERT INTO attendance_settings(key, value) VALUES('shift', ?) "
                                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (blob,))
            self.memory.db.execute("INSERT INTO attendance_audit(at, action, detail) VALUES(?,?,?)",
                                   (time.time(), "settings", blob))
        self.auto_out = auto_sec
        self.version += 1
        return self.settings()

    # ---------------------------------------------------------- holidays/leave
    def holidays(self, first: str, last: str) -> dict:
        with self._lock:
            rows = self.memory.db.execute("SELECT day, name FROM attendance_holidays WHERE day BETWEEN ? AND ?",
                                          (first, last)).fetchall()
        return {r[0]: (r[1] or "Holiday") for r in rows}

    def set_holiday(self, day, name: str = "") -> dict:
        day = _clean_day(day)
        with self._lock:
            self.memory.db.execute("INSERT INTO attendance_holidays(day, name) VALUES(?,?) "
                                   "ON CONFLICT(day) DO UPDATE SET name=excluded.name",
                                   (day, _clean(name, 60) or "Holiday"))
            self.memory.db.execute("INSERT INTO attendance_audit(at, action, detail) VALUES(?,?,?)",
                                   (time.time(), "holiday", day))
        self.version += 1
        return {"day": day}

    def clear_holiday(self, day) -> dict:
        day = _clean_day(day)
        with self._lock:
            self.memory.db.execute("DELETE FROM attendance_holidays WHERE day=?", (day,))
            self.memory.db.execute("INSERT INTO attendance_audit(at, action, detail) VALUES(?,?,?)",
                                   (time.time(), "holiday-cleared", day))
        self.version += 1
        return {"day": day}

    def day_override(self, pid: int, day: str) -> dict | None:
        with self._lock:
            row = self.memory.db.execute("SELECT leave, note, in_at, out_at FROM attendance_days "
                                         "WHERE person_id=? AND day=?", (int(pid), day)).fetchone()
        if not row:
            return None
        return {"leave": row[0] or "", "note": row[1] or "", "in_at": row[2], "out_at": row[3]}

    def set_day(self, person_id: int, day, in_hm=None, out_hm=None, note: str = "", leave: str = "",
                reason: str = "", operator: str = "") -> dict:
        pid, day = int(person_id), _clean_day(day)
        if not self.employ(pid):
            raise AttendanceError("That person is not on the roster.")
        leave = str(leave or "").strip().lower()
        if leave and leave not in LEAVE_KINDS:
            raise AttendanceError("Leave can be 'leave' (paid) or 'sick'.")
        in_min = _parse_hm(in_hm) if str(in_hm or "").strip() else None
        out_min = _parse_hm(out_hm) if str(out_hm or "").strip() else None
        if str(in_hm or "").strip() and in_min is None:
            raise AttendanceError("Check-in must look like 09:00.")
        if str(out_hm or "").strip() and out_min is None:
            raise AttendanceError("Check-out must look like 17:30.")
        if in_min is not None and out_min is not None and out_min <= in_min:
            raise AttendanceError("Check-out must be after check-in.")
        base = _midnight(day)
        in_at = base + in_min * 60 if in_min is not None else None
        out_at = base + out_min * 60 if out_min is not None else None
        with self.memory.transaction() as db:
            db.execute("""INSERT INTO attendance_days(person_id, day, leave, note, in_at, out_at, updated)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(person_id, day) DO UPDATE SET
                leave=excluded.leave, note=excluded.note, in_at=excluded.in_at, out_at=excluded.out_at,
                updated=excluded.updated""",
                       (pid, day, leave, _clean(note, MAX_NOTE), in_at, out_at, time.time()))
            self._audit("day", f"{pid} {day} {_hm(in_min) if in_min is not None else '-'}"
                                f"/{_hm(out_min) if out_min is not None else '-'} {leave}",
                        operator, reason or note, db)
        self.version += 1
        return {"person": pid, "day": day}

    def clear_day(self, person_id: int, day, reason: str = "", operator: str = "") -> dict:
        pid, day = int(person_id), _clean_day(day)
        with self.memory.transaction() as db:
            db.execute("DELETE FROM attendance_days WHERE person_id=? AND day=?", (pid, day))
            self._audit("day-cleared", f"{pid} {day}", operator, reason, db)
        self.version += 1
        return {"person": pid, "day": day}

    def audit(self, limit: int = 40) -> list[dict]:
        with self._lock:
            rows = self.memory.db.execute("SELECT at, action, detail, operator, reason FROM attendance_audit "
                                          "ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        return [{"at": r[0], "clock": clock(r[0]), "action": r[1], "detail": r[2] or "",
                 "operator": r[3] or "", "reason": r[4] or ""} for r in rows]

    # ------------------------------------------------------------------ book
    def _record(self, pid: int, kind: str, at: float, feed_id, source: str, score: float,
                auto: bool = False, manual: bool = False, operator: str = "", reason: str = "",
                camera: str = "", db=None) -> dict:
        """Insert one punch. The caller owns the transaction."""
        cur = (db or self.memory.db).execute(
            "INSERT INTO attendance_events(person_id, kind, at, feed_id, source, score, auto, manual, "
            "operator, reason, camera, created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (int(pid), kind, float(at), None if feed_id is None else int(feed_id), source or "",
             float(score or 0), 1 if auto else 0, 1 if manual else 0, _clean(operator, MAX_NAME),
             _clean(reason, MAX_NOTE), _clean(camera, 80), time.time()))
        return {"id": cur.lastrowid, "person": pid, "kind": kind, "at": at, "feed": feed_id,
                "auto": bool(auto), "manual": bool(manual)}

    def _audit_throttled(self, action: str, detail: str, bucket: float = 60.0, db=None) -> None:
        """At most one audit row per action/detail per minute, so a delayed stream cannot flood."""
        db = db or self.memory.db
        row = db.execute("SELECT at FROM attendance_audit WHERE action=? AND detail=? "
                         "ORDER BY id DESC LIMIT 1", (action, detail)).fetchone()
        if row is None or time.time() - float(row[0] or 0) > bucket:
            self._audit(action, detail, db=db)

    def _booking(self, pid: int, role: str, now: float, last, feed_id=None) -> tuple[str, str]:
        """Decide one observation. Returns (decision, why) where decision is the event kind,
        'duplicate', 'late' or 'no-entry'. Pure apart from the caller's transaction."""
        if last is not None and now < float(last[1]) - LATE_TOLERANCE_S:
            return "late", f"observation at {clock(now)} is older than the last punch at {clock(float(last[1]))}"
        different_camera = (last is not None and feed_id is not None and last[2] is not None
                            and int(last[2]) != int(feed_id))
        if different_camera and 0 <= now - float(last[1]) < MIN_FLIP_S and last[0] != role:
            return "duplicate", "the other doorway saw the same moment"
        if role == "in":
            return ("duplicate", "already booked in") if last is not None and last[0] == "in" else ("in", "")
        if last is None or last[0] != "in":
            return "no-entry", "no valid entry to close"
        return "out", ""

    def observe(self, feed_id: int, role: str, people: list, now: float | None = None,
                min_score: float | None = None, camera: str = "") -> list[dict]:
        """Book `people` ([(person_id, score)]) seen on a feed with a given role.

        The whole batch is one immediate transaction: the last punch is read and the next
        one written without another writer in between. `min_score` is the recogniser's
        confident-match threshold; anything below it is a weak identity and is not booked.
        A duplicate entry, an exit with no entry, and a delayed frame change nothing; a
        delayed frame is noted in the audit trail.
        """
        if role not in ("in", "out") or not people:
            return []
        floor = MIN_SCORE if min_score is None else float(min_score)
        now = time.time() if now is None else float(now)
        source = "entry camera" if role == "in" else "exit camera"
        moved = []
        with self.memory.transaction() as db:
            for pid, score in people:
                if pid is None or float(score or 0) < floor:
                    continue
                row = db.execute("SELECT emp_code FROM persons WHERE id=?", (int(pid),)).fetchone()
                if row is None or not row[0]:
                    continue
                last = db.execute("SELECT kind, at, feed_id, auto FROM attendance_events "
                                  "WHERE person_id=? AND superseded=0 ORDER BY at DESC, id DESC LIMIT 1",
                                  (int(pid),)).fetchone()
                decision, why = self._booking(int(pid), role, now, last, feed_id)
                if decision == "late":
                    self._audit_throttled("late-observation", f"{pid} {role}: {why}", db=db)
                    continue
                if decision in ("duplicate", "no-entry"):
                    continue
                moved.append(self._record(int(pid), decision, now, feed_id, source, score,
                                          camera=camera, db=db))
        if moved:
            self.version += 1
        return moved

    def sweep(self, now: float | None = None) -> list[dict]:
        """Close anyone still booked in after they have not been seen for auto_out.

        Each close re-reads the punch inside the transaction, so a person who was just
        booked out by a camera is not closed twice.
        """
        now = time.time() if now is None else float(now)
        with self._lock:
            rows = self.memory.db.execute("""
                SELECT a.person_id, MAX(a.at), p.last_seen,
                       COALESCE((SELECT MAX(s.end) FROM sightings s WHERE s.person_id = a.person_id), 0)
                FROM attendance_events a JOIN persons p ON p.id = a.person_id
                WHERE a.kind = 'in' AND a.superseded = 0
                  AND a.id = (SELECT b.id FROM attendance_events b
                              WHERE b.person_id = a.person_id AND b.superseded = 0
                              ORDER BY b.at DESC, b.id DESC LIMIT 1)
                GROUP BY a.person_id""").fetchall()
        closed = []
        for pid, opened, last_seen, last_sighting in rows:
            seen = max(float(opened or 0), float(last_seen or 0), float(last_sighting or 0))
            if now - seen < self.auto_out:
                continue
            at = max(float(opened or 0) + 1.0, min(now, seen + self.auto_out))
            with self.memory.transaction() as db:
                last = db.execute("SELECT kind, at FROM attendance_events WHERE person_id=? "
                                  "AND superseded=0 ORDER BY at DESC, id DESC LIMIT 1", (int(pid),)).fetchone()
                if last is None or last[0] != "in":
                    continue
                closed.append(self._record(int(pid), "out", at, None,
                                           f"auto-checkout after {self.auto_out / 3600:.0f}h unseen", 0,
                                           auto=True, db=db))
        if closed:
            self.version += 1
        return closed

    # ------------------------------------------------- manual and corrections
    def manual_punch(self, person_id: int, kind: str, reason: str, operator: str,
                     at: float | None = None) -> dict:
        """An operator books a punch without a camera, when recognition cannot decide.

        It is marked manual, names the operator and needs a reason. It obeys the same
        entry/exit order as a camera punch, so it can never create a duplicate entry or
        an exit with no entry.
        """
        pid, kind = int(person_id), str(kind or "").strip().lower()
        reason, operator = _clean(reason, MAX_NOTE), _clean(operator, MAX_NAME)
        if kind not in ("in", "out"):
            raise AttendanceError("A manual punch is 'in' or 'out'.")
        if len(reason) < MIN_REASON:
            raise AttendanceError("A manual punch needs a reason.")
        if not operator:
            raise AttendanceError("A manual punch needs the operator's name.")
        if not self.employ(pid):
            raise AttendanceError("That person is not on the roster.")
        at = time.time() if at is None else float(at)
        with self.memory.transaction() as db:
            last = db.execute("SELECT kind, at FROM attendance_events WHERE person_id=? AND superseded=0 "
                              "ORDER BY at DESC, id DESC LIMIT 1", (pid,)).fetchone()
            if last is not None and at < float(last[1]) - LATE_TOLERANCE_S:
                raise AttendanceError(f"That time is before the last punch at {clock(float(last[1]))}. "
                                      f"Correct the punch instead of adding an older one.")
            if kind == "in" and last is not None and last[0] == "in":
                raise AttendanceError(f"Already booked in at {clock(float(last[1]))}.")
            if kind == "out" and (last is None or last[0] != "in"):
                raise AttendanceError("There is no entry to close.")
            event = self._record(pid, kind, at, None, f"manual {kind}", 0, manual=True,
                                 operator=operator, reason=reason, camera="operator", db=db)
            self._audit("manual-punch", f"{pid} {kind} event {event['id']}", operator, reason, db)
        self.version += 1
        return event

    def correct_event(self, event_id: int, reason: str, operator: str,
                      kind: str | None = None, at: float | None = None) -> dict:
        """Supersede one punch with a corrected copy. The original row is kept.

        Callers need a reason and an operator. The old row is flagged `superseded=1`
        (never deleted or edited), the new row is marked manual and both are tied
        together by the audit trail.
        """
        reason, operator = _clean(reason, MAX_NOTE), _clean(operator, MAX_NAME)
        if len(reason) < MIN_REASON:
            raise AttendanceError("A correction needs a reason.")
        if not operator:
            raise AttendanceError("A correction needs the operator's name.")
        with self.memory.transaction() as db:
            row = db.execute("SELECT person_id, kind, at, feed_id, superseded FROM attendance_events "
                             "WHERE id=?", (int(event_id),)).fetchone()
            if row is None:
                raise AttendanceError(f"No punch with id {event_id}.")
            pid, old_kind, old_at, feed_id, superseded = row
            if superseded:
                raise AttendanceError(f"Punch {event_id} is already superseded.")
            new_kind = str(kind or old_kind).strip().lower()
            if new_kind not in ("in", "out"):
                raise AttendanceError("A corrected punch is 'in' or 'out'.")
            new_at = float(old_at if at is None else at)
            db.execute("UPDATE attendance_events SET superseded=1 WHERE id=?", (int(event_id),))
            event = self._record(pid, new_kind, new_at, feed_id, "correction", 0, manual=True,
                                 operator=operator, reason=reason, camera="operator", db=db)
            self._audit("punch-corrected",
                        f"{pid} event {event_id} {old_kind} {clock(float(old_at))} -> "
                        f"{new_kind} {clock(new_at)} (new event {event['id']})",
                        operator, reason, db)
        self.version += 1
        return event

    # -------------------------------------------------------------- day facts
    def _events_for(self, pid: int, start: float, end: float) -> list[tuple[str, float]]:
        with self._lock:
            rows = self.memory.db.execute("SELECT kind, at FROM attendance_events "
                                          "WHERE person_id=? AND superseded=0 AND at >= ? AND at < ? "
                                          "ORDER BY at, id",
                                          (int(pid), float(start), float(end))).fetchall()
        return [(r[0], float(r[1])) for r in rows]

    def _day_facts(self, pid: int, day: str, events: list, st: dict, holiday: bool,
                   override: dict | None, now: float) -> dict:
        base = _midnight(day)
        weekday = (int(time.strftime("%w", time.localtime(base))) + 6) % 7  # Monday=0 .. Sunday=6
        scheduled = (weekday in st["days"]) and not holiday
        shift_start = base + st["start"] * 60
        shift_end = base + st["end"] * 60
        shift_seconds = (st["end"] - st["start"]) * 60
        ins = [at for kind, at in events if kind == "in"]
        outs = [at for kind, at in events if kind == "out"]
        ov_in = override["in_at"] if override else None
        ov_out = override["out_at"] if override else None
        leave = (override["leave"] if override else "") or ""

        first_in = ov_in if ov_in is not None else (ins[0] if ins else None)
        open_at = ins[-1] if ins and (not outs or ins[-1] > outs[-1]) else None
        open_now = False
        if ov_out is not None:
            last_out = ov_out
        elif open_at is not None and day == _day_of(now):
            last_out, open_now = now, True
        else:
            last_out = max(outs) if outs else None
        if last_out is not None and first_in is not None and last_out <= first_in:
            last_out, open_now = None, False

        worked = max(0.0, last_out - first_in) if first_in is not None and last_out is not None else 0.0
        if leave:
            status = "leave"
        elif not scheduled:
            status = "extra" if worked > 0 else "off"
        elif first_in is None:
            # Today is not over yet: nobody is absent while the shift is still running.
            status = "pending" if day == _day_of(now) and now < shift_end else "absent"
        else:
            status = "present"
        late = max(0.0, first_in - (shift_start + st["grace"] * 60)) if (scheduled and first_in is not None) else 0.0
        early = max(0.0, shift_end - last_out) if (scheduled and last_out is not None and not open_now) else 0.0
        overtime = max(0.0, worked - shift_seconds) if scheduled else worked
        return {"day": day, "weekday": weekday, "scheduled": scheduled, "holiday": bool(holiday),
                "status": status, "leave": leave, "note": (override["note"] if override else ""),
                "manual": bool(ov_in is not None or ov_out is not None),
                "in_at": first_in, "out_at": last_out, "open": open_now,
                "worked": worked, "late": late, "early": early, "overtime": overtime}

    def day(self, person_id: int, day, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        day = _clean_day(day)
        base = _midnight(day)
        st = self.settings()
        return self._day_facts(int(person_id), day, self._events_for(person_id, base, _next_midnight(day)),
                               st, day in self.holidays(day, day), self.day_override(person_id, day), now)

    # ---------------------------------------------------------------- reports
    def set_report(self, month=None, person=None) -> dict:
        if not str(month or "").strip():
            self._report_month, self._report_person = None, None
            self.version += 1
            return {"month": None, "person": None}
        year, mon = _clean_month(month)
        self._report_month = "%04d-%02d" % (year, mon)
        self._report_person = int(person) if str(person or "").strip() else None
        self.version += 1
        return {"month": self._report_month, "person": self._report_person}

    def _month_facts(self, month: str, person=None, now=None, with_days=False):
        now = time.time() if now is None else now
        year, mon = _clean_month(month)
        st = self.settings()
        day_count = calendar.monthrange(year, mon)[1]
        today = _day_of(now)
        days = []
        for d in range(1, day_count + 1):
            day = "%04d-%02d-%02d" % (year, mon, d)
            if day > today:
                break
            days.append(day)
        employees = self.employees()
        if person is not None:
            employees = [e for e in employees if e["id"] == int(person)]
            if not employees:
                raise AttendanceError("That person is not on the roster.")
        pids = {e["id"] for e in employees}
        first_day = "%04d-%02d-01" % (year, mon)
        last_day = days[-1] if days else first_day
        first_at, last_at = _midnight(first_day), _next_midnight(last_day)
        with self._lock:
            joined = {r[0]: r[1] for r in
                      self.memory.db.execute("SELECT id, created FROM persons").fetchall()}
            rows = self.memory.db.execute("SELECT person_id, kind, at FROM attendance_events "
                                          "WHERE superseded=0 AND at >= ? AND at < ? "
                                          "ORDER BY at, id", (first_at, last_at)).fetchall()
            over_rows = self.memory.db.execute("SELECT person_id, day, leave, note, in_at, out_at FROM attendance_days "
                                               "WHERE day BETWEEN ? AND ?", (first_day, last_day)).fetchall()
        events: dict[tuple[int, str], list] = {}
        for pid, kind, at in rows:
            if pid in pids:
                events.setdefault((pid, _day_of(at)), []).append((kind, float(at)))
        overrides = {(r[0], r[1]): {"leave": r[2] or "", "note": r[3] or "", "in_at": r[4], "out_at": r[5]}
                     for r in over_rows}
        holidays = self.holidays(first_day, last_day)
        report_rows, detail = [], {}
        for emp in employees:
            row = {"id": emp["id"], "code": emp["code"], "name": emp["name"], "department": emp["department"],
                   "scheduled": 0, "present": 0, "late": 0, "absent": 0, "leave": 0, "off": 0, "extra": 0,
                   "worked": 0.0, "overtime": 0.0}
            start = _day_of(joined.get(emp["id"]) or 0)
            if not (first_day < start <= last_day):
                start = first_day
            for day in days:
                if day < start:
                    continue
                facts = self._day_facts(emp["id"], day, events.get((emp["id"], day), []), st,
                                        day in holidays, overrides.get((emp["id"], day)), now)
                if facts["scheduled"]:
                    row["scheduled"] += 1
                if facts["status"] == "present":
                    row["present"] += 1
                    if facts["late"] > 0:
                        row["late"] += 1
                elif facts["status"] in ("absent", "leave", "off", "extra"):
                    row[facts["status"]] += 1
                row["worked"] += facts["worked"]
                row["overtime"] += facts["overtime"]
                if with_days:
                    detail.setdefault(emp["id"], []).append(facts)
            report_rows.append(row)
        totals = {key: sum(r[key] for r in report_rows)
                  for key in ("scheduled", "present", "late", "absent", "leave", "off", "extra", "worked", "overtime")}
        label = time.strftime("%B %Y", time.strptime("%04d-%02d-01" % (year, mon), "%Y-%m-%d"))
        return {"month": "%04d-%02d" % (year, mon), "label": label, "days": len(days),
                "rows": report_rows, "totals": totals, "detail": detail}

    def _event_mark(self) -> int:
        with self._lock:
            row = self.memory.db.execute("SELECT COALESCE(MAX(id), 0) FROM attendance_events").fetchone()
        return int(row[0] or 0)

    def report(self, month, person=None, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        person_id = int(person) if str(person or "").strip() else None
        # A timesheet only moves when a punch, a correction or the clock does; keep the last
        # build for the same minute so pushing state four times a second stays cheap.
        key = (str(month), person_id, self.version, self._event_mark(), int(now // 60))
        if self._report_cache[0] == key:
            return self._report_cache[1]
        data = self._month_facts(month, person_id, now, with_days=person_id is not None)
        data["person"] = person_id
        data["days_list"] = data.pop("detail").get(person_id, []) if person_id is not None else []
        data.pop("detail", None)
        self._report_cache = (key, data)
        return data

    def export_csv(self, month, folder=None, now: float | None = None) -> str:
        data = self._month_facts(month, None, now, with_days=True)
        target = Path(folder).expanduser() if folder else Path.home() / "Documents" / "Klim"
        target.mkdir(parents=True, exist_ok=True)
        path = target / f"attendance-{data['month']}.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            out = csv.writer(fh)
            out.writerow(["Employee", "Code", "Department", "Day", "Status", "In", "Out",
                          "Worked (h)", "Late (min)", "Left early (min)", "Overtime (h)", "Leave", "Note", "Manual"])
            for row in data["rows"]:
                for facts in data["detail"].get(row["id"], []):
                    out.writerow([
                        _csv_safe(row["name"]), _csv_safe(row["code"]), _csv_safe(row["department"]), facts["day"],
                        facts["status"], clock(facts["in_at"]) if facts["in_at"] else "",
                        clock(facts["out_at"]) if facts["out_at"] else "",
                        round(facts["worked"] / 3600.0, 2), int(facts["late"] // 60),
                        int(facts["early"] // 60), round(facts["overtime"] / 3600.0, 2),
                        facts["leave"], _csv_safe(facts["note"]), "yes" if facts["manual"] else "",
                    ])
            out.writerow([])
            out.writerow(["Employee", "Code", "Scheduled", "Present", "Late", "Absent", "Leave", "Off", "Extra",
                          "Worked (h)", "Overtime (h)"])
            for row in data["rows"]:
                out.writerow([_csv_safe(row["name"]), _csv_safe(row["code"]), row["scheduled"], row["present"],
                              row["late"], row["absent"], row["leave"], row["off"], row["extra"],
                              round(row["worked"] / 3600.0, 2), round(row["overtime"] / 3600.0, 2)])
        return str(path)

    # ----------------------------------------------------------------- state
    def events(self, limit: int = 60, since: float | None = None) -> list[dict]:
        with self._lock:
            if since is None:
                rows = self.memory.db.execute("""
                    SELECT a.id, a.person_id, COALESCE(p.label, ''), COALESCE(p.emp_code, ''), a.kind, a.at,
                           a.feed_id, COALESCE(a.source, ''), a.score, a.auto, a.manual, COALESCE(a.operator, ''),
                           COALESCE(a.reason, ''), COALESCE(a.camera, '')
                    FROM attendance_events a LEFT JOIN persons p ON p.id = a.person_id
                    WHERE a.superseded = 0 ORDER BY a.at DESC, a.id DESC LIMIT ?""", (int(limit),)).fetchall()
            else:
                rows = self.memory.db.execute("""
                    SELECT a.id, a.person_id, COALESCE(p.label, ''), COALESCE(p.emp_code, ''), a.kind, a.at,
                           a.feed_id, COALESCE(a.source, ''), a.score, a.auto, a.manual, COALESCE(a.operator, ''),
                           COALESCE(a.reason, ''), COALESCE(a.camera, '')
                    FROM attendance_events a LEFT JOIN persons p ON p.id = a.person_id
                    WHERE a.superseded = 0 AND a.at >= ? ORDER BY a.at DESC, a.id DESC""",
                    (float(since),)).fetchall()
        return [{"id": r[0], "person": r[1], "name": r[2] or f"P-{r[1]:04d}", "code": r[3], "kind": r[4],
                 "at": r[5], "clock": clock(r[5]), "feed": r[6], "source": r[7], "score": round(float(r[8]), 2),
                 "auto": bool(r[9]), "manual": bool(r[10]), "operator": r[11], "reason": r[12],
                 "camera": r[13]} for r in rows]

    def state(self, limit: int = 60) -> dict:
        start, end = day_bounds()
        now = time.time()
        st = self.settings()
        employees = self.employees()
        today = self.events(since=start)
        events = self.events(limit=limit)
        on_site = sum(1 for e in employees if e["on_site"])
        last_id = events[0]["id"] if events else 0
        marks: dict[int, list] = {}
        for ev in today:
            marks.setdefault(ev["person"], []).append(ev)
        today_key = time.strftime("%Y-%m-%d", time.localtime(now))
        holiday = today_key in self.holidays(today_key, today_key)
        for e in employees:
            rows = marks.get(e["id"], [])
            facts = self._day_facts(e["id"], today_key, [(r["kind"], r["at"]) for r in rows], st,
                                    holiday, self.day_override(e["id"], today_key), now)
            e["today_in"] = facts["in_at"]
            e["today_out"] = facts["out_at"]
            e["hours"] = facts["worked"]
            e["status"] = facts["status"]
            e["late"] = facts["late"]
            e["early"] = facts["early"]
            e["overtime"] = facts["overtime"]
            e["scheduled"] = facts["scheduled"]
            e["note"] = facts["note"]
        for e in employees[:24]:
            e["thumb"] = _thumb(self.memory.thumb(e["id"]))
        report = None
        if self._report_month:
            try:
                report = self.report(self._report_month, self._report_person)
            except AttendanceError:
                report = None
        return {"day": today_key, "auto_out": int(self.auto_out),
                "settings": {"start": st["start_text"], "end": st["end_text"], "grace": st["grace"],
                             "start_min": st["start"], "end_min": st["end"],
                             "days": st["days"], "shift_hours": st["shift_hours"],
                             "auto_out": st["auto_out"]},
                "holiday": bool(holiday),
                "report": report,
                "on_site": on_site, "enrolled": len(employees), "today_in": sum(1 for e in today if e["kind"] == "in"),
                "today_out": sum(1 for e in today if e["kind"] == "out"),
                "employees": employees, "candidates": self.candidates(), "events": events,
                "roles": {str(fid): role for fid, role in self.roles().items()},
                "sig": [last_id, self.version, tuple(sorted(st["days"])), st["start"], st["end"], st["grace"],
                        int(st["auto_out"]), self._report_month, self._report_person,
                        [(e["id"], e["code"], e["name"], e["department"], e["status"], int(e["hours"] // 60))
                         for e in employees],
                        tuple(sorted(self.roles().items())), today_key]}
