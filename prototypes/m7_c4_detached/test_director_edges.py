import pytest

from director import (
    _stable_seed,
    CandidateCommitError,
    CandidateSession,
    CandidateStatus,
    DetachedDirector,
    ObjectSnapshot,
    OperatingMode,
    PlanningSnapshot,
    SandboxObject,
    SandboxState,
    VisualIntent,
)


def _edge_snapshot(
    *,
    objects=None,
    confidence=0.95,
    density=0.72,
    density_target=0.45,
    resource_budget=0.6,
):
    return PlanningSnapshot(
        composition_revision=11,
        trigger_id="section-A/phrase-04",
        source_class="authored_music",
        source_confidence=confidence,
        intent=VisualIntent(
            trigger_id="section-A/phrase-04",
            proposition="Keep the anchor clear and preserve deliberate negative space.",
            target_activity=0.42,
            target_density=density_target,
            variation_target=0.12,
        ),
        current_density=density,
        resource_budget=resource_budget,
        seed=4096,
        mode="assisted",
        objects=tuple(objects or [
            ObjectSnapshot("anchor", 0.42, role="anchor"),
            ObjectSnapshot("fragment-field", 0.82, role="support"),
            ObjectSnapshot("trace", 0.69, role="support"),
        ]),
    )


def _sandbox(snapshot):
    return SandboxState(
        revision=snapshot.composition_revision,
        objects={
            item.object_id: SandboxObject(
                activity=item.activity,
                locked=item.locked,
                manual_override_fields=set(item.manual_override_fields),
            )
            for item in snapshot.objects
        },
    )


def _session_for_kind(snapshot, kind):
    director = DetachedDirector()
    plan = director.plan(snapshot)
    candidate = next(item for item in plan.candidates if item.kind == kind)
    validation = next(
        item for item in plan.validations
        if item.candidate_id == candidate.candidate_id
    )
    return CandidateSession(candidate, validation)


def test_hold_wins_when_authored_visual_target_is_already_satisfied():
    snapshot = _edge_snapshot(
        objects=[ObjectSnapshot("anchor", 0.42, role="anchor")],
        density=0.45,
        density_target=0.45,
    )
    result = DetachedDirector().plan(snapshot)
    assert result.decision.selected_action == "hold"
    assert "Hold selected" in result.decision.reason


def test_resource_budget_is_a_hard_gate_before_candidate_evaluation():
    snapshot = _edge_snapshot(resource_budget=0.02)
    result = DetachedDirector().plan(snapshot)
    candidate_kinds = {item.candidate_id: item.kind for item in result.candidates}
    assert [candidate_kinds[item.candidate_id] for item in result.evaluations] == ["hold"]
    assert result.decision.selected_action == "hold"
    rejected = [
        item for item in result.validations
        if not item.valid
    ]
    assert rejected
    assert any(
        "resource estimate exceeds" in reason
        for item in rejected
        for reason in item.reasons
    )


def test_commit_rechecks_a_lock_added_after_acceptance():
    snapshot = _edge_snapshot()
    session = _session_for_kind(snapshot, "adjust")
    state = _sandbox(snapshot)
    session.accept()
    state.objects[session.candidate.changes[0].object_id].locked = True

    with pytest.raises(CandidateCommitError, match="became locked"):
        session.commit(state)
    assert state.revision == snapshot.composition_revision
    assert all(
        state.objects[change.object_id].activity == change.before
        for change in session.candidate.changes
    )


def test_candidate_generation_has_a_stable_upper_bound():
    objects = [
        ObjectSnapshot(f"support-{index:02d}", 0.2 + index / 100.0)
        for index in range(32)
    ]
    snapshot = _edge_snapshot(objects=objects)
    first = DetachedDirector().generate_candidates(snapshot)
    second = DetachedDirector().generate_candidates(snapshot)
    assert len(first) <= 8
    assert first == second
    assert first[0].kind == "hold"


def test_snapshot_rejects_duplicate_object_identity():
    with pytest.raises(ValueError, match="unique"):
        _edge_snapshot(objects=[
            ObjectSnapshot("duplicate", 0.4),
            ObjectSnapshot("duplicate", 0.5),
        ])


def test_snapshot_rejects_excessive_object_count():
    objects = [
        ObjectSnapshot(f"object-{index:03d}", 0.4)
        for index in range(129)
    ]
    with pytest.raises(ValueError, match="limited to 128"):
        _edge_snapshot(objects=objects)


def test_stale_hold_expires_instead_of_recording_a_decision_for_old_state():
    snapshot = _edge_snapshot(confidence=0.1)
    result = DetachedDirector().plan(snapshot)
    candidate = result.candidates[0]
    validation = result.validations[0]
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    state.revision += 1
    session.accept()

    with pytest.raises(CandidateCommitError, match="revision changed"):
        session.commit(state)
    assert session.status == CandidateStatus.EXPIRED
    assert state.revision == snapshot.composition_revision + 1


def test_decision_contains_stable_snapshot_intent_target_override_and_undo_provenance():
    snapshot = _edge_snapshot(
        objects=[
            ObjectSnapshot("Anchor", 0.6, role="anchor", locked=True),
            ObjectSnapshot(
                "FragmentField",
                0.8,
                role="support",
                manual_override_fields=frozenset({"rotation"}),
            ),
        ]
    )
    first = DetachedDirector().plan(snapshot).decision
    second = DetachedDirector().plan(snapshot).decision

    assert first == second
    assert first.decision_id
    assert first.snapshot_id == second.snapshot_id
    assert first.intent_id == snapshot.intent.intent_id
    assert first.intent_proposition == snapshot.intent.proposition
    assert first.work_id == snapshot.work_id
    assert first.track_id == snapshot.track_id
    assert first.scene_id == snapshot.scene_id
    assert first.object_ids == ("Anchor", "FragmentField")
    assert "locked:Anchor" in first.override_state
    assert "override:FragmentField.rotation" in first.override_state
    assert first.target_object_ids == ("FragmentField",)
    assert len(first.parameter_changes) == 1
    assert first.undo_payload == first.parameter_changes
    assert first.replay_fingerprint == second.replay_fingerprint


def test_planner_has_no_application_clock_or_rendering_dependencies():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("director.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_roots = {
        "core",
        "ui",
        "PySide6",
        "PyQt6",
        "OpenGL",
        "moderngl",
        "time",
        "threading",
        "asyncio",
        "sched",
        "socket",
        "urllib",
        "requests",
    }
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    assert imported.isdisjoint(forbidden_roots)


def test_candidate_seed_is_stable_and_specific_to_target_change():
    snapshot = _edge_snapshot(objects=[
        ObjectSnapshot("first", 0.1),
        ObjectSnapshot("second", 0.8),
    ])
    director = DetachedDirector()
    first = director.generate_candidates(snapshot)
    second = director.generate_candidates(snapshot)

    first_adjust = {
        change.object_id: candidate.seed
        for candidate in first
        if candidate.kind == "adjust"
        for change in candidate.changes
    }
    second_adjust = {
        change.object_id: candidate.seed
        for candidate in second
        if candidate.kind == "adjust"
        for change in candidate.changes
    }
    assert first_adjust == second_adjust
    assert len(set(first_adjust.values())) == len(first_adjust)
    for object_id, candidate_seed in first_adjust.items():
        assert candidate_seed == _stable_seed(
            snapshot.seed,
            snapshot.trigger_id,
            snapshot.composition_revision,
            object_id,
            director.generator_version,
        )


@pytest.mark.parametrize("ownership", ["lock", "override"])
def test_undo_respects_late_performer_ownership(ownership):
    snapshot = _edge_snapshot()
    session = _session_for_kind(snapshot, "adjust")
    state = _sandbox(snapshot)
    session.accept()
    session.commit(state)
    change = session.candidate.changes[0]
    target = state.objects[change.object_id]
    if ownership == "lock":
        target.locked = True
    else:
        target.manual_override_fields.add(change.path)

    committed_value = target.activity
    committed_revision = state.revision
    with pytest.raises(CandidateCommitError, match="Undo is blocked"):
        session.undo(state)
    assert target.activity == committed_value
    assert state.revision == committed_revision
    assert session.status == CandidateStatus.COMMITTED


def test_snapshot_fingerprint_includes_authored_intent_and_operating_mode():
    from dataclasses import replace

    snapshot = _edge_snapshot()
    base = DetachedDirector().plan(snapshot).decision
    changed_intent = replace(
        snapshot,
        intent=replace(snapshot.intent, target_activity=0.93),
    )
    changed_mode = replace(snapshot, mode=OperatingMode.AUTOMATIC)

    assert DetachedDirector().plan(changed_intent).decision.snapshot_id != base.snapshot_id
    assert DetachedDirector().plan(changed_mode).decision.snapshot_id != base.snapshot_id


def test_decisions_explain_each_valid_candidate_with_versioned_score_evidence():
    snapshot = _edge_snapshot()
    result = DetachedDirector().plan(snapshot)
    evaluations = {item.candidate_id: item for item in result.evaluations}
    summaries = {item.candidate_id: item for item in result.decision.candidate_summaries}

    assert result.decision.evaluator_version
    assert result.decision.evaluation_evidence
    for candidate_id, summary in summaries.items():
        if summary.valid:
            assert candidate_id in evaluations
            assert summary.scores == evaluations[candidate_id].scores
            assert summary.evaluation_evidence == evaluations[candidate_id].evidence
            assert summary.evaluation_evidence
        else:
            assert summary.scores is None
            assert summary.evaluation_evidence == ()
    selected = evaluations[result.decision.selected_candidate_id]
    assert result.decision.evaluation_evidence == selected.evidence


def test_planner_does_not_use_stochastic_variation_without_permission():
    from dataclasses import replace

    snapshot = replace(_edge_snapshot(), stochastic_variation_allowed=False)
    first = DetachedDirector().generate_candidates(snapshot)
    second = DetachedDirector().generate_candidates(snapshot)
    adjustable = [item for item in first if item.kind == "adjust"]

    assert first == second
    assert adjustable
    assert all(item.stochastic_variation is False for item in adjustable)
    result = DetachedDirector().plan(snapshot)
    assert result.decision.stochastic_variation_used is False


def test_validation_rejects_stochastic_candidate_without_snapshot_permission():
    from dataclasses import replace

    snapshot = replace(_edge_snapshot(), stochastic_variation_allowed=False)
    director = DetachedDirector()
    candidate = next(item for item in director.generate_candidates(snapshot) if item.kind == "adjust")
    unauthorized = replace(candidate, stochastic_variation=True)
    validation = director.validate(snapshot, unauthorized)

    assert validation.valid is False
    assert any("stochastic variation is not authorized" in item for item in validation.reasons)
