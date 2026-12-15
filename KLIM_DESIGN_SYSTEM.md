# KLIM Design System — Track C

> **Superseded in part.** Phase 6 implements the current identity: evergreen ink, warm ivory, sage, amber and rust. See `docs/UI_REDESIGN.md` and `klim/ui/web/tokens.css`. This document remains as the earlier design study.

## Purpose
Define a coherent visual identity and screen system for Klim as professional enterprise attendance software. The goal is a distinctive, consistent, restraint-forward identity that works across the desktop app, overlays, and the attendance console.

This is a design document. It is not an implemented redesign. It should guide future UI work, not freeze the current UI in place.

## Design direction

### What Klim is
A school/office attendance console with live camera monitoring, face memory, attendance recording, and reporting. Its character should be:
- precise
- calm
- operational
- trustworthy
- readable at a glance under real working conditions

### What Klim is not
- a consumer app
- a playful brand
- a decorative SaaS dashboard
- a generic glowing card interface
- an identity that depends on trend effects

### Design principles
- Information hierarchy first. The most important thing on each screen should be fastest to read.
- Restraint. Use decoration only when it carries meaning.
- Real density. Attendance and monitoring screens are information-rich; do not flatten them into emptiness.
- Consistent type and color logic across desktop overlays and the web console.
- Accessibility by default. Contrast, focus, and keyboard flow matter in an operational tool.
- Two modes are allowed only if they serve different jobs: an operational live/monitoring mode and an attendance/records mode.

## Visual identity

### Wordmark and logo idea
The current product uses a simple letter mark, “K”, in several places. That is a practical starting point and can remain the core mark if it is developed consistently.

Recommended identity route:
- Keep a single strong wordmark: KLIM.
- Keep a single simple mark, ideally the “K” tile, used consistently as:
  - window icon
  - tray icon
  - web console brand mark
  - attendance console brand mark
  - export/header brand cue
- Do not invent multiple logo variants for different screens unless there is a real layout need.

The mark should feel architectural and operational, not cartoonish. Strong geometry, even weight, and a limited palette are better than ornament.

### Typography
The repo already uses Bricolage Grotesque in both the desktop overlay assets and the web console. That is a useful foundation.

Recommendations:
- Use one primary grotesque family across the product where possible.
- Use weight and size for hierarchy, not extra fonts.
- Keep tabular numerals for counts, times, and attendance figures.
- Keep font usage tight:
  - one display/UI family for most text
  - one mono or mono-like face only for compact technical readouts if needed
- Avoid mixing too many weights on the same screen.

Type scale should be defined as a small system:
- display / headline
- section title
- body
- small UI
- micro / technical labels

The current desktop overlay already uses size-based hierarchy and quality bars; the web console uses size classes and bars too. The design system should formalize these into one scale rather than letting each screen invent its own.

### Color system
Klim currently has two strong surface vocabularies:
- Desktop overlays and live monitoring lean toward dark video surfaces and high-contrast overlays.
- The attendance console uses a warm-paper-on-board look.

A coherent system can keep both without forcing one look onto every screen. The key is a shared logic, not identical colors everywhere.

Suggested color logic:
- One core neutral scale for surfaces and text.
- One primary brand color for identity, active states, and key actions.
- One signal color for attention and bad states.
- One or two functional colors for status only where it truly matters.
- Keep the palette small. Do not introduce a new color for every state.

Avoid:
- more than one attention red
- more than one active brand blue/green/purple fighting for dominance
- color used as the only signifier

### Iconography
Current assets include indicators, a signal mark, and machine-style indicators. That is a workable start.

Recommendations:
- Define one icon stroke/weight and one size scale.
- Keep icons literal and functional:
  - camera, feed, entry, exit, sighting, person, roster, report, settings, phone, backup, memory, search, close, locate, alert
- Avoid decorative icons and metaphor-heavy icons.
- Reuse the same glyph language in both desktop overlays and web console where the same concept appears.

### Surface and form
Klim can carry real structure without becoming a glass-card product.

Good candidates:
- clear pane structure with disciplined corners and edges
- strong separation between live video and control surfaces
- quiet backgrounds for data-dense panels
- thin, confident rules and labels instead of shadows and blurs as the main separator

If glass or blur is used, it should be a small, intentional tool, not a blanket aesthetic. The current attendance console already uses one glass panel; the live console uses dark panes. Both can stay if they serve their screen.

## Screen system

### Desktop layout
The main window is built around:
- a central web view
- a feed grid / viewport over it
- an imagelab
- a memory panel
- overlays
- tray and shortcuts

Design guidance:
- The live view is the hero when monitoring.
- Controls should be reachable without crowding the video.
- Status, selected feed, and current mode should be instantly readable.
- Do not let the same layout pretend to be equally good for live monitoring and for attendance records.

### Camera monitoring
Live monitoring should read as an operational surface:
- video is primary
- detected faces and subjects are marked with a clear, repeatable system
- state is shown with text + one clear status cue, not a stack of decorative indicators
- telemetry is available but does not dominate

Overlay layers already exist:
- indicators, labels, trails, mesh, web, contours, eyes, gaze, pose, quality, grid, telemetry, dossier, scan, smooth, and style

Design guidance:
- Expose only the layers a user actually needs.
- Use layer visibility as a control, not as a showcase of possibilities.
- Keep the default monitoring look calm and high-contrast.
- Let “machine” and “hud” styles remain as purposeful variants, not as competing identities.

### Face-memory profiles
The memory screen should read like a secure personnel registry, not a gallery app.

Good structure:
- profile identity: code, label, status
- recognition state: enabled/paused, model, threshold
- visit history
- stored views and photos
- alerts, notes, merge/forget/review actions

Design guidance:
- Treat face memory as sensitive. Visual calm and clear access control matter more than brightness or cheerfulness.
- Keep profile density useful, not decorative.

### Attendance dashboard
The attendance console is already a dense operational screen. Its job is to answer:
- who is on site
- who is enrolled
- what the shift is
- what happened today
- which cameras are entry/exit/sighting

Design guidance:
- Keep the entry/exit camera roles extremely clear.
- Make the live count and the on-site roster easy to trust.
- Use the hero number for the most important figure and keep it honest with the row count.
- Keep timesheet, shift, and day-correction flows visible and readable, not buried.

If the attendance console keeps the paper-on-board idea, it should feel like a deliberate operational record system, not a retro theme pasted onto everything.

### Employee management
Employee management should feel like an administrative record:
- enroll an employee from a known profile
- assign code, name, department
- view enrolled vs candidate vs memory-only profiles
- remove or unenroll carefully

Design guidance:
- Show the difference between “known to memory” and “on the roster” clearly.
- Make destructive actions deliberate and hard to misfire.

### Analytics and reporting
Reporting should be a real work surface:
- month view
- per-employee rows
- scheduled, present, late, absent, leave, off, hours, overtime
- day detail
- CSV export

Design guidance:
- Use tabular clarity and readable totals.
- Keep status colors functional and consistent.
- Avoid chart decoration that does not help the operator decide something.

### Settings and dialogs
Settings should be clear, compact, and reversible where possible:
- shift start/end/grace/days
- auto-out
- camera roles
- thresholds and recogniser selection where exposed
- cloud and LAN status
- restore and backup

Design guidance:
- One action per primary control.
- Use plain language for what a setting changes.
- Keep validation messages specific.

### Loading and error states
Loading and errors are part of identity, not an afterthought.

Recommendations:
- Boot sequence should be readable and calm.
- Model load and provider/recogniser selection should be visible.
- Failures should say what failed and what the operator can do.
- Avoid playful loading effects in an operational tool.

Current boot worker already emits lines for runtime, models, landmarker, detector, recogniser, cameras, observer, and system. That is a good backbone for a real operational boot identity.

## Interactive behavior

### Motion
- Motion should be small and purposeful.
- No decorative bounce as the default personality.
- Respect reduced-motion preferences.
- Use motion to show change, not to entertain.

### Navigation
- Mode switching should be obvious and stable.
- Feed selection, role changes, and profile navigation should feel predictable.
- Keyboard access should be first-class in the desktop app, not a workaround.

### Feedback
- Every important action should acknowledge what happened.
- Toast/say/notice patterns already exist; keep them consistent and not noisy.
- Do not use color alone to communicate status.

## Identity consistency rules

1. One wordmark, one mark, one primary voice.
2. One primary typeface family for most UI.
3. One small color logic, not many competing palettes.
4. Same concept uses the same icon and label language across screens.
5. Live monitoring and attendance records may look different, but they should feel like the same product.
6. Nothing should look like a placeholder, toy, or generic template.

## What to avoid explicitly

- Excessive gradients as decoration.
- Generic glowing blobs, cards, and “modern SaaS” gloss.
- Meaningless charts or metrics that do not support a task.
- More brand colors than the product can justify.
- A different identity for every screen.

## How this document should be used

- Use it as the target for any future UI work.
- Before adding any visual element, ask whether it serves a real task and whether it fits the system.
- Keep the palette, type, icon, and layer vocabulary consistent as new screens are added.
- If a screen breaks the rules, change the screen, not the rules, unless the rules are wrong.
