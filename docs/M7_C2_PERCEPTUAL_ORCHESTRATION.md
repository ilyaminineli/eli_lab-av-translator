# M7-C2 — Perceptual Orchestration

## Purpose

M7-C2 gives AVTranslator an explainable estimate of visual composition state and a place to author perceptual intent. It is a decision-support layer, not a claim that the application knows what every audience member will perceive.

The default context is unconstrained. The system does not impose a global preference for sparse compositions. A dense, high-motion or deliberately overloaded visual may remain the correct authored target.

## Contracts

Implemented in `core/visual_perception.py`:

- `PerceptualContext` schema v1 stores density bounds, attention mode, minimum negative space, maximum motion proxy, optional contrast range, normalized safe region, required safe-region clearance, foreground-figure limit and an explicit overload allowance.
- `PerceptualEstimate` schema v1 stores source, confidence, resolution, age/freshness field, visible-object count, screen coverage, overlap, negative space, semantic role distribution, foreground count, luminance/contrast ranges where authored colour values are available, edge/texture and motion proxies where supported, transform activity, dominant-object estimate, salience competition, safe-region clearance, text-legibility proxy, metric-level confidence and truncation state.
- `PerceptualCandidate` and `PerceptualEvaluation` keep proposal scoring separate from composition mutation. Candidate evaluation reports component scores and hard safe-region violations. A hold candidate is a first-class valid proposal and wins exact ties.

The context is a Composition-owned field and is serialized through the existing shared composition payload. Existing projects without the field load with unconstrained defaults. Project, performance-set and embedded-scene persistence therefore use the same implementation without a project or set schema bump.

## Measurement method and uncertainty

The first estimator is deliberately composition-metadata-only:

- Screen coverage and overlap use a fixed bounded 32×18 sample grid over rotated layer AABBs. They are estimates of layer-space occupancy, not pixel-mask intersections.
- Figure/ground distribution uses each layer's VisualObject role. Unassigned or historical objects remain explicitly unassigned rather than receiving guessed semantic roles.
- Luminance and contrast are derived only from recognized authored hex colour fields and the composition background.
- Edge/texture activity uses explicit generator settings such as density, line count, particle count, fragmentation, noise, detail and text length. When no supported setting exists, the metric is `null`, not fabricated zero.
- Motion activity uses explicit generator motion controls. Layer transform magnitude is reported separately as transform activity. Video/overlay footage motion is not inferred from the existence of a video layer.
- Dominant-object salience, attention competition and typographic legibility are metadata proxies. They are not gaze tracking, semantic image understanding or audience-response measurements.
- Safe-region checks use the normalized rotated AABB of foreground-role and typographic objects. They do not guarantee text readability or stage-specific projector safety.

Each metric reports its own confidence; the overall estimate declares source `composition_metadata_heuristic`, confidence and composition resolution. Optional future image-derived metrics must additionally report their image source, confidence, resolution and freshness; no image model or cloud access is required by this milestone.

Processing is bounded to 256 visible objects and a fixed grid. An estimate reports `truncated=true` when the object ceiling is reached.

## Operator workflow

Open the **PERCEPTION** dock.

1. Choose an attention mode: unconstrained, focused, hierarchical, distributed, ambiguous or overload.
2. Author density bounds, negative-space minimum, motion ceiling, foreground count, safe-region rectangle and safe-region clearance.
3. Enable hard safe-region rejection only when the scene requires it.
4. Apply the context. It is saved with the Composition.
5. Use **ANALYZE / RANK** to inspect the current estimate and bounded hold/subtraction previews. These previews are detached and do not mutate the live scene.

The Visual Grammar dock also exposes an explicit semantic role selector for a selected VisualObject: foreground anchor/accent/motif, midground motion/structure, background environment/memory, transition material, spatial boundary, latent object, negative space or unassigned. Role changes update the authored VisualObject revision without changing the renderable Layer. This keeps figure/ground estimates grounded in artist-authored semantics rather than automatic guessing.

The Visual Grammar dock remains responsible for motif/gesture/pattern authoring; perceptual intent is a separate composition-level target.

## Director integration

Before AUTO PERF applies a randomized layout, it stages the proposed end-state transforms on detached layer copies and measures both the current composition (`hold`) and the proposed layout. When an authored perceptual context is present, the existing GenerativeVariationDirector ranks the candidates. If hold is better, the randomization is not committed and the director records an inspectable hold decision.

With the default unconstrained context, this gate is inactive. Authored intent therefore shapes candidate evaluation without enforcing a universal sparse visual style. Locked layers and manual overrides remain outside the set of eligible automation targets; actual layer commits continue through the existing shared mutation boundary.

## Acceptance coverage

The tests in `tests/test_visual_perception.py` cover contract validation, legacy defaults, occupancy/overlap/negative-space estimates, semantic roles, authored colour contrast, explicit texture/motion proxies, unknown footage metrics, typographic/safe-region estimates, bounded processing, unconstrained ranking, hold beating unnecessary activity, subtraction beating added activity, hard safe-region rejection, and project/set/embedded-scene persistence.

The deterministic AUTO PERF test verifies that an unsafe layout proposal is rejected in favour of hold without mutating the protected live layer. Windows Quality remains the software acceptance gate. Target GPU, physical projection surfaces, sustained-session performance and human perceptual review are separate acceptance evidence; this milestone does not claim those tests have occurred.
