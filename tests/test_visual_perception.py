from __future__ import annotations

import copy

import pytest

from core.automation import AutomationDirector
from core.composition import Composition, Layer
from core.visual_model import VisualObject
from core.visual_perception import (
    PerceptualCandidate,
    PerceptualContext,
    VisualPerceptionEngine,
)


def _layer(
    layer_id: str,
    *,
    position=(0.5, 0.5),
    scale=(0.5, 0.5),
    role: str = "unassigned",
    source: str = "generator",
    generator: str | None = "geometry",
    settings: dict | None = None,
    opacity: float = 1.0,
) -> Layer:
    return Layer(
        id=layer_id,
        name=layer_id,
        source_type=source,
        generator_type=generator,
        generator_settings=dict(settings or {}),
        position=position,
        scale=scale,
        opacity=opacity,
    )


def test_perceptual_context_round_trips_and_rejects_invalid_targets() -> None:
    context = PerceptualContext(
        density_min=0.2,
        density_max=0.65,
        attention_mode="hierarchical",
        minimum_negative_space=0.35,
        maximum_motion_activity=0.8,
        minimum_contrast_ratio=2.0,
        maximum_contrast_ratio=12.0,
        safe_region=(0.08, 0.06, 0.84, 0.88),
        minimum_safe_region_clearance=0.9,
        require_safe_region_clearance=True,
        maximum_foreground_figures=2,
        allow_intentional_overload=False,
        revision=4,
    )
    restored = PerceptualContext.from_dict(context.to_dict())

    assert restored == context
    assert restored.has_authored_constraints is True

    with pytest.raises(ValueError, match="cannot exceed"):
        PerceptualContext(density_min=0.8, density_max=0.2).normalize()
    with pytest.raises(ValueError, match="inside the canvas"):
        PerceptualContext(safe_region=(0.8, 0.8, 0.4, 0.4)).normalize()
    with pytest.raises(ValueError, match="attention mode"):
        PerceptualContext(attention_mode="always_sparse").normalize()


def test_legacy_compositions_load_unconstrained_perceptual_defaults() -> None:
    composition = Composition.from_dict({"name": "Legacy", "layers": []})

    assert composition.perceptual_context == PerceptualContext()
    assert composition.perceptual_context.has_authored_constraints is False
    assert composition.to_dict()["perceptual_context"]["schema_version"] == 1


def test_estimator_measures_coverage_overlap_roles_and_negative_space() -> None:
    composition = Composition(width=1280, height=720)
    first = _layer("foreground", scale=(0.6, 0.6))
    second = _layer("background", scale=(0.6, 0.6))
    composition.add_layer(first)
    composition.add_layer(second)
    composition.visual_object_for_layer(first.id).role = "foreground_anchor"
    composition.visual_object_for_layer(second.id).role = "background_environment"

    estimate = VisualPerceptionEngine().analyze(composition)

    assert estimate.resolution == (1280, 720)
    assert estimate.visible_object_count == 2
    assert 0.2 < estimate.screen_coverage < 0.5
    assert estimate.overlap > 0.9
    assert estimate.negative_space == pytest.approx(1.0 - estimate.screen_coverage)
    assert estimate.role_distribution["foreground"] == 1
    assert estimate.role_distribution["background"] == 1
    assert estimate.foreground_figure_count == 1
    assert estimate.dominant_object_id == first.visual_object_id
    assert estimate.source == "composition_metadata_heuristic"
    assert 0.0 < estimate.confidence < 1.0


def test_estimator_uses_authored_colours_and_explicit_generator_proxies() -> None:
    composition = Composition(background="#000000")
    layer = _layer(
        "colourful-generator",
        settings={
            "primary_color": "#ffffff",
            "secondary_color": "#777777",
            "density": 30,
            "line_count": 200,
            "animation_speed": 2.0,
            "animation_amount": 0.6,
        },
    )
    composition.add_layer(layer)

    estimate = VisualPerceptionEngine().analyze(composition)

    assert estimate.luminance_range == pytest.approx((0.184, 1.0), abs=0.01)
    assert estimate.contrast_range is not None
    assert estimate.contrast_range[0] > 1.0
    assert estimate.edge_texture_activity is not None
    assert estimate.motion_activity == pytest.approx(0.55)
    assert estimate.metric_confidence["edge_texture_activity"] > 0.0
    assert estimate.metric_confidence["motion_activity"] > 0.0


def test_video_without_pixel_analysis_does_not_claim_texture_or_motion_measurement() -> None:
    composition = Composition()
    composition.add_layer(
        _layer(
            "footage",
            source="video",
            generator=None,
            settings={},
        )
    )

    estimate = VisualPerceptionEngine().analyze(composition)

    assert estimate.edge_texture_activity is None
    assert estimate.motion_activity is None
    assert estimate.metric_confidence["edge_texture_activity"] == 0.0
    assert estimate.metric_confidence["motion_activity"] == 0.0


def test_safe_region_and_typography_are_reported_as_metadata_proxies() -> None:
    composition = Composition()
    text = _layer(
        "title",
        position=(0.02, 0.5),
        scale=(0.4, 0.08),
        generator="text",
        settings={"text": "IDM / VISUAL SCORE", "primary_color": "#ffffff"},
    )
    composition.add_layer(text)
    composition.visual_object_for_layer(text.id).material = "typographic"

    estimate = VisualPerceptionEngine().analyze(composition)

    assert estimate.safe_region_violations == 1
    assert estimate.safe_region_clearance == 0.0
    assert estimate.text_legibility_estimate is not None
    assert estimate.metric_confidence["text_legibility"] < 0.5


def test_analysis_is_bounded_and_reports_truncation() -> None:
    composition = Composition(layers=[])
    for index in range(300):
        layer = _layer(f"layer-{index}", position=(0.5, 0.5), scale=(0.02, 0.02))
        composition.add_layer(layer)

    estimate = VisualPerceptionEngine().analyze(composition)

    assert estimate.visible_object_count == 256
    assert estimate.truncated is True


def test_unconstrained_context_does_not_impose_universal_sparsity() -> None:
    engine = VisualPerceptionEngine()
    composition = Composition()
    for index in range(12):
        composition.add_layer(
            _layer(f"layer-{index}", position=(0.5, 0.5), scale=(0.5, 0.5))
        )
    estimate = engine.analyze(composition)
    context = PerceptualContext()

    ranked = engine.rank_candidates(
        [
            PerceptualCandidate("hold", "hold", estimate),
            PerceptualCandidate("add", "add_activity", estimate),
        ],
        context,
    )

    assert [item.candidate_id for item in ranked] == ["hold", "add"]
    assert ranked[0].score == pytest.approx(ranked[1].score)
    assert ranked[0].score == pytest.approx(1.0)


def test_hold_beats_unnecessary_additional_activity_for_focused_scene() -> None:
    engine = VisualPerceptionEngine()
    base = Composition()
    anchor = _layer("anchor", scale=(0.7, 0.7))
    base.add_layer(anchor)
    base.visual_object_for_layer(anchor.id).role = "foreground_anchor"
    for index in range(4):
        accent = _layer(
            f"accent-{index}",
            position=(0.5, 0.5),
            scale=(0.45, 0.45),
            opacity=0.55,
        )
        base.add_layer(accent)
        base.visual_object_for_layer(accent.id).role = "foreground_accent"

    active = copy.deepcopy(base)
    extra = _layer("unnecessary-accent", scale=(0.55, 0.55), opacity=0.8)
    active.add_layer(extra)
    active.visual_object_for_layer(extra.id).role = "foreground_accent"

    context = PerceptualContext(
        attention_mode="focused",
        density_max=0.45,
        minimum_negative_space=0.45,
        maximum_foreground_figures=1,
    )
    ranked = engine.rank_candidates(
        [
            PerceptualCandidate("hold", "hold", engine.analyze(base)),
            PerceptualCandidate("add", "add_activity", engine.analyze(active)),
        ],
        context,
    )

    assert ranked[0].candidate_id == "hold"
    assert ranked[0].score > ranked[1].score
    assert ranked[1].component_scores["foreground_count"] < 1.0


def test_subtraction_can_outscore_added_activity_when_it_restores_hierarchy() -> None:
    engine = VisualPerceptionEngine()
    base = Composition()
    anchor = _layer("anchor", scale=(0.58, 0.58), opacity=1.0)
    base.add_layer(anchor)
    base.visual_object_for_layer(anchor.id).role = "foreground_anchor"
    for index in range(5):
        accent = _layer(
            f"accent-{index}",
            position=(0.5, 0.5),
            scale=(0.42, 0.42),
            opacity=0.6,
        )
        base.add_layer(accent)
        base.visual_object_for_layer(accent.id).role = "foreground_accent"

    subtract = copy.deepcopy(base)
    for index in range(1, 6):
        subtract.get_layer(f"accent-{index - 1}").visible = False

    add = copy.deepcopy(base)
    for index in range(3):
        layer = _layer(
            f"extra-{index}",
            position=(0.5, 0.5),
            scale=(0.55, 0.55),
            opacity=0.8,
        )
        add.add_layer(layer)
        add.visual_object_for_layer(layer.id).role = "foreground_accent"

    context = PerceptualContext(
        attention_mode="focused",
        density_max=0.45,
        minimum_negative_space=0.45,
        maximum_foreground_figures=1,
    )
    ranked = engine.rank_candidates(
        [
            PerceptualCandidate("add", "add_activity", engine.analyze(add)),
            PerceptualCandidate("subtract", "subtraction", engine.analyze(subtract)),
            PerceptualCandidate("hold", "hold", engine.analyze(base)),
        ],
        context,
    )

    assert ranked[0].candidate_id == "subtract"
    assert ranked[0].score > ranked[1].score
    assert ranked[0].score > ranked[2].score


def test_required_safe_region_is_a_hard_candidate_constraint() -> None:
    engine = VisualPerceptionEngine()
    composition = Composition()
    layer = _layer("off-safe-title", position=(0.01, 0.5), scale=(0.5, 0.1))
    composition.add_layer(layer)
    composition.visual_object_for_layer(layer.id).material = "typographic"
    context = PerceptualContext(
        require_safe_region_clearance=True,
        minimum_safe_region_clearance=1.0,
    )
    evaluation = engine.evaluate_candidate(
        PerceptualCandidate("unsafe", "add_title", engine.analyze(composition)),
        context,
    )

    assert evaluation.accepted is False
    assert evaluation.score == 0.0
    assert evaluation.hard_violations

def test_perceptual_context_persists_through_project_set_and_embedded_scene(tmp_path) -> None:
    from core.performance_environment import PerformanceScene, PerformanceSetStore
    from core.project_manager import ProjectManager

    composition = Composition(name="Authored perception")
    composition.perceptual_context = PerceptualContext(
        density_min=0.18,
        density_max=0.58,
        attention_mode="focused",
        minimum_negative_space=0.32,
        maximum_motion_activity=0.62,
        safe_region=(0.08, 0.07, 0.84, 0.86),
        minimum_safe_region_clearance=0.95,
        require_safe_region_clearance=True,
        maximum_foreground_figures=1,
        revision=9,
    )

    project_path = tmp_path / "perceptual-context.eliav"
    ProjectManager().save(project_path, composition)
    restored_project, _metadata = ProjectManager().load(project_path)
    assert restored_project.perceptual_context == composition.perceptual_context

    scene = PerformanceScene(
        scene_id="perception-scene",
        label="Perception scene",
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
    set_path = tmp_path / "perceptual-context.eliset"
    PerformanceSetStore.save(set_path, set_payload)
    restored_set = PerformanceSetStore.load(set_path)
    set_composition = Composition.from_dict(restored_set["composition"])
    assert set_composition.perceptual_context == composition.perceptual_context

    embedded = PerformanceScene(**restored_set["scenes"][0])
    embedded_composition = Composition.from_dict(embedded.snapshot["composition"])
    assert embedded_composition.perceptual_context == composition.perceptual_context

def test_automation_layout_director_holds_when_proposal_breaks_authored_safe_region() -> None:
    class FixedRandom:
        def random(self) -> float:
            return 1.0

        def uniform(self, minimum: float, maximum: float) -> float:
            return float(maximum)

        def choice(self, values):
            return values[0]

        def choices(self, values, weights=None, *, cum_weights=None, k=1):
            return [values[0] for _ in range(k)]

        def gauss(self, mean: float, sigma: float) -> float:
            return float(mean)

    layer = _layer(
        "safe-anchor",
        position=(0.5, 0.5),
        scale=(0.05, 0.05),
        role="foreground_anchor",
    )
    visual_object = VisualObject.from_layer(layer)
    visual_object.role = "foreground_anchor"
    automation = AutomationDirector(seed=7)
    automation.rng = FixedRandom()
    automation._layers = [layer]
    context = PerceptualContext(
        safe_region=(0.45, 0.45, 0.10, 0.10),
        minimum_safe_region_clearance=1.0,
        require_safe_region_clearance=True,
    )
    automation.set_perceptual_inputs(
        context,
        visual_objects={visual_object.object_id: visual_object},
        width=1920,
        height=1080,
    )

    changed = automation._randomize_layout([layer.id], now=10.0)

    assert changed == 0
    assert layer.position == (0.5, 0.5)
    assert layer.scale == (0.05, 0.05)
    assert automation._layout_morphs == {}
    assert automation._last_perceptual_decision["action"] == "hold"
    assert automation._last_perceptual_decision["accepted"] is True

def test_visual_object_role_is_explicitly_authorable_and_changes_estimated_hierarchy() -> None:
    composition = Composition()
    layer = _layer("role-target", scale=(0.4, 0.4))
    composition.add_layer(layer)
    visual_object = composition.visual_object_for_layer(layer.id)
    before_revision = visual_object.revision
    before_layer = layer.to_dict()

    updated = composition.set_visual_object_role(
        visual_object.object_id,
        "foreground_anchor",
    )
    estimate = VisualPerceptionEngine().analyze(composition)

    assert updated.role == "foreground_anchor"
    assert updated.revision == before_revision + 1
    assert composition.get_layer(layer.id).to_dict() == before_layer
    assert estimate.role_distribution["foreground"] == 1
    assert estimate.foreground_figure_count == 1

    restored = Composition.from_dict(composition.to_dict())
    restored_object = restored.get_visual_object(updated.object_id)
    assert restored_object.role == "foreground_anchor"
    assert restored_object.revision == updated.revision

    with pytest.raises(ValueError, match="Unsupported visual object role"):
        composition.set_visual_object_role(visual_object.object_id, "automatic_guess")

    composition.get_layer(layer.id).locked = True
    before = composition.get_visual_object(visual_object.object_id).to_dict()
    with pytest.raises(PermissionError, match="locked"):
        composition.set_visual_object_role(visual_object.object_id, "background_memory")
    assert composition.get_visual_object(visual_object.object_id).to_dict() == before


def test_perceptual_layout_gate_preserves_locked_and_manual_override_precedence() -> None:
    class FixedRandom:
        def random(self) -> float:
            return 1.0

        def uniform(self, minimum: float, maximum: float) -> float:
            return float(maximum)

        def choice(self, values):
            return values[0]

        def choices(self, values, weights=None, *, cum_weights=None, k=1):
            return [values[0] for _ in range(k)]

        def gauss(self, mean: float, sigma: float) -> float:
            return float(mean)

    for mode in ("locked", "manual"):
        layer = _layer(
            f"protected-{mode}",
            position=(0.5, 0.5),
            scale=(0.2, 0.2),
            role="foreground_anchor",
        )
        visual_object = VisualObject.from_layer(layer)
        visual_object.role = "foreground_anchor"
        automation = AutomationDirector(seed=12)
        automation.rng = FixedRandom()
        automation._layers = [layer]
        automation.set_perceptual_inputs(
            PerceptualContext(attention_mode="focused"),
            visual_objects={visual_object.object_id: visual_object},
        )
        if mode == "locked":
            layer.locked = True
        else:
            automation._manual_layer_until[layer.id] = 100.0

        original = layer.to_dict()
        changed = automation._randomize_layout([layer.id], now=10.0)

        assert changed == 0
        assert layer.to_dict() == original
