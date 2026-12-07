import ast
from dataclasses import replace
from pathlib import Path

import pytest

from context_model import (
    AudioFeatureMeasurement,
    AudioObservationContext,
    ArtistIntentContext,
    ControlLock,
    MusicalContext,
    ParameterOverride,
    PerceptualContext,
    PerceptualMetricEstimate,
    RendererIndependentPlanningSnapshot,
    RuntimeContext,
    VisualCompositionContext,
    VisualObjectContext,
    VisualMemoryContext,
)
from director import OperatingMode


def _snapshot():
    musical = MusicalContext(
        source_id="sonata",
        source_class="authored_fact",
        clock_domain="bar_beat",
        confidence=1.0,
        section_id="section-a",
        phrase_id="phrase-04",
        motif_ids=("music-motif-a",),
        musical_position=(12, 1.0),
        provenance_id="score-v1",
    )
    audio = AudioObservationContext(
        source_id="live-audio",
        source_class="live_audio_observation",
        clock_domain="monotonic",
        analysis_window_seconds=0.25,
        captured_at_seconds=100.0,
        age_seconds=0.05,
        freshness_seconds=1.0,
        confidence=0.88,
        measurements=(
            AudioFeatureMeasurement(
                "audio.rms", 0.42, "normalized_amplitude", 0.91, "frame-100"
            ),
            AudioFeatureMeasurement(
                "audio.onset", 0.16, "normalized_activity", 0.8, "frame-100"
            ),
        ),
    )
    visual = VisualCompositionContext(
        scene_id="scene-main",
        composition_revision=19,
        objects=(
            VisualObjectContext(
                object_id="anchor-object",
                layer_id="layer-anchor",
                revision=7,
                role="anchor",
                motif_ids=("visual-motif-anchor",),
            ),
            VisualObjectContext(
                object_id="fragment-object",
                layer_id="layer-fragment",
                revision=4,
                role="support",
                motif_ids=("visual-motif-fragment",),
                gesture_ids=("gesture-fragment-return",),
                pattern_ids=("pattern-fragment-a",),
                lineage_parent_ids=("source-object-1",),
            ),
        ),
        recent_history_ids=("decision-17", "decision-18"),
        active_transition_ids=("transition-3",),
    )
    perceptual = PerceptualContext(
        metrics=(
            PerceptualMetricEstimate(
                metric_id="coverage",
                value=0.61,
                unit="normalized_screen_area",
                method="composition_geometry_v1",
                confidence=0.82,
                age_seconds=0.03,
                freshness_seconds=0.5,
                resolution=(1920, 1440),
            ),
            PerceptualMetricEstimate(
                metric_id="negative_space",
                value=0.34,
                unit="normalized_screen_area",
                method="composition_geometry_v1",
                confidence=0.76,
                age_seconds=0.03,
                freshness_seconds=0.5,
                resolution=(1920, 1440),
            ),
        )
    )
    artist = ArtistIntentContext(
        visual_brief_id="brief-idm-01",
        visual_brief_revision=3,
        visual_identity_id="identity-nocturnal",
        visual_identity_revision=2,
        authored_score_id="score-idm-01",
        operating_mode=OperatingMode.HYBRID,
        locks=(ControlLock("anchor-object", "object", "performer lock"),),
        overrides=(
            ParameterOverride("fragment-object", "opacity", "performer", True),
        ),
        freeze_scopes=("scene:scene-main",),
        allowed_strategy_ids=("phrase-return", "density-subtraction"),
        stochastic_variation_allowed=True,
    )
    runtime = RuntimeContext(
        frame_budget_ms=16.67,
        planning_budget_ms=4.0,
        cpu_pressure=0.33,
        gpu_pressure=0.4,
        memory_pressure=0.2,
        output_profile_id="projector-1080p",
        safety_profile_id="venue-safe-v2",
        capabilities=("alpha", "transform", "blend"),
        candidate_limit=6,
    )
    return RendererIndependentPlanningSnapshot(
        trigger_id="phrase-enter-12",
        work_id="work-jihanki",
        track_id="track-archive",
        composition_revision=19,
        captured_at_monotonic_seconds=100.05,
        seed=991,
        musical=musical,
        audio=audio,
        visual=visual,
        perceptual=perceptual,
        artist=artist,
        runtime=runtime,
        memory=VisualMemoryContext(
            work_key="work-jihanki",
            track_key="track-archive",
            phrase_key="phrase-04",
            immediate_entry_ids=("decision-18",),
            track_entry_ids=("decision-12", "decision-18"),
            work_entry_ids=("decision-08", "decision-18"),
            recent_decision_ids=("decision-17", "decision-18"),
            immediate_capacity=8,
            track_capacity=32,
            work_capacity=64,
        ),
    )


def test_full_renderer_independent_snapshot_is_immutable_and_serializable():
    snapshot = _snapshot()
    serialized = snapshot.to_dict()

    assert serialized["musical"]["section_id"] == "section-a"
    assert serialized["audio"]["analysis_window_seconds"] == 0.25
    assert serialized["visual"]["objects"][1]["lineage_parent_ids"] == ("source-object-1",)
    assert serialized["perceptual"]["metrics"][0]["method"] == "composition_geometry_v1"
    assert serialized["artist"]["operating_mode"] == "hybrid"
    assert serialized["runtime"]["candidate_limit"] == 6
    assert snapshot.fingerprint == _snapshot().fingerprint
    with pytest.raises((AttributeError, TypeError)):
        snapshot.trigger_id = "mutated"


def test_snapshot_fingerprint_changes_when_context_changes():
    snapshot = _snapshot()
    changed_audio = replace(
        snapshot,
        audio=replace(snapshot.audio, confidence=0.2),
    )
    changed_mode = replace(
        snapshot,
        artist=replace(snapshot.artist, operating_mode=OperatingMode.ASSISTED),
    )
    changed_metric = replace(
        snapshot,
        perceptual=replace(
            snapshot.perceptual,
            metrics=(
                replace(snapshot.perceptual.metrics[0], value=0.99),
                snapshot.perceptual.metrics[1],
            ),
        ),
    )

    assert changed_audio.fingerprint != snapshot.fingerprint
    assert changed_mode.fingerprint != snapshot.fingerprint
    assert changed_metric.fingerprint != snapshot.fingerprint


def test_audio_and_perceptual_freshness_are_explicit_not_silently_optimistic():
    snapshot = _snapshot()
    assert snapshot.audio.is_fresh is True
    assert snapshot.perceptual.get("coverage").is_fresh is True

    stale_audio = replace(
        snapshot.audio,
        age_seconds=2.0,
    )
    stale_metric = replace(
        snapshot.perceptual.metrics[0],
        age_seconds=3.0,
    )
    assert stale_audio.is_fresh is False
    assert stale_metric.is_fresh is False


def test_visual_identity_association_is_one_to_one():
    snapshot = _snapshot()
    with pytest.raises(ValueError, match="one-to-one"):
        replace(
            snapshot.visual,
            objects=(
                snapshot.visual.objects[0],
                replace(snapshot.visual.objects[1], layer_id="layer-anchor"),
            ),
        )


def test_duplicate_visual_object_ids_are_rejected():
    snapshot = _snapshot()
    with pytest.raises(ValueError, match="identities must be unique"):
        replace(
            snapshot.visual,
            objects=(snapshot.visual.objects[0], snapshot.visual.objects[0]),
        )


def test_lineage_motif_gesture_pattern_and_history_are_kept_as_references():
    snapshot = _snapshot()
    fragment = snapshot.visual.objects[1]

    assert fragment.object_id == "fragment-object"
    assert fragment.motif_ids == ("visual-motif-fragment",)
    assert fragment.gesture_ids == ("gesture-fragment-return",)
    assert fragment.pattern_ids == ("pattern-fragment-a",)
    assert fragment.lineage_parent_ids == ("source-object-1",)
    assert snapshot.visual.recent_history_ids == ("decision-17", "decision-18")


def test_artist_authority_and_stochastic_permission_are_preserved():
    snapshot = _snapshot()
    assert snapshot.artist.operating_mode is OperatingMode.HYBRID
    assert snapshot.artist.locks[0].target_id == "anchor-object"
    assert snapshot.artist.overrides[0].active is True
    assert snapshot.artist.freeze_scopes == ("scene:scene-main",)
    assert snapshot.artist.allowed_strategy_ids == (
        "phrase-return",
        "density-subtraction",
    )
    assert snapshot.artist.stochastic_variation_allowed is True


def test_runtime_budgets_and_safety_profile_are_explicit():
    snapshot = _snapshot()
    assert snapshot.runtime.planning_budget_ms == 4.0
    assert snapshot.runtime.frame_budget_ms == 16.67
    assert snapshot.runtime.safety_profile_id == "venue-safe-v2"
    assert snapshot.runtime.output_profile_id == "projector-1080p"

    with pytest.raises(ValueError, match="candidate_limit"):
        replace(snapshot.runtime, candidate_limit=9)


def test_snapshot_rejects_composition_revision_mismatch():
    snapshot = _snapshot()
    with pytest.raises(ValueError, match="revisions must match"):
        replace(
            snapshot,
            visual=replace(snapshot.visual, composition_revision=18),
        )


def test_context_models_reject_out_of_range_confidence():
    with pytest.raises(ValueError, match="confidence"):
        MusicalContext(
            source_id="score",
            source_class="authored_fact",
            clock_domain="bar_beat",
            confidence=1.2,
        )


def test_context_model_has_no_application_clock_renderer_or_network_imports():
    source = Path(__file__).with_name("context_model.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden_roots = {
        "core",
        "ui",
        "PySide6",
        "PyQt6",
        "OpenGL",
        "moderngl",
        "time",
        "threading",
        "asyncio",
        "sched",
        "socket",
        "urllib",
        "requests",
    }
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    assert imported.isdisjoint(forbidden_roots)



def test_visual_memory_context_keeps_bounded_horizon_references():
    snapshot = _snapshot()
    serialized = snapshot.to_dict()
    memory = serialized["memory"]

    assert memory["work_key"] == "work-jihanki"
    assert memory["track_key"] == "track-archive"
    assert memory["phrase_key"] == "phrase-04"
    assert memory["immediate_entry_ids"] == ("decision-18",)
    assert memory["track_entry_ids"] == ("decision-12", "decision-18")
    assert memory["work_entry_ids"] == ("decision-08", "decision-18")
    assert len(memory["recent_decision_ids"]) <= memory["track_capacity"]


def test_visual_memory_context_rejects_entries_beyond_horizon_capacity():
    with pytest.raises(ValueError, match="Immediate memory references exceed"):
        VisualMemoryContext(
            work_key="work",
            track_key="track",
            phrase_key="phrase",
            immediate_entry_ids=("a", "b"),
            immediate_capacity=1,
        )
