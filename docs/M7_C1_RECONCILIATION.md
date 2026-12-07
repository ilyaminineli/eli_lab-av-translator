# M7-C1 Conflict-Reviewed Reconciliation

Status: C1 hardening selectively integrated into `feature/avtranslator-evolution`; focused Windows C1 acceptance passed. Target-GPU/projector and sustained-rehearsal validation remain deferred to M7-H.

## Branches reviewed

| Role                   | Ref / commit                                                                                                        | Decision                                                                |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Integration spine      | `feature/avtranslator-evolution`, advanced through `f322e257e8f2890771f9e199af0cba4ab526b43e` during reconciliation | Preserve the cumulative C1/C2/C3 work; selectively apply only C1 deltas |
| Isolated C1 workstream | `feature/m7-c1-motif-grammar-visual-memory` at `2eec32abf5e1a9f140e213d0c053afa6507b256e`                           | Selectively port contracts and hardening; do not wholesale merge        |

The reconciliation work was completed on `feature/m7-c1-conflict-reconciliation` at `46afdf3d011cfe58f9918f1769907e039b58b74f`. Its six C1 source/test files were then selectively integrated into `feature/avtranslator-evolution` in commits `b3e925e`, `d11c5fe`, `03589eb`, `eb57772`, `c72a0f6` and `cb34354`. The independent C1 source branch remains unchanged.

## Decision record

### Keep the evolution branch as the canonical C1 implementation

The evolution branch already contains a more integrated C1 architecture:

- `VisualOperationEngine` works directly with the composition-owned Layer/VisualObject registry, commits bounded operation batches using `Composition.add_layers_atomic()`, and returns a `VisualOperationReceipt`.
- Duplicate, fracture, assembly and motif return are exercised by tests covering mutation contracts, explicit motif membership, one-to-one associations, overlay-runtime refusal and project/set/embedded-scene persistence.
- Assembly creates a coordinated, non-destructive set of new realizations while preserving every source. It does not invent an aggregate render-layer/group type. If all inputs already share the same explicit motif binding, that binding may be retained; mixed or unbound inputs do not gain a motif by similarity.
- `build_visual_pattern_audition()` plans one-shot authored bar/beat cues for the existing `PerformanceTimeline`. The Application owns event execution and cancellation. Cancellation removes unplayed cues and restores only layers that still have the audition's last values and are not locked.
- The existing Visual Grammar dock exposes object, motif, gesture and pattern inspection, role editing, duplicate/fracture/assemble, bind/unbind, seeded return, audition scheduling and cancellation. It is already integrated with application-level runtime services.

These contracts are already used alongside the newer M7-C2 and M7-C3 work on the evolution branch, so they remain the compatibility spine.

### Selectively port from the isolated C1 branch

1. **Canonical transformation provenance.** Add `VisualLineage.transformation` with the values `duplicate`, `fracture`, `assemble` and `motif_return`. Preserve the existing `origin` label for compatibility.
2. **Operation parameters.** Add a bounded scalar `operation_parameters` map to VisualLineage. Record duplicate offsets, fracture child index/count and authored transform parameters, assembly placement/source position, and motif-return seed salt/rule count. Existing VisualObject variation ID, seed, pattern ID and realization parameters remain canonical for variation state; they are not duplicated into a second variation record.
3. **Source snapshot at staging.** Capture each source Layer ID, VisualObject ID and revision before detached candidate construction. Revalidate existence, one-to-one association, lock state and revision immediately before the atomic Composition commit. A stale, removed, replaced or newly locked source fails without inserting any candidate.
4. **Bounded one-shot performer motion.** The existing timeline audition planner now limits each authored translation step to 0.25 normalized units per axis and each rotation step to 180 degrees. Opacity remains bounded to [0, 1]. Unsupported gesture kinds remain inspectable markers; there is no autonomous pattern scheduler.

### Deliberately not ported

- The isolated `VisualCompositionOperations` / `VisualOperationResult` API is not copied. It duplicates `VisualOperationEngine` with a different public interface and different assembly semantics.
- The isolated `VisualPatternAuditionService` is not copied. It applies a separate immediate manual gesture path and a second enable/hold/freeze state model, while the canonical implementation already schedules cues through PerformanceTimeline and owns cancellation in Application.
- The isolated simplified `ui/visual_grammar_panel.py` is not copied over the more complete evolution-branch dock.
- The isolated Anchor / FragmentField example is not copied as a second parallel acceptance fixture. The evolution-branch Anchor / FragmentField test remains canonical; its existing sequence will be supplemented with reconciliation-specific provenance and transaction assertions.

### Semantics retained

| Concern               | Canonical decision                                                                           |
| --------------------- | -------------------------------------------------------------------------------------------- |
| Layer/object identity | One renderable Layer per VisualObject; no parallel identity registry                         |
| Batch commit          | Detached candidates, then one Composition atomic insertion                                   |
| Fracture              | Up to 16 renderer-independent spatial child realizations; not pixel/mesh fracture            |
| Assembly              | Non-destructive coordinated child realizations; never destructive source merging             |
| Motif membership      | Preserve only an existing shared explicit binding or an explicitly selected registered motif |
| Seeded variation      | Existing C1.5 variation engine and VisualObject variation fields                             |
| Audition time         | Authored musical beats/bars on the existing PerformanceTimeline                              |
| Cancellation          | Remove remaining cues; restore only unchanged, unlocked targets                              |
| Unsupported renderers | Application-owned overlay runtime remains excluded from generic cloning                      |

## Validation plan

## Acceptance evidence

**Focused C1 Windows gate:** [run #2](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47803242548), reconciliation commit `46afdf3d011cfe58f9918f1769907e039b58b74f`, passed all three stages:

- Python compilation for C1 modules.
- Ruff for C1 implementation and acceptance tests.
- Complete focused C1 contract/regression suite, including stale-source revision, source removal, new lock, atomic rollback, lineage provenance, save/load and audition motion bounds.

**Broader Windows Quality:** [run #1312](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47803242138) passed compilation and Ruff, then failed in the M7-C3 music-intelligence tests/integration (13 failures; 151 passed). These failures do not come from the focused C1 suite and are tracked as the next scheduled milestone, C3. The focused C1 gate is now added to the cumulative evolution branch so C1 regressions remain independently visible.

A green focused C1 CI run does not certify target-GPU rendering, projector resource independence, sustained live-session stability, or venue/photosensitivity safety. Those remain M7-H rehearsal and hardware acceptance gates.

## Integration boundary

C1 hardening is now present on `feature/avtranslator-evolution` alongside the newer C3 changes; no wholesale merge or overwrite of the separate C1 branch was performed. The reconciliation branch and decision record remain available for audit. The cumulative branch is ready to proceed to C3 engineering, while full-repository Quality remains blocked by the C3 failures above.
