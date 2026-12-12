# Klim

An on-premises attendance system built on a local, GPU-accelerated vision engine, with a purpose-built console
and an AI observer you talk to in plain language. Faces are detected, tracked and remembered across sessions by
**KlimFaces**, Klim's recognition engine; an employee is booked in and out when the engine recognises them on an
entry or exit camera. Data stays on this machine. The local API key store and biometric templates are protected with
Windows DPAPI; the SQLite files themselves are **not** encrypted. The optional Cloudflare backup carries attendance
records only, never face data. See `KLIM_SECURITY_AND_PRIVACY.md` for the exact statement.

## Run

```
Klim.bat                                  attendance console, fullscreen
Klim.bat --camera 0                       open camera 0 at start
Klim.bat --file clip.mp4 --skip-boot      a video file, no boot sequence
Klim.bat --stream rtsp://host/stream      a network stream
Klim.bat --images C:\photos               photos for the image lab
Klim.bat --windowed                       borderless window instead of fullscreen
Klim.bat --demo                           demo mode: separate folder, sample roster, never the real book
```

Setup (Windows, Python 3.12, a DirectX 12 GPU):

```
setup.bat
```

It creates the environment, installs the packages, downloads every model from its official source (each checked
against a fixed SHA-256) and builds the KlimFaces model files. Tested on Windows 11 with Python 3.12; Windows 10 is
not verified. The build step uses a temporary environment that is
removed afterwards. About 1.2 GB of downloads; run it again at any time to repair a missing or damaged file.

## Install as a Windows program

Package Klim into a folder that runs without Python, then install it for this user:

```
scripts\build_windows.bat
powershell -ExecutionPolicy Bypass -File tools\install_windows.ps1
```

`build_windows.bat` installs PyInstaller into `.venv` and writes `dist\Klim\Klim.exe` with the models and the web
UI inside. The installer copies it to `%LOCALAPPDATA%\Programs\Klim` and adds Desktop and Start-menu shortcuts;
`-Uninstall` removes the program and the shortcuts, never `%LOCALAPPDATA%\Klim`, which holds face memory,
attendance and keys. Build it on the machine that will run it: the bundle carries the DirectML runtime.

## What it does

| Area | |
|---|---|
| Attendance | Employees are Klim profiles with an employee code; an entry camera books them in, an exit camera books them out, a sighting camera never moves the book. One shift per person per day, closed automatically after 4 h unseen. |
| Sources | Webcams and USB cameras (discovered with their real names), RTSP/HTTP streams with auto-reconnect, video files, photos and folders. Any number of feeds at once. |
| Detection | GPU face detection with a round-robin *deep scan* for distant faces; *small-face mode* scans every tile every frame. |
| Landmarks | 478-point face mesh with irises and expressions; head pose, gaze, eye openness, proportions, image quality. |
| Tracking | Motion prediction with appearance tie-breaks where people cross, coasting through occlusion, re-acquisition. |
| KlimFaces | Two-network fused face descriptor, strongest on small and low-quality faces. Each face sample is weighted by how recognisable it is; a track is matched as a whole. |
| Face memory | Persistent profiles (P-0001 …) with a photo for every learned head angle, visit history, cross-camera transit, possible sightings, look-alikes, duplicate review, watchlist alerts. Labels and notes come only from the operator. |
| Profile pages | Identity and stats, face design (the stored mesh as a wireframe, proportions, angle coverage), learned views with how well each fits, highest-confidence sightings, possible sightings to confirm or reject, time-of-day and 14-day activity, full timeline, often-seen-with, look-alikes, notes. |
| Display | Video at the camera's full frame rate with overlays following each subject; reticles, face web, gaze, pose, trails, dossiers, scan sweep; HUD and Machine styles. |
| Observer | An on-premises observer persona over OpenRouter or Anthropic that reads structured observations (never images) and can query memory, arm watches, start tracking, focus subjects and switch display layers. |

## Attendance

Klim opens on the attendance console: the live stage, the people on site, and the day's shifts.

- **Add employee** picks a face Klim already knows (P-0001 …) and gives it a name, an employee code and an optional
  department. Only employees appear in the book; everyone else stays an ordinary profile in face memory.
- **Camera roles**: `Entry` books a person in, `Exit` books them out, `Sighting` only watches. Only entry and exit move
  the book, a person cannot be booked in twice, and an exit camera cannot book out someone who never came in. On a
  fresh book the first camera started with `--camera` becomes the entry camera, so the door books from the outset.
- **Shifts**: anyone left in for 4 h without being seen is closed out automatically and marked `AUTO` in the log, so a
  missed exit never leaves the site open. A later sighting on an entry camera opens a new shift.
- **Day states**: a day reads `present`, `late`, `leave`, `day off` or `extra`. Someone with no punch yet is `not in`
  while today's shift is still running, and only becomes `absent` once the shift ends — a timesheet never calls a
  person absent before the day is over.
- **Console** (top right) switches to the full Klim workstation: live feeds, image lab and face memory, where
  profiles are reviewed, merged, labelled and watched.

The book lives beside face memory in the same encrypted database; attendance events hold no images.

## Cloud backup (optional, Cloudflare D1)

Klim needs no network. Give it a Cloudflare API token and account id and it also keeps an off-machine copy of
the book in Cloudflare D1, so a lost or damaged PC does not take the attendance history with it.

Create an API token with **D1: Edit** (Cloudflare dashboard, My Profile, API Tokens), then set it and the
account id:

```
setx KLIM_CLOUDFLARE_TOKEN "your-api-token"
setx KLIM_CLOUDFLARE_ACCOUNT "your-account-id"
Klim.bat
```

| Variable | |
|---|---|
| `KLIM_CLOUDFLARE_TOKEN` (or `CLOUDFLARE_API_TOKEN`) | API token with D1 Edit. Unset: no backup at all. |
| `KLIM_CLOUDFLARE_ACCOUNT` (or `CLOUDFLARE_ACCOUNT_ID`) | Account that owns the database. |
| `KLIM_D1_DATABASE` | Database name, `klim` by default, or its UUID. Created on the first backup if missing. |
| `KLIM_CLOUD_EVERY` | Minutes between automatic backups, 15 by default. |
| `KLIM_CLOUD_TIMEOUT_MS` | How long to wait on Cloudflare, 8000 ms by default. |

The **Backup** button in the console header syncs immediately; its dot is amber when a backup is configured,
grey when it is off, and red after a failure. Data goes to `snapshots` (one row per installation: roster, shift
policy, camera roles, holidays, day corrections, recent audit) and `events` (one row per punch, written once and
never re-sent). D1's free plan holds 5 GB (500 MB per database) and allows 100,000 row writes a day, far beyond a
site's punches. A slow or unreachable API never blocks the console: the error is logged as `CLOUD`, the dot turns
red, and booking carries on offline.

Face data never leaves this PC. Exemplar descriptors, profile photos and meshes are encrypted with Windows
DPAPI, which only this Windows account can open, so the copy carries who was booked in and when, not the
biometrics that recognised them. Bringing the copy back is deliberately two steps: `:restore` reports what this
book already holds and what merging would touch, and `:restore confirm` merges it in — people by employee code, the
shift, roles, holidays, day corrections and punches — without deleting or overwriting anything already here. The
snapshot and its event rows are validated first and the whole merge runs in one transaction, so a damaged or
half-written copy is refused and the book is left exactly as it was. Faces are the one thing that never comes
back: they were never uploaded, so restored people have to be re-learned on this PC.

## Phone tracking

Klim serves a read-only tracking page on the office Wi-Fi: who is on site, today's punches and the month's
timesheet. It starts with the console on port 8710, speaks HTTPS only, and needs the PIN the console shows.

1. Tap **Phone** in the attendance header. It shows a QR code with the address, for example
   `https://192.168.1.24:8710`, and the PIN. Scan it with the phone camera rather than typing it: a scanned code
   carries the `https://`, while a hand-typed `192.168.1.24:8710` is read by Safari as `http://`, and the console
   refuses plain HTTP, so the phone reports "could not connect to the server".
2. Accept the certificate warning on the first visit, because Klim signs its own
   certificate and no phone has been told to trust it yet: on Android Chrome tap **Advanced**, then
   **Proceed to 192.168.1.24 (unsafe)**; on iPhone Safari tap **Show Details**, then **visit this website**. Tapping
   through lasts for that browsing session only.
3. To stop the warning coming back, install the certificate once. On the phone open
   `https://192.168.1.24:8710/klim-lan.pem`, then on **Android** go to Settings → Security → More security
   settings → Encryption & credentials → Install a certificate → CA certificate and pick the downloaded file
   (Android shows a permanent "network may be monitored" notice for any certificate you install); on **iPhone**
   install the downloaded profile under Settings → General → VPN & Device Management, then turn on full trust
   under Settings → General → About → Certificate Trust Settings.
4. Enter the PIN once, then Chrome menu, **Add to Home screen**. It opens from the home screen and refreshes
   every 20 s while open. With the certificate installed this is a full app window; without it, the browser only
   offers a shortcut, because the offline shell needs a trusted certificate.

The installer adds the rule the phone page needs: inbound, TCP 8710, only for `Klim.exe`, on every network
profile. That one step needs administrator rights, so Windows shows a **UAC prompt** partway through the install
— approve it; the rest of the install stays per-user. If you decline it the console still runs but no phone can
connect: run the installer again and allow the prompt, or add the rule by hand:

```
netsh advfirewall firewall add rule name="Klim phone tracking" dir=in action=allow program="%LOCALAPPDATA%\Programs\Klim\Klim.exe" protocol=TCP localport=8710 profile=any
```

Uninstalling Klim removes that rule.

| Variable | |
|---|---|
| `KLIM_LAN_PORT` | Port, `8710` by default. |
| `KLIM_LAN_HOST` | Interface, `0.0.0.0` (all) by default; `127.0.0.1` binds this PC only. |
| `KLIM_LAN_PIN` | Force the PIN instead of the one generated at first start. |
| `KLIM_LAN_CERT_DIR` | Where the certificate lives; `%LOCALAPPDATA%\Klim\lan` by default. |
| `KLIM_LAN` | `0` turns phone tracking off. |

The page only reads: there is no way to book, edit or delete from a phone. It never receives face data — no
descriptors, photos or meshes, only names, codes, day states and punch times. Five wrong PINs pause that phone for
two minutes.

The console speaks nothing but HTTPS, so the PIN exchange, the token and the roster cannot be read off the Wi-Fi.
The certificate is made on this PC at first start — 2048-bit RSA, ten years, covering `localhost`, the machine
name, the office address and `127.0.0.1` — and kept in `%LOCALAPPDATA%\Klim\lan`. The certificate itself is a
plain file, because a phone has to be able to download it; the private key next to it is sealed with Windows DPAPI,
the same way the PIN and the face data are, so only this Windows account can open it. It is unsealed into memory
for the few milliseconds TLS needs at each start, never written back in the clear, and a plain `lan-key.pem` left
by an older build is sealed and removed the first time this version starts. The certificate is remade by itself
when the PC's address changes, which is why a fixed address in the router is worth having: a new address means a
new certificate, and the phone warns once more. Plain `http://` on the port is not answered at all.

## Commands

Type in the bar under the video (`/` focuses it).

`:threshold 0.55` sets the face-match threshold to the value the calibration run measured (see
`tools/calibrate_threshold.py`); bare `:threshold` prints the current value and the recogniser default. It is
saved in the book and the gate uses it at once. Plain language goes to the observer, for example
`how many people are on feed 1?` or `alert me when P-0042 is seen`.

Local commands: `:web` `:mesh` `:contours` `:eyes` `:gaze` `:pose` `:trails` `:labels` `:grid` `:telemetry` (append
`on`/`off`), `:hud`, `:machine`, `:track on|off`, `:reset`, `:snap`, `:key <api key>`, `:model <openrouter model>`,
`:recogniser full|lite` (lite is faster in dense crowds; applies at next start, memory converts automatically).

## Face memory

Stored in `%LOCALAPPDATA%\Klim\memory`, encrypted with Windows DPAPI (readable only by this Windows user).

- Sightings are visits: fragments of one person on one camera less than 60 s apart are one visit.
- Stored views that clearly show someone else are removed when memory opens; each profile page shows how well
  every view fits and lets you remove one.
- MERGE N CERTAIN folds duplicate profiles that match as wholes into the oldest one; other pairs are listed for review.
- Changing the recognition engine keeps every profile: descriptors are re-made in the background from stored photos,
  after a backup `memory.before-<model>.db`.

## Performance

i7-12700KF + RX 7600 XT, 480 stored profiles, 1280×720 crowd video:

| Scene | Analysis | Video |
|---|---|---|
| ~13 faces | 15–19 fps | camera rate |
| ~3 faces | every frame of a 30 fps source | camera rate |

## Development

```
.venv\Scripts\python -m unittest discover -s tests -t .
```

`tools/compare_recognisers.py` benchmarks recognition on LFW pairs; `tools/make_batch_arcface.py` and
`tools/export_adaface.py` rebuild the KlimFaces model files (`pip install -r requirements-tools.txt`).

Licences: `LICENSES/`.
