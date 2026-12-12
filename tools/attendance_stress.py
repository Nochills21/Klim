"""Measure duplicate entry punches before and after atomic booking.

`naive` reproduces the old observe(): read the last punch, then insert, with no
transaction. `atomic` calls Attendance.observe(), which reads and writes inside one
BEGIN IMMEDIATE. Both run the same 8-thread barrier test on the same database shape.

    python tools/attendance_stress.py --threads 8 --rounds 10
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from klim.attendance import Attendance
from klim.memory import secure
from klim.memory.store import MemoryStore

T0 = time.mktime(time.strptime("2026-03-02 09:00:00", "%Y-%m-%d %H:%M:%S"))


def employ(mem, att, name, code):
    pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                         (name, T0, T0, T0)).lastrowid
    blob = secure.protect(np.zeros(mem.th.dim, np.float32).tobytes())
    mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                   (pid, blob, 0.0, 1.0, T0))
    att.enrol(pid, name, code, "Floor")
    return pid


def count_entries(mem, pid) -> int:
    return mem.db.execute("SELECT COUNT(*) FROM attendance_events WHERE person_id=? AND kind='in'",
                          (pid,)).fetchone()[0]


def run(work, pid, threads):
    barrier = threading.Barrier(threads)
    errors = []

    def one(i):
        try:
            barrier.wait(timeout=10)
            work(pid, i)
        except Exception as e:  # pragma: no cover
            errors.append(repr(e))

    ts = [threading.Thread(target=one, args=(i,)) for i in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--rounds", type=int, default=10)
    args = ap.parse_args()
    result = {"threads": args.threads, "rounds": args.rounds}
    with tempfile.TemporaryDirectory() as tmp:
        mem = MemoryStore(Path(tmp))
        att = Attendance(mem)
        # The old code path: SELECT last, then INSERT, with no unit of work.
        def naive(pid, i):
            # Exactly the old shape: one lock around the read, one around the write, and
            # a gap between them where another camera's read sees the old state.
            for r in range(args.rounds):
                with mem._lock:
                    last = mem.db.execute("SELECT kind, at FROM attendance_events WHERE person_id=? "
                                          "AND superseded=0 ORDER BY at DESC, id DESC LIMIT 1",
                                          (pid,)).fetchone()
                time.sleep(0.002)
                if last is None or last[0] != "in":
                    with mem._lock:
                        mem.db.execute("INSERT INTO attendance_events(person_id, kind, at, feed_id, source, "
                                       "score, auto, manual, created) VALUES(?,?,?,?,?,?,0,0,?)",
                                       (pid, "in", T0, i + 1, "entry camera", 0.99, time.time()))

        pid = employ(mem, att, "Naive", "N-001")
        errors = run(naive, pid, args.threads)
        result["naive_errors"] = errors
        result["naive_entries"] = count_entries(mem, pid)
        result["naive_duplicates"] = max(0, result["naive_entries"] - 1)

        def atomic(pid, i):
            for r in range(args.rounds):
                att.observe(i + 1, "in", [(pid, 0.99)], T0, camera=f"door-{i}")
                time.sleep(0.001)

        pid2 = employ(mem, att, "Atomic", "A-001")
        errors = run(atomic, pid2, args.threads)
        result["atomic_errors"] = errors
        result["atomic_entries"] = count_entries(mem, pid2)
        result["atomic_duplicates"] = max(0, result["atomic_entries"] - 1)
        result["audit_late"] = mem.db.execute(
            "SELECT COUNT(*) FROM attendance_audit WHERE action='late-observation'").fetchone()[0]
        mem.close()
    print(json.dumps(result, indent=2))
    return 1 if result["atomic_duplicates"] else 0


if __name__ == "__main__":
    sys.exit(main())
