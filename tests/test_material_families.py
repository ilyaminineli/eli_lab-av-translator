from __future__ import annotations

import numpy as np
import pytest

from effects.layer_settings import apply_effect_chain_preset, normalize_effect_stages
from generators.catalog import normalize_settings
from generators.materials import (
    MAX_MATERIAL_STAGES,
    MaterialStage,
    TemporalMaterialHistory,
    apply_material_stages,
    build_bezier_paths,
    cubic_bezier,
    hatch_segments,
    normalize_material_stages,
    transform_stroke,
)
from generators.rasterizer import GeneratorRasterizer


def test_cubic_bezier_preserves_endpoints_and_is_bounded() -> None:
    control = ((0.1, 0.2), (0.2, 0.8), (0.8, 0.2), (0.9, 0.8))
    points = cubic_bezier(control, segments=64)

    assert points.shape == (64, 2)
    np.testing.assert_allclose(points[0], control[0], atol=1e-7)
    np.testing.assert_allclose(points[-1], control[-1], atol=1e-7)
    assert np.all((points >= 0.0) & (points <= 1.0))


def test_bezier_paths_are_reproducible_and_have_stable_ids() -> None:
    first = build_bezier_paths(731, path_count=6, segments=48)
    second = build_bezier_paths(731, path_count=6, segments=48)
    changed = build_bezier_paths(732, path_count=6, segments=48)

    assert first == second
    assert [path.path_id for path in first] == [
        f"bezier-v1:standalone:{index:02d}" for index in range(6)
    ]
    assert [path.path_id for path in first] == [path.path_id for path in changed]
    assert [path.seed for path in first] == [731] * 6
    assert first != changed



def test_vector_transform_preserves_motif_identity_and_is_repeatable() -> None:
    stroke = build_bezier_paths(731, path_count=1, motif_id="contour-memory")[0]
    first = transform_stroke(
        stroke, scale_x=1.3, scale_y=0.8, rotation_degrees=42, translate_x=0.05
    )
    second = transform_stroke(
        stroke, scale_x=1.3, scale_y=0.8, rotation_degrees=42, translate_x=0.05
    )

    assert first == second
    assert first.path_id == stroke.path_id
    assert first.motif_id == stroke.motif_id == "contour-memory"
    assert first.seed == stroke.seed
    assert first.points != stroke.points
    assert all(0.0 <= value <= 1.0 for point in first.points for value in point)

def test_vector_generation_rejects_unbounded_requests() -> None:
    with pytest.raises(ValueError):
        cubic_bezier(((0.0, 0.0),) * 4, segments=257)
    with pytest.raises(ValueError):
        build_bezier_paths(1, path_count=13)


def test_hatching_is_clipped_and_bounded() -> None:
    segments = hatch_segments(1920, 1080, spacing=18, angle_degrees=37)
    assert 0 < len(segments) <= 2048
    for start, end in segments:
        for point in (start, end):
            assert 0.0 <= point[0] <= 1.0
            assert 0.0 <= point[1] <= 1.0


def test_material_stage_order_identity_and_seed_are_preserved() -> None:
    stages = normalize_material_stages(
        [
            {"stage_id": "first", "kind": "halftone", "amount": 0.7, "seed": 31},
            {"stage_id": "second", "kind": "grain", "amount": 0.2, "seed": 47},
        ]
    )
    assert [stage.stage_id for stage in stages] == ["first", "second"]
    assert [stage.seed for stage in stages] == [31, 47]
    assert len(normalize_material_stages(stages)) == 2
    assert MAX_MATERIAL_STAGES == 8


def test_material_stages_reject_duplicate_ids_and_unknown_types() -> None:
    with pytest.raises(ValueError, match="Duplicate material stage ID"):
        normalize_material_stages(
            [
                {"stage_id": "same", "kind": "grain"},
                {"stage_id": "same", "kind": "threshold"},
            ]
        )
    with pytest.raises(ValueError, match="Unsupported material stage"):
        MaterialStage(stage_id="bad", kind="unbounded-effect").normalize()


def test_seeded_printmaking_is_repeatable_and_preserves_alpha() -> None:
    yy, xx = np.indices((48, 64))
    rgb = np.stack(
        (
            (xx * 4).astype(np.uint8),
            (yy * 5).astype(np.uint8),
            ((xx + yy) * 2).astype(np.uint8),
            np.full((48, 64), 173, dtype=np.uint8),
        ),
        axis=2,
    )
    stages = [
        {"stage_id": "plate-screen", "kind": "halftone", "amount": 0.65, "seed": 11},
        {"stage_id": "paper-grain", "kind": "grain", "amount": 0.35, "seed": 29},
        {"stage_id": "edge-wear", "kind": "erosion", "amount": 0.2, "seed": 5},
    ]

    first = apply_material_stages(rgb, stages, seed=101)
    second = apply_material_stages(rgb, stages, seed=101)
    other = apply_material_stages(rgb, stages, seed=102)

    np.testing.assert_array_equal(first, second)
    np.testing.assert_array_equal(first[:, :, 3], rgb[:, :, 3])
    assert not np.array_equal(first[:, :, :3], rgb[:, :, :3])
    assert not np.array_equal(first, other)


def test_material_stack_rejects_over_budget_frames() -> None:
    pixels = np.zeros((1441, 1440, 3), dtype=np.uint8)
    with pytest.raises(ValueError, match="pixels"):
        apply_material_stages(pixels, [])


def test_material_stage_count_is_bounded_to_eight() -> None:
    stages = [
        {"stage_id": f"grain-{index}", "kind": "grain", "amount": 0.1, "seed": index}
        for index in range(12)
    ]
    assert len(normalize_material_stages(stages)) == MAX_MATERIAL_STAGES


def test_temporal_history_enforces_frame_byte_and_pause_limits() -> None:
    history = TemporalMaterialHistory(max_frames=2, max_bytes=128)
    frame = np.zeros((4, 4, 4), dtype=np.uint8)
    frame[:, :, 3] = 255

    assert history.push(frame)
    assert not history.push(frame, paused=True)
    assert history.push(frame)
    assert history.frame_count == 2
    assert history.byte_count == 128
    assert history.push(frame)
    assert history.frame_count == 2
    assert history.byte_count == 128

    history.freeze()
    assert not history.push(frame)
    history.freeze(False)
    sampled = history.sample()
    assert sampled is not None
    sampled[0, 0, 0] = 255
    assert history.sample()[0, 0, 0] == 0
    history.reset()
    assert history.frame_count == 0
    assert history.byte_count == 0
    assert not history.frozen


def test_spatial_mesh_generator_settings_are_clamped_and_persistable() -> None:
    settings = normalize_settings(
        "spatial_mesh",
        {
            "resolution": 1024,
            "displacement": 20.0,
            "frequency": -4.0,
            "camera_distance": 90.0,
            "instance_count": 100,
            "seed": 12,
        },
    )
    assert settings["resolution"] == 64
    assert settings["displacement"] == 0.6
    assert settings["frequency"] == 0.1
    assert settings["camera_distance"] == 8.0
    assert settings["instance_count"] == 16
    assert settings["seed"] == 12


def test_geometry_patterns_include_seeded_vector_materials() -> None:
    for pattern in ("bezier", "contours", "recursive", "hatching"):
        settings = normalize_settings("geometry", {"pattern": pattern, "seed": 731})
        assert settings["pattern"] == pattern
        assert settings["seed"] == 731


def test_legacy_effect_stages_migrate_with_stable_ordered_defaults() -> None:
    normalized = normalize_effect_stages(
        [
            {"type": "monochrome", "amount": 1.0},
            {"type": "grain", "amount": 0.25, "seed": 17},
        ]
    )
    assert [stage["type"] for stage in normalized] == ["monochrome", "grain"]
    assert normalized[0]["stage_id"] == "monochrome-1"
    assert normalized[1]["stage_id"] == "grain-2"
    assert normalized[1]["seed"] == 17


def test_printmaking_presets_preserve_stage_identity_and_seed() -> None:
    riso = apply_effect_chain_preset("Riso Plate")["stages"]
    worn = apply_effect_chain_preset("Worn Master")["stages"]

    assert [stage["type"] for stage in riso] == ["monochrome", "halftone", "grain"]
    assert [stage["stage_id"] for stage in riso] == [
        "plate-mono", "plate-screen", "paper-grain"
    ]
    assert riso[-1]["seed"] == 71
    assert [stage["type"] for stage in worn] == ["erosion", "threshold", "grain"]
    assert worn[-1]["seed"] == 113


@pytest.mark.parametrize("pattern", ["bezier", "contours", "recursive", "hatching"])
def test_geometry_material_patterns_render_deterministic_plates(pattern: str) -> None:
    settings = normalize_settings(
        "geometry", {"pattern": pattern, "density": 10, "seed": 731}
    )
    first_fingerprint, first_pixels = GeneratorRasterizer(
        width=320, height=180
    ).render_settings(
        "material-fixture", "geometry", settings, width=320, height=180
    )
    second_fingerprint, second_pixels = GeneratorRasterizer(
        width=320, height=180
    ).render_settings(
        "material-fixture", "geometry", settings, width=320, height=180
    )

    assert first_fingerprint == second_fingerprint
    assert first_pixels.shape == (180, 320, 4)
    assert np.count_nonzero(first_pixels[:, :, 3]) > 0
    np.testing.assert_array_equal(first_pixels, second_pixels)


def test_layer_history_bank_is_output_local_and_bounded() -> None:
    from rendering.layer_history import LayerHistoryBank

    preview = LayerHistoryBank(max_frames=3, max_total_bytes=4096)
    projector = LayerHistoryBank(max_frames=3, max_total_bytes=4096)
    first = np.full((8, 8, 4), 11, dtype=np.uint8)
    second = np.full((8, 8, 4), 22, dtype=np.uint8)

    assert preview.append("layer-a", first, 1.0)
    assert preview.append("layer-a", second, 2.0)
    assert preview.frame("layer-a", 1) is not None
    assert preview.frame("layer-a", 1)[0, 0, 0] == 22
    assert preview.frame("layer-a", 2)[0, 0, 0] == 11
    assert projector.frame("layer-a", 1) is None
    assert preview.total_bytes == first.nbytes + second.nbytes

    preview.freeze("layer-a")
    assert not preview.append("layer-a", first, 3.0)
    preview.freeze("layer-a", False)
    preview.reset("layer-a")
    assert preview.frame("layer-a", 1) is None
    assert preview.total_bytes == 0


def test_layer_history_bank_prunes_and_releases_removed_layers() -> None:
    from rendering.layer_history import LayerHistoryBank

    bank = LayerHistoryBank(max_frames=2, max_total_bytes=2048)
    frame = np.zeros((8, 8, 4), dtype=np.uint8)
    bank.append("keep", frame, 1.0)
    bank.append("remove", frame, 2.0)
    bank.prune({"keep"})

    assert bank.layer_count == 1
    assert bank.frame("remove", 1) is None
    assert bank.total_bytes == frame.nbytes
    bank.release()
    assert bank.layer_count == 0
    assert bank.total_bytes == 0


def test_layer_history_bank_enforces_layer_and_frame_caps() -> None:
    from rendering.layer_history import LayerHistoryBank

    bank = LayerHistoryBank(max_layers=1, max_frames=2, max_total_bytes=2048)
    frame = np.zeros((8, 8, 4), dtype=np.uint8)
    bank.append("first", frame, 1.0)
    bank.append("first", frame, 2.0)
    bank.append("first", frame, 3.0)
    assert bank.frame("first", 2) is not None
    assert bank.frame("first", 3) is None
    with pytest.raises(RuntimeError, match="Layer limit"):
        bank.append("second", frame, 4.0)
    with pytest.raises(ValueError, match="byte limit"):
        tiny = LayerHistoryBank(max_frame_bytes=64, max_total_bytes=64)
        tiny.append("too-large", frame, 1.0)


def test_layer_history_bank_enforces_global_byte_limit_and_timestamp_dedupe() -> None:
    from rendering.layer_history import LayerHistoryBank

    bank = LayerHistoryBank(
        max_layers=2,
        max_frames=3,
        max_frame_bytes=64,
        max_total_bytes=128,
    )
    first = np.full((4, 4, 4), 1, dtype=np.uint8)
    second = np.full((4, 4, 4), 2, dtype=np.uint8)
    third = np.full((4, 4, 4), 3, dtype=np.uint8)

    assert bank.append("a", first, 1.0)
    assert not bank.append("a", second, 1.0)
    assert bank.append("b", second, 2.0)
    assert bank.total_bytes == 128
    assert bank.append("a", third, 3.0)
    assert bank.total_bytes == 128

    assert bank.frame("a", 1) is not None
    assert int(bank.frame("a", 1)[0, 0, 0]) == 3
    assert bank.frame("a", 2) is None
    assert int(bank.frame("b", 1)[0, 0, 0]) == 2


def test_layer_history_bank_detaches_input_and_output_buffers() -> None:
    from rendering.layer_history import LayerHistoryBank

    bank = LayerHistoryBank()
    source = np.full((8, 8, 4), 41, dtype=np.uint8)
    bank.append("layer", source, 1.0)
    source.fill(99)

    delayed = bank.frame("layer", 1)
    assert delayed is not None
    assert int(delayed[0, 0, 0]) == 41
    delayed.fill(7)

    second_read = bank.frame("layer", 1)
    assert second_read is not None
    assert int(second_read[0, 0, 0]) == 41
    assert second_read.flags.writeable


def test_layer_temporal_stages_normalize_delay_decay_and_freeze() -> None:
    from effects.layer_settings import normalize_layer_effects

    values = normalize_layer_effects(
        {
            "history_reset_generation": 9,
            "enabled": True,
            "stages": [
                {
                    "type": "echo",
                    "amount": 0.7,
                    "delay_frames": 99,
                    "decay": 2.0,
                    "freeze": True,
                },
                {"type": "stutter", "amount": 1.0, "delay_frames": 2},
            ],
        }
    )
    assert values["history_reset_generation"] == 9
    assert len(values["stages"]) == 1
    stage = values["stages"][0]
    assert stage["type"] == "echo"
    assert stage["delay_frames"] == 5
    assert stage["decay"] == 1.0
    assert stage["freeze"] is True


def test_layer_history_reset_generation_is_safe_for_project_data() -> None:
    from effects.layer_settings import normalize_layer_effects

    assert normalize_layer_effects({"history_reset_generation": -1})[
        "history_reset_generation"
    ] == 0
    assert normalize_layer_effects({"history_reset_generation": "bad"})[
        "history_reset_generation"
    ] == 0
