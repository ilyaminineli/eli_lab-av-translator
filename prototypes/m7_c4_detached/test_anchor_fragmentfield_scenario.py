"""Synthetic Anchor / FragmentField scenario; not real motif or score integration."""

from director import (
    DetachedDirector,
    ObjectSnapshot,
    OperatingMode,
    PlanningSnapshot,
    VisualIntent,
)


def _scenario_snapshot(
    *,
    trigger="phrase-return-12",
    confidence=0.96,
    density=0.42,
    density_target=0.42,
    target_activity=0.82,
    objects=None,
):
    return PlanningSnapshot(
        composition_revision=24,
        trigger_id=trigger,
        source_class="authored_music",
        source_confidence=confidence,
        intent=VisualIntent(
            trigger_id=trigger,
            proposition="The Anchor persists while FragmentField returns as a developed visual phrase.",
            target_activity=target_activity,
            target_density=density_target,
            variation_target=0.18,
        ),
        current_density=density,
        resource_budget=0.7,
        seed=20261207,
        mode=OperatingMode.ASSISTED,
        objects=tuple(objects or [
            ObjectSnapshot("Anchor", 0.56, role="anchor"),
            ObjectSnapshot("FragmentField", 0.18, role="support"),
        ]),
    )


def test_anchor_fragmentfield_phrase_return_proposal_is_seeded_and_repeatable():
    snapshot = _scenario_snapshot()
    director = DetachedDirector()

    first = director.plan(snapshot)
    second = director.plan(snapshot)

    assert first == second
    fragment_candidates = [
        item for item in first.candidates
        if item.kind == "adjust"
        and any(change.object_id == "FragmentField" for change in item.changes)
    ]
    assert fragment_candidates
    proposal = fragment_candidates[0]
    change = proposal.changes[0]
    assert change.object_id == "FragmentField"
    assert change.after != change.before
    assert proposal.seed == fragment_candidates[0].seed
    assert proposal.generator_version == director.generator_version


def test_breakdown_subtraction_proposal_omits_support_but_preserves_anchor():
    snapshot = _scenario_snapshot(
        trigger="breakdown-phrase-13",
        density=0.92,
        density_target=0.28,
        target_activity=0.42,
        objects=[
            ObjectSnapshot("Anchor", 0.62, role="anchor"),
            ObjectSnapshot("FragmentField", 0.88, role="support"),
            ObjectSnapshot("Trace", 0.76, role="support"),
        ],
    )
    candidates = DetachedDirector().generate_candidates(snapshot)
    subtraction = next(item for item in candidates if item.kind == "reduce_density")

    changed_ids = {change.object_id for change in subtraction.changes}
    assert changed_ids == {"FragmentField", "Trace"}
    assert "Anchor" not in changed_ids
    assert all(change.after < change.before for change in subtraction.changes)


def test_weak_phrase_evidence_produces_explainable_hold():
    snapshot = _scenario_snapshot(
        trigger="uncertain-return-14",
        confidence=0.12,
    )
    result = DetachedDirector().plan(snapshot)

    assert result.decision.selected_action == "hold"
    assert "confidence 0.12" in result.decision.reason
    assert "action threshold" in result.decision.reason
    assert result.decision.candidate_summaries[0].kind == "hold"
