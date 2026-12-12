# KLIM Performance Baseline — Phase 1

**Machine**: Windows 11 (this environment)  
**Python**: 3.12.10 in `.venv`  
**Packages**: PySide6 6.12.0, opencv-contrib-python 5.0.0.93, mediapipe 1.2.3, onnxruntime-directml 1.24.4, numpy 2.5.4, psutil 7.2.2, anthropic 2.8.0, segno  
**Active models/backend this run**:  
- Detector: SCRFD (`models/det_10g.onnx`) on `DmlExecutionProvider`  
- Recogniser: KlimFaces fused (`models/w600k_r50_batch_fp16.onnx` + `models/adaface_ir101_webface12m_fp16.onnx`) on DirectML  
- Landmarks: MediaPipe face landmarker (`models/face_landmarker.task`)

**Measured**:
- Model load + first-run smoke test passes during boot worker.
- Unit/integration test suite: 203 tests OK in 267.8s.
- Synthetic tracking: 2 persistent subjects, 1 reacquisition, occlusion coasting observed.
- Attendance micro-test: one `in` event recorded; duplicate `in` not booked in the basic path; sweep did not close a just-seen person.
- Liveness: unit stillness tests pass; real-photo tremor/tilt tests pass with the real analyzer.
- LAN cert: self-signed cert generated and TLS context loaded.

**Not measured in this audit**:
- Live camera frame rate.
- Real moving-person throughput.
- Real attendance over time.
- Installer runtime on a clean account.
- Cloud sync or phone-page latency.
- README performance numbers (i7-12700KF + RX 7600 XT, 480 profiles, 1280×720).

**Baseline summary**:
- CPU/GPU selection: DirectML GPU active for detector and recognizer on this machine.
- Memory/encryption: works on Windows with DPAPI; exact timing not profiled.
- Test harness is healthy enough to be the regression anchor.

**Next baseline step**: run a repeatable synthetic or authorized clip through the live pipeline and record detection fps, analysis fps, latency, subject count, and match-score distribution; store as the machine-specific number, not the README number.
