# M7-C2 — Perceptual Orchestration

**Branch:** feature/m7-c2-perceptual-orchestration  
**Status:** Contract and bounded baseline implementation in progress; not yet accepted  
**Base:** C1 software-accepted branch; target-hardware/venue acceptance remains open

## 1. Purpose

M7-C2 gives AVTranslator a bounded and explainable account of how a visual composition is arranged and how it might be perceived at a declared output surface.

It must not reduce perceptual quality to particle count, layer count, motion amount, contrast, or one total score. A dense passage may be intentional. A static hold may be compositionally stronger than a new effect. Negative space, ambiguity, overload, legibility, visual hierarchy and attention are different dimensions requiring authored intent and appropriate evidence.

C2 supplies measurements/estimates and a target-assessment vector. It does not make autonomous composition changes, own the renderer, infer musical semantics, or replace human review.

## 2. Governing perceptual rules

1. **Composition and perception are distinct.** The Layer/VisualObject graph describes authored objects and relationships. A rendered image and an audience's visual attention are not identical to that graph.
2. **Every estimate declares its evidence.** Metric ID, unit, method, source, confidence, capture time, freshness, resolution and bounded evidence are retained.
3. **Unknown is not zero.** An unavailable or stale metric is absent from assessment. It is never silently replaced by a zero-valued estimate.
4. **Proxy confidence is conservative.** Composition geometry can estimate screen coverage and approximate overlap; it cannot prove salience, readability, masking or audience attention.
5. **Output profile matters.** Safe regions, resolution, refresh, calibration and text criteria belong to the intended output surface, not to a universal canvas.
6. **Preferred ranges are authored goals.** They are not universal laws. Hard minimum/maximum constraints are separate and must be explicitly authored.
7. **No universal quality score.** Candidate comparisons retain independent metric changes, missing values and hard blockers. Trade-offs remain visible to the artist/director.
8. **Human review remains necessary.** Viewing distance, projection conditions, material, ambient light, motion comfort, photosensitivity and contextual meaning cannot be established by composition metadata alone.

The governing reading is Volume 11, IDM Visual Instrument, especially §§37–43 (visual perceptual orchestration), §§49–54 (visual director/candidate principles), §§60–73 (output/safety architecture), §92 (evaluation), and §§103–107 (acceptance). The companion Perceptual Orchestration manual establishes auditory concepts; C2 translates only applicable principles and does not assume auditory and visual perception are interchangeable.

## 3. Data ownership and boundary

C2 reads the C1 Composition/Layer/VisualObject identity model. It does not copy or redefine those entities.

```text
Existing Composition
  Layer <-> VisualObject stable identity
  authored role / material / transforms / visibility
              |
              v
  PerceptualSceneSnapshot (immutable CPU values)
              |
       optional bounded raster evidence
              |
              v
     PerceptualContext (versioned estimates)
              |
              +---------- Artist-authored PerceptualTargetProfile
              |                         |
              +-------------------------+
                                        |
                         PerceptualTargetAssessment
                                        |
                          PerceptualCandidateComparison
                                        |
                        C4 candidate ranking consumes
                         the per-metric evidence vector
```

No Layer, VisualObject, Composition, Qt object, texture, framebuffer or GL handle is retained in a PerceptualContext. The current adapter reads existing objects and copies values. It makes no composition mutation.

The current Composition model does not expose a monotonic revision counter. When one is available, C2 preserves it. Otherwise, PerceptualSceneSnapshot.from_composition derives a stable content token from canvas dimensions and copied perceptual object samples. This token detects content changes; it is not an ordering clock and must not be used to infer event order.

## 4. Canonical contracts

### 4.1 PerceptualSceneSnapshot and OutputProfile

PerceptualSceneSnapshot contains:
- scene ID and composition revision/content token;
- logical canvas width/height;
- output profile;
- bounded object samples with stable object ID, layer ID, role, material, transformed normalized bounds, visible state, opacity and z-order;
- optional metadata hints and optional bounded raster evidence;
- monotonic capture timestamp.

OutputProfile declares output identity, physical pixel dimensions, optional refresh rate, safe regions, optional minimum text pixel height and contrast ratio, and calibration ID.

SafeRegion is an output-specific normalized rectangle. It is not a universal margin baked into every scene. Different projectors, LED walls, windows or multi-surface layouts may use different profiles and regions.

### 4.2 PerceptualMetricEstimate

Every metric follows the same value contract:

| Field | Meaning |
| --- | --- |
| metric_id | Stable metric name |
| value | Numeric value; no implicit default for missing estimates |
| unit | Declared unit for this metric |
| method | Versioned algorithm/measurement method |
| source | Evidence source, such as composition geometry, generator metadata or raster source |
| confidence | Bounded 0..1 estimate confidence |
| captured_at_monotonic_seconds | Host-local capture time |
| freshness_seconds | Maximum age for a current estimate |
| resolution | Evidence/output pixel dimensions |
| evidence | Small structured evidence summary and warnings |

A metric is fresh only when its captured time is not in the future relative to now and its age does not exceed its declared freshness. Stale values may remain in history, but cannot satisfy a required current target.

### 4.3 Baseline metrics and units

| Metric | Unit | Current source/method | Interpretation |
| --- | --- | --- | --- |
| screen_coverage | normalized screen area | union of rotated Layer AABBs | Approximate logical-canvas coverage |
| approximate_overlap | normalized overlapping screen area | intersection area where two or more AABBs overlap | Geometric overlap, not visual masking |
| negative_space_estimate | normalized screen area | 1 minus coverage | Unoccupied logical-canvas area |
| visible_object_count | objects | visible, non-zero-opacity object count | Count only; never a substitute for density |
| dominant_object_salience | normalized relative salience | role + visible area + centrality proxy | Very low-confidence heuristic; not predicted audience attention |
| luminance_contrast_range | normalized luminance range | authored generator colour metadata or raster luminance grid | Evidence-dependent contrast proxy |
| mean_luminance | normalized luminance | authored colour metadata or raster grid | Evidence-dependent luminance estimate |
| edge_activity | normalized edge difference | authored hints or adjacent raster-luminance deltas | Raster path is stronger evidence than a generator hint |
| texture_activity | normalized local variance | authored hints or raster local variance | Raster path is stronger evidence than a generator hint |
| motion_activity | normalized frame difference | authored hints or caller-provided temporal difference grid | Not inferred from audio amplitude |
| text_safe_region_compliance | ratio of text objects | text bounds contained in OutputProfile safe regions | Geometry compliance, not readability |
| text_legibility_proxy | normalized legibility proxy | authored pixel height/contrast against output-profile thresholds | Cannot replace viewing-distance/human review |
| foreground_role_fraction | ratio of visible objects | C1-authored VisualObject roles | Authored role distribution |
| midground_role_fraction | ratio of visible objects | C1-authored VisualObject roles | Authored role distribution |
| background_role_fraction | ratio of visible objects | C1-authored VisualObject roles | Authored role distribution |
| accent_role_fraction | ratio of visible objects | C1-authored VisualObject roles | Authored role distribution |
| latent_role_fraction | ratio of visible objects | C1-authored VisualObject roles | Authored role distribution |
| unassigned_role_fraction | ratio of visible objects | C1-authored VisualObject roles | Explicitly unassigned roles |

Role fractions use the exact C1 VisualObject role vocabulary: `foreground_anchor`, `foreground_accent`, `foreground_motif`, `midground_motion`, `midground_structure`, `background_environment`, `background_memory`, `transition_material`, `spatial_boundary`, `latent_object`, `negative_space` and `unassigned`. Their perceptual aggregates are disjoint: foreground includes anchor/motif; accent includes foreground_accent/transition_material; midground and background combine their corresponding C1 roles; spatial_boundary and negative_space remain distinct. The fractions therefore sum to 1 when all visible objects have one valid C1 role.

Current composition-only geometry metrics use conservative confidence 0.45. The dominant salience proxy uses 0.3. Raster evidence takes precedence over metadata-derived luminance/edge/texture/motion when the same metric is available. Optional object hints carry their own confidence. These defaults are implementation labels, not calibrated psychovisual truth.

### 4.4 Raster evidence

PerceptualRasterEvidence accepts at most a 64×64 downsampled luminance grid and an optional same-size motion grid. It records source ID, original resolution, confidence and capture timestamp.

The C2 model does not create a GL context or read a framebuffer itself. A future adapter may supply a copied, downsampled CPU grid from an already-owned output/preview capture path. It must use an explicitly selected output profile, retain the sampling method/source and capture timestamp, avoid blocking the render thread, cap dimensions/sample count, pass confidence supplied by the measurement adapter, and discard stale frames. It must not retain the full render image in planning context.

The pure `sample_rgba_frame()` helper converts an already-copied, display-composited RGBA8 buffer into bounded linear-luminance and optional temporal-difference samples. It requires the source ID, timestamp and confidence from the caller, and owns no capture API, queue, timer, GL context or render-thread callback. The output owner remains responsible for copying the intended preview/projector frame and calling the helper away from the render thread.

Until that output-owned capture adapter is integrated and accepted, raster tests use deterministic byte fixtures. No claim is made that current live rendering is already sampled by C2.

## 5. Artist-authored PerceptualTargetProfile

A PerceptualTargetProfile contains profile ID/name, authored intent, revision and up to 32 unique metric targets.

Each PerceptualMetricTarget declares:
- preferred minimum and maximum;
- optional soft margin outside the preferred range;
- optional hard minimum and maximum;
- minimum estimate confidence;
- priority;
- whether the metric is required for this decision.

Preferred ranges express the work's intended perceptual trajectory. Hard limits are separate constraints. A dense/overloaded scene is valid when the artist explicitly authors a range that permits it. C2 does not impose “less is better,” “coverage under 50%,” or any global sparsity objective.

Required target behavior is fail-closed:
- missing metric -> required blocker;
- stale metric -> required blocker;
- confidence below the target threshold -> required blocker;
- optional missing metric -> reported in missing_metrics without blocking;
- hard min/max violation -> explicit hard blocker;
- preferred-range deviation -> a per-metric fit and explanation, not automatic invalidation.

## 6. Candidate perceptual comparison

compare_perceptual_candidate compares a before and after PerceptualContext against the same authored profile. It reports, per target:
- estimate before/after;
- preferred-range fit before/after;
- value and fit deltas;
- whether the preferred range is entered/left;
- whether a hard constraint is introduced or resolved.

It also reports missing metrics and new/resolved hard blockers. It exposes improved_metrics and degraded_metrics separately. It does not add them into a universal scalar.

This gives C4 enough evidence to compare hold/current scene, one-object subtraction, motif return, a density increase, or a foreground/background handoff. A candidate that improves coverage but degrades contrast is shown as a trade-off. Authored priorities and higher-level artist intent decide whether that trade-off is acceptable. Hold produces zero deltas, which is valid when the existing scene already satisfies its authored intent.

## 7. Safety and authority

C2 does not own safety policy or performer locks. It reports output-profile references and target constraint outcomes to the existing decision boundary.

The future C4 boundary must still recheck output/safety profile revision, protected visual identity and C1 mutation contracts, Layer locks and freeze scope, active performer override ownership, current composition/object revisions, and candidate resource estimates.

A text-safe-region compliance metric is not an overall photosensitivity screen. A contrast range is not a flash detector. A still image is not evidence of motion comfort. Venue-specific safety continues to use the C1/M7 hardware and safety workflow.

## 8. Tests and verification

The focused suite in tests/test_perceptual_intelligence.py covers:
- rotated transformed Layer bounds;
- union coverage, overlapping area and negative space;
- authored visual role distribution;
- invisible/offscreen exclusion and object identity;
- raster-backed luminance, contrast, edge, texture and motion, including bounded RGBA8 conversion and temporal-difference sampling;
- output-specific text safe regions and text proxies;
- no fabrication of safe-region results when profile data is absent;
- schema round-trip, method/source/freshness/evidence;
- required missing/stale/low-confidence target blockers;
- optional missing targets;
- preferred-range fit separated from hard constraints;
- human-readable profile name/intent;
- stable object/layer identities and composition adapter non-mutation;
- content-derived revision tokens when source Composition has no revision counter;
- candidate metric vectors, explicit hold deltas, trade-offs and hard blocker introduction.

Run:

```powershell
python -m pytest tests/test_perceptual_intelligence.py -q
python -m ruff check core/perceptual_intelligence.py tests/test_perceptual_intelligence.py
python -m compileall -q core/perceptual_intelligence.py
```

The repository Windows Quality workflow compiles the repository, runs Ruff on the explicitly-listed M7 modules, runs all tests and builds a Japanese UI typography proof. The new C2 module has been added to that Ruff list. A green CI run is required before C2 software acceptance.

## 9. Acceptance still required

- [x] Final Windows Quality after the RGBA raster-sampler additions: [run #47808358768](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47808358768), commit `5c7c4ceb4b91f68a8ea7ed67cb10e8f24176ae07`: compile, Ruff, **142 tests**, and Japanese typography proof passed.
- [x] Deterministic geometry/raster baseline fixtures cover 4:3, 16:9 and ultrawide output resolutions.
- [x] Author three example profiles: sparse breakdown, dense peak/controlled overload, and text-heavy/archive-reading scene (`examples/perceptual-target-profiles.json`).
- [ ] Verify safe-region behaviour on preview and physical output profiles.
- [x] Add a pure bounded CPU RGBA8-to-raster evidence conversion helper with explicit source, timestamp and confidence.
- [ ] Integrate frame copying and sampling through the existing output/render owner, with measured frame-time/resource budget and no render-thread blocking.
- [ ] Compare proxy estimates with actual frame captures and independent human review; calibrate confidence and method labels.
- [ ] Run hold versus subtraction and density increase versus hold scenarios with a representative Anchor/FragmentField score.
- [ ] Confirm no C2 estimate overrides C1 locks, freezes, performer overrides or safety constraints.
- [ ] Human evaluation at realistic projector size/viewing distance, including deliberate overload, negative space, motion and legibility.
- [ ] C2 owner review and acceptance record with fixture versions and evidence.

**Current status (7 December 2026):** contract, baseline model, target assessment, vector comparison and bounded CPU RGBA sampler are implemented; final current-head Windows Quality is green (142 tests). The output-owned capture adapter is not integrated, raster evidence remains caller-supplied, and no production-output or artist/owner acceptance has been recorded. C2 is not yet formally accepted.
