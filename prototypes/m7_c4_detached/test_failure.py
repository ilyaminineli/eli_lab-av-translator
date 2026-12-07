import pytest

from director import (
    DetachedDirector,
    ObjectSnapshot,
    PlanningSnapshot,
    SandboxObject,
    SandboxState,
    VisualIntent,
)
from failure import plan_with_fallback


def _inputs():
    snapshot = PlanningSnapshot(
        composition_revision=8,
        trigger_id="phrase-safe-01",
        source_class="authored_music",
        source_confidence=0.96,
        intent=VisualIntent(
            trigger_id="phrase-safe-01",
            proposition="Preserve the Anchor through the transition.",
            target_activity=0.7,
            target_density=0.6,
        ),
        current_density=0.62,
        resource_budget=0.7,
        seed=2026,
        mode="assisted",
        objects=(
            ObjectSnapshot("anchor", 0.5, role="anchor"),
            ObjectSnapshot("fragment", 0.8, role="support"),
        ),
    )
    state = SandboxState(
        revision=8,
        objects={
            "anchor": SandboxObject(0.5),
            "fragment": SandboxObject(0.8),
        },
    )
    return snapshot, state


def test_successful_planning_returns_a_plan_and_preserves_the_composition():
    snapshot, state = _inputs()
    before_revision = state.revision
    before_values = {key: value.activity for key, value in state.objects.items()}

    outcome = plan_with_fallback(snapshot, state)

    assert outcome.succeeded is True
    assert outcome.plan is not None
    assert outcome.failure is None
    assert state.revision == before_revision
    assert {key: value.activity for key, value in state.objects.items()} == before_values


def test_planning_exception_returns_structured_retain_last_valid_fallback():
    snapshot, state = _inputs()

    class BrokenPlanner:
        def plan(self, _snapshot):
            raise RuntimeError("injected planner failure")

    outcome = plan_with_fallback(snapshot, state, BrokenPlanner())
    assert outcome.succeeded is False
    assert outcome.plan is None
    assert outcome.failure is not None
    assert outcome.failure.stage == "planning"
    assert outcome.failure.error_type == "RuntimeError"
    assert outcome.failure.fallback_action == "retain_last_valid_composition"
    assert outcome.failure.retained_revision == snapshot.composition_revision
    assert state.revision == snapshot.composition_revision


def test_planner_mutation_is_detected_and_rolled_back():
    snapshot, state = _inputs()
    before = {key: value.activity for key, value in state.objects.items()}

    class MutatingPlanner:
        def plan(self, _snapshot):
            state.objects["anchor"].activity = 0.99
            state.revision += 1
            raise RuntimeError("failure after illegal write")

    outcome = plan_with_fallback(snapshot, state, MutatingPlanner())
    assert outcome.failure is not None
    assert outcome.failure.stage == "planning"
    assert state.revision == snapshot.composition_revision
    assert {key: value.activity for key, value in state.objects.items()} == before


def test_stale_snapshot_is_rejected_before_planning():
    snapshot, state = _inputs()
    state.revision += 1

    class NeverCalled:
        def plan(self, _snapshot):
            pytest.fail("stale snapshot must not reach the planner")

    outcome = plan_with_fallback(snapshot, state, NeverCalled())
    assert outcome.failure is not None
    assert outcome.failure.stage == "snapshot"
    assert outcome.failure.error_type == "StalePlanningSnapshot"
    assert outcome.failure.fallback_action == "retain_last_valid_composition"
    assert state.revision == snapshot.composition_revision
