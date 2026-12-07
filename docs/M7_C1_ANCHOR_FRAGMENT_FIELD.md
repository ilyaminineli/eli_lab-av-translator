# M7-C1 Example — Anchor / FragmentField

This example is the C1 close-out composition used to verify authored motif identity, layer-backed lineage, seeded return, performer protection and pattern audition.

## Artistic proposition

**Anchor** is the stable figure: a seven-point contour with a fixed movement identity. **FragmentField** is a related but independently authored composite motif: instances can disperse, be concealed during a breakdown and return with a seeded variation while retaining their contour family.

The two motifs are separate authored records. Their relationship is not inferred from similar geometry or palette.

## Reproducible test sequence

The automated demonstration is `tests/test_m7_c1_anchor_fragment_field.py`.

1. Create `Anchor` and `FragmentField` as distinct composition-owned VisualMotif records.
2. Create a geometry layer for each and explicitly bind each VisualObject to its registered motif.
3. Define an authored beat-domain `Fragment entry` pattern referencing a bounded `Fragment drift` gesture.
4. Fracture FragmentField into four new layer-backed realizations. Every child has a unique object/layer identity, a parent/source reference to the original field, the same explicit motif membership and one operation ID.
5. Conceal one selected fragment using the existing VisualEvent execution path to represent the breakdown.
6. Return that same authored FragmentField motif with a seeded `parameters.scatter` variation. Repeat with the same source identity, pattern revision, motif/pattern seeds, rule and seed salt; compare variation ID and realized parameter values.
7. Lock Anchor and prove that a subsequent visual operation is rejected.
8. Save/load the composition and verify motif, layer/object association, operation provenance, variation ID/seed, realization parameters and lock state.
9. Build an authored bar/beat audition plan targeting the returned realization.

Run the example with:

```powershell
python -m pytest -q tests/test_m7_c1_anchor_fragment_field.py
```

## Operator workflow

Open the **VISUAL GRAMMAR** dock in AVTranslator.

- **OBJECTS** lists every layer-backed VisualObject and shows its semantic role and motif membership, including unresolved historical references.
- **MOTIFS** shows authored VisualMotif definitions and realization counts.
- **GESTURES** shows renderer-independent MotionGesture records.
- **PATTERNS** shows cycle, time basis, phase, seed and steps.
- Selecting a record reveals its serialized authored data and provenance.
- Select one object for DUPLICATE or FRACTURE; select two or more for ASSEMBLE.
- Select an object and registered motif for BIND, UNBIND or RETURN TO MOTIF.
- Use SEEDED RETURN to choose a numeric field already declared in that motif's `allowed_variations`, enter explicit bounds and a seed salt, and create a reproducible variation. The UI currently offers numeric parameter paths; all authored paths remain inspectable.
- Select one target object and an authored beat/bar pattern to schedule its one-shot cues on the existing Performance Timeline. Use the timeline's existing transport controls to arm, disarm, pause or rewind; use CANCEL in the grammar dock to remove the remaining cues and conditionally restore the audition's prior properties.

A cancellation restores only when the target still has the audition's last applied values and is not locked. A manual edit or operator lock is treated as authoritative and is never overwritten by cancellation.

## Current execution boundary

C1 establishes authored identity and deterministic, inspectable realization state; it is not a mesh-fracture or nonlinear-editing engine.

- **Fracture** currently creates bounded, spatially separated layer realizations of the source. It does not cut pixels, vector paths or meshes.
- **Assembly** currently creates coordinated, non-destructive layer realizations with ordered source provenance. It does not merge source layers into a new renderable group.
- **Motif return** creates a new layer-backed realization, adopts the authored motif identity and stores seeded values in `VisualObject.realization_parameters`. Those abstract parameters are not automatically translated into arbitrary generator-specific settings.
- Live pattern audition currently executes only translate, rotate and opacity gestures through the existing one-shot Performance Timeline. Other gesture kinds are visible as hold/no-op markers.
- Duration and easing are retained as score metadata; the current timeline executor does not interpolate a continuous gesture over time. `hold`/`freeze` is an intentional no-op event, not a renderer freeze.
- The audition builder currently requires authored musical beats/bars. Visual-clock seconds patterns remain inspectable but are not scheduled by this live audition slice.
- Application-owned overlay playback objects cannot yet be cloned safely; visual operations reject overlay layers rather than create broken overlay instances.

These limits are deliberate. C1 must not claim a renderer capability that has not been implemented. Pixel/mesh fracture, render-parameter adapters, continuous pattern evaluation, full hold/freeze semantics and target-projector rehearsal remain separate implementation/acceptance work.

## Acceptance evidence

The Windows Quality workflow is the software gate for this example and the full project. It covers compilation, Ruff, pytest and the Japanese typography proof. A green workflow does not certify target GPU performance, projector ownership, sustained-session reliability or venue safety; record those separately during M7-H / artistic rehearsal.
