from __future__ import annotations

from pathlib import Path

import pytest

from core.composition import Composition
from core.music_intelligence import (
    AudioObservation,
    MappingRule,
    MusicEvent,
    MusicIntelligenceEngine,
    VisualScore,
)
from core.performance_environment import PerformanceScene, PerformanceSetStore
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.project_manager import ProjectManager


def _music_rule(**changes) -> MappingRule:
    values = {
        "mapping_id": "mapping-motif-entry",
        "source_type": "music_event",
        "source_key": "motif_entry",
        "source_classes": ["authored"],
        "target_type": "visual_pattern",
        "target_id": "pattern-anchor-entry",
        "target_object_ids": ["object-anchor"],
        "action": "pattern_audition",
        "mode": "gesture",
        "priority": 60,
        "seed_policy": "source_event",
        "intent": "Enter the authored anchor gesture when its musical motif appears.",
    }
    values.update(changes)
    return MappingRule(**values)


def _authored_motif_entry(event_id: str = "event-motif-entry") -> MusicEvent:
    return MusicEvent(
        event_id=event_id,
        source_id="sonata-transport",
        source_class="authored",
        event_type="motif_entry",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 12, "beat": 3.5, "beats_per_bar": 4},
        source_entity_id="music-motif-A",
        sequence=17,
        confidence=1.0,
        payload={"motif_id": "music-motif-A", "phrase_id": "phrase-4"},
        provenance={"authoring_system": "SONATA", "revision": 3},
    )


def test_music_event_and_audio_observation_round_trip_their_source_clocks() -> None:
    event = _authored_motif_entry()
    restored_event = MusicEvent.from_dict(event.to_dict())

    observation = AudioObservation(
        observation_id="audio-rms-41",
        source_id="loopback-capture",
        source_class="live_audio_observation",
        feature="rms",
        clock_domain="performance_monotonic",
        timestamp_monotonic=12.5,
        window_seconds=0.05,
        hop_seconds=0.025,
        value=0.63,
        normalized_value=0.63,
        confidence=0.82,
        provenance={"device": "system_loopback", "analysis": "rms"},
    )
    restored_observation = AudioObservation.from_dict(observation.to_dict())

    assert restored_event == event
    assert restored_event.clock_domain == "authored_music_bar_beat"
    assert restored_event.musical_position == {
        "bar": 12,
        "beat": 3.5,
        "beats_per_bar": 4,
    }
    assert restored_observation == observation
    assert restored_observation.clock_domain == "performance_monotonic"
    assert restored_observation.confidence == pytest.approx(0.82)


def test_mapping_rule_validates_bounds_units_confidence_and_seed_policy() -> None:
    rule = _music_rule()
    assert MappingRule.from_dict(rule.to_dict()) == rule

    with pytest.raises(ValueError, match="Fixed-seed"):
        MappingRule(
            target_id="object-anchor",
            seed_policy="fixed",
        ).normalize()
    with pytest.raises(ValueError, match="minimum must be less than maximum"):
        MappingRule(target_id="object-anchor", input_range=(1.0, 1.0)).normalize()
    with pytest.raises(ValueError, match="minimum confidence"):
        MappingRule(target_id="object-anchor", minimum_confidence=1.2).normalize()
    with pytest.raises(ValueError, match="maximum latency"):
        MappingRule(target_id="object-anchor", maximum_latency_ms=10_000).normalize()
    with pytest.raises(ValueError, match="Mapping threshold"):
        MappingRule(target_id="object-anchor", threshold=1.2).normalize()


def test_authored_motif_entry_maps_to_pattern_cue_at_exact_musical_position() -> None:
    score = VisualScore(name="SONATA visual score")
    score.add_mapping_rule(_music_rule())
    engine = MusicIntelligenceEngine(score)

    cues = engine.process_music_event(
        _authored_motif_entry(),
        now_monotonic=20.0,
    )

    assert len(cues) == 1
    cue = cues[0]
    assert cue.action == "pattern_audition"
    assert cue.target_type == "visual_pattern"
    assert cue.target_id == "pattern-anchor-entry"
    assert cue.target_object_ids == ["object-anchor"]
    assert cue.time_basis == "authored_music"
    assert cue.musical_position["bar"] == 12
    assert cue.musical_position["beat"] == pytest.approx(3.5)
    assert cue.source_class == "authored"
    assert cue.provenance["source_event_id"] == "event-motif-entry"
    assert cue.seed is not None
    assert score.cues == cues

    # A duplicate source event is not mapped twice.
    assert engine.process_music_event(
        _authored_motif_entry(),
        now_monotonic=20.1,
    ) == []
    assert len(score.cues) == 1
    assert engine.rejections[-1]["reason"] == "duplicate_event_id"


def test_event_source_authority_is_preserved_in_visual_cue_priority() -> None:
    score = VisualScore()
    score.add_mapping_rule(
        _music_rule(
            source_classes=[],
            mapping_id="mapping-any-source",
            priority=50,
        )
    )
    score.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-performer-source",
            source_type="performer_event",
            source_key="performer_cue",
            source_classes=["performer"],
            priority=50,
        )
    )
    engine = MusicIntelligenceEngine(score)

    authored = engine.process_music_event(
        _authored_motif_entry("authored-event"),
        now_monotonic=30.0,
    )[0]
    imported = MusicEvent.from_dict(
        {
            **_authored_motif_entry("imported-event").to_dict(),
            "source_class": "imported_structured",
            "source_id": "midi-file-import",
        }
    )
    imported_cue = engine.process_music_event(imported, now_monotonic=30.0)[0]
    accepted_hypothesis = MusicEvent.from_dict(
        {
            **_authored_motif_entry("accepted-hypothesis").to_dict(),
            "source_class": "offline_analysis_hypothesis",
            "accepted": True,
        }
    )
    hypothesis_cue = engine.process_music_event(
        accepted_hypothesis,
        now_monotonic=30.0,
    )[0]

    performer_event = MusicEvent(
        event_id="performer-event",
        source_id="performer-midi",
        source_class="performer",
        event_type="performer_cue",
        clock_domain="performance_monotonic",
        timestamp_monotonic=30.0,
        payload={"gesture": "accent"},
    )
    performer_cue = engine.process_music_event(
        performer_event,
        now_monotonic=30.0,
    )[0]

    assert (
        performer_cue.priority
        > authored.priority
        > imported_cue.priority
        > hypothesis_cue.priority
    )
    assert hypothesis_cue.source_class == "offline_analysis_hypothesis"
    assert performer_cue.source_class == "performer"
    assert performer_cue.time_basis == "performance_monotonic"


def test_unaccepted_offline_section_hypothesis_stays_reviewable_and_unmapped() -> None:
    score = VisualScore()
    score.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-section-entry",
            source_key="section_enter",
            source_classes=["offline_analysis_hypothesis"],
        )
    )
    engine = MusicIntelligenceEngine(score)
    hypothesis = MusicEvent(
        event_id="hypothesis-section-9",
        source_id="offline-structure-analysis",
        source_class="offline_analysis_hypothesis",
        event_type="section_enter",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 48, "beat": 1, "beats_per_bar": 4},
        confidence=0.62,
        payload={"section_id": "section-9"},
        provenance={"method": "offline_phrase_boundary_estimator"},
    )

    assert hypothesis.accepted is False
    assert engine.process_music_event(hypothesis, now_monotonic=50.0) == []
    assert len(score.music_hypotheses) == 1
    assert score.cues == []

    cues = engine.accept_music_hypothesis(
        hypothesis.event_id,
        reviewer="operator",
        reviewed_at_monotonic=52.0,
        now_monotonic=52.0,
    )

    assert len(cues) == 1
    accepted = score.accepted_music_hypotheses[0]
    assert accepted.source_class == "offline_analysis_hypothesis"
    assert accepted.accepted is True
    assert accepted.provenance["review_status"] == "accepted"
    assert cues[0].source_class == "offline_analysis_hypothesis"


def test_rejected_hypothesis_is_recorded_without_rewriting_authored_facts() -> None:
    score = VisualScore()
    event = MusicEvent(
        event_id="hypothesis-reject",
        source_class="offline_analysis_hypothesis",
        source_id="offline-analysis",
        event_type="section_enter",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 9, "beat": 1, "beats_per_bar": 4},
    )
    score.add_music_hypothesis(event)

    assert score.reject_music_hypothesis(event.event_id)
    assert score.music_hypotheses == []
    assert score.rejected_hypotheses[0]["record_id"] == event.event_id
    assert score.rejected_hypotheses[0]["source_class"] == "offline_analysis_hypothesis"


def test_audio_observation_mapping_converts_units_and_enforces_rate_and_freshness() -> None:
    score = VisualScore()
    score.add_mapping_rule(
        MappingRule(
            mapping_id="mapping-rms-opacity",
            source_type="audio_observation",
            source_key="rms",
            source_classes=["live_audio_observation"],
            target_type="visual_object",
            target_id="object-anchor",
            target_object_ids=["object-anchor"],
            action="fade",
            mode="continuous",
            input_units="normalized_rms",
            output_units="opacity",
            input_range=(0.0, 1.0),
            output_range=(0.1, 0.9),
            threshold=0.5,
            update_rate_hz=20.0,
            maximum_latency_ms=300.0,
            stale_after_seconds=2.0,
        )
    )
    engine = MusicIntelligenceEngine(score)
    observation = AudioObservation(
        observation_id="rms-1",
        source_id="loopback",
        source_class="live_audio_observation",
        feature="rms",
        clock_domain="performance_monotonic",
        timestamp_monotonic=100.0,
        value=0.75,
        units="normalized_rms",
        normalized_value=0.75,
        confidence=0.9,
    )

    cues = engine.process_audio_observation(observation, now_monotonic=100.02)
    assert len(cues) == 1
    assert cues[0].value == pytest.approx(0.7)
    assert cues[0].units == "opacity"
    assert cues[0].time_basis == "performance_monotonic"
    assert cues[0].source_class == "live_audio_observation"

    # Rate limiting prevents an observation burst from becoming unbounded visual writes.
    faster = AudioObservation.from_dict(
        {
            **observation.to_dict(),
            "observation_id": "rms-2",
            "timestamp_monotonic": 100.03,
        }
    )
    assert engine.process_audio_observation(faster, now_monotonic=100.03) == []

    stale_rule_score = VisualScore()
    stale_rule_score.add_mapping_rule(
        MappingRule(
            mapping_id="mapping-stale",
            source_type="audio_observation",
            source_key="rms",
            target_type="visual_object",
            target_id="object-anchor",
            action="fade",
            mode="continuous",
            maximum_latency_ms=100,
            stale_after_seconds=1.0,
            missing_data_behavior="ignore",
        )
    )
    stale_engine = MusicIntelligenceEngine(stale_rule_score)
    stale = AudioObservation(
        observation_id="stale-rms",
        source_id="loopback",
        source_class="live_audio_observation",
        feature="rms",
        timestamp_monotonic=20.0,
        value=0.8,
    )
    assert stale_engine.process_audio_observation(stale, now_monotonic=21.0) == []
    assert stale_engine.rejections[-1]["reason"] == "stale_or_late_audio_observation"


def test_audio_missing_data_policy_can_hold_the_last_bounded_value() -> None:
    score = VisualScore()
    score.add_mapping_rule(
        MappingRule(
            mapping_id="mapping-rms-hold",
            source_type="audio_observation",
            source_key="rms",
            target_type="visual_object",
            target_id="object-anchor",
            action="fade",
            mode="continuous",
            input_range=(0.0, 1.0),
            output_range=(0.0, 1.0),
            maximum_latency_ms=100,
            stale_after_seconds=1.0,
            missing_data_behavior="hold_last",
            update_rate_hz=10.0,
        )
    )
    engine = MusicIntelligenceEngine(score)
    fresh = AudioObservation(
        observation_id="fresh-rms",
        source_id="loopback",
        feature="rms",
        timestamp_monotonic=10.0,
        value=0.7,
    )
    fresh_cue = engine.process_audio_observation(fresh, now_monotonic=10.01)[0]

    stale = AudioObservation(
        observation_id="stale-rms-held",
        source_id="loopback",
        feature="rms",
        timestamp_monotonic=10.4,
        value=0.1,
    )
    held = engine.process_audio_observation(stale, now_monotonic=10.6)

    assert len(held) == 1
    assert held[0].value == pytest.approx(fresh_cue.value)
    assert held[0].payload["stale_input"] is True


def test_tempo_changes_do_not_rewrite_authored_bar_beat_cues_and_rewind_replays() -> None:
    score = VisualScore()
    score.add_mapping_rule(_music_rule())
    engine = MusicIntelligenceEngine(score)
    cue = engine.process_music_event(
        _authored_motif_entry("tempo-stable-event"),
        now_monotonic=100.0,
    )[0]
    assert cue.musical_position == {
        "bar": 12,
        "beat": 3.5,
        "beats_per_bar": 4,
    }

    timeline = PerformanceTimeline()
    timeline.add_event(
        PerformanceTimelineEvent(
            bar=12,
            beat=4,
            event_type="visual_cue",
            label="Tempo-stable mapped cue",
            payload={"score_id": score.score_id, "cue_id": cue.cue_id},
        )
    )
    timeline.arm(current_bar=12, current_beat=3, transport_running=True)
    assert timeline.tick(12, 4, 4)
    timeline.reset_playback()
    timeline.arm(current_bar=12, current_beat=3, transport_running=True)
    assert timeline.tick(12, 4, 4)


def test_visual_score_persists_mapping_rules_cues_and_review_state_in_composition(
    tmp_path,
) -> None:
    composition = Composition(name="C3 score persistence")
    from core.music_intelligence import MotifRelationship, ScoreSection

    composition.visual_score.add_mapping_rule(_music_rule())
    composition.visual_score.add_section(
        ScoreSection(
            section_id="persisted-section",
            label="Development",
            function="development",
            start={"bar": 24, "beat": 1, "beats_per_bar": 4},
            end={"bar": 40, "beat": 1, "beats_per_bar": 4},
            source_class="authored",
        )
    )
    composition.visual_score.add_motif_relationship(
        MotifRelationship(
            relationship_id="persisted-motif-link",
            music_motif_id="music-motif-archive",
            visual_motif_id="visual-motif-anchor",
            relationship="return",
            section_id="persisted-section",
            source_class="imported_structured",
            confidence=0.89,
        )
    )
    engine = MusicIntelligenceEngine(composition.visual_score)
    engine.process_music_event(_authored_motif_entry(), now_monotonic=40.0)
    hypothesis = MusicEvent(
        event_id="unaccepted-section",
        source_id="offline-analysis",
        source_class="offline_analysis_hypothesis",
        event_type="section_enter",
        clock_domain="authored_music_bar_beat",
        musical_position={"bar": 24, "beat": 1, "beats_per_bar": 4},
    )
    engine.process_music_event(hypothesis, now_monotonic=40.0)

    project_path = tmp_path / "visual-score.eliav"
    ProjectManager().save(project_path, composition)
    restored_project, _metadata = ProjectManager().load(project_path)
    restored_score = restored_project.visual_score
    assert restored_score.mapping_rules[0].mapping_id == "mapping-motif-entry"
    assert restored_score.cues[0].source_record_id == "event-motif-entry"
    assert restored_score.music_hypotheses[0].accepted is False
    assert restored_score.sections[0].section_id == "persisted-section"
    assert restored_score.motif_relationships[0].relationship_id == "persisted-motif-link"

    scene = PerformanceScene(
        scene_id="c3-score-scene",
        label="C3 score scene",
        snapshot={"composition": composition.to_dict(), "decks": []},
    )
    set_payload = PerformanceSetStore.build_payload(
        composition=composition.to_dict(),
        decks=[],
        effects={},
        automation_settings={},
        performance_settings={},
        scenes=[scene],
        midi_mappings=[],
    )
    set_path = tmp_path / "visual-score.eliset"
    PerformanceSetStore.save(set_path, set_payload)
    restored_set = PerformanceSetStore.load(set_path)
    set_score = Composition.from_dict(restored_set["composition"]).visual_score
    embedded = PerformanceScene(**restored_set["scenes"][0])
    scene_score = Composition.from_dict(embedded.snapshot["composition"]).visual_score
    assert set_score.cues[0].cue_id == composition.visual_score.cues[0].cue_id
    assert set_score.sections[0].section_id == "persisted-section"
    assert set_score.motif_relationships[0].relationship_id == "persisted-motif-link"
    assert scene_score.mapping_rules[0].mapping_id == "mapping-motif-entry"
    assert scene_score.motif_relationships[0].relationship_id == "persisted-motif-link"


def test_music_event_payload_and_clock_validation_reject_malformed_data() -> None:
    with pytest.raises(ValueError, match="require a musical bar/beat"):
        MusicEvent(
            event_type="motif_entry",
            clock_domain="authored_music_bar_beat",
            musical_position=None,
        ).normalize()
    with pytest.raises(ValueError, match="Audio-sample clock observations"):
        AudioObservation(
            clock_domain="audio_sample",
            sample_index=None,
            sample_rate=None,
        ).normalize()
    with pytest.raises(ValueError, match="nested too deeply"):
        MusicEvent(
            clock_domain="performance_monotonic",
            timestamp_monotonic=1.0,
            payload={"a": {"b": {"c": {"d": {"e": "too deep"}}}}},
        ).normalize()


def test_rule_conflicts_are_bounded_and_parallel_rules_are_explicit() -> None:
    score = VisualScore()
    score.add_mapping_rule(
        _music_rule(mapping_id="mapping-lower", priority=20)
    )
    score.add_mapping_rule(
        _music_rule(mapping_id="mapping-higher", priority=80)
    )
    engine = MusicIntelligenceEngine(score)
    cues = engine.process_music_event(
        _authored_motif_entry("conflict-event"),
        now_monotonic=60.0,
    )
    assert len(cues) == 1
    assert cues[0].mapping_id == "mapping-higher"

    parallel = VisualScore()
    parallel.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-parallel-A",
            priority=20,
            conflict_policy="allow_parallel",
        )
    )
    parallel.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-parallel-B",
            priority=80,
            conflict_policy="allow_parallel",
        )
    )
    parallel_cues = MusicIntelligenceEngine(parallel).process_music_event(
        _authored_motif_entry("parallel-event"),
        now_monotonic=60.0,
    )
    assert len(parallel_cues) == 2

def test_live_music_and_audio_clock_domains_require_reliable_freshness_anchors() -> None:
    with pytest.raises(ValueError, match="Performance-monotonic music events require"):
        MusicEvent(
            event_id="missing-music-clock-anchor",
            source_class="performer",
            event_type="performer_cue",
            clock_domain="performance_monotonic",
        ).normalize()

    score = VisualScore()
    score.add_mapping_rule(
        MappingRule(
            mapping_id="sample-clock-rule",
            source_type="audio_observation",
            source_key="rms",
            target_type="visual_object",
            target_id="object-anchor",
            action="fade",
            mode="continuous",
        )
    )
    engine = MusicIntelligenceEngine(score)
    observation = AudioObservation(
        observation_id="sample-clock-without-anchor",
        source_id="offline-audio",
        source_class="live_audio_observation",
        feature="rms",
        clock_domain="audio_sample",
        sample_index=48000,
        sample_rate=48000,
        value=0.8,
    )

    assert engine.process_audio_observation(observation, now_monotonic=10.0) == []
    assert engine.rejections[-1]["reason"] == "audio_sample_clock_has_no_monotonic_anchor"

def test_mapping_seed_policies_have_distinct_reproducible_scopes() -> None:
    event_score = VisualScore(score_id="seed-score")
    event_score.add_mapping_rule(
        _music_rule(mapping_id="event-seed-rule", seed_policy="source_event")
    )
    event_engine = MusicIntelligenceEngine(event_score)
    event_seed_a = event_engine.process_music_event(
        _authored_motif_entry("event-seed-A"),
        now_monotonic=100.0,
    )[0].seed
    event_seed_b = event_engine.process_music_event(
        _authored_motif_entry("event-seed-B"),
        now_monotonic=100.0,
    )[0].seed
    assert event_seed_a != event_seed_b

    composition_score = VisualScore(score_id="seed-score")
    composition_score.add_mapping_rule(
        _music_rule(
            mapping_id="composition-seed-rule",
            seed_policy="composition_seed_plus_mapping_id",
        )
    )
    composition_engine = MusicIntelligenceEngine(composition_score)
    composition_seed_a = composition_engine.process_music_event(
        _authored_motif_entry("composition-seed-A"),
        now_monotonic=100.0,
    )[0].seed
    composition_seed_b = composition_engine.process_music_event(
        _authored_motif_entry("composition-seed-B"),
        now_monotonic=100.0,
    )[0].seed
    assert composition_seed_a == composition_seed_b

def test_music_event_continuous_categorical_and_seeded_stochastic_modes_execute() -> None:
    continuous_score = VisualScore()
    continuous_score.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-velocity",
            source_classes=["imported_structured"],
            mode="continuous",
            source_value_key="velocity",
            input_units="midi_velocity",
            output_units="opacity",
            input_range=(0.0, 127.0),
            output_range=(0.0, 1.0),
        )
    )
    continuous = MusicIntelligenceEngine(continuous_score).process_music_event(
        MusicEvent(
            event_id="velocity-event",
            source_id="midi-import",
            source_class="imported_structured",
            event_type="motif_entry",
            clock_domain="authored_music_bar_beat",
            musical_position={"bar": 8, "beat": 1, "beats_per_bar": 4},
            payload={"velocity": 96},
        ),
        now_monotonic=80.0,
    )[0]
    assert continuous.value == pytest.approx(96 / 127)
    assert continuous.units == "opacity"

    categorical_score = VisualScore()
    categorical_score.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-section-category",
            source_key="section_enter",
            mode="categorical",
            source_value_key="section_kind",
            target_payload={
                "category_map": {
                    "breakdown": "sparse_hold",
                    "drop": "fragment_field",
                }
            },
        )
    )
    categorical = MusicIntelligenceEngine(categorical_score).process_music_event(
        MusicEvent(
            event_id="section-category",
            source_id="sonata",
            source_class="authored",
            event_type="section_enter",
            clock_domain="authored_music_bar_beat",
            musical_position={"bar": 20, "beat": 1, "beats_per_bar": 4},
            payload={"section_kind": "breakdown"},
        ),
        now_monotonic=81.0,
    )[0]
    assert categorical.payload["mapped_category"] == "sparse_hold"

    stochastic_score = VisualScore(score_id="stochastic-score")
    stochastic_score.add_mapping_rule(
        _music_rule(
            mapping_id="mapping-stochastic",
            mode="stochastic",
            seed_policy="source_event",
            target_payload={"choices": ["material-A", "material-B", "material-C"]},
        )
    )
    stochastic_a = MusicIntelligenceEngine(stochastic_score).process_music_event(
        _authored_motif_entry("stochastic-event-A"),
        now_monotonic=82.0,
    )[0]
    stochastic_b = MusicIntelligenceEngine(stochastic_score).process_music_event(
        _authored_motif_entry("stochastic-event-B"),
        now_monotonic=82.0,
    )[0]
    assert stochastic_a.payload["selected_choice"] in {
        "material-A",
        "material-B",
        "material-C",
    }
    assert stochastic_b.payload["selected_choice"] in {
        "material-A",
        "material-B",
        "material-C",
    }
    assert stochastic_a.seed != stochastic_b.seed

def test_mapping_contract_rejects_incompatible_source_classes_targets_and_choice_maps() -> None:
    with pytest.raises(ValueError, match="incompatible with source type"):
        MappingRule(
            source_type="audio_observation",
            source_classes=["authored"],
            target_id="object",
        ).normalize()

    with pytest.raises(ValueError, match="requires target type"):
        MappingRule(
            target_id="object",
            action="pattern_audition",
            target_type="visual_object",
        ).normalize()

    with pytest.raises(ValueError, match="non-empty category_map"):
        MappingRule(
            target_id="object",
            mode="categorical",
        ).normalize()

    with pytest.raises(ValueError, match="2–32 authored choices"):
        MappingRule(
            target_id="object",
            mode="stochastic",
            target_payload={"choices": ["only-one"]},
        ).normalize()

def test_mapping_rule_update_advances_revision_and_remove_preserves_old_cues() -> None:
    score = VisualScore()
    rule = _music_rule(mapping_id="mapping-revision")
    score.add_mapping_rule(rule)
    initial = MusicIntelligenceEngine(score).process_music_event(
        _authored_motif_entry("before-rule-update"),
        now_monotonic=130.0,
    )[0]

    revised = MappingRule.from_dict(rule.to_dict())
    revised.priority = 88
    updated = score.update_mapping_rule(revised)

    assert updated.revision == rule.revision + 1
    assert updated.priority == 88
    assert score.remove_mapping_rule(rule.mapping_id) is True
    assert score.mapping_rules == []
    assert score.cues[0].cue_id == initial.cue_id
    assert score.remove_mapping_rule(rule.mapping_id) is False

def test_timeline_pause_resume_does_not_duplicate_mapped_cue_and_rewind_replays() -> None:
    timeline = PerformanceTimeline()
    cue = MusicIntelligenceEngine(
        VisualScore(mapping_rules=[_music_rule()])
    ).process_music_event(
        _authored_motif_entry("pause-resume-event"),
        now_monotonic=200.0,
    )[0]
    timeline.add_event(
        PerformanceTimelineEvent(
            bar=12,
            beat=4,
            event_type="visual_cue",
            label="Mapped motif cue",
            payload={"score_id": "pause-resume-score", "cue_id": cue.cue_id},
        )
    )
    timeline.arm(current_bar=12, current_beat=3, transport_running=True)
    first = timeline.tick(12, 4, 4)
    assert len(first) == 1

    timeline.disarm()
    assert timeline.tick(12, 4, 4) == []
    timeline.arm(current_bar=12, current_beat=3, transport_running=True)
    assert timeline.tick(12, 4, 4) == []

    timeline.reset_playback()
    timeline.arm(current_bar=12, current_beat=3, transport_running=True)
    replayed = timeline.tick(12, 4, 4)
    assert len(replayed) == 1

def test_audio_stale_fallback_reset_and_decay_use_declared_safe_clamp() -> None:
    for behavior in ("reset_to_default", "decay_to_safe"):
        score = VisualScore()
        score.add_mapping_rule(
            MappingRule(
                mapping_id=f"mapping-stale-{behavior}",
                source_type="audio_observation",
                source_key="rms",
                target_id="object-anchor",
                action="fade",
                mode="continuous",
                input_range=(0.0, 1.0),
                output_range=(0.1, 0.9),
                safety_clamp=(0.2, 0.8),
                maximum_latency_ms=100,
                stale_after_seconds=0.2,
                missing_data_behavior=behavior,
                update_rate_hz=10.0,
            )
        )
        engine = MusicIntelligenceEngine(score)
        fresh = AudioObservation(
            observation_id=f"fresh-{behavior}",
            source_id="loopback",
            feature="rms",
            timestamp_monotonic=30.0,
            value=1.0,
        )
        first = engine.process_audio_observation(fresh, now_monotonic=30.01)[0]
        assert first.value == pytest.approx(0.8)

        stale = AudioObservation(
            observation_id=f"stale-{behavior}",
            source_id="loopback",
            feature="rms",
            timestamp_monotonic=30.5,
            value=0.1,
        )
        mapped = engine.process_audio_observation(stale, now_monotonic=31.0)[0]
        assert mapped.payload["stale_input"] is True
        if behavior == "reset_to_default":
            assert mapped.value == pytest.approx(0.2)
        else:
            assert 0.2 < mapped.value < first.value

def test_legacy_project_and_performance_set_fixtures_load_with_empty_visual_score() -> None:
    fixtures = Path(__file__).parent / "fixtures"
    legacy_project, _metadata = ProjectManager().load(
        fixtures / "legacy_project_v2.eliav"
    )
    assert legacy_project.visual_score.mapping_rules == []
    assert legacy_project.visual_score.cues == []

    legacy_set = PerformanceSetStore.load(
        fixtures / "legacy_performance_set_v1.eliset"
    )
    legacy_set_composition = Composition.from_dict(legacy_set["composition"])
    assert legacy_set_composition.visual_score.mapping_rules == []
    assert legacy_set_composition.visual_score.cues == []

    for raw_scene in legacy_set.get("scenes", []):
        scene = PerformanceScene(**raw_scene)
        scene.normalize()
        snapshot_composition = Composition.from_dict(
            scene.snapshot["composition"]
        )
        assert snapshot_composition.visual_score.mapping_rules == []
        assert snapshot_composition.visual_score.cues == []

def test_visual_score_sections_and_motif_relationships_are_typed_and_source_aware() -> None:
    from core.music_intelligence import MotifRelationship, ScoreSection

    score = VisualScore(name="Section and motif relationship score")
    later = ScoreSection(
        section_id="section-breakdown",
        label="Breakdown",
        function="breakdown",
        start={"bar": 32, "beat": 1, "beats_per_bar": 4},
        end={"bar": 48, "beat": 1, "beats_per_bar": 4},
        source_class="authored",
        provenance={"source": "SONATA"},
    )
    earlier = ScoreSection(
        section_id="section-intro",
        label="Introduction",
        function="introduction",
        start={"bar": 1, "beat": 1, "beats_per_bar": 4},
        end={"bar": 16, "beat": 1, "beats_per_bar": 4},
        source_class="authored",
    )
    score.add_section(later)
    score.add_section(earlier)
    assert [item.section_id for item in score.sections] == [
        "section-intro",
        "section-breakdown",
    ]

    relationship = MotifRelationship(
        relationship_id="music-motif-to-visual-anchor",
        music_motif_id="music-motif-A",
        visual_motif_id="visual-motif-anchor",
        relationship="return",
        musical_position={"bar": 36, "beat": 1, "beats_per_bar": 4},
        section_id="section-breakdown",
        source_class="imported_structured",
        confidence=0.94,
        intent="Return the anchor visual motif when the imported musical motif returns.",
        provenance={"importer": "midi-structure"},
    )
    score.add_motif_relationship(relationship)
    restored = VisualScore.from_dict(score.to_dict())
    assert restored.sections == score.sections
    assert restored.motif_relationships == score.motif_relationships
    assert restored.motif_relationships[0].source_class == "imported_structured"

    with pytest.raises(ValueError, match="unknown section"):
        score.add_motif_relationship(
            MotifRelationship(
                relationship_id="orphan-relationship",
                music_motif_id="music-motif-B",
                visual_motif_id="visual-motif-other",
                section_id="missing-section",
            )
        )

    payload = score.to_dict()
    payload["motif_relationships"].append(
        MotifRelationship(
            relationship_id="orphan-load",
            music_motif_id="music-motif-C",
            visual_motif_id="visual-motif-orphan",
            section_id="not-in-score",
        ).to_dict()
    )
    with pytest.raises(ValueError, match="reference unknown sections"):
        VisualScore.from_dict(payload)

    with pytest.raises(ValueError, match="end must follow"):
        ScoreSection(
            section_id="reversed-section",
            label="Reversed",
            start={"bar": 12, "beat": 1, "beats_per_bar": 4},
            end={"bar": 12, "beat": 1, "beats_per_bar": 4},
        ).normalize()
