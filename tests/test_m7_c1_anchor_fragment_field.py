from __future__ import annotations

import pytest

from core.application import Application
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.layer_manager import LayerManager
from core.performance_timeline import PerformanceTimeline
from core.project_manager import ProjectManager
from core.visual_audition import build_visual_pattern_audition
from core.visual_grammar import MotionGesture, VisualPattern, VisualPatternStep
from core.visual_model import VisualEvent, VisualIdentity, VisualMotif
from core.visual_operations import VisualOperationEngine
from core.visual_variation import VisualVariationRule


def _anchor_fragment_field() -> tuple[Composition, str, str]:
    composition = Composition(name="M7-C1 · Anchor / FragmentField")
    anchor = VisualMotif(
        motif_id="motif-anchor",
        name="Anchor",
        family="contour",
        identity=VisualIdentity(
            geometry_signature="seven-point-stable-contour",
            palette_identity="oxide-red",
            motion_identity="held-orbit",
            material_identity="solid-ink",
        ),
        parameters={"layer.opacity": 0.92},
        invariants={
            "identity.geometry_signature": "seven-point-stable-contour",
            "identity.motion_identity": "held-orbit",
        },
        seed=20261207,
    )
    fragment_field = VisualMotif(
        motif_id="motif-fragment-field",
        name="FragmentField",
        family="composite",
        identity=VisualIdentity(
            geometry_signature="seven-point-fragment",
            palette_identity="oxide-red",
            motion_identity="dispersive-drift",
            material_identity="granular-ink",
            traits={"fragment_family": "seven-point"},
        ),
        parameters={"scatter": 0.25},
        invariants={
            "identity.geometry_signature": "seven-point-fragment",
            "identity.traits.fragment_family": "seven-point",
        },
        allowed_variations=["parameters.scatter", "identity.palette_identity"],
        seed=7129,
    )
    composition.add_visual_motif(anchor)
    composition.add_visual_motif(fragment_field)

    anchor_layer = Layer(
        id="layer-anchor",
        name="Anchor",
        source_type="generator",
        generator_type="geometry",
        generator_settings={"shape": "polygon"},
        position=(0.5, 0.5),
        scale=(0.85, 0.85),
        opacity=0.92,
        z_index=10,
    )
    field_layer = Layer(
        id="layer-fragment-field",
        name="FragmentField",
        source_type="generator",
        generator_type="geometry",
        generator_settings={"shape": "polygon", "fragment_density": 0.25},
        position=(0.5, 0.5),
        scale=(0.65, 0.65),
        z_index=11,
    )
    composition.add_layer(anchor_layer)
    composition.add_layer(field_layer)
    anchor_object = composition.visual_object_for_layer(anchor_layer.id)
    field_object = composition.visual_object_for_layer(field_layer.id)
    assert anchor_object is not None and field_object is not None
    composition.bind_visual_object_to_motif(anchor_object.object_id, anchor.motif_id)
    composition.bind_visual_object_to_motif(
        field_object.object_id,
        fragment_field.motif_id,
    )

    gesture = MotionGesture(
        gesture_id="gesture-fragment-drift",
        name="Fragment drift",
        kind="translate",
        parameters={"dx": 0.12, "dy": -0.04},
        easing="smoothstep",
        reversible=True,
    )
    composition.add_motion_gesture(gesture)
    pattern = VisualPattern(
        pattern_id="pattern-fragment-entry",
        name="Fragment entry",
        family="fracture_repair",
        cycle_length=8,
        cycle_unit="beats",
        timing_basis="authored_music",
        seed=9182,
        steps=[
            VisualPatternStep(
                step_id="step-fragment-drift",
                gesture_id=gesture.gesture_id,
                start_fraction=0.25,
                duration_fraction=0.5,
                intensity=0.75,
            )
        ],
    )
    composition.add_visual_pattern(pattern)
    return composition, anchor_object.object_id, field_object.object_id


def _app_for_composition(composition: Composition) -> Application:
    app = object.__new__(Application)
    app.composition = composition
    app.events = EventBus()
    app.layer_manager = LayerManager(composition, app.events)
    app.performance_timeline = PerformanceTimeline()
    return app


def test_anchor_fragment_field_sequence_has_lineage_seed_lock_and_persistence(
    tmp_path,
) -> None:
    composition, anchor_id, field_id = _anchor_fragment_field()
    engine = VisualOperationEngine(composition)

    # Preserve the stable compositional anchor while the secondary field fractures.
    fracture = engine.fracture_visual_object(field_id)
    assert len(fracture.created_object_ids) == 4
    fragments = [
        composition.get_visual_object(object_id)
        for object_id in fracture.created_object_ids
    ]
    assert all(item.lineage.motif_id == "motif-fragment-field" for item in fragments)
    assert all(item.lineage.operation_id == fracture.operation_id for item in fragments)

    # Breakdown: conceal one selected fragment using the existing VisualEvent path.
    app = _app_for_composition(composition)
    selected_fragment = fragments[0]
    conceal = VisualEvent(
        event_type="conceal",
        object_id=selected_fragment.object_id,
    )
    success, _message = app._execute_visual_timeline_event(conceal and type(
        "TimelineEventAdapter",
        (),
        {"payload": {"event": conceal.to_dict()}},
    )())
    assert success
    hidden_layer = composition.get_layer(selected_fragment.layer_id)
    assert hidden_layer.visible is False

    # Return the same authored motif with a deterministic, explicitly allowed variation.
    variation_rule = VisualVariationRule(
        path="parameters.scatter",
        mode="uniform",
        minimum=0.1,
        maximum=0.4,
        value_type="number",
    )
    returned = engine.motif_return(
        [selected_fragment.object_id],
        "motif-fragment-field",
        rules=[variation_rule],
        pattern=composition.get_visual_pattern("pattern-fragment-entry"),
        seed_salt=41,
    )
    replayed = engine.motif_return(
        [selected_fragment.object_id],
        "motif-fragment-field",
        rules=[variation_rule],
        pattern=composition.get_visual_pattern("pattern-fragment-entry"),
        seed_salt=41,
    )
    returned_object = composition.get_visual_object(returned.created_object_ids[0])
    replayed_object = composition.get_visual_object(replayed.created_object_ids[0])
    assert returned.variation_ids == replayed.variation_ids
    assert returned_object.realization_parameters == replayed_object.realization_parameters
    assert returned_object.identity.geometry_signature == "seven-point-fragment"
    assert returned_object.identity.traits["fragment_family"] == "seven-point"
    assert returned_object.lineage.origin == "motif_return"
    assert returned_object.lineage.source_object_ids == [selected_fragment.object_id]

    # The anchor is operator-owned and protected from the same operation engine.
    anchor_layer = composition.get_layer("layer-anchor")
    anchor_layer.locked = True
    with pytest.raises(PermissionError, match="locked"):
        engine.duplicate_visual_object(anchor_id)

    # Every realization remains a distinct layer-backed object after save/load.
    path = tmp_path / "anchor-fragment-field.eliav"
    ProjectManager().save(path, composition)
    restored, _metadata = ProjectManager().load(path)
    assert restored.get_visual_motif("motif-anchor") is not None
    assert restored.get_visual_motif("motif-fragment-field") is not None
    assert restored.get_visual_object(returned.created_object_ids[0]).lineage.operation_id == returned.operation_id
    assert restored.get_visual_object(returned.created_object_ids[0]).variation_id == returned.variation_ids[0]
    assert restored.get_layer("layer-anchor").locked is True
    assert len(restored.layers) == len(restored.visual_objects)
    assert all(
        restored.get_layer(item.layer_id).visual_object_id == item.object_id
        for item in restored.visual_objects.values()
    )

    # A pattern audition is planned on the existing authored bar/beat domain.
    returned_id = returned.created_object_ids[0]
    plan = build_visual_pattern_audition(
        restored,
        "pattern-fragment-entry",
        returned_id,
        start_bar=2,
        start_beat=1,
        beats_per_bar=4,
    )
    assert len(plan.events) == 1
    assert plan.events[0].event_type == "visual_event"
    assert plan.events[0].payload["event"]["time_domain"] == "bar_beat"
