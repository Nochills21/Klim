# KLIM Engine Research — Track A

## What this file is
A research and benchmark plan for the recognition and presentation-attack path. It records what the code currently does, what was actually measured, and the hypotheses worth testing before any model or threshold change.

This is not an implementation plan. It does not change recognition choices, thresholds, or models yet.

## Current engine, as read from the code

### Detection
- Default detector: SCRFD (`models/det_10g.onnx`) when present.
- Fallback: YuNet (`models/face_detection_yunet_2023mar.onnx`).
- Tile scanning exists in YuNet; SCRFD uses a single scaled canvas and stride grids.
- Detect settings live in `AnalysisSettings`: `threshold`, `small_faces`, `deep_scan`, `verify_below`.

### Recognition
- Default recogniser is chosen at startup in `klim/inference/models.py:_choice()`:
  - env `KLIM_RECOGNISER` or saved key, then availability order.
  - Availability order: `fused` if ArcFace batch FP16 and AdaFace FP16 exist, else `arcface`, else `sface`.
- Current default on this machine: **fused** (KlimFaces).
- Fused path = ArcFace W600K R50 batch FP16 + AdaFace IR101 WebFace FP16, L2-normalized and averaged by `1/sqrt(2)`.
- Lite path: ArcFace W600K R50.
- Basic path: SFace 2021Dec (128-dim).
- Recogniser profile thresholds are in `klim/inference/profiles.py`:
  - Fused: match 0.40, margin 0.075, new 0.26, learn 0.43, drop 0.21, reacquire 0.38.
  - ArcFace: match 0.42, margin 0.080, new 0.28, learn 0.45, drop 0.22, reacquire 0.40.
  - SFace: match 0.52, margin 0.060, new 0.40, learn 0.55, drop 0.38, reacquire 0.50.

### Embedding pipeline
- Five keypoints are aligned to a 112×112 canonical frame in `align112`.
- Fused/AdaFace/ArcFace use a 127.5/127.5 normalization into `(0,3,1,2)` blobs.
- Flip averaging is used up to `FLIP_MAX = 4` faces; quality `q` is derived from embedding norm in ArcFace/Fused.

### Landmarks
- MediaPipe face landmarker (`models/face_landmarker.task`), one face at a time, on a 256 crop with context 1.7.
- Landmarks drive pose, gaze, eye openness, blendshapes, geometry metrics, liveness, and mesh-based quality.
- Dedicated landmark thread pool in `FaceAnalyzer` (1–4 workers).
- Optional landmark reuse and budget controls exist.

### Liveness
- Stillness check in `klim/analysis/liveness.py` over landmark shape residuals, plus optional blink evidence.
- Window 4.0s, min frames 6, motion threshold 0.025, blink threshold 0.45.
- If landmarks are off, the check returns `unchecked` and the hub still books.

### Tracking
- Kalman face tracker with IoU + position + optional appearance tie-break.
- Gallery of up to 6 embeddings per track.
- Reacquisition from lost/coasting tracks when similarity crosses 0.50.

## What was actually measured on this machine

These numbers are sample measurements on one still image and `lena.jpg`. They are illustrative, not a benchmark. They are only useful as a starting reference for the real benchmark plan.

- SCRFD + MediaPipe landmarks on one 1280-scale still frame:
  - ~90–95 ms/frame total for detector + landmarks + derive.
  - Detector only: ~70–71 ms.
  - Landmarks: ~25–26 ms.
  - Derive: ~1–1.5 ms.
- Fused single-face embed through ArcFace batch FP16 + AdaFace FP16:
  - ~229 ms for one `embed_q` call (includes flip path).
- Fused batch of 12 fake crops with flip:
  - ~610 ms total, ~50.85 ms per crop.
- Landmarks on vs off on the same still:
  - Landmarks on: ~94.6 ms/frame.
  - Landmarks off: ~56.6 ms/frame.
- Provider: DirectML on this machine for detector and recognizer.

Notes on these numbers:
- They are on a single still and a small loop count.
- They include warmup in some loops, not in all.
- They do not represent live video, multi-face scenes, or sustained throughput.
- They should not be quoted as a machine benchmark until repeated on a fixed protocol.

## Design considerations before assuming “bigger model is better”

- A larger model can raise matching quality, but it can also increase latency, RAM, GPU memory, and startup cost.
- For a school door demo, detection recall on small/poor faces and consistent identity across cameras may matter more than squeezing embedding dimension higher.
- Fused is 1024-dim. ArcFace is 512-dim. SFace is 128-dim. Dimension alone does not determine accuracy.
- Flipped-embedding averaging and norm-based quality already give the current recogniser a stronger single-face verdict at the cost of extra work.
- The current fused path already doubles inference work per face compared with a single recogniser because it runs two backbones.
- MediaPipe landmarks add substantial per-face cost and are gated behind size and budget settings.
- Batch inference already exists for ArcFace and for fused, but single-face paths still do per-face session calls in some modes.

## Research questions

### Detection accuracy
- Does SCRFD or YuNet perform better on small faces and side profiles in the school footage we care about?
- Does tiled scanning materially improve detection in wide scenes, and at what frame cost?
- Does threshold tuning within the existing profile ranges change recall vs precision in a measurable way on authorized data?

### Small-face recognition
- How does fused behave on faces well below the 18 px landmark minimum currently used?
- Does face quality scoring already filter these well enough, or are there cases where a weak face is still enrolled and matched?
- Is the 112 alignment step a bottleneck for very small or very large faces?

### Poor lighting
- Does the current quality model adequately down-rank underexposed or low-contrast faces?
- How much of “poor lighting” failure is detection, alignment, embedding quality, or both?
- Would a calibrated brightness/exposure-aware quality term help, or is the main issue the video source?

### Pose and angle robustness
- Does the mesh-based pose estimate improve robustness over the 5-point fallback in practice?
- Are there repeatable failure modes at yaw/pitch/roll ranges that matter for door cameras?
- Does frontality-based gating already reduce bad enrollments enough?

### Embedding quality
- Is the fused average materially better than ArcFace-only on authorized genuine/impostor pairs?
- Is AdaFace contributing enough to justify the doubled inference cost?
- Does flip averaging help enough to keep, given the cost?

### Multi-face batch processing
- Is batch size 8 a good default, or does the current workload benefit from larger or smaller batches?
- Does embedding prefetch in the tracker reduce per-frame latency in multi-face scenes?
- Are there cases where batch padding or tiling adds work without benefit?

### Cross-camera identity consistency
- Does the tracker gallery and similarity threshold hold identity across cameras, or does reidentification drop too much when a person moves?
- Are there cases where the tracker reacquires the wrong person because gallery size or similarity threshold is too loose?

### Occlusion recovery
- Does coasting and reacquisition behave well on partial occlusion in the current tracker?
- Is the lost TTL and reacquire similarity well-matched to the kind of occlusion expected at a door?

### Presentation-attack detection
- Does the current stillness check cover the primary known threat model for this setting?
- What gaps remain for replay/video, masks, and moving-print scenarios?
- Is blink-only evidence enough, or should a second cue be added only if it is measurable and not a false-comfort feature?

## Proposed benchmark protocol

This protocol is a plan, not a completed result. It should run on a properly authorized evaluation set only.

### Dataset requirements
- Authorized faces only.
- No real student biometrics used unless explicitly authorized and handled under the same privacy rules as the live system.
- Include the conditions the demo cares about: small faces, side angles, poor lighting, multiple people, occlusion, and a small set of obvious presentation-attack proxies for local testing only.

### Metrics
- Genuine and impostor similarity distributions for each recogniser candidate.
- Equal error rate or a chosen operating point and the corresponding FAR/FRR.
- Verification latency per face and per frame under fixed settings.
- Identification accuracy in multi-face and cross-camera settings where applicable.
- Detection recall on small/poor faces at a fixed precision target.

### Comparison candidates
- Fused (current default).
- ArcFace-only.
- SFace-only.
- Same recogniser with landmarks on vs off.
- Same recogniser with deeper scanning on vs off.
- Same recogniser with current thresholds vs a tightly bounded sweep around the existing profile thresholds.

### Controls
- Keep input shape, normalization, flip policy, and quality gating constant where the comparison is about the backbone.
- Repeat measurements enough times to report variance, not one lucky run.
- Record hardware, provider, model files used, and environment.

## Current hypotheses worth testing

H1. Fused is likely stronger than ArcFace-only for difficult faces, but it costs more and may not be necessary for the demo if ArcFace already meets the target FAR/FRR.

H2. The biggest practical accuracy wins for a door demo may come from detection and quality gating, not from embedding dimension.

H3. MediaPipe landmarks are the largest optional cost in the analysis path; turning them off when they are not needed for liveness or gaze could improve throughput without changing recognition.

H4. Batch embedding already exists; the main latency question is whether the current single-face and prefetch logic uses it well enough in multi-face scenes.

H5. The current liveness check is a reasonable stillness check; its gaps are real and should be stated plainly rather than masked by adding an unverified cue.

H6. Cross-camera consistency is more a tracker/gallery/threshold question than a backbone question for the cases likely to appear in a single-building demo.

## What should not be done from this research alone

- Do not swap the default recogniser without benchmark evidence on authorized data.
- Do not change thresholds without a calibrated sweep and a clear operating-point rationale.
- Do not add a new liveness cue just because it sounds reassuring.
- Do not assume fp16 vs fp32 or larger backbones are improvements until they are measured.

## Decision criteria

Any change to the recognition stack should be justified by at least one of:
- A measurable improvement on the authorized benchmark protocol.
- A measurable reduction in latency or resource use at equal or better accuracy.
- A clearly documented operational benefit that is not just “feels more modern”.

If a candidate does not beat the current default on the target metrics and the demo constraints, keep the current default and improve the surrounding pipeline instead.
