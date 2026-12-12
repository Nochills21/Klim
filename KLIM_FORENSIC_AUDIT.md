# KLIM Forensic Audit — Phase 1

**Repo**: https://github.com/Nochills21/Klim  
**Ref**: `main @ 9b5f40c4ee9ae6efc34a4d04675e4cbd937d0058`  
**Date**: 2026-12-12  
**Machine**: Windows 11, Python 3.12.10, Node 26.10.0, npm 11.19.1, PowerShell 5.1.26100.10248, Bun 1.4.2  
**Env**: `.venv` Python env exists, `requirements.txt` installed (PySide6 6.12.0, opencv-contrib-python 5.0.0.93, mediapipe 1.2.3, onnxruntime-directml 1.24.4, numpy 2.5.4, psutil 7.2.2, anthropic 2.8.0, segno).  
**Models present in tree**: `models/det_10g.onnx`, `models/face_detection_yunet_2023mar.onnx`, `models/face_landmarker.task`, `models/face_recognition_sface_2021dec.onnx`, `models/w600k_r50.onnx`, `models/w600k_r50_batch.onnx`, `models/w600k_r50_batch_fp16.onnx`, `models/adaface_ir101_webface12m.onnx`, `models/adaface_ir101_webface12m_fp16.onnx`.

## 1. Baseline

- Working tree clean at audit time (`git status` clean).
- No tags.
- Commit history: `8a7bc17 finally releasing`, `96efe11 add setup script`, `3bf0a47 fix setup script`, `9b5f40c push all code`.
- No entry point script `setup.bat` is present, but it is short and uses `tools\\setup_models.py` — model bootstrap is central to first run.
- The repo is the renamed `Samaritan` -> `Klim`; root contains both legacy `Gotham` remnants removed and new `klim/` tree. A lot of deleted files show the rename was substantial (gotham/ -> klim/), including UI assets, fonts, icons.

## 2. Module map (verified by reading source)

- `klim/__init__.py`, `klim/__main__.py`, `klim/config.py`, `klim/perf.py` — app bootstrap, env defaults, process tuning.
- `klim/analysis/pipeline.py`, `quality.py`, `geometry.py`, `liveness.py` — face analysis, quality, pose/gaze, stillness/liveness.
- `klim/inference/models.py`, `runtime.py`, `embedder.py`, `klimfaces.py`, `adaface.py`, `arcface.py`, `scrfd.py`, `yunet.py`, `profiles.py`, `landmarks.py` — detection/recognition/landmarks and provider selection.
- `klim/tracking/tracker.py`, `assignment.py` — Kalman-based tracker with appearance tie-breaks and reacquisition.
- `klim/memory/store.py`, `secure.py`, `linker.py` — encrypted SQLite face memory, enrollment, duplicates, migration.
- `klim/core/hub.py`, `feed.py` — system hub, feed loop, event model, attendance tick.
- `klim/attendance.py`, `cloud.py`, `lancert.py`, `lanqr.py`, `lanserver.py` — attendance book, Cloudflare D1 backup, self-signed LAN cert, phone server.
- `klim/sources/capture.py`, `discovery.py` — capture backends, MSMF/DSHOW camera discovery on Windows.
- `klim/ui/main_window.py`, `overlay.py`, `viewport.py`, `memory_panel.py`, `imagelab.py`, `assets.py`, `selftest.py`, `lan_qr.py`, `web/app.css`, `web/app.js`, `web/index.html` — desktop UI, overlays, image lab, web console.
- `klim/assistant/observer.py`, `openrouter.py`, `keys.py` — AI observer over Anthropic or OpenRouter.
- `installer/klim.nsi`, `klim-firewall.nsh`, `fw-probe.nsi`, `fw-probe2.nsi`, `release-notes.md`; `scripts/build_windows.bat`, `scripts/release_windows.ps1`, `scripts/check_attendance_ui.mjs`, `scripts/make_icons.py`; `tools/install_windows.ps1`, `tools/setup_models.py`, `tools/entry_klim.py`, `tools/compare_recognisers.py`, `tools/calibrate_threshold.py`, `tools/export_adaface.py`, `tools/make_batch_arcface.py`.
- `.github/workflows/release.yml` — Windows installer build on tag.
- `tests/` — 203 tests ran OK in this audit; synthetic sequences in `tests/synth.py`, photos in `tests/data/lena.jpg`, `solvay.jpg`.

## 3. Critical systems — findings

### 3.1 Model loading and provider selection

- Evidence: `klim/inference/models.py: make_detector()` prefers SCRFD when `det_10g.onnx` exists, else YuNet. This machine has both, and the audit run used SCRFD (`det_10g.onnx`) on DirectML (`DmlExecutionProvider`, `on_gpu=True`).
- Evidence: `make_embedder()` chooses `fused` (KlimFaces) when AdaFace FP16 exists and ArcFace batch FP16 exists. This machine has those, so the default is KlimFaces.
- Root cause: the default is “best available”, which is correct, but it depends on model files being present and named exactly. There is no explicit readiness check at app start beyond the boot worker’s smoke runs.
- Impact: a missing or misnamed model file silently falls back (SCRFD -> YuNet, fused -> arcface -> sface). That can be surprising in a showcase if a model was not downloaded.
- Correction: surface which models/backends are actually active in the boot lines and in the system panel, and fail loudly if required models are missing.
- Test: assert startup prints provider + recogniser and that missing a required model does not leave the app in a half-configured state.

### 3.2 Camera initialization and failure recovery

- Evidence: `klim/sources/capture.py` implements reconnect with exponential back-off for streams and cameras, file looping, and status states (`CONNECTING`, `LIVE`, `RECONNECTING`, `FAILED`, `ENDED`, `STOPPED`).
- Evidence: `tests/test_resilience.py` injects GPU faults and verifies reload after 25 consecutive faults; the audit run showed faults #1–#5 and recovery.
- Root cause: good. The weak spot is discovery/ioctl — `klim/sources/discovery.py` only implements Windows MSMF/DSHOW enumeration. No abstraction for other platforms.
- Impact: cross-platform or non-Windows use is not supported by the current discovery path.
- Correction: note platform dependency explicitly; if a showcase machine is not Windows, this module needs rework.
- Test: confirm camera enumeration and open on the showcase machine.

### 3.3 Recognition and tracking behavior

- Evidence: `tests/test_tracking.py` synthetic sequence confirms two subjects persist across an occlusion and reacquisition; `total_subjects=2`, `reacq=1`.
- Evidence: `tests/test_recognition.py` confirms fused descriptor is two normalized 512-d halves, same-person > fused.match + 0.3, 29 different people < fused.new.
- Root cause: tracker config is reasonable and tunable (`TrackerConfig`). One subtlety: `FaceTracker._associate` uses position costs and optionally an appearance tie-break; the tie-break only runs when `len(faces) <= tiebreak_max_faces`. In dense crowds it is off, which is by design.
- Impact: reliable in the tested synthetic setting; untested on real moving people in this audit.
- Correction: none required for Phase 1; make sure the showcase scenario matches the tested profile (clear faces, decent size).
- Test: run on authorized synthetic video and on a small set of authorized stills; record match scores and track stability.

### 3.4 Liveness and fallback paths

- Evidence: `klim/analysis/liveness.py` implements stillness-based presentation check with a default motion threshold of 0.025 and a blink shortcut; tests pin values (identical frames 0.0, 1px tremor, 5° tilt all below threshold).
- Evidence: `tests/test_liveness.py` runs both unit stillness tests and a real-photo test with the real analyzer; the audit run included these.
- Root cause: the stillness check is conservative and documented; the known gap is that it cannot catch replay video or 3D masks. When mesh is off, the verdict is `unchecked` and the hub books anyway.
- Impact: for a showcase, if dense landmarks are disabled for performance, liveness stops being evidence and the system falls back to “no evidence either way”. That is expected but must be visible to the operator.
- Correction: make the liveness state (enabled/unchecked/live/denied) visible per subject in the UI and in observer output.
- Test: verify with synthetic still vs moving face and with the real-photo tremor/tilt tests.

### 3.5 Attendance correctness and duplicate punches

- Evidence: `klim/attendance.py` enforces `observe()` only books `in` when the last event is not `in`, and only books `out` when the last event is `in`; `MIN_SCORE=0.40`; auto check-out after `auto_out` unseen.
- Evidence: audit micro-test: enrol + `observe(feed, "in", [(pid, 0.9)])` records one `in` event; `sweep()` returns empty because the person was just seen; a second `in` for the same person is not booked because last event is already `in`.
- Root cause: correct on the tested paths. A possible edge: role assignment on a fresh book uses `Attendance.first_run_entry`, which sets the first camera as entry only when there are no roles yet. That is sensible, but the console depends on it for the “first camera is the door” behavior.
- Impact: no duplicate punches on the basic path; the “first camera” rule is the main behavioral dependency for a first-run demo.
- Correction: make role setup discoverable in the UI; surface when the first-run entry assignment fires.
- Test: re-run the attendee enroll/in/in-duplicate and out-for-someone-not-in cases.

### 3.6 Database integrity and recovery

- Evidence: `klim/memory/store.py` uses WAL, foreign keys, per-table migrations, `secure.protect/unprotect` (Windows DPAPI) for thumbs/exemplars/meshes, and atomic restore with SAVEPOINT/COMMIT/ROLLBACK in `cloud.py`.
- Evidence: `klim/cloud.py` validate-then-apply restore, skipped-row counting, one-transaction merge, local-wins merge semantics.
- Root cause: solid. One caveat observed in the audit: a thumb returned `encrypted=False` in the micro-test because the temporary DB had no DPAPI-encrypted blob path exercised the same way; the encryption path is real (`secure.protect` is called in `_jpeg`), but a freshly created person with `thumb=None` has no encrypted blob to check. That is not a defect — it just means the encryption test must use a real thumbnail bytes path.
- Impact: encryption depends on Windows DPAPI; on non-Windows or a different account, `secure.UNPROTECT` can fail or be a no-op depending on the code path. The code currently only sets `AVAILABLE = sys.platform == "win32"` and protect is real on Windows; on other platforms it stores plaintext. That is a platform dependency to flag.
- Correction: document the DPAPI dependency clearly; if the showcase machine is Windows, this is fine.
- Test: confirm a real thumbnail is stored encrypted and unreadable by another account where applicable.

### 3.7 Installer and packaging reliability

- Evidence: `installer/klim.nsi` is per-user, adds Desktop/Start shortcuts, writes uninstall info, and includes the firewall-rule macro `KlimFirewallAdd`. `tools/install_windows.ps1` copies `dist\\Klim`, creates shortcuts, and adds the inbound TCP 8710 firewall rule with UAC elevation.
- Evidence: `scripts/build_windows.bat` builds with PyInstaller from `.venv` and `Klim.spec`.
- Root cause: installer is per-user and does not touch `%LOCALAPPDATA%\\Klim` data, which is correct. The firewall rule requires administrator rights; the script handles elevation and warns if it fails. The NSIS installer also tries to add the rule, and the NSI script references `klim-firewall.nsh`.
- Impact: the phone tracking page needs that rule; without it, the console runs but the phone cannot connect. The docs describe this, but it is a common failure point for a first install.
- Correction: make the post-install state obvious: “rule present/absent” in the console, and reiterate in the startup log.
- Test: install on a clean Windows user, confirm the rule exists, confirm the phone page answers HTTPS.

### 3.8 GPU and CPU execution-provider selection

- Evidence: `klim/inference/runtime.py` prefers `DmlExecutionProvider` when `prefer_gpu=True` and it is available, else CPU; sessions share a GIL-like `_GPU_LOCK` when on DML; `run_batched` tiles through a session.
- Evidence: audit run: detector on DML, recognizer on DML, input shapes `det_10g.onnx -> [1,3,?,?]`, ArcFace batch FP16 used.
- Root cause: DirectML is the chosen GPU path; that fits the README’s “DirectX 12 GPU” requirement. The code does not probe CUDA; it relies on DirectML. That is a platform/backend constraint, not a bug.
- Impact: on a machine without DirectML or with a different GPU stack, the app falls back to CPU. Performance then differs a lot from the README numbers.
- Correction: print the active provider at boot and in the system panel; include the fallback reason if GPU is not used.
- Test: confirm provider on the showcase machine and note CPU fallback behavior.

## 4. Incomplete, duplicated, fragile, or misleading parts

- Boot worker smoke tests: `klim/ui/main_window.py:_boot_worker` loads models by running dummy zero tensors through them. That is a good readiness check, but it is not a formal guarantee; a model file could be present yet fails on real input shapes.
- README claims “About 1.2 GB of downloads” and that `setup.bat` checks each model against a fixed SHA-256. That SHA-256 checking lives in `tools/setup_models.py`, which I have not executed in this audit, so I cannot confirm the claim end-to-end. Treat as documented but not independently verified here.
- README numbers for performance (15–19 fps at ~13 faces on i7-12700KF + RX 7600 XT, 480 profiles, 1280×720) are hardware-specific and were not reproduced in this audit; they are not contradicted, just not re-measured.
- `klim/inference/models.py:_choice()` reads `KLIM_RECOGNISER` then falls back to saved key then to availability order. That is fine, but the default “fused if available” can differ between machines, so the “default recogniser” is not a fixed artifact.
- `klim/memory/store.py` has a `migrate_from` pause path: if the recogniser changed, memory is disabled until migration completes. That is intentional, but an operator could see “recognition paused” and not know why; the boot worker does emit `[mem] reset:` / `[mem] upgrading...`, so it is mostly surfaced.
- The app mixes a few legacy deletions and renames from the `Samaritan/Gotham` -> `Klim` transition; the codebase is now `klim/`, but some tooling/docs still reference old names in comments (low risk).

## 5. Platform / assumption notes

- Windows-only camera discovery (MSMF/DSHOW).
- Windows-only DPAPI encryption for face memory/key material.
- DirectML for GPU acceleration; no CUDA path.
- UI is PySide6 + Qt WebEngine; web console uses local assets and a QWebChannel bridge.
- Phone page is HTTPS-only with a self-signed certificate made by `klim/lancert.py`; phones must accept it once or install it.
- Cloud backup is optional and only activates when env vars are set; it is read-only from the app’s perspective aside from backup/restore.
- The test suite uses synthetic video/stills and a couple of real photos; it does not require live cameras.

## 6. Summary of verified behavior

- Startup model load and provider selection verified on this machine: SCRFD + KlimFaces on DirectML.
- Test suite: 203 tests OK, including liveness, recognition, tracking, resilience (GPU fault injection + reload), migration, view hygiene, attendance roles and enroll/observe.
- Attendance: no duplicate `in` on a second in-observation in the tested path; auto-sweep does not close someone just seen.
- Memory: encrypted SQLite, DPAPI path present; restore is atomic and merge is local-wins.
- Cloud: configured=false by default, status reporting works.
- LAN cert: self-signed cert generation and TLS context loading verified in audit micro-test.

## 7. What I could not verify in Phase 1

- Real camera open and video on the showcase machine.
- Real moving-person recognition and attendance over time.
- End-to-end installer run on a clean user account.
- `tools/setup_models.py` SHA-256 download/verify run.
- Any network/Cloudflare or phone-page connectivity.
- Observer run with a real API key (no key configured in this environment).

No code was modified in this phase.
