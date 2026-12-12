"""Attendance books only enrolled employees, and only on entry/exit cameras."""
import tempfile
import time
import unittest
from pathlib import Path

from klim.attendance import Attendance, AttendanceError
from klim.memory.store import MemoryStore


def add_face(mem, label="", exemplars=1):
    now = time.time()
    pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                         (label, now, now, now)).lastrowid
    for _ in range(exemplars):
        mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                       (pid, b"", 0.0, 1.0, now))
    return pid


class AttendanceTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.mem = MemoryStore(Path(self.dir.name))
        self.att = Attendance(self.mem)
        self.ann = add_face(self.mem, "Ann")
        self.bob = add_face(self.mem, "Bob")

    def tearDown(self):
        try:
            self.mem.db.close()
        finally:
            self.dir.cleanup()

    def enrol(self, pid=None, name="Ann Lee", code="EMP-001", dept="Floor"):
        return self.att.enrol(self.ann if pid is None else pid, name, code, dept)

    def test_cameras_default_to_sighting_only(self):
        self.assertEqual(self.att.role(7), "sight")
        self.assertEqual(self.att.set_role(7, "in"), "in")
        self.assertEqual(self.att.role(7), "in")
        with self.assertRaises(AttendanceError):
            self.att.set_role(7, "turnstile")

    def test_a_fresh_book_makes_its_first_camera_the_entry_door(self):
        self.assertEqual(self.att.roles(), {})
        self.assertEqual(self.att.first_run_entry([3, 1, 2]), 1)
        self.assertEqual(self.att.roles(), {1: "in"})
        self.assertEqual(self.att.role(2), "sight")

    def test_the_first_run_rule_never_touches_roles_already_set(self):
        self.att.set_role(4, "out")
        self.assertIsNone(self.att.first_run_entry([1, 2]))
        self.assertEqual(self.att.roles(), {4: "out"})
        self.assertEqual(self.att.role(1), "sight")

    def test_an_explicit_sighting_role_counts_as_set(self):
        self.att.set_role(1, "sight")
        self.assertIsNone(self.att.first_run_entry([1, 2]))
        self.assertEqual(self.att.roles(), {1: "sight"})

    def test_the_first_run_rule_sets_one_role_once(self):
        self.assertEqual(self.att.first_run_entry([1, 2]), 1)
        self.assertIsNone(self.att.first_run_entry([2, 1]))
        self.assertEqual(self.att.roles(), {1: "in"})

    def test_the_first_run_rule_needs_a_camera(self):
        self.assertIsNone(self.att.first_run_entry([]))
        self.assertIsNone(self.att.first_run_entry(None))
        self.assertEqual(self.att.roles(), {})

    def test_enrolment_needs_code_name_and_a_learned_face(self):
        with self.assertRaises(AttendanceError):
            self.att.enrol(self.ann, "Ann Lee", "")
        with self.assertRaises(AttendanceError):
            self.att.enrol(self.ann, "  ", "EMP-001")
        blank = add_face(self.mem, "Nameless", exemplars=0)
        with self.assertRaises(AttendanceError):
            self.att.enrol(blank, "Nobody", "EMP-009")
        self.enrol()
        self.assertEqual(self.att.employees()[0]["code"], "EMP-001")
        self.assertEqual(self.att.employees()[0]["department"], "Floor")

    def test_a_code_cannot_be_used_twice(self):
        self.enrol()
        with self.assertRaises(AttendanceError):
            self.att.enrol(self.bob, "Bob", "EMP-001")

    def test_only_employees_move_the_book(self):
        self.att.set_role(1, "in")
        self.assertEqual(self.att.observe(1, "in", [(self.ann, 0.9)], time.time()), [])
        self.enrol()
        moved = self.att.observe(1, "in", [(self.ann, 0.9)], time.time())
        self.assertEqual([e["kind"] for e in moved], ["in"])
        self.assertTrue(self.att.employees()[0]["on_site"])

    def test_repeated_sightings_do_not_duplicate(self):
        self.enrol()
        self.att.set_role(1, "in")
        t = time.time()
        self.att.observe(1, "in", [(self.ann, 0.9)], t)
        self.assertEqual(self.att.observe(1, "in", [(self.ann, 0.9)], t + 60), [])
        self.assertEqual(len(self.att.events()), 1)

    def test_exit_closes_an_open_entry_and_a_return_reopens_it(self):
        self.enrol()
        t = time.time()
        self.att.set_role(1, "in")
        self.att.set_role(2, "out")
        self.att.observe(1, "in", [(self.ann, 0.9)], t)
        self.assertEqual(self.att.observe(2, "out", [(self.ann, 0.9)], t + 600)[0]["kind"], "out")
        self.assertFalse(self.att.employees()[0]["on_site"])
        self.assertEqual(self.att.observe(1, "in", [(self.ann, 0.9)], t + 900)[0]["kind"], "in")
        self.assertTrue(self.att.employees()[0]["on_site"])

    def test_an_exit_camera_cannot_book_out_someone_who_never_came_in(self):
        self.enrol()
        self.att.set_role(2, "out")
        self.assertEqual(self.att.observe(2, "out", [(self.ann, 0.9)], time.time()), [])
        self.assertEqual(self.att.events(), [])

    def test_sighting_cameras_and_weak_matches_are_ignored(self):
        self.enrol()
        t = time.time()
        self.att.set_role(3, "sight")
        self.assertEqual(self.att.observe(3, "sight", [(self.ann, 0.99)], t), [])
        self.att.set_role(1, "in")
        self.assertEqual(self.att.observe(1, "in", [(self.ann, 0.10)], t), [])
        self.assertEqual(self.att.events(), [])

    def test_a_weak_identity_is_not_booked(self):
        self.enrol()
        self.att.set_role(1, "in")
        t = time.time()
        self.assertEqual(self.att.observe(1, "in", [(self.ann, 0.44)], t, min_score=0.52), [])
        moved = self.att.observe(1, "in", [(self.ann, 0.61)], t + 1, min_score=0.52)
        self.assertEqual([e["kind"] for e in moved], ["in"])

    def test_auto_checkout_closes_after_the_limit(self):
        self.enrol()
        t = time.time()
        self.att.set_role(1, "in")
        self.att.observe(1, "in", [(self.ann, 0.9)], t)
        self.assertEqual(self.att.sweep(t + 3600), [])
        closed = self.att.sweep(t + self.att.auto_out + 60)
        self.assertEqual([e["kind"] for e in closed], ["out"])
        self.assertTrue(closed[0]["auto"])
        self.assertFalse(self.att.employees()[0]["on_site"])

    def test_a_sighting_keeps_them_on_site(self):
        self.enrol()
        t = time.time()
        self.att.set_role(1, "in")
        self.att.observe(1, "in", [(self.ann, 0.9)], t)
        self.mem.db.execute("INSERT INTO sightings(person_id, kind, source, start, end, frames, score) "
                            "VALUES(?,?,?,?,?,?,?)", (self.ann, "live", "CAM", t, t + 7200, 10, 0.9))
        self.assertEqual(self.att.sweep(t + 7201), [])
        self.assertEqual(len(self.att.sweep(t + 7200 + self.att.auto_out)), 1)

    def test_removing_from_the_roster_stops_the_book(self):
        self.enrol()
        self.att.set_role(1, "in")
        self.att.observe(1, "in", [(self.ann, 0.9)], time.time())
        self.att.unenrol(self.ann)
        self.assertEqual(self.att.employees(), [])
        self.assertEqual(self.att.observe(1, "in", [(self.ann, 0.9)], time.time() + 60), [])

    def test_state_reports_the_day(self):
        self.enrol()
        self.enrol(self.bob, "Bob Ray", "EMP-002", "Gate")
        self.att.set_role(1, "in")
        self.att.observe(1, "in", [(self.ann, 0.9), (self.bob, 0.9)], time.time())
        s = self.att.state()
        self.assertEqual(s["enrolled"], 2)
        self.assertEqual(s["on_site"], 2)
        self.assertEqual(s["today_in"], 2)
        self.assertEqual(s["roles"], {"1": "in"})
        self.assertEqual(len(s["candidates"]), 0)
        self.assertEqual({e["code"] for e in s["employees"]}, {"EMP-001", "EMP-002"})


def ts(day: str, hh: int, mm: int = 0) -> float:
    y, m, d = [int(x) for x in day.split("-")]
    return time.mktime((y, m, d, hh, mm, 0, 0, 0, -1))


class ShiftTest(unittest.TestCase):
    """A shift policy turns punches into attendance: late, absent, leave, overtime."""

    MON = "2026-03-02"
    TUE = "2026-03-03"
    SAT = "2026-03-07"

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.mem = MemoryStore(Path(self.dir.name))
        self.att = Attendance(self.mem)
        self.ann = add_face(self.mem, "Ann")
        self.bob = add_face(self.mem, "Bob")
        self.att.enrol(self.ann, "Ann Lee", "EMP-001", "Floor")
        self.att.enrol(self.bob, "Bob Ray", "EMP-002", "Gate")
        self.att.save_settings("09:00", "17:30", 10, [0, 1, 2, 3, 4], 4)

    def tearDown(self):
        try:
            self.mem.db.close()
        finally:
            self.dir.cleanup()

    def punch(self, pid, kind, when):
        self.att._record(pid, kind, when, 1, "test camera", 0.9)

    def row(self, report, code="EMP-001"):
        return next(r for r in report["rows"] if r["code"] == code)

    def test_settings_defaults_persist_and_validate(self):
        self.assertEqual(self.att.settings()["days"], [0, 1, 2, 3, 4])
        self.att.save_settings("08:30", "17:00", 5, [0, 1, 2, 3, 4, 5], 6)
        self.assertEqual(self.att.settings()["start_text"], "08:30")
        self.assertEqual(self.att.settings()["days"], [0, 1, 2, 3, 4, 5])
        self.assertEqual(self.att.auto_out, 6 * 3600.0)
        again = Attendance(self.mem)
        self.assertEqual(again.settings()["end_text"], "17:00")
        self.assertEqual(again.settings()["grace"], 5)
        self.assertEqual(again.auto_out, 6 * 3600.0)
        ok_days, ok_hours = [0, 1, 2, 3, 4], 4
        for bad in (("25:00", "17:00", 5, ok_days, ok_hours), ("17:00", "08:00", 5, ok_days, ok_hours),
                    ("09:00", "17:00", 999, ok_days, ok_hours), ("09:00", "17:00", 5, "", ok_hours),
                    ("09:00", "17:00", 5, ok_days, 0.1), ("nine", "17:00", 5, ok_days, ok_hours)):
            with self.assertRaises(AttendanceError):
                self.att.save_settings(*bad)

    def test_late_early_and_worked_hours(self):
        self.punch(self.ann, "in", ts(self.MON, 9, 20))
        self.punch(self.ann, "out", ts(self.MON, 17, 0))
        facts = self.att.day(self.ann, self.MON, now=ts(self.MON, 18))
        self.assertEqual(facts["status"], "present")
        self.assertEqual(facts["late"], 10 * 60)
        self.assertEqual(facts["early"], 30 * 60)
        self.assertEqual(facts["worked"], (7 * 3600 + 40 * 60))
        self.assertEqual(facts["overtime"], 0)

    def test_inside_grace_is_on_time_and_long_days_are_overtime(self):
        self.punch(self.ann, "in", ts(self.MON, 9, 8))
        self.punch(self.ann, "out", ts(self.MON, 18, 0))
        facts = self.att.day(self.ann, self.MON, now=ts(self.MON, 19))
        self.assertEqual(facts["late"], 0)
        self.assertEqual(facts["early"], 0)
        self.assertEqual(facts["worked"], ts(self.MON, 18) - ts(self.MON, 9, 8))
        self.assertEqual(facts["overtime"], facts["worked"] - 8.5 * 3600)

    def test_a_workday_with_no_punch_is_absent_and_the_weekend_is_off(self):
        self.assertEqual(self.att.day(self.ann, self.MON)["status"], "absent")
        sat = self.att.day(self.ann, self.SAT)
        self.assertEqual(sat["status"], "off")
        self.assertFalse(sat["scheduled"])

    def test_today_is_pending_until_the_shift_ends(self):
        early = self.att.day(self.ann, self.TUE, now=ts(self.TUE, 10, 0))
        self.assertEqual(early["status"], "pending")
        self.assertEqual(early["late"], 0)
        late = self.att.day(self.ann, self.TUE, now=ts(self.TUE, 18, 0))
        self.assertEqual(late["status"], "absent")
        report = self.att.report("2026-03", now=ts(self.TUE, 10, 0))
        ann = next(r for r in report["rows"] if r["code"] == "EMP-001")
        self.assertEqual(ann["scheduled"], 2)  # Monday and Tuesday elapsed
        self.assertEqual(ann["absent"], 1)     # Monday; Tuesday is still running

    def test_csv_export_neutralises_spreadsheet_formulas(self):
        self.att.enrol(self.bob, "=HYPERLINK(1)", "EMP-777")
        self.att.set_day(self.bob, self.MON, note="@cmd")
        path = self.att.export_csv("2026-03", folder=Path(self.dir.name) / "csv")
        text = Path(path).read_text(encoding="utf-8")
        self.assertIn("'=HYPERLINK(1)", text)
        self.assertIn("'@cmd", text)

    def test_leave_replaces_absence(self):
        self.att.set_day(self.ann, self.MON, leave="leave")
        facts = self.att.day(self.ann, self.MON)
        self.assertEqual(facts["status"], "leave")
        report = self.att.report("2026-03")
        ann = next(r for r in report["rows"] if r["code"] == "EMP-001")
        self.assertEqual(ann["leave"], 1)
        self.assertEqual(ann["absent"], ann["scheduled"] - 1)
        day = self.att.report("2026-03", self.ann)["days_list"][1]
        self.assertEqual(day["status"], "leave")
        self.assertEqual(day["worked"], 0)
        with self.assertRaises(AttendanceError):
            self.att.set_day(self.ann, self.MON, leave="holiday")

    def test_a_holiday_turns_a_workday_into_a_day_off(self):
        self.att.set_holiday(self.MON, "Founders Day")
        self.assertEqual(self.att.day(self.ann, self.MON)["status"], "off")
        self.assertIn(self.MON, self.att.holidays("2026-03-01", "2026-03-31"))
        self.att.clear_holiday(self.MON)
        self.assertEqual(self.att.day(self.ann, self.MON)["status"], "absent")

    def test_a_missing_punch_can_be_corrected(self):
        self.punch(self.ann, "out", ts(self.MON, 17, 0))
        self.assertEqual(self.att.day(self.ann, self.MON)["status"], "absent")
        self.att.set_day(self.ann, self.MON, in_hm="09:00", out_hm="17:00", note="forgot to clock in")
        facts = self.att.day(self.ann, self.MON, now=ts(self.MON, 18))
        self.assertEqual(facts["status"], "present")
        self.assertEqual(facts["worked"], 8 * 3600)
        self.assertTrue(facts["manual"])
        self.assertEqual(facts["note"], "forgot to clock in")
        self.att.clear_day(self.ann, self.MON)
        self.assertEqual(self.att.day(self.ann, self.MON)["status"], "absent")

    def test_corrections_are_validated(self):
        for kwargs in ({"in_hm": "9"}, {"out_hm": "25:00"}, {"in_hm": "17:00", "out_hm": "09:00"}):
            with self.assertRaises(AttendanceError):
                self.att.set_day(self.ann, self.MON, **kwargs)
        with self.assertRaises(AttendanceError):
            self.att.set_day(9999, self.MON, in_hm="09:00")
        with self.assertRaises(AttendanceError):
            self.att.day(self.ann, "02-03-2026")

    def test_report_counts_the_month(self):
        self.punch(self.ann, "in", ts(self.MON, 9, 0))
        self.punch(self.ann, "out", ts(self.MON, 17, 30))
        self.punch(self.ann, "in", ts(self.TUE, 9, 0))
        self.punch(self.ann, "out", ts(self.TUE, 17, 30))
        self.punch(self.bob, "in", ts(self.MON, 9, 40))
        self.punch(self.bob, "out", ts(self.MON, 17, 30))
        self.att.set_day(self.bob, self.TUE, leave="sick")
        report = self.att.report("2026-03")
        rows = {r["code"]: r for r in report["rows"]}
        self.assertEqual(rows["EMP-001"]["present"], 2)
        self.assertEqual(rows["EMP-001"]["late"], 0)
        self.assertEqual(rows["EMP-001"]["absent"], report["days"] - 2 - rows["EMP-001"]["off"])
        self.assertEqual(rows["EMP-002"]["late"], 1)
        self.assertEqual(rows["EMP-002"]["leave"], 1)
        self.assertEqual(report["totals"]["present"], 3)
        self.assertAlmostEqual(report["totals"]["worked"], 2 * 8.5 * 3600 + (7 * 3600 + 50 * 60), places=0)

    def test_a_profile_that_joins_mid_month_is_not_absent_before_it(self):
        self.punch(self.ann, "in", ts(self.MON, 9, 0))
        self.punch(self.ann, "out", ts(self.MON, 17, 30))
        self.mem.db.execute("UPDATE persons SET created=? WHERE id=?", (ts(self.TUE, 12, 0), self.bob))
        report = self.att.report("2026-03", now=ts("2026-03-05", 18, 0))
        bob = {r["code"]: r for r in report["rows"]}["EMP-002"]
        self.assertEqual(bob["scheduled"], 3)  # Tue-Thu; Monday predates the profile
        self.assertEqual(bob["absent"], 3)

    def test_report_detail_lists_every_elapsed_day(self):
        self.punch(self.ann, "in", ts(self.MON, 9, 0))
        self.punch(self.ann, "out", ts(self.MON, 17, 30))
        detail = self.att.report("2026-03", self.ann)
        self.assertEqual(detail["person"], self.ann)
        first = detail["days_list"][0]
        self.assertEqual(first["day"], "2026-03-01")
        self.assertEqual(len(detail["days_list"]), 31)
        monday = detail["days_list"][1]
        self.assertEqual(monday["status"], "present")
        with self.assertRaises(AttendanceError):
            self.att.set_report("March")

    def test_report_refreshes_when_a_punch_arrives(self):
        now = ts(self.TUE, 18)
        before = self.row(self.att.report("2026-03", now=now))
        self.assertEqual(before["present"], 0)
        self.punch(self.ann, "in", ts(self.MON, 9))
        self.punch(self.ann, "out", ts(self.MON, 17, 30))
        after = self.row(self.att.report("2026-03", now=now))
        self.assertEqual(after["present"], 1)
        self.assertIsNot(before, after)

    def test_report_refreshes_when_a_day_is_corrected(self):
        now = ts(self.TUE, 18)
        first = self.row(self.att.report("2026-03", now=now))
        self.assertEqual((first["absent"], first["leave"]), (2, 0))
        self.att.set_day(self.ann, self.MON, leave="leave")
        second = self.row(self.att.report("2026-03", now=now))
        self.assertEqual((second["absent"], second["leave"]), (1, 1))
        self.assertIsNot(first, second)

    def test_report_refreshes_when_the_shift_changes(self):
        now = ts(self.TUE, 18)
        self.punch(self.ann, "in", ts(self.MON, 9, 30))
        self.punch(self.ann, "out", ts(self.MON, 17, 30))
        self.assertEqual(self.row(self.att.report("2026-03", now=now))["late"], 1)
        self.att.save_settings("10:00", "18:00", 10, [0, 1, 2, 3, 4], 4)
        after = self.row(self.att.report("2026-03", now=now))
        self.assertEqual(after["late"], 0)
        self.assertEqual(after["present"], 1)

    def test_report_refreshes_when_the_minute_rolls_over(self):
        self.punch(self.ann, "in", ts(self.MON, 9))
        ten = self.att.report("2026-03", self.ann, now=ts(self.MON, 10))
        self.assertEqual(ten["days_list"][-1]["worked"], 3600)
        same_minute = self.att.report("2026-03", self.ann, now=ts(self.MON, 10))
        self.assertIs(same_minute, ten)          # one build per minute is the whole point
        later = self.att.report("2026-03", self.ann, now=ts(self.MON, 10, 1))
        self.assertEqual(later["days_list"][-1]["worked"], 3660)
        self.assertIsNot(later, ten)

    def test_csv_export_writes_days_and_totals(self):
        self.punch(self.ann, "in", ts(self.MON, 9, 0))
        self.punch(self.ann, "out", ts(self.MON, 17, 30))
        path = self.att.export_csv("2026-03", folder=self.dir.name)
        text = Path(path).read_text(encoding="utf-8")
        self.assertIn("Employee,Code,Department,Day,Status,In,Out", text.splitlines()[0])
        self.assertIn("Ann Lee,EMP-001,Floor,2026-03-02,present,09:00,17:30,8.5", text)
        self.assertIn("Scheduled,Present,Late,Absent", text)
        self.assertTrue(Path(path).name.endswith("2026-03.csv"))

    def test_state_carries_the_shift_and_an_open_report(self):
        self.att.set_report("2026-03")
        state = self.att.state()
        self.assertEqual(state["settings"]["start"], "09:00")
        self.assertEqual(state["settings"]["days"], [0, 1, 2, 3, 4])
        self.assertEqual(state["report"]["month"], "2026-03")
        self.assertEqual(len(state["report"]["rows"]), 2)
        self.att.set_report("")
        self.assertIsNone(self.att.state()["report"])


if __name__ == "__main__":
    unittest.main()
