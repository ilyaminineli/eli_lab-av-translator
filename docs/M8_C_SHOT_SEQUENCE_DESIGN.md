# M8-C — Shot and Sequence Authoring Design

**Status:** Design only; implementation gated.  
**Branch:** `m8-offline-music-video-production`

## Purpose

Add a minimal filmic arrangement layer for offline music-video production without turning AVTranslator into a general-purpose nonlinear editor and without defining a second visual ontology.

M8-C depends on two upstream contracts:

1. M7-C3 must define/accept the canonical VisualScore and VisualScene relationship and expose stable score/scene range identifiers.
2. M8-B.4 must demonstrate a deterministic compositor-backed image sequence on the supported Windows target.

Until both gates pass, this document is an architecture decision, not a claim that shot authoring exists.

## Model boundary

A shot is a timed view/arrangement of existing authored visual material. It is not a replacement for Composition, VisualObject, VisualMotif, MotionGesture, VisualPattern, VisualScene or VisualScore.

The eventual model should be a small serializable arrangement structure:

- **ShotSequence:** stable sequence ID, name, rational frame rate, ordered shots, revision and an explicit source-project/score identity.
- **Shot:** stable shot ID, score/scene range reference, start frame, duration in frames, referenced asset IDs, optional included/excluded VisualObject IDs, per-shot camera keyframes, transition-out definition and bounded object overrides.
- **CameraKeyframe:** frame offset within the shot, normalized center, zoom/framing scale, rotation and declared interpolation/easing.
- **ShotTransition:** explicit transition kind and duration in frames. A transition must identify which boundary it belongs to and its exact frame interval; no hidden time-based crossfade.
- **ShotOverride:** a target VisualObject ID plus an allow-listed property patch. It must be validated against that VisualObject's mutation contract before evaluation.

This arrangement layer may refer to existing visual objects and score ranges, but must not embed duplicate object definitions or a competing scene graph.

## Timing

All sequence positions are integer frame indices under the M8 rational frame rate. For frame index `n`, project time remains:

`t(n) = n × frame_rate.denominator / frame_rate.numerator`

Shot-local keyframes use integer frame offsets within the shot. Conversion to seconds occurs only at renderer boundaries. Transition start, overlap and end semantics must be explicit and covered by boundary tests. No float seconds are used as serialized source-of-truth timing.

## Composition and visual ontology reuse

- A shot references a VisualScore segment or VisualScene range after M7-C3 is accepted.
- Included/excluded objects are referenced by their stable `VisualObject.object_id`, never by a transient layer index or display name.
- Per-shot overrides target the existing Layer through its associated VisualObject and pass the existing mutation contract. Stable IDs, identity, lineage and forbidden source replacement remain protected.
- Camera/framing is a view transform over the composition, not a new visual object or a separate scene ontology.
- External/generated sources are referenced by `AssetManifestEntry.asset_id`. Provenance and content hashes remain part of the render manifest.

## Persistence

The first implementation should be an additive optional sequence record attached to an M8 render project/package, not a destructive change to the existing Composition serializer. Preserve current `.eliav` schema compatibility. Choose embedded versus sidecar persistence only after reviewing the accepted M7-C3 VisualScore persistence contract; the sequence must resolve all references on load and fail visibly for missing score, object or asset IDs.

## Evaluation order

For each project frame:

1. Resolve the active shot by integer frame range.
2. Resolve its referenced score/scene range from the shared M7-C3 model.
3. Evaluate camera/framing keyframes at the exact frame.
4. Resolve visible VisualObject references from the same Composition.
5. Apply allow-listed per-shot overrides through the mutation contract without mutating the saved base composition.
6. Resolve the shot's transition at its explicit frame interval.
7. Produce one immutable frame evaluation consumed by the M8-B renderer.

The order must be deterministic and independent of playback call cadence. Seeking directly to a frame must produce the same shot/camera/override state as sequential evaluation.

## Acceptance tests

- Stable serialization/deserialization and revision identity.
- Exact shot start/end frame boundaries, no gaps or accidental overlaps.
- Rational frame-rate timing for non-integer rates such as 30000/1001.
- Stable order when multiple shot or keyframe events share a boundary.
- Deterministic random-access camera interpolation.
- Missing score/scene/object/asset references are surfaced as blocking diagnostics.
- Per-shot overrides respect VisualObject mutation contracts and cannot rewrite identity or lineage.
- Rerendering a shot at a chosen frame independently matches that frame rendered in sequence context.
- Transition boundaries, cut, dissolve and any later transition types are tested with exact frame counts.

## Explicit non-goals

No multitrack nonlinear editing, arbitrary nested timelines, audio arrangement, automatic shot generation, new scene graph, second VisualScore model, or unbounded transition/effect scripting. Shot authoring is deliberately a thin arrangement layer over the existing visual composition system.
