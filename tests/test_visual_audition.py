from __future__ import annotations

import pytest

from core.composition import Composition, Layer
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.visual_audition import build_visual_pattern_audition
from core.visual_grammar import MotionGesture, VisualPattern, VisualPatternStep


def _composition_with_pattern(
    *,
    unit: str = "beats",
    kind: str = "translate",
) -> tuple[Composition, str, str]:
    composition = Composition()
    layer = Layer(
        id="audition-layer",
        name="Audition target",
        source_type="generator",
        generator_type="geometry",
        position=(0.25, 0.5),
        rotation=10.0,
        opacity=0.8,
    )
    composition.add_layer(layer)
    target = composition.visual_object_for_layer(layer.id)
    assert target is not None
    gesture = MotionGesture(
        gesture_id="gesture-primary",
        name="Primary gesture",
        kind=kind,
        parameters={"dx": 0.2, "dy": -0.1}
        if kind == "translate"
        else {"degrees": 30.0}
        if kind == "rotate"
        else {"opacity": 0.2}
        if kind == "opacity"
        else {},
    )
    composition.add_motion_gesture(gesture)
    pattern = VisualPattern(
        pattern_id="pattern-audition",
        name="Anchor phrase",
        family="call_and_response",
        cycle_length=8.0 if unit == "beats" else 2.0,
        cycle_unit=unit,
        timing_basis="authored_music",
        phase=0.0,
        steps=[
            VisualPatternStep(
                step_id="step-primary",
                gesture_id=gesture.gesture_id,
                start_fraction=0.5,
                duration_fraction=0.25,
                intensity=0.5,
            )
        ],
    )
    composition.add_visual_pattern(pattern)
    return composition, target.object_id, pattern.pattern_id


def test_audition_plan_quantizes_authored_beats_and_applies_intensity() -> None:
    composition, object_id, pattern_id = _composition_with_pattern()
    plan = build_visual_pattern_audition(
        composition,
        pattern_id,
        object_id,
        start_bar=3,
        start_beat=2,
        beats_per_bar=4,
    )

    assert len(plan.events) == 1
    event = plan.events[0]
    assert (event.bar, event.beat) == (4, 2)
    raw = event.payload["event"]
    assert raw["event_type"] == "move"
    assert raw["object_id"] == object_id
    assert raw["payload"]["audition_id"] == plan.audition_id
    assert raw["payload"]["pattern_id"] == pattern_id
    assert raw["payload"]["position"] == pytest.approx([0.35, 0.45])
    assert raw["payload"]["duration_fraction"] == pytest.approx(0.25)
    assert plan.executable_steps == 1
    assert plan.marker_steps == 0


def test_audition_plan_supports_bars_and_keeps_hold_as_noop_marker() -> None:
    composition, object_id, _ = _composition_with_pattern(
        unit="bars",
        kind="hold",
    )
    plan = build_visual_pattern_audition(
        composition,
        "pattern-audition",
        object_id,
        start_bar=5,
        start_beat=1,
        beats_per_bar=4,
    )

    event = plan.events[0]
    assert (event.bar, event.beat) == (6, 1)
    assert event.payload["event"]["event_type"] == "hold"
    assert event.payload["event"]["payload"]["marker_reason"] == "authored hold"
    assert plan.executable_steps == 0
    assert plan.marker_steps == 1


@pytest.mark.parametrize("kind,event_type", [("rotate", "rotate"), ("opacity", "fade")])
def test_audition_plan_maps_supported_single_layer_gestures(kind, event_type) -> None:
    composition, object_id, pattern_id = _composition_with_pattern(kind=kind)
    plan = build_visual_pattern_audition(composition, pattern_id, object_id)
    event = plan.events[0].payload["event"]

    assert event["event_type"] == event_type
    assert plan.executable_steps == 1
    assert plan.marker_steps == 0


def test_audition_rejects_visual_clock_patterns_and_locked_or_missing_targets() -> None:
    composition, object_id, pattern_id = _composition_with_pattern()
    pattern = composition.get_visual_pattern(pattern_id)
    pattern.cycle_unit = "seconds"
    pattern.timing_basis = "visual_clock"

    with pytest.raises(ValueError, match="authored musical beats or bars"):
        build_visual_pattern_audition(composition, pattern_id, object_id)

    pattern.cycle_unit = "beats"
    pattern.timing_basis = "authored_music"
    composition.get_layer("audition-layer").locked = True
    with pytest.raises(PermissionError, match="locked"):
        build_visual_pattern_audition(composition, pattern_id, object_id)
    with pytest.raises(KeyError, match="Unknown visual object"):
        build_visual_pattern_audition(composition, pattern_id, "missing-object")


def test_timeline_add_events_atomic_does_not_partially_append_invalid_batch() -> None:
    timeline = PerformanceTimeline()
    first = PerformanceTimelineEvent(
        event_id="first-event",
        bar=1,
        beat=1,
        event_type="phrase_marker",
        label="First",
    )
    invalid = PerformanceTimelineEvent(
        event_id="invalid-event",
        bar=1,
        beat=2,
        event_type="not-a-timeline-event",
        label="Invalid",
    )

    with pytest.raises(ValueError, match="Unknown timeline event type"):
        timeline.add_events_atomic([first, invalid])

    assert timeline.list_events() == []
    assert timeline.definition_revision == 0

def test_audition_move_payload_is_accepted_by_bounded_timeline_serializer() -> None:
    composition, object_id, pattern_id = _composition_with_pattern()
    plan = build_visual_pattern_audition(composition, pattern_id, object_id)
    timeline = PerformanceTimeline()

    event_ids = timeline.add_events_atomic(list(plan.events))

    assert len(event_ids) == 1
    restored = timeline.list_events()[0]
    assert restored.event_type == "visual_event"
    assert restored.payload["event"]["payload"]["position"] == pytest.approx(
        [0.35, 0.45]
    )


@pytest.mark.parametrize(
    "kind,parameters",
    [
        ("translate", {"dx": 0.26, "dy": 0.0}),
        ("rotate", {"degrees": 181.0}),
    ],
)
def test_audition_plan_rejects_motion_steps_outside_safe_envelope(
    kind: str,
    parameters: dict[str, float],
) -> None:
    composition, object_id, pattern_id = _composition_with_pattern(kind=kind)
    composition.get_motion_gesture("gesture-primary").parameters = parameters
    composition.visual_patterns[pattern_id].steps[0].intensity = 1.0

    with pytest.raises(ValueError, match="One-shot audition"):
        build_visual_pattern_audition(composition, pattern_id, object_id)
