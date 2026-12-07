import pytest

from planning_triggers import (
    ExternalPlanningEvent,
    TriggerKind,
    classify_planning_event,
)


def _event(kind, subtype, **kwargs):
    values = {
        "event_id": "event-001",
        "kind": kind,
        "subtype": subtype,
        "source_class": "authored",
        "source_owner": "performance_timeline",
        "external_sequence": 12,
    }
    values.update(kwargs)
    return ExternalPlanningEvent(**values)


@pytest.mark.parametrize(
    "subtype",
    ["section_enter", "phrase_enter", "motif_enter", "score_cue", "track_start"],
)
def test_authored_musical_structure_events_create_planning_opportunities(subtype):
    result = classify_planning_event(
        _event(TriggerKind.AUTHORED_MUSIC_EVENT, subtype)
    )
    assert result.request_planning is True
    assert result.hold_must_remain_available is True


@pytest.mark.parametrize(
    "kind,subtype",
    [
        (TriggerKind.COMPOSITION_REVISION, "revision_changed"),
        (TriggerKind.PERFORMER_ACTION, "lock_change"),
        (TriggerKind.PERFORMER_ACTION, "override_change"),
        (TriggerKind.PERFORMER_ACTION, "freeze_change"),
        (TriggerKind.PERFORMER_ACTION, "proposal_accept"),
        (TriggerKind.PERFORMER_ACTION, "proposal_reject"),
        (TriggerKind.SAFETY_OR_CAPABILITY_CHANGE, "safety_profile_change"),
        (TriggerKind.SAFETY_OR_CAPABILITY_CHANGE, "capability_change"),
        (TriggerKind.SAFETY_OR_CAPABILITY_CHANGE, "resource_pressure_band_change"),
        (TriggerKind.PERCEPTUAL_CHANGE, "threshold_crossed"),
        (TriggerKind.PERCEPTUAL_CHANGE, "estimate_invalidated"),
    ],
)
def test_meaningful_state_changes_create_planning_opportunities(kind, subtype):
    source_class = (
        "accepted_c2_estimate"
        if kind is TriggerKind.PERCEPTUAL_CHANGE
        else "authored"
    )
    result = classify_planning_event(
        _event(kind, subtype, source_class=source_class)
    )
    assert result.request_planning is True


def test_only_application_scheduler_can_emit_bounded_planning_tick():
    allowed = classify_planning_event(
        _event(
            TriggerKind.BOUNDED_PLANNING_TICK,
            "planning_opportunity",
            source_owner="application_scheduler",
        )
    )
    rejected = classify_planning_event(
        _event(
            TriggerKind.BOUNDED_PLANNING_TICK,
            "planning_opportunity",
            source_owner="director_timer",
        )
    )
    assert allowed.request_planning is True
    assert rejected.request_planning is False
    assert "Application scheduler" in rejected.reason


@pytest.mark.parametrize(
    "kind,subtype",
    [
        (TriggerKind.AUDIO_FRAME, "frame_received"),
        (TriggerKind.RENDER_FRAME, "frame_rendered"),
    ],
)
def test_raw_audio_and_render_frames_never_trigger_replanning(kind, subtype):
    result = classify_planning_event(_event(kind, subtype))
    assert result.request_planning is False
    assert "do not trigger replanning" in result.reason


def test_perceptual_event_requires_accepted_c2_source():
    result = classify_planning_event(
        _event(
            TriggerKind.PERCEPTUAL_CHANGE,
            "threshold_crossed",
            source_class="unaccepted_heuristic",
        )
    )
    assert result.request_planning is False
    assert "accepted C2 estimate" in result.reason


@pytest.mark.parametrize(
    "changes",
    [
        {"accepted": False},
        {"valid": False},
        {"duplicate": True},
        {"semantic_change": False},
    ],
)
def test_unaccepted_invalid_duplicate_or_nonsemantic_events_are_ignored(changes):
    result = classify_planning_event(
        _event(TriggerKind.AUTHORED_MUSIC_EVENT, "phrase_enter", **changes)
    )
    assert result.request_planning is False


def test_inferred_music_hypothesis_does_not_become_authored_trigger():
    result = classify_planning_event(
        _event(
            TriggerKind.AUTHORED_MUSIC_EVENT,
            "phrase_enter",
            source_class="inferred_hypothesis",
        )
    )
    assert result.request_planning is False


def test_event_classifier_has_no_clock_scheduler_or_application_imports():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("planning_triggers.py").read_text(encoding="utf-8")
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
