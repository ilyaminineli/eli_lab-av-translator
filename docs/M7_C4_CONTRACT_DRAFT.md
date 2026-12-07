# M7-C4 Contract Draft — Provisional Until C1/C2/C3 Acceptance

**Status:** Pre-implementation design proposal; not an accepted production contract  
**Date:** 7 December 2026  
**Applies to:** `feature/m7-c4-av-maestro-director-memory`  
**Gate:** C1.6/C1.7, C2 and C3 must be accepted before these proposals may be implemented against the application. See [M7 C1–C3 Acceptance Ledger and C4 Production Gate](M7_C1_C2_C3_ACCEPTANCE_AND_C4_GATE_LEDGER.md) for current evidence and owner sign-off state.

This document converts the C4 mission into reviewable interface and behaviour proposals. It deliberately avoids declaring fields authoritative when their upstream owners (C1, C2 or C3) have not yet accepted their contracts.

## 1. Non-negotiable boundary

AV Maestro is a planner, not a renderer, clock, audio analyser, automation engine, scene store or independent mutation owner.

The intended dependency direction is:

```text
Accepted C1 visual ontology / operations
Accepted C2 perceptual estimates
Accepted C3 music, audio-observation, mapping and score contracts
                 |
                 v
        immutable planning snapshot
                 |
                 v
       intent + bounded candidates
                 |
                 v
      validate -> evaluate -> explain
                 |
           proposal/preview
                 |
     performer/policy authorization
                 |
                 v
   existing accepted mutation transaction
                 |
                 v
      composition + decision journal
```

C4 consumes upstream contracts. It does not redefine them, derive missing music semantics from amplitude, replace a C2 estimate with its own perceptual score, or clone C1 motif/gesture/pattern registries.

## 2. Planning snapshot proposal

The production snapshot should be an immutable value object with a schema version, a capture ID, a monotonic capture timestamp, a composition/work identity, a composition revision, and a bounded set of references. A builder gathers data from accepted service interfaces and copies the values needed for one planning decision. No snapshot field may retain mutable application objects.

### 2.1 MusicalContext

Proposed fields:

| Field                                  | Meaning                                                                    |
| -------------------------------------- | -------------------------------------------------------------------------- |
| `source_id`                            | Stable identity of the active score/transport/event source                 |
| `source_class`                         | Authored, imported, inferred, or live-observed; exact enum belongs to C3   |
| `event_id`                             | Stable triggering event identity, where applicable                         |
| `section_id`, `phrase_id`, `motif_ids` | References to authored or accepted musical entities                        |
| `musical_position`                     | Position in the declared musical time domain                               |
| `tempo_meter_revision`                 | Identity/revision of the applicable tempo and meter map                    |
| `clock_domain`                         | Authored musical, imported project, transport, or other C3-defined domain  |
| `confidence`, `provenance`             | Present for hypotheses/estimates; never silently upgraded to authored fact |
| `event_time`, `valid_until`            | Source time and event validity/freshness data where applicable             |

Rules: do not copy musical motif definitions into VisualMotif. A musical motif ID is a reference only. An inferred event cannot be rewritten as authored by the planner. A missing or ambiguous structural event has an explicit policy (usually hold/ignore), not a guessed section.

### 2.2 AudioObservationContext

Proposed fields:

| Field                         | Meaning                                                             |
| ----------------------------- | ------------------------------------------------------------------- |
| `observation_id`, `source_id` | Stable observation/source identity                                  |
| `features`                    | Bounded numeric feature map, each with declared units/range         |
| `analysis_window`             | Window length, hop/aggregation definition and channel/source        |
| `captured_at`, `received_at`  | Observation and application receipt times in declared clock domains |
| `freshness_seconds`           | Derived age against the current application time                    |
| `confidence`                  | Feature/model confidence or calibration quality                     |
| `latency_seconds`             | Known measurement/processing latency                                |
| `provenance`                  | Device/source and analyser/version identity                         |

Rules: values are measurements, not section, phrase or motif facts. Stale or low-confidence observations are down-weighted or rejected by declared C3 policy. Do not retain a live audio frame buffer in the snapshot.

### 2.3 VisualCompositionContext

Proposed fields:

- work, track and scene IDs plus relevant scene/score revisions;
- composition revision and bounded scene/object counts;
- immutable object summaries: object ID, layer ID reference, revision, role, identity signature, lineage reference, motif membership, gesture/pattern state, visibility and current authored parameter values required by the current intent;
- relevant relationship/attention references;
- recent accepted visual events and relevant transition state;
- object availability and mutation eligibility as captured facts, not a substitute for commit-time checks.

Rules: preserve one-to-one VisualObject/Layer identity from C0. References to removed historical objects remain provenance, not active mutation targets. All object and history lists are bounded.

### 2.4 PerceptualContext

C2 owns the canonical contract. C4 should consume a versioned C2 result containing, where supported:

- density/coverage and negative-space estimates;
- contrast and luminance distribution;
- salience/attention and role distribution;
- motion activity and motion hierarchy;
- figure/ground or overlap estimates;
- legibility and output safe-region estimates;
- method, source resolution, capture time, freshness, confidence and uncertainty.

A measurement must identify its method and intended domain. Composition-only geometry heuristics, framebuffer/image analysis and any model-derived estimate are not interchangeable. Missing metrics remain absent/unknown; do not replace unknown with zero or claim that current `VisualActivity.score` is an accepted C2 density or quality score.

### 2.5 ArtistIntentContext

Proposed fields:

- VisualBrief ID and revision;
- VisualIdentity ID and revision;
- authored VisualScore/Cue/MappingRule references from C3;
- authored visual phrase/scene goals from accepted score/scene models;
- locks, freezes, performer overrides and scoped release policy;
- operating mode (manual, assisted, hybrid, automatic);
- authorized strategies, preferred/forbidden materials and allowed stochasticity;
- performer-selected anchor/primary/secondary role constraints.

Rules: intent is authored data, distinct from measurement and prediction. A director strategy cannot weaken an explicit artist constraint. A visual intent created for one trigger carries its trigger/source references.

### 2.6 RuntimeContext

Proposed fields:

- current frame/latency/resource budget and reserved headroom;
- CPU/GPU pressure and queue depths from existing diagnostics;
- active output IDs, capabilities and health state;
- safety profile ID/revision and evaluated constraints;
- prepared asset/generator availability;
- planning deadline or time budget and candidate-count budget.

Rules: snapshot only the values required for planning. The planner does not create GPU resources, inspect GL handles, own output state or update runtime telemetry. Safety is a hard validation gate. Resource estimates are conservative and labelled as estimates.

### 2.7 VisualMemory

Use three distinct horizons with explicit key spaces:

| Horizon   | Key                                 | Content                                                                                                         | Retention principle                                                |
| --------- | ----------------------------------- | --------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| Immediate | work + track + current phrase/cycle | active gestures, recent accents, pending transitions, current holds/overrides                                   | short ring/window; expire transient data predictably               |
| Track     | track ID                            | motif appearances/returns, omissions, transformations, scene history, density/attention arc, accepted decisions | retain authored semantic references and bounded decision summaries |
| Work      | work ID                             | brief/identity, authored visual rules, recurring motif/scene relations, cross-track continuity                  | durable authored records; prune only derived summaries             |

History needs a maximum event count, maximum serialized bytes, retention window, and optional pinning for artist-authored milestones. The pruning algorithm must be deterministic and must never remove required lineage or the identity definition needed to interpret a historical return. Decision journal and memory updates should commit together.

## 3. VisualIntent proposal

A VisualIntent describes a compositional aim rather than a direct imperative to set a layer field.

Proposed fields:

- intent ID and schema version;
- trigger/event ID and normalized trigger class;
- requested horizon (work/track/section/phrase/object);
- proposition text plus structured goal tags;
- relationship to music (synchronize, counterpoint, anticipate, delay, contradict, omit, independent, performer-directed);
- focus object/motif/scene references;
- desired perceptual trajectory and authored target values (C2-defined);
- identity constraints and permissible variation paths (C1-defined);
- priority, validity window, confidence policy and missing-data response;
- safety/asset/runtime preconditions.

Do not treat prose as executable instruction. Candidate strategies map structured intent tags to bounded C1 operations and C3 cues.

## 4. DirectorCandidate contract

Each candidate is an immutable detached proposal against a specific snapshot:

- `candidate_id`: stable content-derived ID, not a random per-run ID;
- `snapshot_id`, composition revision and per-target object revisions;
- trigger, intent, source and mapping/score references;
- action kind and bounded ordered operation list;
- target IDs and before/after values;
- source object IDs, motif/gesture/pattern identities and lineage expectations;
- seed, seed-derivation version, generator/strategy version;
- bounded asset references and estimated CPU/GPU/memory cost;
- short authored or rule-derived explanation template;
- validity window and required authorization level.

Candidate generation must never receive mutable Composition or Layer objects. A candidate is serializable, bounded and deterministic for the same snapshot/seed/version. Hold is generated first and is always eligible unless the snapshot itself is invalid.

## 5. CandidateValidationResult contract

Validation is a sequence of hard checks, not a score. The result should include:

- candidate ID, validator/schema version and validation timestamp/domain;
- valid/invalid/expired status;
- ordered check results with rule ID, pass/fail, severity and structured reason;
- missing/stale input list;
- safety/lock/override/resource/asset/identity/lineage/time-basis outcomes;
- revalidation requirements at commit.

Minimum validation groups:

1. Schema and candidate bounds.
2. Snapshot revision and event freshness.
3. C1 operation validity, motif identity/invariants and lineage.
4. C2 perceptual input freshness and output-safe-region requirements.
5. C3 mapping/score source, clock/time basis, duplicate/late event policy.
6. Safety profile, output capabilities and protected scene/identity constraints.
7. Locks, freezes and performer overrides.
8. Target availability, asset readiness and mutation authorization.
9. Planning and runtime resource budget.

An invalid candidate is not evaluated or ranked. Candidate validation at proposal time is not a commit authorization; relevant checks run again at the commit boundary.

## 6. CandidateEvaluation contract

Evaluation keeps a vector with independent evidence:

- visual intent fulfilment;
- identity/motif continuity;
- musical relationship;
- perceptual hierarchy/attention fit;
- variation appropriateness;
- resource cost/efficiency;
- source confidence and freshness;
- optionally transition continuity and authored-form fit.

Each dimension stores estimate, confidence/uncertainty, evidence references and evaluator version. The evaluator does not turn these dimensions into an unqualified universal "visual quality" number. Ranking policy is authored/configured, versioned and inspectable. Hard constraints never become soft score penalties.

Hold is compared fairly: no-change identity preservation, no added resource cost and a deliberate rest/omission may be the best decision. Tests must include examples where a meaningful change wins and examples where hold wins.

## 7. DirectorDecision and lifecycle

Decision record fields:

- decision ID, schema version, work/track/scene and composition revisions;
- trigger ID, source class/confidence/freshness and time domain;
- intent ID and strategy/mapping/score references;
- ordered candidate summaries and validation outcomes;
- selected candidate/action, evaluation vector and concrete reason;
- seed, seed derivation and generator/evaluator versions;
- object/scene/motif/gesture/pattern IDs and parameter/operation changes;
- performer operating mode, lock/override/freeze snapshot;
- commit/undo receipt, before/after revisions and replay payload;
- failure/fallback details, when applicable.

State machine proposal:

```text
proposed -> previewed -> accepted -> committed -> undone
    |            |          |
    +----------> rejected   +--> expired
    +----------------------> expired
```

- `proposed`: detached, validated, live state untouched.
- `previewed`: audition only; no model mutation or memory update implying acceptance.
- `accepted`: explicit performer acceptance or a previously authorized automatic policy.
- `rejected`: terminal no-mutation state, with performer/rule reason.
- `committed`: complete transaction committed and receipt recorded.
- `expired`: snapshot/target revision, source freshness, lock/override or validity-window check failed.
- `undone`: inverse transaction succeeded only against the expected committed revision and unchanged post-state.

Transitions must be validated by a single state machine. A failed/expired commit cannot partially update composition or decision memory. Undo must refuse to overwrite a later performer or automation edit.

## 8. Commit transaction requirements

The present base-branch `VisualMutationAdapter` provides a per-layer transaction. It is not sufficient for a director plan that changes multiple objects.

Before C4 production integration, agree on an atomic transaction contract with C0/C1 owners:

1. Candidate declares all operations and every source/target expectation.
2. Stage all affected layers, VisualObjects and registry changes detached.
3. Validate every operation and mutation contract before writing.
4. Recheck composition revision, each target object ID/revision, all locks/freezes/overrides, source lineage and safety at commit.
5. Validate complete staged composition invariants and resource limits.
6. Commit the complete batch through one authoritative boundary, or commit nothing.
7. Produce a transaction receipt with before/after revisions and inverse payload.
8. Append decision journal and memory changes transactionally or provide a recovery strategy if persistence fails.

Do not approximate this with sequential calls to `VisualMutationAdapter.apply_changes()`. Do not use the C1 batch-add primitive as if it were a general multi-operation update/delete transaction. If a multi-object transaction is not available, candidates must be restricted to the exact atomic operation the accepted boundary supports.

## 9. Agency and precedence

Proposed precedence, from highest to lowest:

1. Runtime safety profile and emergency fallback.
2. Explicit lock, freeze and scene/output safety boundary.
3. Active performer override for the scoped parameter/object.
4. Authored VisualBrief, identity invariants and VisualScore constraints.
5. Authorized automatic strategy.
6. Variation/novelty preference.

Manual mode: no automatic commits.  
Assisted mode: propose/preview; performer decides.  
Hybrid mode: only pre-authorized low-risk targets/actions may auto-commit; everything else is assisted.  
Automatic mode: may commit within authored policy, but cannot reclaim locked/frozen/overridden targets or suppress hold/fallback.

Override expiry is not permission to mutate immediately. The override owner must define how its last value is reconciled with the last accepted director value. Any release/restoration must be explicit, scoped and safe.

## 10. Trigger and runtime discipline

Use existing Application/transport/performance event delivery. Candidate planning may be triggered by:

- accepted section/phrase/motif/score events;
- meaningful scene or composition revision;
- performer acceptance/rejection/override/freeze;
- safety/output/resource state changes;
- a bounded planning opportunity already owned by the application.

Do not add a per-frame planner, private timer, wall-clock transport, second scheduler, GPU owner or remote model call. Bound:

- candidate count (initial target 8);
- changes per candidate (initial target 16);
- target objects per snapshot (initial target 128);
- per-horizon memory entries/serialized bytes;
- per-trigger planning time and work;
- pending proposals and preview lifetime.

The planner must fail closed to hold/last valid composition. A structured failure report should identify stage, cause, timing, trigger and fallback action without exposing internal runtime details to the performer unnecessarily.

## 11. Provisional API responsibility map

| Interface                                                      | Owner                                   | C4 responsibility                                                  |
| -------------------------------------------------------------- | --------------------------------------- | ------------------------------------------------------------------ |
| VisualMotif / MotionGesture / VisualPattern / operation result | C1                                      | read accepted snapshot/reference; never define a parallel registry |
| PerceptualEstimate / PerceptualContext                         | C2                                      | consume accepted estimate and uncertainty                          |
| MusicEvent / AudioObservation / MappingRule / VisualScore      | C3                                      | consume accepted source/time/score records                         |
| PlanningSnapshot / VisualIntent / Candidate / Decision         | C4                                      | define, version and persist after dependency gate                  |
| Composition/Layer mutation transaction                         | C0/C1 boundary                          | request complete transaction and consume receipt                   |
| Transport/event scheduling                                     | existing Application/performance owners | subscribe to accepted events; never create another clock           |
| Output/safety/resource telemetry                               | existing runtime owners                 | read snapshot; never own GPU/output lifecycle                      |
| Decision memory/journal                                        | C4 after gate                           | bounded semantic history; transactional persistence                |

## 12. Contract review and acceptance before code

C4 implementation may start only after all of these are recorded:

- [ ] C1.6 operations accepted: duplicate/fracture/assemble/motif-return, rollback, identity/lineage, locks, deterministic ordering and persistence.
- [ ] C1.7 artist workflow accepted: inspection/audition, freeze/hold, cancellation, override, restore, Anchor/FragmentField fixture and Windows Quality evidence.
- [ ] C2 PerceptualEstimate/Context schema accepted, including units, method/confidence/freshness and baseline metric acceptance.
- [ ] C2 perceptual density/attention target authoring and deliberate hold/subtraction demonstration accepted.
- [ ] C3 MusicEvent and AudioObservation source/time/confidence/provenance contracts accepted.
- [ ] C3 MappingRule/Cue conflict, freshness, latency, bounds and missing-data semantics accepted.
- [ ] C3 VisualScore timing and tempo/pause/resume/rewind/duplicate/late semantics accepted.
- [ ] Whole-composition transaction/undo boundary and persistence failure strategy accepted by its owner.
- [ ] The branch integration point and exact dependency revisions are recorded.

**Current decision: do not implement production C4.** The contract proposals here are review material only. Keep the detached prototype disconnected until every checkbox above has accepted evidence.

## 13. Live upstream contract review — 7 December 2026

A later same-session inspection found the C3 branch `m7-c3-music-intelligence-visual-score-inputs` at 17 commits ahead of main, with provisional implementations of MusicEvent, OfflineHypothesis, MappingRule, AudioObservation and VisualScore. The branch also contains 17 focused test functions and Application/OSC/timeline integration. Its current `docs/M7.md` does not yet carry the 7 December C3 acceptance checklist, and no CI status was returned for the inspected head. Treat these APIs as work in progress, not accepted C4 dependencies.

C4-specific unresolved points visible in the inspected C3 code:

- `AudioObservation` has no analysis-window, confidence, calibration or feature-provenance fields. The synthetic event created for audio mapping currently uses confidence 1.0 and labels the synthetic event payload as `audio.rms` even when a different feature drove the rule.
- `MappingRule` does not yet expose the strategy-requested seed policy or explicit missing/stale-data policy.
- There is no separate `VisualCue` entity in the inspected C3 module; score-cue targets remain opaque identifiers.
- The `once` replay policy currently permits two calls to `prepare_execution` before rejecting the next. Its name/semantics need an explicit C3 decision.
- Live `performance_seconds` events are retained for offline review because the current live timeline is bar/beat based.

The C1 branch has also advanced to 37 commits ahead of main. Its C1.6/C1.7 implementation checklist is mostly checked, but execution of focused tests/Ruff/Windows Quality remains unchecked, as does target GPU/projector, long-session and venue-safety acceptance. The latest inspected C1 Quality run failed its formatting/lint step and skipped regression tests. C2 remains unaccepted and no dedicated C2 branch was found in the refreshed search.

These observations sharpen the dependency review but do not change the gate: C4 consumes the accepted C1/C2/C3 versions only after their owners record acceptance and supporting CI/acceptance evidence.

## 14. Detached memory and replay prototype status

The isolated experiment now has a provisional `VisualMemory` in `prototypes/m7_c4_detached/memory.py`. It stores immediate (work/track/phrase), track and work records, each with an independent capacity and stable ID. Records are derived only from a committed CandidateSession matching the DirectorDecision and complete planning snapshot fingerprint. Previewed, rejected and merely accepted-but-uncommitted candidates are excluded. A schema-versioned dictionary round trip and deterministic eviction tests cover this boundary.

The planning snapshot fingerprint includes intent proposition, all prototype intent target values, operating mode, composition revision, trigger/source/confidence, work/track/scene/phrase IDs, seed, density/resource estimates and ordered object state. Candidate seeds record the actual per-target PRNG seed used by generation. These are testable prototype semantics, not finalized production schema or persistence decisions.

## 15. Atomic commit + memory failure proposal

The sandbox adds a transaction rehearsal that snapshots the detached composition state and memory horizons, commits an accepted candidate, then appends the matching decision at all horizons. If validation or memory recording fails, both stores are restored and a structured failure says `retain_last_valid_composition`.

For production, this is not permission to implement two sequential persistent writes and compensate after the fact. C4 still requires one authoritative transaction/commit receipt or a durable journal/recovery protocol owned with the C0/C1 mutation boundary. Crash consistency, filesystem/project-save failure, undo durability, external performer edits and persistence schema migration remain outside this sandbox.

## 16. Latest prerequisite status — 7 December 2026

The C1 work branch has advanced to 74 commits ahead of main. Its current-head Windows Quality workflow `47741601327` completed successfully, including compile, lint, unit/regression tests and typography proof. The current C1 checklist marks C1.6/C1.7 software acceptance complete, while target-GPU/projector, long-session and venue-safety validation remains open. C4 should wait for a recorded C1 owner acceptance decision rather than infer one from software CI alone.

The C3 work branch has advanced to 60 commits ahead and now contains `docs/M7_C3_MUSIC_INTELLIGENCE.md`. That document explicitly leaves Windows Quality and representative rehearsal evaluation open; the current-head workflow `47741748561` was still in progress at the refresh. Its replay `once` policy is now documented as initial execution plus one replay, and `performance_seconds` events are explicitly offline-only with the existing timeline. The missing C3 questions are now narrowed to AudioObservation analysis-window/confidence/provenance, MappingRule seed and missing/stale policy, the synthetic audio event's confidence/feature attribution, and the formal VisualCue/score-cue type contract.

C2 remains unaccepted with no matching branch found and all six checklist items unchecked. The C4 gate therefore stays closed regardless of C1's software CI result.

## 17. Detached seven-context schema experiment

`prototypes/m7_c4_detached/context_model.py` defines provisional immutable value records for MusicalContext, AudioObservationContext, VisualCompositionContext, PerceptualContext, ArtistIntentContext, RuntimeContext and RendererIndependentPlanningSnapshot. Each field carries source/clock/identity/confidence/freshness or method information where relevant. VisualObject/Layer identity pairing, lineage references, locks, overrides, freeze scopes, strategy permissions, output/safety profiles, bounded capabilities and planning budgets are validated. The snapshot serializes to a deterministic dictionary and produces a content fingerprint.

This is not a production schema decision and does not import or adapt the current C1/C2/C3 APIs. The richer C4 audio observation record deliberately calls out fields that the current C3 AudioObservation does not yet provide. C4 must not synthesize those fields with guessed confidence or timing during integration.

The renderer-independent snapshot also contains a provisional `VisualMemoryContext`: stable work/track/phrase keys, bounded recent entry/decision references and per-horizon capacities. It is a read-only summary of memory references, not the mutable VisualMemory store, and must be captured against the same decision snapshot.

## 18. CI and post-gate rehearsal status

A Windows Quality run on an earlier C4 branch revision compiled and Ruff-checked successfully, then reported 127 passed and one failed in `tests/test_visual_variation.py`. The failing assertion expects a different error-message substring from the unchanged base implementation; the test and implementation Git blob SHAs are identical on main and C4. This base failure was deliberately not patched from the gated C4 branch. The later VisualMemoryContext/test additions and final acceptance rehearsal document were not included in that run, so there is no passing current-head Windows Quality result yet.

The C3 current-head workflow failed Ruff on an import-order error in `tests/test_music_intelligence.py`; tests were skipped. C1's current-head Quality run succeeded, but its target-hardware/venue safety review remains open. C2 still has no accepted contract.

The full Anchor/FragmentField acceptance rehearsal and evidence bundle are specified in `docs/M7_C4_ACCEPTANCE_REHEARSAL.md`. It is a plan for use only after prerequisite acceptance, not permission to integrate or execute the production director now.

## 19. Detached performer authority policy

`prototypes/m7_c4_detached/agency.py` proposes an explicit authority resolver for the four operating modes. Manual mode remains hold-only; assisted mode requires performer acceptance; hybrid mode auto-commits only explicitly pre-authorized strategies; automatic mode may commit an allowed validated strategy. Every mode still respects safety validation, stale revisions, target existence, locks, scoped freeze and active overrides. Holds are no-mutation decisions and never become autonomous parameter writes.

Safe override release is a separate performer-confirmed decision. It requires a new snapshot and a new restoration proposal; it does not reclaim or restore the parameter immediately. This policy object never owns or stores live override state and contains no clock, scheduler, application or renderer dependency.

## 20. Stochastic variation authorization

A deterministic seed makes a stochastic choice reproducible; it does not authorize that choice. Every snapshot must carry explicit VisualBrief/performer permission. Candidate generation may use seeded stochastic variation only when that permission is true; validation and the agency/commit boundary recheck it. Decisions and memory records retain whether stochastic variation was used, the exact seed and generator version. A change in permission changes snapshot identity and invalidates the prior proposal. Manual/assisted/hybrid/automatic modes do not weaken this permission requirement.

## 21. Planning failure and purity fallback

The detached `plan_with_fallback()` experiment verifies a revision-matched value-only sandbox snapshot before planning, catches planner exceptions, and detects any accidental write to the retained composition. On failure it restores the previous values/revision and returns a bounded report that identifies the stage/error and prescribes `retain_last_valid_composition`. It uses no clock or timer; production planning budgets remain owned by the existing application scheduler.

## 22. Event-driven planning trigger contract

The detached `planning_triggers.py` classifier accepts only source-accepted, valid, nonduplicate semantic events. Eligible triggers include authored/structured section, phrase, motif and score-cue events; composition revisions; performer lock/override/freeze/proposal/hold/release actions; accepted C2 perceptual threshold/invalidation events; runtime safety/capability/resource-band changes; and an externally issued bounded planning opportunity from the existing Application scheduler.

Raw audio frames and render frames are never planning triggers. Inferred music hypotheses are not promoted to authored triggers. Duplicate detection, source validity, and sequence order remain the responsibility of their upstream event owner; this classifier owns no queue or timebase. No C4 timer, frame-loop callback or private scheduler is permitted.

The final detached suite, including this trigger contract probe and the failure/purity guard, reports 98 local passes with `compileall` successful. No live Application event integration has been implemented.
