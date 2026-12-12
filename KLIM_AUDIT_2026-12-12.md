# Klim reliability audit - December 12, 2026

Branch: `audit/reliability-2026-12-12`, cut from `showcase/stabilization`
(the same code as `main` plus the documentation deliverables). `main` is unchanged.

This report lists what was found, what was changed, and what was checked. It does not
claim a full security review, a presentation-attack evaluation or a recognition
accuracy benchmark: none of those were run.

## 1. Release pipeline

### Findings

- The workflow built the installer without preparing models, without verifying them,
  and without running the tests. A build could succeed with a missing model and only
  fail on the operator's machine.
- `Klim.spec` copied `models/` without checking that the files were there.
- `scripts/build_windows.bat` went straight to PyInstaller.
- `release_windows.ps1` published whenever `-Publish` was passed, without checking
  credentials, without guarding an existing release, and without checking what was
  uploaded.
- The published `v0.1.0` release in `Nochills21/Klim-Releases` does not match its own
  notes. The notes say `Klim-Setup-0.1.0.exe`, 1,057,116,694 bytes, SHA-256
  `e8e42ea3a015ef023a5d5805d5f2f5a014d0192905ca1258d36a5d0bb1c04262`. The only asset on
  the release is `Klim.exe`, 14,542,309 bytes, SHA-256
  `412d8d4aa886766b488f171028fa0216ccf458d65880d3c7ff3710a24185fb37`. That 14 MB file
  is the executable, not the installer. The release is also marked prerelease.
  It was not modified. A new version, 0.2.0, is prepared instead.

### Changes

- `tools/verify_models.py`: checks the five published models against their SHA-256,
  checks the four derived models by loading them with ONNX Runtime and by minimum
  size, and checks the web assets. Exit code 1 on any problem.
- `tools/verify_build.py`: checks `dist/Klim` for the exe, all models, the web UI and
  fonts, five Qt libraries (including WebEngine) and the ONNX Runtime/MediaPipe DLLs.
- `Klim.spec`: refuses to package when a required model or UI asset is missing.
- `scripts/build_windows.bat`: verifies models before PyInstaller and the package
  after it.
- `scripts/release_windows.ps1`: verifies models before build; verifies the package;
  checks the installer name, size and SHA-256; checks that release notes name the
  asset and carry the hash; refuses to publish over an existing tag unless
  `-AllowExisting`; stops with a clear message when `gh` or credentials are missing;
  checks the uploaded asset's name, size and digest after upload.
- `.github/workflows/release.yml`: model preparation and verification, the unit suite,
  packaging, package verification, then the release. Defaults the release repository
  to `Nochills21/Klim-Releases` and fails before building when `RELEASE_TOKEN` is
  missing.
- `installer/klim.nsi`: version bumped to 0.2.0 so v0.1.0 stays untouched.

## 2. Recognition and liveness integrity

### Findings

- `Hub.tick` booked a matched face when the liveness verdict was `unchecked`. With
  dense landmarks off, or a face too small to mesh, there was no evidence either way
  and the gate still booked.
- Liveness history was keyed by `(feed_id, track_id)`. Track IDs restart at 1 in every
  tracking session, so a new session could inherit a previous session's blink or
  motion evidence for the same number.

### Changes

- `klim/core/feed.py`: `Feed.session` increments on every tracking start and stop and
  is exposed as `tracking_session`.
- `klim/core/hub.py`: liveness and warning keys are `(feed, session, track)`. When a
  feed's session changes, the hub forgets that feed's old samples and per-track
  warnings before looking at new frames.
- `klim/analysis/liveness.py`: `forget_prefix()` drops a feed's old keys; the
  docstring now states the gate fails closed.
- Attendance gate: `unchecked` and `not live` both block the booking. The operator
  gets a `liveness_block` event and a console line. Visual tracking and face memory
  are untouched: observation continues, only booking is blocked.

### Tests

`tests/test_pad_gate.py`: still photo blocked; moving face booked; no-landmark face
blocked with a warning; observation continues for an unchecked face; a new session
with reused track IDs cannot reuse old movement; a live face in the new session is
still booked; session increments on start and stop; `forget_prefix` scope.

## 3. Worker reliability

### Findings

- `Feed._run` built the analyser and embedder before its `try`. A missing, corrupt or
  unloadable model killed the thread with no state, no event and no error for the
  operator. The capture thread kept running.

### Changes

- `_open_worker()` closes the analyser if the embedder fails.
- `_fail_worker()` sets `worker_error` with the exception type and message, stops
  capture, sets the feed status to `failed` with the reason, emits `worker_failed`
  and prints it.
- The 25-fault reload path uses the same guarded opening.
- The final `analyzer.close()` is guarded.

### Tests

`tests/test_feed_worker.py`: missing embedder model, corrupt detector model, embedder
failure after the analyser was created (analyser closed), and a healthy start that
reports no error.

## 4. Privacy and security

Findings and exact data locations are in `KLIM_PRIVACY_DATA_FLOW.md`.

- Biometrics are DPAPI-protected inside SQLite; labels, times, source names, scores
  and the attendance book are plaintext. The database is not encrypted.
- External AI transmission: the disclosure and a consent gate were added. Without
  `:consent yes`, the observer refuses to send. `Operator.notes` is removed from tool
  results before serialisation. Images, descriptors, meshes and thumbnails are never
  serialised.
- Cloudflare D1 receives roster, policy, corrections and punch events; no biometrics.
- LAN server: `Content-Length` is parsed as a bounded, non-negative integer (0-4096)
  before any body read; negative, non-numeric and oversized values get 413 and the
  connection is closed. Requests at the limit still work.

### Tests

`tests/test_lan.py`: negative, non-numeric and oversized lengths, plus a body exactly
at the limit. `tests/test_consent.py`: blocked without consent, allowed with consent,
no provider needs no consent, operator notes withheld.

## 5. QA gates

- `scripts/check_attendance_ui.mjs` now checks the committed design: Bricolage font,
  pine/manila/stamp tokens, reduced motion, focus rings, attendance-mode rule, scoped
  selectors; and the live check expects pine `rgb(27, 49, 41)` and a Bricolage hero.
- `GATES.md` describes the committed console. Its old Night Shift evidence is marked
  as history, not proof. G4 (live render) and G6 (visual review) are left unchecked
  because they were not re-run against this build.
- `tests/test_showcase_verify.py` no longer skips: it asserts the shipped stylesheet
  and that the gate script checks it.

## 6. Performance baseline

Measured with `tools/benchmark_klim.py` on this machine, one still image
(`tests/data/lena.jpg`), DirectML provider, KlimFaces recogniser, 20 frames. Reproduce
with the same command and the same image; a different image or GPU will differ.

| Measure | Value |
|---|---|
| Analyser start-up | 532 ms |
| Embedder start-up | 1,330 ms |
| Analyse (detect + landmarks + quality) | 111 ms mean, 82 ms median |
| Detect | 82 ms mean |
| Landmarks | 28 ms mean |
| Single embed | 258 ms mean |
| Batched embed (1 crop) | 209 ms mean |
| Two-feed alternating throughput | 10.5 fps |
| Sustained 200 frames | 19.1 s, 35 s CPU, RSS 766.5 -> 767.5 MB |
| RSS after model load | 592 MB (from 98 MB at start) |

GPU utilisation is not reported: DirectML has no public per-process counter.

No optimisation was applied in this branch. Each candidate in
`KLIM_PERFORMANCE_PLAN.md` must be measured against this baseline on the same image
and the same machine before it is accepted.

## 7. Verification

- Unit suite: `Ran 222 tests in 374.543s` - `OK` (exit 0).
- UI checks: `fonts self-hosted`, `attendance tokens present`, `markup wired`
  (exit 0 each).
- Models: `VERIFY OK: 9 model files, 6 web assets`.
- Packaging: PyInstaller exit 0; `tools/verify_build.py` reported `BUILD VERIFY OK`
  (exe, 9 models, 5 web files plus fonts, 5 Qt libraries, 2 runtimes).
- Installer: `Klim-Setup-0.2.0.exe`, built by NSIS 3.10 with LZMA solid
  compression: 1,057,413,063 bytes, SHA-256
  `b4e80391067918c7f5f0f301459d954d86f0138560adaa65ec3d7aa5120570e0`.
  `dist/release-notes.md` names that file, that size and that hash (the release
  script checks all three).
- Nothing was uploaded. `v0.1.0` in `Nochills21/Klim-Releases` was not changed.
- The installer was not run and the installed app was not started in this audit.

## Remaining limitations

- Recognition accuracy was not measured; no labelled evaluation set was run.
- Liveness catches still photographs and paused frames. It does not catch replay
  video, masks or 3D models. See the docstring in `klim/analysis/liveness.py`.
- The live DOM gate (G4) and a fresh visual review (G6) were not re-run.
- The installer is not code-signed.
- The SQLite database is not encrypted as a whole.
- The Cloudflare backup and the external AI provider were not contacted during this
  audit; their behaviour is described from the code.
