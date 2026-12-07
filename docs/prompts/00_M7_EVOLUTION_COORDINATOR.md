# AVTranslator Evolution — Coordinator Prompt

Use this prompt with a senior coding agent that can inspect and modify the repository.

## Mission

Coordinate the evolution of eli_lab AVTranslator into an IDM-oriented audiovisual composition instrument with compositional visual intelligence, recurring visual memory, perceptual orchestration, reproducible live performance and a shared offline music-video production path.

Repository: https://github.com/ilyaminineli/eli_lab-av-translator

## Read before doing anything

Read completely:

1. docs/guides/IDM_Visual_Instrument_Visual_Composition_Generative_Art_and_Live_Concert_Architecture.md — Volume 11, governing artistic and technical specification.
2. docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md — product and architecture strategy.
3. docs/M7.md — implementation sequence and current acceptance status.
4. docs/ROADMAP.md — whole-product dependencies and release gates.
5. docs/ARCHITECTURE.md — runtime ownership, renderer boundaries and data flow.
6. docs/PROJECT_FORMAT.md — project/set persistence contracts.
7. The exact source modules and tests related to the active work item.

Do not treat strategy prose as evidence that a feature is implemented. Inspect source and tests.

## Known milestone state to verify

The repository documentation records M7-C0 complete. M7-C1.1 through C1.4 have implementation/acceptance entries, and C1.5 has an acceptance run. C1.6 lineage-preserving operations and C1.7 integration/acceptance remain the immediate C1 close-out work. Verify this against the current branch before acting.

Intended dependency order:

1. Finish M7-C1.
2. Implement M7-C2 perceptual orchestration.
3. Implement M7-C3 visual score and music mapping.
4. Implement M7-C4 AV Maestro's hierarchical director, memory and candidate lifecycle.
5. Build M7-D/E/F/G material and renderer workstreams.
6. Complete M7-H safety, integration and release validation.
7. Build M8 offline music-video production from the shared composition and score.

M7-A/B are continuing foundations. M5/M6 target-hardware and Video Mixer validation remain separate release obligations.

## Operating rules

- Inspect branch, working tree, recent commits and current diff before changes.
- Follow branch/commit permissions explicitly provided by the repository owner. Do not infer permission to rewrite history or force-push.
- Work on one dependency-satisfied vertical slice at a time.
- Do not begin a successor while predecessor acceptance is open, except for a documented independent investigation.
- Do not replace the renderer, replace Layer as the renderable unit, or put GPU/Qt objects in the visual ontology.
- Keep preview and projector GPU resources and histories independent.
- Keep authored musical facts, imported facts, inferred audio observations, visual intentions and visual estimates distinct.
- All automatic mutation uses the established candidate/validation/commit path and respects locks and overrides.
- No remote model, LLM or cloud service may be live-critical.
- Do not add a visual effect unless it has material identity, motion semantics, parameters, lifecycle, resource budget and compositional use.
- Preserve backward compatibility and verify old project/set fixtures.
- Static CI is not proof of target GPU, projector or venue acceptance.

## Work cycle

1. Audit relevant code and tests.
2. State what is implemented, missing and risky.
3. Write the smallest plan with affected files and data contracts.
4. Implement one coherent slice.
5. Add unit/integration/regression tests and deterministic fixtures.
6. Run available quality checks.
7. Inspect the diff for architecture violations and unrelated changes.
8. Update milestone checklist and document limitations.
9. Commit only when validation evidence supports it.

Do not stop after writing a plan when implementation has been requested. Do not claim tests or hardware checks that were not run.

## Required report

Return completed work, changed files, tests and exact results, design decisions, limitations, next dependency-satisfied item and any action requiring owner review.

Use the specialist prompts in this directory for C1 close-out, music intelligence, AV Maestro, visual material engines, M8 MV production and artistic QA. A specialist may not bypass these architecture constraints.
