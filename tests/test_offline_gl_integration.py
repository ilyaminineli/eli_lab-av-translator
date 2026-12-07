from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("ELI_LAB_RUN_OFFSCREEN_GL_TESTS") != "1",
    reason="Set ELI_LAB_RUN_OFFSCREEN_GL_TESTS=1 on a Windows OpenGL 3.3 test host.",
)


def test_real_offscreen_composition_rerender_is_pixel_identical(tmp_path) -> None:
    from PySide6.QtGui import QGuiApplication

    from core.composition import Composition, Layer
    from core.offline_render import FrameRate, RenderResolution
    from rendering.offline_gl_renderer import (
        OffscreenSurfaceLease,
        build_offline_render_contract,
        render_composition_sequence,
    )

    application = QGuiApplication.instance() or QGuiApplication([])
    composition = Composition(width=320, height=180, fps=30)
    composition.add_layer(
        Layer(
            id="deterministic-geometry",
            name="Deterministic geometry",
            source_type="generator",
            generator_type="geometry",
            generator_settings={
                "pattern": "rings",
                "primary_color": "#E8E4DA",
                "secondary_color": "#8678A8",
                "density": 12,
                "line_width": 2.0,
                "animation": "rotate",
                "animation_speed": 0.18,
                "animation_amount": 12.0,
            },
        )
    )
    contract = build_offline_render_contract(
        composition,
        project_revision="offscreen-gl-integration",
        frame_rate=FrameRate(30, 1),
        frame_count=3,
        resolution=RenderResolution(320, 180),
        output_profile="png-rgba8",
        seed=20261207,
    )

    surface = OffscreenSurfaceLease.create()
    try:
        first = render_composition_sequence(
            composition, contract, surface.surface, tmp_path / "first"
        )
        second = render_composition_sequence(
            composition, contract, surface.surface, tmp_path / "second"
        )

        assert first.complete
        assert second.complete
        assert first.completed_frames == second.completed_frames == 3
        for frame_index in range(contract.start_frame, contract.start_frame + 3):
            name = f"frame_{frame_index:06d}.png"
            assert (first.output_dir / name).read_bytes() == (
                second.output_dir / name
            ).read_bytes()
    finally:
        surface.close()
        # Keep the GUI application alive through surface destruction.
        assert application is not None
