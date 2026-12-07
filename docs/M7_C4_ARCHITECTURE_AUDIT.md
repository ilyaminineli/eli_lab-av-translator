# M7-C4 Architecture Audit and Pre-Implementation Record

**Status:** Audit complete; full AV Maestro implementation blocked by prerequisite gate  
**Branch:** `feature/m7-c4-av-maestro-director-memory`  
**Audit date:** 7 December 2026  
**Scope:** Existing director, automation, mutation boundary, data ownership, scheduling and prerequisite status  
**Prototype:** `prototypes/m7_c4_detached/`

## 1. Executive finding

AVTranslator already has a useful M7-A composition-aware variation foundation, a renderer-independent visual ontology, and a shared per-layer mutation boundary. It does **not** yet have the contracts required for AV Maestro to make safe, explainable, multi-horizon decisions.

This branch may contain independent architecture work and a detached candidate-lifecycle prototype. It must not add a production director, wire automation into a new decision engine, change application scheduling, add persistent director memory, or integrate C1/C2/C3 APIs until those prerequisite contracts are accepted.

The strict gate for this branch is:

- M7-C1 accepted, including lineage-preserving operations and artist-facing integration/acceptance.
- M7-C2 accepted, including the versioned perceptual estimate/context contract and validated baseline metrics.
- M7-C3 accepted, including source/confidence/time contracts, mapping rules, visual score semantics and pause/rewind behaviour.

A partially implemented data model is not acceptance. The latest C1 work branch still has C1.6 and C1.7 unchecked; C2 and C3 acceptance items remain unchecked.

## 2. Sources inspected and repository state

### 2.1 Governing sources

- Volume 11: `docs/guides/IDM_Visual_Instrument_Visual_Composition_Generative_Art_and_Live_Concert_Architecture.md`, especially §§49–54 (algorithm responsibilities, hierarchical direction, candidates, determinism and explanations), §§60–63 (architecture and runtime budgets), §§86–90 (data contracts), and §§92–107 (creative, technical and safety acceptance).
- `docs/M7.md` and `docs/ARCHITECTURE.md` on this branch's base.
- `docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md` and the 7 December M7 milestone integration in the active C1 work branch.
- `core/generative_director.py`, `core/automation.py`, `core/visual_mutation_adapter.py`, `core/layer_manager.py`, `core/composition.py`, `core/visual_model.py`, and relevant Application wiring.

### 2.2 Branch/version observations

The new C4 branch was created from `main` at `edbfb3a74e5c1e8e7ed7bfc3a402a65cbec93560` (7 December branch creation; underlying commit authored 1 December).

The 7 December evolution-strategy document is not present on that base. It is present on `feature/m7-c1-motif-grammar-visual-memory`, whose inspected head is `44c088f776516bd59a4ba61eb62a7d520b429f6e`. That C1 branch is eight commits ahead of main and zero commits behind it. Its latest M7 checklist leaves C1.6 and C1.7 open, and leaves all C2/C3 acceptance items open.

At the first audit pass, `m7-c3-music-intelligence-visual-score-inputs` still pointed to `main`; a subsequent refresh during this session found it 17 commits ahead. No C2 branch was found in either branch-search pass. These are observations of inspected repository refs only, not claims about unlisted or external work.

The strategy file was read from the C1 work branch as a governing source; it was not cherry-picked into this branch. The C1 work branch is a dependency under development, not an accepted base for C4. Do not merge or cherry-pick it merely to make the C4 branch appear current.

## 3. Existing implementation: what can be reused later

### 3.1 M7-A / GenerativeVariationDirector

`core/generative_director.py` currently provides:

- `VisualActivity.measure()`: a composition-only estimate of layer count, approximate overlap, transform activity, offscreen area and source diversity.
- Anchor selection and persistence.
- Bounded layer selection and optional particle preference.
- Phrase-indexed palette history.
- Transition revision tracking and effect pacing.
- Peak particle-density and transition-duration helpers.

This is a valuable M7-A foundation, but it is not yet AV Maestro. It has no immutable cross-domain planning snapshot, work/track/section/phrase/object memory model, candidate record lifecycle, validation/evaluation records, performer proposal workflow, decision journal, commit/undo protocol or replay receipt.

Do not replace this class wholesale or silently turn it into the owner of music, clock, scene or render state. C4 should build a distinct planning layer around explicit adapters, then integrate with the existing director only after the prerequisites are accepted.

### 3.2 AutomationDirector

`core/automation.py` currently owns live automation scheduling and operational state: its random generator, event/tick flow, phrase handling, layer eligibility, cooldowns, time-based manual override windows, active layout morphs and temporary peak baselines.

`on_musical_event()` advances phrase memory and reacts to scene/bar/phrase cues. `tick()` runs time/event work through the existing application schedule. Its helpers apply mutations as they happen; they do not expose a detached candidate review/acceptance lifecycle.

C4 must not duplicate these responsibilities in a second autonomous scheduler. It should receive already-normalized snapshots/events, produce detached proposals, and return a decision to the existing application boundary. Automation remains a caller/consumer until an explicit integration design is accepted.

### 3.3 Mutation and commit boundary

On the C4 base:

- `VisualMutationAdapter.apply_changes()` accepts one layer ID and a bounded field map.
- `VisualMutationAdapter.mutate_layer()` deep-copies one `Layer`, runs a callback on that detached copy, computes a top-level field diff, and delegates to `LayerManager.update_layer()`.
- `LayerManager.update_layer()` stages and validates one layer candidate, checks lock state and `VisualMutationContract`, preserves identity for transforms or creates lineage for explicit source replacement, then replaces the layer/object pair.
- The adapter caps the diff at 32 fields. Rejected candidates do not mutate the live layer; commit notification failure is logged without rolling back an already valid commit.

This is a strong single-layer mutation boundary. It is not a general multi-object scene transaction.

The C1 work branch adds `LayerManager.create_layers_atomic()` and a `VisualCompositionOperations` service for grouped object creation. That path validates expected source object IDs/revisions and locks before adding a batch. It is useful C1 work, but it is not on this branch's base and does not by itself provide a general atomic update/delete/reorder transaction for arbitrary director candidates. Do not assume it is available or accepted here.

Before a production candidate can change multiple existing objects, C4 needs an accepted transaction contract that stages all operations, validates every target and dependency, rechecks the base composition revision and locks/overrides at commit time, and publishes either the complete plan or none of it. It must also define undo conflict behaviour. A loop over the current per-layer adapter is not atomic.

### 3.4 Performer agency and override ownership

Lock and override authority is distributed across existing services:

- `AutomationDirector.prepare_layer_lock()` cancels relevant live morph/variation work and restores a temporary peak baseline before the lock is written.
- `AutomationDirector.notify_layer_manual_override()` establishes a bounded manual-priority interval and clears conflicting pending automation work.
- `Application.notify_layer_manual_override()` forwards the signal to automation, the per-layer modifier engine and selected-layer modulation handling.
- Layer writes pass through the shared mutation adapter, whose commit path rechecks lock state.

C4 must not create a parallel override clock or another independent ownership registry. It should read the authoritative state when planning and recheck the authoritative lock/override state at commit. Define precedence once: safety constraints; explicit lock/freeze; active performer override; authored score/brief constraints; permitted automatic strategy. A manual override must not be reclaimed when it expires; release/restoration policy must be explicit and delegated to the existing owner.

### 3.5 Scheduling and clocks

The application already owns transport, performance timeline, audio capture and bounded processing. The M7 architecture explicitly keeps visual models renderer-independent and preview/projector GPU ownership separate. C1 patterns distinguish authored musical beats/bars from visual-clock seconds.

C4 must not add a timer, frame callback, private beat clock, GPU owner, or remote model call. Planning triggers should be meaningful events plus an existing bounded planning opportunity. Planning time, candidate count, memory, queue depth and retained history must be capped. A planning timeout or exception means retain the last valid composition and report the failure.

### 3.6 Audio and perceptual input readiness

The current automation path consumes coarse energy/intensity/cutoff/macro values. The Application keeps a latest audio-analysis frame and receives performance/musical control events, but the current director API does not present the complete source class, clock domain, freshness, analysis window and confidence contract required by C4.

Likewise, current `VisualActivity` is a useful geometric/activity proxy, not the C2 perceptual model. It does not establish calibrated contrast, figure/ground, salience, negative space, motion perception, legibility or output-specific safe-region estimates. Its single activity score must not be relabelled as complete perceptual quality.

C3 must define what musical facts and audio observations mean; C2 must define perceptual metrics and their uncertainty. C4 should consume those accepted types rather than invent competing versions.

### 3.7 Persistence and memory

Composition serialization already carries VisualObject identity and, on the main base, C1 motif/gesture/pattern registries. Project and performance-set/scene persistence reuse composition serialization. This does not yet provide AV Maestro's immediate, track and work memory horizons, nor a durable decision record containing trigger, intent, alternatives, selection, seed, versions, overrides, parameter changes and undo/replay data.

C4 memory needs a versioned schema, explicit ownership, bounded capacity, pruning/pinning rules, and defined project/set/scene persistence semantics. It must store semantic references and CPU-side data, never Qt objects, GL handles, textures, framebuffers or transient worker state.

## 4. Recommended C4 architecture after the gate opens

### 4.1 Renderer-independent planning snapshot

Build one immutable snapshot from accepted adapters:

| Context                  | Required contents                                                                            | Authority rule                                                                 |
| ------------------------ | -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| MusicalContext           | source, section/phrase/motif IDs, position, meter/tempo context, clock domain, confidence    | Authored/imported musical facts remain distinct from inferred hypotheses       |
| AudioObservationContext  | measured features, input source, analysis window, time, freshness, confidence                | Measurements do not become semantic musical facts                              |
| VisualCompositionContext | scene, object IDs, motif/gesture/pattern state, identity, lineage, recent composition events | Stable IDs and authored relationships are references, not recreated identities |
| PerceptualContext        | density, contrast, salience, role distribution, motion, negative space, legibility estimates | Estimates carry method, confidence, resolution and freshness                   |
| ArtistIntentContext      | VisualBrief, VisualIdentity, authored score, mappings, locks, overrides, operating mode      | Authored constraints and performer authority outrank autonomous preference     |
| RuntimeContext           | frame/resource budgets, queue pressure, capabilities, output/safety profile                  | Runtime and safety constraints are hard validation gates                       |
| VisualMemory             | immediate, track and work horizons                                                           | Bounded, versioned, semantically keyed, persistence policy explicit            |

The snapshot should contain immutable values and stable references only. It must not hold live mutable `Layer` or `Composition` instances.

### 4.2 Pipeline and contracts

Recommended pipeline:

1. Normalize the trigger, source class, time domain, confidence and freshness.
2. Capture an immutable snapshot with composition revision and target revisions.
3. Form a `VisualIntent` tied to authored intent and a specific trigger.
4. Generate a small candidate set from accepted mappings, motif grammar, scene rules and allowed strategies.
5. Include an explicit `hold` candidate before evaluation.
6. Validate candidates before ranking: schema, source freshness/confidence, safety, identity/lineage, mutation contracts, locks, performer overrides, assets, time basis and resources.
7. Evaluate using a structured vector: visual intent, identity continuity, musical relationship, perceptual hierarchy, variation fit, resource cost/efficiency and source confidence.
8. Rank according to authored priorities. Preserve per-dimension evidence; do not collapse the work into a universal scalar “visual quality” score.
9. Expose proposal/preview to the performer according to mode.
10. Commit through one accepted atomic mutation boundary after revision, lock, override and safety rechecks.
11. Append an explainable decision record and update bounded memory only after a successful decision transition.

Suggested contracts are `VisualIntent`, `DirectorCandidate`, `CandidateValidationResult`, `CandidateEvaluation` and `DirectorDecision`. Each should be versioned and serialize deterministically. The isolated prototype in this branch intentionally defines provisional equivalents without importing app modules.

### 4.3 Candidate lifecycle

Use explicit states:

- `proposed`: detached and validated candidate exists; live state is unchanged.
- `previewed`: candidate has been auditioned without committing.
- `accepted`: performer or an explicitly authorized operating policy accepts it.
- `rejected`: terminal, no mutation and no memory update that implies acceptance.
- `committed`: atomic mutation completed and receipt recorded.
- `undone`: inverse transaction succeeded against the expected committed revision.
- `expired`: source revision, target identity, lock/override state or validity window changed before commit.

A rejection or preview must never partially mutate composition. Undo must refuse to overwrite later performer edits; a conflict is reported rather than force-restored.

### 4.4 Ranking and hold semantics

Hard constraints are filters, not soft score penalties. After validation, keep a multi-dimensional evaluation vector and apply authored priority/constraints to compare candidates. A candidate with attractive variation but invalid safety or lock status is never scoreable.

Hold is always a valid candidate. It can win because the source is weak/stale, a performer owns a parameter, the composition already expresses the intent, the density/attention target is already satisfied, a transition is premature, or no candidate improves the authored relationship. Its explanation must name the actual condition, not generate a generic after-the-fact sentence.

### 4.5 Determinism and provenance

Derive independent random streams from an explicitly recorded seed plus stable trigger/object/mapping identities and generator version. Never use Python's process-randomized `hash()` for replay seeds. Adding an unrelated generator must not perturb an existing motif's stream.

A decision receipt should retain: trigger ID and reason; source class/confidence/freshness; time domain and musical position; intent and mapping/score IDs; candidate summaries and validation reasons; selected action; seed and generator version; object/scene/motif IDs; parameter diffs; performer mode/override/lock state; runtime estimates; and before/after revision plus undo/replay payload.

### 4.6 Memory horizons

- Immediate: current phrase, active gestures, pending transitions, recent accents/omissions and temporary overrides.
- Track: motif appearances/returns, transformations, scene history, density/attention arcs and accepted/rejected proposals.
- Work: VisualBrief/identity, preferred and forbidden materials, authored relationships, recurring scene structures and cross-track continuity.

Memory updates are transactional with the decision journal. Pruning must never silently remove authored identity or lineage needed to interpret a return. Define a bounded history policy and explicit persistence schema before adding storage.

### 4.7 Operating modes and authority

- Manual: no autonomous mutations; inspection and explicit performer actions only.
- Assisted: generate/preview proposals; performer accepts or rejects.
- Hybrid: automatic commitment only for pre-authorized low-risk strategies and targets not locked or overridden; other proposals require performer acceptance.
- Automatic: operate within authored limits, while retaining immediate hold/freeze/lock/override and safe-release authority.

The mode cannot weaken safety or lock authority. A parameter under active performer override is not eligible for automatic reclaim. Freeze/hold suspends planning or commitment at the declared scope; it does not destroy authored score state.

## 5. Known integration gaps and non-goals for this branch

| Gap                                                                | Why it blocks C4                                                                          | Owner                                |
| ------------------------------------------------------------------ | ----------------------------------------------------------------------------------------- | ------------------------------------ |
| C1.6/C1.7 operations and artist workflow not accepted              | C4 needs stable motif/gesture/lineage operations and their persistence/rollback contracts | M7-C1                                |
| Perceptual estimate/context absent                                 | Candidate scoring would otherwise invent its own density/salience semantics               | M7-C2                                |
| Music/observation/mapping/score contracts absent                   | Candidate trigger, source authority, confidence and time would be ambiguous               | M7-C3                                |
| General atomic multi-target commit/undo contract absent on C4 base | A candidate cannot safely update several live objects via a loop of single-layer commits  | C0/C1 integration boundary           |
| No decision memory ownership/persistence contract                  | Work/track history could diverge from project, scene and set restore                      | M7-C4, after C1–C3                   |
| Existing runtime services own timing and overrides                 | Another clock or authority store would create conflicts                                   | Application/performance architecture |

This branch must not change `core/application.py`, `core/automation.py`, `core/generative_director.py`, `core/visual_model.py`, `core/layer_manager.py`, `core/visual_mutation_adapter.py`, renderers, shaders or project persistence as part of the pre-gate work.

## 6. Detached prototype scope

`prototypes/m7_c4_detached/` is an intentionally isolated experiment. It demonstrates:

- immutable planning input and a CPU-only candidate set;
- deterministic candidate IDs/seeds;
- mandatory hold candidate;
- validation before evaluation;
- multi-dimensional score vectors;
- explicit proposal/preview/accept/reject/commit/undo transitions;
- commit-time revision, lock and override rechecks;
- all-or-nothing behaviour for a multi-target sandbox operation;
- undo conflict protection.

It imports no AVTranslator application modules and is not imported by production code. Its simplified `activity` field and heuristic scores are test fixtures, not accepted C2 perceptual metrics or C3 music semantics. Its sandbox is not the real `Composition`; no result from it may be described as production integration.

## 7. Acceptance plan once dependencies are accepted

The first integrated vertical slice should use Anchor and FragmentField:

1. **Stable anchor:** the Anchor's stable VisualObject identity and authored motif remain intact across the phrase sequence.
2. **Phrase-level return:** FragmentField returns at an authored phrase/motif event with lineage-preserving, seeded variation.
3. **Deliberate omission:** the breakdown omits a secondary component while preserving the visual proposition and enough history to explain the omission.
4. **Perceptual-density decision:** C2 metrics and authored targets justify subtraction, continuation or hold; density must not be inferred from signal amplitude alone.
5. **Explainable hold:** provide a case where hold wins and explain whether the cause was weak evidence, an active override, an already-satisfied perceptual target or an authored rest.
6. **Deterministic replay:** same accepted snapshot, score, seed and generator versions reproduce candidate set, selected action and provenance.
7. **Lock/override precedence:** a lock or late manual override introduced after proposal invalidates the affected candidate at commit; no partial commit occurs.
8. **Persistence:** immediate/track/work memory and decision receipts survive the agreed project/set/scene round trips without serializing runtime handles.
9. **Fallback:** injected planner/validation/persistence failure retains the last valid composition and reports a structured failure.
10. **Runtime ownership:** verify no new GPU context, renderer, audio listener, transport, timer or private clock is introduced.
11. **Artistic evaluation:** rehearse omissions, returns and stillness on representative IDM material; technical pass/fail alone is insufficient.

## 8. Gate ledger

| Dependency                           | Evidence inspected                                                      | Status for C4                                       |
| ------------------------------------ | ----------------------------------------------------------------------- | --------------------------------------------------- |
| C1.1–C1.5 models/variation           | Existing main implementation and C1 branch changes                      | Partial foundation; not sufficient                  |
| C1.6 lineage-preserving operations   | Work-in-progress service exists on C1 branch; C1 checklist remains open | **Blocked**                                         |
| C1.7 workflow/acceptance             | Checklist remains open                                                  | **Blocked**                                         |
| C2 perceptual contracts and metrics  | Latest M7 acceptance checklist unchecked; no accepted contract found    | **Blocked**                                         |
| C3 music/observation/score contracts | Latest M7 acceptance checklist unchecked; C3 branch at main             | **Blocked**                                         |
| Evolution Strategy                   | Read from C1 work branch; absent from this branch's base                | Read-only reference; do not cherry-pick prematurely |

**Gate decision:** architecture audit and detached prototype are permitted; full AV Maestro implementation and production integration are not authorized until C1, C2 and C3 acceptance is recorded.

## 9. Live dependency refresh — 7 December 2026

The work branches changed during the audit session. This section supersedes the earlier first-pass branch snapshot where they differ.

### 9.1 C1 is substantially implemented, but acceptance remains open

The current inspected `feature/m7-c1-motif-grammar-visual-memory` head is `bfde6a9fbad5c0908da6f29d70ab7b01262ecf72`, 37 commits ahead of `main`.

The updated `docs/M7.md` checks off the implementation portions of C1.6 and most of C1.7:

- duplicate, fracture, assemble and motif-return operations;
- detached candidate staging and bounded batch insertion;
- source Layer/object ID, revision and lock revalidation;
- lineage/provenance, deterministic order and persistence tests;
- Visual Grammar dock, one-shot audition and performer controls;
- routing motif-entry/reveal through the existing PerformanceTimeline;
- Anchor / FragmentField example and related regression coverage.

However, C1.6 still requires executing the focused tests, Ruff and Windows Quality workflow; C1.7 still requires executing the example/focused tests in the application environment and validating projector/target-GPU rendering, long-session stability and venue safety. Those are acceptance items, not optional post-merge polish.

The latest inspected C1 Quality workflow run (`47739574013`) completed with **failure** during the formatting/lint step; compile completed, but regression/unit tests and typography proof steps were skipped. The reported lint failure included import ordering, unused imports and line-length errors. This is not a passing acceptance run.

Therefore C1 remains a dependency in progress despite the extensive implementation now present. Do not cherry-pick it into C4 until the branch owner records the missing quality and hardware evidence and the C1 acceptance decision.

### 9.2 C2 remains unaccepted

No `m7-c2` branch was returned by the refreshed branch search. The latest inspected C1 M7 checklist still has all six C2 acceptance items unchecked: versioned contract, bounded metrics, authorable perceptual targets, candidate-scoring integration, deliberate hold/subtraction evidence, and lock/override/safety precedence.

C4 must continue to treat current `VisualActivity` as a composition-only activity estimate, not as an accepted PerceptualContext.

### 9.3 C3 has a substantial implementation branch, but not an acceptance record

The current inspected `m7-c3-music-intelligence-visual-score-inputs` head is `341c9872f0da0c6e7a4f88298133b0b8eeec83e1`, 17 commits ahead of `main`. It adds `core/music_intelligence.py`, Application integration, OSC and timeline routes, UI, and a focused test module with 17 test functions.

The branch contains useful provisional interfaces:

- `MusicEvent`: source class/ID, event kind, payload, clock domain, musical/performance time, freshness, confidence, provenance and replay/duplicate policies;
- `OfflineHypothesis`: separate editable inference with evidence/provenance and explicit acceptance before promotion;
- `MappingRule`: event/audio sources, target kind, units/ranges, mode, clock domain, latency, smoothing, priority, conflict and safety bounds;
- `AudioObservation`: live feature values, source ID, monotonic timestamp and freshness;
- `VisualScore`: bounded collections of events, mapping rules and hypotheses.

This is useful C3 work, but the refreshed C3 branch's `docs/M7.md` does not yet contain the 7 December evolution-strategy C3 acceptance checklist, and no CI workflow/status evidence was returned for the inspected C3 head. Do not describe its code/tests as accepted contracts.

### 9.4 Specific C3-to-C4 contract gaps to resolve upstream

1. **Audio observation confidence and analysis window:** `AudioObservation` currently stores source ID, monotonic timestamp, normalized feature values and freshness; it has no analysis-window definition, confidence, feature-level provenance or calibration metadata. C4 cannot construct a faithful `AudioObservationContext` from it yet.
2. **Synthetic confidence inflation:** `apply_audio_mappings()` currently wraps audio-derived mapping results in a synthetic `MusicEvent` with `confidence=1.0`. C4 must not interpret this as measured audio confidence. The synthetic event also labels the payload feature as `audio.rms` even when other feature IDs drove a mapping, which weakens feature-level provenance.
3. **Mapping policy completeness:** the current `MappingRule` includes source/target, units, bounds, latency, smoothing, priority, conflict and safety ranges, but the inspected model does not expose the strategy-required seed policy or an explicit missing/stale-data policy. These must be resolved by C3 rather than guessed by C4.
4. **VisualCue contract:** the inspected C3 module defines `MusicEvent`, `OfflineHypothesis`, `MappingRule`, `MusicMappingResult`, `AudioObservation` and `VisualScore`; no separate `VisualCue` model is present. The meaning and persistence of score-cue targets should be explicitly accepted.
5. **Replay naming:** `can_execute_event()` and its tests currently allow the `once` policy to execute twice before refusing a third execution. Confirm whether this means “one original plus one replay” and rename/document it, or change semantics before C4 stores replay policy in decision memory.
6. **Performance-seconds scheduling:** the inspected Application path stores `performance_seconds` events for offline review because the existing live timeline is bar/beat based. C4 must not imply those events are already live-scheduled.
7. **Acceptance evidence:** the 17 C3 test functions are coverage definitions, not evidence of a passing branch CI run, Windows regression result, protocol compatibility run or completed acceptance review.

These items are dependency questions, not C4-owned patches. C4 must consume the accepted C3 resolution and preserve the source/time/confidence distinctions. It must not shadow or repair C3 contracts locally.

### 9.5 Updated gate decision

| Dependency | Latest inspected state                                                                                                                                | C4 gate                     |
| ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------- |
| C1.6/C1.7  | Extensive implementation and fixture work; execution/Quality/hardware acceptance remains open; latest Quality run failed lint                         | **Blocked**                 |
| C2         | No branch found; acceptance checklist remains unchecked                                                                                               | **Blocked**                 |
| C3         | 17-commit implementation branch and 17 test functions; contract checklist/CI acceptance not recorded; AudioObservation and mapping policy gaps remain | **Blocked**                 |
| C4         | Audit, draft contract and detached prototype only                                                                                                     | **Pre-gate work permitted** |

No production C4 implementation is authorized by the existence of C1/C3 branches or their partial implementation. Re-evaluate only when the upstream owners record accepted contracts and passing evidence.

## 10. Detached prototype extension — memory and replay identity

The pre-gate sandbox now also contains `prototypes/m7_c4_detached/memory.py`, a separate CPU-only three-horizon memory model. It records stable semantic references at the immediate (work/track/phrase), track and work scopes. Each record carries decision/snapshot/intent IDs, trigger, selected action/reason, affected object IDs, candidate seed, generator version and replay fingerprint.

Memory updates require a `CandidateSession` in `committed` state whose candidate matches the selected decision and whose complete snapshot fingerprint matches the supplied immutable snapshot. Preview, rejection and uncommitted proposal states do not create accepted composition memory. Entry IDs are deterministic; duplicate decision recording is idempotent; each horizon has an independent deterministic FIFO bound; schema-versioned dictionary serialization is round-tripped in tests. The package has no file persistence, database, UI, clock, transport, renderer, GPU or application dependency.

The prototype's fingerprint now includes all authored VisualIntent values and operating mode, not merely the intent ID, so reusing an intent ID while changing its targets does not make two different planning states appear identical. Candidate seed receipts now store the exact per-target PRNG seed used to produce a candidate, rather than a trigger-wide or post-hoc seed. Undo checks late lock and manual-override ownership in addition to revision/value conflicts.

The detached test suite currently reports 39 passing tests after `compileall`. These remain sandbox unit tests only. They are not C1/C2/C3 acceptance evidence and do not establish production memory persistence or atomic mutation behaviour.

## 11. Commit + memory failure rehearsal

The detached prototype now includes `commit_with_memory()` in `prototypes/m7_c4_detached/memory.py`. It snapshots the sandbox object set/revision and all three memory horizons, invokes the accepted candidate-session transition, and records the matching decision at immediate/track/work horizons. If commit validation or any memory append fails, it restores the sandbox object values and revision, restores all memory lists, expires the candidate session, and returns a structured failure report with `retain_last_valid_composition`.

The test suite injects a failure after one memory horizon has been appended and verifies that neither composition nor any horizon remains partially updated. A separate test makes a target locked after acceptance and verifies the commit gate retains the prior state and returns the structured fallback report.

This transaction coordinator is only a synthetic in-memory rehearsal. It does not provide persistence atomicity, crash recovery, filesystem/database journaling, Qt/Application mutation integration or general transaction semantics for real Composition/Layer objects. The existing production C0 mutation boundary remains a prerequisite design gap.

## 12. Latest prerequisite refresh — 7 December 2026, 05:xx local audit

This section supersedes the earlier C1/C3 branch-head and workflow observations in §9 where they differ.

### 12.1 C1 software quality has now passed on the current work branch

The inspected C1 head is now `4876ac9d43915d79c5dce70cd85c884040cd45e6`, 74 commits ahead of `main`. Its updated `docs/M7.md` marks the C1.6 and C1.7 implementation, test execution, Ruff and Windows Quality items complete. The documented Windows Quality run #857 passed 112 tests and the Japanese UI typography proof.

More importantly, a Quality run was also found for the inspected current head itself: run `47741601327`, conclusion **success**. All steps reported success, including compile, formatting/lint, unit/regression tests and typography rendering/upload.

The remaining C1 acceptance item is target-GPU/projector rendering, long-session stability and venue safety on target hardware. Therefore the C1 software contracts and automated integration evidence are now substantially in place; do not describe the earlier lint failure as current. However, C1 has not been treated as fully accepted by this C4 audit while its explicit hardware/venue acceptance item remains open and no final C1 acceptance decision is recorded.

### 12.2 C2 remains the hard blocker

The latest C1 M7 checklist still has all six C2 items unchecked: versioned perceptual contract, bounded metrics, authorable density/attention targets, candidate-scoring integration, deliberate hold/subtraction evidence, and safety/lock/override precedence. No C2 branch was returned by the latest branch search. C4 may not invent substitute perceptual semantics.

### 12.3 C3 has a current contract document, but acceptance remains open

The current C3 head is now `2c901945aba8c241df9820b5b982b14919661d43`, 60 commits ahead of `main`. The branch now includes `docs/M7_C3_MUSIC_INTELLIGENCE.md`, which explicitly labels the branch an implementation foundation and says acceptance remains open pending Windows Quality and representative rehearsal evaluation. The Quality run for this current head, `47741748561`, was **in progress** at the time of this refresh; it is not a passing result.

The new C3 document resolves one concern from §9 by explicitly defining replay policy `once` as initial execution plus one replay. That is now documented semantics, not an unresolved naming question. It also explicitly states that `performance_seconds` events are stored for offline review and are not live-dispatched because the existing timeline is bar/beat based. C4 must preserve this limitation and must not add a second seconds scheduler.

The following interface concerns remain visible in the current C3 implementation and matter directly to the proposed C4 snapshot:

- `AudioObservation` still contains source ID, monotonic timestamp, normalized feature values and freshness only; it does not carry analysis-window definition, confidence, feature-level evidence or calibration metadata.
- `apply_audio_mappings()` still creates a synthetic `MusicEvent` with confidence `1.0` and labels the synthetic payload feature ID as `audio.rms`, even when another observation feature drove a mapping. C4 must not mistake this synthetic semantic wrapper for measured confidence or provenance.
- `MappingRule` adds a minimum-confidence threshold and inferred-event opt-in, but the inspected model still has no explicit seed policy or configurable missing/stale-data policy. Missing features are skipped and stale observations return no mappings; those are implementation defaults, not a declared per-rule policy.
- The required `VisualCue` / score-cue meaning remains an interface question: C3 has a `score_cue` target kind and publishes `music.score.cue`, but the inspected module does not define a separate typed `VisualCue` record. C4 must consume whichever C3 contract is formally accepted rather than inventing a parallel type.

C3's own verification document also leaves full SONATA producer/rehearsal validation and representative-IDM corpus evaluation outstanding. The C3 Quality workflow must be checked again after completion, but a green test run alone does not replace those creative/rehearsal acceptance items.

### 12.4 Gate decision after refresh

| Dependency | Current evidence                                                                                                                                             | C4 gate                                                                                                    |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| C1         | 74 commits ahead; current-head Quality passed all workflow steps; C1.6/C1.7 software checks complete                                                         | Software contracts appear ready for formal owner acceptance; target-hardware/venue acceptance remains open |
| C2         | No branch; all six acceptance checks remain unchecked                                                                                                        | **Blocked**                                                                                                |
| C3         | 60 commits ahead; dedicated contract doc; current-head Quality still in progress; rehearsal/corpus acceptance open; audio/mapping interface questions remain | **Blocked**                                                                                                |
| C4         | Audit, provisional contract draft and detached CPU-only prototype                                                                                            | Pre-gate work only                                                                                         |

**Final gate remains closed.** Even if C1 is formally accepted after hardware review, both C2 and C3 still require accepted contracts and evidence before production AV Maestro implementation may start.

## 13. Seven-context snapshot prototype

The detached folder now also contains `context_model.py`, a renderer-independent immutable schema experiment. It defines:

- `MusicalContext`: source class/ID, clock domain, musical position, section/phrase/motif references, confidence and provenance.
- `AudioObservationContext`: source, analysis window, capture time, age/freshness, overall confidence and per-feature measurements with units/confidence/evidence references.
- `VisualCompositionContext`: scene/composition revision, stable object/layer pairs, object revisions, roles, motif/gesture/pattern references, lineage parent IDs and bounded recent-history/transition references.
- `PerceptualContext`: bounded metric estimates with method, unit, confidence, age/freshness and resolution.
- `ArtistIntentContext`: brief/identity/score revisions, operating mode, locks, scoped overrides, freeze scopes, allowed strategies and stochastic permission.
- `RuntimeContext`: frame/planning budgets, CPU/GPU/memory pressure estimates, output/safety profile references, capabilities and candidate bound.
- `RendererIndependentPlanningSnapshot`: work/track/trigger identity, composition revision, capture timestamp, seed and all contexts.

The model is immutable and computes a deterministic content fingerprint. It has no Application, Qt, renderer, GL, timer, scheduler, transport or networking imports. Its audio/perceptual fields intentionally exceed the current C3/C2 code contracts where needed; this is a proposal fixture, not an adapter or claim that those upstream types already supply the fields. In particular, do not map the current C3 AudioObservation to this richer C4 record until C3 accepts analysis-window, confidence and provenance semantics.

The complete detached suite now reports **50 passing tests** with `compileall` successful. These include eleven tests for full-context serialization/fingerprinting, freshness, identity/lineage, artist authority, runtime bounds and dependency isolation. This remains detached test evidence only.

The seven-context prototype was completed by adding `VisualMemoryContext` to the immutable planning snapshot. The snapshot now carries bounded references to immediate/phrase, track and work entries plus recent decision IDs and per-horizon capacities; it does not embed the mutable memory store. Its tests validate the horizon keys, references and capacity rules. The complete detached suite now reports **52 passing tests** with `compileall` successful in the local prototype workspace. GitHub Windows Quality is separately used to validate the committed branch contents.

## 14. Windows Quality findings and rehearsal plan

### C4 branch workflow #47742266542

A Windows Server / Python 3.12 Quality run was observed on an earlier C4 branch revision, before the final VisualMemoryContext and acceptance-rehearsal additions. On that run:

- package/development dependency installation passed;
- `compileall` passed;
- Ruff passed;
- `pytest -q` reported **127 passed, 1 failed**;
- Japanese font/typography proof steps were skipped because pytest failed.

The single failure was `tests/test_visual_variation.py::test_variation_rules_require_explicit_typed_bounds_or_choices`: its regex expects the phrase `requires integer bounds`, but the current exception text is `Integer variation rules require integer bounds.` The test module and implementation files have identical Git blob SHAs on `main` and this C4 branch (`2ad6676c...` and `68f9027c...` respectively). This establishes that the failing mismatch is inherited unchanged from the base branch, not introduced by C4.

C4 has not received a passing Windows Quality run for the final branch head. The local detached prototype workspace reports **52 passing tests** and successful `compileall`, but this is separate from the Windows workflow and the local prototype copy is not being presented as proof of the entire repository's current-head Windows acceptance. Keep the failure visible; do not alter `core/visual_variation.py` or its tests from this gated C4 branch.

### C3 current-head Quality workflow

The current C3 run `47741748561` has completed with **failure** at Ruff. It reports one import-order issue in `tests/test_music_intelligence.py` (the `core.performance_transport` import should precede `core.project_manager`). Compile passed; regression tests and typography steps were skipped. That branch therefore remains unaccepted.

### Dedicated artistic rehearsal plan

`docs/M7_C4_ACCEPTANCE_REHEARSAL.md` now defines the first production rehearsal once the gates open. It covers the Anchor/FragmentField fixture, authored phrase-level return, breakdown omission, C2-driven perceptual-density choice, two explainable hold cases, performer agency/late override, deterministic replay, persistence/failure fallback, hard runtime/safety invariants, artistic review and a required evidence/sign-off bundle.

This plan is not current test evidence. The existing `test_anchor_fragmentfield_scenario.py` remains a synthetic detached candidate-generation exercise and must not be described as the real application Anchor/FragmentField demonstration.

## 15. Performer authority policy prototype

The detached package now contains `agency.py`, which evaluates an already-generated candidate against the immutable seven-context snapshot and its validation result. It does not store override state or schedule work. Its explicit policy rules are:

- Manual: the detached planner produces hold only; no automatic commit.
- Assisted: valid proposals require explicit performer acceptance.
- Hybrid: automatic commit is permitted only for a strategy explicitly listed in the pre-authorized hybrid strategy set; other valid proposals require performer acceptance.
- Automatic: a validated authored/allowed strategy may be committed, but safety, stale revision, absent target, lock, freeze and override checks remain hard blockers.
- Holds are no-mutation outcomes and are never automatic parameter commits.
- Override release requires performer confirmation, a new planning snapshot and a new restoration proposal; the release decision itself never restores or reclaims a value.

The policy checks global/work/track/scene/phrase/object/parameter freeze scopes and object/parameter/scene/work/track/phrase locks. Parameter overrides are scoped by object and parameter, including wildcard parameter ownership. A static import-boundary test keeps this module free of Application, renderer, clock/scheduler and network dependencies.

The complete local detached suite now reports **64 passing tests** with `compileall` successful. This verifies only the sandbox model, not the application's current AutomationDirector override semantics or C1/C2/C3 acceptance. Production authority remains with the existing owners until an explicit accepted integration contract moves a responsibility.

## 16. Stochastic variation authorization

The detached planning model now distinguishes a reproducible random seed from permission to use stochastic variation. `PlanningSnapshot.stochastic_variation_allowed` controls whether target-specific seeded jitter may be generated; without permission the generator uses no stochastic jitter. A `DirectorCandidate` records whether it used stochastic variation; candidate validation rejects that flag if the snapshot does not permit it. The separate agency policy rechecks the full ArtistIntentContext permission before any commit authorization.

The selected decision records `stochastic_variation_used`, and the memory schema has been advanced to version 2 so committed decision history retains that fact. Regression tests cover generation without permission, validation rejection, agency rejection even when a candidate is tampered to claim stochastic use, and memory round-trip. The confirmed local suite now reports **98 passing detached tests** with `compileall` successful. Ruff was unavailable in the local prototype environment. This remains a synthetic prototype policy; the accepted VisualBrief/performer policy and production UI must be supplied by the upstream C1/C2/C3 integration contracts.

## 17. Planning failure and purity guard

The detached sandbox now includes `failure.py`. Its `plan_with_fallback()` captures a value-only fingerprint of the retained sandbox composition, rejects a stale snapshot before invoking the planner, catches planning exceptions and checks that the planner did not write to the retained composition. If an exception or purity violation occurs, it restores the prior object values and revision and returns a `PlanningFailureReport` with the failed stage, error type, bounded message, retained revision/fingerprint and `retain_last_valid_composition` fallback action.

This guard introduces no timer or new clock; it does not measure wall time. Candidate/object/history limits bound the synthetic work. Production planning-time budgets must use the Application's existing scheduling/performance owner. The current detached workspace rerun, including the planning-fallback and trigger-classifier modules, reports **98 passing tests** and successful `compileall`. It is not a current-head Windows Quality pass. Ruff was not installed in the local prototype environment.

## 18. Event-driven planning trigger boundary

The detached prototype now includes `planning_triggers.py`, a pure classifier for externally delivered events. It permits accepted authored/structured section, phrase, motif and score-cue events; composition revisions; performer agency actions; accepted C2 perceptual threshold/invalidation events; safety/capability/resource-band changes; and a bounded planning opportunity explicitly delivered by the existing Application scheduler.

It deliberately ignores raw audio frames, render frames, unaccepted inferred music hypotheses, invalid/duplicate events and non-semantic notifications. The module creates no queue, timer, clock, transport or scheduler. It consumes an externally supplied sequence/owner and returns a `PlanningOpportunity`; the existing Application timeline/scheduler remains the only future scheduling owner.

The complete detached local rerun now reports **98 passed** with `compileall` successful. This verification covers only the isolated Python sandbox, not live event delivery or accepted C2/C3 semantics.
