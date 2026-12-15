# KLIM UI overhaul — Phase 6

Branch: `audit/ui-overhaul-2026-12-15` (see git log).
Scope: visual identity and interface only. No schema, recognition, liveness,
attendance or API logic was changed.

## 1. What was audited

| Interface | Technology | Before |
|---|---|---|
| Desktop console (LIVE / IMAGES / MEMORY), camera feeds, recognition layers, AI Observer, alerts, boot, command line | PySide6 + QtWebEngine; `klim/ui/web/app.css`, `app.js`, `index.html`, `overlay.py`, `viewport.py` | Black/white/red HUD with curved panes, 2px boxes, red neon shadows, fixed 10px type, duplicate labels, blank profile cards |
| Attendance and timesheet | `attendance.css` + `attendance.js` | Manila-on-pine cards with 20px radii; well structured, but a different palette and shape language from the console |
| LAN phone page (PIN sheet, roster, punches) | `mobile/app.css`, `app.js`, `index.html` | Manila palette, glass blur scrim, rounded cards |
| Camera overlays (tags, reticles, dossier, telemetry) | Qt painting in `overlay.py` / `viewport.py`, colours in `assets.py` | Pure white/black, pure red, grey page background |

Problems found, in order of impact:
1. Two unrelated visual languages (hard monochrome HUD vs manila cards) in one product.
2. Console decoration had no information value: curved pane edges, `///` headings, red glow, heavy bordered boxes.
3. Hierarchy was weak: controls, labels and values all looked similar; type was uniformly tiny.
4. Entry point had no visible command field state; placeholder absent; label sat in a black chip.
5. Memory cards with no photo rendered as empty black rectangles; the header and footer claimed "ENCRYPTED" although only keys are DPAPI-protected.
6. Phone PIN scrim used blur and the badge border kept an old red value.
7. Attendance empty states, tables and dialogs were usable but rounded and heavy for an operations tool.
8. Several hard-coded colours and sizes leaked across files; no shared token set.

## 2. Design language: precision meets elegance

- **Deep evergreen ink** (`#0c1713`, `#14231d`, `#16281f`) for the instrument surround.
- **Warm ivory** (`#f2ebdd`, `#e8e0d1`, `#e6ddca`) for the working surface.
- **Muted sage** (`#6f947e`, `#3f6a55`) for healthy, present and primary state.
- **Amber** (`#c08329`) for attention, selection marks and voice/caret.
- **Rust** (`#a8492f`) only for refused, absent or destructive state.
- **Type**: Bricolage Grotesque for wordmark, display numbers, headings and data tags; Segoe UI / system UI for interface text.
- Flat by default. Hairline borders and spacing separate regions. No gradients, glows, shadows, glass or decorative graphics.
- Uppercase, tracked labels are kept only where the existing KLIM console uses them as an instrument readout (section titles, mode names, telemetry). Body text, attendance screens and phone copy use sentence case.

The palette is declared once in `klim/ui/web/tokens.css`. The console and
attendance stylesheets read those tokens; the phone page mirrors the same values
because it is served from its own folder. Qt overlays use the same values in
`klim/ui/assets.py` (`WHITE`, `BLACK`, `RED`, `YELLOW`, `SAGE`) and
`viewport.PAGE_BG`.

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
- **Dialogs / toasts**: ivory sheet, evergreen scrim without blur, rust toast for failures.
- **Empty / loading / error**: existing states kept and restyled; no fake data or charts added.
- **Motion**: 120–160ms colour/opacity/transform only; global `prefers-reduced-motion` fallback.

## 4. Screens after

Screenshots in `docs/ui/` were captured from the running demo build.

| Screen | After | Before |
|---|---|---|
| Console live + overlays + command field | `after-console-1920.png` | old build at `cea7a09` (black/white HUD) |
| Attendance dashboard + camera stage | `after-attendance-1920.png` | `before-attendance-1920.png` (manila cards) |
| Attendance at 1280×720, Windows 150% scaling | `after-attendance-1280@150.png` | — |
| Face memory | `after-memory-1920.png` | `before-memory-1920.png` |
| Phone PIN sheet at 390px CSS (DPR 2) | `after-mobile-pin-390.png` | — |

Changes by screen:
- **Console**: flat evergreen side panels, ivory operation area, clear mode
  selector, feed list with status chips, legible section readouts, visible
  command field, amber alert box, memory screen with on-demand initials for
  profiles without a stored view.
- **Camera monitoring**: live canvas keeps the dominant area; overlay tags are
  now ink-on-ivory and rust/amber for attention; stage/feed status, role
  selector and empty state share the new tokens.
- **Attendance**: evergreen surround, ivory cards at 4px radius, uppercase table
  header, amber for late, rust for absent, sage for present; dialogs and
  timesheet inherit the same tokens.
- **Employee management and enrollment**: roster and Add-employee dialog use the
  same system; the biometric flow remains the existing memory/profile flow.
- **AI Observer**: no separate screen exists; the console voice area, AI log
  entries and command field are restyled as part of the console. No chat clone
  was introduced.
- **Phone page**: evergreen board, ivory sheet, flat scrim, same type and radii.

## 5. Preserved functionality

- Recognition, liveness, tracking, thresholds, model selection, camera sources.
- Attendance punches, manual corrections, shifts, timesheet exports, audit log.
- Database schema, book path, DPAPI secrets, LAN security and certificate.
- All REST/JS bridge actions, DOM ids, data attributes and JS function names used
  by `attendance.js` and `app.js`.
- Qt overlay geometry and layer semantics (only colours changed).
- Installer payload; `Klim.spec` already collects the `web` folder, so
  `tokens.css` is included.

One copy change: the memory header no longer says "ENCRYPTED"; it says
"LOCAL ONLY", and the profile footer says "KEYS PROTECTED (DPAPI)". This matches
the Phase 5 security statement.

## 6. Checks run

- `node --check` on `app.js`, `attendance.js`, `mobile/app.js`: OK.
- `scripts/check_attendance_ui.mjs fonts|styles|wiring`: all OK after updating
  the style gate to the new tokens.
- Focused tests: `tests.test_design_system`, `tests.test_showcase_verify`,
  `tests.test_release_hardening`: 12 passed.
- Full suite: `Ran 290 tests in 276.937s — OK` (`python -m unittest discover -s tests`).
- Live demo runs inspected: 1920×1080 at 100% scaling, 1280×720 at 150%
  scaling (1920×1080 physical), and the phone page at 390px CSS width (DPR 2).
  An earlier 1366×768 run was seen before the final token aliases; the final
  1366×768 view was not re-captured. Issues found and fixed during review:
  blank memory avatars, hidden speech area in memory mode, invisible command
  field, red signal triangle, heavy phone blur.

## 7. Known remaining visual issues

- Attendance timesheet report, shift editor, Add-employee dialog and profile
  detail were restyled through shared tokens but not each captured and inspected
  as separate screenshots.
- Phone roster/punch screens after PIN login were not visually inspected; only
  the live PIN sheet was captured (login needs the office PIN).
- Real camera feeds were not used in this phase; overlays were inspected on the
  approved synthetic clip only.
- Demo profiles have no stored imagery by design, so memory cards show initials.
- Some computed tints in `app.css`/`attendance.css` are literal `rgba()` of the
  token colours; a future pass can replace them with `color-mix()`.
- Qt-painted overlay tags keep their geometry and size; only colour and page
  background changed.
- The packaged `dist/` build from Phase 5 was not rebuilt for this UI change.
