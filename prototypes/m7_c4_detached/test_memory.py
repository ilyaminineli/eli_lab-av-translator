import pytest

from director import (
    CandidateSession,
    CandidateStatus,
    DetachedDirector,
    ObjectSnapshot,
    PlanningSnapshot,
    SandboxObject,
    SandboxState,
    VisualIntent,
)
from memory import VisualMemory, commit_with_memory


def _snapshot(revision=1, trigger="phrase-a", phrase="phrase-a"):
    return PlanningSnapshot(
        composition_revision=revision,
        trigger_id=trigger,
        source_class="authored_music",
        source_confidence=0.98,
        intent=VisualIntent(
            trigger_id=trigger,
            proposition="Preserve the anchor and shape phrase-level visual return.",
            target_activity=0.75,
            target_density=0.6,
            variation_target=0.1,
        ),
        current_density=0.65,
        resource_budget=0.8,
        seed=909,
        mode="assisted",
        work_id="work-alpha",
        track_id="track-alpha",
        scene_id="scene-alpha",
        phrase_id=phrase,
        objects=(
            ObjectSnapshot("Anchor", 0.5, role="anchor"),
            ObjectSnapshot("FragmentField", 0.25, role="support"),
        ),
    )


def _commit(snapshot):
    director = DetachedDirector()
    plan = director.plan(snapshot)
    candidate = next(
        item for item in plan.candidates
        if item.candidate_id == plan.decision.selected_candidate_id
    )
    validation = next(
        item for item in plan.validations
        if item.candidate_id == candidate.candidate_id
    )
    session = CandidateSession(candidate, validation)
    session.accept()
    state = SandboxState(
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
    session.commit(state)
    decision = next(
        DetachedDirector().plan(snapshot).decision
        for _ in range(1)
    )
    # The helper selects the planner's decision candidate; the session must match it.
    assert session.candidate.candidate_id == decision.selected_candidate_id
    return session, decision


def test_memory_rejects_preview_or_rejected_candidates():
    snapshot = _snapshot()
    plan = DetachedDirector().plan(snapshot)
    candidate = next(item for item in plan.candidates if item.kind != "hold")
    validation = next(item for item in plan.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    session.preview()
    memory = VisualMemory()

    with pytest.raises(ValueError, match="Only a committed"):
        memory.record_committed(snapshot, plan.decision, session)
    session.reject("Performer chose to hold.")
    with pytest.raises(ValueError, match="Only a committed"):
        memory.record_committed(snapshot, plan.decision, session)
    assert memory.counts() == {"immediate": 0, "track": 0, "work": 0}


def test_memory_records_a_committed_decision_at_all_three_horizons():
    snapshot = _snapshot()
    plan = DetachedDirector().plan(snapshot)
    candidate = next(item for item in plan.candidates if item.candidate_id == plan.decision.selected_candidate_id)
    validation = next(item for item in plan.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    session.accept()
    state = SandboxState(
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
    session.commit(state)
    memory = VisualMemory()

    entries = memory.record_committed(snapshot, plan.decision, session)

    assert tuple(item.horizon for item in entries) == ("immediate", "track", "work")
    assert entries[0].horizon_key == "work-alpha/track-alpha/phrase-a"
    assert entries[1].horizon_key == "work-alpha/track-alpha"
    assert entries[2].horizon_key == "work-alpha"
    assert memory.counts() == {"immediate": 1, "track": 1, "work": 1}
    assert entries[2].decision_id == plan.decision.decision_id
    assert entries[2].evaluator_version == plan.decision.evaluator_version
    assert len(entries[2].score_vector) == 7
    assert entries[2].evaluation_evidence == plan.decision.evaluation_evidence


def test_memory_entry_is_idempotent_for_the_same_committed_decision():
    snapshot = _snapshot()
    plan = DetachedDirector().plan(snapshot)
    candidate = next(item for item in plan.candidates if item.candidate_id == plan.decision.selected_candidate_id)
    validation = next(item for item in plan.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    session.accept()
    session.commit(
        SandboxState(
            revision=snapshot.composition_revision,
            objects={
                item.object_id: SandboxObject(
                    item.activity, item.locked, set(item.manual_override_fields)
                )
                for item in snapshot.objects
            },
        )
    )
    memory = VisualMemory()
    first = memory.record_committed(snapshot, plan.decision, session)
    second = memory.record_committed(snapshot, plan.decision, session)
    assert first == second
    assert memory.counts() == {"immediate": 1, "track": 1, "work": 1}


def test_memory_has_deterministic_bounded_eviction_per_horizon():
    memory = VisualMemory(immediate_limit=2, track_limit=2, work_limit=2)
    for index in range(3):
        snapshot = _snapshot(
            revision=index + 1,
            trigger=f"phrase-event-{index}",
            phrase=f"phrase-{index}",
        )
        plan = DetachedDirector().plan(snapshot)
        candidate = next(item for item in plan.candidates if item.candidate_id == plan.decision.selected_candidate_id)
        validation = next(item for item in plan.validations if item.candidate_id == candidate.candidate_id)
        session = CandidateSession(candidate, validation)
        session.accept()
        session.commit(
            SandboxState(
                revision=snapshot.composition_revision,
                objects={
                    item.object_id: SandboxObject(
                        item.activity, item.locked, set(item.manual_override_fields)
                    )
                    for item in snapshot.objects
                },
            )
        )
        memory.record_committed(snapshot, plan.decision, session)

    assert memory.counts() == {"immediate": 2, "track": 2, "work": 2}
    assert [item.trigger_id for item in memory.immediate] == ["phrase-event-1", "phrase-event-2"]
    assert [item.trigger_id for item in memory.track] == ["phrase-event-1", "phrase-event-2"]
    assert [item.trigger_id for item in memory.work] == ["phrase-event-1", "phrase-event-2"]


def test_memory_round_trip_preserves_horizons_and_replay_provenance():
    snapshot = _snapshot()
    plan = DetachedDirector().plan(snapshot)
    candidate = next(item for item in plan.candidates if item.candidate_id == plan.decision.selected_candidate_id)
    validation = next(item for item in plan.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    session.accept()
    session.commit(
        SandboxState(
            revision=snapshot.composition_revision,
            objects={
                item.object_id: SandboxObject(
                    item.activity, item.locked, set(item.manual_override_fields)
                )
                for item in snapshot.objects
            },
        )
    )
    memory = VisualMemory()
    memory.record_committed(snapshot, plan.decision, session)

    restored = VisualMemory.from_dict(memory.to_dict())

    assert restored.to_dict() == memory.to_dict()
    assert restored.immediate[0].replay_fingerprint == plan.decision.replay_fingerprint
    assert (
        restored.immediate[0].stochastic_variation_used
        == plan.decision.stochastic_variation_used
    )


def test_memory_rejects_oversized_histories_and_unknown_schema():
    snapshot = _snapshot()
    plan = DetachedDirector().plan(snapshot)
    candidate = next(item for item in plan.candidates if item.candidate_id == plan.decision.selected_candidate_id)
    validation = next(item for item in plan.validations if item.candidate_id == candidate.candidate_id)
    session = CandidateSession(candidate, validation)
    session.accept()
    session.commit(
        SandboxState(
            revision=snapshot.composition_revision,
            objects={
                item.object_id: SandboxObject(
                    item.activity, item.locked, set(item.manual_override_fields)
                )
                for item in snapshot.objects
            },
        )
    )
    memory = VisualMemory(immediate_limit=1)
    memory.record_committed(snapshot, plan.decision, session)
    payload = memory.to_dict()
    payload["immediate"].append(payload["immediate"][0])
    with pytest.raises(ValueError, match="exceeds its limit"):
        VisualMemory.from_dict(payload)

    payload = memory.to_dict()
    payload["schema_version"] = 3
    with pytest.raises(ValueError, match="schema version"):
        VisualMemory.from_dict(payload)


def test_memory_module_has_no_application_clock_or_rendering_dependencies():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("memory.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_roots = {
        "core", "ui", "PySide6", "PyQt6", "OpenGL", "moderngl",
        "time", "threading", "asyncio", "sched", "socket", "urllib", "requests",
    }
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    assert imported.isdisjoint(forbidden_roots)


def test_memory_rejects_snapshot_with_changed_intent_even_when_intent_id_is_reused():
    from dataclasses import replace

    snapshot = _snapshot()
    session, decision = _commit(snapshot)
    changed_snapshot = replace(
        snapshot,
        intent=replace(snapshot.intent, target_activity=0.99),
    )
    memory = VisualMemory()

    with pytest.raises(ValueError, match="fingerprint"):
        memory.record_committed(changed_snapshot, decision, session)
    assert memory.counts() == {"immediate": 0, "track": 0, "work": 0}


def test_memory_rejects_unbounded_or_empty_identity_fields():
    snapshot = _snapshot()
    session, decision = _commit(snapshot)
    memory = VisualMemory()
    memory.record_committed(snapshot, decision, session)
    payload = memory.to_dict()

    payload["work"][0]["reason"] = ""
    with pytest.raises(ValueError, match="reason"):
        VisualMemory.from_dict(payload)

    payload = memory.to_dict()
    payload["track"][0]["object_ids"] = ["x" * 129]
    with pytest.raises(ValueError, match="bounded IDs"):
        VisualMemory.from_dict(payload)


def test_memory_rejects_scalar_values_for_sequence_fields():
    snapshot = _snapshot()
    session, decision = _commit(snapshot)
    memory = VisualMemory()
    memory.record_committed(snapshot, decision, session)
    payload = memory.to_dict()
    payload["work"][0]["object_ids"] = "Anchor"
    with pytest.raises(ValueError, match="object_ids must be a sequence"):
        VisualMemory.from_dict(payload)



def _pending_commit(snapshot):
    director = DetachedDirector()
    plan = director.plan(snapshot)
    candidate = next(
        item for item in plan.candidates
        if item.candidate_id == plan.decision.selected_candidate_id
    )
    validation = next(
        item for item in plan.validations
        if item.candidate_id == candidate.candidate_id
    )
    session = CandidateSession(candidate, validation)
    session.accept()
    state = SandboxState(
        revision=snapshot.composition_revision,
        objects={
            item.object_id: SandboxObject(
                item.activity,
                item.locked,
                set(item.manual_override_fields),
            )
            for item in snapshot.objects
        },
    )
    return plan.decision, session, state


def test_commit_and_memory_are_recorded_together_on_success():
    snapshot = _snapshot()
    decision, session, state = _pending_commit(snapshot)
    memory = VisualMemory()
    before_revision = state.revision

    result = commit_with_memory(snapshot, decision, session, state, memory)

    assert result.committed is True
    assert result.failure is None
    assert result.before_revision == before_revision
    assert result.after_revision == state.revision
    assert len(result.memory_entry_ids) == 3
    assert memory.counts() == {"immediate": 1, "track": 1, "work": 1}
    assert session.status is CandidateStatus.COMMITTED


def test_memory_failure_rolls_back_the_sandbox_commit_and_all_horizons():
    snapshot = _snapshot()
    decision, session, state = _pending_commit(snapshot)
    memory = VisualMemory()
    before_revision = state.revision
    before_objects = {
        key: (
            value.activity,
            value.locked,
            set(value.manual_override_fields),
        )
        for key, value in state.objects.items()
    }
    original_append = memory._append
    calls = 0

    def fail_after_one_horizon(entries, entry, capacity):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("synthetic memory persistence failure")
        original_append(entries, entry, capacity)

    memory._append = fail_after_one_horizon
    result = commit_with_memory(snapshot, decision, session, state, memory)

    assert result.committed is False
    assert result.failure is not None
    assert result.failure.stage == "memory"
    assert result.failure.fallback_action == "retain_last_valid_composition"
    assert result.failure.retained_revision == before_revision
    assert state.revision == before_revision
    assert {
        key: (
            value.activity,
            value.locked,
            set(value.manual_override_fields),
        )
        for key, value in state.objects.items()
    } == before_objects
    assert memory.counts() == {"immediate": 0, "track": 0, "work": 0}
    assert session.status is CandidateStatus.EXPIRED


def test_commit_failure_returns_structured_fallback_without_mutation():
    snapshot = _snapshot()
    decision, session, state = _pending_commit(snapshot)
    for change in session.candidate.changes:
        state.objects[change.object_id].locked = True
    before_revision = state.revision
    before_values = {key: value.activity for key, value in state.objects.items()}
    memory = VisualMemory()

    result = commit_with_memory(snapshot, decision, session, state, memory)

    assert result.committed is False
    assert result.failure is not None
    assert result.failure.stage == "commit"
    assert result.failure.error_type == "CandidateCommitError"
    assert result.failure.fallback_action == "retain_last_valid_composition"
    assert state.revision == before_revision
    assert {key: value.activity for key, value in state.objects.items()} == before_values
    assert memory.counts() == {"immediate": 0, "track": 0, "work": 0}
    assert session.status is CandidateStatus.EXPIRED
