"""The stillness check: a photo stays still, a person does not.

The last tests are the measurement the default threshold is set from: the real
analyser is run on a real JPEG under the motion a hand gives it (a pixel of
tremor, a slow tilt) and the landmark residual must stay under the threshold. If
that floor ever climbs into the threshold, a printout starts counting as live,
so the numbers are pinned here.
"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.analysis.liveness import Liveness, LivenessSettings
from klim.analysis.pipeline import Face

DATA = Path(__file__).parent / "data"


def mesh(n: int = 468, seed: int = 0) -> np.ndarray:
    """A face-shaped point cloud: an ellipse in the image plane, unit RMS radius."""
    rng = np.random.default_rng(seed)
    a = np.linspace(0.0, 2 * np.pi, n, endpoint=False)
    return np.stack([np.cos(a), 1.2 * np.sin(a), rng.normal(0.0, 0.1, n)], axis=1)


def face(points, blend=None) -> Face:
    return Face(box=np.array([100, 100, 120, 140], np.float32), score=0.99,
                kps=np.zeros((5, 2), np.float32), truncated=False,
                mesh=np.asarray(points, np.float64), blend=blend or {})


def rigid(points, angle: float, scale: float, dx: float, dy: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    out = np.asarray(points, np.float64).copy()
    out[:, 0] = points[:, 0] * c - points[:, 1] * s
    out[:, 1] = points[:, 0] * s + points[:, 1] * c
    out *= scale
    out[:, 0] += dx
    out[:, 1] += dy
    return out


class StillnessTest(unittest.TestCase):
    def check(self, frames, settings=None):
        """Observe frames at 10 fps and return the verdict after the window."""
        live = Liveness(settings or LivenessSettings())
        for i, f in enumerate(frames):
            live.observe("track", f, 100.0 + i / 10.0)
        return live.verdict("track", 100.0 + (len(frames) - 1) / 10.0)

    def test_a_still_photo_is_not_live(self):
        v = self.check([face(mesh()) for _ in range(20)])
        self.assertFalse(v["live"], v)
        self.assertAlmostEqual(v["motion"], 0.0, places=6)
        self.assertIn("picture", v["why"])

    def test_a_waved_printout_is_not_live(self):
        # Same photo, tilted, turned and moved closer and further: rigid motion only.
        frames = [face(rigid(mesh(), 0.25 * i, 1.0 + 0.02 * i, 7 * i, -4 * i)) for i in range(20)]
        v = self.check(frames)
        self.assertFalse(v["live"], v)
        self.assertLess(v["motion"], 1e-6, "rigid motion left a residual: the check is not pose-invariant")

    def test_a_face_that_moves_is_live(self):
        rng = np.random.default_rng(5)
        base = mesh()
        frames = [face(base + rng.normal(0.0, 0.02, base.shape)) for _ in range(20)]
        v = self.check(frames)
        self.assertTrue(v["live"], v)
        self.assertGreater(v["motion"], 0.025)
        self.assertIn("moved", v["why"])

    def test_a_blink_is_enough_on_a_still_face(self):
        closed = {"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.9}
        frames = [face(mesh(), closed if i == 10 else None) for i in range(20)]
        v = self.check(frames)
        self.assertTrue(v["live"], v)
        self.assertEqual(v["blinks"], 1)
        self.assertEqual(v["why"], "blinked")

    def test_one_blink_is_counted_once_not_per_frame(self):
        closed = {"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.9}
        frames = [face(mesh(), closed if 8 <= i <= 12 else None) for i in range(20)]
        self.assertEqual(self.check(frames)["blinks"], 1)

    def test_a_glance_is_not_enough_evidence(self):
        v = self.check([face(mesh()) for _ in range(3)])
        self.assertFalse(v["live"], v)
        self.assertEqual(v["why"], "warming up")

    def test_no_mesh_is_reported_unchecked_rather_than_denied(self):
        v = self.check([Face(box=np.array([0, 0, 50, 50], np.float32), score=0.9,
                             kps=np.zeros((5, 2), np.float32), truncated=False, mesh=None)] * 20)
        self.assertTrue(v["unchecked"], v)
        self.assertEqual(v["why"], "no landmarks to judge (mesh off or face too small)")

    def test_the_switch_turns_the_check_off(self):
        v = self.check([face(mesh()) for _ in range(20)], LivenessSettings(enabled=False))
        self.assertTrue(v["live"], v)
        self.assertEqual(v["why"], "check disabled")


class RealStillTest(unittest.TestCase):
    """A real photo, moved as much as a hand moves it, stays under the threshold."""

    @classmethod
    def setUpClass(cls):
        import cv2
        from klim.analysis.pipeline import AnalysisSettings, FaceAnalyzer
        cls.cv2 = cv2
        cls.settings = AnalysisSettings()
        cls.analyzer = FaceAnalyzer(prefer_gpu=False)
        cls.photo = cv2.imread(str(DATA / "lena.jpg"))
        cls.addClassCleanup(cls.analyzer.close)

    def canvas(self, scale=1.0, dx=0, dy=0, angle=0.0):
        cv2 = self.cv2
        out = np.full((720, 1280, 3), 45, np.uint8)
        img = cv2.resize(self.photo, None, fx=scale, fy=scale)
        if angle:
            h, w = img.shape[:2]
            m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
            img = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=(45, 45, 45))
        h, w = img.shape[:2]
        x, y = 240 + dx, 60 + dy
        out[y:y + h, x:x + w] = img[:720 - y, :1280 - x]
        return out

    def measure(self, poses, label):
        live = Liveness()
        for i, kw in enumerate(poses):
            res = self.analyzer.analyze(self.canvas(**kw), self.settings)
            self.assertTrue(res.faces, "the test photo stopped being detected at %s" % (kw,))
            live.observe("photo", res.faces[0], 200.0 + i / 10.0)
        v = live.verdict("photo", 200.0 + (len(poses) - 1) / 10.0)
        print("\n  %-22s frames=%d motion=%.5f live=%s" % (label, v["frames"], v["motion"], v["live"]))
        return v

    def assert_picture(self, v, label):
        self.assertFalse(v["live"], "%s read as live: %s" % (label, v))
        self.assertLess(v["motion"], LivenessSettings().motion,
                        "%s came within the motion threshold" % label)

    def test_a_photo_that_never_moves_is_a_picture(self):
        v = self.measure([{}] * 20, "identical frames")
        self.assert_picture(v, "a photo held perfectly still")
        self.assertIn("picture", v["why"])

    def test_a_photo_with_a_hand_tremor_is_a_picture(self):
        v = self.measure([{"dx": (i % 3) - 1, "dy": i % 2} for i in range(20)], "1px hand tremor")
        self.assert_picture(v, "a photo with a hand tremor")

    def test_a_photo_being_tilted_is_a_picture(self):
        v = self.measure([{"angle": 5.0 * ((i % 3) - 1)} for i in range(20)], "slow tilt")
        self.assert_picture(v, "a photo being tilted")


if __name__ == "__main__":
    unittest.main()
