# Agent Prompt — M7-C1 Close-out: Motif Grammar and Visual Memory Operations

## Mission

Finish M7-C1 in eli_lab AVTranslator. Establish an authored motif workflow with lineage-preserving operations, deterministic variation and safe integration into the composition/operator lifecycle.

## Governing reading

Read Volume 11 in full, then docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md, docs/M7.md, docs/ARCHITECTURE.md and docs/PROJECT_FORMAT.md.

## Verify before implementing

C1.1 motif registry, C1.2 invariants/variation contracts, C1.3 explicit VisualObject-to-VisualMotif binding, C1.4 MotionGesture/VisualPattern contracts and C1.5 seeded variation have implementation/acceptance entries. Verify source, tests and branch history. Do not recreate completed work.

## Remaining scope

### C1.6 — lineage-preserving operations

Implement or complete explicit operations for:

- duplicate: create a new VisualObject realization while preserving declared motif identity and recording source provenance;
- fracture: create bounded child objects/representations with deterministic ordering and parent lineage;
- assemble: create a resulting object from declared sources and record the transformation relation;
- motif return: instantiate a known motif with identity invariants preserved and an explicitly permitted seeded variation.

Each operation must use detached candidates, validate all constraints, then commit atomically through the existing LayerManager/Composition boundary. Define behaviour for locked, missing, removed or unresolved source objects. Never silently assign motif membership.

### C1.7 — integration and acceptance

Make motif, gesture and pattern data inspectable and usable by an artist. Provide a minimal audition/inspection workflow, performer controls for hold/freeze/enable, safe cancellation/restoration, persistence through project/set/embedded-scene lifecycle and a reproducible example.

Do not add an autonomous second timeline. Reuse PerformanceTimeline and existing clock/event contracts. New execution semantics need declared time basis, scheduling policy, pause/rewind behaviour, queue bound and failure path.

## Required demonstration

Use two motifs: a stable Anchor and a mutable FragmentField.

1. Author both motifs and bind separate VisualObjects.
2. Define bounded gestures and a pattern with explicit time basis.
3. Trigger an authored motif-entry event.
4. Preserve the Anchor while fragments disperse.
5. Conceal/reduce fragments during a breakdown.
6. Return the same visual motif with a new seeded arrangement.
7. Lock an object and prove automation cannot mutate it.
8. Replay the same input sequence and confirm the same variation.

## Non-negotiable constraints

Layer remains the renderable unit. VisualObject remains one-to-one with its current Layer association. VisualMotif is composition-owned and may have multiple VisualObject realizations. Keep the ontology free of Qt/OpenGL/GPU resources. Keep preview/projector histories independent. Preserve old .eliav/.eliset compatibility. Use existing mutation contracts, lock checks and explicit source-replacement intent. Bound registries and operation sizes. Review flashing, high motion and dense patterns for safety.

## Tests and acceptance

Test identity, lineage, invariant preservation, deterministic seeds, missing/locked inputs, rollback, save/load, ordering, cancellation and timeline pause/rewind. Run Windows Quality where available. Separate automated-test results from target-GPU/projector validation.

Do not mark C1 complete until the example workflow and acceptance evidence are recorded in docs/M7.md.
