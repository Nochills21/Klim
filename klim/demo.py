"""Demo mode: a separate book, a marked roster and no production data.

`klim --demo` points every writable path at `%LOCALAPPDATA%\\Klim-Demo` before the app
opens anything, so the normal book, face memory, keys and LAN certificate are never
read or changed. The roster below is inserted once, with fake names and codes only.
No face data is invented: attendance faces are learned from the approved test clip, or
a punch is entered by hand and marked manual, as in normal operation.
"""
from __future__ import annotations

import time

ROSTER = (
    ("DEMO-001", "Demo Alpha", "Demo site"),
    ("DEMO-002", "Demo Bravo", "Demo site"),
    ("DEMO-003", "Demo Charlie", "Demo site"),
)


def seed(memory, attendance) -> int:
    """Add the marked demo roster once. Returns how many rows were added."""
    added = 0
    now = time.time()
    with memory._lock:
        for code, name, dept in ROSTER:
            row = memory.db.execute("SELECT id FROM persons WHERE emp_code=?", (code,)).fetchone()
            if row is not None:
                continue
            memory.db.execute(
                "INSERT INTO persons(label, created, first_seen, last_seen, emp_code, department) "
                "VALUES(?,?,?,?,?,?)", (name, now, now, now, code, dept))
            added += 1
        if added:
            attendance._audit("demo-roster", f"{added} sample employees inserted; no production data",
                              operator="demo")
    return added


def demo_dir(base) -> str:
    """The only folder demo mode may write to."""
    return str(base / "Klim-Demo")
