from __future__ import annotations

import threading

import pytest

from core.composition import Composition, Layer
from core.offline_render import FrameRate, RenderResolution
from effects.settings import EffectSettings
from rendering.offline_gl_renderer import (
    OffscreenSurfaceLease,
    build_offline_render_contract,
    project_render_sha256,
    validate_offline_composition,
)


def _generator_composition(kind: str = "geometry") -> Composition:
    composition = Composition(width=320, height=180, fps=30)
    composition.add_layer(
        Layer(
            id="generator-layer",
            name="Offline generator",
            source_type="generator",
            generator_type=kind,
            generator_settings={
                "pattern": "rings",
                "animation": "rotate",
                "animation_speed": 0.25,
                "animation_amount": 10.0,
            },
        )
    )
    return composition


def test_offline_subset_accepts_stateless_generator_layers() -> None:
    for kind in ("geometry", "text", "waveform", "particles"):
        validate_offline_composition(_generator_composition(kind))


def test_offline_subset_rejects_live_media_and_stateful_particle_system() -> None:
    composition = Composition()
    composition.add_layer(
        Layer(id="live-video", name="Live deck", source_type="video", source_id="deck_a")
    )
    with pytest.raises(ValueError, match="timestamp-addressable"):
        validate_offline_composition(composition)

    with pytest.raises(ValueError, match="Particle System 2.0 is stateful"):
        validate_offline_composition(_generator_composition("particle_system_2"))


def test_offline_subset_rejects_temporal_feedback_and_displacement_source() -> None:
    effects = EffectSettings(feedback_enabled=True, feedback_amount=0.5)
    with pytest.raises(ValueError, match="temporal feedback"):
        validate_offline_composition(_generator_composition(), effects)

    effects = EffectSettings(displacement_source_id="not-frozen")
    with pytest.raises(ValueError, match="displacement source"):
        validate_offline_composition(_generator_composition(), effects)


def test_builder_captures_current_composition_hash_and_generator_versions() -> None:
    composition = _generator_composition("waveform")
    effects = EffectSettings()
    contract = build_offline_render_contract(
        composition,
        project_revision="test-revision",
        frame_rate=FrameRate(30, 1),
        frame_count=4,
        resolution=RenderResolution(320, 180),
        output_profile="png-rgba8",
        seed=1234,
        effects=effects,
    )

    assert contract.project_sha256 == project_render_sha256(composition, effects)
    assert dict(contract.generator_versions)["generator.waveform"] == (
        "waveform-raster-v1"
    )
    assert contract.frame_evaluation(0).time_seconds == 0.0


def test_project_hash_changes_when_a_generator_setting_changes() -> None:
    composition = _generator_composition()
    before = project_render_sha256(composition)
    composition.get_layer("generator-layer").generator_settings["density"] = 30
    assert before != project_render_sha256(composition)


def test_offline_subset_ignores_hidden_non_deterministic_sources() -> None:
    composition = _generator_composition()
    composition.add_layer(
        Layer(
            id="hidden-video",
            name="Hidden video deck",
            source_type="video",
            source_id="deck_b",
            visible=False,
        )
    )
    validate_offline_composition(composition)


@pytest.mark.parametrize("kind", ["geometry", "text", "waveform", "particles"])
def test_supported_generator_version_is_recorded(kind: str) -> None:
    contract = build_offline_render_contract(
        _generator_composition(kind),
        project_revision="revision",
        frame_rate=FrameRate(30, 1),
        frame_count=1,
        resolution=RenderResolution(320, 180),
        output_profile="png-rgba8",
        seed=7,
    )
    assert f"generator.{kind}" in dict(contract.generator_versions)



def test_surface_lease_cannot_close_while_gl_context_is_active() -> None:
    class FakeSurface:
        destroyed = False

        def destroy(self) -> None:
            self.destroyed = True

    surface = FakeSurface()
    lease = OffscreenSurfaceLease(surface, threading.get_ident())

    lease.acquire_context()
    with pytest.raises(RuntimeError, match="contexts are still active"):
        lease.close()
    assert not surface.destroyed

    lease.release_context()
    lease.close()
    assert surface.destroyed
    assert lease.is_closed

    with pytest.raises(RuntimeError, match="lease underflow"):
        lease.release_context()
