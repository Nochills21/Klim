"""Attendance stays correct under cameras that race, repeat, lag and restart.

These are simulated tests: several threads and fake feed ids, not several physical
cameras. Wall-clock times are passed in explicitly so the assertions are deterministic.
"""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.attendance import Attendance, AttendanceError
from klim.memory import secure
from klim.memory.store import MemoryStore

T = time.mktime(time.strptime("2026-03-02 09:00:00", "%Y-%m-%d %H:%M:%S"))  # a Monday
DAY = "2026-03-02"


def add_person(mem, att, name="Ann Lee", code="EMP-001"):
    pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                         (name, T - 3600, T - 3600, T - 3600)).lastrowid
    # A real DPAPI-protected descriptor, so reopening the database works as in the app.
    blob = secure.protect(np.zeros(mem.th.dim, np.float32).tobytes())
    mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                   (pid, blob, 0.0, 1.0, T))
    att.enrol(pid, name, code, "Floor")
    return pid


class IntegrityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mem = MemoryStore(Path(self.tmp.name))
        self.addCleanup(self.mem.close)
        self.att = Attendance(self.mem)
        self.pid = add_person(self.mem, self.att)
        self.att.set_role(1, "in")
        self.att.set_role(2, "out")

    # ---------------------------------------------------------- atomic booking
    def kinds(self):
        return [e["kind"] for e in self.att.events(limit=100)]


    def test_parallel_entry_cameras_book_exactly_one_entry(self):
        count = 8
        barrier = threading.Barrier(count)
        errors = []

        def camera(i):
            try:
                barrier.wait(timeout=5)
                self.att.observe(i + 1, "in", [(self.pid, 0.99)], T, camera=f"door-{i}")
            except Exception as e:  # pragma: no cover - reported below
                errors.append(e)

        threads = [threading.Thread(target=camera, args=(i,)) for i in range(count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(self.kinds(), ["in"], "two entry cameras booked the same person twice")
        rows = self.mem.db.execute("SELECT COUNT(*) FROM attendance_events WHERE person_id=? AND kind='in'",
                                   (self.pid,)).fetchone()[0]
        self.assertEqual(rows, 1)

    def test_a_second_entry_camera_is_not_a_second_punch(self):
        first = self.att.observe(1, "in", [(self.pid, 0.95)], T, camera="door-a")
        second = self.att.observe(2, "in", [(self.pid, 0.95)], T + 1, camera="door-b")
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])
        self.assertEqual(self.kinds(), ["in"])

    def test_exit_without_an_entry_is_refused(self):
        self.assertEqual(self.att.observe(2, "out", [(self.pid, 0.99)], T), [])
        self.assertEqual(self.kinds(), [])

    def test_entry_exit_entry_is_three_records_in_order(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        self.att.observe(2, "out", [(self.pid, 0.99)], T + 60)
        self.att.observe(1, "in", [(self.pid, 0.99)], T + 120)
        self.assertEqual(self.kinds(), ["in", "out", "in"])  # newest first
        self.assertEqual(self.att.employees()[0]["on_site"], True)

    def test_exit_waits_for_a_valid_entry_at_the_same_second(self):
        count = 6
        barrier = threading.Barrier(count)

        def call(i):
            barrier.wait(timeout=5)
            if i % 2 == 0:
                self.att.observe(1, "in", [(self.pid, 0.99)], T)
            else:
                self.att.observe(2, "out", [(self.pid, 0.99)], T)
        threads = [threading.Thread(target=call, args=(i,)) for i in range(count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        kinds = self.kinds()
        self.assertLessEqual(kinds.count("in"), 1)
        self.assertLessEqual(kinds.count("out"), 1)
        if "out" in kinds:
            self.assertIn("in", kinds, "an exit was booked without an entry")

    # ----------------------------------------------------- delayed observation
    def test_a_delayed_entry_cannot_overwrite_a_newer_exit(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        self.att.observe(2, "out", [(self.pid, 0.99)], T + 120)
        late = self.att.observe(1, "in", [(self.pid, 0.99)], T + 60)
        self.assertEqual(late, [], "a delayed frame changed the attendance state")
        self.assertEqual(self.kinds(), ["out", "in"])
        self.assertEqual(self.att.employees()[0]["on_site"], False)
        actions = [a["action"] for a in self.att.audit(10)]
        self.assertIn("late-observation", actions)

    def test_a_delayed_late_arrival_is_not_silent_and_not_repeated_forever(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        self.att.observe(2, "out", [(self.pid, 0.99)], T + 120)
        for _ in range(4):
            self.att.observe(1, "in", [(self.pid, 0.99)], T + 60)
        late = [a for a in self.att.audit(20) if a["action"] == "late-observation"]
        self.assertEqual(len(late), 1, "the audit trail was flooded by every delayed frame")

    def test_a_camera_reconnect_and_a_new_session_do_not_duplicate(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T, camera="door")
        # camera disconnects and the tracking session restarts; same face, same role
        self.att.observe(1, "in", [(self.pid, 0.99)], T + 30, camera="door")
        self.assertEqual(self.kinds(), ["in"])
        self.att.observe(2, "out", [(self.pid, 0.99)], T + 60)
        self.att.observe(1, "in", [(self.pid, 0.99)], T + 90)
        self.assertEqual(self.kinds(), ["in", "out", "in"])

    # -------------------------------------------------------- multi-camera data
    def test_entry_and_exit_cameras_record_their_own_identity(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T, camera="Front Door")
        self.att.observe(2, "out", [(self.pid, 0.99)], T + 60, camera="Back Door")
        newest = self.att.events(limit=2)[0]
        oldest = self.att.events(limit=2)[1]
        self.assertEqual((newest["kind"], newest["feed"], newest["camera"]), ("out", 2, "Back Door"))
        self.assertEqual((oldest["kind"], oldest["feed"], oldest["camera"]), ("in", 1, "Front Door"))

    def test_a_role_change_is_audited_with_both_roles(self):
        self.att.set_role(1, "out", operator="Zaid")
        changed = [a for a in self.att.audit(10) if a["action"] == "role-changed"]
        self.assertTrue(changed, "changing a camera role left no audit row")
        self.assertIn("in -> out", changed[0]["detail"])
        self.assertEqual(changed[0]["operator"], "Zaid")

    def test_one_camera_with_a_changed_role_may_flip_within_a_second(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        self.att.set_role(1, "out", operator="Zaid", camera="Door")
        moved = self.att.observe(1, "out", [(self.pid, 0.99)], T + 1, camera="Door")
        self.assertEqual(len(moved), 1, "an operator's deliberate role flip was dropped")

    def test_a_camera_role_survives_a_feed_id_change(self):
        self.att.set_role(1, "in", operator="Zaid", camera="Front Door")
        # After a restart the same camera may be FEED-07: the name still decides.
        self.assertEqual(self.att.role_for(7, "Front Door"), "in")
        self.assertEqual(self.att.role_for(7, "Other Camera"), "sight")
        # Changing the role of the same named camera follows it.
        self.att.set_role(1, "out", operator="Zaid", camera="Front Door")
        self.assertEqual(self.att.role_for(1, "Front Door"), "out")

    def test_unknown_person_and_weak_score_are_not_booked(self):
        outsider = self.mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                                       ("No Code", T, T, T)).lastrowid
        self.assertEqual(self.att.observe(1, "in", [(outsider, 0.99)], T), [])
        self.assertEqual(self.att.observe(1, "in", [(self.pid, 0.10)], T), [])
        self.assertEqual(self.kinds(), [])

    # --------------------------------------------------------- auto checkout
    def test_auto_checkout_closes_once_and_after_the_interval(self):
        self.att.auto_out = 3600.0
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        self.assertEqual(self.att.sweep(now=T + 1800), [], "closed out before the interval")
        closed = self.att.sweep(now=T + 7200)
        self.assertEqual(len(closed), 1)
        self.assertTrue(closed[0]["auto"])
        self.assertAlmostEqual(closed[0]["at"], T + 3600, delta=1)
        self.assertEqual(self.att.sweep(now=T + 9000), [], "the same person was closed out twice")

    def test_two_sweeps_at_the_same_time_close_once(self):
        self.att.auto_out = 1800.0
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        out = []
        barrier = threading.Barrier(2)

        def sweep():
            barrier.wait(timeout=5)
            out.extend(self.att.sweep(now=T + 7200))
        threads = [threading.Thread(target=sweep) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertEqual(len(out), 1)
        self.assertEqual(self.kinds().count("out"), 1)

    # ------------------------------------------------------------- midnight
    def test_a_punch_either_side_of_midnight_keeps_both_timestamps(self):
        late = time.mktime(time.strptime("2026-03-02 23:59:00", "%Y-%m-%d %H:%M:%S"))
        early = time.mktime(time.strptime("2026-03-03 00:01:00", "%Y-%m-%d %H:%M:%S"))
        self.att.observe(1, "in", [(self.pid, 0.99)], late)
        self.att.observe(2, "out", [(self.pid, 0.99)], early)
        got = self.att.events(limit=2)
        self.assertEqual([e["kind"] for e in got], ["out", "in"])
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(got[1]["at"])), DAY)
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(got[0]["at"])), "2026-03-03")
        # The day view separates the records rather than moving one of them.
        self.assertEqual(self.att.day(self.pid, DAY, now=early + 3600)["in_at"], late)

    # ---------------------------------------------------- corrections / manual
    def test_a_correction_keeps_the_original_and_names_the_operator(self):
        first = self.att.observe(1, "in", [(self.pid, 0.99)], T)[0]
        new = self.att.correct_event(first["id"], "wrong camera read", "Zaid", kind="out")
        self.assertEqual(new["kind"], "out")
        self.assertTrue(new["manual"])
        original = self.mem.db.execute("SELECT superseded, kind FROM attendance_events WHERE id=?",
                                       (first["id"],)).fetchone()
        self.assertEqual(original, (1, "in"), "the original punch was edited or deleted")
        self.assertEqual(self.kinds(), ["out"], "the superseded punch is still counted")
        audit = [a for a in self.att.audit(10) if a["action"] == "punch-corrected"]
        self.assertTrue(audit)
        self.assertEqual(audit[0]["operator"], "Zaid")
        self.assertIn(str(first["id"]), audit[0]["detail"])
        self.assertIn(str(new["id"]), audit[0]["detail"])

    def test_a_correction_needs_a_reason_and_an_operator(self):
        first = self.att.observe(1, "in", [(self.pid, 0.99)], T)[0]
        with self.assertRaises(AttendanceError):
            self.att.correct_event(first["id"], "", "Zaid")
        with self.assertRaises(AttendanceError):
            self.att.correct_event(first["id"], "typo", "")
        with self.assertRaises(AttendanceError):
            self.att.correct_event(999999, "no such punch", "Zaid")

    def test_a_correction_cannot_supersede_twice(self):
        first = self.att.observe(1, "in", [(self.pid, 0.99)], T)[0]
        self.att.correct_event(first["id"], "wrong direction", "Zaid", kind="out")
        with self.assertRaises(AttendanceError):
            self.att.correct_event(first["id"], "again", "Zaid", kind="in")

    def test_a_manual_punch_is_separate_from_a_camera_punch(self):
        ev = self.att.manual_punch(self.pid, "in", "camera offline", "Zaid", at=T)
        self.assertTrue(ev["manual"])
        self.assertEqual(self.att.events(limit=1)[0]["operator"], "Zaid")
        self.assertEqual(self.att.events(limit=1)[0]["reason"], "camera offline")
        # A camera that later sees the same entry adds nothing.
        self.assertEqual(self.att.observe(1, "in", [(self.pid, 0.99)], T + 5), [])
        self.assertEqual(self.kinds(), ["in"])

    def test_a_manual_punch_needs_a_reason_and_obeys_order(self):
        with self.assertRaises(AttendanceError):
            self.att.manual_punch(self.pid, "in", "", "Zaid", at=T)
        with self.assertRaises(AttendanceError):
            self.att.manual_punch(self.pid, "out", "left early", "Zaid", at=T)
        self.att.manual_punch(self.pid, "in", "camera offline", "Zaid", at=T)
        with self.assertRaises(AttendanceError):
            self.att.manual_punch(self.pid, "in", "double entry", "Zaid", at=T + 10)

    def test_an_older_manual_punch_is_refused_with_a_hint(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        with self.assertRaises(AttendanceError) as caught:
            self.att.manual_punch(self.pid, "out", "late keying", "Zaid", at=T - 600)
        self.assertIn("Correct the punch", str(caught.exception))

    # ------------------------------------------------------- database failure
    def test_a_failed_insert_leaves_no_event_and_no_audit(self):
        self.mem.db.execute("""CREATE TRIGGER boom BEFORE INSERT ON attendance_events
                               BEGIN SELECT RAISE(ABORT, 'injected write failure'); END""")
        before = self.att.events(limit=10)
        with self.assertRaises(Exception):
            self.att.observe(1, "in", [(self.pid, 0.99)], T)
        self.assertEqual(self.att.events(limit=10), before)
        self.assertEqual(self.mem.db.execute("SELECT COUNT(*) FROM attendance_events").fetchone()[0], 0)
        self.mem.db.execute("DROP TRIGGER boom")

    def test_a_failed_correction_rolls_back_both_rows(self):
        first = self.att.observe(1, "in", [(self.pid, 0.99)], T)[0]
        self.mem.db.execute("""CREATE TRIGGER boom2 BEFORE INSERT ON attendance_events
                               BEGIN SELECT RAISE(ABORT, 'injected write failure'); END""")
        with self.assertRaises(Exception):
            self.att.correct_event(first["id"], "wrong direction", "Zaid", kind="out")
        self.assertEqual(self.mem.db.execute("SELECT superseded FROM attendance_events WHERE id=?",
                                             (first["id"],)).fetchone()[0], 0,
                         "the original was superseded even though the new punch failed")
        self.mem.db.execute("DROP TRIGGER boom2")

    # ---------------------------------------------------- restart and storage
    def test_history_survives_a_restart(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T, camera="Front Door")
        self.att.observe(2, "out", [(self.pid, 0.99)], T + 60)
        self.att.correct_event(self.att.events(limit=1)[0]["id"], "time was wrong", "Zaid", kind="out")
        self.mem.close()
        again = MemoryStore(Path(self.tmp.name))
        self.addCleanup(again.close)
        att2 = Attendance(again)
        got = att2.events(limit=10)
        self.assertEqual(len(got), 2)
        self.assertEqual({e["kind"] for e in got}, {"in", "out"})
        self.assertTrue(any(a["action"] == "punch-corrected" for a in att2.audit(20)))
        self.assertTrue(again.integrity()["ok"])

    def test_a_corrupt_database_is_reported_and_never_deleted(self):
        folder = Path(self.tmp.name) / "corrupt"
        folder.mkdir()
        path = folder / "memory.db"
        path.write_bytes(b"this is not a sqlite database")
        with self.assertRaises(RuntimeError) as caught:
            MemoryStore(folder)
        self.assertIn("cannot be opened", str(caught.exception))
        self.assertTrue(path.exists(), "the damaged database was deleted")
        self.assertEqual(path.read_bytes(), b"this is not a sqlite database")

    def test_a_backup_is_a_consistent_copy(self):
        self.att.observe(1, "in", [(self.pid, 0.99)], T)
        target = Path(self.tmp.name) / "copy" / "memory.db"
        self.mem.backup_to(target)
        copy = MemoryStore(target.parent)
        self.addCleanup(copy.close)
        self.assertEqual(copy.db.execute("SELECT COUNT(*) FROM attendance_events").fetchone()[0], 1)
        self.assertTrue(copy.integrity()["ok"])

    def test_the_integrity_report_is_read_only(self):
        report = self.mem.integrity()
        self.assertTrue(report["ok"])
        self.assertEqual(report["foreign_key_violations"], 0)
        self.assertEqual(report["journal_mode"].lower(), "wal")


if __name__ == "__main__":
    unittest.main(verbosity=2)
