# Attendance integrity, multi-camera consistency and data reliability

Branch: `audit/attendance-integrity-2026-12-12` (from `audit/reliability-2026-12-12`).
`main` is unchanged. No installer is published from this branch.

## 1. What was wrong

### Booking was read-then-write, not one operation

`Attendance.observe` called `_last_event()` and then `_record()` under two separate
lock acquisitions. Two entry cameras that saw the same person at the same moment could
both read "not in" and both insert an entry. The same race allowed an exit to be
decided against a stale state.

### No ordering guard

`_last_event` ordered by `(at, id)`, so a late `in` inserted after a newer `out` did
not become the last event, but it did enter the day history and could change worked
hours. Nothing recorded that an observation was late.

### No identity for a camera beyond its feed id

`attendance_roles` was keyed by `feed_id`, and feed ids are handed out in connection
order. After a restart the same physical door could become a different feed and keep
the wrong role.

### Corrections were day-level only

`set_day` overwrote the day row and wrote an audit line without reason or operator.
There was no way to correct one recorded punch while keeping the original, and no way
for an operator to record a punch when recognition could not decide.

### Durability settings were weak by default

WAL was on, but `synchronous` was the default. A power cut could lose the last
committed punch. There was no integrity check and no consistent local copy call.

## 2. What changed

### 2.1 One transaction per booking

`klim/memory/store.py` gained `transaction()`, a `BEGIN IMMEDIATE` unit that joins an
outer transaction instead of committing early and rolls back on any error.
`Attendance.observe` now reads the last punch, decides, and inserts inside one such
transaction. All cameras share the store's `RLock`, so only one writer is between the
read and the write.

Rules inside the transaction:

- `in` when the person is already in: ignored (no duplicate entry).
- `out` when the person is not in: ignored (no exit without entry).
- A person must be on the roster (`emp_code` set) and the score must reach the floor.
- The whole batch commits or none of it does.

### 2.2 Delayed frames cannot overwrite a newer decision

`LATE_TOLERANCE_S = 2.0`. An observation older than the last punch by more than this is
not applied and is written to `attendance_audit` as `late-observation`. The audit row
is throttled to one per minute per person and role, so a delayed stream cannot flood
the table. The event history is not changed.

### 2.3 Same-moment entry and exit

`MIN_FLIP_S = 2.0`. Entry and exit cameras on the same doorway see the same person
within about a second. An opposite-kind punch inside that window **from a different
camera** is treated as the same moment seen twice and is not booked. The same feed may
flip at once after an operator changes its role, because that is a deliberate act.
The rule is conservative: a real in-and-out inside two seconds through two different
cameras is dropped, not recorded.

### 2.4 Camera identity and role history

New table `attendance_camera_roles(camera TEXT PRIMARY KEY, role TEXT)`. `set_role`
writes both the feed row and the camera-name row. `role_for(feed_id, camera)` prefers
the name, so a role survives a restart that renumbers feeds. Every role change is
audited with the old role, the new role, the feed, the camera name and the operator.
The hub resolves the role each tick, so a change applies at once.

### 2.5 Punch review and corrections

New columns on `attendance_events`: `manual`, `operator`, `reason`, `superseded`,
`camera`, `created`. New columns on `attendance_audit`: `operator`, `reason`.

- `Attendance.manual_punch(person, kind, reason, operator, at=None)` records a punch
  without a camera. It needs a reason and an operator, and it obeys the same entry and
  exit order. It is marked `manual=1`.
- `Attendance.correct_event(event_id, reason, operator, kind=None, at=None)` inserts a
  corrected copy marked manual and flags the original `superseded=1`. The original row
  is never edited or deleted. Both ids appear in the audit row.
- `set_day` and `clear_day` now take `reason` and `operator` and record them.
- `events()` returns `manual`, `operator`, `reason` and `camera`. Superseded rows are
  excluded from state and reports but remain in the database.

Operator commands (attendance console):

```
:punch P-0003 in <reason>        manual punch, recorded as manual
:correct 42 out <reason>         supersede punch 42 with a corrected copy
:punches                         review the last 12 punches with id, kind and mode
```

The operator name is `KLIM_OPERATOR` if set, else the Windows user name.

### 2.6 Database reliability

- `PRAGMA synchronous=FULL` with WAL, and `busy_timeout=5000`.
- `MemoryStore.transaction()` for multi-statement writes.
- `MemoryStore.integrity()` returns `quick_check`, `foreign_key_check`, the journal mode
  and an `ok` flag. It never repairs or deletes.
- `MemoryStore.backup_to(path)` takes a consistent copy with SQLite's backup API, WAL
  included.
- A database that cannot be opened raises `RuntimeError` with the path and an
  instruction. It is never renamed, reset or deleted.

## 3. Schema migration

Applied automatically in `Attendance._migrate` when the app starts. Additive only:

```sql
ALTER TABLE attendance_events ADD COLUMN manual INTEGER DEFAULT 0;
ALTER TABLE attendance_events ADD COLUMN operator TEXT DEFAULT '';
ALTER TABLE attendance_events ADD COLUMN reason TEXT DEFAULT '';
ALTER TABLE attendance_events ADD COLUMN superseded INTEGER DEFAULT 0;
ALTER TABLE attendance_events ADD COLUMN camera TEXT DEFAULT '';
ALTER TABLE attendance_events ADD COLUMN created REAL DEFAULT 0;
ALTER TABLE attendance_audit  ADD COLUMN operator TEXT DEFAULT '';
ALTER TABLE attendance_audit  ADD COLUMN reason TEXT DEFAULT '';
CREATE TABLE IF NOT EXISTS attendance_camera_roles(camera TEXT PRIMARY KEY, role TEXT DEFAULT 'sight');
CREATE INDEX IF NOT EXISTS ix_ae_live ON attendance_events(person_id, at, id) WHERE superseded=0;
```

Existing rows keep `superseded=0`, `manual=0` and their times. Nothing is rewritten.

## 4. Tests

New file `tests/test_attendance_integrity.py`, 28 tests, all deterministic (fixed
timestamps, fake feed ids, threads). They are **simulated** multi-camera tests: several
feeds and threads on one machine, not several physical cameras.

Coverage:

- 8 entry cameras at once -> exactly one entry.
- A second entry camera is not a second punch.
- Exit without entry is refused; entry/exit/entry is three records.
- Concurrent entry and exit at the same second cannot produce an exit without an entry.
- A delayed entry cannot change a newer exit; the audit gets one `late-observation`.
- Camera reconnect and a new tracking session do not duplicate the entry.
- Entry and exit cameras record their own feed and camera name.
- A role change is audited; a role follows its camera name across a feed renumbering;
  one camera with a deliberately changed role may flip within a second.
- Unknown person and weak score are not booked.
- Auto checkout waits the interval, closes once, and two sweeps at once close once.
- A punch on either side of midnight keeps both timestamps.
- A correction keeps the original row, excludes it from state, and names the operator.
- A correction needs a reason and an operator and cannot supersede twice.
- A manual punch is flagged manual, keeps its reason, and blocks a duplicate camera punch.
- Manual punches obey the order and refuse a time older than the last punch.
- An injected insert failure leaves no event, no audit and no half-superseded row.
- History, corrections and audit survive a restart.
- A corrupt database is reported and left on disk; a backup is a consistent copy.

## 5. Before and after

`tools/attendance_stress.py --threads 8 --rounds 10` on this machine, 8 threads acting
as 8 entry cameras for the same person:

| Booking code | Entry punches | Duplicates |
|---|---|---|
| Old read-then-write shape | 8 | 7 |
| New `Attendance.observe` | 1 | 0 |

The old shape was reproduced with the same two separately locked steps and the gap
between them, so this measures the race the change removes.

Full regression suite on this branch: `Ran 250 tests in 351.356s` - `OK`. The branch
adds 28 tests (the count was 222 before).

## 6. Known limitations

- Simulated cameras only; no physical multi-camera run was done.
- The store lock is in-process. Two Klim processes on the same database would rely on
  SQLite locking alone; unsupported.
- A real entry and exit within two seconds is dropped by the same-moment rule.
- A system clock that jumps backwards makes new observations look "late" until the
  clock catches up. They are audited and ignored, not applied. Clock jumps are not
  detected as a separate event.
- Day reports do not yet span midnight: a night shift's exit after 00:00 is stored
  correctly but the previous day's worked time does not include it. The events
  themselves are complete.
- The database file is not encrypted as a whole; see `KLIM_PRIVACY_DATA_FLOW.md`.
- The optional Cloudflare copy holds live punches only (`superseded=0`), and its rows
  carry `source` (for example `correction`) but not the operator or the reason. That
  audit detail stays in the local `attendance_audit` table.
- Auto checkout uses the last sighting and the configured interval; it cannot know
  whether a person actually left.
- The operator name is the Windows account name (or `KLIM_OPERATOR`). Klim has no
  separate operator login, so this records who was at the console, not a verified
  identity.
- An injected SQL failure and a corrupt file were tested, but the process was not
  killed mid-write on a real power cut. WAL with `synchronous=FULL` is the safeguard.
