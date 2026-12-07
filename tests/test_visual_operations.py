from __future__ import annotations

import pytest

from core.application import Application
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.performance_environment import PerformanceScene, PerformanceSetStore
from core.project_manager import ProjectManager
from core.visual_model import (
    VisualIdentity,
    VisualLineage,
    VisualMotif,
    VisualMutationContract,
)
from core.visual_operations import VisualOperationEngine
from core.visual_variation import VisualVariationRule


def _composition_with_motif(*, two_sources: bool = False) -> tuple[Composition, str, list[str]]:
    composition = Composition()
    motif = VisualMotif(
        motif_id="motif-anchor",
        name="Anchor",
        family="contour",
        identity=VisualIdentity(
            geometry_signature="seven-point-contour",
            palette_identity="oxide-red",
            motion_identity="slow-orbit",
            material_identity="ink",
            traits={"symmetry": "asymmetric"},
        ),
        parameters={"radius": 0.5, "period_beats": 8},
        invariants={
            "identity.geometry_signature": "seven-point-contour",
            "identity.motion_identity": "slow-orbit",
        },
        allowed_variations=["parameters.radius", "identity.palette_identity"],
        seed=8417,
    )
    composition.add_visual_motif(motif)
    object_ids: list[str] = []
    count = 2 if two_sources else 1
    for index in range(count):
        layer = Layer(
            id=f"layer-anchor-{index}",
            name=f"Anchor source {index + 1}",
            source_type="generator",
            generator_type="geometry",
            generator_settings={"shape": "polygon"},
            position=(0.35 + index * 0.3, 0.42 + index * 0.16),
            z_index=index,
        )
        composition.add_layer(layer)
        visual_object = composition.visual_object_for_layer(layer.id)
        assert visual_object is not None
        composition.bind_visual_object_to_motif(
            visual_object.object_id,
            motif.motif_id,
        )
        object_ids.append(visual_object.object_id)
    return composition, motif.motif_id, object_ids


def _registry_is_one_to_one(composition: Composition) -> None:
    assert len(composition.layers) == len(composition.visual_objects)
    assert {
        layer.visual_object_id for layer in composition.layers
    } == set(composition.visual_objects)
    for layer in composition.layers:
        item = composition.visual_objects[layer.visual_object_id]
        assert item.layer_id == layer.id
        assert item.object_id == layer.visual_object_id


def test_duplicate_creates_distinct_layer_and_preserves_explicit_motif_lineage() -> None:
    composition, motif_id, (source_id,) = _composition_with_motif()
    source_layer = composition.visual_object_for_layer("layer-anchor-0")
    assert source_layer is not None
    original_payload = composition.to_dict()

    receipt = VisualOperationEngine(composition).duplicate_visual_object(source_id)

    assert receipt.operation == "duplicate"
    assert receipt.source_object_ids == (source_id,)
    assert len(receipt.created_object_ids) == len(receipt.created_layer_ids) == 1
    child = composition.get_visual_object(receipt.created_object_ids[0])
    child_layer = composition.get_layer(receipt.created_layer_ids[0])
    assert child is not None and child_layer is not None
    assert child.object_id != source_id
    assert child.layer_id == child_layer.id
    assert child.lineage.parent_object_id == source_id
    assert child.lineage.source_object_ids == [source_id]
    assert child.lineage.motif_id == motif_id
    assert child.lineage.origin == "duplication"
    assert child.lineage.operation_id == receipt.operation_id
    assert child.lineage.transformation == "duplicate"
    assert child.lineage.operation_parameters == {
        "offset_x": 0.035,
        "offset_y": 0.035,
        "z_index": child_layer.z_index,
    }
    assert composition.get_visual_object(source_id) is not None
    assert composition.to_dict() != original_payload
    assert child_layer.locked is False
    _registry_is_one_to_one(composition)


def test_fracture_creates_ordered_spatial_fragments_with_shared_operation_lineage() -> None:
    composition, motif_id, (source_id,) = _composition_with_motif()
    receipt = VisualOperationEngine(composition).fracture_visual_object(source_id)

    assert len(receipt.created_object_ids) == 4
    children = [
        composition.get_visual_object(object_id)
        for object_id in receipt.created_object_ids
    ]
    assert all(item is not None for item in children)
    assert [item.lineage.origin for item in children] == ["fracture"] * 4
    assert all(item.lineage.parent_object_id == source_id for item in children)
    assert all(item.lineage.source_object_ids == [source_id] for item in children)
    assert all(item.lineage.motif_id == motif_id for item in children)
    assert all(item.lineage.operation_id == receipt.operation_id for item in children)
    assert all(item.lineage.transformation == "fracture" for item in children)
    assert [
        item.lineage.operation_parameters["child_index"] for item in children
    ] == [1, 2, 3, 4]
    assert all(
        item.lineage.operation_parameters["child_count"] == 4 for item in children
    )
    scales = [
        composition.get_layer(item.layer_id).scale
        for item in children
    ]
    assert len(set(scales)) == 1
    assert scales[0][0] < composition.get_layer("layer-anchor-0").scale[0]
    _registry_is_one_to_one(composition)


def test_assembly_creates_a_coordinated_non_destructive_realization_set() -> None:
    composition, motif_id, source_ids = _composition_with_motif(two_sources=True)
    receipt = VisualOperationEngine(composition).assemble_visual_objects(source_ids)

    assert len(receipt.created_object_ids) == 2
    assert all(composition.get_visual_object(value) is not None for value in source_ids)
    children = [
        composition.get_visual_object(object_id)
        for object_id in receipt.created_object_ids
    ]
    assert all(item.lineage.origin == "assembly" for item in children)
    assert all(item.lineage.source_object_ids == source_ids for item in children)
    assert all(item.lineage.operation_id == receipt.operation_id for item in children)
    assert all(item.lineage.motif_id == motif_id for item in children)
    assert all(item.lineage.transformation == "assemble" for item in children)
    assert all(
        item.lineage.operation_parameters["source_count"] == 2
        for item in children
    )
    child_positions = [
        composition.get_layer(item.layer_id).position
        for item in children
    ]
    assert child_positions[0] != child_positions[1]
    _registry_is_one_to_one(composition)


def test_assembly_requires_explicit_registered_motif_when_override_is_requested() -> None:
    composition, _motif_id, source_ids = _composition_with_motif(two_sources=True)
    before = composition.to_dict()

    with pytest.raises(ValueError, match="unknown visual motif"):
        VisualOperationEngine(composition).assemble_visual_objects(
            source_ids,
            motif_id="not-registered",
        )

    assert composition.to_dict() == before


def test_motif_return_adopts_motif_identity_and_persists_variation_provenance() -> None:
    composition, motif_id, (source_id,) = _composition_with_motif()
    engine = VisualOperationEngine(composition)
    rule = VisualVariationRule(
        path="parameters.radius",
        mode="uniform",
        minimum=0.2,
        maximum=0.8,
        value_type="number",
    )

    receipt = engine.motif_return(
        [source_id],
        motif_id,
        rules=[rule],
        seed_salt=19,
    )

    assert len(receipt.variation_ids) == 1
    child = composition.get_visual_object(receipt.created_object_ids[0])
    assert child is not None
    assert child.identity.geometry_signature == "seven-point-contour"
    assert child.identity.motion_identity == "slow-orbit"
    assert child.lineage.motif_id == motif_id
    assert child.lineage.origin == "motif_return"
    assert child.lineage.parent_object_id == source_id
    assert child.lineage.transformation == "motif_return"
    assert child.lineage.operation_parameters == {
        "seed_salt": 19,
        "variation_rule_count": 1,
    }
    assert child.variation_id == receipt.variation_ids[0]
    assert child.variation_seed is not None
    assert child.lineage.variation_values == {
        "parameters.radius": child.realization_parameters["radius"]
    }
    assert 0.2 <= child.realization_parameters["radius"] <= 0.8
    assert child.identity.geometry_signature == "seven-point-contour"
    assert child.identity.motion_identity == "slow-orbit"


def test_motif_return_is_reproducible_for_same_source_seed_and_rules() -> None:
    composition, motif_id, (source_id,) = _composition_with_motif()
    engine = VisualOperationEngine(composition)
    rule = VisualVariationRule(
        path="parameters.radius",
        mode="uniform",
        minimum=0.2,
        maximum=0.8,
        value_type="number",
    )

    first = engine.motif_return([source_id], motif_id, rules=[rule], seed_salt=25)
    second = engine.motif_return([source_id], motif_id, rules=[rule], seed_salt=25)
    first_object = composition.get_visual_object(first.created_object_ids[0])
    second_object = composition.get_visual_object(second.created_object_ids[0])

    assert first.variation_ids == second.variation_ids
    assert first_object.realization_parameters == second_object.realization_parameters
    assert first_object.variation_seed == second_object.variation_seed


def test_motif_return_rejects_unresolved_or_mismatched_membership_without_mutation() -> None:
    composition, motif_id, (source_id,) = _composition_with_motif()
    source = composition.get_visual_object(source_id)
    source.lineage.motif_id = "removed-motif"
    before = composition.to_dict()

    with pytest.raises(ValueError, match="not explicitly bound"):
        VisualOperationEngine(composition).motif_return([source_id], motif_id)

    assert composition.to_dict() == before


def test_operation_rejects_locked_and_missing_sources_without_mutation() -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    composition.get_layer("layer-anchor-0").locked = True
    before = composition.to_dict()
    engine = VisualOperationEngine(composition)

    with pytest.raises(PermissionError, match="locked"):
        engine.duplicate_visual_object(source_id)
    with pytest.raises(KeyError, match="Unknown visual object"):
        engine.duplicate_visual_object("missing-object")

    assert composition.to_dict() == before


def test_multi_output_operation_is_atomic_when_a_late_fragment_is_invalid() -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    before = composition.to_dict()

    with pytest.raises(ValueError, match="Unknown fracture fragment fields"):
        VisualOperationEngine(composition).fracture_visual_object(
            source_id,
            fragments=[
                {"offset": (-0.1, 0.0), "scale_factor": 0.5},
                {"offset": (0.1, 0.0), "unsupported": True},
            ],
        )

    assert composition.to_dict() == before


def test_mutation_contract_is_rechecked_before_visual_operation_commit() -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    source = composition.get_visual_object(source_id)
    source.mutation_contract = VisualMutationContract(allow=["position"])
    before = composition.to_dict()

    with pytest.raises(ValueError, match="not allowed"):
        VisualOperationEngine(composition).duplicate_visual_object(source_id)

    assert composition.to_dict() == before


def test_visual_operations_persist_operation_and_seed_provenance(tmp_path) -> None:
    composition, motif_id, (source_id,) = _composition_with_motif()
    receipt = VisualOperationEngine(composition).motif_return(
        [source_id],
        motif_id,
        rules=[
            VisualVariationRule(
                path="parameters.radius",
                mode="uniform",
                minimum=0.2,
                maximum=0.8,
                value_type="number",
            )
        ],
        seed_salt=71,
    )
    path = tmp_path / "visual-operations.eliav"
    ProjectManager().save(path, composition)
    restored, _ = ProjectManager().load(path)

    child = restored.get_visual_object(receipt.created_object_ids[0])
    assert child is not None
    assert child.lineage.operation_id == receipt.operation_id
    assert child.lineage.transformation == "motif_return"
    assert child.lineage.operation_parameters["seed_salt"] == 71
    assert child.variation_id == receipt.variation_ids[0]
    assert child.variation_seed is not None
    assert child.lineage.variation_values == {
        "parameters.radius": child.realization_parameters["radius"]
    }
    assert child.realization_parameters["radius"] == pytest.approx(
        composition.get_visual_object(child.object_id).realization_parameters["radius"]
    )
    _registry_is_one_to_one(restored)

    scene = PerformanceScene(
        scene_id="operation-scene",
        label="Operation scene",
        snapshot={"composition": composition.to_dict(), "decks": []},
    )
    set_payload = PerformanceSetStore.build_payload(
        composition=composition.to_dict(),
        decks=[],
        effects={},
        automation_settings={},
        performance_settings={},
        scenes=[scene],
        midi_mappings=[],
    )
    set_path = tmp_path / "visual-operations.eliset"
    PerformanceSetStore.save(set_path, set_payload)
    restored_set = PerformanceSetStore.load(set_path)
    set_composition = Composition.from_dict(restored_set["composition"])
    set_child = set_composition.get_visual_object(receipt.created_object_ids[0])
    assert set_child.lineage.operation_id == receipt.operation_id
    assert set_child.lineage.transformation == "motif_return"
    assert set_child.lineage.operation_parameters["seed_salt"] == 71
    assert set_child.variation_id == receipt.variation_ids[0]

    embedded = PerformanceScene(**restored_set["scenes"][0])
    embedded_composition = Composition.from_dict(
        embedded.snapshot["composition"]
    )
    embedded_child = embedded_composition.get_visual_object(
        receipt.created_object_ids[0]
    )
    assert embedded_child.lineage.operation_id == receipt.operation_id
    assert embedded_child.lineage.transformation == "motif_return"
    assert embedded_child.lineage.operation_parameters["seed_salt"] == 71
    assert embedded_child.variation_id == receipt.variation_ids[0]
    _registry_is_one_to_one(set_composition)
    _registry_is_one_to_one(embedded_composition)


def test_visual_operations_reject_application_owned_overlay_runtime_without_mutation() -> None:
    composition = Composition()
    layer = Layer(
        id="overlay-source",
        source_type="overlay",
        source_id="overlay:overlay-source",
        overlay_path="external-image.png",
        overlay_kind="image",
    )
    composition.add_layer(layer)
    visual_object = composition.visual_object_for_layer(layer.id)
    assert visual_object is not None
    before = composition.to_dict()

    with pytest.raises(ValueError, match="playback runtime is owned by Application"):
        VisualOperationEngine(composition).duplicate_visual_object(
            visual_object.object_id
        )

    assert composition.to_dict() == before

def test_application_registers_generator_operation_layers_with_runtime_services() -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    receipt = VisualOperationEngine(composition).duplicate_visual_object(source_id)

    automation_state: dict[str, object] = {}
    app = object.__new__(Application)
    app.composition = composition
    app.events = EventBus()
    app.automation = type(
        "AutomationStub",
        (),
        {"update_layers": lambda _self, layers: automation_state.update(layers=layers)},
    )()
    raster_requests: list[str] = []
    app._request_generator_raster = lambda layer: raster_requests.append(layer.id)

    app.on_visual_operation_committed(receipt)

    child_layer_id = receipt.created_layer_ids[0]
    child_layer = composition.get_layer(child_layer_id)
    assert child_layer is not None
    assert raster_requests == [child_layer_id]
    assert automation_state["layers"] is composition.layers
    assert child_layer.performance_modifiers


def test_legacy_lineage_payload_loads_with_empty_operation_provenance() -> None:
    lineage = VisualLineage.from_dict(
        {
            "parent_object_id": None,
            "motif_id": "historical-motif",
            "origin": "legacy_import",
            "source_object_ids": [],
            "operation_id": None,
        }
    )

    assert lineage.motif_id == "historical-motif"
    assert lineage.transformation is None
    assert lineage.operation_parameters == {}


def test_visual_operation_rejects_source_revision_changed_during_staging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    engine = VisualOperationEngine(composition)
    source = composition.get_visual_object(source_id)
    original_clone = engine._clone_pair

    def clone_then_revise(*args, **kwargs):
        pair = original_clone(*args, **kwargs)
        source.revision += 1
        return pair

    monkeypatch.setattr(engine, "_clone_pair", clone_then_revise)

    with pytest.raises(RuntimeError, match="changed while the operation was staged"):
        engine.duplicate_visual_object(source_id)

    assert len(composition.layers) == 1
    assert len(composition.visual_objects) == 1


def test_visual_operation_rechecks_source_lock_at_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    engine = VisualOperationEngine(composition)
    source_layer = composition.get_layer("layer-anchor-0")
    original_clone = engine._clone_pair

    def clone_then_lock(*args, **kwargs):
        pair = original_clone(*args, **kwargs)
        source_layer.locked = True
        return pair

    monkeypatch.setattr(engine, "_clone_pair", clone_then_lock)

    with pytest.raises(PermissionError, match="locked"):
        engine.duplicate_visual_object(source_id)

    assert len(composition.layers) == 1
    assert len(composition.visual_objects) == 1


def test_visual_operation_rejects_source_removed_during_staging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    composition, _motif_id, (source_id,) = _composition_with_motif()
    engine = VisualOperationEngine(composition)
    original_clone = engine._clone_pair

    def clone_then_remove(*args, **kwargs):
        pair = original_clone(*args, **kwargs)
        composition.remove_layer("layer-anchor-0")
        return pair

    monkeypatch.setattr(engine, "_clone_pair", clone_then_remove)

    with pytest.raises(KeyError, match="removed before commit"):
        engine.duplicate_visual_object(source_id)

    assert composition.layers == []
    assert composition.visual_objects == {}
