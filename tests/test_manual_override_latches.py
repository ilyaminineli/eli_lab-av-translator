from __future__ import annotations

from core.application import Application
from core.automation import AutomationDirector
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.modulation import ModulationMatrix, ModulationRoute
from core.music_intelligence import MusicIntelligenceService
from core.performance_modifiers import (
    LayerPerformanceModifier,
    LayerPerformanceModifierEngine,
)


def test_modulation_matrix_manual_latch_blocks_until_explicit_release() -> None:
    matrix = ModulationMatrix()
    matrix.add_route(
        ModulationRoute(
            route_id="rms-to-brightness",
            source_id="audio.rms",
            target_id="master.brightness",
        )
    )

    matrix.manual_override("master.brightness", duration_seconds=None, now=10.0)
    outputs, _ = matrix.evaluate({"audio.rms": 1.0}, now=11.0)
    assert "master.brightness" not in outputs

    matrix.manual_override("master.brightness", duration_seconds=0.0, now=12.0)
    outputs, _ = matrix.evaluate({"audio.rms": 1.0}, now=12.0)
    assert "master.brightness" in outputs


def test_layer_performance_modifier_latch_blocks_and_releases_target() -> None:
    modifier = LayerPerformanceModifier(
        modifier_id="opacity-auto",
        source_id="audio.rms",
        target_id="layer.opacity",
    )
    layer = Layer(
        id="layer-override-latch",
        performance_modifiers=[modifier.to_dict()],
    )
    engine = LayerPerformanceModifierEngine()
    engine.notify_manual_override(
        layer.id,
        {"layer.opacity"},
        layer.performance_modifiers,
        duration_seconds=None,
        now=20.0,
    )
    assert engine.claimed_targets(
        layer,
        now=21.0,
        available_sources={"audio.rms"},
    ) == set()

    engine.notify_manual_override(
        layer.id,
        {"layer.opacity"},
        layer.performance_modifiers,
        duration_seconds=0.0,
        now=22.0,
    )
    assert engine.claimed_targets(
        layer,
        now=22.0,
        available_sources={"audio.rms"},
    ) == {"layer.opacity"}


def test_automation_director_latch_blocks_layer_variation_until_release() -> None:
    composition = Composition()
    layer = Layer(id="automation-latched-layer")
    composition.add_layer(layer)
    director = AutomationDirector(seed=7)
    director.update_layers(composition.layers)

    director.notify_layer_manual_override(
        layer.id,
        duration_seconds=None,
        now=30.0,
    )
    assert director._is_manual_layer_override(layer.id, now=31.0) is True

    director.notify_layer_manual_override(
        layer.id,
        duration_seconds=0.0,
        now=32.0,
    )
    assert director._is_manual_layer_override(layer.id, now=32.0) is False


def test_application_manual_hold_and_release_updates_all_override_authority() -> None:
    app = Application.__new__(Application)
    app.music_intelligence = MusicIntelligenceService()
    app.events = EventBus()
    calls: list[tuple[str, float | None]] = []
    app.notify_manual_override = lambda target_id, duration_seconds=3.0: calls.append(
        (target_id, duration_seconds)
    )

    published: list[dict[str, object]] = []
    app.events.subscribe(
        "music.manual_override",
        lambda **payload: published.append(payload),
    )

    app.set_music_manual_override("master.brightness", True)
    assert "master.brightness" in app.music_intelligence.manual_overrides
    assert calls[-1] == ("master.brightness", None)
    assert published[-1] == {"target_id": "master.brightness", "active": True}

    app.set_music_manual_override("master.brightness", False)
    assert "master.brightness" not in app.music_intelligence.manual_overrides
    assert calls[-1] == ("master.brightness", 0.0)
    assert published[-1] == {"target_id": "master.brightness", "active": False}
