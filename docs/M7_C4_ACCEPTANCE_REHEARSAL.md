# M7-C4 Acceptance Rehearsal — Anchor / FragmentField

**Status:** Pre-implementation test plan; not evidence of production acceptance  
**Branch:** `feature/m7-c4-av-maestro-director-memory`  
**Gate:** Do not execute against the live AVTranslator application until C1, C2 and C3 are formally accepted. The current evidence/status register is [M7 C1–C3 Acceptance Ledger and C4 Production Gate](M7_C1_C2_C3_ACCEPTANCE_AND_C4_GATE_LEDGER.md); its current decision is CLOSED.

This document defines the first integrated C4 artistic acceptance rehearsal. It is deliberately separate from the current synthetic prototype tests. It describes what a production implementation must prove after the upstream contracts are stable.

## 1. Purpose

The rehearsal should establish that AV Maestro behaves like a composition-aware visual director, not a beat-reactive parameter randomizer or an autonomous effect catalogue.

The test composition uses two authored visual propositions:

- **Anchor:** a stable primary motif/object whose identity persists as the compositional reference.
- **FragmentField:** a secondary visual field that can return, fracture or be deliberately omitted while preserving its authored motif identity and lineage.

The musical score must define the phrase/section events. The perceptual service must supply versioned estimates. The director proposes bounded operations; the accepted mutation boundary performs any commit. The renderers display the resulting composition but do not influence planner state ownership.

## 2. Preconditions and locked inputs

Before the rehearsal begins, record the exact accepted revisions for:

- C1 VisualMotif, MotionGesture, VisualPattern, lineage-preserving operation contracts and their application/artist workflow.
- C2 PerceptualEstimate/PerceptualContext, metric definitions, units, calibration/freshness rules and authorable density/attention targets.
- C3 MusicEvent, AudioObservation, MappingRule/VisualCue and VisualScore time/replay semantics.
- The atomic composition mutation/undo boundary and its project/scene/set persistence contract.
- Output safety profile, capabilities, runtime budget policy and target rendering environment.

Freeze these revisions for the rehearsal. Record application commit, project ID, VisualBrief ID/revision, VisualIdentity ID/revision, VisualScore ID/revision and all seed/generator/evaluator versions. A contract change during a run invalidates comparability.

The rehearsal must include the accepted source hierarchy: authored events first, imported structured facts next, explicitly accepted offline hypotheses after that, and low-confidence live audio as measured evidence only. Do not derive phrase or motif identity from RMS, onset or spectral features.

## 3. Fixture authoring

Create one short score with at least four distinct compositional regions:

1. **Establishment:** Anchor and FragmentField are both visible; declare their roles, motif bindings, visual identity and lineage roots.
2. **Return:** an authored phrase/motif event requests a FragmentField return. The Anchor remains compositionally stable. The return may vary only through C1-authorized fields and a recorded seed.
3. **Breakdown:** an authored score rest/omission intent removes or suppresses the secondary FragmentField contribution without destroying its registered motif or historical identity. The Anchor remains legible.
4. **Re-entry / rest:** a later authored return event requests FragmentField again; a separate rehearsal pass includes a case where the correct decision is hold.

Author a VisualBrief with:

- primary/secondary roles and the Anchor's protected identity;
- allowed FragmentField transformations and permitted stochasticity;
- an explicit breakdown omission rule;
- density/attention trajectory goals that allow both activity and negative space;
- safety, output and resource constraints;
- preferred and forbidden strategies/materials.

Record the expected phrase IDs, motif IDs, VisualObject IDs and parent/child lineage before running the planner. IDs are fixtures, not values the director may silently regenerate.

## 4. Rehearsal scenarios

### A. Phrase-level return

**Trigger:** C3-authored phrase/motif-entry event for the FragmentField return.

**Expected behaviour:**

- the snapshot records the correct score/source class, clock domain, phrase, motif and current composition revision;
- the VisualIntent references the authored FragmentField proposition and Anchor relationship;
- candidate generation is detached and bounded;
- at least one valid return candidate preserves registered motif identity and C1 lineage semantics;
- deterministic seed and exact generator version are recorded;
- the Anchor object and its protected parameters are unchanged;
- proposal/preview leaves live composition and memory untouched until acceptance/commit.

**Evidence:** snapshot, intent, ordered candidate summaries, C1 operation preview, selected seed/variation, before/after object IDs and lineage, event receipt.

### B. Deliberate breakdown omission

**Trigger:** authored breakdown/rest event.

**Expected behaviour:**

- an omission/subtraction candidate is generated only if allowed by the authored brief/score;
- Anchor remains protected and visible;
- FragmentField is omitted by a C1-supported operation, not deleted in a way that loses lineage or motif history;
- a return remains possible through the registered motif and its valid source relationship;
- the explanation states the authored rest/omission reason;
- a candidate that destroys the protected Anchor or violates lineage is invalid before evaluation.

**Evidence:** validation report for rejected destructive candidate, accepted operation/lineage receipt, before/after composition and memory references.

### C. Perceptual-density decision

**Trigger:** a phrase boundary or meaningful composition revision with fresh C2 estimates.

**Expected behaviour:**

- density, contrast, salience, motion and negative-space values cite their metric ID, method, units, confidence, freshness and resolution;
- the director distinguishes screen coverage from motion activity and audio intensity;
- the brief's target trajectory permits intentional density peaks and intentional sparse regions;
- subtraction only occurs when it improves the authored hierarchy and all hard constraints pass;
- score vectors preserve independent dimensions and evidence; there is no universal sparsity or visual-quality scalar.

**Evidence:** raw C2 metric references, candidate score vectors, evaluator version, ranking policy, rejected constraints and selected explanation.

### D. Explainable hold

Run at least two hold cases:

1. **Weak evidence:** required source or perceptual estimate is stale, ambiguous or below its declared confidence threshold.
2. **Already satisfied / performer-owned:** the visual goal is already satisfied, or a scoped lock/override/freeze makes a change impermissible.

**Expected behaviour:**

- hold is included as a valid candidate before scoring;
- the reason names the actual condition (weak evidence, already-satisfied target, authored rest, lock, freeze or active override);
- no mutation occurs and no memory entry is added as though a change was accepted;
- a later fresh trigger can create a new proposal without inheriting an expired candidate.

**Evidence:** hold candidate, validation/evaluation record, structured reason, unchanged composition revision, unchanged memory counts.

### E. Performer agency and late override

Run in assisted and hybrid modes:

- performer previews and rejects one proposal;
- performer accepts another proposal;
- a parameter is manually changed after proposal but before commit;
- a lock or freeze is applied after preview;
- an override remains active through the attempted automatic planning tick.

**Expected behaviour:** rejected/expired candidates cannot mutate; lock and override are rechecked at commit; manual ownership is never reclaimed; restoration is scoped and cannot overwrite later performer edits; rejection does not create a commit or acceptance-memory event.

### F. Deterministic replay

Re-run the same accepted snapshot, source events, authored intent, generator/evaluator versions and seeds.

**Expected behaviour:** stable candidate IDs/order, exact candidate PRNG streams, score vector/evidence, selected action, operation parameters, object IDs and lineage. If a declared stochastic choice is performer-authorized, its seed and scope are recorded and replayable.

A changed score revision, composition revision, C2 estimate, source confidence, runtime/safety profile, lock/override state or VisualBrief revision must change the snapshot fingerprint or explicitly invalidate the prior plan.

### G. Persistence and failure fallback

Round-trip project, performance set and embedded scene using the agreed serializer. Verify semantic memory references and decision receipts, while excluding runtime handles and stale monotonic timestamps.

Inject failures at:

- snapshot capture;
- candidate generation;
- validation;
- evaluation;
- commit precondition recheck;
- atomic composition commit;
- decision-journal/memory persistence;
- undo after a later performer edit.

**Expected behaviour:** a failed plan retains the last valid composition, emits a structured stage/reason/fallback report and cannot leave memory partially committed. Undo refuses to overwrite later performer edits. Test crash/restart semantics with the production journal; an in-memory compensation test is not sufficient.

## 5. Hard invariants

The rehearsal fails immediately if any of the following occurs:

- a rejected or preview-only candidate changes live composition;
- one operation partially commits a multi-object candidate;
- a lock, freeze or active manual override is bypassed;
- a musical/audio measurement is silently upgraded to authored semantic fact;
- a stale/low-confidence perceptual estimate is treated as authoritative;
- a candidate changes stable VisualObject identity or loses C1 lineage;
- deterministic replay changes under identical frozen inputs and versions;
- a remote model call, per-frame planner, second clock/timeline, audio listener, GPU context or renderer ownership is introduced;
- a planning/commit/persistence failure leaves a partially changed composition or decision memory.

## 6. Artistic evaluation

Technical correctness is necessary but not sufficient. At least two performers/artist-reviewers should evaluate:

- whether Anchor remains perceptually and compositionally meaningful;
- whether FragmentField returns with recognizable identity and purposeful variation;
- whether omission creates intentional negative space rather than a broken or empty state;
- whether the director's choices support phrase, tension, counterpoint, silence and longer-form development;
- whether hold decisions feel like intentional restraint rather than inactivity caused by a broken signal;
- whether the performer can understand, predict, accept, reject, override and safely restore every action.

Do not optimize solely for event density, novelty count, candidate score or motion amount. Record negative findings and examples where manual composition is preferable.

## 7. Required evidence bundle

Each rehearsal run should export a self-contained evidence folder or archive containing:

1. frozen version manifest and prerequisite acceptance references;
2. project/scene/set fixtures and authored VisualBrief/VisualIdentity/VisualScore;
3. source event and audio observation logs with clock domains/provenance;
4. C2 metric snapshots with units/method/confidence/freshness;
5. all VisualIntent, candidates, validation results and score vectors;
6. decision reasons, seeds, generator/evaluator versions and deterministic replay comparison;
7. mutation transaction/undo receipts and object lineage before/after;
8. memory/journal round-trip and injected-failure reports;
9. lock/override/performer interaction log;
10. rendered captures/video plus target-device diagnostics;
11. performer/artist review notes, including negative examples.

The evidence should make each decision reconstructable without a remote model service or access to mutable production state after the fact.

## 8. Sign-off

| Area                                                      | Required sign-off                       |
| --------------------------------------------------------- | --------------------------------------- |
| C1 motif identity/operations/lineage and workflow         | C1 owner                                |
| C2 perceptual metric validity, units and target authoring | C2 owner                                |
| C3 source/time/replay/mapping semantics                   | C3 owner                                |
| transaction atomicity, undo and persistence               | C0/C1 mutation-boundary owner           |
| runtime and safety profile, target hardware               | runtime/output/safety owner             |
| artistic quality and performer agency                     | AVTranslator artist/performer reviewers |
| C4 architecture, determinism and explainability           | C4 technical reviewer                   |

**Release gate:** all hard invariants pass, every owner signs off, the evidence bundle is reproducible, and the artistic review confirms that the system makes useful compositional decisions. Passing the synthetic prototype suite alone cannot satisfy this gate.

## 9. Additional stochastic and failure-boundary checks

- Repeat the fixture with stochastic variation disabled in the VisualBrief. No candidate may use seeded random jitter; any candidate marked stochastic must fail validation and agency authorization.
- Repeat with stochastic variation explicitly authorized. Record the exact per-candidate PRNG seed, generator version, authorization source and `stochastic_variation_used` bit in the decision and memory record. Replaying the same frozen inputs must reproduce the same result.
- Inject a planner exception after snapshot capture. The structured report must identify the planning stage and retain the same composition revision and object values.
- Inject a planner that attempts to mutate composition during candidate generation. The purity guard must detect the write, restore the retained state and report `retain_last_valid_composition`.
- Inject a stale composition revision before planning. The planner must not be called.
- Inject failure between composition commit and memory recording. The production atomic transaction/journal must leave neither side partially committed; the detached in-memory compensation test is not a substitute for crash-consistency evidence.

## 10. Planning trigger rehearsal

- Deliver an accepted authored section/phrase/motif event and verify one bounded planning opportunity is requested.
- Deliver an inferred/unaccepted hypothesis and verify it is ignored as an authored trigger.
- Deliver repeated duplicate event IDs and verify the source owner/classifier marks or rejects duplicates without producing repeated planning.
- Deliver raw audio-frame and render-frame notifications and verify they do not invoke planning.
- Deliver lock, override, freeze, proposal accept/reject and safety/capability changes; verify each produces only the appropriate state-change planning opportunity.
- Deliver a bounded planning tick with owner `application_scheduler`; reject any tick claiming ownership by AV Maestro or a private timer.
- Verify event sequence/validity is provided by the accepted upstream owner; C4 does not create a parallel event queue, transport clock or scheduler.
