# KLIM Compatibility Matrix — Track D

## Purpose
Record what the current Klim codebase assumes about platform, dependencies, deployment, database, security, offline operation, and recovery. Separate what has been verified in this phase from what is still untested.

This is a review document, not a change set.

## Platform

### Verified supported assumptions
- Windows desktop target.
- Windows camera discovery using MSMF/DSHOW backends.
- Windows DPAPI is used for protected memory/key material.
- LAN certificate generation is built in Python and does not require an external OpenSSL install.
- Self-signed LAN certificate covers localhost, the machine name, and the LAN address as best-effort.

### Likely-but-untested assumptions
- The app expects DirectX 12 / DirectML when it wants GPU inference.
- Non-Windows operation is not a current target.
- Running without a camera is supported for memory, images, and console work.

### Known platform constraints
- Camera discovery on Windows only.
- DPAPI protection is per Windows account.
- Firewall rule for the phone page needs one elevated step during install.

## Inference and hardware

### Verified behavior on this machine
- DirectML selected for detector and recognizer when available.
- SCRFD used when `det_10g.onnx` is present.
- Fused recognizer used when ArcFace batch FP16 and AdaFace FP16 are present.
- YuNet exists as a fallback detector.
- ArcFace-only and SFace-only remain available alternatives.

### Untested across hardware
- CUDA is not probed by the current code; GPU support is DirectML-oriented.
- Performance on CPUs without DirectML is not benchmarked here.
- Behavior on low-memory GPUs, integrated GPUs, or machines without the model files is not fully tested in this phase.
- Real multi-camera load on other machines is not measured here.

## Model file assumptions

### Required-ish files for the current default path
- `models/det_10g.onnx` for SCRFD.
- `models/face_detection_yunet_2023mar.onnx` as fallback detector.
- `models/w600k_r50_batch_fp16.onnx` for fused ArcFace batch FP16.
- `models/w600k_r50_batch.onnx` as the batch fallback.
- `models/w600k_r50.onnx` for ArcFace-only.
- `models/adaface_ir101_webface12m_fp16.onnx` or `.onnx` for AdaFace.
- `models/face_recognition_sface_2021dec.onnx` for SFace.
- `models/face_landmarker.task` for MediaPipe landmarks.

### Important caveat
- The current code chooses the recogniser and detector by file presence and availability, not by a fixed manifest contract.
- If model files are missing or misnamed, the app can fall back silently rather than failing loudly.

## Build and packaging

### Verified
- PyInstaller spec packages `klim/ui/web`, `models`, `LICENSES`, `LICENSE`, and `README.md`.
- Spec also collects mediapipe data and dynamic libs for mediapipe and onnxruntime.
- Hidden imports cover PySide6 web/engine pieces.
- Excludes are limited to tkinter, IPython, pytest, torch.
- A packaged build produced `dist/Klim/Klim.exe` with `models/` present under `_internal/models/`.
- Installer script copies the build to `%LOCALAPPDATA%\Programs\Klim` and creates Desktop/Start-menu shortcuts.
- Installer script adds the inbound firewall rule scoped to `Klim.exe`, TCP 8710, all profiles.

### Known packaging caveats
- Model files are large; the packaged build is large.
- Clean CI checkout behavior for the models directory should be checked explicitly, because the repo uses a model-heavy layout and a PyInstaller spec that expects models to be present at build time.
- If models are not present in the workspace at build time, the spec `("models", "models")` line would not package them, and the bundle would be missing model files.
- The release workflow builds on `windows-latest` with Python 3.12 and runs PyInstaller; it should also ensure model files exist in the checkout before packaging.

## Database

### Design
- Face memory is SQLite, WAL mode, foreign keys on, one shared connection, `check_same_thread=False`.
- Most mutations hold a lock.
- Schema has migration paths for exemplars, persons, and related tables.
- Attendance uses its own schema on the same store.

### Safety characteristics
- WAL improves concurrency characteristics compared with DELETE-style journaling.
- The store keeps meta for threshold, embed model, and migration state.
- Prune and clear paths exist, including VACUUM.
- Attendance has its own event and settings tables and writes audit rows.

### Untested in this phase
- Full recovery after a kill at scale.
- Recovery after corruption scenarios beyond what existing tests cover.
- Vacuum and clear behavior on a very large book in this phase.
- Multi-process access to the same store outside the app.

## Security and privacy

### Verified design points
- DPAPI protects sensitive memory/key material on Windows.
- LAN certificate and sealed key path exists; the sealed key is stored with a tag.
- Attendance book, memory, and keys live in the user data folder and are not packaged into the installer.
- PIN is stored sealed; comparison uses constant-time compare.
- Cloud backup is off by default until configured.
- LAN server serves read-only tracking by default.

### Privacy characteristics
- Face memory stores exemplars and thumbs; the data is local by default.
- Attendance records employee codes, names, departments, events, and corrections.
- Backups and LAN access should be treated as exposure paths and reviewed before production use.

### Untested in this phase
- Full threat modeling for a deployed school/office environment.
- Key recovery and data portability on account migration.
- Behavior if DPAPI is unavailable.

## Offline-first characteristics

### What works offline by design
- Face memory is local.
- Attendance recording is local.
- Camera monitoring is local.
- LAN tracking page is local on the office network.
- Cloud backup is optional and only active when configured.

### What depends on network or setup
- Cloud backup requires Cloudflare token/account setup.
- Phone tracking requires the LAN certificate, the app, and the firewall rule on Windows.
- Observer/AI features depend on an API key and network access.

## Recovery and rollback

### Recovery characteristics
- Attendance is append-oriented with audit rows.
- Memory has migration and audit paths for recogniser changes.
- The app has restart and reload behavior for GPU/model faults in tests.
- Attendance has restore from Cloudflare with confirmation gating for non-empty books.

### Rollback considerations
- Book data lives outside the installer, so install/uninstall does not destroy attendance or memory.
- Model or recogniser changes can require migration; the app pauses recognition during migration.
- Firewall rule and LAN certificate are local state; reinstalling or moving accounts can affect them.

## Deployment checklist ideas

1. Confirm model files present in the build source before packaging.
2. Confirm packaged bundle contains models.
3. Confirm install target and shortcuts.
4. Confirm firewall rule behavior on a real install if phone tracking is needed.
5. Confirm LAN certificate generation and TLS context load on the target machine.
6. Confirm data folders are per-user and preserved across install/uninstall.
7. Confirm cloud and LAN can be left off safely when not needed.
8. Confirm recovery path for attendance and memory before any large-scale deployment.

## Compatibility verdict for this phase

- For a Windows machine with DirectML and the model files present, the current code is a coherent, working baseline.
- For broader hardware, the main open questions are DirectML availability, model-file presence at build time, and real multi-camera load.
- The main deployment caveats are installer firewall elevation, model bundle completeness, and per-account DPAPI/LAN cert behavior.
