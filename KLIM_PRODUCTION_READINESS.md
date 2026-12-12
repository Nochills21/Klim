# Klim — production-readiness audit (Phase 5)

Branch: `audit/production-hardening-2026-12-12`. Version 0.2.0.
Date: 2026-12-12. Machine: Windows 11 Home 10.0.26300, Ryzen AI 7 445, Radeon 840M,
32 GB RAM.

This audit separates **verified here** from **not verified**. A missing entry is not a
pass.

## 1. Findings

| # | Severity | Finding | Status |
|---|----------|---------|--------|
| 1 | High | Published v0.1.0 release notes name `Klim-Setup-0.1.0.exe` (1,057,116,694 bytes, SHA-256 `e8e42e…`) but the only asset is `Klim.exe`, 14,542,309 bytes, SHA-256 `412d8d4a…`. The notes do not describe the artifact, and the asset is not a full installer. | **Not fixed by overwriting.** Documented; a new, verified v0.2.0 release is prepared. |
| 2 | High | README claimed all data "stays on this machine, encrypted". The SQLite database and face thumbnails are not encrypted. | Fixed in README; exact statement in `KLIM_SECURITY_AND_PRIVACY.md`. |
| 3 | Medium | `klim.__version__` was `0.1.0` while the installer was `0.2.0`; the UI showed a hard-coded `v 0.1`. | Fixed: one version `0.2.0`, shown in the UI from the running code, and a test ties it to the installer. |
| 4 | Medium | Release notes claimed Windows 10/11 and "no administrator rights" while only Windows 11 was tested and the optional firewall step needs elevation. | Notes corrected; Windows 10 marked unverified. |
| 5 | Medium | No controlled demo environment; production and demo data would share the book. | Fixed: `--demo` uses `%LOCALAPPDATA%\Klim-Demo`, sample roster, badge, separate keys/certificate; tested. |
| 6 | Medium | No upgrade test from a pre-Phase-2 book. | Fixed: test builds an old schema, opens it with current code, keeps the old punch and adds a new one. |
| 7 | Medium | Clean-machine install and silent install were never tested. | **Open / unverified.** No VM was available; the packaged app was tested on this machine only. |
| 8 | Low | Installer is unsigned. | Accepted risk; documented; SmartScreen warning expected. |
| 9 | Low | Face thumbnails are stored as plain JPEG inside an unencrypted SQLite file. | Documented, not changed; changing the storage format would be a migration with no evidence it is needed. |
| 10 | Low | `SHOWCASE_RUNBOOK.md` is stale (205 tests, old branch). | Superseded by `KLIM_DEMO_RUNBOOK.md`; old file kept for history. |

No high-severity defect was found in the LAN server, key storage, attendance integrity
or install/uninstall data separation during this pass. That is a result of reading the
code and running the tests, not a penetration test.

## 2. Changes in this phase

- Single version string (`0.2.0`) and a UI version field; the installer and Python
  package are tied by a test.
- `--demo` mode: separate data folder chosen before any store opens, three sample
  employees, approved synthetic clip, `DEMO` badge and title, separate log, no
  production read/write. Tested end to end from source.
- `KLIM_DATA_DIR` override in `config.data_dir()` (used by demo and tests).
- Demo clip bundled under `demo/` when the build has it.
- Release notes and README claims corrected.
- New tests: version/installer match, demo isolation, demo roster, upgrade from an old
  book, storage error during booking (`tests/test_release_hardening.py`).
- New documents: install/recovery, security/privacy, demo runbook, release checklist.

## 3. Evidence

| Check | Result |
|-------|--------|
| Full suite | `Ran 285 tests in 350.019s` — `OK` |
| Demo smoke from source | `DEMO MODE` log, version `0.2.0`, body class `demo`, roster `DEMO-001..003`, production log untouched |
| LAN tests | 45 passed |
| Recognition regression | 38 passed |
| Old database upgrade | passed (old punch kept, new punch added) |
| Storage error during booking | passed (no row left) |
| JavaScript syntax | `node --check` passed for `app.js` and `attendance.js` |
| Installer build | built, exit 0 |
| Packaged app start | demo run from the new build: exit 0, version 0.2.0, demo badge, 3 sample codes, one feed |
| Portable folder in a path with spaces and non-English characters | verified: `…\Temp\Klim Portable ÄÖÜ\Klim.exe` started and passed the same checks |
| Clean VM install | **not run** |
| Windows 10 | **not run** |
| Uninstall behaviour | code inspection only |
| UI at 125%/150% scaling | not run |

## 4. Release artifact

Filled by the build in this phase:

- File: `dist/Klim-Setup-0.2.0.exe`
- Size: 1,182,631,222 bytes
- SHA-256: `231aee37e1472ceea809987a14354855e398f5ce65d1fed2edb3358d21ec83e2`
  (confirmed twice: `Get-FileHash` and `sha256sum`)
- Version metadata: FileVersion 0.2.0.0, ProductVersion 0.2.0, CompanyName Clutch Marks, LLC
- Release notes: `dist/release-notes.md`, generated with the same hash and size
- Build gate: `tools/verify_models.py` (9 models), `tools/verify_build.py` (models,
  Qt libs, runtimes, web assets, fonts) — both OK
- Packaged app run: `…\Temp\Klim Portable ÄÖÜ\Klim.exe --demo --windowed --skip-boot`
  exited 0 after showing `DEMO`, version `0.2.0`, codes `DEMO-001..003` and one demo feed
- Compression: the installer uses zlib; lzma took more than 15 minutes for the same
  payload and was abandoned. This only changes the artifact size (1.18 GB).
- The packaged `Klim.exe` carries **no** Windows file-version resource; the version is
  shown in the app and in the installer metadata. Rebuilding the exe with a version
  resource is a remaining cosmetic defect.

The v0.2.0 release is **not uploaded**. The earlier v0.1.0 release is a prerelease and
is left unchanged.

## 5. Release recommendation

**NO-GO for an unrestricted public release today.** The code, tests, installer build
and packaged app pass on this machine, but two release gates are untested: installation
on a clean Windows account or VM, and a real camera through the packaged build. The
published v0.1.0 release is also wrong and must not be presented as valid.

**GO for a controlled internal pilot** after one person performs a clean-account install
from the verified installer, starts it, records one manual punch and one camera punch,
uninstalls it, and confirms the book survived. That run is the missing evidence.

Once that clean-machine run passes, the remaining known limits (unsigned installer,
unencrypted database, Windows 10 untested) are documented and accepted or explicitly
excluded from the support statement.
