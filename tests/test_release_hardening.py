"""Release hardening: version, demo isolation, old-database upgrade, disk full."""
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim import __version__, config
from klim.attendance import Attendance
from klim.demo import ROSTER, seed
from klim.memory import secure
from klim.memory.store import MemoryStore

T = time.mktime(time.strptime("2026-03-02 09:00:00", "%Y-%m-%d %H:%M:%S"))


def person(mem):
    pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                         ("Old Person", T - 3600, T - 3600, T - 3600)).lastrowid
    blob = secure.protect(np.zeros(mem.th.dim, np.float32).tobytes())
    mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                   (pid, blob, 0.0, 1.0, T))
    return pid


class VersionTest(unittest.TestCase):
    def test_version_matches_the_installer(self):
        nsi = (Path(__file__).resolve().parent.parent / "installer" / "klim.nsi").read_text(encoding="utf-8")
        self.assertIn(f'!define VERSION "{__version__}"', nsi)
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")


class DemoIsolationTest(unittest.TestCase):
    def test_demo_uses_its_own_folder(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"LOCALAPPDATA": d}):
            real = config.data_dir()
            demo = Path(d) / "Klim-Demo"
            os.environ["KLIM_DATA_DIR"] = str(demo)
            try:
                self.assertEqual(config.data_dir(), demo)
                self.assertNotEqual(config.data_dir(), real)
            finally:
                os.environ.pop("KLIM_DATA_DIR", None)
            self.assertEqual(config.data_dir(), real)

    def test_seed_adds_the_marked_roster_once(self):
        with tempfile.TemporaryDirectory() as d:
            mem = MemoryStore(Path(d))
            try:
                att = Attendance(mem)
                first = seed(mem, att)
                second = seed(mem, att)
                self.assertEqual(first, len(ROSTER))
                self.assertEqual(second, 0)
                codes = {e["code"] for e in att.employees()}
                self.assertEqual(codes, {c for c, _, _ in ROSTER})
                for _, name, _ in ROSTER:
                    self.assertTrue(name.startswith("Demo "))
                audit = mem.db.execute("SELECT action FROM attendance_audit").fetchall()
                self.assertIn(("demo-roster",), audit)
            finally:
                mem.close()


class OldDatabaseUpgradeTest(unittest.TestCase):
    def test_a_pre_phase2_book_opens_and_keeps_its_rows(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            db = sqlite3.connect(folder / "memory.db")
            db.execute("CREATE TABLE persons(id INTEGER PRIMARY KEY, label TEXT, created REAL, first_seen REAL, "
                       "last_seen REAL, thumb BLOB, emp_code TEXT DEFAULT '', department TEXT DEFAULT '')")
            pid = db.execute("INSERT INTO persons(label, created, first_seen, last_seen, emp_code) "
                             "VALUES('Legacy', ?, ?, ?, 'OLD-1')", (T, T, T)).lastrowid
            db.execute("CREATE TABLE attendance_events(id INTEGER PRIMARY KEY, person_id INTEGER, kind TEXT, "
                       "at REAL, feed_id INTEGER, source TEXT DEFAULT '', score REAL DEFAULT 0, auto INTEGER DEFAULT 0)")
            db.execute("INSERT INTO attendance_events(person_id, kind, at, feed_id, source, score) "
                       "VALUES(?, 'in', ?, 1, 'FEED-01', 0.9)", (pid, T))
            db.commit()
            db.close()

            mem = MemoryStore(folder)
            try:
                att = Attendance(mem)
                rows = att.events(limit=10)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["kind"], "in")
                self.assertEqual(rows[0]["person"], pid)
                legacy = mem.db.execute("SELECT superseded, manual FROM attendance_events").fetchone()
                self.assertEqual(tuple(legacy), (0, 0))
                columns = {r[1] for r in mem.db.execute("PRAGMA table_info(attendance_events)")}
                self.assertTrue({"superseded", "operator", "reason", "manual", "created"} <= columns)
                new = att.manual_punch(pid, "out", "upgrade check", "tester")
                self.assertEqual(new["kind"], "out")
                self.assertEqual(len(att.events(limit=10)), 2)
            finally:
                mem.close()


class DiskFullTest(unittest.TestCase):
    def test_a_storage_error_leaves_no_half_punch(self):
        with tempfile.TemporaryDirectory() as d:
            mem = MemoryStore(Path(d))
            try:
                att = Attendance(mem)
                pid = person(mem)
                mem.db.execute("UPDATE persons SET emp_code='FULL-1' WHERE id=?", (pid,))
                att.set_role(1, "in")
                before = len(att.events(limit=100))
                # A full disk arrives as an OperationalError in the middle of the booking
                # transaction. Injecting it here is deterministic; a realfilling disk is not.
                with mock.patch.object(att, "_audit",
                                       side_effect=sqlite3.OperationalError("database or disk is full")):
                    with self.assertRaises(sqlite3.OperationalError):
                        att.manual_punch(pid, "in", "disk full check", "tester")
                self.assertEqual(len(att.events(limit=100)), before)
                self.assertTrue(mem.integrity()["ok"])
            finally:
                mem.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
