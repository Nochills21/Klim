# KLIM Showcase Readiness — Phase 1

**Goal**: define what must be true before a demo, and what is already verified.

## Verified before a demo

- The app starts and loads models on this machine: detection on DirectML, recognition = KlimFaces.
- The test suite runs clean (203 tests OK) for liveness, recognition, tracking, resilience, migration, attendance roles/enroll/observe.
- Attendance basic rules hold in a synthetic test: one `in` per person per day path, no duplicate punch on a repeated `in`, auto check-out only after unseen time.
- Memory is encrypted SQLite with DPAPI on Windows and an atomic restore path.
- LAN certificate generation and TLS context load work.

## Ready to demo if the machine is Windows with a DirectX 12 GPU and the models are present

- Detection/recognition provider and model files are assertable at startup and in the system panel.
- Camera enumeration is Windows MSMF/DSHOW only.
- The first camera on a fresh book becomes the entry camera automatically; that is the key first-run behavior for a door demo.

## Not yet ready for a general audience until these are done

- A real camera or authorized video playback on the showcase machine.
- A visible liveness state per subject in the UI/observer (enabled / unchecked / live / denied).
- A visible post-install firewall-rule state for the phone page.
- A clear “which models are active / which fell back” readout at startup.
- An end-to-end installer run on a clean user account, including the UAC firewall step.

## Showcase-safe operating notes

- Do not present recognition accuracy numbers from the README as measured on the demo machine; they are hardware-specific and were not reproduced here.
- Do not present the SHA-256 model download claim as verified unless `tools/setup_models.py` has been run end to end.
- If dense landmarks are off for speed, liveness becomes “unchecked” and booking falls back; say so if asked.
- The phone page needs the inbound TCP 8710 rule; if the rule is absent, the page will not connect.
- Cloud backup is optional and off by default; do not imply it is active unless env vars are set.

## Minimal pre-demo checklist

1. Confirm `klim/__main__.py` boot prints provider, recogniser, and any fallback reason.
2. Confirm at least one camera or an authorized video file opens.
3. Confirm the first camera becomes entry on a fresh book, and that `in`/`out` rules behave as expected with one enrolled employee.
4. Confirm the liveness state is visible for a still vs moving face.
5. If showing the phone page, confirm the firewall rule is present and the certificate is accepted on the phone.
6. If showing restore/backup, set the env vars and confirm status and sync behavior.
