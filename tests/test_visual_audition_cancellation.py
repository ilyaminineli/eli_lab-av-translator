from __future__ import annotations

from core.application import Application
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.layer_manager import LayerManager
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.visual_model import VisualEvent


def _application_with_layer() -> tuple[Application, str]:
    composition = Composition()
    layer = Layer(
        id="audition-cancel-layer",
        source_type="generator",
        generator_type="geometry",
        position=(0.2, 0.3),
        rotation=12.0,
        opacity=0.75,
    )
    composition.add_layer(layer)
    visual_object = composition.visual_object_for_layer(layer.id)
    assert visual_object is not None

    app = object.__new__(Application)
    app.composition = composition
    app.events = EventBus()
    app.performance_timeline = PerformanceTimeline()
    app.layer_manager = LayerManager(composition, app.events)
    return app, visual_object.object_id


def _add_move_audition_event(app: Application, object_id: str, audition_id: str) -> None:
    visual_event = VisualEvent(
        event_type="move",
        object_id=object_id,
        time_domain="bar_beat",
        position={"bar": 2, "beat": 1.0},
        payload={
            "position": [0.8, 0.7],
            "audition_id": audition_id,
            "pattern_id": "pattern-cancel",
        },
        source_id="visual_pattern_audition",
    )
    app.add_performance_timeline_event(
        PerformanceTimelineEvent(
            bar=2,
            beat=1,
            event_type="visual_event",
            label="Audition move",
            payload={"event": visual_event.to_dict()},
        )
    )


def test_cancelling_pattern_audition_removes_cues_and_restores_unchanged_layer() -> None:
    app, object_id = _application_with_layer()
    _add_move_audition_event(app, object_id, "audition-restore")
    timeline_event = app.performance_timeline.list_events()[0]

    success, _message = app._execute_visual_timeline_event(timeline_event)
    assert success
    assert app.composition.get_layer("audition-cancel-layer").position == (0.8, 0.7)
    assert "audition-restore" in app.composition.metadata["visual_auditions"]

    result = app.cancel_visual_pattern_audition("audition-restore")

    assert result == {
        "removed_events": 1,
        "restored_layers": 1,
        "skipped_layers": 0,
    }
    assert app.composition.get_layer("audition-cancel-layer").position == (0.2, 0.3)
    assert app.performance_timeline.list_events() == []
    assert "visual_auditions" not in app.composition.metadata


def test_audition_cancellation_does_not_overwrite_later_operator_changes() -> None:
    app, object_id = _application_with_layer()
    _add_move_audition_event(app, object_id, "audition-manual")
    timeline_event = app.performance_timeline.list_events()[0]
    app._execute_visual_timeline_event(timeline_event)

    app.layer_manager.update_layer(
        "audition-cancel-layer",
        position=(0.41, 0.52),
    )
    result = app.cancel_visual_pattern_audition("audition-manual")

    assert result["restored_layers"] == 0
    assert result["skipped_layers"] == 1
    assert app.composition.get_layer("audition-cancel-layer").position == (0.41, 0.52)


def test_audition_cancellation_never_restores_a_locked_layer() -> None:
    app, object_id = _application_with_layer()
    _add_move_audition_event(app, object_id, "audition-locked")
    timeline_event = app.performance_timeline.list_events()[0]
    app._execute_visual_timeline_event(timeline_event)

    app.layer_manager.update_layer("audition-cancel-layer", locked=True)
    result = app.cancel_visual_pattern_audition("audition-locked")

    assert result["restored_layers"] == 0
    assert result["skipped_layers"] == 1
    layer = app.composition.get_layer("audition-cancel-layer")
    assert layer.locked is True
    assert layer.position == (0.8, 0.7)
