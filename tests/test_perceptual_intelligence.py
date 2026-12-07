from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from core.perceptual_intelligence import (
    NormalizedRect,
    OutputProfile,
    PerceptualMetricEstimate,
    PerceptualMetricTarget,
    PerceptualObjectSample,
    PerceptualRasterEvidence,
    PerceptualSceneSnapshot,
    PerceptualTargetProfile,
    SafeRegion,
    assess_perceptual_targets,
    estimate_perceptual_context,
    transformed_layer_bounds,
)


def _profile(
    *,
    safe_regions=(),
    minimum_text_height_pixels=None,
    minimum_text_contrast_ratio=None,
):
    return OutputProfile(
        output_profile_id="projector-1920x1080",
        width=1920,
        height=1080,
        refresh_hz=60.0,
        safe_regions=tuple(safe_regions),
        minimum_text_height_pixels=minimum_text_height_pixels,
        minimum_text_contrast_ratio=minimum_text_contrast_ratio,
    )


def _snapshot(objects, *, raster=None, profile=None, revision=4, scene_id="scene-01"):
    return PerceptualSceneSnapshot(
        scene_id=scene_id,
        composition_revision=revision,
        canvas_width=1920,
        canvas_height=1080,
        output_profile=profile or _profile(),
        objects=tuple(objects),
        captured_at_monotonic_seconds=100.0,
        raster_evidence=raster,
    )


def _object(
    object_id,
    *,
    layer_id=None,
    role="support",
    bounds=None,
    visible=True,
    opacity=1.0,
    luminance=None,
    edge=None,
    texture=None,
    motion=None,
    is_text=False,
    text_height=None,
    text_contrast=None,
):
    return PerceptualObjectSample(
        object_id=object_id,
        layer_id=layer_id or f"layer-{object_id}",
        role=role,
        material="procedural",
        bounds=bounds or NormalizedRect(0.25, 0.25, 0.5, 0.5),
        visible=visible,
        opacity=opacity,
        luminance=luminance,
        edge_activity=edge,
        texture_activity=texture,
        motion_activity=motion,
        is_text=is_text,
        text_height_pixels=text_height,
        text_contrast_ratio=text_contrast,
    )


def test_rotated_layer_bounds_are_a_conservative_axis_aligned_box():
    bounds = transformed_layer_bounds((0.5, 0.5), (0.4, 0.2), 90.0)
    assert bounds.x == pytest.approx(0.4)
    assert bounds.y == pytest.approx(0.3)
    assert bounds.width == pytest.approx(0.2)
    assert bounds.height == pytest.approx(0.4)


def test_baseline_metrics_separate_coverage_overlap_and_negative_space():
    snapshot = _snapshot(
        [
            _object("a", bounds=NormalizedRect(0.0, 0.0, 0.5, 0.5)),
            _object("b", bounds=NormalizedRect(0.25, 0.0, 0.5, 0.5)),
        ]
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)

    coverage = context.get("screen_coverage")
    overlap = context.get("approximate_overlap")
    negative = context.get("negative_space_estimate")

    assert coverage.value == pytest.approx(0.375)
    assert overlap.value == pytest.approx(0.125)
    assert negative.value == pytest.approx(0.625)
    assert coverage.method == "rotated_layer_aabb_union_v1"
    assert coverage.source == "composition_geometry_proxy"
    assert 0.0 < coverage.confidence < 1.0


def test_role_distribution_is_authored_metadata_not_inferred_from_luminance():
    snapshot = _snapshot(
        [
            _object("anchor", role="foreground"),
            _object("field", role="background", luminance=0.95),
            _object("accent", role="accent", luminance=0.02),
        ]
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)

    assert context.get("foreground_role_fraction").value == pytest.approx(1 / 3)
    assert context.get("background_role_fraction").value == pytest.approx(1 / 3)
    assert context.get("accent_role_fraction").value == pytest.approx(1 / 3)
    assert context.get("foreground_role_fraction").source == "visual_object_role_metadata"


def test_completely_offscreen_and_invisible_objects_do_not_contribute():
    snapshot = _snapshot(
        [
            _object("outside", bounds=NormalizedRect(2.0, 2.0, 0.2, 0.2)),
            _object("hidden", visible=False),
            _object("visible", bounds=NormalizedRect(0.0, 0.0, 0.25, 0.25)),
        ]
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)
    assert context.get("visible_object_count").value == 1.0
    assert context.get("screen_coverage").value == pytest.approx(0.0625)


def test_object_salience_proxy_keeps_correct_object_identity_after_clipping():
    snapshot = _snapshot(
        [
            _object("outside", role="foreground", bounds=NormalizedRect(3, 3, 0.2, 0.2)),
            _object("small-background", role="background", bounds=NormalizedRect(0.1, 0.1, 0.1, 0.1)),
            _object("large-anchor", role="foreground", bounds=NormalizedRect(0.2, 0.2, 0.6, 0.6)),
        ]
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)
    salience = context.get("dominant_object_salience")
    assert salience.evidence["dominant_object_id"] == "large-anchor"


def test_metadata_and_raster_metrics_remain_distinguishable():
    raster = PerceptualRasterEvidence(
        source_id="preview-raster",
        width=2,
        height=2,
        resolution=(1920, 1080),
        luminance_samples=(0.0, 0.0, 1.0, 1.0),
        motion_samples=(0.0, 0.2, 0.4, 0.6),
        confidence=0.93,
        captured_at_monotonic_seconds=99.9,
    )
    snapshot = _snapshot(
        [_object("textured", luminance=0.3, edge=0.1, texture=0.15, motion=0.2)],
        raster=raster,
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)

    assert context.get("mean_luminance").source == "preview-raster"
    assert context.get("mean_luminance").value == pytest.approx(0.5)
    assert context.get("luminance_contrast_range").value == pytest.approx(1.0)
    assert context.get("edge_activity").source == "preview-raster"
    assert context.get("motion_activity").value == pytest.approx(0.3)
    assert context.get("edge_activity").confidence == pytest.approx(0.93)


def test_text_safe_region_and_legibility_are_output_profile_specific():
    safe = SafeRegion("content-safe", NormalizedRect(0.1, 0.1, 0.8, 0.8))
    profile = _profile(
        safe_regions=(safe,),
        minimum_text_height_pixels=24.0,
        minimum_text_contrast_ratio=4.5,
    )
    inside = _object(
        "title",
        is_text=True,
        bounds=NormalizedRect(0.2, 0.2, 0.3, 0.1),
        text_height=36.0,
        text_contrast=7.0,
    )
    outside = _object(
        "subtitle",
        is_text=True,
        bounds=NormalizedRect(0.0, 0.0, 0.3, 0.1),
        text_height=12.0,
        text_contrast=2.0,
    )
    context = estimate_perceptual_context(
        _snapshot([inside, outside], profile=profile),
        now_monotonic_seconds=100.1,
    )

    assert context.get("text_safe_region_compliance").value == pytest.approx(0.5)
    assert context.get("text_legibility_proxy").value < 1.0
    assert "does_not_replace" not in context.get("text_legibility_proxy").evidence


def test_missing_output_safe_regions_do_not_fabricate_text_compliance():
    context = estimate_perceptual_context(
        _snapshot(
            [_object("title", is_text=True, text_height=40.0, text_contrast=6.0)]
        ),
        now_monotonic_seconds=100.1,
    )
    assert context.get("text_safe_region_compliance") is None


def test_context_round_trip_preserves_method_source_freshness_and_evidence():
    raster = PerceptualRasterEvidence(
        source_id="offline-frame-sample",
        width=2,
        height=2,
        resolution=(1280, 720),
        luminance_samples=(0.1, 0.2, 0.7, 0.8),
        confidence=0.8,
        captured_at_monotonic_seconds=99.8,
    )
    context = estimate_perceptual_context(
        _snapshot([_object("primary", role="foreground")], raster=raster),
        now_monotonic_seconds=100.0,
    )
    restored = type(context).from_dict(context.to_dict())
    assert restored.to_dict() == context.to_dict()
    assert restored.get("edge_activity").method == "downsampled_luminance_neighbor_delta_v1"
    assert restored.get("edge_activity").is_fresh(100.1)


def test_required_missing_stale_and_low_confidence_targets_fail_closed():
    context = estimate_perceptual_context(
        _snapshot([_object("primary")]),
        now_monotonic_seconds=100.0,
        freshness_seconds=0.1,
    )
    profile = PerceptualTargetProfile(
        profile_id="idm-density",
        name="IDM authored density",
        intent="Allow peaks and sparse breakdowns, do not enforce universal sparsity.",
        revision=2,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.2,
                preferred_maximum=0.7,
                minimum_confidence=0.9,
                required=True,
            ),
            PerceptualMetricTarget(
                metric_id="motion_activity",
                preferred_minimum=0.1,
                preferred_maximum=0.8,
                required=True,
            ),
        ),
    )
    assessment = assess_perceptual_targets(
        context,
        profile,
        now_monotonic_seconds=100.5,
    )

    assert set(assessment.missing_metrics) == {"screen_coverage", "motion_activity"}
    assert len(assessment.blockers) == 2
    assert not assessment.metric_fits


def test_optional_missing_metric_is_reported_without_blocking():
    context = estimate_perceptual_context(
        _snapshot([_object("primary")]),
        now_monotonic_seconds=100.0,
    )
    profile = PerceptualTargetProfile(
        profile_id="optional-motion",
        name="Optional motion",
        intent="Motion estimates may be unavailable for a static scene.",
        revision=1,
        targets=(
            PerceptualMetricTarget(
                metric_id="motion_activity",
                preferred_minimum=0.0,
                preferred_maximum=0.8,
                required=False,
            ),
        ),
    )
    assessment = assess_perceptual_targets(
        context,
        profile,
        now_monotonic_seconds=100.1,
    )
    assert assessment.missing_metrics == ("motion_activity",)
    assert assessment.blockers == ()


def test_hard_constraint_and_preferred_range_are_separate():
    estimate = PerceptualMetricEstimate(
        metric_id="screen_coverage",
        value=0.82,
        unit="normalized_screen_area",
        method="raster-v1",
        source="framebuffer",
        confidence=0.95,
        captured_at_monotonic_seconds=50.0,
        freshness_seconds=1.0,
        resolution=(1920, 1080),
    )
    from core.perceptual_intelligence import PerceptualContext

    context = PerceptualContext(
        scene_id="scene",
        composition_revision=9,
        output_profile_id="projector",
        captured_at_monotonic_seconds=50.0,
        metrics=(estimate,),
    )
    profile = PerceptualTargetProfile(
        profile_id="density-brief",
        name="Intentional dense peak",
        intent="A dense peak is permitted up to the hard limit.",
        revision=1,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.3,
                preferred_maximum=0.65,
                soft_margin=0.2,
                hard_maximum=0.9,
                required=True,
            ),
        ),
    )
    assessment = assess_perceptual_targets(context, profile, now_monotonic_seconds=50.1)
    fit = assessment.fit_for("screen_coverage")
    assert fit is not None
    assert fit.within_preferred_range is False
    assert fit.hard_constraint_violated is False
    assert fit.fit > 0.0
    assert not assessment.blockers


def test_target_profile_accepts_human_readable_name_and_intent_and_round_trips():
    profile = PerceptualTargetProfile(
        profile_id="density-profile",
        name="Dense peak / sparse breakdown",
        intent="Do not punish density when the artist authored it.",
        revision=3,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.0,
                preferred_maximum=1.0,
                required=True,
            ),
        ),
    )
    restored = PerceptualTargetProfile.from_dict(profile.to_dict())
    assert restored.to_dict() == profile.to_dict()


def test_perceptual_scene_snapshot_rejects_duplicate_layer_identity():
    with pytest.raises(ValueError, match="Layer IDs must be unique"):
        _snapshot(
            [
                _object("object-a", layer_id="same-layer"),
                _object("object-b", layer_id="same-layer"),
            ]
        )


@dataclass
class FakeComposition:
    width: int
    height: int
    layers: list[object]
    visual_objects: dict[str, object]

    def visual_object_for_layer(self, layer_id):
        return next(
            (item for item in self.visual_objects.values() if item.layer_id == layer_id),
            None,
        )


def test_from_composition_reads_stable_visual_object_identity_without_mutation():
    layer = SimpleNamespace(
        id="layer-1",
        visual_object_id="object-1",
        position=(0.5, 0.5),
        scale=(0.4, 0.2),
        rotation=0.0,
        opacity=0.8,
        visible=True,
        z_index=3,
        source_type="generator",
        generator_type="geometry",
        generator_settings={"primary_color": "#ffffff"},
    )
    visual = SimpleNamespace(
        object_id="object-1",
        layer_id="layer-1",
        role="foreground",
        material="procedural",
    )
    composition = FakeComposition(1920, 1080, [layer], {"object-1": visual})
    before = (layer.position, layer.scale, layer.rotation, layer.opacity)
    snapshot = PerceptualSceneSnapshot.from_composition(
        composition,
        scene_id="scene-adapter",
        output_profile=_profile(),
        captured_at_monotonic_seconds=10.0,
    )

    assert snapshot.objects[0].object_id == "object-1"
    assert snapshot.objects[0].layer_id == "layer-1"
    assert snapshot.objects[0].role == "foreground"
    assert snapshot.objects[0].luminance == pytest.approx(1.0)
    assert before == (layer.position, layer.scale, layer.rotation, layer.opacity)


def test_context_models_do_not_import_application_qt_renderer_or_clock_owners():
    import ast
    from pathlib import Path

    source = Path(__file__).with_name("test_perceptual_intelligence.py").with_name(
        "perceptual_intelligence.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {
        "core.application",
        "PySide6",
        "PyQt6",
        "OpenGL",
        "moderngl",
        "time",
        "threading",
        "asyncio",
    }
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
    assert not any(
        name == prefix or name.startswith(prefix + ".")
        for name in imports
        for prefix in forbidden
    )
