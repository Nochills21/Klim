# Gates: Night Shift attendance console

OWNS: klim/ui/web/**, scripts/check_attendance_ui.mjs, GATES.md

Scope: Remake Klim's attendance console as "Night Shift" — glass over aubergine, the live feed as
the hero, self-hosted Sniglet and Nunito — without changing what attendance does, and in a palette
that does not reuse the portfolio's petrol, lemon, cyan and hot pink.

- [x] G1: Every display and body face loads from a local woff2; no stylesheet or markup asks a browser
      for a remote font.
  CHECK: node scripts/check_attendance_ui.mjs fonts
  EXPECT: fonts self-hosted
  EVIDENCE: `fonts self-hosted` — all three @font-face urls resolve inside klim/ui/web/fonts/.

- [x] G2: The console ships the Night Shift tokens and the glass treatment, and honours reduced motion
      and keyboard focus.
  CHECK: node scripts/check_attendance_ui.mjs styles
  EXPECT: night shift tokens present
  EVIDENCE: `night shift tokens present` — aubergine/amber/periwinkle tokens, blurred `.glass`,
      reduced-motion block, focus-visible rings, drifting aurora, no unscoped selectors, and no
      petrol/lemon/cyan/hot-pink values left anywhere in the stylesheet.

- [x] G3: The markup and the renderer agree: every element the script writes to exists in the page, the
      script parses, and no local `$` helper shadows jQuery.
  CHECK: node scripts/check_attendance_ui.mjs wiring
  EXPECT: markup wired
  EVIDENCE: `markup wired` — node --check on attendance.js and app.js, every byId target present,
      every data-att action handled, no shadowing `$`.

- [x] G4: Running Klim in attendance mode paints the new design: aubergine ground, a blurred glass panel,
      the hero count equal to the on-site rows, non-zero glass blur, no uncaught page errors, and every
      visible text pair at WCAG AA against the background it is actually composited over.
  CHECK: node scripts/check_attendance_ui.mjs live .verify/dom.json
  EXPECT: console renders as specified
  EVIDENCE: `console renders as specified` — DOM dump from the running app at 1280x880:
      body bg rgb(23,16,41), glass backdrop-filter blur(22px), hero count == on-site rows,
      3 role buttons, hero in Sniglet, 5 faces loaded, 0 page errors, 0px horizontal overflow.
      Contrast measured in the live page by compositing each element's background stack:
      17 pairs, all AA — primary pill and active camera role 10.76:1, brand mark 10.76:1,
      hero count 9.5:1, idle role 8.4:1, captions 7.8-8.2:1, tag in 7.08:1, tag auto 7:1,
      hero unit 6.2:1, tag out 5.76:1, tag live 5.46:1.

- [x] G5: Attendance behaviour is unchanged: the domain suite still passes.
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_attendance
  EXPECT: OK
  EVIDENCE: `Ran 25 tests … OK` (rerun after the UI rewrite and the attendance domain work).

- [x] G6: The console was looked at, not just measured: desktop and narrow screenshots reviewed for
      overflow, clipped text and unreadable contrast.
  EVIDENCE: reviewed at 1280, 940 and 600 px. Fixed what the review found: the side column used to go
      side-by-side under 900px and squeezed names to "An…", the stage collapsed to a sliver, and the
      grid rows overlapped; the hero digit at Sniglet 800 read as a blob, so the count is set in
      Sniglet 400, which stays legible at 78–108px. Verified the filled roster (4 on site, live badges),
      the Today table and the enrol dialog for overflow and contrast.
    FIXED AFTER REVIEW: the amber pills were rendering white labels, because `#att button { color: inherit }`
      (one id, one type) outranked `.att-btn.signal` and `.att-roles button.on`. The base rule is now
      `:where(#att) button`, so the pills keep their dark ink. The brand mark had the same problem —
      `.att-brand span` also matched it and painted it mauve — so the subtitle rule is scoped to
      `.att-brand div span`. Both are now measured by the G4 contrast assertion.
  LIMIT: the window grab on this machine returns a stale web-view layer while the app sits behind
      another window, so screenshots of the live app were reviewed through the same CSS/JS in Chromium
      with a stub state. Palette reviewed the same way at 1280 and 880.

- [x] G7: A company shift policy turns punches into attendance: settings persist and validate, late and
      early leave are measured against the shift, overtime is worked minus shift, a workday with no punch
      is absent while a non-workday with no punch is off, and leave, holidays and manual corrections win
      over what the cameras saw.
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_attendance
  EXPECT: OK
  EVIDENCE: `Ran 25 tests … OK` — settings defaults/persistence/validation, late/early/worked with and
      without grace, overtime, absent vs weekend off, leave, holiday, corrections + validation and audit,
      plus a profile that joins mid-month not being absent before it existed.

- [x] G8: A month timesheet exists: only elapsed days are counted, per-employee rows carry scheduled,
      present, late, absent, leave, off, hours and overtime, one person can be opened day by day, and the
      month exports to CSV with a row per day and a totals row per employee.
  CHECK: unit tests over Attendance.report / export_csv
  EXPECT: OK
  EVIDENCE: `Ran 25 tests … OK` (report counts, detail day list, CSV contents). Live run against a seeded
      register: 2 employees, 34 scheduled, 10 present, 1 late, 23 absent, 1 leave, 75h 11m worked.

- [x] G9: The console can drive all of it: header Timesheet and Shift, month back/forward, employee detail,
      the day-correction dialog and the shift dialog all round-trip through the bridge and come back rendered.
  CHECK: scripted run of the real app (`--script`) with DOM dumps through `jsq`
  EVIDENCE: report opened on November 2026 with 2 rows and the seven-stat strip; detail listed 25 days with
      the company holiday marked on Nov 11; the day dialog prefilled 09:05-17:35 and saved a note (toast
      "Day saved", row shows `fixed` + note); the shift dialog prefilled 09:00/17:30/10m and saved grace 15
      (sqlite attendance_settings grace=15, stage note "Shift 09:00–17:30 · 5 days").
    FIXED DURING VERIFICATION: a duplicated `#att-toast` id left the report section unclosed, so the toast,
      scrim and dialog nested inside #att and the dialog was gone after the first re-render; the day save
      also fired a separate `att_holiday` action whose toast overwrote "Day saved". Holiday state now rides
      the `att_day` action and is sent only when the checkbox changed.

- [x] G10: The timesheet was looked at, not just asserted.
  EVIDENCE: reviewed a 1280x880 capture of the running app: header with Timesheet active, month stepper,
      seven stat cards, employee table with sched/in/late/absent/leave/hours/OT, and the day panel.
    FIXED AFTER REVIEW: days before an employee profile existed were counted as absences (a person added on
      the 25th showed 17 absences), so a month now starts counting for that person at `persons.created`
      when it falls inside the reported month.
  LIMIT: the window grab on this machine often returns a stale compositor layer (the capture showed the
      console while the DOM was on the timesheet), so the layout was read from the frame that did land;
      the live DOM dumps are the primary evidence for behaviour.
  LIMIT: the Export CSV button was not clicked in the live app because it writes to ~/Documents/Klim;
      the writer itself is covered by the CSV test.

- [x] G11: The wide two-column layout was reviewed at 1280 in both timesheet states (day panel closed and open).
  CHECK: the real page (index.html + attendance.css/attendance.js) rendered in Chromium at 1280x880 with a
      state payload dumped from the app, plus element geometry read from the running app.
  EVIDENCE: console grid 826px + 392px at 1280; Today card 312px tall with `scrollHeight == clientHeight`
      (all four rows, no internal scroll) after the height fix; timesheet table 1235px wide with the day
      panel closed and 861px + 360px with it open; 25 day rows all 37-38px tall, none wrapping, no element
      overflowing horizontally.
    FIXED AFTER LOOKING: the report body kept a 360px column for the hidden day panel, leaving the table
      stranded at 861px with a blank band on the right; the Today card clipped its last row at 880 tall;
      the roster tagged someone on leave as "out"; Today's numeric headers were left-aligned above
      right-aligned numbers; a "late 31m" day row wrapped its time span onto a second line.
  LIMIT: the browser panel captures a 1280x880 page as a 1280x720 crop, so the bottom of the console was
      judged from the running app's metrics rather than from pixels.

- [x] G13: The app signs itself with Klim's K, not a leftover letter.
  CHECK: grep for a lone `>G<` in the web UI; boot the app, read `.att-mark` and `#left .brand`, count elements
      whose text is exactly "G".
  EVIDENCE: badge `K`, pane `KLIM v 0.1`, 0 stray `G` in the DOM. The window and tray icon (one file,
      `assets/img/icon.png`) is redrawn as the Night Shift K tile — amber rounded square, near-black K — and
      replaced the borrowed triangle logo; that asset no longer exists in the tree.
    NOTE: the borrowed name has since been removed everywhere, including the display style, window title and
      observer persona; the style is `hud` and the window is titled `KLIM` (G18).

- [x] G12: The day book tells the truth about today, an export cannot carry a spreadsheet formula, and reading a
      large roster stays cheap.
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_attendance
  EXPECT: OK
  EVIDENCE: `Ran 27 tests … OK`. New: a scheduled day with no punch is `pending` (shown as "not in") until the
      shift ends and only then `absent`, so month-to-date absences no longer count a day that is still running;
      CSV name/code/department/note fields starting with `=` `+` `-` `@` are prefixed with an apostrophe.
    MEASURED at 400 employees: `employees()` 7.39 ms -> 2.41 ms (3.1x) with one join instead of a query per person;
      `state()` with the timesheet open 46.7 ms -> 22.8 ms warm (39.4 ms once per minute) after caching the report
      on (month, person, version, last event id, minute). The attendance signature now moves on whole minutes of
      worked time, so hour-only changes push once a minute instead of once a second.
    FIXED: day windows added a fixed 86 400 s, which is wrong on 23- and 25-hour DST days; they now end at the next
      local midnight. Live renders `not in` for a pending employee in Today and the roster.
  CACHE: four tests pin the invalidation — a punch (event mark), a day correction and a shift change (version), and
      the minute rollover. Each was checked by removing that part of the cache key in turn: the matching test fails
      every time, and the suite is green again with the key restored (31 tests).

- [x] G14: The attendance book can be backed up to Cloudflare D1, and a backup can never take the console down.
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_cloud
  EXPECT: OK
  EVIDENCE: `Ran 10 tests ... OK` (41 with the attendance suite). A snapshot carries the roster, shift policy,
      camera roles, holidays, day corrections and the last 200 audit rows, and carries no exemplar descriptor,
      photo or mesh: a marker planted in `emb`, `thumb` and `mesh` appears nowhere in the payload. The client
      speaks the account's D1 API with a bearer token: the first backup looks `klim` up by name and creates it
      when missing (once — a restarted client finds the same database), then creates `snapshots`, `events` and
      the index once per process. Punches land once: first sync 1 row, a second with nothing new 0 (still 1
      row), a third after an exit 1 (2 rows, `in` then `out`), and the snapshot row is replaced, not appended.
      A link that drops before the batch lands leaves the punch pending and the next sync re-sends that same
      row. A 403 is reported as "... Check that KLIM_CLOUDFLARE_TOKEN ... has D1 Edit permission", a dead port
      as "Could not reach Cloudflare: ...", both while the register keeps booking. Two `CloudBackup`s on one
      install share the 12-hex device id kept in `meta`.
    WIRED: the console header carries a `Backup` button with a state dot (grey off, amber ready, red after a
      failure); Klim backs up every `KLIM_CLOUD_EVERY` minutes (15) and once 9 s after boot, on a worker thread.
      The live DOM check from the first cut of this gate still holds (`mode-attendance`, class `att-cloud off`,
      `state.cloud {configured:false,...}`, 0 page errors); the strings it copied changed afterwards, and the
      `fonts`, `styles` and `wiring` gates re-run green on them.
    LIMIT: no Cloudflare API token exists on this machine (an account is connected and holds no D1 database), so
      the upload ran against a local stand-in for the three API calls that executes the generated SQL in real
      SQLite, not against api.cloudflare.com. Restoring a snapshot into a fresh install is not implemented.

- [x] G15: The book can be tracked from a phone on the office Wi-Fi, read-only, without face data.
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_lan
  EXPECT: OK
  EVIDENCE: `Ran 12 tests ... OK` (53 with cloud and attendance). The API returns the console's own numbers:
      `on_site`, `enrolled`, today's in/out/late/absent, each person's status, in/out and hours, today's log, and
      the month's timesheet in hours with totals. A wrong PIN is 401, five wrong from one address pause it, writes
      are 405, `/../` and `%2e%2e` are 404, and no payload contains a thumb, descriptor, mesh or the planted
      canary. The PIN is made once, kept in `meta`, and reused across restarts.
    WIRED: real app on a seeded scratch book (3 employees, 2 punches): `/api/health` 200 about 13 s after launch,
      `/api/overview` 200 with `on_site 2`, `enrolled 3`, `absent 1` and both punches, `/api/month` 200, `/` 200.
      In a 390x844 viewport the page rendered 2 on site, the shift line, 2 IN / 1 ABSENT, both people with hours,
      Today's log, and November's timesheet with totals; the month arrows moved to October; 0 console errors. Two
      JS bugs found this way and fixed: the first fetch was skipped while the tab reported hidden, and the month
      loader returned no promise (so a tab switch threw and left the loader busy).
    LIMIT: checked on this PC over loopback, not from a separate phone; the Windows firewall prompt a LAN bind
      raises was not exercised. A fully standalone install needs HTTPS (the service worker registers only then).

- [x] G16: Klim ships as a Windows program that runs without Python, with an installer and shortcuts.
  CHECK: .venv/Scripts/python.exe -m PyInstaller --noconfirm Klim.spec   (scripts\build_windows.bat wraps it)
  EXPECT: dist\Klim\Klim.exe
  EVIDENCE: one-folder build on PyInstaller 6.22.3, 1.8 GB with the 846 MB model set and the web UI inside
      `_internal`. The packaged EXE on the seeded scratch book: `/api/health` 200 about 20 s after launch (boot
      finished, models found inside the bundle), `/api/overview` 200 with `on_site 2`, `enrolled 3`, `absent 1` and
      hours, `/` 200, `/app.css` 200 `text/css; charset=utf-8`, `/icons/icon-192.png` 200 — so QtWebEngine,
      mediapipe, onnxruntime, SQLite and the mobile assets all resolved from the bundle.
    FIXED: the first spec excluded matplotlib; mediapipe imports it from `drawing_utils`, so the EXE died on
      `import mediapipe` and the phone server never started. The excludes are now only tkinter, IPython, pytest
      and torch, and the rebuild boots.
    LIMIT: measured before the real install; G17 covers running the installer, the shortcuts and the packaged
      window's own rendering.

- [x] G17: A real first install on this PC, launched from the Start-menu shortcut with the camera.
  CHECK: tools\install_windows.ps1 -Camera 0; Start-Process "<Start Menu>\Klim.lnk"; inspect %LOCALAPPDATA%\Klim
  EXPECT: shortcuts in place, feed 1 live from the camera, phone page on the LAN address
  EVIDENCE: installed to `%LOCALAPPDATA%\Programs\Klim`; shortcuts at
      `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Klim.lnk` and (OneDrive-redirected)
      `%USERPROFILE%\OneDrive\Desktop\Klim.lnk`, both targeting `Klim.exe` with `--camera 0`. Launched from the
      .lnk: process up, phone page on `http://192.168.1.141:8710` 12–16 s later, feed 1 `FEED-01` live at
      1280x720 (30 fps capture, 9 fps analysis), one real face tracked (FACE 0.99). The window grab shows the
      console: shift 09:00–17:30 · 5 days, 0 in of 0 employees, Phone and Backup buttons, Today empty.
    FIXED: Windows had no inbound rule and the active profile blocks inbound, so no phone could ever connect. Added
      one rule scoped to Klim.exe, TCP 8710, all profiles. The installed shortcut launched with no camera; the
      installer now takes `-Camera N` and writes it into both shortcuts. On a fresh book the first camera stayed
      `Sighting`, so the door booked nobody; `_first_camera_is_entry` now makes the first started camera the entry
      camera when no roles exist — verified after the rebuild and reinstall: `attendance_roles` = `[(1, 'in')]`.
    NOT DONE: nobody was booked in or out. The book is empty (0 employees, 0 sightings) and enrolling needs a
      learned face plus a name and employee code; no employee was invented for the test. Booking out on a
      single-camera station needs a second camera with the `Exit` role, a day correction, or the 4 h AUTO close.
    LIMIT: the phone page was opened at the LAN address from this PC's browser, not from a second device; the
      rule and the 0.0.0.0 binding are in place but not tested across the wire.

G18  ENGINE, SECURITY AND BRANDING — 2026-11-28
  CHECK: the engine books a person only from a confirmed identity, the phone PIN is unreadable at rest, and
      nothing in the product carries the borrowed name.
  EVIDENCE: a case-insensitive search of the tree for the old brand names returns nothing; the only
      matches left are third-party Unicode script tables inside `.venv`. Window title `KLIM`, overlay
      style `hud`, log channel `OBSERVER`,
      observer persona rewritten, assets `klim-*`, dead `poi.css` and its link removed, legacy folder
      migration dropped, README and this file updated.
  EVIDENCE: the hub hands attendance only tracks whose `memory_state` is `known` and whose score clears the
      active recogniser's `match` threshold, and `Attendance.observe` takes that threshold as `min_score`; a
      decaying identity can no longer punch the book (test: a weak identity is not booked).
  EVIDENCE: the LAN PIN is DPAPI-sealed in `meta` behind the `klim-pin-v1:` tag, legacy plaintext upgrades on
      the next start, comparison uses `hmac.compare_digest`, and pages send `X-Frame-Options: DENY`,
      `Cross-Origin-Resource-Policy: same-origin`, `Permissions-Policy` and `frame-ancestors 'none'`.
  EVIDENCE: 119 tests OK (`python -m unittest discover -s tests -t .`).

G19  INSTALLER FIREWALL RULE — 2026-11-28
  CHECK: a fresh install can serve the phone without anyone adding a Windows rule by hand, and uninstalling takes
      the rule away again.
  EXPECT: `Klim phone tracking` — inbound, allow, TCP 8710, program `%LOCALAPPDATA%\Programs\Klim\Klim.exe`, all
      profiles — present after install, gone after uninstall.
  EVIDENCE: `installer/klim-firewall.nsh` holds both steps and `klim.nsi` calls them at the end of the install
      section (after the files land) and first in the uninstall section (before the program goes). Each writes a
      small PowerShell script to `$PLUGINSDIR` and runs it once through `Start-Process -Verb RunAs -Wait`: the one
      administrator step in an otherwise per-user install, and the reason the README now warns about the UAC
      prompt. The install then reads the rule back with `netsh advfirewall firewall show rule` and warns on a
      declined prompt instead of leaving a port no phone can reach.
  EVIDENCE: the rule the macros reproduce is the one G17 added by hand, measured on this PC: DisplayName
      `Klim phone tracking`, Inbound, Allow, profile Any, enabled, program
      `C:\Users\zaidt\AppData\Local\Programs\Klim\Klim.exe`, protocol TCP, local port 8710.
  EVIDENCE: `installer/fw-probe.nsi` compiles against the real macros and dumps the scripts they generate. The add
      script removes any existing `Klim phone tracking` rule before adding the scoped one, so a reinstall cannot
      stack duplicates; both scripts parse clean under the PowerShell AST parser, and `New-NetFirewallRule` with
      the same parameters passes `-WhatIf` on this machine.
  EVIDENCE: `installer/fw-probe2.nsi` runs the same elevation command line with `-Verb RunAs` dropped, so nothing
      is elevated: a child script in `...\Temp\klim fw probe\child.ps1` (a path with a space) ran and wrote its
      marker. That quoting is the part that needed checking — `Start-Process -ArgumentList` does not quote for
      you, and the array form silently failed on a spaced path, so the script path is quoted inside the call.
  LIMIT: the UAC prompt was never clicked here, so no rule was written by the installer on this PC and the
      uninstall path was not run — both need one interactive administrator click. The elevated step is the same
      command line the quoting probe ran.

G20  FIRST CAMERA IS THE DOOR — 2026-11-28
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_attendance
  EXPECT: on a book with no camera roles the lowest-numbered camera becomes the entry camera, and any role already
      set — entry, exit or an explicit sighting — is left alone.
  EVIDENCE: the policy moved out of the GUI into `Attendance.first_run_entry(feed_ids)`; `MainWindow`
      `_first_camera_is_entry` now just passes its camera feed ids and logs whichever feed came back, so the rule is
      testable without a window. Five tests: a fresh book sets feed 1 to `in` and leaves the others on `sight`; an
      existing `out` role on another feed is untouched and no new row appears; an explicit `sight` row counts as
      "set" and is not upgraded; calling it twice sets one role only; no cameras or `None` sets nothing.
  EVIDENCE: mutation-checked, because a test that cannot fail is not evidence — deleting the roles guard fails
      three of the new tests, and dropping the sort (so input order picks the camera) fails one. Both mutations
      reverted; 37 tests OK in `tests.test_attendance`.
  LIMIT: the window itself was not opened, so the rewire is covered by `py_compile` and by the unit tests on the
      policy, not by watching a feed turn into the entry camera on screen.
  NOTE: the full suite ran 124 tests with 2 failures in `tests.test_lan`, both date-dependent and unrelated to this
      change: the fixture books a punch at "now" against a Mon–Fri shift and today is Saturday, so the day reports
      `extra` and the month reports 0 `present`. The fixture never calls `first_run_entry`.

G21  HUD ART AFTER THE RENAME — 2026-11-28
  CHECK: the installed app still loads its HUD art under the new names and draws the reticle from it.
  EXPECT: no null pixmap, and a visible reticle drawn on a tracked face.
  EVIDENCE: launched from the Start-menu shortcut (`--camera 0`): process up, window title `KLIM`, `/api/health`
      200. The installed bundle `_internal/klim/ui/web/assets/img` carries `klim-indicator.png`,
      `klim-indicator2.png`, `klim-indicator3.png` and `klim-signal.png`, each byte-identical to the source tree;
      all four load under Qt as non-null pixmaps (1000x1000, 254x254, 252x252, 55x49), and `overlay.py` asks for
      no other names. A fresh window starts on `Layers()` with `style="hud"`, so the `klim-*` branch is the one a
      shortcut launch uses.
  EVIDENCE: rendering the real `overlay.draw_face` offscreen against the bundle's pixels changes 7,633 sampled
      pixels with `indicators` on versus off, and 242 for `klim-signal` on a focused face. The same render with the
      art removed changes 0, which is the check that matters: `_indicator` returns silently on a null pixmap, so a
      stale name would have shipped an invisible reticle and nothing else would have complained.
  LIMIT: no live face was drawn on. Camera index 0 fails to open for any process on this machine (Klim's own
      discovery reports `available=False`; OpenCV fails by index, by DirectShow name and by Media Foundation path,
      with Klim stopped), so the reticle is verified by driving the shipped draw path at the shipped asset sizes,
      not by watching a feed.

G22  KNOWN-STATE AND MATCH-THRESHOLD GATE — 2026-11-28
  CHECK: a real face enrolled in the installed app, booked in through an entry camera, with the gate's two
      conditions then exercised one at a time.
  EXPECT: a `known` track at or above the recogniser's threshold punches; a `known` track below it does not; an
      unconfirmed profile at a high score does not either.
  EVIDENCE: the installed build (`%LOCALAPPDATA%\Programs\Klim\Klim.exe`) ran `--file .verify/lena_feed.mp4`
      against a scratch book (`LOCALAPPDATA` overridden to `.verify/gate-book`; the real book was never opened).
      Feed 1 went `live`, tracking on, and its face was learned (state `new`, score 0.997, 6 views) and enrolled as
      `Gate Test` / `GATE-001`. A FILE feed never receives the first-run entry role — that rule is camera-only —
      so the feed's role was set to `in` explicitly, otherwise `observe()` ignores it. Step 4: `new` at 0.992, not
      booked. Step 5: `known` at 0.990 against threshold 0.400, booked — `attendance_events` row `in` on feed 1,
      source `entry camera`, score 0.9916, employee `on_site` false to true. Threshold read from the app itself:
      `hub.memory.th.match` = 0.4.
  EVIDENCE: blocked on real imagery — a different real face (`tests/data/solvay.jpg`, a group photo) gave 29
      tracked faces, every one of them `matching` with no person id, and a 31 px-blurred copy of the enrolled face
      gave one track in the same state. No event was written in either run.
  EVIDENCE: the conditions were separated because the recogniser never produced a `known` track below 0.865 here —
      a video sweeping the enrolled face from sharp to 41 px blur still scored 0.865-0.97 `known` throughout. So the
      live `Hub.tick` was handed a synthetic tracked identity over a face-free video (scratch book, punches cleared
      first, same object shape and code path): `known` at 0.20 < 0.4 wrote nothing; `known` at 0.90 >= 0.4 wrote
      the `in` row; `new` at 0.90 wrote nothing.
  LIMIT: no live camera punch. Camera 0 cannot be opened by any process on this machine (Klim's own
      `discover_cameras(probe=True)` reports `available=False`; OpenCV fails by index, by DirectShow name and by
      Media Foundation path), so the pipeline ran on recorded frames of real photographs. The detector, embedder,
      linker, gate and booking code are the shipped ones; the score-condition runs are a stimulus, not a
      recognition result.
  NOTE: one punch per visit — two continuous minutes of `known` presence wrote no second event.

G23  PHONE CONSOLE OVER TLS — 2026-11-28
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_lancert tests.test_lan
  EXPECT: OK, and a client that trusts only the generated certificate completes a handshake.
  EVIDENCE: `Ran 30 tests ... OK` (7 certificate, 23 console). Every console request in the suite now travels
      TLS: `url` is `https://...`, `status()["tls"]` is true, and a plain `GET /api/health` written to the TLS
      port is answered with nothing (`raw.recv` returns b"" - no plaintext response). Live run with a seeded
      scratch book and `curl --cacert`: `/api/health` 200, `/` 200 text/html, `/klim-lan.pem` 200
      application/x-pem-file and byte-identical to the certificate the server loaded, `POST /api/session` with
      the right PIN 200, and `http://.../api/health` on the same port `curl: (56) Connection was reset`.
      The certificate is 2048-bit RSA, CA:TRUE with keyCertSign, serverAuth, ten years, SAN
      `localhost, <machine>, <machine>.local, 127.0.0.1, ::1, <LAN address>`, and it verifies as its own
      authority (`openssl verify -CAfile c.pem c.pem` -> OK). A client with `cafile` set to it only completes a
      TLS 1.3 handshake, which is the one check that proves the signature, the SAN and the dates are all right.
  LIMIT: no phone was connected, so the Chrome and Safari warning screens and the Android/iOS certificate
      installation are described from those platforms' standard flow, not observed here. The certificate was
      generated on this PC (LAN address 192.168.1.141, expires 2036-11-25); an address change makes a new one and
      the phone warns again. The private key is sealed with DPAPI at rest - see G25.

G24  PHONE ONBOARDING QR — 2026-11-28
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_lanqr tests.test_lan_dialog
  EXPECT: OK - every code decodes back to the address it was made from, through a decoder that is not the encoder,
      including the code as the dialog actually draws it.
  EVIDENCE: `Ran 8 tests ... OK`. `klim/lanqr.py` renders the address with segno (error level M, 8 px per module,
      quiet border) and the tests read the PNG back with OpenCV's `QRCodeDetector`, so a mistake in the encoder
      cannot pass itself. Round trips checked for `https://192.168.1.141:8710/`, `https://192.168.1.24:8710/`,
      `https://zaid.local:8710/` and a 55-character host. The decoded text keeps the `https://` scheme and the
      `:8710/` port, which is the failure being replaced: Safari reads a hand-typed `192.168.1.24:8710` as
      `http://`, and the TLS port answers that with a reset, which Safari reports as "could not connect to the
      server" (measured earlier with curl against the real server: `http://192.168.1.141:8710/` -> `curl: (56)
      Recv failure: Connection was reset`).
  EVIDENCE: `tests/test_lan_dialog.py` builds the real dialog (`klim/ui/lan_qr.build`) on the offscreen Qt
      platform, grabs it as a PNG and decodes that grab - so the check covers the pixmap as Qt drew it, not just
      the bytes from the encoder. It reads `https://192.168.1.141:8710/` back, and the labels carry the URL, the
      PIN and the "Proceed" step.
  LIMIT: decoded offscreen, not photographed from a phone and not shown on a real screen, so contrast on the
      physical display and camera focus distance are unverified. The code carries the address only - the PIN is
      still typed, and still never goes in a URL.

G25  LAN KEY SEALED AT REST — 2026-11-28
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_lancert
  EXPECT: OK - the key on disk is a DPAPI blob, and a restart still serves the same certificate.
  EVIDENCE: `Ran 11 tests ... OK`. `klim/lancert.py` writes `lan-key.sealed` as `klim-lankey-v1:` + DPAPI
      (`klim.memory.secure.protect`, the call the PIN already uses) and never a plain PEM; `lancert.context()`
      unseals it into a throwaway 0600 file, loads the `SSLContext` and deletes the file before returning, so
      `test_serving_leaves_no_plain_key_behind` finds only the certificate, the sealed key and the metadata in the
      folder. The tests assert the blob starts with the tag and contains no `PRIVATE KEY` text. Restart is covered
      twice: `ensure()` on the same folder returns the same certificate and the same sealed bytes, and a full
      handshake through `lancert.context()` succeeds afterwards.
      Real folder, upgraded in place: before `['lan-cert.json', 'lan-cert.pem', 'lan-key.pem']`, after
      `['lan-cert.json', 'lan-cert.pem', 'lan-key.sealed']`, `lan-cert.pem` byte-identical (sha256 45e5fe62…), the
      sealed file tagged, and two consecutive `LanServer.start()` runs served `https://127.0.0.1:<port>/api/health`
      200 with that same certificate.
  LIMIT: OpenSSL only loads keys from a path, so the key is in the clear on disk for the milliseconds between
      writing the temp file and deleting it (owner-only ACL, same folder); it is never at rest. DPAPI is per Windows
      account, so the folder moved to another account loses the key and a new certificate is issued - the phone
      warns once more. Checked on this machine only, with the account that created it.
  NOTE: the old build's `_seal_legacy_key` path is exercised by `test_a_plain_key_from_an_older_build_is_sealed_in_place`.

G26  THRESHOLD OVERRIDE AND SNAPSHOT RESTORE — 2026-11-28
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_threshold tests.test_restore tests.test_cloud
  EXPECT: OK.
  EVIDENCE: `Ran 21 tests ... OK` (5 threshold, 6 restore, 10 cloud). `MemoryStore.set_match_threshold`
      persists to `meta['match_threshold']` and replaces `th` in place, so the linker (which reads `th` per call)
      and the gate floor see it without a restart; a reopened store picks it up, an unusable value is refused
      without moving anything, and a corrupt stored value is ignored. The console's `:threshold` shows or sets
      it, and the calibration report now names that command instead of profiles.py.
      `CloudBackup.restore()` merges the newest snapshot and its events into the local book: people by employee
      code (existing people keep their local id), shift only when the book has none, roles/holidays fill-only,
      corrections only when the copy's `updated` is not older, events de-duplicated by person/kind/feed/within a
      second. Verified against `FakeD1` over real HTTP: a fresh book gets the person, the punch (on site = 1),
      the 08:30 shift, the holiday, the leave correction and the role; restoring twice adds nothing
      (`people 0, events 0, reused 1`); a local person with the same code is reused, not duplicated. The console
      exposes it as `:restore` on a worker thread through the same cloud-done path as the backup.
  LIMIT: restored people carry no exemplars - the backup never had them - so they must be re-learned here; the
      result says so. `:threshold` and `:restore` are exercised at the store/backup layer, not by driving the
      window's command parser or clicking the phone QR dialog on a real screen. Restore was verified against a
      local stand-in for Cloudflare, not api.cloudflare.com (no token on this machine).

G27  SNAPSHOT RESTORE GUARDED — 2026-11-28
  CHECK: .venv/Scripts/python.exe -m unittest tests.test_restore tests.test_cloud tests.test_threshold
  EXPECT: OK.
  EVIDENCE: `Ran 28 tests ... OK` (13 restore, 10 cloud, 5 threshold); full suite `Ran 203 tests ... OK`.
      `klim.cloud.read_snapshot` refuses a document that is not a snapshot, has no device id, carries a newer
      schema, or whose people/corrections/roles/holidays/settings are the wrong type. Rows that are merely
      unusable inside an otherwise good document are dropped and counted rather than stopping the recovery: a
      person with no employee code, a role outside in/out/sight, a holiday that is not YYYY-MM-DD, a correction
      without a day or person, a shift whose clock or working days do not parse. `read_events` keeps only rows
      with an in/out kind, a readable timestamp and a person, sorted oldest first. Every dropped row is reported
      (`people_skipped`, `events_skipped`, `corrections_skipped`, `holidays_skipped`, `roles_skipped`).
      `_apply_restore` opens `BEGIN IMMEDIATE` on the autocommit connection (a savepoint when one is already
      open) and commits once at the end: with a trigger aborting the punch insert mid-merge, persons, punches,
      days, holidays, settings and roles are all left at zero, the connection is out of a transaction, and the
      result says "Nothing in this book was changed." A damaged document (`people: "not a list"`), a missing
      device id and a newer schema are each refused with nothing written.
      `restore(confirm=False)` counts the local book before touching Cloudflare and, when it holds people,
      punches, corrections or holidays, returns `needs_confirmation` with those counts and the prompt to type
      `:restore confirm`; `:restore confirm` (also `yes`/`merge`) merges, and any other argument is refused with
      the two forms named. Merging into a non-empty book adds nobody twice and skips the punch it already has.
  LIMIT: the confirmation and the new `:restore confirm` parsing are exercised at the backup layer and by
      reading the window code; they were not driven by typing into a live console on a real screen. Restore is
      still tested against `FakeD1` over real HTTP, not api.cloudflare.com (no token on this machine). The
      installed build predates this change until it is rebuilt and restarted.

ABANDON: none
