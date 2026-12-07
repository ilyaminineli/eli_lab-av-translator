from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace

import pytest

from core.application import Application
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.layer_manager import LayerManager
from core.performance_environment import PerformanceScene, PerformanceSetStore
from core.performance_timeline import (
    PerformanceTimeline,
    PerformanceTimelineEvent,
)
from core.project_manager import ProjectManager
from core.visual_model import (
    VisualEvent,
    VisualIdentity,
    VisualLineage,
    VisualMotif,
    VisualObject,
)
from core.visual_operations import VisualCompositionOperations
from core.visual_variation import VisualVariationRule


def _composition_with_anchor(*, motif_reference: str = "anchor-motif"):
    composition = Composition()
    layer = Layer(
        id="anchor-layer",
        visual_object_id="anchor-object",
        name="Anchor",
        source_type="video",
        source_id="anchor-source",
        position=(0.5, 0.5),
        scale=(1.0, 1.0),
    )
    composition.add_layer(layer)
    motif = VisualMotif(
        motif_id="anchor-motif",
        name="Anchor",
        family="spatial",
        identity=VisualIdentity(
            geometry_signature="fixed-ring",
            palette_identity="monochrome",
            motion_identity="still",
            material_identity="line",
            traits={"axis": "vertical"},
        ),
        parameters={"position_x": 0.5},
        seed=901,
        invariants={"identity.geometry_signature": "fixed-ring"},
        allowed_variations=["parameters.position_x"],
    )
    if motif_reference == "anchor-motif":
        composition.add_visual_motif(motif)
    object_id = composition.visual_object_for_layer(layer.id).object_id
    if motif_reference is not None:
        visual_object = composition.get_visual_object(object_id)
        visual_object.lineage.motif_id = motif_reference
        visual_object.normalize()
    return composition, layer, motif


def _operations(composition: Composition) -> VisualCompositionOperations:
    return VisualCompositionOperations(LayerManager(composition))


def _variation_rule() -> list[VisualVariationRule]:
    return [
        VisualVariationRule(
            path="parameters.position_x",
            mode="uniform",
            value_type="number",
            minimum=0.2,
            maximum=0.8,
        )
    ]


def test_duplicate_creates_distinct_layer_and_object_with_explicit_motif_lineage():
    composition, source, motif = _composition_with_anchor()
    result = _operations(composition).duplicate(source.id)

    duplicate = result.created_layers[0]
    duplicate_object = composition.visual_object_for_layer(duplicate.id)
    source_object = composition.visual_object_for_layer(source.id)

    assert duplicate.id != source.id
    assert duplicate.visual_object_id != source.visual_object_id
    assert duplicate_object is not None and source_object is not None
    assert duplicate_object.lineage.motif_id == motif.motif_id
    assert duplicate_object.lineage.parent_object_id == source_object.object_id
    assert duplicate_object.lineage.source_object_ids == [source_object.object_id]
    assert duplicate_object.lineage.transformation == "duplicate"
    assert duplicate_object.lineage.operation_id == result.operation_id
    assert duplicate_object.layer_id == duplicate.id


def test_duplicate_preserves_an_unresolved_historical_motif_reference():
    composition, source, _ = _composition_with_anchor(
        motif_reference="historical-motif-not-loaded"
    )
    result = _operations(composition).duplicate(source.id)

    duplicate_object = composition.visual_object_for_layer(result.created_layers[0].id)
    assert duplicate_object is not None
    assert duplicate_object.lineage.motif_id == "historical-motif-not-loaded"
    assert "historical-motif-not-loaded" not in composition.visual_motifs


def test_fracture_has_bounded_deterministic_child_order_and_parent_lineage():
    first, source, _ = _composition_with_anchor()
    second, _, _ = _composition_with_anchor()

    one = _operations(first).fracture(source.id, 5, spread=0.2, seed=77)
    two = _operations(second).fracture(source.id, 5, spread=0.2, seed=77)

    one_positions = [item.position for item in one.created_layers]
    two_positions = [item.position for item in two.created_layers]
    assert one_positions == two_positions
    assert len(one.created_layers) == 5
    assert [item.name.rsplit(" ", 1)[-1] for item in one.created_layers] == [
        "01/05", "02/05", "03/05", "04/05", "05/05"
    ]
    for index, layer in enumerate(one.created_layers, start=1):
        child = first.visual_object_for_layer(layer.id)
        assert child is not None
        assert child.lineage.parent_object_id == "anchor-object"
        assert child.lineage.source_object_ids == ["anchor-object"]
        assert child.lineage.motif_id == "anchor-motif"
        assert child.lineage.transformation == "fracture"
        assert child.lineage.operation_parameters == {
            "seed": 77,
            "spread": 0.2,
            "child_index": index,
            "child_count": 5,
        }
        assert max(layer.scale) < 1.0


def test_fracture_rejects_unbounded_size_without_partial_commit():
    composition, source, _ = _composition_with_anchor()
    before_layers = composition.to_dict()["layers"]
    before_objects = composition.to_dict()["visual_objects"]

    with pytest.raises(ValueError, match="between 2 and 32"):
        _operations(composition).fracture(source.id, 33)

    assert composition.to_dict()["layers"] == before_layers
    assert composition.to_dict()["visual_objects"] == before_objects


def test_assemble_records_all_sources_without_implicitly_assigning_motif():
    composition, anchor, _ = _composition_with_anchor()
    fragment = Layer(
        id="fragment-layer",
        visual_object_id="fragment-object",
        name="Fragment",
        source_type="video",
        source_id="fragment-source",
    )
    composition.add_layer(fragment)

    result = _operations(composition).assemble(
        [anchor.id, fragment.id],
        Layer(name="assembled", source_type="generator", generator_type="grid"),
    )
    assembled = composition.visual_object_for_layer(result.created_layers[0].id)

    assert assembled is not None
    assert assembled.lineage.transformation == "assemble"
    assert assembled.lineage.parent_object_id is None
    assert assembled.lineage.source_object_ids == ["anchor-object", "fragment-object"]
    assert assembled.lineage.motif_id is None


def test_assemble_only_binds_a_motif_when_explicitly_requested():
    composition, anchor, motif = _composition_with_anchor()
    fragment = Layer(
        id="fragment-layer",
        visual_object_id="fragment-object",
        name="Fragment",
        source_type="video",
        source_id="fragment-source",
    )
    composition.add_layer(fragment)

    result = _operations(composition).assemble(
        [anchor.id, fragment.id],
        Layer(name="assembled", source_type="video", source_id="mix"),
        motif_id=motif.motif_id,
    )
    assembled = composition.visual_object_for_layer(result.created_layers[0].id)
    assert assembled is not None
    assert assembled.lineage.motif_id == motif.motif_id
    assert assembled.identity.geometry_signature == motif.identity.geometry_signature


def test_motif_return_preserves_invariants_and_records_seeded_variation():
    composition, _, motif = _composition_with_anchor()
    operations = _operations(composition)
    template = Layer(name="return", source_type="video", source_id="return-source")

    first = operations.motif_return(
        motif.motif_id,
        "anchor-object",
        template,
        rules=_variation_rule(),
        seed_salt=23,
    )
    second = operations.motif_return(
        motif.motif_id,
        "anchor-object",
        template,
        rules=_variation_rule(),
        seed_salt=23,
    )
    returned = composition.visual_object_for_layer(first.created_layers[0].id)
    assert returned is not None
    assert first.variation is not None and second.variation is not None
    assert first.variation.values == second.variation.values
    assert returned.identity.geometry_signature == motif.invariants[
        "identity.geometry_signature"
    ]
    assert returned.lineage.motif_id == motif.motif_id
    assert returned.lineage.parent_object_id == "anchor-object"
    assert returned.lineage.variation_id == first.variation.variation_id
    assert returned.lineage.variation_seed == first.variation.seed
    assert returned.lineage.variation_values == first.variation.values
    assert first.created_layers[0].position[0] == first.variation.values[
        "parameters.position_x"
    ]


def test_motif_return_rejects_unresolved_motif_and_unbound_source():
    composition, _, motif = _composition_with_anchor()
    operations = _operations(composition)

    with pytest.raises(ValueError, match="unresolved visual motif"):
        operations.motif_return("missing-motif", "anchor-object", Layer())

    unbound = composition.get_visual_object("anchor-object")
    unbound.lineage.motif_id = None
    with pytest.raises(ValueError, match="explicitly bound"):
        operations.motif_return(motif.motif_id, "anchor-object", Layer())


def test_missing_and_locked_sources_fail_without_creating_layers():
    composition, source, _ = _composition_with_anchor()
    operations = _operations(composition)
    original_count = len(composition.layers)

    with pytest.raises(KeyError):
        operations.duplicate("removed-layer")

    source.locked = True
    with pytest.raises(PermissionError, match="locked"):
        operations.fracture(source.id, 2)

    assert len(composition.layers) == original_count


def test_multi_layer_commit_rolls_back_all_candidates_when_later_pair_is_invalid():
    composition, _, _ = _composition_with_anchor()
    manager = LayerManager(composition)
    original_layers = deepcopy(composition.to_dict()["layers"])
    original_objects = deepcopy(composition.to_dict()["visual_objects"])

    first = Layer(id="new-layer", visual_object_id="new-object", source_type="video")
    second = Layer(id="new-layer", visual_object_id="other-object", source_type="video")
    first_object = VisualObject.from_layer(first)
    second_object = VisualObject.from_layer(second)

    with pytest.raises(ValueError, match="Layer id already exists"):
        manager.create_layers_atomic([first, second], [first_object, second_object])

    assert composition.to_dict()["layers"] == original_layers
    assert composition.to_dict()["visual_objects"] == original_objects


def test_operation_and_variation_provenance_round_trip_in_legacy_compatible_composition():
    composition, _, motif = _composition_with_anchor()
    result = _operations(composition).motif_return(
        motif.motif_id,
        "anchor-object",
        Layer(name="return", source_type="video", source_id="return-source"),
        rules=_variation_rule(),
        seed_salt=99,
    )
    restored = Composition.from_dict(composition.to_dict())
    item = restored.visual_object_for_layer(result.created_layers[0].id)

    assert item is not None
    assert item.lineage.operation_id == result.operation_id
    assert item.lineage.transformation == "motif_return"
    assert item.lineage.variation_id == result.variation.variation_id
    assert item.lineage.variation_values == result.variation.values
    assert restored.get_visual_motif(motif.motif_id) == motif


def test_visual_event_entry_uses_existing_timeline_event_and_layer_manager_boundary():
    composition, anchor, _ = _composition_with_anchor()
    operations = _operations(composition)
    anchor.visible = False
    event = VisualEvent(
        event_type="reveal",
        object_id="anchor-object",
        time_domain="bar_beat",
        position={"bar": 1, "beat": 1},
        source_id="test-entry",
    )

    success, message = operations.execute_visual_event(event)

    assert success is True
    assert "reveal applied" in message
    assert composition.get_layer(anchor.id).visible is True


def test_visual_event_executor_rejects_locked_or_missing_targets():
    composition, anchor, _ = _composition_with_anchor()
    operations = _operations(composition)
    event = VisualEvent(
        event_type="reveal",
        object_id="anchor-object",
        time_domain="bar_beat",
        position={"bar": 1, "beat": 1},
        source_id="test-entry",
    )
    anchor.locked = True
    success, message = operations.execute_visual_event(event)
    assert success is False and "locked" in message
    anchor.locked = False
    composition.remove_layer(anchor.id)
    success, message = operations.execute_visual_event(event)
    assert success is False and "no longer exists" in message


def test_commit_rechecks_source_revision_captured_before_candidate_staging():
    composition, source, _ = _composition_with_anchor()
    manager = LayerManager(composition)
    source_object = composition.visual_object_for_layer(source.id)
    expected = {source.id: (source_object.object_id, source_object.revision)}
    manager.update_layer(source.id, position=(0.6, 0.5))

    candidate = Layer(id="candidate-layer", visual_object_id="candidate-object")
    candidate_object = VisualObject.from_layer(candidate)
    with pytest.raises(RuntimeError, match="changed while the operation was staged"):
        manager.create_layers_atomic(
            [candidate],
            [candidate_object],
            source_expectations=expected,
        )
    assert composition.get_layer("candidate-layer") is None


def test_commit_rechecks_source_lock_after_candidate_staging():
    composition, source, _ = _composition_with_anchor()
    manager = LayerManager(composition)
    source_object = composition.visual_object_for_layer(source.id)
    expected = {source.id: (source_object.object_id, source_object.revision)}
    source.locked = True

    candidate = Layer(id="candidate-layer", visual_object_id="candidate-object")
    candidate_object = VisualObject.from_layer(candidate)
    with pytest.raises(PermissionError, match="locked"):
        manager.create_layers_atomic(
            [candidate],
            [candidate_object],
            source_expectations=expected,
        )
    assert composition.get_layer("candidate-layer") is None


def test_operation_lineage_and_variation_persist_through_project_set_and_embedded_scene(tmp_path):
    composition, _, motif = _composition_with_anchor()
    result = _operations(composition).motif_return(
        motif.motif_id,
        "anchor-object",
        Layer(name="return", source_type="video", source_id="return-source"),
        rules=_variation_rule(),
        seed_salt=808,
    )
    object_id = result.created_object_ids[0]

    project_path = tmp_path / "motif-operations.eliav"
    ProjectManager().save(project_path, composition)
    restored_project, _ = ProjectManager().load(project_path)
    project_object = restored_project.get_visual_object(object_id)
    assert project_object.lineage.variation_id == result.variation.variation_id
    assert project_object.lineage.operation_id == result.operation_id

    scene = PerformanceScene(
        scene_id="motif-operation-scene",
        label="Motif operation scene",
        snapshot={"composition": composition.to_dict(), "decks": []},
    )
    payload = PerformanceSetStore.build_payload(
        composition=composition.to_dict(),
        decks=[],
        effects={},
        automation_settings={},
        performance_settings={},
        scenes=[scene],
        midi_mappings=[],
    )
    set_path = tmp_path / "motif-operations.eliset"
    PerformanceSetStore.save(set_path, payload)
    restored_payload = PerformanceSetStore.load(set_path)
    restored_set = Composition.from_dict(restored_payload["composition"])
    set_object = restored_set.get_visual_object(object_id)
    assert set_object.lineage.variation_values == result.variation.values

    restored_scene = PerformanceScene(**restored_payload["scenes"][0])
    restored_scene.normalize()
    scene_composition = Composition.from_dict(restored_scene.snapshot["composition"])
    scene_object = scene_composition.get_visual_object(object_id)
    assert scene_object.lineage.variation_seed == result.variation.seed
    assert scene_object.lineage.transformation == "motif_return"


def test_legacy_lineage_payload_defaults_additive_operation_fields():
    restored = VisualLineage.from_dict(
        {
            "parent_object_id": None,
            "motif_id": "historical-motif",
            "origin": "legacy_import",
            "source_object_ids": [],
        }
    )
    assert restored.motif_id == "historical-motif"
    assert restored.operation_id is None
    assert restored.transformation is None
    assert restored.variation_id is None
    assert restored.variation_seed is None
    assert restored.variation_values == {}
    assert restored.operation_parameters == {}


def test_commit_rejects_source_removed_after_candidate_staging():
    composition, source, _ = _composition_with_anchor()
    manager = LayerManager(composition)
    source_object = composition.visual_object_for_layer(source.id)
    expected = {source.id: (source_object.object_id, source_object.revision)}
    composition.remove_layer(source.id)

    candidate = Layer(id="candidate-layer", visual_object_id="candidate-object")
    candidate_object = VisualObject.from_layer(candidate)
    with pytest.raises(KeyError, match="removed before commit"):
        manager.create_layers_atomic(
            [candidate],
            [candidate_object],
            source_expectations=expected,
        )
    assert composition.get_layer("candidate-layer") is None


def test_motif_return_rejects_unresolved_source_object_layer_association():
    composition, _, motif = _composition_with_anchor()
    source_object = composition.get_visual_object("anchor-object")
    source_object.layer_id = "deleted-layer"

    with pytest.raises(RuntimeError, match="no longer has a Layer"):
        _operations(composition).motif_return(
            motif.motif_id,
            source_object.object_id,
            Layer(),
        )


def test_fracture_parameters_survive_composition_round_trip():
    composition, source, _ = _composition_with_anchor()
    result = _operations(composition).fracture(
        source.id,
        3,
        spread=0.18,
        seed=456,
    )
    restored = Composition.from_dict(composition.to_dict())
    child = restored.visual_object_for_layer(result.created_layers[1].id)

    assert child.lineage.operation_parameters == {
        "seed": 456,
        "spread": 0.18,
        "child_index": 2,
        "child_count": 3,
    }


def test_external_timeline_pause_does_not_advance_and_rewind_replays_authored_visual_event():
    composition, anchor, _ = _composition_with_anchor()
    anchor.visible = False
    app = object.__new__(Application)
    app.composition = composition
    app.events = EventBus()
    app.layer_manager = LayerManager(composition, app.events)
    app.visual_operations = VisualCompositionOperations(app.layer_manager)
    app.performance_timeline = PerformanceTimeline()
    app.performance_control = SimpleNamespace(
        source_id="sonic_pi",
        transport_running=True,
        transport_paused=True,
        bpm=120.0,
        beats_per_bar=4,
    )
    app._external_clock_bar_at = 100.0
    app._timeline_external_anchor_bar = 1

    visual_event = VisualEvent(
        event_type="reveal",
        object_id="anchor-object",
        time_domain="bar_beat",
        position={"bar": 1, "beat": 2},
        source_id="pause-rewind-test",
        event_id="pause-rewind-visual",
    )
    app.performance_timeline.add_event(
        PerformanceTimelineEvent(
            event_id="pause-rewind-timeline",
            bar=1,
            beat=2,
            event_type="visual_event",
            label="Anchor reveal",
            payload={"event": visual_event.to_dict()},
        )
    )
    app.performance_timeline.arm(1, 1, transport_running=True)

    # A paused Sonic Pi transport does not tick or consume the event.
    app._tick_external_performance_timeline(now=100.5)
    assert composition.get_layer(anchor.id).visible is False
    assert app.performance_timeline.current_beat == 1

    # Resume at the same external position: the existing event fires once.
    app.performance_control.transport_paused = False
    app._tick_external_performance_timeline(now=100.5)
    assert composition.get_layer(anchor.id).visible is True

    # Advance, rewind before the event, then replay the same authored position.
    app.layer_manager.update_layer(anchor.id, visible=False)
    app._tick_external_performance_timeline(now=102.0)
    app._tick_external_performance_timeline(now=100.0)
    assert composition.get_layer(anchor.id).visible is False
    app._tick_external_performance_timeline(now=100.5)
    assert composition.get_layer(anchor.id).visible is True
