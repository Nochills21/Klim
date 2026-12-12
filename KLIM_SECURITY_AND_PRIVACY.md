# Klim — security and privacy statement

This statement describes what the code in this repository does. It is not a
certification and makes no claim beyond the measured behaviour below.

## Protected

| Item | Protection | Where |
|------|------------|-------|
| Face embeddings / biometric templates | Windows DPAPI (`CryptProtectData`), per Windows account | `klim/memory/secure.py`, exemplar and descriptor blobs |
| API keys (Anthropic, OpenRouter, Cloudflare) | DPAPI-sealed JSON file | `klim/assistant/keys.py` |
| LAN TLS private key | DPAPI-sealed before writing | `klim/lancert.py` |
| LAN PIN → session token | PIN compared with `hmac.compare_digest`; token from `secrets.token_urlsafe(32)`; tied to one client address; 8 h sliding expiry; 5 bad PINs or 10 bad tokens from one address bar it | `klim/lanserver.py` |
| LAN transport | HTTPS only with a self-signed certificate; TLS 1.2 minimum | `klim/lancert.py` |
| LAN request bodies | Explicit maximum, `Content-Length` validated before reading | `klim/lanserver.py` |
| Attendance integrity | Immutable audit trail, corrections supersede without deleting, atomic booking | `klim/attendance.py` |

## Not encrypted

- **The SQLite database file** (`memory.db`), its WAL and SHM files. Names, employee
  codes, departments, punch times, audit rows and saved face thumbnails are readable by
  any process or user that can read the file.
- Face thumbnails stored in `persons`/`exemplars` are JPEG bytes inside that file, not
  encrypted. The embeddings are DPAPI-protected.
- The application folder, logs and LAN public certificate.
- DPAPI protection is tied to the Windows account. Another account on the same PC, or
  an administrator who can act as that account, can decrypt the data. Disk-level
  protection (BitLocker) is recommended and is outside Klim.

## Local network exposure

- The phone page listens on `0.0.0.0:8710` by default so a phone on the same network can
  reach it. Set `KLIM_LAN=0` to disable it, or `KLIM_LAN_HOST` to bind one address.
- It serves attendance data for the current day/month to a client that knows the PIN.
  The PIN is shown in the console and in the log; treat it as a shared secret.
- It is not exposed to the internet by Klim. Do not port-forward it.
- The certificate is self-signed, so phones show a warning. There is no certificate
  pinning and no public CA.

## What can leave the machine

| Feature | Default | Data |
|---------|---------|------|
| AI Observer | off (no key) | question text, system prompt, bounded history, structured tool results (names/labels, profile codes, feed names, times, counts, scores, alerts). No images, embeddings, landmark meshes, files or database contents. `operator_notes` is removed. Provider policy applies after that. |
| Cloudflare backup | off (unconfigured) | attendance snapshot and punch records: device id, roster names/codes/departments, shift policy, corrections, punch times. No face data or images. |
| LAN phone page | on, PIN required | attendance data over the local network only. |
| Windows / DirectML | always | no telemetry from Klim. |

Nothing is sent by the Observer until a key is set **and** the operator records consent
(`:consent yes`). A missing key or consent leaves it offline.

## Logging

`klim.log` and the in-app console can contain names, employee codes, camera names,
addresses and error text. They contain no embeddings, no images, no API keys (the
console masks `:key`) and no PIN except the phone-page PIN that is intentionally shown
to the operator. Diagnostics added in Phase 4 contain only CPU, RAM, thread count and
per-feed counters.

## Known weaknesses and accepted risks

- No code signing; SmartScreen warning and no publisher identity in the binary.
- The operator is identified by the Windows account name. There is no separate login or
  role separation inside Klim.
- No encryption at rest for the database or thumbnails.
- No brute-force lockout beyond the per-address token/PIN throttle.
- Liveness detects still photos and paused frames; it does not claim to stop replay
  video, masks or 3D models.
- A local administrator can read or alter everything.

Report a suspected vulnerability privately to the maintainer; do not open a public
issue with exploit details.
