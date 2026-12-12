# KLIM Performance Plan — Track B

## Purpose
Establish reproducible baselines and a concrete profiling plan for CPU, RAM, GPU, latency, and multi-camera throughput. Separate what has already been observed from what still needs measurement.

This is a plan file. It does not change the pipeline.

## Current pipeline, as read from the code

### Per-frame path
- `klim/core/feed.py:_process` runs `FaceAnalyzer.analyze`, then `FaceTracker.update` with per-face and optional batch embedding callbacks.
- `FaceAnalyzer.analyze` runs detection, then an optional MediaPipe landmark pass on a limited set of faces, then geometry/quality derivation.
- Landmark work is farmed to a small `ThreadPoolExecutor` (1–4 workers based on CPU count).
- `FaceAnalyzer` keeps a per-thread `FaceLandmarks` instance via `threading.local`.

### Detection and analysis settings
- `AnalysisSettings`:
  - `threshold`, `small_faces`, `deep_scan`, `reuse_landmarks`, `landmark_budget`, `max_reuse_age`, `landmarks`, `max_landmark_faces`, `min_landmark_size`, `verify_below`.
- Deep scan currently runs on large frames on alternating analysis cycles.

### Recognition
- Default recogniser is chosen in `klim/inference/models.py:_choice()`.
- Current default on this machine: fused (ArcFace W600K R50 batch FP16 + AdaFace IR101 WebFace FP16).
- Fused normalizes both backbones, L2-normalizes each, and averages by `1/sqrt(2)`.
- Flip averaging is used up to `FLIP_MAX = 4` faces.
- ArcFace-only and SFace-only are available as lighter alternatives.

### Inference runtime
- `klim/inference/runtime.py`:
  - One `Session` per model path + GPU preference.
  - `shared_session` caches sessions by `(path, prefer_gpu)`.
  - GPU DML sessions share `_GPU_LOCK`.
  - `run_batched` tiles a blob through a session in chunks of 8 by default.
  - CPU fallback sets `intra_op_num_threads = 4`.
  - ORT options: `enable_mem_pattern = False`, `ORT_SEQUENTIAL`, `ORT_ENABLE_ALL`.
- Fused runs both backbones in batch mode for the same blob:
  - `self._a` from ArcFace batch FP16 if present, else ArcFace batch.
  - `self._b` from AdaFace FP16 if present, else AdaFace.
- `_finite` replaces non-finite rows by rerunning the missing backbone on the bad rows.

### Tracking
- `TrackerConfig`:
  - `confirm_hits = 3`, `coast_seconds = 1.5`, `lost_ttl = 120.0`, `reacquire_similarity = 0.50`, `reacquire_min_size = 32.0`, `gate = 1.2`, `gallery_size = 6`, `grace_misses = 4`, `appearance_weight = 0.35`, `embed_every = 10`, `embed_fast_every = 2`, `embed_budget = 3`, `reacquire_budget = 4`, `tiebreak_budget = 3`, `tiebreak_max_faces = 8`.
- Track gallery holds up to 6 embeddings.
- Prefetch and per-frame embed budgets exist; `KLIM_NO_PREFETCH` disables prefetch.

### Memory and database
- `MemoryStore` is WAL SQLite with `foreign_keys=ON`, one shared connection, `check_same_thread=False`.
- Most writes hold `self._lock`.
- Prune path can `VACUUM`. Full clear can `VACUUM`.
- Indices exist on exemplars, sightings, and candidates.

### Threading and event bounds
- Per-feed loop in `Feed._run` is its own thread.
- Hub drain keeps event deque bounded (`maxlen=5000`) and alert deque bounded (`maxlen=500`).
- Activity is a per-feed deque(`maxlen=3600`).
- `Feed._proc_times` is a deque(`maxlen=30`) used for processed-frames estimate.

## What was actually observed on this machine

These are sample measurements on a single still image and a small loop. They are useful as a starting reference for a real profiling run, not as a published benchmark.

### Analysis timing, one still frame
- SCRFD + MediaPipe landmarks on one frame:
  - total ~90–95 ms
  - detect ~70–71 ms
  - landmarks ~25–26 ms
  - derive ~1–1.5 ms

### Recognition timing, one still frame
- Single fused `embed_q` call (includes flip): ~229 ms
- Fused batch of 12 fake crops with flip: ~610 ms total, ~50.85 ms per crop

### Analysis with landmarks on vs off
- Landmarks on: ~94.6 ms/frame
- Landmarks off: ~56.6 ms/frame

### Pipeline + tracker, one still frame repeated
- ~96.7 ms/frame for analysis + tracker update, with detect ~65.6 ms and landmarks ~17.8 ms on that run.

### Memory behavior, repeated loop
- The repeated loop on one still showed a large pathlib import-related allocation in the snapshot comparison. That is import-time allocator behavior in the measurement setup, not necessarily a pipeline leak.
- No sustained per-frame allocation growth was demonstrated in this short loop. That is not proof of no growth; it only means a longer, multi-feed, multi-session run is needed.

### Provider
- DirectML on this machine for detector and recognizer.

## What still needs a real baseline

### Multi-camera CPU and RAM
- Run 2–4 feeds with the same pipeline settings and measure:
  - total CPU utilization
  - per-feed CPU utilization
  - peak process RAM
  - per-frame latency per feed
  - whether landmark workers become a bottleneck when several feeds need them

### GPU consumption
- Measure DirectML GPU memory or driver-visible GPU usage during sustained multi-feed operation.
- Check whether the current shared `_GPU_LOCK` and session model hold up under more than one feed doing recognition and detection in parallel.

### Sustained pipeline behavior
- Run a fixed protocol for long enough to see whether allocations stabilize or grow.
- Compare landmarks on, landmarks off, deep scan on, deep scan off, small faces on, small faces off.

### Database sensitivity
- Measure `state()`, `report()`, `employees()`, and enrollment paths at small and larger book sizes.
- Confirm that `VACUUM` and clear paths behave as expected on the target deployment.

## Profiling plan

### Instrumentation points
1. `Feed._process`:
   - detect time, landmark time, derive time, tracker time, total time,
   - faces detected, faces sent to tracker, faces embedded.
2. `FaceAnalyzer.analyze`:
   - the existing `timings` dict is already useful: `detect`, `landmarks`, `derive`.
3. `FaceTracker.update`:
   - tentative/active/coasting/lost counts,
   - embeddings issued vs budget,
   - reacquisitions and gallery sizes.
4. Hub/feed event drain:
   - event queue sizes and alert queue sizes,
   - activity deque usage.

### Resource measurements
1. Process RSS over time, sampled at a fixed interval.
2. DirectML GPU usage where available.
3. Thread counts and worker queue lengths for the landmark pool.
4. SQL query count and query time for the most common `MemoryStore`/`Attendance` calls during a representative minute.

### Comparison axes
- Landmarks on vs off.
- Deep scan on vs off.
- Small faces on vs off.
- Fused vs ArcFace-only vs SFace-only for latency and per-face cost.
- Batch embedding on vs off for multi-face frames.
- Current `run_batched` chunk size vs a measured alternative chunk size.

### Reproducibility requirements
- Fixed input source or fixed synthetic sequence.
- Fixed settings for each run.
- Fixed hardware and provider.
- Repeated runs to report mean and variance.
- Record model files present and which recogniser/profile was active.

## Hypotheses worth testing

HB1. MediaPipe landmarks are the largest optional cost in the analysis path, so turning them off when liveness, gaze, and mesh layers are not needed should reduce per-frame time.

HB2. Detection is the largest single cost in the current analysis loop on this machine, so detection choice and scanning strategy may matter more than embedding choice for throughput.

HB3. Fused gives stronger per-face embedding at higher cost; for latency-sensitive multi-camera use, ArcFace-only may be preferable unless fused’s accuracy gain is demonstrated on authorized data.

HB4. Session caching already avoids loading models repeatedly; the main session question is whether the current GPU lock and sequential ORT settings are right for multi-feed work on DirectML.

HB5. The tracker’s per-frame embedding budget and prefetch logic already limit recognition work in dense scenes, but the exact benefit depends on the scene and should be measured, not assumed.

HB6. Database work is likely small at demo scale but could become visible if `state()` or `report()` is pushed very frequently or if the book grows large; this should be confirmed, not assumed.

## Concrete targets to establish before proposing code changes

1. A repeatable single-feed baseline in ms/frame and ms/component.
2. A repeatable multi-feed baseline in CPU, RAM, GPU usage, and per-feed latency.
3. A baselines file or log that records the exact settings, model files, recogniser, provider, frame source, and run counts.
4. At least one measured win for each proposed change, not just a theoretical improvement.

## What should not be done from this plan alone

- Do not change ORT options, batch size, landmark pool size, or thread counts without measured evidence on the target configuration.
- Do not assume deeper scanning or small-face modes are free.
- Do not assume GPU is always better for every workload on every target machine.
- Do not optimize the pipeline for a profile that the demo does not actually exercise.
