"""Snapshot restore: a fresh book gets the copy's people, punches and policy - and nothing else."""
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from tests.test_cloud import FakeD1, add_face
from klim.attendance import Attendance
from klim.cloud import SCHEMA, CloudBackup, Writer
from klim.memory.store import MemoryStore


class FreshBook(MemoryStore):
    pass


def new_book():
    folder = Path(tempfile.mkdtemp(prefix="klim-restore-"))
    mem = MemoryStore(folder)
    return folder, mem, Attendance(mem)


class RestoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.mem = MemoryStore(Path(self.dir.name))
        self.att = Attendance(self.mem)
        self.pid = add_face(self.mem, "Ann Lee")
        self.att.enrol(self.pid, "Ann Lee", "EMP-001", "Floor")
        self.server = FakeD1()
        self.addCleanup(self.server.close)
        self.writer = Writer(self.server.token, self.server.account, "klim-test",
                             timeout_ms=3000, base=self.server.url)
        self.cloud = CloudBackup(self.mem, writer=self.writer)
        self.att.set_role(3, "in")
        self.when = time.time()
        self.att.observe(3, "in", [(self.pid, 0.93)], self.when)
        self.att.save_settings("08:30", "16:45", 5, [0, 1, 2, 3], 2)
        self.att.set_holiday("2026-12-25", "Christmas")
        self.att.set_day(self.pid, "2026-11-24", "09:10", "17:40", "forgot to tap out", "leave")
        synced = self.cloud.sync(now=1000.0)
        self.assertTrue(synced["ok"], synced.get("error"))

    def tearDown(self):
        try:
            self.mem.db.close()
        finally:
            self.dir.cleanup()

    def fresh_cloud(self):
        folder, mem, att = new_book()
        self.addCleanup(shutil.rmtree, folder, True)
        self.addCleanup(mem.db.close)
        writer = Writer(self.server.token, self.server.account, "klim-test",
                        timeout_ms=3000, base=self.server.url)
        return mem, att, CloudBackup(mem, writer=writer)

    def test_a_fresh_book_gets_the_copy(self):
        mem, att, cloud = self.fresh_cloud()
        result = cloud.restore()
        self.assertTrue(result["ok"], result.get("error"))
        self.assertTrue(result["restored"])
        self.assertEqual(result["people"], 1)
        self.assertEqual(result["events"], 1)

        people = mem.db.execute("SELECT label, emp_code, department FROM persons").fetchall()
        self.assertEqual(people, [("Ann Lee", "EMP-001", "Floor")])
        kinds = mem.db.execute("SELECT kind FROM attendance_events").fetchall()
        self.assertEqual(kinds, [("in",)])
        state = att.state()
        self.assertEqual(state["on_site"], 1)
        self.assertEqual(state["settings"]["start"], "08:30")
        self.assertEqual(att.settings()["days"], [0, 1, 2, 3])
        rows = mem.db.execute("SELECT day, name FROM attendance_holidays").fetchall()
        self.assertEqual(rows, [("2026-12-25", "Christmas")])
        days = mem.db.execute("SELECT leave, note FROM attendance_days").fetchall()
        self.assertEqual(days, [("leave", "forgot to tap out")])
        self.assertEqual(mem.db.execute("SELECT role FROM attendance_roles").fetchall(), [("in",)])

    def test_nothing_biometric_comes_back(self):
        mem, _att, cloud = self.fresh_cloud()
        cloud.restore()
        self.assertEqual(mem.db.execute("SELECT COUNT(*) FROM exemplars").fetchone()[0], 0)
        self.assertEqual(mem.db.execute(
            "SELECT COUNT(*) FROM persons WHERE thumb IS NOT NULL").fetchall(), [(0,)])

    def test_restoring_twice_changes_nothing(self):
        mem, _att, cloud = self.fresh_cloud()
        first = cloud.restore()
        second = cloud.restore(confirm=True)
        self.assertTrue(second["ok"], second.get("error"))
        self.assertEqual(second["people"], 0)
        self.assertEqual(second["events"], 0)
        self.assertEqual(second["people_reused"], 1)
        self.assertEqual(mem.db.execute("SELECT COUNT(*) FROM attendance_events").fetchone()[0],
                         first["events"])

    def test_local_people_are_reused_not_duplicated(self):
        mem, _att, cloud = self.fresh_cloud()
        pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES('Local',1,1,1)").lastrowid
        mem.db.execute("UPDATE persons SET emp_code='EMP-001' WHERE id=?", (pid,))
        result = cloud.restore(confirm=True)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["people"], 0)
        self.assertEqual(result["people_reused"], 1)
        rows = mem.db.execute("SELECT id, label FROM persons WHERE emp_code='EMP-001'").fetchall()
        self.assertEqual(rows, [(pid, "Local")], "the local person was replaced or duplicated")

    def test_nothing_to_restore_is_reported(self):
        folder, mem, _att = new_book()
        self.addCleanup(shutil.rmtree, folder, True)
        self.addCleanup(mem.db.close)
        server = FakeD1()
        self.addCleanup(server.close)
        writer = Writer(server.token, server.account, "empty", timeout_ms=3000, base=server.url)
        result = CloudBackup(mem, writer=writer).restore()
        self.assertFalse(result["ok"])
        self.assertIn("no cloudflare backup", result["error"].lower())

    # ------------------------------------------------------- guards and rollback
    def test_a_nonempty_book_asks_before_merging(self):
        result = self.cloud.restore()
        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_confirmation"])
        self.assertEqual(result["local"]["people"], 1)
        self.assertEqual(result["local"]["events"], 1)
        self.assertIn(":restore confirm", result["error"])
        self.assertEqual(self.mem.db.execute("SELECT COUNT(*) FROM attendance_events").fetchone()[0], 1,
                         "asking first must not read or write anything")
        self.assertEqual(self.mem.db.execute("SELECT COUNT(*) FROM attendance_holidays").fetchone()[0], 1)

    def test_confirming_merges_into_a_nonempty_book(self):
        result = self.cloud.restore(confirm=True)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["people"], 0)
        self.assertEqual(result["people_reused"], 1)
        self.assertEqual(result["events"], 0, "the punch was already here")
        self.assertEqual(result["events_skipped"], 1)
        self.assertEqual(self.mem.db.execute("SELECT COUNT(*) FROM persons").fetchone()[0], 1)

    def test_a_damaged_document_is_refused_before_anything_is_written(self):
        mem, _att, cloud = self.fresh_cloud()
        self.writer.replace_snapshot({"_id": self.cloud.device(), "schema": 1,
                                      "taken_at": "2027-01-01T00:00:00+00:00",
                                      "people": "not a list"})
        result = cloud.restore()
        self.assertFalse(result["ok"])
        self.assertIn("people", result["error"])
        self.assertIn("not a list", result["error"])
        self.assertEqual(mem.db.execute("SELECT COUNT(*) FROM persons").fetchone()[0], 0)

    def test_a_snapshot_without_a_device_id_is_refused(self):
        mem, _att, cloud = self.fresh_cloud()
        self.writer.replace_snapshot({"_id": "", "schema": 1, "people": [],
                                      "taken_at": "2027-01-01T00:00:00+00:00"})
        result = cloud.restore()
        self.assertFalse(result["ok"])
        self.assertIn("device id", result["error"])
        self.assertEqual(mem.db.execute("SELECT COUNT(*) FROM persons").fetchone()[0], 0)

    def test_a_newer_schema_is_refused(self):
        mem, _att, cloud = self.fresh_cloud()
        self.writer.replace_snapshot({"_id": self.cloud.device(), "schema": SCHEMA + 1,
                                      "taken_at": "2027-01-01T00:00:00+00:00", "people": []})
        result = cloud.restore()
        self.assertFalse(result["ok"])
        self.assertIn("newer klim", result["error"].lower())
        self.assertEqual(mem.db.execute("SELECT COUNT(*) FROM persons").fetchone()[0], 0)

    def test_an_unusable_event_row_is_skipped_not_fatal(self):
        mem, _att, cloud = self.fresh_cloud()
        device = self.cloud.device()
        self.writer.upsert_events([
            {"_id": f"{device}:900", "device": device, "event": 900, "person": self.pid,
             "code": "EMP-001", "kind": "sideways", "at": "2026-11-24T09:00:00+00:00", "feed": 3,
             "source": "cam", "score": 0.9, "auto": False},
            {"_id": f"{device}:901", "device": device, "event": 901, "person": self.pid,
             "code": "EMP-001", "kind": "out", "at": "2026-11-24T17:05:00+00:00", "feed": 3,
             "source": "cam", "score": 0.9, "auto": False},
        ])
        result = cloud.restore()
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["events"], 2, "the two readable rows: the snapshot's own punch and the out")
        self.assertGreaterEqual(result["events_skipped"], 1)
        kinds = [row[0] for row in mem.db.execute("SELECT kind FROM attendance_events").fetchall()]
        self.assertNotIn("sideways", kinds, "the unusable row was applied")

    def test_a_failure_midway_leaves_the_book_unchanged(self):
        mem, _att, cloud = self.fresh_cloud()
        mem.db.execute("CREATE TRIGGER restore_boom BEFORE INSERT ON attendance_events "
                       "BEGIN SELECT RAISE(ABORT, 'disk full'); END")
        result = cloud.restore()
        self.assertFalse(result["ok"])
        self.assertIn("disk full", result["error"].lower())
        self.assertIn("nothing in this book was changed", result["error"].lower())
        self.assertFalse(mem.db.in_transaction, "the failed merge left a transaction open")
        for table in ("persons", "attendance_events", "attendance_days", "attendance_holidays",
                      "attendance_settings", "attendance_roles"):
            self.assertEqual(mem.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_restore_needs_configuration(self):
        folder, mem, _att = new_book()
        self.addCleanup(shutil.rmtree, folder, True)
        self.addCleanup(mem.db.close)
        result = CloudBackup(mem).restore()
        self.assertFalse(result["ok"])
        self.assertFalse(result["configured"])


if __name__ == "__main__":
    unittest.main()
