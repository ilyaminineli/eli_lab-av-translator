from __future__ import annotations

import time
from collections import deque
from threading import Lock, Thread, get_ident
from types import SimpleNamespace

import pytest

from core.application import Application
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.layer_manager import LayerManager
from core.music_intelligence import (
    AudioObservation,
    MappingRule,
    MusicEvent,
    MusicIntelligenceEngine,
    VisualCue,
)
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.visual_grammar import MotionGesture, VisualPattern, VisualPatternStep
from core.visual_mutation_adapter import VisualMutationAdapter


def _app_with_target() -> tuple[Application, str]:
    composition = Composition()
    layer = Layer(
        id="mapped-object-layer",
        name="Mapped target",
        source_type="generator",
        generator_type="geometry",
        visible=False,
        opacity=0.4,
    )
    composition.add_layer(layer)
    visual_object = composition.visual_object_for_layer(layer.id)
    assert visual_object is not None

    app = object.__new__(Application)
    app._visual_input_thread_id = get_ident()
    app._visual_input_lock = Lock()
    app._pending_visual_score_inputs = deque()
    app._dropped_visual_score_inputs = 0
    app._total_dropped_visual_score_inputs = 0
    app.composition = composition
    app.events = EventBus()
    app.performance_timeline = PerformanceTimeline()
    app.layer_manager = LayerManager(composition, app.events)
    app.visual_mutation_adapter = VisualMutationAdapter(app.layer_manager)
    app.automation = SimpleNamespace(_manual_layer_until={})
    app.music_intelligence = MusicIntelligenceEngine(composition.visual_score)
    return app, visual_object.object_id


def _event(event_id: str = "mapped-event") -> MusicEvent:
    return MusicEvent(
        event_id=event_id,
        source_id="sonata",
        source_class="authored",
        event_type="motif_entry",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 4, "beat": 2, "beats_per_bar": 4},
        source_entity_id="motif-anchor",
        payload={"motif_id": "motif-anchor"},
    )


def test_application_schedules_authored_music_cue_on_existing_timeline_and_executes_it() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-reveal",
            source_type="music_event",
            source_key="motif_entry",
            source_classes=["authored"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="reveal",
            mode="event",
            intent="Reveal the anchor on authored motif entry",
        )
    )

    cues = app.submit_music_event(_event(), now_monotonic=100.0)

    assert len(cues) == 1
    assert cues[0].time_basis == "authored_music"
    scheduled = app.performance_timeline.list_events()
    assert len(scheduled) == 1
    assert scheduled[0].event_type == "visual_cue"
    assert scheduled[0].bar == 4
    assert scheduled[0].beat == 2
    success, message = app._execute_performance_timeline_event(scheduled[0])

    assert success is True
    assert "reveal applied" in message
    assert app.composition.get_layer("mapped-object-layer").visible is True


def test_application_applies_audio_observation_immediately_through_shared_mutation_adapter(
) -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-rms-opacity",
            source_type="audio_observation",
            source_key="rms",
            source_classes=["live_audio_observation"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="fade",
            mode="continuous",
            input_range=(0.0, 1.0),
            output_range=(0.0, 1.0),
            input_units="normalized_rms",
            output_units="opacity",
            update_rate_hz=30.0,
        )
    )
    observation = AudioObservation(
        observation_id="rms-observation",
        source_id="system-loopback",
        source_class="live_audio_observation",
        feature="rms",
        clock_domain="performance_monotonic",
        timestamp_monotonic=200.0,
        value=0.73,
        normalized_value=0.73,
        confidence=0.9,
    )

    cues = app.submit_audio_observation(observation, now_monotonic=200.01)

    assert len(cues) == 1
    assert cues[0].time_basis == "performance_monotonic"
    assert app.performance_timeline.list_events() == []
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.73


def test_application_audio_cue_respects_locked_and_manual_override_layers() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-fade",
            source_type="audio_observation",
            source_key="rms",
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="fade",
            mode="continuous",
            update_rate_hz=30,
        )
    )
    layer = app.composition.get_layer("mapped-object-layer")
    layer.locked = True
    observation = AudioObservation(
        observation_id="rms-locked",
        source_id="loopback",
        feature="rms",
        timestamp_monotonic=300.0,
        value=0.9,
    )
    cues = app.submit_audio_observation(observation, now_monotonic=300.01)
    assert len(cues) == 1
    assert layer.opacity == 0.4

    layer.locked = False
    app.automation._manual_layer_until[layer.id] = 400.0
    manual_observation = AudioObservation(
        observation_id="rms-manual",
        source_id="loopback",
        feature="rms",
        timestamp_monotonic=301.0,
        value=0.8,
    )
    app.submit_audio_observation(manual_observation, now_monotonic=301.01)
    assert layer.opacity == 0.4


def test_application_pattern_cue_reuses_existing_visual_timeline_for_audition() -> None:
    app, object_id = _app_with_target()
    gesture = MotionGesture(
        gesture_id="mapped-gesture",
        kind="translate",
        parameters={"dx": 0.1, "dy": 0.0},
    )
    app.composition.add_motion_gesture(gesture)
    pattern = VisualPattern(
        pattern_id="mapped-pattern",
        name="Mapped pattern",
        family="sparse_punctuation",
        cycle_length=4,
        cycle_unit="beats",
        timing_basis="authored_music",
        steps=[
            VisualPatternStep(
                gesture_id=gesture.gesture_id,
                start_fraction=0.5,
                duration_fraction=0.25,
                intensity=0.7,
            )
        ],
    )
    app.composition.add_visual_pattern(pattern)
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-pattern",
            source_type="music_event",
            source_key="motif_entry",
            source_classes=["authored"],
            target_type="visual_pattern",
            target_id=pattern.pattern_id,
            target_object_ids=[object_id],
            action="pattern_audition",
            mode="gesture",
        )
    )

    app.submit_music_event(_event("event-pattern"), now_monotonic=500.0)
    due = app.performance_timeline.list_events()[0]
    success, message = app._execute_performance_timeline_event(due)

    assert success is True
    assert "pattern audition scheduled" in message
    events = app.performance_timeline.list_events()
    assert len(events) == 2
    assert sum(item.event_type == "visual_cue" for item in events) == 1
    assert sum(item.event_type == "visual_event" for item in events) == 1


def test_application_engine_rebinds_to_recalled_composition_visual_score() -> None:
    app, _object_id = _app_with_target()
    composition = Composition()
    composition.visual_score.add_mapping_rule(
        MappingRule(
            mapping_id="recalled-rule",
            source_type="music_event",
            source_key="motif_entry",
            target_type="visual_object",
            target_id="new-target",
            action="reveal",
        )
    )
    app.composition = composition
    app._bind_music_intelligence()
    assert app.music_intelligence.score is app.composition.visual_score

def test_application_accepts_audio_hypothesis_with_review_provenance_and_safe_execution() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-accepted-audio",
            source_type="audio_observation",
            source_key="rms",
            source_classes=["offline_analysis_hypothesis"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="fade",
            mode="continuous",
            input_range=(0.0, 1.0),
            output_range=(0.0, 1.0),
            update_rate_hz=30.0,
        )
    )
    hypothesis = AudioObservation(
        observation_id="offline-rms-hypothesis",
        source_id="offline-analysis",
        source_class="offline_analysis_hypothesis",
        feature="rms",
        clock_domain="performance_monotonic",
        timestamp_monotonic=600.0,
        value=0.75,
        confidence=0.72,
        accepted=False,
        provenance={"method": "offline_rms"},
    )
    assert app.submit_audio_observation(
        hypothesis,
        now_monotonic=600.01,
    ) == []
    assert len(app.composition.visual_score.audio_hypotheses) == 1
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.4

    cues = app.accept_audio_hypothesis(
        hypothesis.observation_id,
        reviewer="operator",
        now_monotonic=600.02,
    )

    assert len(cues) == 1
    accepted = app.composition.visual_score.accepted_audio_hypotheses[0]
    assert accepted.source_class == "offline_analysis_hypothesis"
    assert accepted.accepted is True
    assert accepted.provenance["review_status"] == "accepted"
    assert accepted.provenance["reviewer"] == "operator"
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.75

def test_application_accepts_music_hypothesis_without_promoting_its_source_class() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-inferred-reveal",
            source_type="music_event",
            source_key="section_enter",
            source_classes=["offline_analysis_hypothesis"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="reveal",
            mode="structural",
        )
    )
    hypothesis = MusicEvent(
        event_id="offline-section-entry",
        source_id="offline-arrangement-analysis",
        source_class="offline_analysis_hypothesis",
        event_type="section_enter",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 16, "beat": 1, "beats_per_bar": 4},
        confidence=0.67,
        payload={"section_id": "breakdown"},
        provenance={"method": "offline_structure"},
    )
    assert app.submit_music_event(hypothesis, now_monotonic=700.0) == []
    assert len(app.composition.visual_score.music_hypotheses) == 1

    cues = app.accept_music_hypothesis(
        hypothesis.event_id,
        reviewer="operator",
        now_monotonic=701.0,
    )

    assert len(cues) == 1
    accepted = app.composition.visual_score.accepted_music_hypotheses[0]
    assert accepted.source_class == "offline_analysis_hypothesis"
    assert accepted.accepted is True
    assert accepted.provenance["review_status"] == "accepted"
    event = app.performance_timeline.list_events()[0]
    assert event.event_type == "visual_cue"
    cue_id = event.payload["cue_id"]
    stored_cue = next(
        cue for cue in app.composition.visual_score.cues if cue.cue_id == cue_id
    )
    assert stored_cue.source_class == "offline_analysis_hypothesis"
    assert event.payload["score_id"] == app.composition.visual_score.score_id

def test_axis_mapped_move_cue_updates_only_the_authored_axis_with_bounds() -> None:
    app, object_id = _app_with_target()
    layer = app.composition.get_layer("mapped-object-layer")
    layer.position = (0.2, 0.7)
    cue = VisualCue(
        source_id="sonata",
        source_class="authored",
        source_record_id="move-event",
        mapping_id="mapping-x",
        target_type="visual_object",
        target_id=object_id,
        target_object_ids=[object_id],
        action="move",
        mode="continuous",
        time_basis="performance_monotonic",
        timestamp_monotonic=800.0,
        value=0.82,
        units="normalized_position",
        payload={"axis": "x"},
    )

    success, _message = app._execute_visual_cue(cue)

    assert success is True
    assert app.composition.get_layer("mapped-object-layer").position == (0.82, 0.7)

def test_audio_timed_pattern_audition_is_rejected_without_authored_musical_clock() -> None:
    app, object_id = _app_with_target()
    cue = VisualCue(
        source_id="loopback",
        source_class="live_audio_observation",
        source_record_id="audio-pattern-cue",
        mapping_id="mapping-audio-pattern",
        target_type="visual_pattern",
        target_id="pattern-without-score-time",
        target_object_ids=[object_id],
        action="pattern_audition",
        mode="gesture",
        time_basis="performance_monotonic",
        timestamp_monotonic=900.0,
    )

    success, message = app._execute_visual_cue(cue)

    assert success is False
    assert "authored musical bar/beat time" in message

def test_explicit_performer_cue_can_override_automatic_window_and_reestablish_it() -> None:
    app, object_id = _app_with_target()
    layer = app.composition.get_layer("mapped-object-layer")
    app.automation._manual_layer_until[layer.id] = 10_000.0
    overridden: list[str] = []
    app.notify_layer_manual_override = lambda layer_id: overridden.append(layer_id)
    cue = VisualCue(
        source_id="performer-midi",
        source_class="performer",
        source_record_id="performer-fade",
        mapping_id="mapping-performer",
        target_type="visual_object",
        target_id=object_id,
        target_object_ids=[object_id],
        action="fade",
        mode="event",
        time_basis="performance_monotonic",
        timestamp_monotonic=1000.0,
        value=0.9,
        units="opacity",
    )

    success, _message = app._execute_visual_cue(cue)

    assert success is True
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.9
    assert overridden == [layer.id]

def test_timeline_visual_cue_event_requires_only_a_bounded_score_reference() -> None:
    from core.performance_timeline import PerformanceTimelineEvent

    event = PerformanceTimelineEvent(
        bar=4,
        beat=2,
        event_type="visual_cue",
        payload={"score_id": "score-1", "cue_id": "cue-1"},
    )
    assert event.payload == {"score_id": "score-1", "cue_id": "cue-1"}

    with pytest.raises(ValueError, match="requires a cue ID"):
        PerformanceTimelineEvent(
            bar=4,
            beat=2,
            event_type="visual_cue",
            payload={"score_id": "score-1"},
        )

def test_performer_music_event_flows_through_mapping_and_overrides_automatic_window() -> None:
    app, object_id = _app_with_target()
    layer = app.composition.get_layer("mapped-object-layer")
    app.automation._manual_layer_until[layer.id] = 10_000.0
    override_calls: list[str] = []
    app.notify_layer_manual_override = lambda layer_id: override_calls.append(layer_id)
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-performer-fade",
            source_type="performer_event",
            source_key="performer_cue",
            source_classes=["performer"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="fade",
            mode="continuous",
            source_value_key="value",
            input_range=(0.0, 1.0),
            output_range=(0.0, 1.0),
        )
    )
    event = MusicEvent(
        event_id="performer-fade-event",
        source_id="performer-midi",
        source_class="performer",
        event_type="performer_cue",
        clock_domain="performance_monotonic",
        timestamp_monotonic=1100.0,
        payload={"value": 0.91},
    )

    cues = app.submit_music_event(event, now_monotonic=1100.01)

    assert len(cues) == 1
    assert app.performance_timeline.list_events() == []
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.91
    assert override_calls == [layer.id]

def test_sonata_adapter_preserves_authored_bar_beat_and_provenance() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-sonata-motif",
            source_type="music_event",
            source_key="motif_entry",
            source_classes=["authored"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="reveal",
            mode="structural",
        )
    )

    cues = app.submit_sonata_music_event(
        "motif_entry",
        bar=32,
        beat=2.5,
        beats_per_bar=4,
        source_id="sonata-expanded",
        source_entity_id="motif-A",
        sequence=128,
        payload={"motif_id": "motif-A", "phrase_id": "phrase-8"},
        provenance={"sonata_track": "SONATA_expanded.rb"},
        now_monotonic=1200.0,
    )

    assert len(cues) == 1
    cue = cues[0]
    assert cue.source_class == "authored"
    assert cue.source_id == "sonata-expanded"
    assert cue.musical_position == {
        "bar": 32,
        "beat": 2.5,
        "beats_per_bar": 4,
    }
    assert cue.provenance["adapter"] == "application.submit_sonata_music_event"
    assert cue.provenance["sonata_track"] == "SONATA_expanded.rb"
    timeline_event = app.performance_timeline.list_events()[0]
    assert timeline_event.bar == 32
    assert timeline_event.beat == 3

def test_audio_feature_snapshot_adapter_maps_existing_rms_callback() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-snapshot-rms",
            source_type="audio_observation",
            source_key="rms",
            source_classes=["live_audio_observation"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="fade",
            mode="continuous",
            input_range=(0.0, 1.0),
            output_range=(0.0, 1.0),
            input_units="normalized",
            output_units="opacity",
            update_rate_hz=30.0,
        )
    )

    cues = app.submit_audio_feature_snapshot(
        {"rms": 0.68},
        source_id="system-loopback",
        timestamp_monotonic=1500.0,
        sequence=42,
        window_seconds=0.05,
        hop_seconds=0.025,
    )

    assert len(cues) == 1
    assert cues[0].source_class == "live_audio_observation"
    assert cues[0].value == 0.68
    assert cues[0].payload["window_seconds"] == 0.05
    assert cues[0].payload["hop_seconds"] == 0.025
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.68

def test_visual_cue_timeline_references_round_trip_without_embedding_cue_state() -> None:
    timeline = PerformanceTimeline()
    timeline.add_event(
        PerformanceTimelineEvent(
            bar=48,
            beat=1,
            event_type="visual_cue",
            label="Motif A",
            payload={"score_id": "score-roundtrip", "cue_id": "cue-roundtrip"},
        )
    )
    payload = timeline.to_dict()
    restored = PerformanceTimeline()
    restored.load_dict(payload)
    events = restored.list_events()

    assert len(events) == 1
    assert events[0].event_type == "visual_cue"
    assert events[0].payload == {
        "score_id": "score-roundtrip",
        "cue_id": "cue-roundtrip",
    }

def test_missing_or_mismatched_timeline_cue_reference_fails_safely() -> None:
    app, _object_id = _app_with_target()
    missing = PerformanceTimelineEvent(
        bar=2,
        beat=1,
        event_type="visual_cue",
        payload={
            "score_id": app.composition.visual_score.score_id,
            "cue_id": "missing-cue",
        },
    )
    success, message = app._execute_performance_timeline_event(missing)
    assert success is False
    assert "visual cue no longer exists" in message

    mismatched = PerformanceTimelineEvent(
        bar=2,
        beat=1,
        event_type="visual_cue",
        payload={"score_id": "different-score", "cue_id": "missing-cue"},
    )
    success, message = app._execute_performance_timeline_event(mismatched)
    assert success is False
    assert "different visual score" in message

def test_worker_thread_music_input_is_queued_until_existing_application_tick_drains() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-threaded-motif",
            source_type="music_event",
            source_key="motif_entry",
            source_classes=["authored"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="reveal",
            mode="event",
        )
    )
    app._visual_input_thread_id = get_ident()
    app._visual_input_lock = Lock()
    app._pending_visual_score_inputs = deque()
    app._dropped_visual_score_inputs = 0
    app._total_dropped_visual_score_inputs = 0
    event = MusicEvent(
        event_id="threaded-authored-event",
        source_id="sonata",
        source_class="authored",
        event_type="motif_entry",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 10, "beat": 1, "beats_per_bar": 4},
    )
    result_holder: list[object] = []

    worker = Thread(
        target=lambda: result_holder.append(
            app.submit_music_event(event, now_monotonic=150.0)
        )
    )
    worker.start()
    worker.join()

    assert result_holder == [[]]
    assert app.composition.visual_score.cues == []
    assert app.performance_timeline.list_events() == []
    assert app.drain_pending_visual_score_inputs(max_items=8) == 1
    assert len(app.composition.visual_score.cues) == 1
    assert len(app.performance_timeline.list_events()) == 1


def test_worker_thread_audio_input_is_queued_and_applied_only_on_application_thread() -> None:
    app, object_id = _app_with_target()
    app.add_music_mapping_rule(
        MappingRule(
            mapping_id="mapping-threaded-rms",
            source_type="audio_observation",
            source_key="rms",
            source_classes=["live_audio_observation"],
            target_type="visual_object",
            target_id=object_id,
            target_object_ids=[object_id],
            action="fade",
            mode="continuous",
            input_range=(0.0, 1.0),
            output_range=(0.0, 1.0),
            input_units="normalized",
            output_units="opacity",
            update_rate_hz=30.0,
        )
    )
    app._visual_input_thread_id = get_ident()
    app._visual_input_lock = Lock()
    app._pending_visual_score_inputs = deque()
    app._dropped_visual_score_inputs = 0
    app._total_dropped_visual_score_inputs = 0
    observation_stamp = time.monotonic()
    observation = AudioObservation(
        observation_id="threaded-rms",
        source_id="loopback",
        source_class="live_audio_observation",
        feature="rms",
        clock_domain="performance_monotonic",
        timestamp_monotonic=observation_stamp,
        value=0.81,
        normalized_value=0.81,
    )
    layer = app.composition.get_layer("mapped-object-layer")
    initial_opacity = layer.opacity
    worker = Thread(
        target=lambda: app.submit_audio_observation(
            observation,
            now_monotonic=observation_stamp + 0.01,
        )
    )
    worker.start()
    worker.join()

    assert layer.opacity == initial_opacity
    assert app.composition.visual_score.cues == []
    assert app.drain_pending_visual_score_inputs(max_items=8) == 1
    assert app.composition.get_layer("mapped-object-layer").opacity == 0.81


def test_visual_score_ingress_queue_is_bounded_and_reports_dropped_inputs() -> None:
    from core.application import MAX_PENDING_VISUAL_SCORE_INPUTS

    app, _object_id = _app_with_target()
    app._visual_input_thread_id = get_ident()
    app._visual_input_lock = Lock()
    app._pending_visual_score_inputs = deque()
    app._dropped_visual_score_inputs = 0
    app._total_dropped_visual_score_inputs = 0
    published: list[tuple[str, dict[str, object]]] = []
    original_publish = app.events.publish

    def capture_publish(event_type: str, **payload: object) -> None:
        published.append((event_type, payload))
        original_publish(event_type, **payload)

    app.events.publish = capture_publish
    for index in range(MAX_PENDING_VISUAL_SCORE_INPUTS + 3):
        app._enqueue_visual_score_input(
            "music_event",
            MusicEvent(
                event_id=f"queued-event-{index}",
                source_id="sonata",
                source_class="authored",
                event_type="motif_entry",
                clock_domain="authored_music_bar_beat",
                musical_position={"bar": index + 1, "beat": 1, "beats_per_bar": 4},
            ),
        )

    assert len(app._pending_visual_score_inputs) == MAX_PENDING_VISUAL_SCORE_INPUTS
    assert app._dropped_visual_score_inputs == 3
    assert app.visual_score_input_status() == {
        "pending": MAX_PENDING_VISUAL_SCORE_INPUTS,
        "dropped_total": 3,
        "queue_limit": MAX_PENDING_VISUAL_SCORE_INPUTS,
    }
    assert app._pending_visual_score_inputs[0][1].event_id == "queued-event-3"
    assert app.drain_pending_visual_score_inputs(max_items=1) == 1
    overflow_events = [
        payload
        for event_type, payload in published
        if event_type == "visual.score.input_overflow"
    ]
    assert overflow_events
    assert overflow_events[-1]["dropped_count"] == 3

def test_queue_overflow_protects_music_and_performer_events_from_audio_pressure() -> None:
    from core.application import MAX_PENDING_VISUAL_SCORE_INPUTS

    app, _object_id = _app_with_target()
    app._visual_input_thread_id = get_ident()
    app._visual_input_lock = Lock()
    app._pending_visual_score_inputs = deque()
    app._dropped_visual_score_inputs = 0
    app._total_dropped_visual_score_inputs = 0

    for index in range(MAX_PENDING_VISUAL_SCORE_INPUTS):
        app._enqueue_visual_score_input(
            "music_event",
            MusicEvent(
                event_id=f"music-priority-{index}",
                source_id="sonata",
                source_class="authored",
                event_type="motif_entry",
                clock_domain="authored_music_bar_beat",
                musical_position={"bar": index + 1, "beat": 1, "beats_per_bar": 4},
            ),
        )
    audio = AudioObservation(
        observation_id="low-priority-audio",
        source_id="loopback",
        source_class="live_audio_observation",
        feature="rms",
        clock_domain="performance_monotonic",
        timestamp_monotonic=time.monotonic(),
        value=0.8,
    )
    app._enqueue_visual_score_input("audio_observation", audio)

    assert len(app._pending_visual_score_inputs) == MAX_PENDING_VISUAL_SCORE_INPUTS
    assert all(kind == "music_event" for kind, _record in app._pending_visual_score_inputs)
    assert app.visual_score_input_status()["dropped_total"] == 1

    app._pending_visual_score_inputs.pop()
    app._enqueue_visual_score_input("audio_observation", audio)
    app._enqueue_visual_score_input(
        "music_event",
        MusicEvent(
            event_id="performer-priority",
            source_id="performer-midi",
            source_class="performer",
            event_type="performer_cue",
            clock_domain="performance_monotonic",
            timestamp_monotonic=time.monotonic(),
        ),
    )
    assert len(app._pending_visual_score_inputs) == MAX_PENDING_VISUAL_SCORE_INPUTS
    assert all(kind == "music_event" for kind, _record in app._pending_visual_score_inputs)
