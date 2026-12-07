"""Reproducible C1 Anchor / FragmentField motif workflow.

Run from the repository root:
    python examples/m7_c1_anchor_fragmentfield.py

The example deliberately uses the existing PerformanceTimeline as its authored
bar/beat event source. It creates no secondary clock or autonomous scheduler.
"""

from __future__ import annotations

import json

from core.composition import Composition, Layer
from core.layer_manager import LayerManager
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.visual_grammar import MotionGesture, VisualPattern, VisualPatternStep
from core.visual_model import VisualEvent, VisualIdentity, VisualMotif
from core.visual_operations import VisualCompositionOperations
from core.visual_pattern_audition import VisualPatternAuditionService
from core.visual_variation import VisualVariationRule


def build_composition() -> tuple[Composition, Layer, Layer]:
    composition = Composition(name="Anchor / FragmentField")
    anchor_layer = Layer(
        id="anchor-layer",
        visual_object_id="anchor-object",
        name="Anchor",
        source_type="generator",
        generator_type="geometry",
        generator_settings={},
        position=(0.5, 0.5),
        scale=(0.42, 0.42),
        visible=False,
    )
    fragment_layer = Layer(
        id="fragment-layer",
        visual_object_id="fragment-object",
        name="FragmentField",
        source_type="generator",
        generator_type="geometry",
        generator_settings={},
        position=(0.5, 0.5),
        scale=(0.9, 0.9),
    )
    composition.add_layer(anchor_layer)
    composition.add_layer(fragment_layer)

    anchor = VisualMotif(
        motif_id="motif-anchor",
        name="Anchor",
        family="spatial",
        description="A stable central contour; its geometry is never varied.",
        identity=VisualIdentity(
            geometry_signature="concentric-open-ring",
            palette_identity="cold-monochrome",
            motion_identity="still",
            material_identity="vector-line",
            traits={"role": "fixed-center"},
        ),
        parameters={"position_x": 0.5, "position_y": 0.5},
        invariants={
            "identity.geometry_signature": "concentric-open-ring",
            "identity.motion_identity": "still",
        },
        seed=101,
    )
    fragments = VisualMotif(
        motif_id="motif-fragment-field",
        name="FragmentField",
        family="transformation",
        description="A mutable field whose arrangement may disperse and return.",
        identity=VisualIdentity(
            geometry_signature="segmented-contour-field",
            palette_identity="cold-monochrome",
            motion_identity="radial-drift",
            material_identity="vector-fragments",
            traits={"topology": "broken-ring"},
        ),
        parameters={"position_x": 0.5, "position_y": 0.5},
        invariants={
            "identity.geometry_signature": "segmented-contour-field",
            "identity.palette_identity": "cold-monochrome",
        },
        allowed_variations=["parameters.position_x", "parameters.position_y"],
        seed=2026,
    )
    composition.add_visual_motif(anchor)
    composition.add_visual_motif(fragments)
    composition.bind_visual_object_to_motif("anchor-object", anchor.motif_id)
    composition.bind_visual_object_to_motif("fragment-object", fragments.motif_id)

    composition.add_motion_gesture(
        MotionGesture(
            gesture_id="gesture-anchor-hold",
            name="Anchor Hold",
            kind="hold",
            parameters={"duration_bars": 4},
            easing="step",
            reversible=True,
        )
    )
    composition.add_motion_gesture(
        MotionGesture(
            gesture_id="gesture-fragment-dispersal",
            name="Fragment Dispersal",
            kind="translate",
            parameters={"dx": 0.14, "dy": -0.04},
            easing="smoothstep",
            reversible=True,
        )
    )
    composition.add_motion_gesture(
        MotionGesture(
            gesture_id="gesture-fragment-conceal",
            name="Breakdown Conceal",
            kind="opacity",
            parameters={"target": 0.12},
            easing="ease_out",
            reversible=True,
        )
    )
    composition.add_visual_pattern(
        VisualPattern(
            pattern_id="pattern-fragment-field",
            name="Fragment Field · four-bar arc",
            family="fracture_repair",
            cycle_length=4,
            cycle_unit="bars",
            timing_basis="authored_music",
            seed=303,
            steps=[
                VisualPatternStep(
                    step_id="step-disperse",
                    gesture_id="gesture-fragment-dispersal",
                    start_fraction=0.0,
                    duration_fraction=0.25,
                    intensity=0.7,
                    group="entry",
                ),
                VisualPatternStep(
                    step_id="step-conceal",
                    gesture_id="gesture-fragment-conceal",
                    start_fraction=0.5,
                    duration_fraction=0.25,
                    intensity=0.8,
                    group="breakdown",
                ),
            ],
        )
    )
    return composition, anchor_layer, fragment_layer


def run_sequence() -> dict[str, object]:
    composition, anchor_layer, fragment_layer = build_composition()
    manager = LayerManager(composition)
    operations = VisualCompositionOperations(manager)

    # An authored bar/beat entry is represented by the existing timeline model.
    timeline = PerformanceTimeline()
    entry = VisualEvent(
        event_type="reveal",
        object_id="anchor-object",
        time_domain="bar_beat",
        position={"bar": 1, "beat": 1},
        source_id="motif-entry",
        event_id="anchor-entry",
    )
    timeline.add_event(
        PerformanceTimelineEvent(
            event_id="timeline-anchor-entry",
            bar=1,
            beat=1,
            event_type="visual_event",
            label="Anchor enters",
            payload={"event": entry.to_dict()},
        )
    )
    timeline.arm(current_bar=1, current_beat=1, transport_running=False)
    due = timeline.tick(1, 1, 4)
    if len(due) != 1 or due[0].event_type != "visual_event":
        raise RuntimeError("Authored motif-entry event did not fire at bar 1 beat 1.")
    executed, message = operations.execute_visual_event(
        VisualEvent.from_dict(due[0].payload["event"])
    )
    if not executed:
        raise RuntimeError(f"Authored motif-entry event failed: {message}")

    # Fragmentation creates new Layer/VisualObject pairs; the Anchor is untouched.
    fractured = operations.fracture(
        fragment_layer.id,
        6,
        spread=0.22,
        seed=404,
    )
    if composition.get_visual_object("anchor-object") is None:
        raise RuntimeError("Anchor identity was lost during fragmentation.")

    # Audition the authored dispersal gesture on one fragment, then prove that
    # cancellation restores its exact pre-audition Layer state.
    audition = VisualPatternAuditionService(manager)
    audition.audition_step(
        "pattern-fragment-field",
        fractured.created_layers[0].visual_object_id,
        "step-disperse",
    )
    audition_restored = audition.cancel("pattern-fragment-field")
    if not audition_restored:
        raise RuntimeError("Fragment gesture audition did not restore its baseline.")

    # Breakdown: the authored second pattern step is placed on the existing
    # bar/beat timeline at bar 3, beat 1. Each fragment receives a bounded fade
    # event, so pause/rewind remains the PerformanceTimeline's responsibility.
    breakdown_step = next(
        step
        for step in composition.get_visual_pattern("pattern-fragment-field").steps
        if step.step_id == "step-conceal"
    )
    breakdown_events = []
    for index, layer in enumerate(fractured.created_layers):
        visual_event = VisualEvent(
            event_type="fade",
            object_id=layer.visual_object_id,
            time_domain="bar_beat",
            position={"bar": 3, "beat": 1},
            payload={
                "opacity": 0.12,
                "pattern_id": "pattern-fragment-field",
                "step_id": breakdown_step.step_id,
            },
            source_id="pattern-fragment-field",
            event_id=f"fragment-breakdown-{index + 1:02d}",
        )
        timeline_event = PerformanceTimelineEvent(
            event_id=f"timeline-fragment-breakdown-{index + 1:02d}",
            bar=3,
            beat=1,
            event_type="visual_event",
            label=f"Fragment breakdown {index + 1:02d}",
            payload={"event": visual_event.to_dict()},
        )
        timeline.add_event(timeline_event)
        breakdown_events.append(timeline_event)

    breakdown_due = timeline.tick(3, 1, 4)
    if len(breakdown_due) != len(fractured.created_layers):
        raise RuntimeError("The authored FragmentField breakdown events did not fire.")
    for timeline_event in breakdown_due:
        if timeline_event.event_type != "visual_event":
            raise RuntimeError("Unexpected timeline event in FragmentField breakdown.")
        executed, message = operations.execute_visual_event(
            VisualEvent.from_dict(timeline_event.payload["event"])
        )
        if not executed:
            raise RuntimeError(f"Fragment breakdown event failed: {message}")
    if any(
        composition.get_layer(layer.id).opacity > 0.12
        for layer in fractured.created_layers
    ):
        raise RuntimeError("The FragmentField breakdown did not reduce fragment opacity.")

    return_rules = [
        VisualVariationRule(
            path="parameters.position_x",
            mode="uniform",
            value_type="number",
            minimum=0.24,
            maximum=0.76,
        ),
        VisualVariationRule(
            path="parameters.position_y",
            mode="uniform",
            value_type="number",
            minimum=0.24,
            maximum=0.76,
        ),
    ]
    returned = operations.motif_return(
        "motif-fragment-field",
        "fragment-object",
        Layer(
            name="FragmentField · return",
            source_type="generator",
            generator_type="geometry",
            generator_settings={},
            position=(0.5, 0.5),
        ),
        rules=return_rules,
        seed_salt=505,
    )

    # Lock the Anchor and verify that the timeline's automated VisualEvent
    # executor cannot mutate it after the lock commits.
    manager.update_layer(anchor_layer.id, locked=True)
    locked_event = VisualEvent(
        event_type="conceal",
        object_id="anchor-object",
        time_domain="bar_beat",
        position={"bar": 1, "beat": 2},
        source_id="lock-acceptance",
    )
    locked_success, locked_message = operations.execute_visual_event(locked_event)
    locked_mutation_rejected = not locked_success and "locked" in locked_message
    if not locked_mutation_rejected:
        raise RuntimeError("A locked Anchor accepted an automated timeline mutation.")

    return {
        "composition": composition,
        "variation_values": dict(returned.variation.values),
        "fracture_positions": [list(layer.position) for layer in fractured.created_layers],
        "entry_event_id": due[0].payload["event"]["event_id"],
        "locked_mutation_rejected": locked_mutation_rejected,
        "audition_restored": audition_restored,
        "breakdown_event_count": len(breakdown_due),
        "anchor_visible": composition.get_layer(anchor_layer.id).visible,
        "fragment_count": len(fractured.created_layers),
    }


def main() -> None:
    first = run_sequence()
    second = run_sequence()
    first_composition = first.pop("composition")
    second_composition = second.pop("composition")
    deterministic = (
        first["variation_values"] == second["variation_values"]
        and first["fracture_positions"] == second["fracture_positions"]
    )
    payload = {
        **first,
        "deterministic_replay": deterministic,
        "motif_count": len(first_composition.visual_motifs),
        "gesture_count": len(first_composition.motion_gestures),
        "pattern_count": len(first_composition.visual_patterns),
        "object_count": len(first_composition.visual_objects),
        "round_trip_preserves_variation": (
            Composition.from_dict(first_composition.to_dict())
            .get_visual_objects_for_motif("motif-fragment-field")[-1]
            .lineage.variation_values
            == first["variation_values"]
        ),
        "second_replay_object_count": len(second_composition.visual_objects),
    }
    if not deterministic:
        raise RuntimeError("The Anchor / FragmentField sequence was not reproducible.")
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
