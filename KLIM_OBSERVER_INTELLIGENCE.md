# KLIM Observer — intelligence, reliability and control

Branch: `audit/observer-intelligence-2026-12-12`. Phase 3 of the reliability work.

The Observer is an assistant over KLIM's existing tools. It does not detect faces,
track people, recognise anyone or book attendance, and it gained no new authority in
this phase. Recognition and attendance keep running when the Observer is offline,
unconfigured or broken.

## 1. Audit of the existing Observer

Files: `klim/assistant/observer.py`, `klim/assistant/openrouter.py`,
`klim/assistant/consent.py`, `klim/assistant/keys.py`, `klim/core/hub.py`
(`overview`, `set_tracking`, `set_analysis`, watches, memory), and `klim/ui/main_window.py`
(`:key`, `:consent`, `:ask` and the answer panel).

The design was already sound in these ways:

- 23 typed tools with JSON schemas; the model receives structured output only, never
  pixels, embeddings or files.
- Consent is stored per Windows account and checked before every request.
- A tool exception becomes an error result, not a crash of the observer thread.
- The Anthropic and OpenRouter histories are separate and the OpenRouter path already
  trimmed to 10 turns.
- Tool results are minimised (`operator_notes` removed).
- The observer thread is daemonised and the hub lock is not held while a provider
  request is in flight.

The gaps were in validation, side effects, failure reporting and bounds.

## 2. Defects found, by severity

| # | Severity | Defect |
|---|----------|--------|
| 1 | High | Consequential tools ran immediately: `label_person` changed an identity label, `set_tracking` could stop a session and discard subjects, and `set_analysis` changed the detection threshold that feeds recognition. There was no operator confirmation. |
| 2 | High | No argument validation before execution. A malformed call reached the hub; some paths used `a["key"]` and raised, relying on the outer catch to turn that into an error string. |
| 3 | High | With no API key the observer still built an Anthropic client and failed with a provider error. There was no clear offline state. |
| 4 | Medium | Anthropic history was unbounded. A long session grew the request without limit (cost and latency). |
| 5 | Medium | No timeouts or retries were configured on the Anthropic client (SDK defaults). A stalled network held the busy flag until the SDK gave up. |
| 6 | Medium | The same read-only tool could be called repeatedly with identical arguments in one turn and each call ran again and was sent again. |
| 7 | Medium | A timeout was reported as a generic connection failure, and an OpenRouter timeout escaped as an unclassified exception. |
| 8 | Low | `:status` in the HUD showed READY even when consent had not been granted. |
| 9 | Low | `set_tracking` reported a stop as if it had happened, when the hub only queues the start/stop for the next tick. The tool now says the change is requested. |
| 10 | Low | The prompt did not tell the model how to report missing data, pending confirmations or the difference between a fact and an inference. |

## 3. Changes

### Grounding

- Prompt rules now require: a statement only from this turn's tool results; missing
  data reported as not available with the failing tool or feed; facts separated from
  inferences.
- A `pending_confirmation` result is explicitly "not performed"; the model is told it
  must not report it as done.
- No new data source was added. Every answer still comes from the hub.

### Authority boundary

- `CONSEQUENTIAL = {label_person, set_tracking, set_analysis}`.
- The model cannot execute these. `Observer.execute` stores the request and returns
  `{"status": "not performed", "pending_confirmation": N, ...}`.
- The operator confirms with `:confirm N` or drops it with `:cancel N`; `:pending`
  lists what waits. Confirmation runs the stored action through the same validation
  and hub path, once. A second `:confirm N` fails. Pending actions expire after
  10 minutes.
- The Observer has no attendance, punch, enrolment or deletion tool, and a test asserts
  that. The attendance system remains independent.

### Validation and outcomes

- `validate_args` checks the tool name, that arguments are an object, required keys,
  unexpected keys, JSON types (including nullable) and enums. Failure produces an
  error result and nothing runs.
- A tool exception becomes an error result with the exception type and message.
- `set_tracking` states that the change applies on the next tick.

### Repeated calls and bounds

- Identical read-only calls within 8 seconds (`KLIM_OBSERVER_TOOL_CACHE_S`) return the
  previous result under `previous_result` with `cached: true`, and are not executed
  again. `get_time` is never cached.
- History keeps the newest 8 operator questions (`KLIM_OBSERVER_TURNS`) and at most
  about 60k characters (`KLIM_OBSERVER_HISTORY_CHARS`). Trimming starts at a real
  question, so a tool result is never left without its question.
- A failed turn is removed from history, as before, so a retry does not resend it.

### Providers

- Anthropic client: `timeout=KLIM_OBSERVER_TIMEOUT` (60 s default) and
  `max_retries=KLIM_OBSERVER_RETRIES` (1 default).
- OpenRouter: same timeout, one retry on connection failure or 5xx with a short
  backoff, no retry on 4xx. Timeouts are now reported as "timed out after Ns".
- A timeout produces `MODEL TIMED OUT - no answer in 60s`; a connection failure keeps
  its existing message.
- No key: `ask` returns an `OBSERVER OFFLINE` message, sends nothing and does not open
  a thread. `Observer.status()` reports `NO KEY`, `NOT CONSENTED`, `BUSY` or `READY`,
  and the HUD uses that label.

### Privacy

`KLIM_PRIVACY_DATA_FLOW.md` now records the exact request bounds, what is never sent
(frames, images, embeddings, database files, keys, operator notes) and what a retry
means. Nothing new leaves the machine.

## 4. Tests

New file: `tests/test_observer_intelligence.py` (21 tests). All providers are scripted
fakes; no paid call is made.

- Grounding: a read-only answer carries the real watch id from `list_watches`; an empty
  feed list stays empty; a "not found" profile is data; an unknown tool is an error.
- Arguments: wrong type, missing key, extra key, and a bad boolean are refused before
  execution (`_perform` is asserted not called).
- Confirmation: `set_tracking` does not stop the feed; it creates one pending action;
  `:confirm` runs it once; replay fails; `:cancel` changes nothing; a repeated request
  reuses the pending id; read-only tools create no pending action.
- Authority: no tool name contains punch, attendance, book, enrol, correct or
  delete_person; `manual_punch` and `correct_event` are rejected as unknown tools.
- Caching: two identical `get_overview` calls in one turn execute once; `get_time`
  always executes.
- History: after 7 questions with a limit of 3, only the last 3 remain; reset clears
  history, pending actions and the cache.
- Providers: a timeout message, an offline message with no request, one retry on
  503, no retry on 401.

Updated: `tests/test_observer.py` now sets a key and consent for the scripted provider
(the offline gate is new) and sends the `person` field that the strict schema already
required.

Full suite on this branch: `Ran 271 tests in 343.363s` - `OK` (250 before this phase,
21 new). Run with `unittest`; no paid provider call.

## 5. Measurements

`tools/observer_bench.py`, scripted provider, no network. Values are characters of the
JSON request this code would send (system + tools + messages).

| Measure | Before | After |
|---------|--------|-------|
| System prompt | not recorded | 3695 chars |
| Tool schema | 10807 chars (23 tools) | 10807 chars (23 tools) |
| 12-question request, first | 14627 | 14627 |
| 12-question request, last | 15956 (+9.1%) | 15113 (+3.3%, limit 8 turns) |
| Identical read calls, 3 | 3 executed | 1 executed, 2 served from cache |
| Local tool call (mean of 2000) | — | 0.0061 ms, no network |

The "before" column is the same code with trimming disabled; it measures the history
bound, not the prompt. No claim is made about model latency or token cost, because no
real provider was called.

## 6. Limits

- Confirmation is a console command (`:confirm`). There is no separate authenticated
  operator role; it is the same Windows account that runs Klim.
- Consequential set is a fixed list in code. Adding a tool there needs a code change and
  a test; that is intentional.
- The tool cache is per question and only 8 seconds. A read result can be seconds old
  when repeated inside one turn; the result is labelled `cached`.
- Trimming removes the model's memory of older questions, not the system data. It
  cannot remove a tool result from the provider's own logs.
- No per-tool timeout: tools are local hub reads and complete in microseconds, but a
  hub bug could still block the observer thread. It does not block camera or
  attendance threads.
- Provider outages were simulated; no real outage, rate limit or key was used.
