"""Measure Klim's baseline on this machine: start-up, latency, CPU and memory.

This is a baseline, not a benchmark suite. It runs the real analyser and recogniser
on one still image, so the numbers show per-call cost and start-up cost; they do not
measure recognition accuracy and they do not replace a labelled evaluation set.

    python tools/benchmark_klim.py --frames 40
    python tools/benchmark_klim.py --image path/to/photo.jpg --frames 200 --out .verify/bench.json

GPU utilisation is not reported: ONNX Runtime's DirectML provider has no public
per-process utilisation counter. Latency is the observable proxy.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def rss_mb() -> float:
    """Resident set size of this process in MiB (Windows). 0.0 where unavailable."""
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
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32")
        psapi = ctypes.WinDLL("psapi")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(),
                                          ctypes.byref(counters), counters.cb):
            return 0.0
        return counters.WorkingSetSize / (1024 * 1024)
    except Exception:
        return 0.0


def summary(samples: list[float]) -> dict:
    if not samples:
        return {"n": 0}
    return {"n": len(samples), "mean_ms": round(statistics.fmean(samples), 2),
            "median_ms": round(statistics.median(samples), 2),
            "min_ms": round(min(samples), 2), "max_ms": round(max(samples), 2)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Measure Klim's baseline performance.")
    ap.add_argument("--image", type=Path, default=ROOT / "tests" / "data" / "lena.jpg")
    ap.add_argument("--frames", type=int, default=40)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--no-gpu", action="store_true", help="use the CPU provider")
    args = ap.parse_args()

    import cv2
    from klim.analysis.pipeline import AnalysisSettings, FaceAnalyzer
    from klim.inference.models import make_embedder

    image = cv2.imread(str(args.image))
    if image is None:
        print(f"cannot read {args.image}")
        return 2

    result = {"image": str(args.image), "shape": list(image.shape), "frames": args.frames,
              "machine": {"platform": sys.platform, "python": sys.version.split()[0]},
              "cpu_s": round(time.process_time(), 3), "rss_start_mb": round(rss_mb(), 1)}

    t0 = time.perf_counter()
    analyzer = FaceAnalyzer(prefer_gpu=not args.no_gpu)
    result["analyzer_init_ms"] = round((time.perf_counter() - t0) * 1e3, 1)
    result["provider"] = analyzer.provider
    t0 = time.perf_counter()
    embedder = make_embedder()
    result["embedder_init_ms"] = round((time.perf_counter() - t0) * 1e3, 1)
    result["recogniser"] = embedder.profile.display

    settings = AnalysisSettings()
    detect, landmarks, total = [], [], []
    faces = None
    for _ in range(args.frames):
        t = time.perf_counter()
        res = analyzer.analyze(image, settings)
        total.append((time.perf_counter() - t) * 1e3)
        detect.append(float(res.timings.get("detect", 0.0)))
        landmarks.append(float(res.timings.get("landmarks", 0.0)))
        faces = res.faces

    result["analyze"] = summary(total)
    result["detect"] = summary(detect)
    result["landmarks"] = summary(landmarks)
    result["faces_found"] = len(faces or [])
    result["rss_after_frames_mb"] = round(rss_mb(), 1)

    if faces:
        kps = faces[0].kps
        single = []
        for _ in range(min(10, args.frames)):
            t = time.perf_counter()
            embedder.embed_q(image, kps)
            single.append((time.perf_counter() - t) * 1e3)
        result["embed_single"] = summary(single)
        many = []
        for _ in range(min(10, args.frames)):
            t = time.perf_counter()
            embedder.embed_q_many(image, [f.kps for f in faces])
            many.append((time.perf_counter() - t) * 1e3)
        result["embed_many"] = summary(many)
        result["embed_many_crops"] = len(faces)

        # Two feeds analysing at the same time in one process, alternating.
        t = time.perf_counter()
        for i in range(args.frames):
            (analyzer if i % 2 else analyzer).analyze(image, settings)
        elapsed = time.perf_counter() - t
        result["two_feed_alternating"] = {"frames": args.frames,
                                          "fps": round(args.frames / elapsed, 2),
                                          "note": "same analyser, alternating calls; not two video decoders"}

    rss_before = rss_mb()
    t = time.perf_counter()
    for _ in range(200):
        analyzer.analyze(image, settings)
    result["sustained_200"] = {"seconds": round(time.perf_counter() - t, 2),
                               "rss_before_mb": round(rss_before, 1),
                               "rss_after_mb": round(rss_mb(), 1),
                               "cpu_s": round(time.process_time(), 2)}
    result["gpu_utilization"] = "not reported: DirectML exposes no per-process counter"

    analyzer.close()
    print(json.dumps(result, indent=2))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
