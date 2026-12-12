# Klim — install, upgrade and recovery

Version 0.2.0. Tested on Windows 11 Home 10.0.26300, x64. Windows 10 is **not
verified**. No clean virtual machine was available in this phase; see the evidence
table in `KLIM_PRODUCTION_READINESS.md`.

## Requirements

- Windows 11 x64 (tested). Windows 10 x64: not verified.
- About 1.2 GB of download space, about 2 GB installed.
- DirectX 12 / DirectML for GPU inference. Without it the app runs on CPU and is about
  three times slower per frame; a `degraded` event and log line say so.
- No Python, no administrator rights for the app itself.

## Install

1. Run `Klim-Setup-0.2.0.exe` (per-user, no elevation).
2. The installer asks for a folder (default `%LOCALAPPDATA%\Programs\Klim`). A portable
   copy of the packaged app was started from a path with spaces and non-English
   characters (`…\Klim Portable ÄÖÜ`) and passed the demo checks; the installer's own
   directory page was not exercised with such a path.
3. It asks once for administrator approval to add the optional phone-page firewall
   rule (inbound TCP 8710, Klim.exe only). Declining keeps the app working; the phone
   page then needs a manual rule.
4. Start from the Desktop or Start-menu shortcut.

The installer is **not code-signed**. SmartScreen may warn; that warning is expected
and is not evidence of malware.

Silent install (`/S`), install into an existing install, and uninstall from the
Windows Apps list were **not** run in this phase.

## What is written where

| Path | Contents | Kept on uninstall |
|------|----------|-------------------|
| `%LOCALAPPDATA%\Programs\Klim` | program, models, Qt, DirectML | removed |
| `%LOCALAPPDATA%\Klim\memory\memory.db` (+ `-wal`, `-shm`) | face memory, employees, attendance book, audit | **kept** |
| `%LOCALAPPDATA%\Klim\keys.bin` | DPAPI-sealed API keys and settings | **kept** |
| `%LOCALAPPDATA%\Klim\lan` | self-signed certificate; private key DPAPI-sealed | **kept** |
| `%LOCALAPPDATA%\Klim\klim.log` | start-up, errors, crash trace | **kept** |
| `%LOCALAPPDATA%\Klim-Demo` | demo mode only: its own book, keys, certificate | kept; safe to delete |

Uninstall removes the program folder, shortcuts, registry entries and the firewall
rule. It never removes `%LOCALAPPDATA%\Klim`.

## Upgrade

Run the newer installer. It replaces `%LOCALAPPDATA%\Programs\Klim` and leaves
`%LOCALAPPDATA%\Klim` untouched. The database is upgraded in place when the app starts:
missing tables and columns are added, no row is deleted or rewritten. An older app
opening a newer database is not supported; keep the previous installer for rollback.

Rollback: uninstall, run the previous installer, keep the same data folder only if its
schema is not newer than that version.

## Backup

The database uses SQLite WAL. A copy taken while the app is running can be inconsistent.
Two supported methods:

1. **App closed (simple):** copy the whole `%LOCALAPPDATA%\Klim` folder to another disk.
2. **App running (consistent):**
   ```
   .venv\Scripts\python.exe -c "from pathlib import Path; from klim.memory.store import MemoryStore; MemoryStore().backup_to(Path(r'D:\klim-backup.db'))"
   ```
   `backup_to` uses SQLite's online backup API and writes one consistent file.
3. Optional: the Cloudflare backup (`:cloud` settings) keeps an off-machine copy of
   attendance records only.

Back up before every upgrade and before any recovery step.

## Restore

1. Close Klim completely (tray icon and window).
2. Copy the current `%LOCALAPPDATA%\Klim\memory` folder aside (do not delete it first).
3. Restore `memory.db` and delete stale `memory.db-wal` / `memory.db-shm` files if you
   replaced the database with a single-file backup.
4. Start Klim. It runs `quick_check` and a foreign-key check on open.
5. Open the book and check a recent day before using it.

Never "fix" a database by deleting it. A corrupt file is reported with its path and is
left on disk. Restore a backup instead.

## Damage and failure behaviour

| Situation | Behaviour |
|-----------|-----------|
| Interrupted shutdown / power cut | WAL with `synchronous=FULL`; a committed punch survives. The book is checked on the next open. |
| Corrupt database | Clear error naming the file; the file is not deleted or reset. |
| Database locked | 5 s busy timeout, then an error; no silent drop. |
| Disk full during a punch | The booking transaction rolls back; no half punch. Error shown. |
| Missing model files | The spec refuses to build. A packaged app with a missing model reports the worker failure on that feed; other feeds keep running. |
| DirectML unavailable | CPU fallback; about 3× slower; `degraded` event + log line. |
| Camera unavailable | Feed shows reconnecting/failed and keeps retrying; other feeds and the book continue. |

## Evidence

- Demo mode started from source and showed: version `0.2.0`, `DEMO` badge, demo book
  in `%LOCALAPPDATA%\Klim-Demo`, sample codes `DEMO-001..003`, production log untouched.
- Pre-Phase-2 database opened by the current code kept its old punch (test).
- Injected storage error during booking left no row (test).
- Installer packaging and hash: see `KLIM_PRODUCTION_READINESS.md`.
