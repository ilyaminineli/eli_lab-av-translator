from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from rendering.compositor import Compositor
from rendering.feedback import FeedbackEngine
from rendering.spatial import (
    MAX_SPATIAL_INSTANCES,
    MAX_SPATIAL_RESOLUTION,
    SpatialCapabilities,
    SpatialRendererRegistry,
    detect_spatial_capabilities,
    grid_vertices,
)


def test_spatial_capability_detection_preserves_opengl_33_baseline() -> None:
    supported = detect_spatial_capabilities(
        SimpleNamespace(version_code=330, info={})
    )
    unsupported = detect_spatial_capabilities(
        SimpleNamespace(version_code=320, info={})
    )

    assert supported == SpatialCapabilities(330, True, True, True)
    assert unsupported == SpatialCapabilities(320, False, False, False)


def test_spatial_capability_detection_uses_context_info_fallback() -> None:
    supported = detect_spatial_capabilities(
        SimpleNamespace(info={"GL_VER_CODE": 450})
    )
    assert supported.supports_gl33
    assert supported.supports_instancing


def test_procedural_mesh_vertex_count_and_bounds_are_deterministic() -> None:
    vertices = grid_vertices(16)
    repeated = grid_vertices(16)

    assert vertices.shape == (16 * 16 * 6, 2)
    np.testing.assert_array_equal(vertices, repeated)
    assert np.isfinite(vertices).all()
    assert np.max(np.abs(vertices)) <= np.float32(0.34) + np.float32(1e-7)


def test_spatial_mesh_resolution_clamp_is_bounded() -> None:
    vertices = grid_vertices(10000)
    assert vertices.shape == (MAX_SPATIAL_RESOLUTION**2 * 6, 2)
    assert MAX_SPATIAL_INSTANCES == 16


def test_spatial_rendering_and_feedback_history_have_output_local_caps() -> None:
    assert Compositor.MAX_SPATIAL_LAYERS == 4
    assert FeedbackEngine.HISTORY_LEN == 5


class _FakeSpatialRenderer:
    def __init__(self, context) -> None:
        self.context = context
        self.available = True
        self.last_error = None
        self.released = False

    def release(self) -> None:
        self.released = True


def test_spatial_renderer_registries_are_isolated_per_output() -> None:
    preview_context = object()
    projector_context = object()
    preview = SpatialRendererRegistry(
        preview_context, renderer_factory=_FakeSpatialRenderer
    )
    projector = SpatialRendererRegistry(
        projector_context, renderer_factory=_FakeSpatialRenderer
    )

    preview_renderer = preview.acquire("layer-1")
    projector_renderer = projector.acquire("layer-1")
    preview_other = preview.acquire("layer-2")

    assert preview_renderer is not None
    assert projector_renderer is not None
    assert preview_other is not None
    assert preview_renderer is not projector_renderer
    assert preview_renderer.context is preview_context
    assert projector_renderer.context is projector_context
    assert preview_renderer is not preview_other

    preview.prune({"layer-1"}, {"layer-1", "layer-2"})
    assert preview_other.released
    assert not preview_renderer.released
    preview.release()
    projector.release()
    assert preview_renderer.released
    assert projector_renderer.released


def test_spatial_renderer_registry_caps_layers_and_caches_failures() -> None:
    created = []

    class LimitedRenderer(_FakeSpatialRenderer):
        def __init__(self, context) -> None:
            super().__init__(context)
            self.available = context != "unsupported"
            created.append(self)

    registry = SpatialRendererRegistry(
        "supported", max_renderers=2, renderer_factory=LimitedRenderer
    )
    first = registry.acquire("one")
    second = registry.acquire("two")

    assert first is not None and second is not None
    assert registry.acquire("three") is None
    assert len(registry.renderers) == 2
    registry.prune({"one"}, {"one", "two", "three"})
    assert second.released
    assert registry.acquire("three") is not None

    registry.release()
    assert not registry.renderers

    unsupported = SpatialRendererRegistry(
        "unsupported", renderer_factory=LimitedRenderer
    )
    assert unsupported.acquire("unsupported-layer") is None
    attempts = len(created)
    assert unsupported.acquire("unsupported-layer") is None
    assert len(created) == attempts
    unsupported.prune(set(), {"unsupported-layer"})
    assert unsupported.acquire("unsupported-layer") is None
    assert len(created) == attempts
    unsupported.prune(set(), set())
    assert unsupported.acquire("unsupported-layer") is None
    assert len(created) == attempts + 1
