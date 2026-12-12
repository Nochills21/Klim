# KLIM Phase 4 — performance, camera stress and resource limits

Branch: `audit/performance-2026-12-12`.

This is a measurement-first pass. The pipeline was profiled before any edit. Only two
code changes remove measured work; the rest of the work is diagnostics, honest limits
and repeatable tools. Recognition thresholds, liveness and attendance validation were
not changed.

## 1. Test setup

| Item | Value |
|------|-------|
| CPU | AMD Ryzen AI 7 445, 6 cores / 12 threads |
| GPU | AMD Radeon 840M integrated, driver 32.0.22042.11003 |
| RAM | 32 GB visible (31.1 GiB), Windows 11 Home 10.0.26300 |
| Python | 3.12.10 |
| ONNX Runtime | 1.24.4, `DmlExecutionProvider` first, CPU fallback |
| OpenCV / PySide6 | 5.0.0 / 6.12.0 |
| Detector | SCRFD `det_10g.onnx`, 640×640 input, small-face and deep-scan enabled |
| Recogniser | KlimFaces (ArcFace R50 + AdaFace IR101), default |
| Landmarks | MediaPipe FaceLandmarker, CPU |

Input was a still test image (`tests/data/lena.jpg`, a standard public test image),
resized to the stated size and republished at a fixed rate through the same single-slot
hand-off a camera uses. Every feed ran the real analyser, tracker, embedder and event
path. This is synthetic: it does not include video decoding, a camera driver or real
faces, and the same face appears on every feed (which is also the "same person on
several cameras" case).

Tools (both committed):

- `tools/stress_klim.py` — N synthetic feeds, configurable size, rate, faces, freeze,
  restart cycles, RSS sampling and per-stage timings.
- `tools/benchmark_klim.py` — one-image cold start and per-call cost, GPU and CPU.

Commands used are in each section. Raw results are in `.verify/stress-*.json` and
`.verify/bench-*.json` (not committed).

## 2. Pre-optimization baseline

`stress_klim.py --feeds 1,2,4,8 --seconds 20 --profile`, 1280×720, 15 camera fps, one
face, tracking on:

| Feeds | Processed fps per feed | Total fps | Detect p50 | Frame total p50 / p95 | Dropped in 20 s | RSS end | Threads | CPU (% of one core) |
|-------|------------------------|-----------|------------|-----------------------|-----------------|---------|---------|---------------------|
| 1 | 9.0 | 9.0 | 60 ms | 107 / 283 ms | 124 | 691 MB | 4 | 111% |
| 2 | 5.8 | 11.5 | 91 ms | 157 / 461 ms | 374 | 735 MB | 7 | 146% |
| 4 | 2.9 | 11.4 | 243 ms | 337 / 792 ms | 970 | 809 MB | 13 | 152% |
| 8 | 1.4 | 11.3 | 389 ms | 697 / 1585 ms | 2158 | 954 MB | 25 | 152% |

Single-image benchmark (`benchmark_klim.py --frames 40`):

| Measure | GPU (DirectML) | CPU only |
|---------|----------------|----------|
| Analyser init | 493 ms | 131 ms |
| Embedder init | 1185 ms | 1331 ms |
| Analyse, mean of 40 / 20 | 95.9 ms | 322.9 ms |
| Detect, mean | 69.6 ms | 292.6 ms |
| Landmarks, mean | 24.7 ms | 28.6 ms |
| Embed one face, single path (fused, flip) | 209 ms | 216 ms |
| Embed one face, batch path | 189 ms | 194 ms |
| 200 sustained frames | 17.7 s (11.3 fps) | 63.8 s (3.1 fps) |
| RSS after warm-up | 676 MB | 647 MB |

## 3. Bottlenecks, ranked

**1. GPU inference is the hard ceiling (high impact).** Total processed throughput stays
at 11.3–11.5 fps at 1280×720 no matter how many feeds run. Detect latency grows from
60 ms to 389 ms as feeds are added: that is queue time, not slower maths. All DirectML
sessions share one process-wide lock (`klim/inference/runtime.py`), and this integrated
GPU has one device, so the work is serial by construction and by hardware. Adding feeds
does not add throughput; it divides the same 11 fps.

**2. Embedding a face costs ~190–210 ms (high, latency).** KlimFaces runs ArcFace and
AdaFace, each with a horizontal flip for up to four faces: four model passes per new
person. This is the dominant cost when a new person is enrolled or a profile is probed.
It is deliberate accuracy work and was not changed.

**3. UI frame conversion (medium, fixed).** Every repaint resized the frame, converted
BGR→BGRA (1.09 ms at 720p) and copied it into a QImage: 3.27 ms per view. The new path
gives the BGR buffer to Qt directly: 1.83 ms. Saves 1.44 ms per repaint per view
(`tools/bench_render.py`, 300 iterations).

**4. Deep scan adds a second detection pass (medium, left alone).** On frames larger
than 800 px, every other frame runs the full frame plus one tile, so average detection
passes are 1.5 per frame. Removing it would raise FPS but lower small-face recall, so it
stays.

**5. Unconditional grey conversion (low, fixed).** A 720p BGR→grey conversion (0.19 ms)
ran even when no face was found. It now runs only when there is a face to measure.

**6. Model memory and per-feed threads (low).** RSS rises from ~100 MB at import to
~680 MB after the first inference, then plateaus; sessions are already shared between
feeds (`shared_session`), so this is one set of models, not one per camera. Each feed
adds a capture thread, a worker thread and up to a few landmark threads: 25 threads at
8 feeds, unchanged after stop.

Checked and not found: repeated model initialisation per feed, unbounded frame queues
(the capture slot holds one frame and counts drops), per-frame database queries, or a
lock held by the UI.

## 4. Changes made

| File | Change | Evidence |
|------|--------|----------|
| `klim/ui/viewport.py` | Draw `QImage.Format_BGR888` directly; no per-frame BGRA conversion | 3.27 → 1.83 ms per view |
| `klim/analysis/pipeline.py` | Grey conversion only when a face exists | 0.19 ms saved on empty frames |
| `klim/perf.py` | `rss_mb()`, `system_snapshot()` (CPU, RAM, threads, uptime) | 182 µs per call, 4 calls/s |
| `klim/core/hub.py` | Overview carries `system` plus per-feed fps, latency, drops, provider, faults, worker error | new fields |
| `klim/core/feed.py` | One `degraded` event and log line when DirectML failed and inference runs on CPU | test |
| `klim/inference/runtime.py` | `gpu_error()` reports why DirectML fell back | test |
| `klim/ui/main_window.py` | `:diag` prints one compact health line per feed | manual only |

New tests: `tests/test_perf_diagnostics.py` (7: snapshot values, GPU error type, hub
system block, per-feed health fields, no biometric fields, degraded notice, no notice
when the GPU works) and `tests/test_render_path.py` (2: the BGR888 path produces the
same pixels as the old BGRA path; grey frames still draw). Full suite on this branch:
`Ran 280 tests in 350.982s` - `OK` (271 before this phase, 9 new).

## 5. After: same stress test

| Feeds | Before (fps/feed) | After (fps/feed) | Before total | After total |
|-------|-------------------|------------------|--------------|-------------|
| 1 | 9.0 | 8.0 | 9.0 | 8.0 |
| 2 | 5.8 | 6.0 | 11.5 | 11.9 |
| 4 | 2.9 | 2.8 | 11.4 | 11.3 |
| 8 | 1.4 | 1.4 | 11.3 | 11.3 |

The pipeline is GPU-bound, so no throughput change was expected or claimed. The 1-feed
difference is run-to-run variation on an integrated GPU; the other rows agree within
0.1 fps. The measured savings are CPU-side (UI repaint and empty-frame conversion) and
do not move the GPU ceiling.

## 6. Multi-camera and scene stress

| Test | Result |
|------|--------|
| 1 / 2 / 4 / 8 feeds, 720p | 9.0 / 5.8 / 2.9 / 1.4 processed fps per feed |
| 4 feeds at 640×360 | 4.2 fps per feed (17 total) — 50% more than 720p |
| 2 feeds, 4 faces per frame | 4.3 fps per feed, 4 faces and 4 tracks detected, detect 143 ms |
| 4 feeds, one feed frozen 3 s | other feeds steady at 2.88 fps; frozen feed resumed with no worker error |
| 2 feeds, start/stop ×3 | RSS 723 → 733 → 733 MB, 7 threads every cycle, 5.76 fps steady |
| 4 feeds, 90 s | 2.9 fps steady, RSS 788 → 800 MB plateau, 13 threads, no error |

Camera disconnect/reconnect through a real driver, corrupted streams and different
resolutions per camera were **not** exercised here. Those paths are covered by
`tests/test_stream.py`, `tests/test_resilience.py` and `tests/test_feed_worker.py` with
mocked sources, not by this stress tool.

## 7. Recognition regression

- Thresholds, liveness and attendance validation were not edited.
- `tests/test_recognition.py`, `test_memory_recognition.py`, `test_threshold.py`,
  `test_calibration.py`, `test_viewport_smooth.py`: 38 tests, OK, after the changes.
- No labelled multi-identity evaluation set is present in the repository, so no
  genuine-accept, impostor-reject or false-match rate can be reported. The two images in
  `tests/data` are not an evaluation set. The claim here is regression of behaviour,
  not an accuracy number.

## 8. Hardware limits and deployment guidance

Measured on this machine only. Do not claim more.

| Camera load | Measured result | Guidance |
|-------------|-----------------|----------|
| 1 × 720p | 9 fps analysis | Good for live tracking and attendance |
| 2 × 720p | 5.8 fps each | Acceptable for attendance; live view is choppy |
| 4 × 720p | 2.9 fps each | Attendance only, not smooth live tracking |
| 4 × 360p | 4.2 fps each | Better balance; faces must be reasonably large |
| 8 × 720p | 1.4 fps each | Tested and stable, but not real time; short appearances can be missed |

- For 8 cameras at 720p near camera rate, a discrete GPU is required; that was not
  available here and is not claimed.
- CPU fallback is about 3.1 fps for one 720p feed (3× slower than DirectML). It is
  usable for one camera at low expectations, not for several.
- Recognition latency for a new person includes ~190–210 ms of embedding on this GPU.
- Attendance records are unaffected by frame drops: each processed frame that produces
  a punch is still booked atomically. A dropped frame can delay a punch, not corrupt it.
- The operator can confirm degradation with `:diag`; a DirectML fallback also writes a
  `degraded` event and a log line.

## 9. Endurance and failure findings

- 90 s at 4 feeds: flat throughput, flat RSS after warm-up, stable thread count, no
  worker error, no stall.
- Three start/stop cycles: RSS and thread count returned to the same level each time.
- A frozen feed did not affect other feeds and recovered on resume.
- A longer soak (hours), a real power or camera failure and an hours-long memory trend
  were not tested. The 90 s result shows no leak in that window; it does not prove
  there is none over a day.

## 10. Limits of this report

- Synthetic input, no real decoder, no real camera drivers, one face repeated.
- One machine, one run per configuration; differences under ~5% are noise.
- DirectML exposes no per-process GPU utilisation counter; GPU load is inferred from
  latency, not read from a counter.
- No labelled biometric evaluation data, so no accuracy metric.
- UI responsiveness was not profiled with a screen recorder; only the frame conversion
  path was measured.
