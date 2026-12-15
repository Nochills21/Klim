# KLIM UI overhaul — Phase 6

Branch: `audit/ui-overhaul-2026-12-15`.
Scope: visual identity and interface only. No schema, recognition, liveness,
attendance, camera or API logic was changed.

## 1. What was audited

| Interface | Technology | Before |
|---|---|---|
| Desktop console (LIVE / IMAGES / MEMORY), camera feeds, recognition layers, AI Observer, alerts, boot, command line | PySide6 + QtWebEngine; `klim/ui/web/app.css`, `app.js`, `index.html`, `overlay.py`, `viewport.py` | Black/white/red HUD with curved panes, 2px boxes, red neon shadows, fixed 10px type, weak hierarchy, blank profile cards |
| Attendance, timesheet, shift editor, Add-employee dialog | `attendance.css` + `attendance.js` | Manila-on-pine cards with 20px radii; well structured, but a different palette and shape language from the console |
| Face memory and profile detail | `app.css` + `app.js` | Empty black boxes for profiles without photos; sticky header overlapped the first identity row; three-column dossier overflowed at 1366 |
| LAN phone page (PIN sheet, roster, today log, month timesheet) | `mobile/app.css`, `app.js`, `index.html`, manifest | Manila palette, glass blur scrim, old pine theme colour, month totals wrapping |
| Camera overlays (tags, reticles, dossier, telemetry) | Qt painting in `overlay.py` / `viewport.py`, colours in `assets.py` | Pure white/black, pure red, grey page background |

Problems found in the first pass, in order of impact:
1. Two unrelated visual languages (hard monochrome HUD vs manila cards) in one product.
2. Decoration without information value: curved pane edges, `///` headings, red glow, heavy bordered boxes.
3. Hierarchy was weak: controls, labels and values looked alike; type was uniformly tiny.
4. Command field had no placeholder and no visible state; label sat in a black chip.
5. Memory cards without a photo rendered as empty black rectangles; header and footer claimed "ENCRYPTED" although only keys are DPAPI-protected.
6. Phone PIN scrim used blur; badge border and manifest kept old colours.
7. No shared token set; colours and sizes were hard-coded across files.

Defects found in the follow-up screen review are in section 5.

## 2. Design language: precision meets elegance

- **Deep evergreen ink** (`#0c1713`, `#14231d`, `#16281f`) for the instrument surround.
- **Warm ivory** (`#f2ebdd`, `#e8e0d1`, `#e6ddca`) for the working surface.
- **Muted sage** (`#6f947e`, ink `#38614d`) for healthy, present and primary state.
- **Amber** (`#c08329`, ink `#7a4e0e`) for attention, selection marks and voice/caret.
- **Rust** (`#9c3f28`) only for refused, absent or destructive state.
- **Type**: Bricolage Grotesque for wordmark, display numbers, headings and data tags; Segoe UI / system UI for interface text.
- Flat by default. Hairline borders and spacing separate regions. No gradients, glows, shadows, glass or decorative graphics.
- Uppercase, tracked labels are kept where the existing KLIM console uses them as an instrument readout (section titles, mode names, telemetry). Body text, attendance screens and phone copy use sentence case.

The palette is declared once in `klim/ui/web/tokens.css`. The console and
attendance stylesheets read those tokens; the phone page mirrors the same values
because it is served from its own folder. Qt overlays use the same values in
`klim/ui/assets.py` (`WHITE`, `BLACK`, `RED`, `YELLOW`, `SAGE`) and
`viewport.PAGE_BG`. The three text/accent values were darkened after the follow-up
contrast audit (section 5).

## 3. Design system

`tokens.css` defines:
- colour (`--k-ink*`, `--k-ivory*`, `--k-sage*`, `--k-amber*`, `--k-rust*`, `--k-line*`);
- type (`--k-font-display`, `--k-font-ui`, `--k-font-data`, sizes 10.5–26px);
- space scale 2–32px; radii 2/3/5px; control height; focus ring;
- selected-text and reduced-motion rules.

Reusable patterns applied across screens:
- **Buttons**: hairline outline, ivory fill on hover/selected, rust for destructive; visible focus ring.
- **Inputs**: ivory alt fill, hairline border, sage focus ring; command field and memory search.
- **Tables**: sticky header row, hairline row dividers, hover wash, tabular figures.
- **Status**: sage = in / recognised / healthy; amber = late, selection, in-view; rust = absent, refused, cleared.
- **Navigation**: mode grid with ivory selected state; attendance top bar; phone tab bar.
- **Dialogs / toasts**: ivory sheet, flat evergreen scrim, rust toast for failures.
- **Empty / loading / error**: existing states kept and restyled; no fake data or charts added.
- **Motion**: 120–160ms colour/opacity/transform only; global `prefers-reduced-motion` fallback.

## 4. Screens after

All images are in `docs/ui/`. Every `after-*` file below was captured from the
running demo build after the final token and layout fixes.

| Screen | Viewport | File |
|---|---|---|
| Console live, overlays, command field | 1920×1080 | `after-console-1920.png` |
| Attendance dashboard with live stage | 1920×1080 | `after-attendance-1920.png` |
| Timesheet report with employee days open | 1920×1080 | `after-timesheet-1920.png` |
| Shift editor dialog | 1920×1080 | `after-shift-1920.png` |
| Add-employee dialog | 1920×1080 | `after-add-employee-1920.png` |
| Profile detail (face memory) | 1920×1080 | `after-profile-1920.png` |
| Face memory list | 1920×1080 | `after-memory-1920.png` |
| Attendance at Windows 150% scaling | 1280×720 CSS | `after-attendance-1280@150.png` |
| Console | 1366×768 | `after-console-1366.png` |
| Attendance | 1366×768 | `after-attendance-1366.png` |
| Timesheet | 1366×768 | `after-timesheet-1366.png` |
| Shift editor | 1366×768 | `after-shift-1366.png` |
| Add-employee | 1366×768 | `after-add-employee-1366.png` |
| Profile detail | 1366×768 | `after-profile-1366.png` |
| Phone PIN sheet (before sign-in) | 390px CSS | `after-mobile-pin-390.png` |
| Phone roster "Now" after PIN sign-in | 390px CSS, DPR 2 | `after-phone-roster-390.png` |
| Phone "Today" log after sign-in | 390px CSS, DPR 2 | `after-phone-today-390.png` |
| Phone "Month" timesheet after sign-in | 390px CSS, DPR 2 | `after-phone-month-390.png` |
| Before: attendance | 1920×1080 | `before-attendance-1920.png` |
| Before: memory | 1920×1080 | `before-memory-1920.png` |

The phone roster was reached through the real LAN server: the demo app printed
the office PIN, the page exchanged it at `POST /api/session`, kept only the token
in `sessionStorage`, and rendered the live demo roster. The PIN is not in any
file or screenshot.

## 5. Follow-up review with Convio MCP

Convio MCP was used for the review process. The server exposes design and
pipeline skills and a redesign pipeline, not an image-analysis endpoint, so each
captured screen was checked by hand against the fetched checklists and with a
WCAG contrast calculation.

Skills fetched through Convio MCP:
- `anthropics/design-critique` — first impression, usability, hierarchy, consistency, accessibility.
- `anthropics/accessibility-review` — WCAG 2.1 AA contrast, keyboard, labels, focus, touch targets.
- `anthropics/design-system` — token coverage, hard-coded values, component states.

Recommendations not adopted, with reasons:
- The server attached project context from another product (KAVRON / Tasky,
  Next.js, Tailwind, Cloudflare). It does not apply to this on-premises PySide6
  desktop app; only the generic craft checklists were used.
- The general "no uppercase letter-spaced labels" and "no middle-dot meta"
  rules conflict with KLIM's deliberate instrument-readout style. Mode names,
  section titles, table heads and telemetry keep that treatment; sentence case is
  used for instruction and body copy. This was already recorded in Phase 6 and
  the user's brief takes priority.
- Playwright, axe and Lighthouse were not run: the console is a Qt desktop app,
  not a served public website. The real app was launched, driven by its own
  test script, captured, and inspected; JS syntax, UI gates and the full unit
  suite were run instead.
- `sloplint` was not run for the same reason: there is no HTTP dev server for
  the Qt console.

Defects found in the review and fixed:

| # | Screen | Defect | Fix |
|---|---|---|---|
| 1 | Timesheet | The native Qt camera widget stayed at its last geometry and painted over the report and detail panel. | `__reportHole` now reports `(0,0,0,0)` when the stage is collapsed; `renderReport` re-runs it when reporting toggles. (`app.js`, `attendance.js`) |
| 2 | All light surfaces | `--k-text-3` was 3.99:1 on ivory and 3.51:1 on recessed ivory; amber late tag was 2.39:1; rust on wash was 4.13:1; sage on wash 4.46:1. | Darkened to `#59645a`, amber-ink `#7a4e0e`, rust `#9c3f28`, sage ink `#38614d`. Late tags use amber-ink. All measured pairs are now ≥ 4.5:1. |
| 3 | Profile detail | Empty `.pp-photo` with an absolutely placed code tag overlapped and clipped the first identity row; sticky header added more overlap. | Render an initials placeholder with the same square shape; header is static. |
| 4 | Profile detail at 1366 | Three-column dossier had minimum widths wider than the centre pane; day labels were cut off. | Two-column breakpoint raised from 1250px to 1500px; activity section spans both columns. |
| 5 | Phone month | `0h 40m` wrapped onto two lines in the four-column totals row. | Month totals use two columns. |
| 6 | Phone shell | `theme-color`, manifest colours and stale axis still used the old pine `#1b3129`. | Updated to `#0e1b16`; stale dot and focus shadow follow the new tokens. |
| 7 | Console right panel | `PAUSED` / `UPGRADING` still used inline old red `#ff4a4a`. | Use `var(--k-amber)`. |
| 8 | Profile right panel | "Recently seen" entries without photos were blank boxes. | Initials placeholder, same as memory grid. |

Contrast check after fixes (computed ratios, sRGB):

| Pair | Ratio |
|---|---|
| Ink text on ivory / recessed ivory | 14.02 / 12.32 |
| Secondary text on ivory / recessed | 6.11 / 5.37 |
| Tertiary text on ivory / recessed / alt | 5.21 / 4.58 / 4.90 |
| Ivory on ink / ink-2 | 15.43 / 13.75 |
| Sage ink on ivory / wash | 5.93 / 5.01 |
| Amber ink on ivory / amber wash | 6.06 / 5.32 |
| Rust on ivory / rust wash / recessed | 5.61 / 4.71 / 4.93 |
| Ivory on rust button | 5.61 |

No measured text pair is below 4.5:1.

Reproduced issues not caused by the redesign, left as they are:
- In the 150% run the first capture at 10s showed the stage overlay while the
  header still said "No camera" during startup; a capture at 16s showed the live
  feed and matching header. Startup timing only, no code change.
- Selecting a timesheet row filters the report to that employee (existing
  behaviour); the detail panel has the back control.

## 6. Preserved functionality

- Recognition, liveness, tracking, thresholds, model selection, camera sources.
- Attendance punches, manual corrections, shifts, timesheet exports, audit log.
- Database schema, book path, DPAPI secrets, LAN security and certificate.
- All REST/JS bridge actions, DOM ids, data attributes and JS function names used
  by `attendance.js` and `app.js`.
- Qt overlay geometry and layer semantics (only colours changed).
- Installer payload; `Klim.spec` already collects the `web` folder, so
  `tokens.css` is included.

One copy change: the memory header no longer says "ENCRYPTED"; it says
"LOCAL ONLY", and the profile footer says "KEYS PROTECTED (DPAPI)". The
profile "OPERATOR NOTES" block still says "LOCAL ONLY". This matches the Phase 5
security statement.

## 7. Checks run

- `node --check` on `app.js`, `attendance.js`, `mobile/app.js`: OK.
- `scripts/check_attendance_ui.mjs fonts|styles|wiring`: OK after updating the
  style gate to the new tokens.
- Focused tests: `tests.test_design_system`, `tests.test_showcase_verify`,
  `tests.test_release_hardening`: 14 passed.
- Full suite: `Ran 292 tests in 373.587s — OK` (`python -m unittest discover -s tests`).
- Live demo runs inspected: 1920×1080, 1366×768, 1280×720 at 150% scaling,
  and the phone page at 390px CSS width (DPR 2) after real PIN sign-in. Demo data
  uses manual punches marked in the audit log; no production book is touched.

## 8. Known remaining visual issues

- Add-employee was captured with an empty candidate list (the demo has no
  learned faces). The candidate-pick rows and the Enrol-employee submit path
  were not visually exercised.
- Timesheet was captured for the current month with one employee selected.
  Month navigation, holiday weeks, leave rows and the CSV export path were not
  captured.
- Phone screens were captured in headless Edge at 390px CSS with the demo
  roster; a physical phone and iOS Safari were not tested.
- Real camera feeds were not used; overlays were inspected on the approved
  synthetic clip only.
- Some computed tints in `app.css` / `attendance.css` are literal `rgba()` of
  token colours; a future pass can replace them with `color-mix()`.
- Qt-painted overlay tags keep their geometry and size; only colour and page
  background changed.
- The packaged `dist/` build was not rebuilt for this UI change.
