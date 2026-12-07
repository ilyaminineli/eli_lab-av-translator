import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from core.perceptual_intelligence import (
    NormalizedRect,
    OutputProfile,
    PerceptualContext,
    PerceptualMetricEstimate,
    PerceptualMetricTarget,
    PerceptualObjectSample,
    PerceptualRasterEvidence,
    PerceptualSceneSnapshot,
    PerceptualTargetProfile,
    SafeRegion,
    assess_perceptual_targets,
    compare_perceptual_candidate,
    estimate_perceptual_context,
    sample_rgba_frame,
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
    role="background_environment",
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
            _object("anchor", role="foreground_anchor"),
            _object("field", role="background_environment", luminance=0.95),
            _object("accent", role="foreground_accent", luminance=0.02),
        ]
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)

    assert context.get("foreground_role_fraction").value == pytest.approx(1 / 3)
    assert context.get("background_role_fraction").value == pytest.approx(1 / 3)
    assert context.get("accent_role_fraction").value == pytest.approx(1 / 3)
    assert context.get("foreground_role_fraction").source == "visual_object_role_metadata"


def test_all_twelve_c1_visual_roles_map_to_disjoint_perceptual_groups():
    roles = [
        "foreground_anchor",
        "foreground_accent",
        "foreground_motif",
        "midground_motion",
        "midground_structure",
        "background_environment",
        "background_memory",
        "transition_material",
        "spatial_boundary",
        "latent_object",
        "negative_space",
        "unassigned",
    ]
    context = estimate_perceptual_context(
        _snapshot(
            [
                _object(f"role-{index}", role=role)
                for index, role in enumerate(roles)
            ]
        ),
        now_monotonic_seconds=100.1,
    )

    expected = {
        "foreground_role_fraction": 2 / 12,
        "midground_role_fraction": 2 / 12,
        "background_role_fraction": 2 / 12,
        "accent_role_fraction": 2 / 12,
        "latent_role_fraction": 1 / 12,
        "spatial_boundary_role_fraction": 1 / 12,
        "negative_space_role_fraction": 1 / 12,
        "unassigned_role_fraction": 1 / 12,
    }
    for metric_id, value in expected.items():
        assert context.get(metric_id).value == pytest.approx(value)
    assert sum(
        context.get(metric_id).value
        for metric_id in expected
    ) == pytest.approx(1.0)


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
            _object("outside", role="foreground_anchor", bounds=NormalizedRect(3, 3, 0.2, 0.2)),
            _object(
                "small-background",
                role="background_environment",
                bounds=NormalizedRect(0.1, 0.1, 0.1, 0.1),
            ),
            _object(
                "large-anchor",
                role="foreground_anchor",
                bounds=NormalizedRect(0.2, 0.2, 0.6, 0.6),
            ),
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
        _snapshot([_object("primary", role="foreground_anchor")], raster=raster),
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
        role="foreground_anchor",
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
    assert snapshot.objects[0].role == "foreground_anchor"
    assert snapshot.objects[0].luminance == pytest.approx(1.0)
    assert before == (layer.position, layer.scale, layer.rotation, layer.opacity)


def test_context_models_do_not_import_application_qt_renderer_or_clock_owners():
    import ast
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1]
        / "core"
        / "perceptual_intelligence.py"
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


def _manual_context(*, revision, coverage, contrast):
    metrics = (
        PerceptualMetricEstimate(
            metric_id="screen_coverage",
            value=coverage,
            unit="normalized_screen_area",
            method="fixture-raster-v1",
            source="fixture-frame",
            confidence=0.95,
            captured_at_monotonic_seconds=20.0,
            freshness_seconds=2.0,
            resolution=(1920, 1080),
        ),
        PerceptualMetricEstimate(
            metric_id="luminance_contrast_range",
            value=contrast,
            unit="normalized_luminance_range",
            method="fixture-raster-v1",
            source="fixture-frame",
            confidence=0.9,
            captured_at_monotonic_seconds=20.0,
            freshness_seconds=2.0,
            resolution=(1920, 1080),
        ),
    )
    return PerceptualContext(
        scene_id="candidate-scene",
        composition_revision=revision,
        output_profile_id="projector-1920x1080",
        captured_at_monotonic_seconds=20.0,
        metrics=metrics,
    )


def test_candidate_comparison_reports_improved_and_degraded_dimensions_separately():
    before = _manual_context(revision=11, coverage=0.86, contrast=0.22)
    after = _manual_context(revision=12, coverage=0.58, contrast=0.82)
    profile = PerceptualTargetProfile(
        profile_id="artist-authored-balance",
        name="Dense passages with controlled contrast",
        intent="Allow high coverage while keeping contrast within a deliberate range.",
        revision=3,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.25,
                preferred_maximum=0.7,
                soft_margin=0.3,
            ),
            PerceptualMetricTarget(
                metric_id="luminance_contrast_range",
                preferred_minimum=0.1,
                preferred_maximum=0.4,
                soft_margin=0.2,
            ),
        ),
    )

    comparison = compare_perceptual_candidate(
        "candidate-subtract-secondary",
        before,
        after,
        profile,
        now_monotonic_seconds=20.1,
    )

    assert comparison.improved_metrics == ("screen_coverage",)
    assert comparison.degraded_metrics == ("luminance_contrast_range",)
    assert comparison.no_new_hard_blockers is True
    assert comparison.before_revision == 11
    assert comparison.after_revision == 12
    assert not hasattr(comparison, "total_score")


def test_hold_candidate_has_zero_perceptual_delta_and_is_not_penalized_for_stillness():
    context = _manual_context(revision=6, coverage=0.92, contrast=0.25)
    profile = PerceptualTargetProfile(
        profile_id="controlled-overload",
        name="Intentional dense scene",
        intent="The artist authored this dense state; do not apply a universal sparsity rule.",
        revision=1,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.0,
                preferred_maximum=1.0,
            ),
            PerceptualMetricTarget(
                metric_id="luminance_contrast_range",
                preferred_minimum=0.0,
                preferred_maximum=1.0,
            ),
        ),
    )

    comparison = compare_perceptual_candidate(
        "hold-current-scene",
        context,
        context,
        profile,
        now_monotonic_seconds=20.1,
    )

    assert comparison.improved_metrics == ()
    assert comparison.degraded_metrics == ()
    assert all(item.fit_delta == pytest.approx(0.0) for item in comparison.metric_deltas)
    assert comparison.no_new_hard_blockers is True


def test_candidate_comparison_exposes_hard_constraint_introduction():
    before = _manual_context(revision=1, coverage=0.5, contrast=0.3)
    after = _manual_context(revision=2, coverage=0.97, contrast=0.3)
    profile = PerceptualTargetProfile(
        profile_id="safe-coverage",
        name="Maximum allowed coverage",
        intent="Protect a clear region for the installation.",
        revision=1,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.2,
                preferred_maximum=0.7,
                hard_maximum=0.9,
            ),
        ),
    )

    comparison = compare_perceptual_candidate(
        "candidate-full-screen",
        before,
        after,
        profile,
        now_monotonic_seconds=20.1,
    )
    assert comparison.no_new_hard_blockers is False
    assert comparison.new_hard_blockers
    fit = comparison.metric_deltas[0]
    assert fit.hard_constraint_introduced is True


def test_candidate_comparison_does_not_treat_missing_after_metric_as_improvement():
    before = _manual_context(revision=4, coverage=0.5, contrast=0.3)
    after = PerceptualContext(
        scene_id="candidate-scene",
        composition_revision=5,
        output_profile_id="projector-1920x1080",
        captured_at_monotonic_seconds=20.0,
        metrics=(
            PerceptualMetricEstimate(
                metric_id="screen_coverage",
                value=0.5,
                unit="normalized_screen_area",
                method="fixture",
                source="fixture",
                confidence=0.95,
                captured_at_monotonic_seconds=20.0,
                freshness_seconds=2.0,
                resolution=(1920, 1080),
            ),
        ),
    )
    profile = PerceptualTargetProfile(
        profile_id="coverage-and-contrast",
        name="Coverage and contrast",
        intent="Both dimensions are required for this target profile.",
        revision=1,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.0,
                preferred_maximum=1.0,
            ),
            PerceptualMetricTarget(
                metric_id="luminance_contrast_range",
                preferred_minimum=0.1,
                preferred_maximum=0.7,
                required=True,
            ),
        ),
    )

    comparison = compare_perceptual_candidate(
        "candidate-missing-contrast",
        before,
        after,
        profile,
        now_monotonic_seconds=20.1,
    )
    assert comparison.missing_after == ("luminance_contrast_range",)
    assert comparison.new_hard_blockers
    assert comparison.improved_metrics == ()


def test_optional_missing_after_metric_does_not_create_hard_blocker():
    before = _manual_context(revision=1, coverage=0.5, contrast=0.3)
    after = PerceptualContext(
        scene_id="candidate-scene",
        composition_revision=2,
        output_profile_id="projector-1920x1080",
        captured_at_monotonic_seconds=20.0,
        metrics=(
            PerceptualMetricEstimate(
                metric_id="screen_coverage",
                value=0.5,
                unit="normalized_screen_area",
                method="fixture",
                source="fixture",
                confidence=0.95,
                captured_at_monotonic_seconds=20.0,
                freshness_seconds=2.0,
                resolution=(1920, 1080),
            ),
        ),
    )
    profile = PerceptualTargetProfile(
        profile_id="coverage-optional-contrast",
        name="Optional contrast",
        intent="Contrast may be unavailable for metadata-only previews.",
        revision=1,
        targets=(
            PerceptualMetricTarget(
                metric_id="screen_coverage",
                preferred_minimum=0.0,
                preferred_maximum=1.0,
            ),
            PerceptualMetricTarget(
                metric_id="luminance_contrast_range",
                preferred_minimum=0.1,
                preferred_maximum=0.7,
                required=False,
            ),
        ),
    )
    comparison = compare_perceptual_candidate(
        "candidate-metadata-only",
        before,
        after,
        profile,
        now_monotonic_seconds=20.1,
    )
    assert comparison.missing_after == ("luminance_contrast_range",)
    assert comparison.new_hard_blockers == ()


def test_composition_adapter_uses_content_revision_token_when_no_counter_exists():
    def make_composition(opacity):
        layer = SimpleNamespace(
            id="layer-a",
            visual_object_id="object-a",
            position=(0.5, 0.5),
            scale=(0.4, 0.3),
            rotation=0.0,
            opacity=opacity,
            visible=True,
            z_index=0,
            source_type="generator",
            generator_type="geometry",
            generator_settings={},
        )
        visual = SimpleNamespace(
            object_id="object-a",
            layer_id="layer-a",
            role="foreground_anchor",
            material="procedural",
        )
        return FakeComposition(1920, 1080, [layer], {"object-a": visual})

    first = PerceptualSceneSnapshot.from_composition(
        make_composition(1.0),
        scene_id="scene",
        output_profile=_profile(),
        captured_at_monotonic_seconds=1.0,
    )
    repeated = PerceptualSceneSnapshot.from_composition(
        make_composition(1.0),
        scene_id="scene",
        output_profile=_profile(),
        captured_at_monotonic_seconds=2.0,
    )
    changed = PerceptualSceneSnapshot.from_composition(
        make_composition(0.5),
        scene_id="scene",
        output_profile=_profile(),
        captured_at_monotonic_seconds=3.0,
    )

    assert first.composition_revision == repeated.composition_revision
    assert first.composition_revision != changed.composition_revision


def test_example_target_profiles_load_and_preserve_authored_density_intent():
    source = (
        Path(__file__).resolve().parents[1]
        / "examples"
        / "perceptual-target-profiles.json"
    )
    payload = json.loads(source.read_text(encoding="utf-8"))
    profiles = {
        item["profile_id"]: PerceptualTargetProfile.from_dict(item)
        for item in payload["profiles"]
    }

    sparse = profiles["sparse-breakdown"]
    dense = profiles["dense-peak-controlled-overload"]
    archive = profiles["archive-reading"]
    dense_target = next(
        item for item in dense.targets if item.metric_id == "screen_coverage"
    )
    archive_text_target = next(
        item
        for item in archive.targets
        if item.metric_id == "text_safe_region_compliance"
    )

    assert len(profiles) == 3
    assert next(
        item for item in sparse.targets if item.metric_id == "screen_coverage"
    ).preferred_maximum < dense_target.preferred_minimum
    assert dense_target.preferred_minimum == pytest.approx(0.72)
    assert dense_target.preferred_maximum == pytest.approx(0.98)
    assert dense_target.hard_maximum == pytest.approx(1.0)
    assert archive_text_target.required is True
    assert archive_text_target.hard_minimum == pytest.approx(1.0)


@pytest.mark.parametrize(
    "width,height",
    [(1440, 1080), (1920, 1080), (2560, 1080)],
)
def test_geometry_estimates_use_normalized_canvas_but_report_output_resolution(
    width, height
):
    profile = OutputProfile(
        output_profile_id=f"profile-{width}x{height}",
        width=width,
        height=height,
    )
    snapshot = _snapshot(
        [
            _object("left", bounds=NormalizedRect(0.0, 0.0, 0.35, 0.6)),
            _object("right", bounds=NormalizedRect(0.5, 0.2, 0.3, 0.6)),
        ],
        profile=profile,
    )
    context = estimate_perceptual_context(snapshot, now_monotonic_seconds=100.1)

    assert context.get("screen_coverage").value == pytest.approx(0.39)
    assert context.get("screen_coverage").resolution == (width, height)


def test_rgba_sampler_builds_bounded_linear_luminance_and_motion_evidence():
    black = bytes((0, 0, 0, 255))
    white = bytes((255, 255, 255, 255))
    current = black + white + white + black
    previous = black * 4

    evidence = sample_rgba_frame(
        source_id="copied-preview-frame",
        rgba_bytes=current,
        previous_rgba_bytes=previous,
        source_width=2,
        source_height=2,
        captured_at_monotonic_seconds=12.5,
        confidence=0.92,
        grid_width=2,
        grid_height=2,
    )

    assert evidence.resolution == (2, 2)
    assert evidence.width == 2 and evidence.height == 2
    assert evidence.luminance_samples == pytest.approx((0.0, 1.0, 1.0, 0.0))
    assert evidence.motion_samples == pytest.approx((0.0, 1.0, 1.0, 0.0))
    assert evidence.confidence == pytest.approx(0.92)


def test_rgba_sampler_rejects_mismatched_or_unbounded_input():
    with pytest.raises(ValueError, match="byte count"):
        sample_rgba_frame(
            source_id="bad-frame",
            rgba_bytes=b"short",
            source_width=2,
            source_height=2,
            captured_at_monotonic_seconds=1.0,
            confidence=0.8,
        )
    with pytest.raises(ValueError, match="sample budget"):
        sample_rgba_frame(
            source_id="oversized-grid",
            rgba_bytes=bytes(4 * 4 * 4),
            source_width=4,
            source_height=4,
            captured_at_monotonic_seconds=1.0,
            confidence=0.8,
            grid_width=64,
            grid_height=64,
        )
