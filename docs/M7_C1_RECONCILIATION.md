# M7-C1 Conflict-Reviewed Reconciliation

Status: implementation branch created; Windows Quality verification pending on this reconciliation head.

## Branches reviewed

| Role | Ref / commit | Decision |
|---|---|---|
| Integration spine | `feature/avtranslator-evolution` at `a9fbf30cd7b3cd97a161f473f280f14a793e2b32` | Preserve as the new branch base |
| Isolated C1 workstream | `feature/m7-c1-motif-grammar-visual-memory` at `2eec32abf5e1a9f140e213d0c053afa6507b256e` | Selectively port contracts and hardening; do not wholesale merge |

The reconciliation branch is `feature/m7-c1-conflict-reconciliation`. Both source branches remain unchanged.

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

| Concern | Canonical decision |
|---|---|
| Layer/object identity | One renderable Layer per VisualObject; no parallel identity registry |
| Batch commit | Detached candidates, then one Composition atomic insertion |
| Fracture | Up to 16 renderer-independent spatial child realizations; not pixel/mesh fracture |
| Assembly | Non-destructive coordinated child realizations; never destructive source merging |
| Motif membership | Preserve only an existing shared explicit binding or an explicitly selected registered motif |
| Seeded variation | Existing C1.5 variation engine and VisualObject variation fields |
| Audition time | Authored musical beats/bars on the existing PerformanceTimeline |
| Cancellation | Remove remaining cues; restore only unchanged, unlocked targets |
| Unsupported renderers | Application-owned overlay runtime remains excluded from generic cloning |

## Validation plan

The reconciliation Quality workflow must pass on the reconciliation branch before opening a draft PR:

- Python compile and Ruff.
- Full pytest suite, including source revision/lock/removal during candidate staging.
- Operation provenance through .eliav, .eliset and embedded scene serialization.
- Audition translation/rotation safety bounds.
- Existing UI typography proof.

A green CI run does not certify target-GPU rendering, projector resource independence, sustained live-session stability, or venue/photosensitivity safety. Those remain separate artistic rehearsal gates.

## Integration boundary

This branch is based on the current evolution head and is intended to be reviewed back into `feature/avtranslator-evolution`. It does not rewrite, force-update or merge either source branch. No production integration is claimed until its diff and CI are reviewed.
