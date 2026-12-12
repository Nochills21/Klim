"""Synthetic multi-camera stress test for Klim's analysis pipeline.

Each synthetic feed publishes a still test image at a fixed rate through the same
single-slot hand-off a camera uses, then runs the real analyser, tracker and embedder.
No camera, no private biometric data, no network.

    .venv/Scripts/python.exe tools/stress_klim.py --feeds 1,2,4,8 --seconds 20
    .venv/Scripts/python.exe tools/stress_klim.py --feeds 4 --seconds 90 --profile
    .venv/Scripts/python.exe tools/stress_klim.py --feeds 2 --cycles 3 --restart

What it measures: processed FPS per feed, capture drop counts, per-stage latency,
process CPU time, RSS, thread count and startup time. GPU utilisation is not reported
because DirectML has no per-process counter.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import statistics
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from klim.core.feed import Feed
from klim.sources.capture import CaptureStats, Frame, Kind, SourceSpec, Status


def rss_mb() -> float:
    if sys.platform != "win32":
        return 0.0
    try:
        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        c = Counters()
        c.cb = ctypes.sizeof(Counters)
        k32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return 0.0
        return c.WorkingSetSize / (1024 * 1024)
    except Exception:
        return 0.0


class SyntheticCapture:
    """Same interface as Capture, but publishes a prepared image on a timer."""

    def __init__(self, image: np.ndarray, fps: float, stats: CaptureStats):
        self.image = image
        self.fps = fps
        self.stats = stats
        self.paused = False
        self.frozen_until = 0.0
        self._cond = threading.Condition()
        self._frame: Frame | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="synthetic-capture", daemon=True)
        self._consumed = -1

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        self._thread.join(timeout=2)

    def latest(self) -> Frame | None:
        with self._cond:
            return self._frame

    def wait_next(self, last_seq: int, timeout: float = 0.5) -> Frame | None:
        with self._cond:
            if self._frame is None or self._frame.seq == last_seq:
                self._cond.wait(timeout)
            f = self._frame
            if f is not None and f.seq != last_seq:
                if last_seq >= 0 and f.seq > last_seq + 1:
                    self.stats.dropped += f.seq - last_seq - 1
                return f
            return None

    def _run(self):
        period = 1.0 / self.fps
        next_t = time.monotonic()
        seq = 0
        while not self._stop.is_set():
            if time.monotonic() < self.frozen_until:
                self._stop.wait(0.05)
                next_t = time.monotonic()
                continue
            t = time.monotonic()
            with self._cond:
                self._frame = Frame(self.image, t, seq)
                self._cond.notify_all()
            self.stats.frames += 1
            self.stats.fps = self.fps
            self.stats.status = Status.LIVE
            seq += 1
            next_t += period
            delay = next_t - time.monotonic()
            if delay > 0:
                self._stop.wait(delay)
            else:
                next_t = time.monotonic()


def make_image(path: Path, width: int, height: int, tiles: int) -> np.ndarray:
    src = cv2.imread(str(path))
    if src is None:
        raise SystemExit(f"cannot read {path}")
    if tiles <= 1:
        return cv2.resize(src, (width, height), interpolation=cv2.INTER_AREA)
    cols = int(np.ceil(np.sqrt(tiles)))
    rows = int(np.ceil(tiles / cols))
    cell_w, cell_h = width // cols, height // rows
    canvas = np.zeros((height, width, 3), np.uint8)
    thumb = cv2.resize(src, (cell_w, cell_h), interpolation=cv2.INTER_AREA)
    for i in range(tiles):
        r, c = divmod(i, cols)
        canvas[r * cell_h:(r + 1) * cell_h, c * cell_w:(c + 1) * cell_w] = thumb
    return canvas


@dataclass
class Run:
    feeds: list[Feed] = field(default_factory=list)
    captures: list[SyntheticCapture] = field(default_factory=list)
    started: float = 0.0


def build(feeds: int, image: np.ndarray, fps: float, tracking: bool) -> Run:
    run = Run()
    for i in range(feeds):
        spec = SourceSpec(Kind.FILE, ref=f"synthetic-{i + 1}.mp4", name=f"SYNTH-{i + 1:02d}",
                          width=image.shape[1], height=image.shape[0])
        feed = Feed(spec)
        cap = SyntheticCapture(image.copy(), fps, CaptureStats(status=Status.LIVE))
        feed.capture = cap
        if tracking:
            feed.start_tracking()
        run.feeds.append(feed)
        run.captures.append(cap)
    run.started = time.monotonic()
    for feed in run.feeds:
        feed.start()
    return run


def stop(run: Run):
    for feed in run.feeds:
        feed.stop()
    for cap in run.captures:
        cap.stop()


def percentiles(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    v = sorted(values)
    return {"n": len(v), "mean": round(statistics.fmean(v), 2), "p50": round(v[len(v) // 2], 2),
            "p95": round(v[int(len(v) * 0.95) - 1 if len(v) > 1 else 0], 2), "max": round(v[-1], 2)}


def run_once(feeds: int, seconds: float, image: np.ndarray, fps: float, tracking: bool,
             chaos: bool, sample_rss: bool) -> dict:
    rss0 = rss_mb()
    cpu0 = time.process_time()
    t0 = time.perf_counter()
    run = build(feeds, image, fps, tracking)
    first: list[float] = []
    seen: list = [None] * feeds
    stage_samples: dict[str, list[float]] = {}
    samples = []
    chaos_at = seconds / 2 if chaos and feeds > 1 else None
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for i, feed in enumerate(run.feeds):
            r = feed.latest()
            if r is not None and len(first) <= i:
                first.append((time.monotonic() - run.started) * 1e3)
            if r is not None and seen[i] != r.seq:
                seen[i] = r.seq
                for key, value in r.timings.items():
                    stage_samples.setdefault(key, []).append(float(value))
        if chaos_at is not None and feeds > 1 and not samples and time.monotonic() > run.started + chaos_at:
            run.captures[0].frozen_until = time.monotonic() + 3.0
        time.sleep(0.2)
        if sample_rss:
            samples.append(rss_mb())
    wall = time.perf_counter() - t0
    cpu = time.process_time() - cpu0

    rows = []
    for i, feed in enumerate(run.feeds):
        r = feed.latest()
        st = feed.stats
        rows_here = {"feed": feed.name, "frames": st.frames, "dropped": st.dropped,
                     "capture_fps": round(st.fps, 2), "processed_fps": round(r.process_fps, 2) if r else 0.0,
                     "faces": len(r.faces) if r else 0, "tracks": len(r.tracks) if r else 0,
                     "latency_ms": round(r.latency_ms, 1) if r else 0.0,
                     "status": st.status.value, "worker_error": feed.worker_error,
                     "provider": feed.provider,
                     "startup_ms": round(first[i], 1) if i < len(first) else None}
        rows.append(rows_here)
    out = {
        "feeds": feeds, "seconds": round(wall, 1),
        "feed_rows": rows,
        "stage_ms": {k: percentiles(v) for k, v in stage_samples.items()},
        "cpu_seconds": round(cpu, 2),
        "cpu_pct_of_one_core": round(100 * cpu / wall, 1),
        "cpu_pct_of_machine": round(100 * cpu / wall / (os.cpu_count() or 1), 1),
        "rss_start_mb": round(rss0, 1), "rss_end_mb": round(rss_mb(), 1),
        "rss_growth_mb": round(rss_mb() - rss0, 1),
        "threads_end": threading.active_count(),
        "thread_names": {name: sum(1 for t in threading.enumerate() if t.name == name)
                         for name in sorted({t.name for t in threading.enumerate()})},
        "startup_ms_all_feeds": round(max(first), 1) if first else None,
        "worker_errors": [f.worker_error for f in run.feeds if f.worker_error],
    }
    if samples:
        out["rss_samples_mb"] = [round(x, 1) for x in samples]
        out["rss_sample_growth_mb"] = round(samples[-1] - samples[0], 1)
    stop(run)
    time.sleep(0.5)
    out["threads_after_stop"] = threading.active_count()
    out["rss_after_stop_mb"] = round(rss_mb(), 1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Synthetic multi-camera stress test.")
    ap.add_argument("--image", type=Path, default=ROOT / "tests" / "data" / "lena.jpg")
    ap.add_argument("--feeds", default="1,2,4,8", help="comma-separated feed counts")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--fps", type=float, default=15.0, help="synthetic camera rate")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--faces", type=int, default=1, help="copies of the test face tiled in each frame")
    ap.add_argument("--no-tracking", action="store_true")
    ap.add_argument("--profile", action="store_true", help="also sample RSS over time")
    ap.add_argument("--chaos", action="store_true", help="freeze one feed for 3 s mid-run")
    ap.add_argument("--restart", action="store_true", help="run a start/stop cycle per profile")
    ap.add_argument("--cycles", type=int, default=3)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    image = make_image(args.image, args.width, args.height, args.faces)
    report = {"machine": {"platform": sys.platform, "python": sys.version.split()[0],
                          "cpu_count": os.cpu_count(), "cwd": str(ROOT)},
              "config": {"width": args.width, "height": args.height, "camera_fps": args.fps,
                         "faces_per_frame": args.faces, "tracking": not args.no_tracking},
              "runs": []}
    counts = [int(x) for x in args.feeds.split(",")]
    for n in counts:
        if args.restart:
            for cycle in range(args.cycles):
                r = run_once(n, args.seconds, image, args.fps, not args.no_tracking, args.chaos, False)
                r["cycle"] = cycle + 1
                report["runs"].append(r)
                print(f"feeds={n} cycle={cycle + 1} rss_end={r['rss_end_mb']} threads={r['threads_end']} "
                      f"fps={[x['processed_fps'] for x in r['feed_rows']]}", flush=True)
        else:
            r = run_once(n, args.seconds, image, args.fps, not args.no_tracking, args.chaos, args.profile)
            report["runs"].append(r)
            print(f"feeds={n} cpu={r['cpu_pct_of_one_core']}% rss={r['rss_end_mb']}MB "
                  f"fps={[x['processed_fps'] for x in r['feed_rows']]} "
                  f"dropped={sum(x['dropped'] for x in r['feed_rows'])}", flush=True)
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
