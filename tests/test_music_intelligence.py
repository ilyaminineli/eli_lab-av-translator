from __future__ import annotations

import json
import math
from dataclasses import fields
from pathlib import Path

import pytest

from core.application import Application
from core.composition import Composition
from core.event_bus import EventBus
from core.music_intelligence import (
    AudioObservation,
    MappingRule,
    MusicEvent,
    MusicIntelligenceService,
    OfflineHypothesis,
    VisualScore,
)
from core.offline_music_analysis import FeatureNoveltyHypothesisProvider
from core.osc_protocol import OSCProtocolAdapter
from core.performance_control import PerformanceControlState
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.performance_transport import InternalTransport
from core.project_manager import ProjectManager
from core.visual_model import VisualMotif


def music_event(
    event_id: str = "event-001",
    *,
    event_kind: str = "motif_enter",
    source_class: str | None = None,
    clock_domain: str = "bar_beat",
    musical_time: dict[str, int | float] | None = None,
    payload: dict[str, object] | None = None,
    replay_policy: str = "per_pass",
    duplicate_policy: str = "reject",
    confidence: float = 1.0,
    monotonic_timestamp_seconds: float | None = None,
) -> MusicEvent:
    if source_class is None:
        source_class = (
            "performer_action"
            if event_kind
            in {
                "transport_pause",
                "transport_resume",
                "transport_rewind",
                "manual_override",
            }
            else "authored_fact"
        )
    return MusicEvent(
        event_id=event_id,
        source_id="sonic_pi",
        source_class=source_class,
        event_kind=event_kind,
        payload=(
            payload
            if payload is not None
            else {"motif_id": "motif-alpha"}
        ),
        clock_domain=clock_domain,
        musical_time=(
            {"bar": 1, "beat": 1.0}
            if clock_domain == "bar_beat" and musical_time is None
            else (musical_time or {})
        ),
        replay_policy=replay_policy,
        duplicate_policy=duplicate_policy,
        confidence=confidence,
        monotonic_timestamp_seconds=monotonic_timestamp_seconds,
    )


def motif_mapping(
    *,
    rule_id: str = "map-motif-alpha",
    source_class: str = "authored_fact",
    allow_inferred: bool = False,
    minimum_confidence: float = 0.0,
) -> MappingRule:
    return MappingRule(
        rule_id=rule_id,
        source_kind="event",
        target_kind="visual_motif",
        target_id="payload.motif_id",
        source_unit="semantic_event",
        target_unit="motif_id",
        event_kind="motif_enter",
        source_class=source_class,
        mode="trigger",
        clock_domain="any",
        allow_inferred=allow_inferred,
        minimum_confidence=minimum_confidence,
    )


def test_checked_in_semantic_event_fixtures_cover_core_delivery_cases() -> None:
    fixture_path = (
        Path(__file__).parent
        / "fixtures"
        / "music_intelligence"
        / "semantic_events.json"
    )
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    events = [MusicEvent.from_dict(item) for item in fixture["events"]]
    assert {
        event.event_kind
        for event in events
    } >= {
        "section_enter",
        "phrase_enter",
        "motif_enter",
        "pattern_enter",
        "tempo_change",
        "transport_pause",
        "transport_rewind",
    }

    duplicate_pair = [
        event for event in events if event.event_id == "fixture-duplicate"
    ]
    assert len(duplicate_pair) == 2
    service = MusicIntelligenceService()
    service.ingest(duplicate_pair[0], received_at=200.0, now=200.0)
    with pytest.raises(ValueError, match="Duplicate"):
        service.ingest(duplicate_pair[1], received_at=200.1, now=200.1)

    stale = next(event for event in events if event.event_id == "fixture-stale")
    with pytest.raises(ValueError, match="Stale"):
        MusicIntelligenceService().ingest(
            stale,
            received_at=10.0,
            now=10.5,
        )


def test_offline_feature_frame_schema_declares_both_clock_shapes_and_bounds() -> None:
    schema_path = (
        Path(__file__).parents[1]
        / "docs"
        / "schemas"
        / "offline-feature-frame-v1.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert schema["oneOf"][0]["type"] == "array"
    assert schema["oneOf"][1]["properties"]["frames"]["maxItems"] == 20000
    frame = schema["$defs"]["frame"]
    assert len(frame["oneOf"]) == 2
    assert frame["properties"]["features"]["minProperties"] == 2
    assert "audio.rms" in frame["properties"]["features"]["properties"]
    assert "audio.onset" in frame["properties"]["features"]["properties"]
    assert schema["oneOf"][1]["properties"]["beats_per_bar"]["maximum"] == 16


def test_versioned_json_schemas_track_python_dataclass_fields() -> None:
    schema_dir = Path(__file__).parents[1] / "docs" / "schemas"
    contracts = (
        ("music-event-v1.schema.json", MusicEvent),
        ("offline-hypothesis-v1.schema.json", OfflineHypothesis),
        ("mapping-rule-v1.schema.json", MappingRule),
        ("visual-score-v1.schema.json", VisualScore),
        ("audio-observation-v1.schema.json", AudioObservation),
    )
    for file_name, model in contracts:
        schema = json.loads((schema_dir / file_name).read_text(encoding="utf-8"))
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == {
            item.name for item in fields(model)
        }


def test_music_event_requires_explicit_clock_and_bounded_confidence() -> None:
    valid = music_event()
    valid.normalize()
    assert valid.musical_time == {"bar": 1, "beat": 1.0}

    with pytest.raises(ValueError, match="requires a stable motif_id"):
        music_event(payload={}).normalize()

    with pytest.raises(ValueError, match="requires phrase_id"):
        OfflineHypothesis(
            hypothesis_id="missing-phrase-id",
            event_kind="phrase_enter",
            payload={},
            clock_domain="bar_beat",
            musical_time={"bar": 1, "beat": 1},
        ).normalize()

    with pytest.raises(ValueError, match="Offline hypotheses must describe musical structure"):
        OfflineHypothesis(
            hypothesis_id="missing-hypothesis-kind",
            payload={"section_id": "section-a"},
            clock_domain="bar_beat",
            musical_time={"bar": 1, "beat": 1},
        ).normalize()

    with pytest.raises(ValueError, match="musical or performance clock"):
        OfflineHypothesis(
            hypothesis_id="missing-hypothesis-clock",
            event_kind="phrase_enter",
            payload={"phrase_id": "phrase-a"},
        ).normalize()

    with pytest.raises(ValueError, match="Bar/beat hypothesis requires bar and beat"):
        OfflineHypothesis(
            hypothesis_id="missing-hypothesis-position",
            event_kind="phrase_enter",
            payload={"phrase_id": "phrase-a"},
            clock_domain="bar_beat",
        ).normalize()

    with pytest.raises(ValueError, match="clock domain"):
        MusicEvent(
            event_id="no-time",
            source_id="sonic_pi",
            source_class="authored_fact",
            event_kind="section_enter",
        ).normalize()

    with pytest.raises(ValueError, match="clock domain"):
        MusicEvent.from_dict(
            {
                "event_id": "missing-clock",
                "source_id": "sequencer",
                "source_class": "imported_structured_fact",
                "event_kind": "section_enter",
                "payload": {"section_id": "A"},
            }
        )

    with pytest.raises(ValueError, match="confidence"):
        music_event().__class__(
            **{
                **music_event().to_dict(),
                "confidence": 1.1,
            }
        ).normalize()

    with pytest.raises(ValueError, match="Transport pause"):
        music_event(
            event_id="future-pause",
            event_kind="transport_pause",
            clock_domain="bar_beat",
            musical_time={"bar": 4, "beat": 1},
            payload={},
        ).normalize()

    with pytest.raises(ValueError, match="Immediate"):
        MusicEvent(
            event_id="ambiguous-clock",
            source_id="sonic_pi",
            source_class="authored_fact",
            event_kind="section_enter",
            clock_domain="immediate",
            musical_time={"bar": 1, "beat": 1},
        ).normalize()


def test_event_fixture_catalog_covers_structured_live_and_transport_events() -> None:
    fixture_path = Path(__file__).parent / "fixtures" / "music_event_fixtures.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    service = MusicIntelligenceService()
    events = [MusicEvent.from_dict(raw) for raw in fixture["valid_events"]]
    assert {item.event_kind for item in events} == {
        "section_enter", "phrase_enter", "motif_enter", "pattern_enter",
        "tempo_change", "transport_pause", "transport_resume", "transport_rewind",
    }
    assert {item.source_class for item in events} == {
        "authored_fact", "imported_structured_fact", "performer_action",
    }
    for index, item in enumerate(events):
        assert service.ingest(item, received_at=200.0 + index, now=200.0 + index)

    with pytest.raises(ValueError, match="Duplicate"):
        service.ingest(
            MusicEvent.from_dict(fixture["duplicate_event"]),
            received_at=220.0, now=220.0,
        )
    with pytest.raises(ValueError, match="Stale"):
        service.ingest(
            MusicEvent.from_dict(fixture["stale_event"]),
            received_at=221.0, now=221.5,
        )


def test_schema_rejects_unknown_fields_wrong_types_and_malformed_rewind() -> None:
    valid = music_event().to_dict()
    with pytest.raises(ValueError, match="unknown fields"):
        MusicEvent.from_dict(valid | {"confidence_level": 0.9})

    with pytest.raises(ValueError, match="missing required fields"):
        MusicEvent.from_dict({"event_id": "missing-source"})

    malformed_rewind = music_event(
        event_id="malformed-rewind",
        event_kind="transport_rewind",
        musical_time={"bar": 2},
        payload={},
        replay_policy="never",
    )
    with pytest.raises(ValueError, match="exactly bar and beat"):
        malformed_rewind.normalize()

    with pytest.raises(ValueError, match="performer actions"):
        music_event(
            event_id="authored-pause",
            event_kind="transport_pause",
            source_class="authored_fact",
            clock_domain="immediate",
            payload={},
            replay_policy="never",
        ).normalize()

    with pytest.raises(ValueError, match="non-replayable"):
        music_event(
            event_id="replayable-pause",
            event_kind="transport_pause",
            source_class="performer_action",
            clock_domain="immediate",
            payload={},
            replay_policy="per_pass",
        ).normalize()

    with pytest.raises(ValueError, match="must not carry a semantic payload"):
        music_event(
            event_id="pause-with-payload",
            event_kind="transport_pause",
            source_class="performer_action",
            clock_domain="immediate",
            payload={"untrusted": True},
            replay_policy="never",
        ).normalize()


def test_mapping_contract_rejects_discrete_target_smoothing_and_bad_units() -> None:
    with pytest.raises(ValueError, match="cannot be smoothed"):
        MappingRule(
            rule_id="smoothed-motif",
            source_kind="event",
            target_kind="visual_motif",
            target_id="motif-alpha",
            source_unit="event",
            target_unit="motif",
            event_kind="motif_enter",
            mode="trigger",
            smoothing_ms=25.0,
        ).normalize()

    with pytest.raises(ValueError, match="units must be strings"):
        MappingRule(
            rule_id="invalid-unit-types",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit=1,
            target_unit="normalized",
            event_kind="section_enter",
        ).normalize()


    optional_source = motif_mapping()
    optional_source.source_id = None
    optional_source.normalize()
    assert optional_source.source_id == ""

    invalid_source_class = motif_mapping()
    invalid_source_class.source_class = []
    with pytest.raises(ValueError, match="source_class must be a string"):
        invalid_source_class.normalize()

    with pytest.raises(ValueError, match="flags must be booleans"):
        MappingRule(
            rule_id="string-enabled",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            enabled="false",
        ).normalize()

    with pytest.raises(ValueError, match="input_max must be greater"):
        MappingRule(
            rule_id="inverted-input-range",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            input_min=0.8,
            input_max=0.2,
        ).normalize()

    with pytest.raises(ValueError, match="source ID must be a string"):
        MappingRule(
            rule_id="numeric-source-id",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            source_id=17,
        ).normalize()


def test_music_event_json_is_bounded_and_rejects_malformed_input() -> None:
    event = music_event()
    restored = MusicEvent.from_json(json.dumps(event.to_dict()))
    assert restored.event_id == event.event_id

    with pytest.raises(ValueError, match="valid UTF-8 JSON"):
        MusicEvent.from_json("{not-json")

    with pytest.raises(ValueError, match="valid UTF-8 JSON"):
        MusicEvent.from_json(chr(0xD800))

    with pytest.raises(ValueError, match="8 KiB"):
        MusicEvent.from_json('"' + ("x" * 9000) + '"')


def test_event_metadata_has_an_aggregate_size_limit() -> None:
    large_metadata = {
        f"field-{index}": "x" * 1000
        for index in range(10)
    }
    with pytest.raises(ValueError, match="8 KiB limit"):
        music_event(
            event_id="oversized-payload",
            payload=large_metadata,
        ).normalize()


def test_audio_feature_events_require_live_observation_source_and_immediate_clock() -> None:
    with pytest.raises(ValueError, match="live audio observations"):
        MusicEvent(
            event_id="authored-rms",
            source_id="sequencer",
            source_class="authored_fact",
            event_kind="audio_feature",
            payload={"feature_id": "audio.rms", "value": 0.4},
            clock_domain="immediate",
        ).normalize()

    with pytest.raises(ValueError, match="immediate clock"):
        MusicEvent(
            event_id="scheduled-rms",
            source_id="live-audio",
            source_class="live_audio_observation",
            event_kind="audio_feature",
            payload={"feature_id": "audio.rms", "value": 0.4},
            clock_domain="bar_beat",
            musical_time={"bar": 1, "beat": 1},
        ).normalize()


def test_ingress_replaces_sender_monotonic_timestamp_with_host_receipt_time() -> None:
    service = MusicIntelligenceService()
    event = music_event(
        event_id="forged-receiver-clock",
        monotonic_timestamp_seconds=1.0,
    )
    accepted = service.ingest(event, received_at=105.5, now=105.5)
    assert accepted.monotonic_timestamp_seconds == 105.5


def test_ingress_rejects_duplicate_and_stale_events() -> None:
    service = MusicIntelligenceService()
    event = music_event()
    accepted = service.ingest(event, received_at=10.0, now=10.1)
    assert accepted is not None
    assert accepted.monotonic_timestamp_seconds == 10.0

    with pytest.raises(ValueError, match="Duplicate"):
        service.ingest(music_event(), received_at=10.2, now=10.2)

    ignored = music_event(event_id="event-ignore", duplicate_policy="ignore")
    assert service.ingest(ignored, received_at=10.2, now=10.2) is not None
    assert service.ingest(
        music_event(event_id="event-ignore", duplicate_policy="ignore"),
        received_at=10.3,
        now=10.3,
    ) is None

    stale = music_event(event_id="stale-event")
    stale.freshness_seconds = 0.25
    with pytest.raises(ValueError, match="Stale"):
        service.ingest(stale, received_at=10.0, now=10.5)


def test_authored_motif_entry_activates_only_a_registered_target() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(motif_mapping())
    event = music_event()
    results = service.apply_event_mappings(
        event,
        visual_motif_ids={"motif-alpha"},
        now=20.0,
    )
    assert len(results) == 1
    assert results[0].target_kind == "visual_motif"
    assert results[0].target_id == "motif-alpha"
    assert service.active_motif_id == "motif-alpha"

    assert service.apply_event_mappings(
        event,
        visual_motif_ids={"different-motif"},
        now=20.0,
    ) == []


def test_mapping_rule_confidence_threshold_is_explicit() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(motif_mapping(minimum_confidence=0.75))
    low_confidence = music_event(
        event_id="low-confidence",
        confidence=0.74,
    )
    assert service.apply_event_mappings(
        low_confidence,
        visual_motif_ids={"motif-alpha"},
        now=21.0,
    ) == []

    high_confidence = music_event(
        event_id="high-confidence",
        confidence=0.75,
    )
    assert service.apply_event_mappings(
        high_confidence,
        visual_motif_ids={"motif-alpha"},
        now=21.0,
    )


def test_inferred_section_hypothesis_stays_pending_until_explicit_acceptance() -> None:
    service = MusicIntelligenceService()
    hypothesis = OfflineHypothesis(
        hypothesis_id="section-candidate-01",
        event_kind="section_enter",
        payload={"section_id": "candidate-breakdown"},
        confidence=0.66,
        evidence={"novelty_score": 0.82},
        provenance={"provider_id": "feature-novelty-heuristic-v1"},
        clock_domain="bar_beat",
        musical_time={"bar": 4, "beat": 1},
    )
    service.add_hypothesis(hypothesis)

    snapshot = service.snapshot()
    pending = next(
        item
        for item in snapshot["hypotheses"]
        if item["hypothesis_id"] == "section-candidate-01"
    )
    assert pending["status"] == "pending"
    assert pending["event_kind"] == "section_enter"
    assert pending["confidence"] == pytest.approx(0.66)
    assert pending["provenance"]["provider_id"] == "feature-novelty-heuristic-v1"
    assert service.score.events == []

    with pytest.raises(ValueError, match="Only an accepted"):
        hypothesis.to_music_event()

    service.set_hypothesis_status("section-candidate-01", "accepted")
    promoted = service.promote_hypothesis("section-candidate-01")
    assert promoted.source_class == "offline_inferred_hypothesis"
    assert promoted.accepted is True
    assert promoted.payload["section_id"] == "candidate-breakdown"
    assert service.score.events == [promoted]


def test_inferred_hypothesis_is_not_mapped_until_accepted_and_opted_in() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(motif_mapping(allow_inferred=False))
    hypothesis = OfflineHypothesis(
        hypothesis_id="hypothesis-001",
        event_kind="motif_enter",
        payload={"motif_id": "motif-alpha"},
        confidence=0.76,
        evidence={"onset_density": 0.81},
        provenance={"provider": "test-fixture"},
        clock_domain="bar_beat",
        musical_time={"bar": 1, "beat": 1},
    )
    service.add_hypothesis(hypothesis)

    with pytest.raises(ValueError, match="Only an accepted"):
        hypothesis.to_music_event()

    service.set_hypothesis_status(hypothesis.hypothesis_id, "accepted")
    promoted = service.promote_hypothesis(hypothesis.hypothesis_id, received_at=30.0)
    assert promoted.source_class == "offline_inferred_hypothesis"
    assert promoted.accepted is True
    assert service.apply_event_mappings(
        promoted,
        visual_motif_ids={"motif-alpha"},
        now=30.0,
    ) == []

    opted_in = motif_mapping(
        rule_id="allow-reviewed-inference",
        source_class="offline_inferred_hypothesis",
        allow_inferred=True,
    )
    service.add_mapping_rule(opted_in)
    results = service.apply_event_mappings(
        promoted,
        visual_motif_ids={"motif-alpha"},
        now=30.0,
    )
    assert len(results) == 1
    assert results[0].source_class == "offline_inferred_hypothesis"

    # Promotion is idempotent and does not append a duplicate event.
    assert service.promote_hypothesis(hypothesis.hypothesis_id) is promoted


def test_feature_novelty_provider_creates_reviewable_phrase_hypotheses_only() -> None:
    provider = FeatureNoveltyHypothesisProvider(
        window_size=3,
        novelty_threshold=0.2,
        minimum_interval_beats=0.0,
    )
    frames = []
    for index in range(8):
        value = 0.1 if index < 4 else 0.9
        frames.append(
            {
                "musical_time": {
                    "bar": (index // 4) + 1,
                    "beat": (index % 4) + 1,
                },
                "features": {
                    "audio.rms": value,
                    "audio.onset": value,
                    "audio.low": value,
                },
            }
        )

    service = MusicIntelligenceService()
    ids = service.analyze_offline(
        provider,
        frames,
        provenance={"analysis_id": "idm-rehearsal-01"},
    )
    assert len(ids) == 1
    hypothesis = service.score.hypotheses[0]
    assert hypothesis.status == "pending"
    assert hypothesis.event_kind == "phrase_enter"
    assert hypothesis.clock_domain == "bar_beat"
    assert hypothesis.musical_time == {"bar": 2, "beat": 1.0}
    assert hypothesis.confidence <= 0.68
    assert hypothesis.evidence["novelty_score"] > 0.2
    assert "not proof of a phrase boundary" in hypothesis.provenance["semantic_limit"]
    assert service.score.events == []

    second = FeatureNoveltyHypothesisProvider(
        window_size=3,
        novelty_threshold=0.2,
        minimum_interval_beats=0.0,
    ).analyze(frames, provenance={"analysis_id": "idm-rehearsal-01"})
    assert second[0].hypothesis_id == hypothesis.hypothesis_id

    reconfigured = FeatureNoveltyHypothesisProvider(
        window_size=3,
        novelty_threshold=0.2,
        minimum_interval_beats=1.0,
    ).analyze(
        frames,
        provenance={"analysis_id": "idm-rehearsal-01"},
    )
    assert reconfigured[0].hypothesis_id != hypothesis.hypothesis_id


def test_application_offline_analysis_api_publishes_reviewable_hypothesis_ids() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    provider = FeatureNoveltyHypothesisProvider(
        window_size=3,
        novelty_threshold=0.2,
        minimum_interval_beats=0.0,
    )
    frames = []
    for index in range(8):
        value = 0.1 if index < 4 else 0.9
        frames.append(
            {
                "musical_time": {
                    "bar": (index // 4) + 1,
                    "beat": (index % 4) + 1,
                },
                "features": {
                    "audio.rms": value,
                    "audio.onset": value,
                },
            }
        )

    observed: list[dict[str, object]] = []
    app.events.subscribe(
        "music.offline.analysis.completed",
        lambda **payload: observed.append(payload),
    )
    identities = app.analyze_offline_music(
        provider,
        frames,
        provenance={"analysis_id": "application-analysis"},
    )
    assert identities == [app.music_intelligence.score.hypotheses[0].hypothesis_id]
    assert observed[-1]["provider_id"] == provider.provider_id
    assert observed[-1]["hypothesis_ids"] == identities
    assert app.music_intelligence.score.events == []


def test_feature_novelty_provider_supports_performance_seconds_without_fabricating_bars() -> None:
    provider = FeatureNoveltyHypothesisProvider(
        window_size=3,
        novelty_threshold=0.2,
        minimum_interval_seconds=0.0,
    )
    frames = []
    for index in range(8):
        value = 0.05 if index < 4 else 0.95
        frames.append(
            {
                "performance_time_seconds": float(index),
                "features": {
                    "audio.rms": value,
                    "audio.peak": value,
                    "audio.high": value,
                },
            }
        )

    hypotheses = provider.analyze(frames, provenance={"analysis_id": "unmapped-audio"})
    assert len(hypotheses) == 1
    assert hypotheses[0].clock_domain == "performance_seconds"
    assert hypotheses[0].musical_time == {}
    assert hypotheses[0].performance_time_seconds == 4.0
    assert "performance_time_seconds" not in hypotheses[0].payload


def test_feature_novelty_provider_accepts_explicit_non_four_beats_per_bar() -> None:
    provider = FeatureNoveltyHypothesisProvider(
        beats_per_bar=7,
        window_size=2,
        novelty_threshold=0.2,
        minimum_interval_beats=0.0,
    )
    frames = []
    for index in range(10):
        value = 0.1 if index < 7 else 0.9
        frames.append(
            {
                "musical_time": {
                    "bar": 1 if index < 7 else 2,
                    "beat": (index % 7) + 1,
                },
                "features": {
                    "audio.rms": value,
                    "audio.onset": value,
                },
            }
        )
    hypotheses = provider.analyze(
        frames,
        provenance={"analysis_id": "seven-beat-phrase"},
    )
    assert hypotheses
    assert hypotheses[0].musical_time["beat"] == 1.0
    assert hypotheses[0].musical_time["bar"] == 2


def test_feature_novelty_provider_rejects_mixed_clocks_and_unbounded_features() -> None:
    provider = FeatureNoveltyHypothesisProvider(window_size=2)
    musical = {
        "musical_time": {"bar": 1, "beat": 1},
        "features": {"audio.rms": 0.1, "audio.onset": 0.2},
    }
    seconds = {
        "performance_time_seconds": 2.0,
        "features": {"audio.rms": 0.1, "audio.onset": 0.2},
    }
    with pytest.raises(ValueError, match="one consistent clock"):
        provider.analyze(
            [musical, musical | {"musical_time": {"bar": 1, "beat": 2}},
             seconds, seconds | {"performance_time_seconds": 3.0}],
            provenance={"analysis_id": "mixed"},
        )

    with pytest.raises(ValueError, match="Unsupported offline audio feature"):
        provider.analyze(
            [
                musical,
                musical | {"musical_time": {"bar": 1, "beat": 2}},
                musical | {"musical_time": {"bar": 1, "beat": 3},
                           "features": {"audio.centroid": 0.9, "audio.rms": 0.1}},
                musical | {"musical_time": {"bar": 1, "beat": 4}},
            ],
            provenance={"analysis_id": "unbounded"},
        )


def test_offline_provider_results_are_stored_atomically_as_pending_hypotheses() -> None:
    class FixtureProvider:
        provider_id = "fixture-segmenter"

        def analyze(self, source, *, provenance):
            assert source == "rehearsal.wav"
            assert provenance["session"] == "rehearsal-01"
            return [
                OfflineHypothesis(
                    hypothesis_id="provider-hypothesis-01",
                    event_kind="section_enter",
                    payload={"section_id": "breakdown"},
                    confidence=0.68,
                    evidence={"novelty": 0.74},
                    provenance={"model": "fixture-model"},
                    clock_domain="bar_beat",
                    musical_time={"bar": 1, "beat": 1},
                )
            ]

    provider_result = OfflineHypothesis(
        hypothesis_id="provider-hypothesis-01",
        event_kind="section_enter",
        payload={"section_id": "breakdown"},
        confidence=0.68,
        evidence={"novelty": 0.74},
        provenance={"model": "fixture-model"},
        clock_domain="bar_beat",
        musical_time={"bar": 1, "beat": 1},
    )
    original_provider = FixtureProvider()

    def return_original(source, *, provenance):
        return [provider_result]

    original_provider.analyze = return_original
    service = MusicIntelligenceService()
    identities = service.analyze_offline(
        original_provider,
        "rehearsal.wav",
        provenance={"session": "rehearsal-01"},
    )
    assert identities == ["provider-hypothesis-01"]
    assert service.score.events == []
    hypothesis = service.score.hypotheses[0]
    assert hypothesis.status == "pending"
    assert hypothesis.confidence == pytest.approx(0.68)
    assert hypothesis.provenance["provider_id"] == "fixture-segmenter"
    assert hypothesis.provenance["analysis_mode"] == "offline"
    assert hypothesis.provenance["session"] == "rehearsal-01"
    assert "provider_id" not in provider_result.provenance


def test_offline_provider_invalid_batch_does_not_partially_mutate_score() -> None:
    class InvalidProvider:
        provider_id = "invalid-fixture"

        def analyze(self, source, *, provenance):
            return [
                OfflineHypothesis(
                    hypothesis_id="valid-first",
                    event_kind="phrase_enter",
                    payload={"phrase_id": "phrase-a"},
                    clock_domain="bar_beat",
                    musical_time={"bar": 1, "beat": 1},
                ),
                OfflineHypothesis(
                    hypothesis_id="accepted-is-not-a-hypothesis",
                    event_kind="phrase_enter",
                    payload={"phrase_id": "phrase-b"},
                    status="accepted",
                    clock_domain="bar_beat",
                    musical_time={"bar": 1, "beat": 1},
                ),
            ]

    service = MusicIntelligenceService()
    with pytest.raises(ValueError, match="only create pending"):
        service.analyze_offline(InvalidProvider(), object())
    assert service.score.hypotheses == []


def test_pending_hypotheses_are_editable_and_accepted_hypotheses_are_immutable() -> None:
    service = MusicIntelligenceService()
    hypothesis = OfflineHypothesis(
        hypothesis_id="hypothesis-edit",
        event_kind="section_enter",
        payload={"section_id": "intro"},
        clock_domain="bar_beat",
        musical_time={"bar": 1, "beat": 1},
    )
    service.add_hypothesis(hypothesis)
    service.edit_hypothesis(
        hypothesis.hypothesis_id,
        {"confidence": 0.92, "payload": {"section_id": "breakdown"}},
    )
    edited = service.score.hypotheses[0]
    assert edited.confidence == 0.92
    assert edited.payload["section_id"] == "breakdown"

    service.set_hypothesis_status(hypothesis.hypothesis_id, "accepted")
    with pytest.raises(ValueError, match="Only pending"):
        service.edit_hypothesis(hypothesis.hypothesis_id, {"confidence": 0.1})


def test_external_ingress_cannot_self_accept_offline_hypotheses() -> None:
    event = OfflineHypothesis(
        hypothesis_id="spoofed-accepted-hypothesis",
        event_kind="section_enter",
        payload={"section_id": "self-declared"},
        confidence=0.99,
        status="accepted",
        clock_domain="bar_beat",
        musical_time={"bar": 1, "beat": 1},
    ).to_music_event()
    app = Application.__new__(Application)

    with pytest.raises(ValueError, match="local accepted-hypothesis review action"):
        app._receive_music_event(event)


def test_acceptance_is_preserved_when_hypothesis_is_late_for_live_dispatch() -> None:
    service = MusicIntelligenceService()
    hypothesis = OfflineHypothesis(
        hypothesis_id="accepted-late-hypothesis",
        event_kind="section_enter",
        payload={"section_id": "earlier"},
        clock_domain="bar_beat",
        musical_time={"bar": 2, "beat": 1},
        confidence=0.8,
    )
    service.add_hypothesis(hypothesis)
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = service
    observed: dict[str, object] = {}
    app.events.subscribe(
        "music.event.dispatch_rejected",
        lambda **payload: observed.update(dispatch=payload),
    )
    app.events.subscribe(
        "music.hypothesis.status",
        lambda **payload: observed.update(status=payload),
    )

    def reject_late_event(event, *, allow_inferred=False):
        assert allow_inferred is True
        raise ValueError("Late music event at 2:1.")

    app._receive_music_event = reject_late_event
    app.set_music_hypothesis_status(hypothesis.hypothesis_id, "accepted")

    assert service.score.hypotheses[0].status == "accepted"
    assert service.score.events[0].source_class == "offline_inferred_hypothesis"
    assert "Late music event" in observed["dispatch"]["message"]
    assert observed["status"]["status"] == "accepted"
    assert observed["status"]["dispatch_error"] == observed["dispatch"]["message"]


def test_manual_override_event_requires_performer_provenance_and_never_replays() -> None:
    event = MusicEvent(
        event_id="manual-hold",
        source_id="performer",
        source_class="performer_action",
        event_kind="manual_override",
        payload={"target_id": "master.brightness", "active": True},
        clock_domain="immediate",
        replay_policy="never",
    )
    event.normalize()
    assert event.payload == {"target_id": "master.brightness", "active": True}

    with pytest.raises(ValueError, match="performer actions"):
        MusicEvent(
            event_id="bad-manual-hold",
            source_id="sonic_pi",
            source_class="authored_fact",
            event_kind="manual_override",
            payload={"target_id": "master.brightness", "active": True},
            clock_domain="immediate",
            replay_policy="never",
        ).normalize()

    with pytest.raises(ValueError, match="non-replayable"):
        MusicEvent(
            event_id="replayable-manual-hold",
            source_id="performer",
            source_class="performer_action",
            event_kind="manual_override",
            payload={"target_id": "master.brightness", "active": False},
            clock_domain="immediate",
            replay_policy="per_pass",
        ).normalize()


def test_manual_override_blocks_automatic_mapping() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(motif_mapping())
    service.set_manual_override("motif-alpha", True)

    assert service.apply_event_mappings(
        music_event(),
        visual_motif_ids={"motif-alpha"},
        now=40.0,
    ) == []

    service.set_manual_override("motif-alpha", False)
    assert service.apply_event_mappings(
        music_event(event_id="event-after-override"),
        visual_motif_ids={"motif-alpha"},
        now=40.0,
    )


def test_audio_feature_mapping_is_fresh_unit_aware_and_non_semantic() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(
        MappingRule(
            rule_id="rms-to-brightness",
            source_kind="audio_feature",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized_amplitude",
            target_unit="normalized_parameter",
            feature_id="audio.rms",
            clock_domain="immediate",
            input_min=0.0,
            input_max=1.0,
            output_min=0.2,
            output_max=0.8,
            safety_min=0.3,
            safety_max=0.7,
            mode="linear",
            latency_ms=500.0,
        )
    )
    observation = service.update_audio_observation(
        {"audio.rms": 0.5},
        timestamp=50.0,
        freshness_seconds=1.0,
    )
    assert observation.fresh(50.1)

    results = service.apply_audio_mappings(now=50.1)
    assert len(results) == 1
    assert results[0].target_id == "master.brightness"
    assert results[0].value == pytest.approx(0.5)
    assert results[0].source_class == "live_audio_observation"
    assert service.apply_audio_mappings(now=51.1) == []

    with pytest.raises(ValueError, match="only to numeric visual parameters"):
        MappingRule(
            rule_id="audio-cannot-name-motif",
            source_kind="audio_feature",
            target_kind="visual_motif",
            target_id="motif-alpha",
            source_unit="normalized_amplitude",
            target_unit="motif_id",
            feature_id="audio.rms",
            clock_domain="immediate",
        ).normalize()


def test_gate_mapping_uses_declared_threshold_and_smoothing_applies_to_events() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(
        MappingRule(
            rule_id="section-gate",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.contrast",
            source_unit="normalized_novelty",
            target_unit="normalized_parameter",
            event_kind="section_enter",
            source_field="value",
            input_min=0.0,
            input_max=0.7,
            output_min=0.1,
            output_max=0.9,
            mode="gate",
        )
    )
    below = music_event(
        event_id="gate-below",
        event_kind="section_enter",
        payload={"section_id": "intro", "value": 0.69},
    )
    above = music_event(
        event_id="gate-above",
        event_kind="section_enter",
        payload={"section_id": "drop", "value": 0.7},
    )
    assert service.apply_event_mappings(below, now=100.0)[0].value == pytest.approx(0.1)
    assert service.apply_event_mappings(above, now=100.1)[0].value == pytest.approx(0.9)

    smoothing = MusicIntelligenceService()
    smoothing.add_mapping_rule(
        MappingRule(
            rule_id="smooth-event",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            source_field="value",
            mode="linear",
            smoothing_ms=1000.0,
        )
    )
    first = music_event(
        event_id="smooth-first",
        event_kind="section_enter",
        payload={"section_id": "first", "value": 0.0},
    )
    second = music_event(
        event_id="smooth-second",
        event_kind="section_enter",
        payload={"section_id": "second", "value": 1.0},
    )
    first_value = smoothing.apply_event_mappings(first, now=200.0)[0].value
    second_value = smoothing.apply_event_mappings(second, now=201.0)[0].value
    assert first_value == pytest.approx(0.0)
    assert second_value == pytest.approx(1.0 - math.exp(-1.0))


def test_replay_pass_resets_mapping_smoothing_state() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(
        MappingRule(
            rule_id="replay-smoothing",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            source_field="value",
            smoothing_ms=1000.0,
        )
    )
    low = music_event(
        event_id="smoothing-low",
        event_kind="section_enter",
        payload={"section_id": "low", "value": 0.0},
    )
    high = music_event(
        event_id="smoothing-high",
        event_kind="section_enter",
        payload={"section_id": "high", "value": 1.0},
    )
    assert service.apply_event_mappings(low, now=50.0)[0].value == 0.0
    second_pass_value = service.apply_event_mappings(
        high,
        now=51.0,
    )[0].value
    assert second_pass_value == pytest.approx(1.0 - math.exp(-1.0))

    service.begin_pass()
    replayed_low = service.apply_event_mappings(low, now=60.0)[0].value
    assert replayed_low == pytest.approx(0.0)


def test_mapping_priority_conflict_and_safety_policies_are_deterministic() -> None:
    service = MusicIntelligenceService()
    for rule_id, priority, output_max in (
        ("mapping-low", 1, 0.5),
        ("mapping-high", 10, 1.0),
    ):
        service.add_mapping_rule(
            MappingRule(
                rule_id=rule_id,
                source_kind="event",
                target_kind="visual_parameter",
                target_id="master.contrast",
                source_unit="normalized",
                target_unit="normalized",
                event_kind="section_enter",
                source_field="value",
                mode="linear",
                output_max=output_max,
                priority=priority,
                conflict_policy="highest_priority",
            )
        )
    event = music_event(
        event_id="section-event",
        event_kind="section_enter",
        payload={"section_id": "breakdown", "value": 0.8},
    )
    result = service.apply_event_mappings(event, now=60.0)
    assert len(result) == 1
    assert result[0].rule_id == "mapping-high"
    assert result[0].value == pytest.approx(0.8)

    service.score.mapping_rules = [
        MappingRule(
            rule_id="mapping-reject-a",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.contrast",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            source_field="value",
            conflict_policy="reject",
        ),
        MappingRule(
            rule_id="mapping-reject-b",
            source_kind="event",
            target_kind="visual_parameter",
            target_id="master.contrast",
            source_unit="normalized",
            target_unit="normalized",
            event_kind="section_enter",
            source_field="value",
            conflict_policy="reject",
        ),
    ]
    assert service.apply_event_mappings(event, now=60.0) == []


def test_replay_policy_is_explicit_and_rewind_passes_are_repeatable() -> None:
    service = MusicIntelligenceService()
    per_pass = music_event(event_id="per-pass")
    service.ingest(per_pass, received_at=70.0, now=70.0)
    assert service.prepare_execution(per_pass, now=70.1) is not None
    assert service.prepare_execution(per_pass, now=70.2) is None
    service.begin_pass()
    assert service.prepare_execution(per_pass, now=70.3) is not None

    once = music_event(event_id="once-only", replay_policy="once")
    assert service.prepare_execution(once, now=70.4) is not None
    assert service.prepare_execution(once, now=70.5) is not None
    assert service.prepare_execution(once, now=70.6) is None

    never = music_event(event_id="never-replay", replay_policy="never")
    assert service.prepare_execution(never, now=70.7) is not None
    assert service.prepare_execution(never, now=70.8) is None


def test_visual_score_round_trip_keeps_facts_hypotheses_and_rules_separate() -> None:
    score = VisualScore(
        name="IDM rehearsal",
        events=[music_event()],
        mapping_rules=[motif_mapping()],
        hypotheses=[
            OfflineHypothesis(
                hypothesis_id="hypothesis-pending",
                event_kind="phrase_enter",
                payload={"phrase_id": "phrase-a"},
                confidence=0.61,
                clock_domain="bar_beat",
                musical_time={"bar": 1, "beat": 1},
            )
        ],
    )
    saved = score.to_dict()
    restored = VisualScore.from_dict(saved)
    assert restored.name == "IDM rehearsal"
    assert restored.events[0].source_class == "authored_fact"
    assert restored.hypotheses[0].status == "pending"
    assert restored.mapping_rules[0].target_kind == "visual_motif"

    service = MusicIntelligenceService()
    service.load_score(saved)
    with pytest.raises(ValueError, match="Duplicate"):
        service.ingest(music_event(), received_at=80.0, now=80.0)

    # A legacy project with no VisualScore remains a valid empty score.
    service.load_score({})
    assert service.score.events == []
    assert service.score.mapping_rules == []
    assert service.score.hypotheses == []


def test_visual_score_event_identity_is_source_scoped() -> None:
    first = music_event(event_id="shared-id")
    second = music_event(event_id="shared-id")
    second.source_id = "different-sequencer"
    score = VisualScore(events=[first, second])
    assert len(score.to_dict()["events"]) == 2

    duplicate = music_event(event_id="shared-id")
    with pytest.raises(ValueError, match="duplicate source/event IDs"):
        VisualScore(events=[first, duplicate]).to_dict()


def test_visual_score_persistence_is_additive_for_new_and_legacy_projects(
    tmp_path,
) -> None:
    score = VisualScore(
        name="Persistent score",
        events=[music_event(event_id="persisted-music-event")],
        mapping_rules=[motif_mapping()],
        hypotheses=[
            OfflineHypothesis(
                hypothesis_id="persisted-hypothesis",
                event_kind="phrase_enter",
                payload={"phrase_id": "phrase-candidate"},
                confidence=0.63,
                clock_domain="bar_beat",
                musical_time={"bar": 1, "beat": 1},
            )
        ],
    )
    path = tmp_path / "visual-score.eliav"
    manager = ProjectManager()
    manager.save(
        path,
        Composition(),
        decks=[],
        app_state={
            "performance_settings": {
                "visual_score": score.to_dict(),
            }
        },
    )
    restored_composition, restored_decks = manager.load(path)
    assert restored_composition.layers == []
    assert restored_decks == []
    saved_settings = manager.last_app_state["performance_settings"]
    restored_score = VisualScore.from_dict(saved_settings["visual_score"])
    assert restored_score.to_dict() == score.to_dict()

    legacy_path = Path(__file__).parent / "fixtures" / "legacy_project_v2.eliav"
    _, _ = manager.load(legacy_path)
    legacy_settings = manager.last_app_state.get("performance_settings", {})
    legacy_service = MusicIntelligenceService()
    legacy_service.load_score(legacy_settings.get("visual_score", {}))
    assert legacy_service.score.events == []
    assert legacy_service.score.mapping_rules == []
    assert legacy_service.score.hypotheses == []


def test_performance_seconds_events_remain_stored_without_parallel_scheduling() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.performance_timeline = PerformanceTimeline()
    event = MusicEvent(
        event_id="seconds-only",
        source_id="offline-fixture",
        source_class="imported_structured_fact",
        event_kind="section_enter",
        payload={"section_id": "middle"},
        clock_domain="performance_seconds",
        performance_time_seconds=123.5,
    )
    accepted = app.music_intelligence.ingest(event, received_at=250.0, now=250.0)
    assert accepted is not None
    app._receive_music_event(accepted)
    assert app.performance_timeline.list_events() == []
    assert app.music_intelligence.score.events[0].performance_time_seconds == 123.5


def test_unaccepted_inferred_fact_cannot_enter_music_event_stream() -> None:
    with pytest.raises(ValueError, match="Unaccepted offline hypotheses"):
        MusicEvent(
            event_id="unaccepted",
            source_id="offline-analysis",
            source_class="offline_inferred_hypothesis",
            event_kind="section_enter",
            payload={"section_id": "candidate"},
            musical_time={"bar": 8, "beat": 1},
            accepted=False,
        ).normalize()


def test_visual_score_revalidates_typed_items_and_rejects_unknown_fields() -> None:
    invalid = music_event()
    invalid.confidence = 2.0
    with pytest.raises(ValueError, match="confidence"):
        VisualScore(events=[invalid]).normalize()

    with pytest.raises(ValueError, match="unknown fields"):
        VisualScore.from_dict(
            {
                "schema_version": 1,
                "name": "Strict",
                "events": [],
                "mapping_rules": [],
                "hypotheses": [],
                "hidden_events": [],
            }
        )


def test_timeline_music_event_uses_existing_bar_beat_cursor() -> None:
    event = music_event(
        event_id="timeline-event",
        musical_time={"bar": 2, "beat": 3},
    )
    timeline = PerformanceTimeline()
    timeline.add_event(
        PerformanceTimelineEvent(
            event_id="music-timeline-001",
            bar=2,
            beat=3,
            event_type="music_event",
            label="Motif enter",
            payload={"event": event.to_dict()},
        )
    )
    timeline.arm()
    assert timeline.tick(2, 2, 4) == []
    due = timeline.tick(2, 3, 4)
    assert [item.event_type for item in due] == ["music_event"]
    assert timeline.tick(2, 3, 4) == []

    with pytest.raises(ValueError, match="bar_beat"):
        PerformanceTimelineEvent(
            event_type="music_event",
            payload={
                "event": music_event(
                    event_id="immediate",
                    clock_domain="immediate",
                ).to_dict()
            },
        ).normalize()



def test_timeline_rejects_duplicate_embedded_music_event_ids() -> None:
    timeline = PerformanceTimeline()
    event = music_event(event_id="same-semantic-id")
    for timeline_id in ("music-line-a", "music-line-b"):
        item = PerformanceTimelineEvent(
            event_id=timeline_id,
            bar=1,
            beat=1,
            event_type="music_event",
            payload={"event": event.to_dict()},
        )
        if timeline_id == "music-line-a":
            timeline.add_event(item)
        else:
            with pytest.raises(ValueError, match="Duplicate music event ID"):
                timeline.add_event(item)


def test_live_audio_observation_cannot_assert_semantic_structure() -> None:
    with pytest.raises(ValueError, match="cannot assert semantic music events"):
        music_event(
            event_id="audio-inferred-section",
            event_kind="section_enter",
            source_class="live_audio_observation",
            clock_domain="bar_beat",
            musical_time={"bar": 1, "beat": 1},
            payload={"section_id": "guessed-section"},
        ).normalize()


def test_music_event_json_ingress_requires_the_full_provenance_contract() -> None:
    event = music_event().to_dict()
    assert MusicEvent.from_json(json.dumps(event)).event_id == event["event_id"]

    incomplete = dict(event)
    incomplete.pop("provenance")
    with pytest.raises(ValueError, match="required contract fields: provenance"):
        MusicEvent.from_json(json.dumps(incomplete))

    incomplete = dict(event)
    incomplete.pop("duplicate_policy")
    with pytest.raises(ValueError, match="required contract fields: duplicate_policy"):
        MusicEvent.from_json(json.dumps(incomplete))


def test_sonata_music_event_route_is_additive_and_legacy_routes_remain_valid() -> None:
    adapter = OSCProtocolAdapter()
    started = adapter.decode(
        "/eli_lab/v1/transport/start",
        ("session-one", 1, 92.0, 4),
    )
    assert started.kind == "transport.start"

    event = music_event(event_id="sonata-motif")
    event_payload = json.dumps(event.to_dict(), ensure_ascii=False)
    decoded = adapter.decode(
        "/eli_lab/v1/music/event",
        ("session-one", 2, event_payload),
    )
    assert decoded.kind == "music.event"
    assert MusicEvent.from_json(decoded.payload["event_json"]).event_id == "sonata-motif"

    legacy_tempo = adapter.decode(
        "/eli_lab/v1/transport/tempo",
        ("session-one", 3, 124.0),
    )
    assert legacy_tempo.kind == "transport.tempo"

    with pytest.raises(ValueError, match="valid JSON"):
        adapter.decode(
            "/eli_lab/v1/music/event",
            ("session-one", 4, "{invalid-json"),
        )


def test_application_dispatches_motif_entry_on_existing_timeline() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    motif_notifications: list[dict[str, object]] = []
    app.events.subscribe(
        "visual.motif.activated",
        lambda **payload: motif_notifications.append(payload),
    )
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.composition.add_visual_motif(
        VisualMotif(motif_id="motif-alpha", name="Alpha", family="contour")
    )
    app.performance_timeline = PerformanceTimeline()
    app.performance_control = PerformanceControlState()
    app.transport = InternalTransport()
    app._external_clock_bar_at = None
    app._external_clock_paused_position = None
    app._timeline_external_anchor_bar = 1
    app.music_intelligence.add_mapping_rule(motif_mapping())

    event = music_event(
        event_id="scheduled-motif",
        musical_time={"bar": 2, "beat": 1},
    )
    accepted = app.music_intelligence.ingest(event, received_at=90.0, now=90.0)
    assert accepted is not None
    app._receive_music_event(accepted)
    assert len(app.performance_timeline.list_events()) == 1
    app.performance_timeline.arm(current_bar=1, current_beat=1, transport_running=True)
    app._tick_performance_timeline(2, 1, 4)
    assert app.music_intelligence.active_motif_id == "motif-alpha"
    assert motif_notifications
    assert motif_notifications[-1]["motif_id"] == "motif-alpha"
    assert app.performance_timeline.snapshot()["last_event_type"] == "music_event"


def test_authored_motif_exit_clears_active_state_and_notifies_visual_consumer() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.music_intelligence.active_motif_id = "motif-alpha"
    app.composition = Composition()
    deactivations: list[dict[str, object]] = []
    app.events.subscribe(
        "visual.motif.deactivated",
        lambda **payload: deactivations.append(payload),
    )

    event = music_event(
        event_id="motif-exit",
        event_kind="motif_exit",
        clock_domain="immediate",
        musical_time={},
        payload={"motif_id": "motif-alpha"},
    )
    applied, _ = app._apply_music_event(event)

    assert applied is True
    assert app.music_intelligence.active_motif_id == ""
    assert deactivations == [
        {
            "motif_id": "motif-alpha",
            "source_event_id": "motif-exit",
            "confidence": 1.0,
        }
    ]


def test_timeline_rewind_and_replay_reproduce_the_same_motif_activation() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.composition.add_visual_motif(
        VisualMotif(motif_id="motif-alpha", name="Alpha", family="contour")
    )
    app.performance_timeline = PerformanceTimeline()
    app.performance_control = PerformanceControlState(
        bpm=120.0,
        beats_per_bar=4,
        transport_running=True,
        source_id="sonic_pi",
    )
    app.transport = InternalTransport(bpm=120.0)
    app._external_clock_bar_at = 100.0
    app._external_clock_paused_position = None
    app._timeline_external_anchor_bar = 1
    app.music_intelligence.add_mapping_rule(motif_mapping())

    event = music_event(
        event_id="repeatable-motif",
        musical_time={"bar": 2, "beat": 1},
    )
    accepted = app.music_intelligence.ingest(
        event,
        received_at=100.0,
        now=100.0,
    )
    app._receive_music_event(accepted)
    app.performance_timeline.arm(
        current_bar=1,
        current_beat=1,
        transport_running=True,
    )
    app._tick_performance_timeline(2, 1, 4)
    first_results = app.music_intelligence.snapshot()["mapping_results"]
    assert first_results[-1]["target_id"] == "motif-alpha"

    rewind = music_event(
        event_id="replay-rewind",
        event_kind="transport_rewind",
        musical_time={"bar": 1, "beat": 1},
        payload={},
        replay_policy="never",
    )
    app.music_intelligence.ingest(rewind, received_at=100.5, now=100.5)
    app._receive_music_event(rewind)
    app._tick_performance_timeline(2, 1, 4)
    second_results = app.music_intelligence.snapshot()["mapping_results"]
    assert second_results[-1]["target_id"] == "motif-alpha"
    assert second_results[-1]["source_event_id"] == first_results[-1]["source_event_id"]


def test_tempo_change_keeps_external_bar_and_beat_position_aligned() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.performance_control = PerformanceControlState(
        bpm=120.0,
        beats_per_bar=4,
        transport_running=True,
        source_id="sonic_pi",
    )
    app.transport = InternalTransport(bpm=120.0)
    app.performance_timeline = PerformanceTimeline()
    app._timeline_external_anchor_bar = 5
    app._external_clock_bar_at = 100.0
    app._external_clock_paused_position = None

    before = app._external_timeline_position(100.75)
    assert before == (5, 2)

    tempo_event = music_event(
        event_id="tempo-change",
        event_kind="tempo_change",
        clock_domain="immediate",
        payload={"bpm": 60.0},
    )
    app._apply_music_transport_semantics(tempo_event, now=100.75)
    assert app.performance_control.bpm == 60.0
    assert app._external_timeline_position(100.75) == before
    assert app._external_timeline_position(101.75) == (5, 3)


def test_paused_timeline_cursor_rejects_late_events_and_executes_current_beat() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.performance_timeline = PerformanceTimeline()
    app.performance_timeline.arm(
        current_bar=5,
        current_beat=2,
        transport_running=True,
    )
    app.performance_timeline.current_bar = 5
    app.performance_timeline.current_beat = 2
    app.performance_control = PerformanceControlState(
        bpm=120.0,
        beats_per_bar=4,
        transport_running=False,
        transport_paused=True,
    )
    app.transport = InternalTransport(bpm=120.0)
    app.composition = Composition()
    app._external_clock_bar_at = None
    app._external_clock_paused_position = None
    app._timeline_external_anchor_bar = 1

    late = music_event(
        event_id="paused-late",
        musical_time={"bar": 4, "beat": 4},
    )
    app.music_intelligence.ingest(late, received_at=300.0, now=300.0)
    with pytest.raises(ValueError, match="Late music event"):
        app._receive_music_event(late)

    on_cursor = music_event(
        event_id="paused-current",
        musical_time={"bar": 5, "beat": 2},
    )
    app.music_intelligence.ingest(on_cursor, received_at=301.0, now=301.0)
    app.music_intelligence.add_mapping_rule(motif_mapping())
    app.composition.add_visual_motif(
        VisualMotif(motif_id="motif-alpha", name="Alpha", family="contour")
    )
    app._receive_music_event(on_cursor)
    assert app.music_intelligence.active_motif_id == "motif-alpha"


def test_internal_transport_pause_resume_and_rewind_preserve_one_clock() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.performance_control = PerformanceControlState(
        bpm=120.0,
        beats_per_bar=4,
        transport_running=True,
        source_id="internal",
    )
    app.transport = InternalTransport(
        bpm=120.0,
        beats_per_bar=4,
        running=True,
        paused=False,
        total_beats=9,
        started_at=90.0,
        next_beat_at=100.5,
        last_tick_at=100.0,
    )
    app.performance_timeline = PerformanceTimeline()
    app._timeline_external_anchor_bar = 1
    app._external_clock_bar_at = None
    app._external_clock_paused_position = None

    app._apply_music_transport_semantics(
        music_event(
            event_id="internal-pause",
            event_kind="transport_pause",
            clock_domain="immediate",
            payload={},
            replay_policy="never",
        ),
        now=100.25,
    )
    assert app.transport.paused is True
    assert app.performance_control.transport_paused is True

    app._apply_music_transport_semantics(
        music_event(
            event_id="internal-resume",
            event_kind="transport_resume",
            clock_domain="immediate",
            payload={},
            replay_policy="never",
        ),
        now=120.0,
    )
    assert app.transport.running is True
    assert app.transport.paused is False
    assert app.transport.next_beat_at == pytest.approx(120.5)

    app._apply_music_transport_semantics(
        music_event(
            event_id="internal-rewind",
            event_kind="transport_rewind",
            musical_time={"bar": 3, "beat": 2},
            payload={},
            replay_policy="never",
        ),
        now=121.0,
    )
    assert app.transport.total_beats == 9
    assert (app.transport.bar_index, app.transport.beat_index + 1) == (3, 2)
    assert app.performance_control.transport_running is True


def test_pause_and_resume_preserve_external_bar_beat_position() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.performance_control = PerformanceControlState(
        bpm=120.0, beats_per_bar=4, transport_running=True, source_id="sonic_pi",
    )
    app.transport = InternalTransport(bpm=120.0)
    app.performance_timeline = PerformanceTimeline()
    app._timeline_external_anchor_bar = 5
    app._external_clock_bar_at = 100.0
    app._external_clock_paused_position = None
    expected = app._external_timeline_position(100.75)
    assert expected == (5, 2)

    app._apply_music_transport_semantics(
        music_event(event_id="pause-external", event_kind="transport_pause",
                    clock_domain="immediate", payload={}, replay_policy="never"),
        now=100.75,
    )
    assert app._external_clock_bar_at is None
    assert app._external_clock_paused_position == expected
    assert app.performance_control.transport_paused is True

    app._apply_music_transport_semantics(
        music_event(event_id="resume-external", event_kind="transport_resume",
                    clock_domain="immediate", payload={}, replay_policy="never"),
        now=105.0,
    )
    assert app.performance_control.transport_running is True
    assert app._external_timeline_position(105.0) == expected
    assert app._external_timeline_position(105.5) == (5, 3)


def test_rewind_destination_must_fit_current_meter() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.performance_control = PerformanceControlState(
        bpm=120.0,
        beats_per_bar=4,
        transport_running=True,
        source_id="sonic_pi",
    )
    app.transport = InternalTransport(bpm=120.0)
    app.performance_timeline = PerformanceTimeline()
    app._timeline_external_anchor_bar = 1
    app._external_clock_bar_at = 100.0
    app._external_clock_paused_position = None

    event = music_event(
        event_id="invalid-rewind-destination",
        event_kind="transport_rewind",
        musical_time={"bar": 2, "beat": 5},
        payload={},
        replay_policy="never",
    )
    with pytest.raises(ValueError, match="exceeds the current"):
        app._receive_music_event(event)


def test_rewind_rearms_timeline_and_per_pass_music_events() -> None:
    app = Application.__new__(Application)
    app.events = EventBus()
    app.music_intelligence = MusicIntelligenceService()
    app.composition = Composition()
    app.performance_control = PerformanceControlState(
        bpm=120.0,
        beats_per_bar=4,
        transport_running=True,
        source_id="sonic_pi",
        bar_index=4,
    )
    app.transport = InternalTransport(bpm=120.0)
    app.performance_timeline = PerformanceTimeline()
    app.performance_timeline.arm(current_bar=4, current_beat=1, transport_running=True)
    app._timeline_external_anchor_bar = 4
    app._external_clock_bar_at = 100.0
    app._external_clock_paused_position = None

    event = music_event(
        event_id="rewind",
        event_kind="transport_rewind",
        clock_domain="bar_beat",
        musical_time={"bar": 1, "beat": 1},
        payload={},
        replay_policy="never",
    )
    app.music_intelligence.ingest(event, received_at=100.0, now=100.0)
    app._receive_music_event(event)
    assert app._timeline_external_anchor_bar == 1
    assert app.music_intelligence.snapshot()["pass_index"] == 1
    assert app._external_timeline_position(100.0) == (1, 1)


def test_legacy_performance_seconds_payload_migrates_to_typed_hypothesis_field() -> None:
    legacy = OfflineHypothesis.from_dict(
        {
            "hypothesis_id": "legacy-performance-clock",
            "event_kind": "phrase_enter",
            "payload": {
                "phrase_id": "phrase-legacy",
                "performance_time_seconds": 17.5,
            },
            "clock_domain": "performance_seconds",
            "musical_time": {},
            "status": "pending",
        }
    )
    assert legacy.performance_time_seconds == 17.5
    assert "performance_time_seconds" not in legacy.payload


def test_audio_observation_metadata_preserves_unknown_confidence_and_feature_provenance() -> None:
    observation = AudioObservation(
        source_id="capture-device-01",
        monotonic_timestamp_seconds=50.0,
        features={"audio.rms": 0.5, "audio.onset": 0.3},
        analysis_window_seconds=0.25,
        confidence=None,
        feature_confidence={"audio.rms": 0.72},
        provenance={"capture_source": "loopback", "analyser": "rms-onset-v1"},
    )
    observation.normalize()
    assert observation.source_class == "live_audio_observation"
    assert observation.clock_domain == "monotonic"
    assert observation.analysis_window_seconds == 0.25
    assert observation.confidence is None
    assert observation.feature_confidence == {"audio.rms": 0.72}
    assert observation.provenance["capture_source"] == "loopback"

    with pytest.raises(ValueError, match="monotonic"):
        AudioObservation(
            source_id="capture-device-01",
            monotonic_timestamp_seconds=50.0,
            features={"audio.rms": 0.5},
            clock_domain="bar_beat",
        ).normalize()


def test_audio_mapping_uses_measured_confidence_and_respects_threshold() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(
        MappingRule(
            rule_id="high-confidence-only",
            source_kind="audio_feature",
            target_kind="visual_parameter",
            target_id="master.brightness",
            source_unit="normalized_amplitude",
            target_unit="normalized_parameter",
            feature_id="audio.rms",
            minimum_confidence=0.7,
            clock_domain="immediate",
            latency_ms=500.0,
        )
    )
    low = service.update_audio_observation(
        {"audio.rms": 0.6},
        source_id="live-capture",
        timestamp=80.0,
        confidence=0.5,
        feature_confidence={"audio.rms": 0.55},
        provenance={"device": "loopback"},
    )
    assert low.fresh(80.1)
    assert service.apply_audio_mappings(now=80.1) == []

    service.update_audio_observation(
        {"audio.rms": 0.6},
        source_id="live-capture",
        timestamp=81.0,
        confidence=0.9,
        feature_confidence={"audio.rms": 0.82},
        provenance={"device": "loopback"},
    )
    results = service.apply_audio_mappings(now=81.1)
    assert len(results) == 1
    assert results[0].confidence == pytest.approx(0.82)
    assert results[0].source_class == "live_audio_observation"


def test_audio_mapping_does_not_invent_full_confidence_when_unspecified() -> None:
    service = MusicIntelligenceService()
    service.add_mapping_rule(
        MappingRule(
            rule_id="unknown-confidence-allowed",
            source_kind="audio_feature",
            target_kind="visual_parameter",
            target_id="master.contrast",
            source_unit="normalized_activity",
            target_unit="normalized_parameter",
            feature_id="audio.onset",
            minimum_confidence=0.0,
            clock_domain="immediate",
            latency_ms=500.0,
        )
    )
    service.update_audio_observation(
        {"audio.onset": 0.4},
        timestamp=90.0,
    )
    results = service.apply_audio_mappings(now=90.1)
    assert len(results) == 1
    assert results[0].confidence == 0.0
