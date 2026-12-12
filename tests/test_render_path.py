"""The direct BGR888 draw must produce the same pixels as the old BGRA path."""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from klim.ui.viewport import draw_frame

DATA = Path(__file__).parent / "data"


def render(draw) -> np.ndarray:
    img = QImage(320, 180, QImage.Format_RGB32)
    img.fill(0)
    p = QPainter(img)
    draw(p)
    p.end()
    ptr = img.constBits()
    arr = np.frombuffer(ptr, np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4).copy()
    return arr[:, : img.width(), :3]


class RenderPathTest(unittest.TestCase):
    def setUp(self):
        frame = cv2.resize(cv2.imread(str(DATA / "lena.jpg")), (640, 360))
        self.frame = frame
        self.target = QRectF(0, 0, 320, 180)

    def test_bgr888_matches_bgra_pixels(self):
        shown = render(lambda p: draw_frame(p, self.frame.copy(), self.target))

        def old(p):
            f = self.frame.copy()
            fh, fw = f.shape[:2]
            f = cv2.resize(f, (320, 180), interpolation=cv2.INTER_AREA)
            rgba = cv2.cvtColor(f, cv2.COLOR_BGR2BGRA)
            q = QImage(rgba.data, 320, 180, rgba.strides[0], QImage.Format_RGB32)
            p.drawImage(QPointF(0, 0), q)

        expected = render(old)
        self.assertEqual(shown.shape, expected.shape)
        diff = np.abs(shown.astype(np.int16) - expected.astype(np.int16))
        self.assertLessEqual(int(diff.max()), 2, "channel order or scaling changed")
        self.assertLess(float(diff.mean()), 0.2)

    def test_gray_frame_still_draws(self):
        gray = cv2.cvtColor(self.frame, cv2.COLOR_BGR2GRAY)
        out = render(lambda p: draw_frame(p, gray, self.target))
        self.assertGreater(int(out.max()), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
