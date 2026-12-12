"""The gate books a recognised face only when the presentation check agrees.

Drives Hub.tick with a fake feed carrying TrackViews: first a still photo of an
enrolled employee (the attack), then the same face with real frame-to-frame
movement, then a face the analyser gave no landmarks for.
"""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.analysis.pipeline import Face
from klim.attendance import Attendance
from klim.core.feed import TrackView
from klim.core.hub import Hub
from klim.memory.store import MemoryStore

EMP = "EMP-001"


def mesh(seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    a = np.linspace(0.0, 2 * np.pi, 468, endpoint=False)
    return np.stack([np.cos(a), 1.2 * np.sin(a), rng.normal(0.0, 0.1, 468)], axis=1)


def a_face(points) -> Face:
    return Face(box=np.array([100.0, 100.0, 120.0, 140.0], np.float32), score=0.99,
                kps=np.zeros((5, 2), np.float32), truncated=False, mesh=points)


def a_track(face, person_id) -> TrackView:
    return TrackView(id=1, label="S01", state="active", box=np.array([100, 100, 120, 140], np.float32),
                     face=face, visible=True, trail=(), velocity=np.zeros(2, np.float32),
                     first_seen=time.time() - 5, last_seen=time.time(), frames_seen=40,
                     reacquired=0, suppressed=False, person_id=person_id, person_score=0.99,
                     memory_state="known")


class FakeFeed:
    """Just enough of Feed for Hub.tick: an id, a tracking flag and a fresh result."""

    def __init__(self, tracks, fid=1):
        self.id = fid
        self.tracking = True
        self.tracks = tracks

    def latest(self):
        return SimpleNamespace(tracks=self.tracks, t=time.monotonic() - 0.02)


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mem = MemoryStore(Path(self.tmp.name))
        self.addCleanup(self.mem.close)
        self.att = Attendance(self.mem)
        pid = self.mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) "
                                  "VALUES(?,?,?,?)", ("Ann Lee", time.time(), time.time(), time.time())).lastrowid
        self.mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                            (pid, b"", 0.0, 1.0, time.time()))
        self.att.enrol(pid, "Ann Lee", EMP, "Floor")
        self.att.set_role(1, "in")
        self.pid = pid

        self.hub = Hub()
        self.hub.memory = self.mem
        self.hub.attendance = self.att
        # Short windows so the test does not have to stand still for two seconds.
        self.hub.liveness.settings.window = 0.25
        self.hub.liveness.settings.min_span = 0.1
        self.hub.liveness.settings.min_frames = 3

    def run_feed(self, make_face, ticks: int = 8, gap: float = 0.05):
        """Tick a feed whose face is rebuilt per frame, as the analyser would."""
        for _ in range(ticks):
            feed = FakeFeed([a_track(make_face(), self.pid)])
            self.hub.feeds = {feed.id: feed}
            self.hub.tick()
            time.sleep(gap)
        return [e["kind"] for e in self.att.events()]

    def test_a_still_photo_of_an_employee_books_nothing(self):
        kinds = self.run_feed(lambda: a_face(mesh()))
        self.assertEqual(kinds, [], "a printout of Ann booked her in")
        reason = next(iter(self.hub._pad_said.values()), "")
        self.assertIn("picture", reason, "the gate did not record why it refused")

    def test_the_same_face_that_moves_is_booked(self):
        rng = np.random.default_rng(11)
        base = mesh()
        kinds = self.run_feed(lambda: a_face(base + rng.normal(0.0, 0.03, base.shape)))
        self.assertEqual(kinds, ["in"], "a live face was not booked")

    def test_without_landmarks_the_gate_still_books_and_says_so(self):
        kinds = self.run_feed(lambda: a_face(None))
        self.assertEqual(kinds, ["in"], "turning landmarks off broke booking entirely")

    def test_a_photo_is_not_booked_even_while_it_is_waved(self):
        def waved(i):
            c, s = np.cos(0.2 * i), np.sin(0.2 * i)
            m = mesh().copy()
            x, y = m[:, 0].copy(), m[:, 1].copy()
            m[:, 0] = x * c - y * s + 9 * i
            m[:, 1] = x * s + y * c - 5 * i
            return m
        kinds = []
        feed = None
        for i in range(8):
            feed = FakeFeed([a_track(a_face(waved(i)), self.pid)])
            self.hub.feeds = {feed.id: feed}
            self.hub.tick()
            time.sleep(0.05)
        kinds = [e["kind"] for e in self.att.events()]
        self.assertEqual(kinds, [], "waving a printout was read as movement")


if __name__ == "__main__":
    unittest.main()
