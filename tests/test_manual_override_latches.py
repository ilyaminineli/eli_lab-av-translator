from __future__ import annotations

from core.application import Application
from core.automation import AutomationDirector
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.modulation import ModulationMatrix, ModulationRoute
from core.music_intelligence import MusicEvent, MusicIntelligenceService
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
    composition = Composition()
    modifier = LayerPerformanceModifier(
        modifier_id="opacity-auto",
        source_id="audio.rms",
        target_id="layer.opacity",
    )
    layer = Layer(
        id="layer-override-latch",
        performance_modifiers=[modifier.to_dict()],
    )
    composition.add_layer(layer)

    app = Application.__new__(Application)
    app.composition = composition
    app.music_intelligence = MusicIntelligenceService()
    app.events = EventBus()
    app._selected_layer_id = layer.id
    app._modulation_base_values = {}
    app._get_modulation_target = lambda target_id: None
    app.automation = AutomationDirector(seed=2)
    app.automation.update_layers(composition.layers)
    app.modulation = ModulationMatrix()
    app.performance_modifier_engine = LayerPerformanceModifierEngine()

    published: list[dict[str, object]] = []
    app.events.subscribe(
        "music.manual_override",
        lambda **payload: published.append(payload),
    )

    app.set_music_manual_override("selected_layer.opacity", True)
    assert "selected_layer.opacity" in app.music_intelligence.manual_overrides
    assert layer.id in app.automation._manual_layer_latched
    assert (layer.id, "layer.opacity") in app.performance_modifier_engine._manual_latched
    assert published[-1]["active"] is True
    assert published[-1]["event"]["event_kind"] == "manual_override"
    assert published[-1]["event"]["source_class"] == "performer_action"
    assert published[-1]["event"]["replay_policy"] == "never"

    app.set_music_manual_override("selected_layer.opacity", False)
    assert "selected_layer.opacity" not in app.music_intelligence.manual_overrides
    assert layer.id not in app.automation._manual_layer_latched
    assert (layer.id, "layer.opacity") not in app.performance_modifier_engine._manual_latched
    assert published[-1]["active"] is False
    assert published[-1]["event"]["event_kind"] == "manual_override"
    assert app.music_intelligence.score.events[-1].payload == {
        "target_id": "selected_layer.opacity",
        "active": False,
    }

    remote_action = MusicEvent(
        event_id="remote-manual-hold",
        source_id="performer-controller",
        source_class="performer_action",
        event_kind="manual_override",
        payload={"target_id": "selected_layer.opacity", "active": True},
        clock_domain="immediate",
        replay_policy="never",
    )
    app.music_intelligence.ingest(remote_action)
    app._receive_music_event(remote_action)
    assert "selected_layer.opacity" in app.music_intelligence.manual_overrides
    assert layer.id in app.automation._manual_layer_latched
    assert (layer.id, "layer.opacity") in app.performance_modifier_engine._manual_latched
    assert app.music_intelligence.score.events[-1].event_id == "remote-manual-hold"
