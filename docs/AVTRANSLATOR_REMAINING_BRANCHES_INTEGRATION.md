# Remaining AVTranslator branch consolidation

**Date:** 7 December 2026  
**Canonical target:** `feature/avtranslator-evolution`

## Integrated workstreams

- **M7-D–G visual material renderer:** seeded material families, printmaking stages, bounded Layer feedback/history, audio signal visual primitives, spatial mesh rendering, related UI, tests and targeted benchmark/validation workflows.
- **M8 offline production:** explicit offline rendering contracts, strict generator validation, offline OpenGL renderer and frame-sequence support, plus tests and shot-sequence documentation.
- **Artistic QA:** five-case rehearsal manifest, native project generator, manifest validator, automated fixture tests, protocol and evidence-report template.
- **C4 governance/design:** acceptance ledger, architecture audit, contract draft and rehearsal plan are retained as documentation.

## Conflict decisions and boundaries

- The DG implementation is the active compositor foundation. M8's strict offline-generator mode is combined with it in `core/render_engine.py`; the offline source-ID fallback is combined with spatial-mesh and particle routing in `rendering/compositor.py`.
- Existing C1–C3 code and the current consolidated application baseline are retained; old branch snapshots are not copied over newer files.
- The M8 and QA edits to `tests/test_visual_variation.py` are not applied because they only rewrite one error-message assertion and do not add coverage. The consolidated assertion remains compatible with the current model error.
- The one-off `debug-ruff-imports` workflow is not retained as a permanent workflow. Its branch commit remains reachable in merge history.
- The older `docs/avtranslator-evolution-strategy` head contains no commits ahead of the canonical branch and therefore requires no separate merge.
- The C4 detached runtime prototype is not copied into the active tree. The C4 branch tip remains reachable in merge history, and production integration stays blocked until C1/C2/C3 acceptance and owner sign-offs are recorded.

## Acceptance distinction

A green Windows Quality workflow verifies the software suite only. It does not certify target-GPU/projector operation, venue safety, artist acceptance, full SONATA rehearsal, offline audio/video synchronization on production hardware, or C4 production readiness.
