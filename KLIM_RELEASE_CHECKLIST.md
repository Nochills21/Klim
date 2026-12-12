# Klim — release checklist (v0.2.0)

Status is what was actually observed on 2026-12-12. "Unverified" means it was not run;
it is not a pass.

## Code and tests

| Item | Status | Evidence |
|------|--------|----------|
| Full unit suite | verified | `Ran 285 tests in 350.019s` — `OK` |
| Attendance integrity | verified | `tests/test_attendance_integrity.py` |
| Liveness / PAD | verified | `tests/test_liveness.py`, `tests/test_pad_gate.py` |
| Recognition regression | verified | 38 recognition/threshold/calibration tests OK |
| AI Observer isolation | verified | `tests/test_observer_intelligence.py` |
| LAN security | verified | 45 LAN tests OK |
| Database migration from old book | verified | `tests/test_release_hardening.py` |
| Storage error during booking | verified | injected `OperationalError`; no row left |
| Demo isolation | verified | demo smoke run: separate folder, 3 sample codes, prod log untouched |
| UI JavaScript syntax | verified | `node --check app.js attendance.js` |
| UI visual review at 100/125/150% scaling | **unverified** | no screen recording or multi-DPI run |
| Demo mode end to end | verified | source and packaged builds: demo class, version, 3 codes, 1 demo feed |

## Build and installer

| Item | Status | Evidence |
|------|--------|----------|
| Models present and hashed | verified | `tools/verify_models.py` |
| PyInstaller build | verified | `dist/Klim/Klim.exe` + `tools/verify_build.py` |
| Installer built by NSIS | verified | `dist/Klim-Setup-0.2.0.exe`, 1,182,631,222 bytes, exit 0 |
| Installer SHA-256 matches notes | verified | `231aee37e1472ceea809987a14354855e398f5ce65d1fed2edb3358d21ec83e2`, checked with two tools |
| Installer version metadata | verified | FileVersion 0.2.0.0, ProductVersion 0.2.0 |
| Version shown in app | verified | `v 0.2.0` in demo smoke run |
| App starts from packaged build | verified | smoke run of `dist/Klim/Klim.exe` (see audit) |
| Portable folder in path with spaces / non-ASCII | verified | see audit |
| Silent install `/S` | **unverified** | not run |
| Uninstall keeps `%LOCALAPPDATA%\Klim` | **code inspection only** | `installer/klim.nsi`, `tools/install_windows.ps1` |
| Clean Windows VM install | **unverified** | no VM available |
| Windows 10 | **unverified** | only Windows 11 tested |
| Code signing | **absent** | SmartScreen warning expected |

## Release notes and publication

| Item | Status |
|------|--------|
| Notes name the exact asset and its SHA-256 | verified by `release_windows.ps1` checks |
| Notes describe tested OS honestly | fixed in this phase (Windows 10 marked unverified) |
| v0.1.0 mismatch documented | yes; see audit |
| v0.2.0 not uploaded | yes; upload needs an explicit decision |
| Existing release not overwritten | enforced by `release_windows.ps1` and workflow |

## Operator readiness

| Item | Status |
|------|--------|
| Install/recovery guide | `KLIM_INSTALL_AND_RECOVERY.md` |
| Security/privacy statement | `KLIM_SECURITY_AND_PRIVACY.md` |
| Demo runbook | `KLIM_DEMO_RUNBOOK.md` |
| Version and demo badge visible | verified in demo smoke run |
| Clear degraded/offline states | code + tests; not viewed on screen |
