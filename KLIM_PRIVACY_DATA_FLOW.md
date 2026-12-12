# Klim privacy and data flow

Scope: this document describes what the code in this branch actually does on
December 12, 2026. It does not claim full database encryption. The SQLite file is
not encrypted; selected biometric fields are encrypted inside it.

## Local storage

### Face memory: `%LOCALAPPDATA%\Klim\memory\memory.db` (SQLite, WAL)

Encrypted with Windows DPAPI, per Windows user, with app entropy `klim.memory.v1`:

| Table | Column | State |
|---|---|---|
| `exemplars` | `emb` (face descriptor) | DPAPI blob |
| `exemplars` | `thumb` (face photo JPEG) | DPAPI blob |
| `persons` | `thumb` (profile photo JPEG) | DPAPI blob |
| `persons` | `mesh` (landmark mesh) | DPAPI blob |
| `sightings` | `thumb` | DPAPI blob |
| `candidates` | `thumb` | DPAPI blob |

Stored in plaintext in the same file:

- `persons.label` (the name or nickname an operator typed), `notes`, `alert`,
  `created`, `first_seen`, `last_seen`
- `exemplars.yaw`, `quality`, `created`, `person_id`
- `sightings.kind`, `source` (camera name), `start`, `end`, `frames`, `score`
- `candidates.score`, `label`, `source`, `t`, `status`
- `meta`: match threshold, model name, version markers

DPAPI means another Windows account, a copied file or a stolen disk cannot read the
blobs. It does not stop an administrator on the same account, or malware running as
that account, while Klim is installed. Anyone who can read the database can still see
labels, camera names and times.

### API keys: `%LOCALAPPDATA%\Klim\keys.bin`

One DPAPI-protected JSON document: Anthropic key, OpenRouter key, chosen OpenRouter
model, preferred recogniser, assistant consent flag. No plaintext copy.

### LAN certificate: `%LOCALAPPDATA%\Klim\lan\...`

The self-signed private key PEM is DPAPI-protected (`KEY_TAG` prefix). The
certificate itself is public by design (it is served at `/klim-lan.pem` so a phone
can trust it).

### LAN PIN

Stored in `meta` as `b"klim-pin-v1:" + DPAPI blob`. Older plaintext PINs are
re-encrypted on the next start.

### Attendance book

The attendance tables (employees, settings, punches, corrections) are not encrypted.
They contain names, employee codes, departments and times.

## What leaves the computer

### Anthropic or OpenRouter (only when the observer is used)

Nothing is sent when no key is configured. When a key is configured, `Observer.ask`
refuses to send anything until the operator records consent (`:consent` shows the
disclosure, `:consent yes` agrees, `:consent off` withdraws; the answer is stored
DPAPI-protected).

With consent, each request contains:

- the operator's question text
- the system prompt (behaviour rules, no personal data)
- prior turns in the session
- tool results the model asks for

Tool results can contain: employee names or profile labels the operator set, profile
codes, camera/source names, first/last seen times, punch times, shift settings,
watchlist flags, match scores, quality numbers, counts, and alerts. They never contain
images, face descriptors, landmark meshes or thumbnails. `take_snapshot` only asks the
app to save a file locally and reports the folder path.

Minimisation in this branch: `operator_notes` is removed from every tool result before
it is serialised for the provider (`Observer._minimise`). Photos and biometric data are
never serialised at all.

What is never sent: raw frames, face images, crops, thumbnails, embeddings, landmark
meshes, the attendance database file, the AI key, and `operator_notes`.

Bounds: the system prompt is about 3.7k characters and the tool schema about 10.8k
(`tools/observer_bench.py`). History is cut to the last 8 questions (`KLIM_OBSERVER_TURNS`)
and about 60k characters (`KLIM_OBSERVER_HISTORY_CHARS`). Identical read tool calls
within 8 seconds are served locally, so they cause no extra provider data. A request
times out after 60 seconds (`KLIM_OBSERVER_TIMEOUT`). One retry is allowed for a
connection failure or a 5xx answer (`KLIM_OBSERVER_RETRIES`), which can send the same
request twice; a 4xx answer is not retried.

No key, no consent, or an unavailable provider means the observer is offline. It then
sends nothing and reports that it is offline; recognition and attendance are not
affected. See `KLIM_OBSERVER_INTELLIGENCE.md` for the full audit.

Provider handling beyond the request is governed by that provider's policy; Klim
cannot verify it.

### Cloudflare D1 (only when backup is configured)

One-way mirror of the attendance book: device id, snapshot document (roster names,
codes, departments, shift policy, corrections) and punch events (`person`, `name`,
`code`, `kind`, `at`, `feed`, `source`, `score`, `auto`). Biometrics are never
included. Requests go to `api.cloudflare.com` with a token from the environment. The
backup is off unless a token and account id are set.

### LAN server

Serves over HTTPS only. Responses are roster fields, day states, punch times, the
monthly timesheet and the certificate. No face data is served. The PIN is exchanged
once at `POST /api/session` for a token tied to the phone's address; the PIN never
appears in a URL or header. Request bodies are limited to 4096 bytes and a negative,
malformed or oversized `Content-Length` is refused before any body is read.

## Limits

- SQLite itself is not encrypted, and the WAL file is on the same disk.
- DPAPI ties the blobs to the Windows account, not to the machine alone.
- The LAN certificate is self-signed and not code-signed.
- The observer's consent is per Windows account, and it can be granted at any time
  with `:consent yes`.
- No claim is made here about presentation-attack resistance beyond what
  `klim/analysis/liveness.py` documents: it catches still photographs and paused
  frames, not replay video, masks or 3D models.
