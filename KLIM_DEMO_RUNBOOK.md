# Klim — demonstration runbook

Demo mode is a separate environment. It never opens the production book, keys or
certificate, and it can be removed by deleting one folder.

## Before the demo

1. Confirm the build or source is current and the suite passed
   (`KLIM_RELEASE_CHECKLIST.md`).
2. Close any normal Klim window.
3. Start demo mode:
   ```
   "%LOCALAPPDATA%\Programs\Klim\Klim.exe" --demo
   ```
   From source: `.venv\Scripts\python.exe -m klim --demo`
4. Confirm all of these are visible:
   - window title contains `DEMO`
   - `DEMO` badge next to the KLIM mark, and a `DEMO` tag on the panel
   - system panel: `VERSION ....... 0.2.0 · DEMO`
   - console line `DEMO MODE - sample roster, separate book, approved footage only`
   - roster shows `Demo Alpha`, `Demo Bravo`, `Demo Charlie` with codes
     `DEMO-001`, `DEMO-002`, `DEMO-003`
5. The approved synthetic clip `demo/tracking_synth.mp4` opens as `Demo footage`.
   It shows tracking and the overlay, not a real employee.

Demo data lives in `%LOCALAPPDATA%\Klim-Demo`. The production folder
`%LOCALAPPDATA%\Klim` is not touched (its log keeps its previous timestamp).

## Demonstration workflow

1. **Camera / footage:** use the bundled demo clip, a webcam pointed at consenting
   staff, or `--file <approved clip>`. Do not point it at the public.
2. **Tracking:** start tracking on the feed. Point out subject boxes, trails and the
   face web. These are live detections, not a recording.
3. **Recognition:** a face never seen before becomes a profile (`P-0001` …). Say
   clearly that this is a new profile, not a known employee. Do not claim a match
   unless the score and label are on screen.
4. **Attendance (manual):** in the console, type
   ```
   :punch DEMO-001 in demo check-in
   ```
   The punch is recorded as **manual**, with operator and reason. Show it in the day
   list. Then:
   ```
   :punch DEMO-001 out demo check-out
   ```
5. **Roster:** show the employee list and the day/month report. Explain that demo
   punches are manual and live only in the demo book.
6. **Observer (optional):** without an API key it shows `NO KEY` and stays offline.
   Do not promise AI answers in the demo unless a key and consent are configured.
7. **Phone page (optional):** the PIN is shown in the console; the phone must be on the
   same network. The demo book is served, never production.

## Statement to the audience

> This is a demonstration environment. The people and attendance records are sample
> data from a separate database. Faces learned during this session are stored only in
> the demo folder and can be deleted.

Do not present demo punches, sample names or the synthetic clip as real attendance.

## Reset and exit

1. Close Klim (window and tray).
2. Delete `%LOCALAPPDATA%\Klim-Demo` to remove every demo profile, punch and key.
3. Start Klim without `--demo` to return to the real book.

## Checklist

- [ ] Demo starts with the DEMO badge and version
- [ ] Sample roster has exactly three demo employees
- [ ] Approved footage opens; tracking starts and stops cleanly
- [ ] Manual `:punch` in and out appear in the day list with operator/reason
- [ ] No production name or punch is visible
- [ ] Phone page, if shown, serves the demo book
- [ ] App closes without error; demo folder removed afterwards
