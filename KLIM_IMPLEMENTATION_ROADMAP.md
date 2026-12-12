# KLIM Implementation Roadmap — Phases 3 and beyond

## How to read this roadmap
This roadmap turns the Phase 3 research documents into a phased work plan. It is deliberately conservative. It does not schedule a recogniser swap, a tracker rewrite, or a full UI redesign. Those moves only happen after their own research and benchmarks pass explicit gates.

Proven findings are marked as such. Hypotheses are marked as hypotheses. Untested items are marked as untested.

## Control principle
Every change in Track A, B, or C must answer one of these before it is merged:
- Does a benchmark or verified measurement on the target configuration show a real benefit?
- If not, is the change still worth it because it removes risk, clarifies behavior, or fixes a real incorrect state?

If the answer is no, the work stays in research.

## Track A — Engine research and benchmarking

### State after Phase 3 research
Proven:
- Current default recogniser is fused when its model files are present.
- Current default detector is SCRFD when its model file is present.
- Landmarks add substantial per-face cost and are optional.
- Current thresholds and profiles are explicit in code.
- Measurement hooks already exist in the analyzer timings and tracker.

Hypotheses to test:
- Fused is stronger than ArcFace-only for difficult faces, but may be more expensive than necessary for the demo if ArcFace meets the target.
- Detection and quality gating affect practical accuracy more than embedding dimension for a door demo.
- Landmarks are the largest optional analysis cost.
- Batch embedding already exists; the remaining question is whether current prefetch and budget logic use it well in multi-face scenes.
- Liveness gaps are real and should be stated plainly.
- Cross-camera identity is more a tracker/gallery/threshold question than a backbone question for the kinds of cases likely in a single-building demo.

### Phase A1 — Benchmark design and dataset governance
Deliverable:
- A written benchmark protocol with dataset requirements, metric definitions, comparison candidates, and controls.

Gate:
- The protocol is reviewed before any model or threshold experiment is run.

Do not start:
- Any recogniser or threshold experiment on unauthorized data.

### Phase A2 — Authorized baseline measurement
Deliverable:
- Genuine/impostor distributions and operating-point metrics for the current fused default and the lighter alternatives, on authorized data only.
- Detection and small-face/poor-light behavior measurements where authorized data allows.
- Latency and throughput baselines under fixed settings.

Gate:
- Results are reproducible and tied to exact model files, settings, provider, and hardware.

### Phase A3 — Targeted experiments
Possible scope if justified:
- Fused vs ArcFace-only vs SFace-only under identical normalization/flip/quality policy.
- Landmarks on vs off for latency and any downstream effect on liveness/gaze/pose.
- Deep scan and small-face settings measured, not assumed.
- Batch size and prefetch behavior in multi-face scenarios.

Gate:
- Each experiment has a clear question, a fixed protocol, and a measurable outcome.

### Phase A4 — Decision on recognition stack
Possible outcomes:
- Keep the current default and improve the surrounding pipeline.
- Offer recogniser selection as a documented option, with guidance.
- Change the default only if the benchmark justifies it.

Restriction:
- This phase does not change thresholds unless there is a calibrated, documented rationale tied to the authorized benchmark.

## Track B — Performance profiling and optimization

### State after Phase 3 research
Proven:
- MediaPipe landmarks are expensive and optional.
- Detection is a large cost in the current analysis loop on this machine.
- Session caching already avoids repeated model loading.
- There is a shared GPU lock and sequential ORT settings for DML.
- The tracker has embedding budgets and prefetch logic.

Hypotheses to test:
- Turning landmarks off when liveness/gaze/mesh are not needed improves throughput.
- The detection strategy and scanning settings affect throughput more than the embedding choice for some workloads.
- Fused costs more per face than lighter recognisers; ArcFace-only may be better for latency-sensitive use if accuracy remains acceptable.
- Multi-feed load and per-feed threading need real measurement before changing thread counts, batch sizes, or ORT options.
- Database work is likely small at demo scale but should be confirmed.

### Phase B1 — Reproducible baselines
Deliverable:
- A fixed baseline suite for:
  - single-feed ms/frame and component timings
  - multi-feed CPU, RAM, GPU usage, and per-feed latency
  - a baseline log with exact settings, model files, recogniser, provider, frame source, and run counts.

Gate:
- Baselines are repeatable and recorded, not one-off screenshots.

### Phase B2 — Profiling pass
Focus areas:
- Per-frame timing distribution across detection, landmarks, derivation, tracking, and embedding.
- Landmark worker usage under multiple feeds.
- Session and GPU lock behavior under multi-feed load.
- RAM and allocation behavior over sustained runs, not just short loops.
- Database query cost at representative book sizes for `state`, `report`, `employees`, and enrollment paths.

Gate:
- Profiling identifies at least one concrete, measured bottleneck before code changes start.

### Phase B3 — Targeted optimizations
Possible scope if justified:
- Make optional landmarks easier to disable when not needed.
- Improve embedding batching/prefetch usage for multi-face frames if measurement shows benefit.
- Adjust thread pool, batch size, or ORT settings only with evidence.
- Reduce duplicated work that measurement shows is real.

Restriction:
- No change to ORT options, batch size, landmark pool size, or threading model without measured benefit on the target configuration.

### Phase B4 — Performance verification
Deliverable:
- Before/after numbers under the same baseline protocol.
- A note on what changed and what did not.

Gate:
- Each change shows a measurable benefit under the same conditions.

## Track C — Design system and UI evolution

### State after Phase 3 research
Proven:
- The product already has a usable mark, a primary typeface in both desktop and web, and two surface vocabularies: dark live/monitoring and warm attendance console.
- Overlay layer system exists and is rich.
- Boot sequence emits useful operational lines.

Hypotheses:
- A single coherent identity system can unite the product without forcing every screen into the same layout.
- Restraint and hierarchy will age better than a larger decorative vocabulary.
- The attendance console and live monitoring can differ in mood while staying recognizably the same product.

### Phase C1 — Design audit and vocabulary lock
Deliverable:
- A locked design system document covering wordmark/mark, type scale, color logic, icon rules, surface logic, and screen families.
- A clear list of what each screen is for and what it must prioritize.

Gate:
- The design system is approved before large-scale UI work starts.

### Phase C2 — Identity assets and tokens
Possible scope if justified:
- Finalize the mark and icon set.
- Define shared color and type tokens for both desktop and web.
- Decide where the attendance console keeps its character and where it should align with the wider system.

Restriction:
- No generic SaaS gloss, no decorative charts, no unnecessary glass wherever it does not help.

### Phase C3 — Screen-by-screen refinement
Possible scope if justified:
- Improve hierarchy, density, and consistency screen by screen.
- Make live monitoring calmer and more operational.
- Make attendance and reporting clearer as work surfaces.
- Improve loading and error states.

Gate:
- Each screen change has a clear task and a consistency check against the design system.

### Phase C4 — Accessibility and keyboard review
Deliverable:
- A documented review of contrast, focus, and keyboard flow for the main desktop and attendance flows.

Gate:
- Review findings are addressed before the redesign is considered complete.

## Track D — Engineering quality and deployment reliability

### State after Phase 3 research
Proven:
- Tests are runnable and mostly healthy in this branch.
- Packaging produces a usable build on this machine.
- Installer and firewall rule logic exist.
- Memory is local SQLite; attendance is append-oriented with audit rows.
- Restore and backup paths exist with some safeguards.

Untested or lightly tested:
- Full clean-account install behavior.
- Model presence in a clean checkout/build environment.
- Stress and recovery under real deployment conditions.
- Full security and privacy review for a deployed school/office setting.

### Phase D1 — Test reliability and coverage review
Deliverable:
- A review of what the current test suite covers and what it misses for the areas above.
- New regression tests for any behavior that Phase A/B/C changes touch.

Gate:
- Each meaningful code change gets at least one regression test or a clear documented reason why it does not.

### Phase D2 — Build and packaging verification
Deliverable:
- Explicit verification that model files exist in the build source and end up in the packaged bundle.
- A check that a clean CI-style checkout can build successfully, or a documented fix if it cannot.

Gate:
- A build from a clean environment is reproducible enough to trust for releases.

### Phase D3 — Deployment and compatibility verification
Deliverable:
- A short deployment matrix covering Windows, DirectML availability, model files, local data folders, firewall rule, LAN cert, and optional cloud/LAN features.
- A checklist for first install and first run.

Gate:
- The deployment story is documented and the common failure points are called out.

### Phase D4 — Security, privacy, and recovery review
Deliverable:
- A review of local data handling, backup/LAN exposure paths, keys, and recovery/rollback behavior.
- Recommendations that are realistic for the current architecture.

Gate:
- Findings are written down, even if the fix is deferred.

## Pre-merge rule for the whole roadmap

No change that alters recognition defaults, thresholds, tracker behavior, or visual identity goes in unless:
- it has a clear measured or security/correctness justification, or
- it is a documented, reviewed design decision with an approval gate.

## Immediate next steps

1. Review `KLIM_ENGINE_RESEARCH.md`, `KLIM_PERFORMANCE_PLAN.md`, `KLIM_DESIGN_SYSTEM.md`, and `KLIM_COMPATIBILITY_MATRIX.md`.
2. Decide which benchmarks are authorized and what dataset governance applies.
3. Run Track A benchmarks before any recognition change.
4. Run Track B baselines before any performance change.
5. Approve the Track C design system before a major UI shift.
6. Verify Track D packaging and deployment assumptions before release work expands.
