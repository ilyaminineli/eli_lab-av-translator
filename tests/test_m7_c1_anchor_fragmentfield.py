from __future__ import annotations

from examples.m7_c1_anchor_fragmentfield import run_sequence


def test_anchor_fragmentfield_example_is_reproducible_and_enforces_locks():
    first = run_sequence()
    second = run_sequence()

    assert first["variation_values"] == second["variation_values"]
    assert first["fracture_positions"] == second["fracture_positions"]
    assert first["breakdown_event_count"] == 6
    assert second["breakdown_event_count"] == 6
    assert first["fragment_count"] == 6
    assert first["audition_restored"] is True
    assert first["locked_mutation_rejected"] is True
    assert first["anchor_visible"] is True

    composition = first["composition"]
    anchor = composition.get_visual_object("anchor-object")
    assert anchor is not None
    assert anchor.lineage.motif_id == "motif-anchor"
    assert len(composition.get_visual_objects_for_motif("motif-fragment-field")) >= 8

    restored = type(composition).from_dict(composition.to_dict())
    returned = restored.get_visual_objects_for_motif("motif-fragment-field")[-1]
    assert returned.lineage.transformation == "motif_return"
    assert returned.lineage.variation_values == first["variation_values"]
