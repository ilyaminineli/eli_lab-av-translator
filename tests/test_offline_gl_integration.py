from __future__ import annotations

import os

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("ELI_LAB_RUN_OFFSCREEN_GL_TESTS") != "1",
    reason="Set ELI_LAB_RUN_OFFSCREEN_GL_TESTS=1 on a Windows OpenGL 3.3 test host.",
)


def test_real_offscreen_compositor_rerender_is_pixel_identical() -> None:
    from PySide6.QtGui import QGuiApplication

    from core.composition import Composition, Layer
    from core.offline_render import FrameRate, RenderResolution
    from rendering.offline_gl_renderer import (
        OfflineOpenGLFrameRenderer,
        OffscreenSurfaceLease,
        build_offline_render_contract,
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
        first_frames = []
        with OfflineOpenGLFrameRenderer(composition, contract, surface.surface) as renderer:
            for evaluation in contract.iter_frames():
                first_frames.append(renderer.render_frame(evaluation))

        second_frames = []
        with OfflineOpenGLFrameRenderer(composition, contract, surface.surface) as renderer:
            for evaluation in contract.iter_frames():
                second_frames.append(renderer.render_frame(evaluation))

        assert len(first_frames) == len(second_frames) == contract.frame_count
        assert all(
            first.dtype == second.dtype == np.uint8
            and first.shape == second.shape == (180, 320, 4)
            and np.array_equal(first, second)
            for first, second in zip(first_frames, second_frames, strict=True)
        )
    finally:
        surface.close()
        # Keep the application alive through surface/context destruction.
        assert application is not None
