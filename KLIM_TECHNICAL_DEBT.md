# KLIM Technical Debt — Phase 1

## High priority

### T1. Startup model/backends are not surfaced as an explicit readiness contract
- Files: `klim/ui/main_window.py:_boot_worker`, `klim/inference/models.py`, `klim/inference/runtime.py`
- Evidence: boot worker runs dummy tensors; app does not assert a formal “required models present + usable” contract.
- Impact: a missing or misnamed model can fall back silently (SCRFD->YuNet, fused->arcface->sface), which is surprising in a showcase.
- Fix: add a small startup readiness check that lists active provider, active recogniser, and any fallback, and raise a clear error if a required model is missing.
- Validate: assert startup output includes provider + recogniser + fallback reason; assert missing required model is fatal or clearly flagged.

### T2. Encryption is Windows DPAPI only and the non-Windows path is not made explicit in app behavior
- Files: `klim/memory/secure.py`, `klim/memory/store.py`, `klim/assistant/keys.py`
- Evidence: `secure.AVAILABLE = sys.platform == "win32"`; protect is real on Windows.
- Impact: on non-Windows or a different account, some protected blobs may be stored plaintext or fail to unwrap, which would break memory/key loading.
- Fix: document DPAPI dependency; if support for other platforms is planned, add an explicit mode/error instead of silent no-op.
- Validate: on Windows, confirm a real thumbnail is protected and only this account can unwrap it.

### T3. First-run entry-camera rule and role setup are not obviously discoverable
- Files: `klim/attendance.py:first_run_entry`, `klim/ui/main_window.py:_first_camera_is_entry`
- Evidence: first camera becomes entry only when no roles exist; UI emits a log line but no prominent status.
- Impact: a demo operator may not know why the first camera books people in.
- Fix: surface a clear “entry camera assigned” status in the attendance console.
- Validate: fresh book with one camera shows the entry-camera notice.

## Medium priority

### T4. Liveness state is not exposed per subject in the UI/observer
- Files: `klim/analysis/liveness.py`, `klim/core/hub.py:tick`, `klim/ui/overlay.py`, `klim/ui/main_window.py`
- Evidence: hub prints a `[liveness]` line for denied faces, but the per-subject verdict is not surfaced as a visible state for operator or observer.
- Impact: an operator cannot tell whether a face was booked because it moved/blinked, or because liveness was unchecked.
- Fix: expose a liveness label per subject in overlays and observer output.
- Validate: still face shows “unchecked/denied”, moving face shows “live”.

### T5. Installer post-state is not easy to verify
- Files: `tools/install_windows.ps1`, `installer/klim.nsi`
- Evidence: firewall rule needs elevation; success/failure is logged but not surfaced as a persistent console status.
- Impact: a failed rule leaves the phone page non-functional without a clear in-app cue.
- Fix: add a small in-app indicator for “phone rule present/absent”.
- Validate: after install, console shows rule state.

### T6. Test and docs claims are partly unverified in this audit
- Files: README.md, `tools/setup_models.py`, `tests/`
- Evidence: README says setup checks each model against a fixed SHA-256 and downloads about 1.2 GB; README gives specific fps/profile numbers for a specific motherboard/GPU.
- Impact: those are either true or not; they should not be presented as verified unless exercised.
- Fix: run `tools/setup_models.py` end-to-end once and re-measure performance on target hardware before quoting numbers.
- Validate: one successful setup run and one performance run on target hardware.

## Lower priority

### T7. Platform lock-in is broad and not abstracted
- Files: `klim/sources/discovery.py`, `klim/memory/secure.py`, `klim/inference/runtime.py`
- Evidence: MSMF/DSHOW discovery, DPAPI, DirectML.
- Impact: cross-platform use needs rework.
- Fix: flag as Windows-on-arrival in docs; abstract only if multi-platform is a goal.

### T8. Recogniser default is machine-dependent
- Files: `klim/inference/models.py:_choice`, `klim/assistant/keys.py`
- Evidence: default is “fused if available”, else arcface, else sface, plus env/key overrides.
- Impact: the “default recogniser” is not a fixed artifact across machines.
- Fix: print the chosen recogniser and the reason at startup; keep that in the system panel.

### T9. Migration pause surface is good but could be clearer
- Files: `klim/memory/store.py`, `klim/ui/main_window.py:_boot_worker`, `_migrate_memory`
- Evidence: when `migrate_from` is set, memory is disabled until migration completes, and the boot worker emits a line.
- Impact: an operator may see “recognition paused” without a plain cause.
- Fix: add a short cause string in the UI for the pause.
- Validate: pause state shows cause.

### T10. Legacy rename artifacts in comments/tools
- Files: throughout the tree from the Samaritan/Gotham -> Klim transition
- Evidence: some comments and tooling still reference old names.
- Impact: minor confusion.
- Fix: clean up references over time; not a blocker.

### T11. No local “which models are active” summary panel
- Files: `klim/ui/`, `klim/inference/`
- Evidence: provider is shown in telemetry, but a concise model list with active/fallback is not a first-class panel.
- Fix: add a short model/provider summary to the system panel.
- Validate: system panel lists active detector, recogniser, landmarker, and provider.
