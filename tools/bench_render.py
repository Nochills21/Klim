"""Measure the UI frame conversion path: old BGRA conversion vs direct BGR888.

    .venv/Scripts/python.exe tools/bench_render.py
"""
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtGui import QImage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent


def old_path(frame, tw, th):
    f = cv2.resize(frame, (tw, th), interpolation=cv2.INTER_AREA)
    rgba = cv2.cvtColor(f, cv2.COLOR_BGR2BGRA)
    return QImage(rgba.data, tw, th, rgba.strides[0], QImage.Format_RGB32)


def new_path(frame, tw, th):
    f = cv2.resize(frame, (tw, th), interpolation=cv2.INTER_AREA)
    return QImage(f.data, tw, th, f.strides[0], QImage.Format_BGR888)


def main():
    src = cv2.imread(str(ROOT / "tests" / "data" / "lena.jpg"))
    frame = cv2.resize(src, (1280, 720))
    out = {"source": "1280x720 -> 960x540", "n": 300}
    for name, fn in (("old_bgra", old_path), ("new_bgr888", new_path)):
        fn(frame, 960, 540)
        times = []
        for _ in range(300):
            t = time.perf_counter()
            fn(frame, 960, 540)
            times.append((time.perf_counter() - t) * 1e3)
        out[name] = {"mean_ms": round(statistics.fmean(times), 3),
                     "p95_ms": round(sorted(times)[284], 3)}
    out["saved_ms_per_view"] = round(out["old_bgra"]["mean_ms"] - out["new_bgr888"]["mean_ms"], 3)
    # Projection only: paint happens when a view gets a new processed frame, so the
    # rate is the analysis rate, not the 60 Hz UI timer.
    out["cpu_s_saved_at_8_views_9fps"] = round(out["saved_ms_per_view"] * 8 * 9 / 1000, 3)
    print(np.__version__)
    for k, v in out.items():
        print(k, v)


if __name__ == "__main__":
    main()
