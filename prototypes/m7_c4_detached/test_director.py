import pytest

from director import (
    CandidateCommitError,
    CandidateSession,
    CandidateStatus,
    DetachedDirector,
    OperatingMode,
    ObjectSnapshot,
    PlanningSnapshot,
    SandboxObject,
    SandboxState,
    VisualIntent,
)


def _snapshot(
    *,
    revision=7,
    confidence=0.95,
    mode=OperatingMode.ASSISTED,
    objects=None,
    current_density=0.72,
    target_density=0.45,
):
    return PlanningSnapshot(
        composition_revision=revision,
        trigger_id="phrase-018",
        source_class="authored_music",
        source_confidence=confidence,
        intent=VisualIntent(
            trigger_id="phrase-018",
            proposition="Preserve the anchor while clearing secondary space.",
            target_activity=0.42,
            target_density=target_density,
            variation_target=0.12,
        ),
        current_density=current_density,
        resource_budget=0.6,
        seed=731,
        mode=mode,
        objects=tuple(objects or [
            ObjectSnapshot("anchor", 0.6, role="anchor"),
            ObjectSnapshot("fragment-field", 0.8, role="support"),
            ObjectSnapshot("trace", 0.7, role="support"),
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


def test_planning_is_deterministic_and_does_not_mutate_snapshot():
    snapshot = _snapshot()
    before = tuple(item.activity for item in snapshot.objects)
    director = DetachedDirector()

    first = director.plan(snapshot)
    second = director.plan(snapshot)

    assert first == second
    assert first.decision.seed == second.decision.seed
    assert first.decision.selected_candidate_id == second.decision.selected_candidate_id
    assert tuple(item.activity for item in snapshot.objects) == before
    assert first.candidates[0].kind == "hold"
    assert len(first.candidates) <= 8


def test_hold_is_valid_when_evidence_is_weak_or_mode_is_manual():
    weak = _snapshot(confidence=0.1)
    result = DetachedDirector().plan(weak)
    assert result.decision.selected_action == "hold"
    assert result.validations[0].valid
    assert "confidence" in result.decision.reason

    manual = _snapshot(mode=OperatingMode.MANUAL)
    manual_result = DetachedDirector().plan(manual)
    assert [item.kind for item in manual_result.candidates] == ["hold"]


def test_generator_respects_locked_and_manually_overridden_targets():
    snapshot = _snapshot(objects=[
        ObjectSnapshot("anchor", 0.6, role="anchor", locked=True),
        ObjectSnapshot("fragment", 0.8, manual_override_fields=frozenset({"activity"})),
    ])
    result = DetachedDirector().plan(snapshot)
    assert [item.kind for item in result.candidates] == ["hold"]
    assert result.decision.selected_action == "hold"


def test_preview_and_reject_never_mutate_sandbox():
    snapshot = _snapshot()
    result = DetachedDirector().plan(snapshot)
    candidate = next(item for item in result.candidates if item.kind == "adjust")
    validation = next(item for item in result.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    before = {key: value.activity for key, value in state.objects.items()}

    session.preview()
    assert session.status == CandidateStatus.PREVIEWED
    session.reject("Performer prefers the existing phrase.")
    assert session.status == CandidateStatus.REJECTED
    assert {key: value.activity for key, value in state.objects.items()} == before
    assert state.revision == snapshot.composition_revision


def test_commit_rechecks_override_and_lock_before_any_multi_object_write():
    snapshot = _snapshot()
    changes = tuple(
        change
        for item in DetachedDirector().generate_candidates(snapshot)
        if item.kind == "reduce_density"
        for change in item.changes
    )
    assert len(changes) >= 2
    director = DetachedDirector()
    candidate = director._candidate(
        snapshot, "reduce_density", changes, 0.12, "Reduce density across the support field."
    )
    validation = director.validate(snapshot, candidate)
    assert validation.valid
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    session.accept()

    # A late override on the second target must prevent the entire transaction.
    second_id = changes[1].object_id
    state.objects[second_id].manual_override_fields.add("activity")
    before = {key: value.activity for key, value in state.objects.items()}

    with pytest.raises(CandidateCommitError, match="Manual override"):
        session.commit(state)
    assert session.status == CandidateStatus.EXPIRED
    assert {key: value.activity for key, value in state.objects.items()} == before
    assert state.revision == snapshot.composition_revision


def test_stale_composition_revision_expires_candidate_without_mutation():
    snapshot = _snapshot()
    result = DetachedDirector().plan(snapshot)
    candidate = next(item for item in result.candidates if item.kind == "adjust")
    validation = next(item for item in result.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    state.revision += 1
    before = state.objects["fragment-field"].activity
    session.accept()

    with pytest.raises(CandidateCommitError, match="revision changed"):
        session.commit(state)
    assert session.status == CandidateStatus.EXPIRED
    assert state.objects["fragment-field"].activity == before


def test_commit_and_undo_are_explicit_and_reproducible():
    snapshot = _snapshot()
    result = DetachedDirector().plan(snapshot)
    candidate = next(item for item in result.candidates if item.kind == "adjust")
    validation = next(item for item in result.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    before = {key: value.activity for key, value in state.objects.items()}

    session.accept()
    session.commit(state)
    assert session.status == CandidateStatus.COMMITTED
    assert state.revision == snapshot.composition_revision + 1
    assert any(state.objects[key].activity != value for key, value in before.items())

    session.undo(state)
    assert session.status == CandidateStatus.UNDONE
    assert state.revision == snapshot.composition_revision + 2
    assert {key: value.activity for key, value in state.objects.items()} == before


def test_undo_refuses_to_overwrite_a_later_edit():
    snapshot = _snapshot()
    result = DetachedDirector().plan(snapshot)
    candidate = next(item for item in result.candidates if item.kind == "adjust")
    validation = next(item for item in result.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    session.accept()
    session.commit(state)

    state.revision += 1
    with pytest.raises(CandidateCommitError, match="later edit"):
        session.undo(state)
    assert session.status == CandidateStatus.COMMITTED


def test_hold_candidate_can_be_committed_as_an_explainable_noop():
    snapshot = _snapshot(confidence=0.2)
    result = DetachedDirector().plan(snapshot)
    candidate = result.candidates[0]
    validation = result.validations[0]
    session = CandidateSession(candidate, validation)
    state = _sandbox(snapshot)
    before = {key: value.activity for key, value in state.objects.items()}

    session.accept()
    session.commit(state)
    assert session.status == CandidateStatus.COMMITTED
    assert state.revision == snapshot.composition_revision
    assert {key: value.activity for key, value in state.objects.items()} == before
