from dataclasses import replace

import pytest

from agency import authorize_candidate, authorize_override_release
from context_model import ControlLock, ParameterOverride
from director import (
    CandidateValidationResult,
    DetachedDirector,
    ObjectSnapshot,
    OperatingMode,
    PlanningSnapshot,
    VisualIntent,
)
from test_context_model import _snapshot as _full_snapshot


def _pair(
    *,
    mode=OperatingMode.ASSISTED,
    locks=(),
    overrides=(),
    freeze_scopes=(),
    allowed_strategies=("phrase-return", "density-subtraction"),
):
    full = _full_snapshot()
    full = replace(
        full,
        artist=replace(
            full.artist,
            operating_mode=mode,
            locks=tuple(locks),
            overrides=tuple(overrides),
            freeze_scopes=tuple(freeze_scopes),
            allowed_strategy_ids=tuple(allowed_strategies),
        ),
    )
    planning = PlanningSnapshot(
        composition_revision=full.composition_revision,
        trigger_id=full.trigger_id,
        source_class="authored_music",
        source_confidence=0.98,
        intent=VisualIntent(
            trigger_id=full.trigger_id,
            proposition="Keep the anchor stable while the secondary phrase returns.",
            target_activity=0.82,
            target_density=0.5,
            variation_target=0.1,
        ),
        current_density=0.7,
        resource_budget=0.8,
        seed=303,
        mode=mode,
        work_id=full.work_id,
        track_id=full.track_id,
        scene_id=full.visual.scene_id,
        phrase_id=full.musical.phrase_id,
        objects=(
            ObjectSnapshot("anchor-object", 0.5, role="anchor"),
            ObjectSnapshot("fragment-object", 0.25, role="support"),
        ),
    )
    plan = DetachedDirector().plan(planning)
    return full, planning, plan


def _candidate(plan, object_id="fragment-object"):
    candidate = next(
        item for item in plan.candidates
        if any(change.object_id == object_id for change in item.changes)
    )
    validation = next(
        item for item in plan.validations
        if item.candidate_id == candidate.candidate_id
    )
    return candidate, validation


@pytest.mark.parametrize("mode", [OperatingMode.MANUAL, OperatingMode.ASSISTED])
def test_manual_and_assisted_modes_never_auto_commit(mode):
    full, _, plan = _pair(mode=mode)
    if mode is OperatingMode.MANUAL:
        assert [item.kind for item in plan.candidates] == ["hold"]
        candidate = plan.candidates[0]
        validation = plan.validations[0]
    else:
        candidate, validation = _candidate(plan)
    result = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
        hybrid_auto_commit_strategies=("phrase-return",),
    )

    assert result.authorized_for_proposal is True
    assert result.auto_commit_allowed is False
    assert result.requires_performer_acceptance is (mode is OperatingMode.ASSISTED)


def test_hybrid_mode_auto_commits_only_explicitly_pre_authorized_strategies():
    full, _, plan = _pair(mode=OperatingMode.HYBRID)
    candidate, validation = _candidate(plan)

    allowed = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
        hybrid_auto_commit_strategies=("phrase-return",),
    )
    assisted = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="density-subtraction",
        safety_validation_passed=True,
        hybrid_auto_commit_strategies=("phrase-return",),
    )

    assert allowed.auto_commit_allowed is True
    assert allowed.requires_performer_acceptance is False
    assert assisted.auto_commit_allowed is False
    assert assisted.requires_performer_acceptance is True


def test_automatic_mode_still_requires_valid_authored_strategy_and_safety():
    full, _, plan = _pair(mode=OperatingMode.AUTOMATIC)
    candidate, validation = _candidate(plan)

    allowed = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    unsafe = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=False,
    )
    forbidden = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="unlisted-strategy",
        safety_validation_passed=True,
    )

    assert allowed.auto_commit_allowed is True
    assert unsafe.authorized_for_proposal is False
    assert "runtime safety validation has not passed" in unsafe.blockers
    assert forbidden.authorized_for_proposal is False


def test_freeze_blocks_a_candidate_even_when_automatic_mode_is_enabled():
    full, _, plan = _pair(
        mode=OperatingMode.AUTOMATIC,
        freeze_scopes=("scene:scene-main",),
    )
    candidate, validation = _candidate(plan)
    result = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    assert result.authorized_for_proposal is False
    assert "scene freeze is active" in result.blockers


def test_object_lock_blocks_mutation_of_that_object():
    full, _, plan = _pair(
        mode=OperatingMode.AUTOMATIC,
        locks=(ControlLock("anchor-object", "object"),),
    )
    candidate, validation = _candidate(plan, "anchor-object")
    result = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    assert result.authorized_for_proposal is False
    assert any("object lock is active" in item for item in result.blockers)


def test_parameter_override_blocks_only_its_owned_parameter():
    full, _, plan = _pair(
        mode=OperatingMode.AUTOMATIC,
        overrides=(
            ParameterOverride("fragment-object", "activity", "performer", True),
        ),
    )
    candidate, validation = _candidate(plan, "fragment-object")
    result = authorize_candidate(
        full,
        candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    assert result.authorized_for_proposal is False
    assert any("performer override owns fragment-object.activity" in item for item in result.blockers)


def test_candidate_with_invalid_validation_is_not_authorized():
    full, _, plan = _pair(mode=OperatingMode.AUTOMATIC)
    candidate, _ = _candidate(plan)
    invalid = CandidateValidationResult(
        candidate_id=candidate.candidate_id,
        valid=False,
        reasons=("synthetic safety failure",),
    )
    result = authorize_candidate(
        full,
        candidate,
        invalid,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    assert result.authorized_for_proposal is False
    assert "synthetic safety failure" in result.blockers


def test_hold_is_a_no_mutation_decision_not_an_automatic_commit():
    full, _, plan = _pair(mode=OperatingMode.AUTOMATIC)
    hold = plan.candidates[0]
    validation = next(
        item for item in plan.validations if item.candidate_id == hold.candidate_id
    )
    result = authorize_candidate(
        full,
        hold,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    assert result.authorized_for_proposal is True
    assert result.auto_commit_allowed is False
    assert result.requires_performer_acceptance is False


def test_override_release_requires_confirmation_and_never_reclaims_immediately():
    full, _, _ = _pair(
        mode=OperatingMode.AUTOMATIC,
        overrides=(
            ParameterOverride("fragment-object", "activity", "performer", True),
        ),
    )
    denied = authorize_override_release(
        full,
        target_id="fragment-object",
        parameter="activity",
        performer_confirmed=False,
    )
    released = authorize_override_release(
        full,
        target_id="fragment-object",
        parameter="activity",
        performer_confirmed=True,
    )

    assert denied.authorized is False
    assert released.authorized is True
    assert released.require_new_snapshot is True
    assert released.automatic_reclaim_immediately is False
    assert released.restoration_requires_new_proposal is True


def test_override_release_without_active_owner_is_rejected():
    full, _, _ = _pair(mode=OperatingMode.AUTOMATIC)
    result = authorize_override_release(
        full,
        target_id="fragment-object",
        parameter="activity",
        performer_confirmed=True,
    )
    assert result.authorized is False
    assert "No matching active performer override" in result.reason


def test_agency_module_has_no_application_clock_renderer_or_network_imports():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("agency.py").read_text(encoding="utf-8")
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


def test_agency_blocks_stochastic_candidate_without_authoring_permission():
    full, _, plan = _pair(mode=OperatingMode.AUTOMATIC)
    candidate, validation = _candidate(plan)
    full = replace(
        full,
        artist=replace(full.artist, stochastic_variation_allowed=False),
    )
    unauthorized_candidate = replace(candidate, stochastic_variation=True)
    result = authorize_candidate(
        full,
        unauthorized_candidate,
        validation,
        strategy_id="phrase-return",
        safety_validation_passed=True,
    )
    assert result.authorized_for_proposal is False
    assert any("stochastic variation is not authorized" in item for item in result.blockers)
