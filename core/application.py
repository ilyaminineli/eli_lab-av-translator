from __future__ import annotations


import hashlib
import json
import logging
import math
import random
import tempfile
import time
from collections import deque
from pathlib import Path
from threading import Lock, get_ident
from typing import Any
from uuid import uuid4

from config import RESOURCE_DIR, VID_DECK_IDS
from core.audio_analysis import AudioAnalysisFrame, AudioAnalysisSettings
from core.audio_capture import AudioCaptureService
from core.automation import AutomationDirector, AutomationSettings
from core.composition import Composition, Layer
from core.event_bus import EventBus
from core.layer_manager import LayerManager
from core.modulation import TARGET_SPECS, ModulationMatrix
from core.modulator_bank import (
    ModulatorBank,
    ModulatorBankEngine,
    ModulatorDefinition,
)
from core.music_intelligence import (
    AudioObservation,
    MappingRule,
    MusicEvent,
    MusicIntelligenceEngine,
    VisualCue,
)
from core.osc_protocol import OSCReceiver
from core.performance_control import (
    ControlEvent,
    ControlEventQueue,
    PerformanceControlState,
)
from core.performance_environment import (
    MIDIInputService,
    MIDIMapping,
    MIDIMappingEngine,
    PerformanceScene,
    PerformanceSetStore,
    SceneMorph,
)
from core.performance_macros import (
    PERF_MACRO_IDS,
    PerformanceMacro,
    PerformanceMacroEngine,
)
from core.performance_manager import PerformanceManager
from core.performance_modifiers import (
    LayerPerformanceModifier,
    LayerPerformanceModifierEngine,
)
from core.performance_service import (
    PerformanceModePlan,
    PerformanceModeService,
    install_default_layer_modifiers,
    install_default_matrix_routes,
    install_default_modulators,
    install_default_performance_macro_modifiers,
    install_default_performance_macro_routes,
    set_default_routing_enabled,
)
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.performance_transport import InternalTransport, Quantization
from core.project_manager import ProjectManager
from core.scene_profiles import SceneProfile, SceneProfileRegistry
from core.visual_audition import build_visual_pattern_audition
from core.visual_model import VisualEvent
from core.visual_mutation_adapter import VisualMutationAdapter
from core.visual_operations import VisualOperationEngine
from core.visual_perception import VisualPerceptionEngine
from effects.layer_settings import normalize_layer_effects
from effects.settings import EffectSettings
from generators.catalog import GEN_TYPES, default_generator_settings, normalize_settings
from generators.palettes import palette_look, palette_names
from media.asset_index import VisualAssetIndex
from media.frame_queue import FrameSnapshot
from media.image_overlay import ImageOverlayPlayer
from media.library import MediaLibrary
from media.scanner import SUPPORTED_VID_EXNS
from media.video_deck import VideoDeck

_LOG = logging.getLogger(__name__)

_SELECTED_LY_MODULATION_TARGETS = (
    "selected_layer.opacity",
    "selected_layer.rotation",
    "selected_layer.scale",
    "selected_layer.position_x",
    "selected_layer.position_y",
    "generator.animation_speed",
    "generator.animation_amount",
    "generator.density",
    "generator.rotation",
    "generator.text_animation_speed",
    "generator.text_animation_amount",
    "generator.text_animation_columns",
    "generator.font_size",
    "generator.letter_spacing",
    "generator.waveform_amplitude",
    "generator.waveform_frequency",
    "generator.particle_speed",
    "generator.particle_size",
    "generator.particle_spread",
    "generator.particle_trail",
    "generator.particle_emission_rate",
    "generator.particle_system_size",
    "generator.particle_lifetime",
    "generator.particle_turbulence",
    "generator.particle_force_strength",
    "generator.particle_reform_strength",
    "layer_fx.mix",
    "layer_fx.monochrome",
    "layer_fx.threshold",
    "layer_fx.contrast",
    "layer_fx.brightness",
    "layer_fx.chromatic",
    "layer_fx.scanlines",
    "layer_fx.posterize",
    "layer_fx.invert",
    "layer_fx.hue",
    "layer_fx.saturation",
    "overlay.playback_speed",
    "overlay.frame_hold",
)

_MASTER_MODULATION_FLDS = frozenset(
    {
        "brightness",
        "exposure",
        "contrast",
        "saturation",
        "gamma",
        "temperature",
        "tint",
        "hue",
        "vignette",
        "grain",
        "scanlines",
        "chromatic",
        "glitch",
        "pixelate",
        "posterize",
        "invert",
        "halftone",
        "solarize",
        "transform_mix",
        "kaleidoscope_slices",
        "kaleidoscope_rotation",
        "kaleidoscope_zoom",
        "mosaic_tiles",
        "pixel_sort_amount",
        "pixel_sort_threshold",
        "edge_amount",
        "dither",
        "displacement_amount",
        "displacement_scale",
        "feedback_amount",
        "feedback_decay",
        "feedback_zoom",
        "feedback_rotation",
        "feedback_translate_x",
        "feedback_translate_y",
        "feedback_color_shift",
        "feedback_distortion",
        "feedback_motion_warp",
        "feedback_datamosh",
        "feedback_delay_frames",
    }
)


MAX_PENDING_VISUAL_SCORE_INPUTS = 512


class Application:
    """Coordinates application services without depending on Qt widgets."""

    def __init__(self) -> None:
        from generators.raster_service import GeneratorRasterService

        self.generator_raster_service = GeneratorRasterService()
        self.events = EventBus()
        self._visual_input_thread_id = get_ident()
        self._visual_input_lock = Lock()
        self._pending_visual_score_inputs: deque[
            tuple[str, MusicEvent | AudioObservation]
        ] = deque()
        self._visual_score_input_times: dict[tuple[str, str], float | None] = {}
        self._dropped_visual_score_inputs = 0
        self._total_dropped_visual_score_inputs = 0
        self.control_events = ControlEventQueue()
        self.osc_receiver = OSCReceiver(self.submit_control_event)
        self.performance_control = PerformanceControlState()
        self.performance_mode = PerformanceModeService()
        self._performance_automation_settings: AutomationSettings | None = None
        self._performance_automation_duration: float | None = None
        self._performance_automation_armed = False
        self._performance_automation_owned = False
        self.midi_mapping_engine = MIDIMappingEngine()
        self._midi_learn_request: dict[str, Any] | None = None
        self._midi_learn_last_event = ""
        self.performance_scenes: dict[str, PerformanceScene] = {}
        self._pending_scene_morph_seconds: dict[str, float] = {}
        self._pending_external_scene_recall: dict[str, dict[str, float]] = {}
        self._active_scene_morph: SceneMorph | None = None
        self._midi_scene_trigger_state: dict[str, bool] = {}
        self.midi_input = MIDIInputService(self._handle_midi_event)
        self.transport = InternalTransport()
        self.performance_timeline = PerformanceTimeline()
        self._external_clock_bar_at: float | None = None
        self._timeline_external_anchor_bar = 1
        self.scene_profiles = SceneProfileRegistry()
        self.active_palette = palette_names()[0]
        self.modulation = ModulationMatrix()
        self.performance_macro_engine = PerformanceMacroEngine()
        install_default_performance_macro_routes(self.modulation)
        self.modulator_bank = ModulatorBank()
        self.modulator_bank_engine = ModulatorBankEngine()
        self.performance_modifier_engine = LayerPerformanceModifierEngine()
        self.audio_capture = AudioCaptureService()
        self._audio_sources: dict[str, float] = {}
        self._latest_audio_frame: AudioAnalysisFrame | None = None
        self._audio_last_received_at = 0.0
        self._selected_layer_id: str | None = None
        self._modulation_base_values: dict[str, float] = {}
        self._animation_started_at = time.perf_counter()
        self.project_manager = ProjectManager()
        self.media_library = MediaLibrary()
        texture_root = RESOURCE_DIR / "textures"
        sketch_root = RESOURCE_DIR / "sketches_and_strokes"
        self.visual_asset_index = VisualAssetIndex([texture_root, sketch_root])
        # Built-in and user assets are indexed lazily when the asset-library dock opens.
        self.performance_manager = PerformanceManager()
        self.automation = AutomationDirector()
        self.automation.generator_settings_changed = self._request_generator_raster
        self.automation.palette_changed = self._set_automation_palette
        self.effects = EffectSettings()
        self.decks: dict[str, VideoDeck] = {
            deck_id: VideoDeck(deck_id) for deck_id in VID_DECK_IDS
        }
        self._frame_snapshots: dict[str, FrameSnapshot] = {}
        self._overlay_frames: dict[str, FrameSnapshot] = {}
        self._overlay_started_at: dict[str, float] = {}
        self._overlay_images: dict[str, ImageOverlayPlayer] = {}
        self._overlay_videos: dict[str, VideoDeck] = {}
        self._automation_collection_id: str | None = None
        self.visual_perception_engine = VisualPerceptionEngine()
        self.composition = Composition()
        self._bind_music_intelligence()
        self.layer_manager = LayerManager(self.composition, self.events)
        self.visual_mutation_adapter = VisualMutationAdapter(
            self.layer_manager, self._on_visual_layer_mutated
        )
        self.automation.set_mutation_adapter(self.visual_mutation_adapter)
        self.performance_modifier_engine.set_mutation_adapter(
            self.visual_mutation_adapter
        )
        self._create_default_layers()
        install_default_performance_macro_modifiers(self.composition.layers)
        self.current_project_path: Path | None = None
        self.window: Any | None = None

    def _set_automation_palette(self, palette_name: str) -> None:
        """Keep the scene palette in sync with the constrained automation director."""
        selected = str(palette_name)
        if selected not in palette_names():
            return
        self.active_palette = selected
        self.events.publish(
            "performance.palette.changed",
            palette=selected,
            source="automation",
        )

    def _request_generator_raster(self, layer: Layer) -> None:
        """Advance the shared render revision after a live generator mutation."""
        if layer.source_type != "generator" or not layer.generator_type:
            return
        if layer.generator_type in {"particles", "particle_system_2"}:
            return
        settings = dict(layer.generator_settings)
        if self.generator_raster_service.has_latest_snapshot(
            layer.id, layer.generator_type, settings
        ):
            return
        self.generator_raster_service.request(
            layer.id,
            layer.generator_type,
            settings,
        )

    def _on_visual_layer_mutated(
        self,
        layer: Layer,
        changed_fields: frozenset[str],
        source: str,
    ) -> None:
        """Refresh dependent CPU services only after a mutation has committed."""
        if "generator_settings" in changed_fields:
            self._request_generator_raster(layer)
        if changed_fields & {"overlay_speed", "overlay_frame_hold"}:
            player = self._overlay_images.get(layer.id)
            if player is not None and player.animated:
                player.configure_playback(
                    layer.overlay_speed,
                    layer.overlay_frame_hold,
                    layer.overlay_loop,
                )
        _ = source

    def _create_default_layers(self) -> None:
        # Start with an asymmetric collage, not four equal tiles. The first deck
        # establishes a full-canvas image while the others behave as overlapping
        # inserts; RANDOMIZE LAYOUT can then take the composition somewhere new.
        layouts = (
            ((0.50, 0.50), (1.08, 1.08), 0.0, "normal", 1.00),
            ((0.77, 0.34), (0.64, 0.64), -13.0, "screen", 0.92),
            ((0.29, 0.74), (0.56, 0.56), 12.0, "add", 0.88),
            ((0.69, 0.72), (0.38, 0.38), -19.0, "difference", 0.82),
        )
        for index, (deck_id, layout) in enumerate(zip(VID_DECK_IDS, layouts)):
            position, scale, rotation, blend_mode, opacity = layout
            self.composition.add_layer(
                Layer(
                    id=f"layer_{deck_id}",
                    name=f"Video {deck_id[-1].upper()}",
                    source_type="video",
                    source_id=deck_id,
                    visible=True,
                    position=position,
                    scale=scale,
                    rotation=rotation,
                    blend_mode=blend_mode,
                    opacity=opacity,
                    z_index=index,
                )
            )

    def animation_time(self) -> float:
        return max(0.0, time.perf_counter() - self._animation_started_at)

    def set_window(self, window: Any) -> None:
        self.window = window

    def add_generator_layer(self, generator_type: str) -> Layer:
        if generator_type not in GEN_TYPES:
            raise ValueError(f"Unknown generator type: {generator_type}")
        labels = {
            "geometry": "Geometry Generator",
            "text": "Text Art",
            "waveform": "Waveform Generator",
            "particles": "Particle Field",
            "particle_system_2": "Particle System 2.0",
        }
        blend_modes = {
            "geometry": "screen",
            "text": "normal",
            "waveform": "screen",
            "particles": "screen",
            "particle_system_2": "screen",
        }
        layer = self.layer_manager.create_layer(
            name=labels[generator_type],
            source_type="generator",
            generator_type=generator_type,
            generator_settings=default_generator_settings(generator_type),
            blend_mode=blend_modes[generator_type],
            position=(0.5, 0.5),
            scale=(1.0, 1.0),
            z_index=max(
                (item.z_index for item in self.composition.layers),
                default=-1,
            )
            + 1,
        )
        layer.source_id = f"generator:{layer.id}"
        install_default_performance_macro_modifiers([layer])
        self.events.publish("generator.added", layer=layer)
        return layer

    def add_visual_asset_root(self, path: str | Path) -> int:
        root = Path(path).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(root)
        if root not in self.visual_asset_index.roots:
            self.visual_asset_index.roots.append(root)
        return len(self.visual_asset_index.roots)

    def search_visual_assets(
        self,
        query: str = "",
        purpose: str | None = None,
        kind: str | None = None,
        category: str | None = None,
    ):
        return self.visual_asset_index.search(query, purpose, kind, category)

    def add_library_asset_overlay(self, asset_id: str) -> Layer:
        asset = next(
            (item for item in self.visual_asset_index.assets if item.id == asset_id),
            None,
        )
        if asset is None:
            raise KeyError(f"Unknown visual asset: {asset_id}")
        return self.add_media_overlay(asset.path)

    def add_media_overlay(self, path: str | Path) -> Layer:
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        layer_id = uuid4().hex
        suffix = source.suffix.lower()
        kind = "video" if suffix in SUPPORTED_VID_EXNS else "image"
        layer = self.layer_manager.create_layer(
            id=layer_id,
            name=f"Overlay · {source.stem}",
            source_type="overlay",
            source_id=f"overlay:{layer_id}",
            overlay_path=str(source),
            overlay_kind=kind,
            blend_mode="normal",
            position=(0.5, 0.5),
            scale=(1.0, 1.0),
            z_index=max(
                (item.z_index for item in self.composition.layers),
                default=-1,
            )
            + 1,
        )
        try:
            self._attach_overlay_layer(layer)
        except Exception:
            self.layer_manager.remove_layer(layer.id)
            raise
        install_default_performance_macro_modifiers([layer])
        self.events.publish("overlay.added", layer=layer)
        return layer

    def _attach_overlay_layer(self, layer: Layer) -> None:
        if not layer.overlay_path:
            raise ValueError(f"Overlay layer {layer.name} has no media path.")
        source = Path(layer.overlay_path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        kind = layer.overlay_kind or (
            "video" if source.suffix.lower() in SUPPORTED_VID_EXNS else "image"
        )
        layer.overlay_kind = kind
        layer.source_type = "overlay"
        import time

        self._overlay_started_at[layer.id] = time.perf_counter()
        layer.source_id = f"overlay:{layer.id}"
        if kind == "video":
            deck = VideoDeck(f"overlay_{layer.id}")
            deck.load(source, loop=layer.overlay_loop)
            self._overlay_videos[layer.id] = deck
            self._overlay_frames.pop(layer.id, None)
        else:
            player = ImageOverlayPlayer(
                source,
                speed=layer.overlay_speed,
                frame_hold=layer.overlay_frame_hold,
                loop=layer.overlay_loop,
            )
            self._overlay_images[layer.id] = player
            self._overlay_frames[layer.id] = FrameSnapshot(
                player.revision,
                player.frame,
            )

    def _remove_overlay_runtime(self, layer_id: str) -> None:
        player = self._overlay_images.pop(layer_id, None)
        if player is not None:
            player.close()
        deck = self._overlay_videos.pop(layer_id, None)
        if deck is not None:
            deck.close()
        self._overlay_frames.pop(layer_id, None)
        self._overlay_started_at.pop(layer_id, None)

    def _clear_overlays(self) -> None:
        for layer_id in tuple(self._overlay_images):
            self._remove_overlay_runtime(layer_id)
        for layer_id in tuple(self._overlay_videos):
            self._remove_overlay_runtime(layer_id)
        self._overlay_frames.clear()

    def remove_layer(self, layer_id: str) -> bool:
        self.generator_raster_service.invalidate(layer_id)
        layer = self.composition.get_layer(layer_id)
        if layer is not None and layer.source_type == "overlay":
            self._remove_overlay_runtime(layer_id)
        modifier_engine = getattr(self, "performance_modifier_engine", None)
        if modifier_engine is not None:
            modifier_engine.clear_layer(layer_id)
        return self.layer_manager.remove_layer(layer_id)

    def on_visual_operation_committed(self, receipt: object) -> None:
        """Attach application-owned services to newly committed layer realizations.

        Composition commits are intentionally renderer-independent. This
        application boundary performs the same post-create registration needed
        by live generators and AUTO PERF without putting runtime handles into
        VisualObject or Composition.
        """
        layer_ids = tuple(str(value) for value in getattr(receipt, "created_layer_ids", ()))
        for layer_id in layer_ids:
            layer = self.composition.get_layer(layer_id)
            if layer is None:
                _LOG.error(
                    "Visual operation %s committed missing layer %s",
                    getattr(receipt, "operation_id", "unknown"),
                    layer_id,
                )
                continue
            install_default_performance_macro_modifiers([layer])
            if layer.source_type == "generator":
                try:
                    self._request_generator_raster(layer)
                except (OSError, RuntimeError, TypeError, ValueError):
                    _LOG.exception(
                        "Could not request initial raster for visual operation layer %s",
                        layer.id,
                    )
            self.events.publish("layer.added", layer=layer)
            if layer.source_type == "generator":
                self.events.publish("generator.added", layer=layer)

        # AUTO PERF keeps a direct reference to the ordered layer list. Rebind
        # it after the atomic multi-layer append, just as on scene/project restore.
        try:
            self.automation.update_layers(self.composition.layers)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            _LOG.exception("Could not refresh AUTO PERF after visual operation")

        self.events.publish(
            "visual.operation.committed",
            operation=str(getattr(receipt, "operation", "")),
            operation_id=str(getattr(receipt, "operation_id", "")),
            source_object_ids=tuple(
                str(value) for value in getattr(receipt, "source_object_ids", ())
            ),
            created_object_ids=tuple(
                str(value) for value in getattr(receipt, "created_object_ids", ())
            ),
            created_layer_ids=layer_ids,
        )

    def reset_project(self) -> None:
        self._clear_pending_visual_score_inputs()
        if self.performance_mode.enabled:
            self.stop_performance_mode()
        self.automation.stop()
        self.midi_mapping_engine.load_dict([])
        self._midi_learn_request = None
        self._midi_learn_last_event = ""
        self.performance_scenes.clear()
        self.performance_timeline.load_dict({})
        self._timeline_external_anchor_bar = 1
        self._pending_scene_morph_seconds.clear()
        self._pending_external_scene_recall.clear()
        self._active_scene_morph = None
        self._midi_scene_trigger_state.clear()
        self._clear_overlays()
        for deck in self.decks.values():
            deck.close()
            deck.locked = False
            deck.set_loop(True)
        self._frame_snapshots.clear()
        self.generator_raster_service.invalidate_missing(set())
        self.composition = Composition()
        self._bind_music_intelligence()
        self.layer_manager = LayerManager(self.composition, self.events)
        self.visual_mutation_adapter.set_layer_manager(self.layer_manager)
        self._create_default_layers()
        install_default_performance_macro_modifiers(self.composition.layers)
        self.automation.update_layers(self.composition.layers)
        self.effects.reset()
        self.control_events.clear()
        self.performance_control.reset()
        self.performance_macro_engine.reset()
        self.transport.stop()
        self.transport.load_settings(
            {
                "bpm": 120.0,
                "beats_per_bar": 4,
                "phrase_bars": 4,
            }
        )
        self.modulation.load_dict([])
        install_default_performance_macro_routes(self.modulation)
        self.modulator_bank = ModulatorBank()
        self.modulator_bank_engine.reset()
        self.performance_modifier_engine.reset()
        self.scene_profiles = SceneProfileRegistry()
        self.active_palette = palette_names()[0]
        self.audio_capture.stop()
        self.audio_capture.update_settings(AudioAnalysisSettings())
        self._audio_sources.clear()
        self._latest_audio_frame = None
        self._external_clock_bar_at = None
        self._modulation_base_values.clear()
        self._selected_layer_id = None
        self.current_project_path = None
        self.events.publish("project.reset")

    def assign_media_to_deck(self, asset: object, deck_id: str) -> None:
        if deck_id not in self.decks:
            raise KeyError(f"Unknown video deck: {deck_id}")
        deck = self.decks[deck_id]
        deck.load(
            str(getattr(asset, "path")),
            asset_id=str(getattr(asset, "id")),
            collection_id=str(getattr(asset, "collection_id")),
        )
        self._frame_snapshots.pop(deck_id, None)
        self.events.publish("deck.loaded", deck_id=deck_id, asset=asset)

    def refresh_frames(self) -> bool:
        changed = False
        for deck_id, deck in self.decks.items():
            if deck.consume_latest_frame() is not None:
                snapshot = deck.snapshot_frame()
                if snapshot is not None:
                    self._frame_snapshots[deck_id] = snapshot
                changed = True
            elif deck.current_frame is None:
                self._frame_snapshots.pop(deck_id, None)

        for layer_id, deck in self._overlay_videos.items():
            if deck.consume_latest_frame() is not None:
                snapshot = deck.snapshot_frame()
                if snapshot is not None:
                    self._overlay_frames[layer_id] = snapshot
                changed = True
            elif deck.current_frame is None:
                self._overlay_frames.pop(layer_id, None)

        for layer_id, player in self._overlay_images.items():
            layer = self.composition.get_layer(layer_id)
            if layer is not None:
                player.configure_playback(
                    layer.overlay_speed,
                    layer.overlay_frame_hold,
                    layer.overlay_loop,
                )
            frame = player.update()
            if frame is not None:
                self._overlay_frames[layer_id] = FrameSnapshot(
                    player.revision,
                    frame,
                )
                changed = True
        return changed

    def current_frames(self) -> dict[str, FrameSnapshot]:
        # Both outputs consume the same CPU snapshots; each owns separate GL textures.
        frames = dict(self._frame_snapshots)
        import time

        now = time.perf_counter()
        for layer_id, snapshot in self._overlay_frames.items():
            layer = self.composition.get_layer(layer_id)
            started = self._overlay_started_at.get(layer_id, now)
            if layer is None:
                continue
            elapsed = now - started
            if elapsed < layer.overlay_in:
                continue
            if layer.overlay_out is not None and elapsed >= layer.overlay_out:
                continue
            frames[f"overlay:{layer_id}"] = snapshot
        return frames

    def performance_diagnostics(self) -> dict[str, Any]:
        """Unified non-blocking diagnostics for the operator performance surface."""
        osc = self.osc_receiver.snapshot()
        audio_state = self.audio_capture.state.value
        route_outputs = self.modulation.outputs()
        modifiers = [
            raw
            for layer in self.composition.layers
            for raw in layer.performance_modifiers
            if isinstance(raw, dict)
        ]
        return {
            "mode": self.performance_mode.snapshot(),
            "osc": {
                "status": osc.get("status"),
                "last_message_age": osc.get("last_message_age"),
                "received": osc.get("received", 0),
                "accepted": osc.get("accepted", 0),
                "rejected": osc.get("rejected", 0),
                "dropped": osc.get("dropped", 0),
            },
            "audio": {
                "state": audio_state,
                "source": self.audio_capture.source_kind,
                "name": self.audio_capture.selected_device_name,
                "error": self.audio_capture.error,
                "queue_depth": len(self.audio_capture.frames),
                "dropped_frames": self.audio_capture.frames.dropped,
                "last_frame_age": (
                    max(0.0, time.monotonic() - self._audio_last_received_at)
                    if self._audio_last_received_at
                    else None
                ),
            },
            "control": {
                "queue_depth": len(self.control_events),
                "dropped_events": self.control_events.dropped_events,
                "enabled_routes": sum(
                    route.enabled for route in self.modulation.routes
                ),
                "total_routes": len(self.modulation.routes),
                "active_outputs": len(route_outputs),
                "modulators": len(self.modulator_bank.list_modulators()),
                "active_modulators": len(self.modulator_bank_engine.live_values()),
                "layer_modifiers": len(modifiers),
                "enabled_layer_modifiers": sum(
                    bool(item.get("enabled", True)) for item in modifiers
                ),
            },
            "automation": {
                "running": self.automation.running,
                "last_action": self.automation.last_action,
                "style": self.automation.settings.performance_style,
                "musical_sync": self.automation.settings.musical_sync,
                "bar_index": self.automation._performance_bar_index,
                "section": self.automation._performance_section,
                "energy": self.automation._performance_energy,
                "cutoff": self.automation._performance_cutoff,
                "director_anchor": self.automation._director.anchor_layer_id,
                "active_variation_layers": len(
                    self.automation._active_variation_layer_ids
                ),
                "palette_history": list(self.automation._director.palette_history),
            },
            "video": self.performance_snapshot(),
        }

    def _monitor_performance_mode(self) -> None:
        if not self.performance_mode.enabled:
            return
        osc = self.osc_receiver.snapshot()
        state = self.performance_mode.snapshot_state
        if not osc.get("running"):
            if state.phase != "degraded":
                self.performance_mode.mark_degraded(
                    "Sonic Pi receiver unavailable",
                    str(osc.get("last_error") or "OSC receiver stopped"),
                )
        elif osc.get("status") == "STALE" and state.phase == "live":
            self.performance_mode.mark_waiting("Sonic Pi signal stale")
        audio_state = self.audio_capture.state.value
        if audio_state in {"device_lost", "error"}:
            state.audio_status = f"{audio_state} · Sonic Pi macros continue"
        elif state.audio_owned and audio_state == "running":
            state.audio_status = (
                self.audio_capture.selected_device_name or "audio input"
            )

    def performance_snapshot(self) -> dict[str, int | float]:
        deck_stats = [deck.performance_stats() for deck in self.decks.values()]
        deck_stats.extend(
            deck.performance_stats() for deck in self._overlay_videos.values()
        )
        return {
            "playing_decks": sum(bool(item["playing"]) for item in deck_stats),
            "queue_depth": sum(int(item["queue_depth"]) for item in deck_stats),
            "dropped_frames": sum(int(item["dropped_frames"]) for item in deck_stats),
            "retired_workers": sum(int(item["retired_workers"]) for item in deck_stats),
            "published_frames": sum(
                int(item["published_frames"]) for item in deck_stats
            ),
            "decoded_frames": sum(int(item["decoded_frames"]) for item in deck_stats),
            "decode_time_ms": sum(float(item["decode_time_ms"]) for item in deck_stats),
            "conversion_time_ms": sum(
                float(item["conversion_time_ms"]) for item in deck_stats
            ),
            "skipped_output_frames": sum(
                int(item["skipped_output_frames"]) for item in deck_stats
            ),
        }

    def start_automation(
        self,
        collection_id: str | None = None,
        settings: AutomationSettings | None = None,
        duration_seconds: float | None = 1800.0,
    ) -> int:
        assets = self.media_library.list_assets(collection_id=collection_id)
        loaded = self.automation.start(
            assets,
            self.decks,
            self.composition.layers,
            self.effects,
            settings=settings,
            duration_seconds=duration_seconds,
        )
        self._automation_collection_id = collection_id
        self._frame_snapshots.clear()
        self.events.publish(
            "automation.started",
            decks=loaded,
            style=self.automation.settings.performance_style,
            constrained=self.automation.settings.constrained_generative,
        )
        return loaded

    def refresh_automation_media_pool(self) -> bool:
        """Apply media-library changes to Auto Mode without cutting current clips."""
        if not self.automation.running:
            return False
        assets = self.media_library.list_assets(
            collection_id=self._automation_collection_id
        )
        self.automation.replace_assets(assets)
        self.events.publish("automation.media_pool_changed", count=len(assets))
        return True

    def start_osc_receiver(
        self, bind_address: str = "127.0.0.1", port: int = 57121
    ) -> int:
        """Start the versioned Sonic Pi OSC ingress on a dedicated UDP port."""
        actual_port = self.osc_receiver.start(bind_address, port)
        self.events.publish(
            "performance.osc.started", bind_address=bind_address, port=actual_port
        )
        return actual_port

    def stop_osc_receiver(self) -> bool:
        """Stop the OSC worker without changing the visual transport state."""
        stopped = self.osc_receiver.stop()
        if stopped:
            self.events.publish("performance.osc.stopped")
        return stopped

    def start_performance_mode(
        self,
        plan: PerformanceModePlan | dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Arm audio, Sonic Pi ingress, shared curves and unattended automation."""
        if plan is None:
            plan = self.performance_mode.plan
        elif isinstance(plan, dict):
            plan = PerformanceModePlan(**plan)
        if not isinstance(plan, PerformanceModePlan):
            raise TypeError("Performance Mode requires a PerformanceModePlan.")
        self.performance_mode.begin(plan)
        errors: list[str] = []
        osc_owned = False
        audio_owned = False
        audio_status = "Sonic Pi macros only"

        try:
            receiver = self.osc_receiver.snapshot()
            if not receiver["running"]:
                self.start_osc_receiver(plan.osc_bind_address, plan.osc_port)
                osc_owned = True
            else:
                # Use the already-open receiver as the single source of truth.
                plan.osc_bind_address = str(receiver["bind_address"])
                plan.osc_port = int(receiver["port"])

            audio_device_id = plan.audio_device_id
            if (
                not audio_device_id
                and plan.prefer_loopback
                and not plan.audio_test_signal
            ):
                try:
                    audio_device_id = next(
                        (
                            device.id
                            for device in self.audio_capture.list_devices()
                            if device.is_loopback
                        ),
                        "",
                    )
                    if audio_device_id:
                        plan.audio_device_id = audio_device_id
                except Exception:
                    audio_device_id = ""
            if plan.audio_test_signal or audio_device_id:
                capture_state = self.audio_capture.state.value
                if capture_state in {"running", "starting"}:
                    audio_status = (
                        f"already active · {self.audio_capture.selected_device_name}"
                    )
                else:
                    try:
                        self.start_audio_capture(
                            device_id=audio_device_id or None,
                            test_signal=plan.audio_test_signal,
                        )
                        audio_owned = True
                        audio_status = (
                            self.audio_capture.selected_device_name or "audio input"
                        )
                    except Exception as exc:
                        # The visual show still operates from Sonic Pi energy/cutoff
                        # and transport if local loopback is unavailable.
                        audio_status = f"local capture unavailable · {exc} · Sonic Pi macros active"
                        self.events.publish(
                            "performance.mode.audio_fallback", error=str(exc)
                        )
            else:
                audio_status = "Sonic Pi macros only · no local audio capture"

            if plan.install_default_mappings:
                route_count = install_default_matrix_routes(self.modulation)
                modulator_ids = install_default_modulators(self.modulator_bank)
                modifier_count = install_default_layer_modifiers(
                    self.composition.layers,
                    modulator_ids,
                )
                set_default_routing_enabled(
                    self.modulation,
                    self.modulator_bank,
                    self.composition.layers,
                    True,
                )
                self.events.publish(
                    "performance.defaults.installed",
                    routes=route_count,
                    layer_modifiers=modifier_count,
                    modulators=len(modulator_ids),
                )

            settings_data = dict(plan.automation_settings)
            allowed = AutomationSettings.__dataclass_fields__
            settings = AutomationSettings(
                **{key: value for key, value in settings_data.items() if key in allowed}
            )
            settings.normalize()
            self._performance_automation_settings = settings
            self._performance_automation_duration = plan.automation_duration_seconds
            self._performance_automation_armed = bool(plan.start_automation)

            self.performance_mode.mark_armed(
                osc_owned=osc_owned,
                audio_owned=audio_owned,
                audio_status=audio_status,
            )
            self.performance_mode.set_automation_armed(
                self._performance_automation_armed,
                self.automation.running,
            )
            live_receiver = self.osc_receiver.snapshot()
            if (
                self.performance_control.source_id == "sonic_pi"
                and self.performance_control.transport_running
                and live_receiver.get("status") == "LIVE"
            ):
                self._activate_armed_performance_automation()
                self.performance_mode.mark_live(
                    "existing Sonic Pi transport",
                    self.osc_receiver.snapshot().get("active_session", ""),
                )
        except Exception as exc:
            errors.append(str(exc))
            self.performance_mode.mark_degraded(
                "performance mode startup", "; ".join(errors)
            )
            # A partial startup is recoverable. Keep the mode armed if the OSC
            # receiver is available; Stop Performance Mode owns the cleanup path.
            self.performance_mode.snapshot_state.osc_owned = osc_owned
            self.performance_mode.snapshot_state.audio_owned = audio_owned
            self.performance_mode.snapshot_state.audio_status = audio_status

        snapshot = self.performance_mode.snapshot()
        self.events.publish("performance.mode.changed", state=snapshot)
        return snapshot

    def _activate_armed_performance_automation(self) -> bool:
        if not self.performance_mode.enabled or not self._performance_automation_armed:
            return False
        if self.automation.running:
            self._performance_automation_armed = False
            self._performance_automation_owned = False
            self.performance_mode.set_automation_armed(False, True)
            return True
        settings = self._performance_automation_settings or AutomationSettings(
            performance_style="generative",
            musical_sync="phrase",
        )
        try:
            self.start_automation(
                collection_id=None,
                settings=settings,
                duration_seconds=self._performance_automation_duration,
            )
        except (TypeError, ValueError, RuntimeError) as exc:
            self.performance_mode.mark_degraded(
                "AUTO PERF could not start",
                str(exc),
            )
            self.performance_mode.set_automation_armed(False, False)
            self._performance_automation_armed = False
            return False
        self._performance_automation_armed = False
        self._performance_automation_owned = True
        self.performance_mode.set_automation_armed(False, True)
        self.events.publish("performance.mode.automation_started")
        return True

    def _automation_musical_context(
        self,
        sources: dict[str, float] | None = None,
    ) -> tuple[float, float]:
        values = self._modulation_sources() if sources is None else sources
        energy = max(
            float(values.get("macro.energy", 0.0)),
            float(values.get("audio.rms", 0.0)),
            float(values.get("audio.peak", 0.0)) * 0.85,
            float(values.get("audio.low", 0.0)) * 0.80,
            float(values.get("audio.onset", 0.0)) * 0.70,
        )
        cutoff = max(
            float(values.get("macro.cutoff", 0.0)),
            float(values.get("audio.high", 0.0)),
        )
        return max(0.0, min(1.0, energy)), max(0.0, min(1.0, cutoff))

    def _handle_performance_mode_event(self, event: ControlEvent) -> None:
        if event.source != "sonic_pi":
            return
        mode_active = self.performance_mode.enabled
        if not mode_active and not self.automation.running:
            return

        snapshot = self.osc_receiver.snapshot()
        session_id = event.session_id or str(snapshot.get("active_session", ""))
        if mode_active:
            self.performance_mode.note_event(event.kind, session_id)

        sources = self._modulation_sources()
        energy, cutoff = self._automation_musical_context(sources)
        self.automation.set_performance_context(
            energy=energy,
            cutoff=cutoff,
            intensity=float(self.performance_control.intensity),
            bar_index=int(self.performance_control.bar_index),
            macro_values=self.performance_macro_values(),
        )

        if mode_active and event.kind in {"transport.start", "clock.bar"}:
            self.performance_mode.mark_live(event.kind, session_id)
            self._activate_armed_performance_automation()

        # A manually started AUTO PERF session can also subscribe to
        # SONATA cues; only the one-button mode owns receiver/audio lifecycle.
        if self.automation.running:
            if event.kind == "scene.select":
                self.automation.on_musical_event(
                    "scene",
                    scene_id=str(event.payload.get("scene_id", "")),
                    intensity=float(
                        event.payload.get(
                            "intensity",
                            self.performance_control.intensity,
                        )
                    ),
                    energy=energy,
                    cutoff=cutoff,
                    bar_index=int(
                        event.payload.get(
                            "bar_index",
                            self.performance_control.bar_index,
                        )
                    ),
                )
            elif event.kind == "clock.bar":
                self.automation.on_musical_event(
                    "bar",
                    intensity=float(self.performance_control.intensity),
                    energy=energy,
                    cutoff=cutoff,
                    bar_index=int(self.performance_control.bar_index),
                )
            elif event.kind == "cue.trigger":
                cue = str(event.payload.get("name", "")).lower()
                if cue == "phrase" or cue.startswith("phrase_"):
                    self.automation.on_musical_event(
                        "phrase",
                        intensity=float(self.performance_control.intensity),
                        energy=energy,
                        cutoff=cutoff,
                        bar_index=int(self.performance_control.bar_index),
                    )

        if mode_active:
            if event.kind == "transport.stop":
                if (
                    self.performance_mode.plan.stop_automation_on_patch_stop
                    and self._performance_automation_owned
                ):
                    self.stop_automation()
                # Keep the show armed for a SONATA restart. The next
                # transport/start or clock/bar event starts a fresh AUTO pass.
                self._performance_automation_armed = bool(
                    self.performance_mode.plan.start_automation
                )
                self.performance_mode.set_automation_armed(
                    self._performance_automation_armed,
                    self.automation.running,
                )
                self.performance_mode.mark_waiting("Sonic Pi transport stopped")
            elif event.kind in {"scene.select", "clock.bar", "cue.trigger"}:
                self.performance_mode.set_automation_armed(
                    self._performance_automation_armed,
                    self.automation.running,
                )

    def stop_performance_mode(self) -> dict[str, Any]:
        """Stop only services owned by the mode and restore modulation baselines."""
        if not self.performance_mode.enabled:
            return self.performance_mode.snapshot()
        previous = self.performance_mode.stop()
        self._performance_automation_armed = False
        self._performance_automation_settings = None
        self._performance_automation_duration = None
        if self._performance_automation_owned and self.automation.running:
            self.stop_automation()
        self._performance_automation_owned = False
        if previous.audio_owned:
            self.stop_audio_capture()
        if previous.osc_owned:
            self.stop_osc_receiver()
        self.transport.stop()
        self._external_clock_bar_at = None
        self.performance_control.reset()
        if previous.audio_owned:
            self._audio_sources.clear()
            self._latest_audio_frame = None
            self._audio_last_received_at = 0.0
        if self.performance_mode.plan.install_default_mappings:
            set_default_routing_enabled(
                self.modulation,
                self.modulator_bank,
                self.composition.layers,
                False,
            )
        # Disabled AUTO routes/modifiers release to their stored baselines on
        # this tick. User-authored routes and layer modifiers remain untouched.
        self.apply_modulation()
        self.events.publish(
            "performance.mode.changed", state=self.performance_mode.snapshot()
        )
        return self.performance_mode.snapshot()

    def performance_mode_snapshot(self) -> dict[str, Any]:
        return self.performance_mode.snapshot()

    def _bind_music_intelligence(self) -> None:
        """Bind the score mapper to the active Composition-owned VisualScore."""
        self.music_intelligence = MusicIntelligenceEngine(self.composition.visual_score)

    @staticmethod
    def _visual_score_input_priority(
        kind: str,
        record: MusicEvent | AudioObservation,
    ) -> int:
        """Protect authored and performer intent from high-rate observation pressure."""
        source_class = str(record.source_class)
        priorities = {
            "performer": 5,
            "performer_action": 5,
            "authored": 4,
            "authored_fact": 4,
            "imported_structured": 3,
            "imported_structured_fact": 3,
            "offline_analysis_hypothesis": 2,
            "offline_inferred_hypothesis": 2,
            "live_audio_observation": 1,
        }
        priority = priorities.get(source_class, 2)
        return min(priority, 1) if kind == "audio_observation" and source_class == "live_audio_observation" else priority

    def _enqueue_visual_score_input(
        self,
        kind: str,
        record: MusicEvent | AudioObservation,
        *,
        now_monotonic: float | None = None,
    ) -> bool:
        """Queue worker-thread score input without touching Composition or VisualScore.

        The fixed-size FIFO uses source priority only when capacity is exhausted:
        lower-priority live audio is discarded before authored/performer events,
        while equal-priority input remains FIFO and the oldest record is replaced.
        """
        selected_kind = str(kind).strip()
        if selected_kind == "music_event":
            if not isinstance(record, MusicEvent):
                raise TypeError("Music score ingress requires a MusicEvent.")
            staged: MusicEvent | AudioObservation = MusicEvent.from_dict(record.to_dict())
            record_id = staged.event_id
        elif selected_kind == "audio_observation":
            if not isinstance(record, AudioObservation):
                raise TypeError("Audio score ingress requires an AudioObservation.")
            staged = AudioObservation.from_dict(record.to_dict())
            record_id = staged.observation_id
        else:
            raise ValueError("Visual score input kind must be music_event or audio_observation.")

        if now_monotonic is not None:
            timestamp = float(now_monotonic)
            if not math.isfinite(timestamp) or timestamp < 0.0:
                raise ValueError("Visual score ingress timestamp must be finite and non-negative.")
            now_monotonic = timestamp

        key = (selected_kind, record_id)
        incoming_priority = self._visual_score_input_priority(selected_kind, staged)
        dropped = False
        queue_limit = MAX_PENDING_VISUAL_SCORE_INPUTS

        with self._visual_input_lock:
            queue = self._pending_visual_score_inputs
            if len(queue) >= queue_limit:
                priorities = [
                    self._visual_score_input_priority(existing_kind, existing_record)
                    for existing_kind, existing_record in queue
                ]
                lowest_priority = min(priorities)
                if incoming_priority < lowest_priority:
                    dropped = True
                else:
                    # Remove the oldest record at the lowest priority. This
                    # preserves FIFO order among every item that remains.
                    remove_index = priorities.index(lowest_priority)
                    existing_kind, existing_record = queue[remove_index]
                    del queue[remove_index]
                    existing_id = (
                        existing_record.event_id
                        if existing_kind == "music_event"
                        else existing_record.observation_id
                    )
                    self._visual_score_input_times.pop((existing_kind, existing_id), None)
                    dropped = True
                    queue.append((selected_kind, staged))
                    self._visual_score_input_times[key] = now_monotonic
            else:
                queue.append((selected_kind, staged))
                self._visual_score_input_times[key] = now_monotonic

            if dropped:
                self._dropped_visual_score_inputs = (
                    getattr(self, "_dropped_visual_score_inputs", 0) + 1
                )
                self._total_dropped_visual_score_inputs = (
                    getattr(self, "_total_dropped_visual_score_inputs", 0) + 1
                )
                dropped_count = self._dropped_visual_score_inputs
                dropped_total = self._total_dropped_visual_score_inputs
                queue_depth = len(queue)
            else:
                dropped_count = 0
                dropped_total = getattr(self, "_total_dropped_visual_score_inputs", 0)
                queue_depth = len(queue)

        if dropped:
            self.events.publish(
                "visual.score.input_overflow",
                dropped_count=dropped_count,
                dropped_total=dropped_total,
                queue_depth=queue_depth,
                queue_limit=queue_limit,
                incoming_kind=selected_kind,
                incoming_source_class=staged.source_class,
            )
        return not (dropped and incoming_priority < lowest_priority if 'lowest_priority' in locals() else False)

    def visual_score_input_status(self) -> dict[str, int]:
        with self._visual_input_lock:
            pending = len(self._pending_visual_score_inputs)
            dropped_total = getattr(self, "_total_dropped_visual_score_inputs", 0)
        return {
            "pending": pending,
            "dropped_total": dropped_total,
            "queue_limit": MAX_PENDING_VISUAL_SCORE_INPUTS,
        }

    def drain_pending_visual_score_inputs(self, max_items: int = 64) -> int:
        """Apply a bounded batch on the Application-owning thread."""
        if get_ident() != self._visual_input_thread_id:
            raise RuntimeError("Visual score ingress must be drained on the application thread.")
        if isinstance(max_items, bool) or not isinstance(max_items, int) or max_items < 1:
            raise ValueError("Visual score drain limit must be a positive integer.")

        staged: list[tuple[str, MusicEvent | AudioObservation, float | None]] = []
        with self._visual_input_lock:
            while self._pending_visual_score_inputs and len(staged) < min(max_items, 256):
                kind, record = self._pending_visual_score_inputs.popleft()
                record_id = record.event_id if kind == "music_event" else record.observation_id
                timestamp = self._visual_score_input_times.pop((kind, record_id), None)
                staged.append((kind, record, timestamp))

        for kind, record, timestamp in staged:
            try:
                if kind == "music_event":
                    self.submit_music_event(record, now_monotonic=timestamp)
                else:
                    self.submit_audio_observation(record, now_monotonic=timestamp)
            except (KeyError, RuntimeError, TypeError, ValueError) as exc:
                _LOG.warning("Queued visual score input %s was rejected: %s", kind, exc)
                self.events.publish(
                    "visual.score.input_rejected",
                    input_kind=kind,
                    source_record_id=(
                        record.event_id if kind == "music_event" else record.observation_id
                    ),
                    message=str(exc),
                )
        return len(staged)

    def _clear_pending_visual_score_inputs(self) -> int:
        """Discard ingress from the previous composition during reset or project load."""
        with self._visual_input_lock:
            count = len(self._pending_visual_score_inputs)
            self._pending_visual_score_inputs.clear()
            self._visual_score_input_times.clear()
        if count:
            self.events.publish("visual.score.input_queue_cleared", dropped_count=count)
        return count

    def update_music_mapping_rule(self, rule: MappingRule) -> MappingRule:
        updated = self.music_intelligence.score.update_mapping_rule(rule)
        self.events.publish(
            "visual.score.updated",
            action="mapping_updated",
            mapping_id=updated.mapping_id,
            revision=updated.revision,
        )
        return updated

    def remove_music_mapping_rule(self, mapping_id: str) -> bool:
        removed = self.music_intelligence.score.remove_mapping_rule(mapping_id)
        if removed:
            self.events.publish(
                "visual.score.updated",
                action="mapping_removed",
                mapping_id=mapping_id,
            )
        return removed

    def add_music_mapping_rule(self, rule: MappingRule) -> str:
        self.music_intelligence.score.add_mapping_rule(rule)
        self.events.publish(
            "visual.score.updated",
            action="mapping_added",
            mapping_id=rule.mapping_id,
        )
        return rule.mapping_id

    def submit_sonata_music_event(
        self,
        event_type: str,
        *,
        bar: int,
        beat: float,
        beats_per_bar: int = 4,
        source_id: str = "sonata",
        source_entity_id: str = "",
        sequence: int | None = None,
        duration_beats: float | None = None,
        confidence: float = 1.0,
        payload: dict[str, object] | None = None,
        provenance: dict[str, object] | None = None,
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        """Ingest an authored SONATA/transport fact at its original musical position."""
        event = MusicEvent(
            source_id=source_id,
            source_class="authored",
            event_type=event_type,
            clock_domain="authored_music_bar_beat",
            musical_position={
                "bar": bar,
                "beat": beat,
                "beats_per_bar": beats_per_bar,
            },
            duration_beats=duration_beats,
            source_entity_id=source_entity_id,
            sequence=sequence,
            confidence=confidence,
            accepted=True,
            payload=dict(payload or {}),
            provenance={
                **dict(provenance or {}),
                "adapter": "application.submit_sonata_music_event",
            },
        )
        return self.submit_music_event(event, now_monotonic=now_monotonic)

    def submit_music_event(
        self,
        event: MusicEvent | dict[str, object],
        *,
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        """Map a structured fact or accepted hypothesis without inventing audio semantics."""
        if get_ident() != self._visual_input_thread_id:
            item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
            self._enqueue_visual_score_input(
                "music_event",
                item,
                now_monotonic=now_monotonic,
            )
            return []
        cues = self.music_intelligence.process_music_event(
            event,
            now_monotonic=now_monotonic,
        )
        for cue in cues:
            if cue.time_basis == "authored_music":
                position = cue.musical_position or {}
                bar = int(position["bar"])
                raw_beat = float(position["beat"])
                timeline_beat = int(raw_beat) + (1 if raw_beat > int(raw_beat) else 0)
                self.add_performance_timeline_event(
                    PerformanceTimelineEvent(
                        bar=bar,
                        beat=timeline_beat,
                        event_type="visual_cue",
                        label=f"{cue.action.upper()} · {cue.intent or cue.target_id}"[:80],
                        payload={
                            "cue_id": cue.cue_id,
                            "score_id": self.composition.visual_score.score_id,
                        },
                    )
                )
            else:
                success, message = self._execute_visual_cue(cue)
                self.events.publish(
                    "visual.cue.executed",
                    cue=cue.to_dict(),
                    success=success,
                    message=message,
                )
        self.events.publish(
            "visual.score.updated",
            action="music_event_mapped",
            source_record_id=(cues[0].source_record_id if cues else ""),
            cue_ids=[item.cue_id for item in cues],
        )
        return cues

    def submit_audio_observation(
        self,
        observation: AudioObservation | dict[str, object],
        *,
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        """Map fresh audio observations on their source callback; no second clock is created."""
        if get_ident() != self._visual_input_thread_id:
            item = (
                observation
                if isinstance(observation, AudioObservation)
                else AudioObservation.from_dict(observation)
            )
            self._enqueue_visual_score_input(
                "audio_observation",
                item,
                now_monotonic=now_monotonic,
            )
            return []
        cues = self.music_intelligence.process_audio_observation(
            observation,
            now_monotonic=now_monotonic,
        )
        for cue in cues:
            # Audio cues are applied synchronously at the observation callback.
            # The engine enforces update rate, confidence, freshness and bounds.
            success, message = self._execute_visual_cue(cue)
            self.events.publish(
                "visual.cue.executed",
                cue=cue.to_dict(),
                success=success,
                message=message,
            )
        return cues

    def submit_audio_feature_snapshot(
        self,
        features: dict[str, object],
        *,
        source_id: str = "system_loopback",
        timestamp_monotonic: float | None = None,
        sequence: int | str | None = None,
        normalized_values: dict[str, float] | None = None,
        units: dict[str, str] | None = None,
        confidences: dict[str, float] | None = None,
        window_seconds: float = 0.05,
        hop_seconds: float = 0.025,
    ) -> list[VisualCue]:
        """Adapt one existing audio-analyser callback into bounded feature observations."""
        if not isinstance(features, dict):
            raise TypeError("Audio feature snapshot must be an object.")
        if len(features) > 12:
            raise ValueError("Audio feature snapshots are limited to 12 feature values.")
        stamp = time.monotonic() if timestamp_monotonic is None else float(timestamp_monotonic)
        source = str(source_id).strip()
        if not source:
            raise ValueError("Audio feature snapshot source ID cannot be empty.")
        selected_sequence = str(sequence) if sequence is not None else uuid4().hex
        normalized = dict(normalized_values or {})
        selected_units = dict(units or {})
        selected_confidences = dict(confidences or {})
        cues: list[VisualCue] = []
        for feature, raw_value in sorted(features.items()):
            selected_feature = str(feature).strip()
            record_material = f"{source}|{selected_sequence}|{selected_feature}"
            observation_id = (
                f"{source[:32]}:{hashlib.sha256(record_material.encode('utf-8')).hexdigest()[:48]}"
            )
            observation = AudioObservation(
                observation_id=observation_id,
                source_id=source,
                source_class="live_audio_observation",
                feature=selected_feature,
                clock_domain="performance_monotonic",
                timestamp_monotonic=stamp,
                window_seconds=window_seconds,
                hop_seconds=hop_seconds,
                value=float(raw_value),
                units=str(selected_units.get(selected_feature, "normalized")),
                normalized_value=normalized.get(selected_feature),
                confidence=float(selected_confidences.get(selected_feature, 1.0)),
                accepted=True,
                provenance={
                    "adapter": "application.submit_audio_feature_snapshot",
                    "sequence": selected_sequence,
                },
            )
            cues.extend(
                self.submit_audio_observation(
                    observation,
                    now_monotonic=stamp,
                )
            )
        return cues

    def accept_music_hypothesis(
        self,
        event_id: str,
        *,
        reviewer: str = "operator",
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        cues = self.music_intelligence.accept_music_hypothesis(
            event_id,
            reviewer=reviewer,
            now_monotonic=now_monotonic,
        )
        for cue in cues:
            if cue.time_basis == "authored_music":
                position = cue.musical_position or {}
                raw_beat = float(position["beat"])
                timeline_beat = int(raw_beat) + (1 if raw_beat > int(raw_beat) else 0)
                self.add_performance_timeline_event(
                    PerformanceTimelineEvent(
                        bar=int(position["bar"]),
                        beat=timeline_beat,
                        event_type="visual_cue",
                        label=f"ACCEPTED · {cue.intent or cue.target_id}"[:80],
                        payload={
                            "cue_id": cue.cue_id,
                            "score_id": self.composition.visual_score.score_id,
                        },
                    )
                )
            else:
                success, message = self._execute_visual_cue(cue)
                self.events.publish(
                    "visual.cue.executed",
                    cue=cue.to_dict(),
                    success=success,
                    message=message,
                )
        return cues

    def accept_audio_hypothesis(
        self,
        observation_id: str,
        *,
        reviewer: str = "operator",
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        """Accept an inferred observation explicitly, preserving its inferred source class."""
        cues = self.music_intelligence.accept_audio_hypothesis(
            observation_id,
            reviewer=reviewer,
            now_monotonic=now_monotonic,
        )
        for cue in cues:
            success, message = self._execute_visual_cue(cue)
            self.events.publish(
                "visual.cue.executed",
                cue=cue.to_dict(),
                success=success,
                message=message,
            )
        self.events.publish(
            "visual.score.updated",
            action="audio_hypothesis_accepted",
            source_record_id=observation_id,
            cue_ids=[cue.cue_id for cue in cues],
        )
        return cues

    def reject_audio_hypothesis(
        self,
        observation_id: str,
        *,
        reviewer: str = "operator",
    ) -> bool:
        rejected = self.music_intelligence.reject_audio_hypothesis(
            observation_id,
            reviewer=reviewer,
        )
        if rejected:
            self.events.publish(
                "visual.score.updated",
                action="audio_hypothesis_rejected",
                record_id=observation_id,
            )
        return rejected

    def reject_music_hypothesis(
        self,
        event_id: str,
        *,
        reviewer: str = "operator",
    ) -> bool:
        rejected = self.music_intelligence.reject_music_hypothesis(
            event_id,
            reviewer=reviewer,
        )
        if rejected:
            self.events.publish(
                "visual.score.updated",
                action="music_hypothesis_rejected",
                record_id=event_id,
            )
        return rejected

    def _execute_visual_cue(self, cue: VisualCue) -> tuple[bool, str]:
        """Commit a mapped visual action through existing layer and runtime boundaries."""
        cue.normalize()
        if cue.action == "hold":
            return True, "intentional visual hold"
        if cue.action == "pattern_audition":
            if cue.target_type != "visual_pattern":
                return False, "pattern_audition requires a visual_pattern target"
            if cue.time_basis != "authored_music" or cue.musical_position is None:
                return False, "pattern_audition requires authored musical bar/beat time"
            object_ids = list(cue.target_object_ids)
            if not object_ids:
                return False, "pattern_audition requires explicit target visual objects"
            position = cue.musical_position or {}
            beats_per_bar = int(position.get("beats_per_bar", 4))
            start_bar = int(position["bar"])
            start_beat = int(position["beat"])
            if float(position["beat"]) > int(position["beat"]):
                start_beat += 1
            if start_beat < beats_per_bar:
                start_beat += 1
            else:
                start_bar += 1
                start_beat = 1
            scheduled = []
            for object_id in object_ids:
                plan = build_visual_pattern_audition(
                    self.composition,
                    cue.target_id,
                    object_id,
                    start_bar=start_bar,
                    start_beat=start_beat,
                    beats_per_bar=beats_per_bar,
                )
                scheduled.extend(plan.events)
            event_ids = self.add_performance_timeline_events(scheduled)
            return True, f"pattern audition scheduled ({len(event_ids)} cue(s))"

        if cue.action == "motif_return":
            if cue.target_type != "visual_motif":
                return False, "motif_return requires a visual_motif target"
            object_ids = list(cue.target_object_ids)
            if not object_ids:
                return False, "motif_return requires explicit target visual objects"
            for object_id in object_ids:
                receipt = VisualOperationEngine(self.composition).motif_return(
                    [object_id],
                    cue.target_id,
                    pattern_id=str(cue.payload.get("pattern_id", "")) or None,
                    seed_salt=int(cue.seed or 0),
                )
                self.on_visual_operation_committed(receipt)
            return True, f"motif return committed for {len(object_ids)} object(s)"

        if cue.target_type != "visual_object":
            return False, f"mapped target type {cue.target_type!r} is not executable"
        object_ids = list(cue.target_object_ids) or [cue.target_id]
        if len(object_ids) != 1:
            return False, "live layer actions require exactly one target visual object"
        visual_object = self.composition.get_visual_object(object_ids[0])
        if visual_object is None:
            return False, f"target visual object no longer exists: {object_ids[0]}"
        layer = self.composition.get_layer(visual_object.layer_id)
        if layer is None:
            return False, "target layer no longer exists"
        if layer.locked:
            return False, "target layer is locked"
        now = time.monotonic()
        manual_override_active = now < float(
            self.automation._manual_layer_until.get(layer.id, 0.0)
        )
        performer_cue = cue.source_class == "performer"
        if manual_override_active and not performer_cue:
            return False, "target layer is under performer manual override"

        payload = cue.payload
        if cue.action == "reveal":
            changes = {"visible": True}
        elif cue.action == "conceal":
            changes = {"visible": False}
        elif cue.action == "fade":
            value = cue.value
            if value is None:
                value = payload.get("opacity", layer.opacity)
            opacity = float(value)
            if not math.isfinite(opacity):
                return False, "mapped opacity must be finite"
            changes = {"opacity": max(0.0, min(1.0, opacity))}
        elif cue.action == "move":
            position = payload.get("position")
            if not isinstance(position, (list, tuple)) or len(position) != 2:
                position = tuple(layer.position)
            coordinates = [float(value) for value in position]
            axis = str(payload.get("axis", "")).strip().lower()
            if cue.value is not None and axis in {"x", "y"}:
                coordinates[0 if axis == "x" else 1] = float(cue.value)
            if len(coordinates) != 2 or not all(
                math.isfinite(value) and -4.0 <= value <= 4.0
                for value in coordinates
            ):
                return False, "mapped move coordinates are outside [-4, 4]"
            changes = {"position": tuple(coordinates)}
        elif cue.action == "rotate":
            rotation = float(cue.value if cue.value is not None else payload.get("rotation", 0.0))
            if not math.isfinite(rotation) or not -3600.0 <= rotation <= 3600.0:
                return False, "mapped rotation is outside its safety bound"
            changes = {"rotation": rotation}
        elif cue.action == "macro_set":
            return False, "macro_set has no registered safe target adapter yet"
        elif cue.action == "scene_select":
            return False, "scene_select has no registered cue adapter yet"
        elif cue.action == "visual_intent":
            self.events.publish("visual.intent.received", cue=cue.to_dict())
            return True, "visual intent recorded for inspection"
        else:
            return False, f"unsupported mapped action: {cue.action}"

        try:
            self.visual_mutation_adapter.apply_changes(
                layer.id,
                changes,
                source="music_mapping",
                respect_lock=True,
            )
        except (AttributeError, PermissionError, TypeError, ValueError) as exc:
            return False, str(exc)
        if performer_cue:
            self.notify_layer_manual_override(layer.id)
        return True, f"{cue.action} applied to {layer.id}"

    def add_performance_timeline_event(
        self,
        event: PerformanceTimelineEvent | dict[str, object],
    ) -> str:
        event_id = self.performance_timeline.add_event(event)
        self.events.publish(
            "performance.timeline.updated",
            action="added",
            event_id=event_id,
        )
        return event_id

    def add_performance_timeline_events(
        self,
        events: list[PerformanceTimelineEvent | dict[str, object]],
    ) -> list[str]:
        """Atomically add a related set of authored visual-score events."""
        event_ids = self.performance_timeline.add_events_atomic(events)
        self.events.publish(
            "performance.timeline.updated",
            action="audition_added",
            event_ids=event_ids,
        )
        return event_ids

    def cancel_visual_pattern_audition(self, audition_id: str) -> dict[str, int]:
        """Cancel future cues and safely restore layers changed only by this audition.

        Restoration is conditional: locked layers and layers whose current values
        no longer match the audition's last applied values are left untouched.
        This protects later operator edits from being overwritten by cancellation.
        """
        selected_id = str(audition_id).strip()
        if not selected_id or len(selected_id) > 128:
            raise ValueError("Visual audition ID must contain 1–128 characters.")

        removed = 0
        for timeline_event in self.performance_timeline.list_events():
            if timeline_event.event_type != "visual_event":
                continue
            raw = timeline_event.payload.get("event", {})
            event_payload = raw.get("payload", {}) if isinstance(raw, dict) else {}
            if (
                isinstance(event_payload, dict)
                and str(event_payload.get("audition_id", "")) == selected_id
            ):
                removed += int(
                    self.performance_timeline.remove_event(timeline_event.event_id)
                )

        auditions = self.composition.metadata.get("visual_auditions", {})
        record = auditions.pop(selected_id, {}) if isinstance(auditions, dict) else {}
        targets = record.get("targets", {}) if isinstance(record, dict) else {}
        restored = 0
        skipped = 0
        if isinstance(targets, dict):
            for object_id, state in targets.items():
                if not isinstance(state, dict):
                    skipped += 1
                    continue
                visual_object = self.composition.get_visual_object(str(object_id))
                layer = (
                    self.composition.get_layer(visual_object.layer_id)
                    if visual_object is not None
                    else None
                )
                baseline = state.get("baseline", {})
                expected = state.get("expected", {})
                if (
                    layer is None
                    or layer.locked
                    or not isinstance(baseline, dict)
                    or not isinstance(expected, dict)
                    or not expected
                    or not self._visual_audition_values_match(layer, expected)
                ):
                    skipped += 1
                    continue
                try:
                    self.layer_manager.update_layer(
                        layer.id,
                        operation="visual_audition_restore",
                        **baseline,
                    )
                except (AttributeError, PermissionError, TypeError, ValueError):
                    skipped += 1
                else:
                    restored += 1

        if isinstance(auditions, dict) and not auditions:
            self.composition.metadata.pop("visual_auditions", None)
        self.events.publish(
            "performance.timeline.updated",
            action="audition_cancelled",
            audition_id=selected_id,
            removed_events=removed,
            restored_layers=restored,
            skipped_layers=skipped,
        )
        return {
            "removed_events": removed,
            "restored_layers": restored,
            "skipped_layers": skipped,
        }

    @staticmethod
    def _visual_audition_values_match(layer: Layer, expected: dict[str, object]) -> bool:
        for field_name, raw_expected in expected.items():
            if field_name not in {"position", "rotation", "opacity", "visible"}:
                return False
            current = getattr(layer, field_name)
            target = (
                tuple(raw_expected)
                if field_name == "position" and isinstance(raw_expected, list)
                else raw_expected
            )
            if isinstance(current, float) and isinstance(target, (int, float)):
                if not math.isclose(current, float(target), rel_tol=1e-7, abs_tol=1e-7):
                    return False
            elif current != target:
                return False
        return True

    def update_performance_timeline_event(
        self,
        event_id: str,
        changes: PerformanceTimelineEvent | dict[str, object],
    ) -> None:
        self.performance_timeline.update_event(event_id, changes)
        self.events.publish(
            "performance.timeline.updated",
            action="updated",
            event_id=event_id,
        )

    def remove_performance_timeline_event(self, event_id: str) -> bool:
        removed = self.performance_timeline.remove_event(event_id)
        if removed:
            self.events.publish(
                "performance.timeline.updated",
                action="removed",
                event_id=event_id,
            )
        return removed

    def arm_performance_timeline(self) -> None:
        external_running = (
            self.performance_control.source_id == "sonic_pi"
            and self.performance_control.transport_running
            and not self.performance_control.transport_paused
        )
        internal_running = self.transport.running and not self.transport.paused
        position_known = internal_running or (
            external_running and self._external_clock_bar_at is not None
        )
        if external_running and self._external_clock_bar_at is not None:
            bar, beat = self._external_timeline_position()
        elif internal_running:
            bar, beat = self.transport.bar_index, self.transport.beat_index + 1
        else:
            bar, beat = 1, 1
        self.performance_timeline.arm(
            current_bar=bar,
            current_beat=beat,
            transport_running=position_known,
        )
        self.events.publish(
            "performance.timeline.armed",
            bar=bar,
            beat=beat,
            waiting_for_transport=not position_known,
        )

    def disarm_performance_timeline(self) -> None:
        self.performance_timeline.disarm()
        self.events.publish("performance.timeline.disarmed")

    def reset_performance_timeline_playback(self) -> None:
        self.performance_timeline.reset_playback()
        self.events.publish("performance.timeline.rewound")

    def _tick_performance_timeline(
        self,
        bar: int,
        beat: int,
        beats_per_bar: int,
    ) -> None:
        due = self.performance_timeline.tick(bar, beat, beats_per_bar)
        for event in due:
            try:
                success, message = self._execute_performance_timeline_event(event)
            except (OSError, TypeError, ValueError, KeyError, RuntimeError) as exc:
                _LOG.warning(
                    "Timeline event %s (%s) failed: %s",
                    event.event_id,
                    event.event_type,
                    exc,
                )
                success, message = False, str(exc)
            self.performance_timeline.record_result(event, success, message)
            self.events.publish(
                "performance.timeline.event",
                event=event.to_dict(),
                success=success,
                message=message,
                bar=bar,
                beat=beat,
            )

    def _external_timeline_position(self, now: float | None = None) -> tuple[int, int]:
        stamp = time.monotonic() if now is None else float(now)
        beats_per_bar = max(1, min(16, int(self.performance_control.beats_per_bar)))
        bpm = max(20.0, min(300.0, float(self.performance_control.bpm)))
        beat_duration = 60.0 / bpm
        elapsed = max(0.0, stamp - float(self._external_clock_bar_at or stamp))
        beat_offset = int(elapsed / beat_duration)
        bar = self._timeline_external_anchor_bar + beat_offset // beats_per_bar
        beat = beat_offset % beats_per_bar + 1
        return max(1, bar), beat

    def _tick_external_performance_timeline(self, now: float | None = None) -> None:
        if not self.performance_timeline.armed:
            return
        control = self.performance_control
        if (
            control.source_id != "sonic_pi"
            or not control.transport_running
            or control.transport_paused
            or self._external_clock_bar_at is None
        ):
            return
        stamp = time.monotonic() if now is None else float(now)
        beats_per_bar = max(1, min(16, int(control.beats_per_bar)))
        bpm = max(20.0, min(300.0, float(control.bpm)))
        bar_seconds = (60.0 / bpm) * beats_per_bar
        if stamp - self._external_clock_bar_at > max(1.0, bar_seconds * 1.5):
            return
        bar, beat = self._external_timeline_position(stamp)
        self._tick_performance_timeline(bar, beat, beats_per_bar)

    def _apply_performance_timeline_palette(self, palette_name: str) -> bool:
        palette = palette_look(palette_name)
        self.active_palette = palette_name
        for layer in self.composition.layers:
            if (
                layer.locked
                or layer.source_type != "generator"
                or not layer.generator_type
            ):
                continue
            values = dict(layer.generator_settings)
            for key in ("primary_color", "secondary_color", "background_color"):
                if key in values and key in palette:
                    values[key] = palette[key]
            try:
                self.visual_mutation_adapter.apply_changes(
                    layer.id,
                    {
                        "generator_settings": normalize_settings(
                            layer.generator_type, values
                        )
                    },
                    source="timeline_palette",
                    respect_lock=True,
                )
            except (AttributeError, PermissionError, TypeError, ValueError) as exc:
                _LOG.debug("Palette mutation skipped for %s: %s", layer.id, exc)
        self.events.publish(
            "performance.palette.changed",
            palette=palette_name,
        )
        return True

    def _execute_visual_timeline_event(
        self, event: PerformanceTimelineEvent
    ) -> tuple[bool, str]:
        raw = event.payload.get("event", {})
        visual_event = VisualEvent.from_dict(raw)
        if visual_event.object_id:
            target = self.composition.get_visual_object(visual_event.object_id)
            if target is None:
                return False, "target visual object no longer exists"
            layer = self.composition.get_layer(target.layer_id)
            if layer is None:
                return False, "target layer no longer exists"
            if layer.locked:
                return False, "target layer is locked"
        else:
            return False, "visual event requires an explicit object target"

        payload = visual_event.payload
        if visual_event.event_type in {"hold", "freeze"}:
            # A hold is an authored stillness cue. It deliberately performs no
            # renderer freeze until a layer-local freeze contract exists.
            return True, f"HOLD · intentional no-op for {target.layer_id}"
        if visual_event.event_type == "reveal":
            changes = {"visible": True}
        elif visual_event.event_type == "conceal":
            changes = {"visible": False}
        elif visual_event.event_type == "fade":
            opacity = float(payload.get("opacity", 0.0))
            if not math.isfinite(opacity):
                return False, "fade opacity must be finite"
            changes = {"opacity": max(0.0, min(1.0, opacity))}
        elif visual_event.event_type == "move":
            position = payload.get("position")
            if (
                not isinstance(position, (list, tuple))
                or len(position) != 2
            ):
                return False, "move event requires a two-value position"
            coordinates = tuple(float(value) for value in position)
            if not all(math.isfinite(value) for value in coordinates):
                return False, "move coordinates must be finite"
            changes = {"position": coordinates}
        elif visual_event.event_type == "rotate":
            rotation = float(payload.get("rotation", 0.0))
            if not math.isfinite(rotation):
                return False, "rotation must be finite"
            changes = {"rotation": rotation}
        else:
            return False, f"event type {visual_event.event_type!r} is not yet executable"
        try:
            updated = self.layer_manager.update_layer(
                target.layer_id,
                operation="transform",
                **changes,
            )
        except (AttributeError, PermissionError, TypeError, ValueError) as exc:
            return False, str(exc)

        audition_id = str(payload.get("audition_id", "")).strip()
        if audition_id:
            auditions = self.composition.metadata.setdefault("visual_auditions", {})
            if not isinstance(auditions, dict):
                auditions = {}
                self.composition.metadata["visual_auditions"] = auditions
            record = auditions.setdefault(
                audition_id,
                {
                    "pattern_id": str(payload.get("pattern_id", "")),
                    "targets": {},
                },
            )
            if not isinstance(record, dict):
                record = {"pattern_id": str(payload.get("pattern_id", "")), "targets": {}}
                auditions[audition_id] = record
            targets = record.setdefault("targets", {})
            if not isinstance(targets, dict):
                targets = {}
                record["targets"] = targets
            state = targets.setdefault(
                target.object_id,
                {"layer_id": target.layer_id, "baseline": {}, "expected": {}},
            )
            if not isinstance(state, dict):
                state = {"layer_id": target.layer_id, "baseline": {}, "expected": {}}
                targets[target.object_id] = state
            baseline = state.setdefault("baseline", {})
            expected = state.setdefault("expected", {})
            for field_name in changes:
                if field_name not in baseline:
                    current_value = getattr(layer, field_name)
                    baseline[field_name] = (
                        list(current_value)
                        if isinstance(current_value, tuple)
                        else current_value
                    )
                updated_value = getattr(updated, field_name)
                expected[field_name] = (
                    list(updated_value)
                    if isinstance(updated_value, tuple)
                    else updated_value
                )
        return True, f"{visual_event.event_type} applied to {target.layer_id}"

    def _execute_performance_timeline_event(
        self,
        event: PerformanceTimelineEvent,
    ) -> tuple[bool, str]:
        payload = event.payload
        if event.event_type == "visual_event":
            return self._execute_visual_timeline_event(event)
        if event.event_type == "visual_cue":
            cue_id = str(payload.get("cue_id", "")).strip()
            score_id = str(payload.get("score_id", "")).strip()
            score = self.composition.visual_score
            if score_id and score.score_id != score_id:
                return False, "visual cue belongs to a different visual score"
            cue = next(
                (item for item in score.cues if item.cue_id == cue_id),
                None,
            )
            if cue is None:
                return False, f"visual cue no longer exists: {cue_id}"
            return self._execute_visual_cue(cue)
        if event.event_type == "scene_marker":
            self.events.publish(
                "performance.timeline.scene_marker",
                label=event.label,
                bar=event.bar,
                beat=event.beat,
            )
            return True, f"SCENE · {event.label}"
        if event.event_type == "phrase_marker":
            self.events.publish(
                "performance.timeline.phrase_marker",
                label=event.label,
                bar=event.bar,
                beat=event.beat,
            )
            return True, f"PHRASE · {event.label}"

        if event.event_type in {"scene_recall", "transition_cue"}:
            scene_id = str(payload["scene_id"])
            duration = float(payload.get("morph_seconds", 0.0))
            if not self.recall_performance_scene(scene_id, morph_seconds=duration):
                return False, f"Scene not found or could not be recalled: {scene_id}"
            return True, (
                f"TRANSITION · {scene_id} · {duration:.1f}s"
                if event.event_type == "transition_cue"
                else f"SCENE · {scene_id}"
            )

        if event.event_type == "clip_trigger":
            deck_id = str(payload["deck_id"])
            deck = self.decks.get(deck_id)
            if deck is None:
                return False, f"Unknown video deck: {deck_id}"
            if deck.locked:
                return False, f"{deck_id.upper()} is locked"
            action = str(payload.get("action", "play"))
            asset_id = str(payload.get("asset_id", "")).strip()
            if asset_id:
                asset = self.media_library.get_asset(asset_id)
                if asset is None or not asset.exists:
                    return False, f"Media asset is missing: {asset_id}"
                deck.load(
                    asset.path,
                    asset_id=asset.id,
                    collection_id=asset.collection_id,
                    segment_start=float(payload.get("segment_start", 0.0)),
                    segment_end=payload.get("segment_end"),
                    loop=bool(payload.get("loop", True)),
                )
                self._frame_snapshots.pop(deck_id, None)
                self.events.publish(
                    "performance.timeline.clip_loaded",
                    deck_id=deck_id,
                    asset_id=asset_id,
                    path=asset.path,
                )
            elif action == "load":
                return False, "Clip load event needs a media asset ID"
            if action == "load":
                return True, f"LOADED · {deck_id.upper()}"
            if action == "play":
                if not deck.path:
                    return False, f"No clip is loaded in {deck_id.upper()}"
                deck.play()
            elif action == "pause":
                deck.pause()
            elif action == "hold":
                if not deck.hold():
                    return False, f"{deck_id.upper()} has no presented frame to hold"
            elif action == "release":
                deck.release_hold()
            elif action == "restart":
                if not deck.path:
                    return False, f"No clip is loaded in {deck_id.upper()}"
                deck.restart()
            elif action == "stop":
                deck.stop()
                self._frame_snapshots.pop(deck_id, None)
            elif action == "seek":
                if not deck.path:
                    return False, f"No clip is loaded in {deck_id.upper()}"
                deck.seek(float(payload["seconds"]))
            return True, f"CLIP · {deck_id.upper()} · {action.upper()}"

        if event.event_type == "effect_change":
            preset = str(payload.get("preset_name", "")).strip()
            if preset:
                self.effects.apply_preset(preset)
            for field, value in dict(payload.get("settings", {})).items():
                setattr(self.effects, field, value)
            self.effects.clamp()
            self.events.publish(
                "performance.timeline.effects_changed",
                preset=preset or self.effects.preset_name,
            )
            return True, f"EFFECT · {preset or 'PARAMETERS'}"

        if event.event_type == "text_regenerate":
            layer_id = str(payload.get("layer_id", "")).strip()
            layer = (
                self.composition.get_layer(layer_id)
                if layer_id
                else next(
                    (
                        item
                        for item in self.composition.layers
                        if (
                            not item.locked
                            and item.source_type == "generator"
                            and item.generator_type == "text"
                        )
                    ),
                    None,
                )
            )
            if (
                layer is None
                or layer.locked
                or layer.source_type != "generator"
                or layer.generator_type != "text"
            ):
                return False, "No unlocked Text Art layer is available"
            from generators.text_pools import random_text_sample

            values = normalize_settings("text", layer.generator_settings)
            seed = int(payload.get("seed", random.randrange(0, 2_147_483_648)))
            values["text"] = random_text_sample(
                str(values.get("text_pool_language", "bilingual")),
                str(values.get("text_pool_theme", "random")),
                int(values.get("text_pool_count", 8)),
                seed=seed,
                use_dictionary=bool(values.get("text_pool_dictionary", True)),
            )
            values["collage_seed"] = seed
            try:
                updated = self.visual_mutation_adapter.apply_changes(
                    layer.id,
                    {"generator_settings": normalize_settings("text", values)},
                    source="timeline_text_regenerate",
                    respect_lock=True,
                )
            except (AttributeError, PermissionError, TypeError, ValueError) as exc:
                return False, f"Text regeneration rejected: {exc}"
            self.events.publish(
                "performance.timeline.text_regenerated",
                layer_id=updated.id,
                seed=seed,
            )
            return True, f"TEXT · {updated.name} · SEED {seed}"

        if event.event_type == "palette_change":
            palette = str(payload["palette"])
            self._apply_performance_timeline_palette(palette)
            return True, f"PALETTE · {palette}"

        if event.event_type == "modulation":
            macro_id = str(payload["macro_id"])
            duration_bars = int(payload.get("duration_bars", 4))
            hold_seconds = (
                duration_bars
                * max(1, int(self.performance_control.beats_per_bar))
                * 60.0
                / max(20.0, float(self.performance_control.bpm))
            )
            self.set_performance_macro_value(
                macro_id,
                float(payload["value"]),
                hold_seconds=hold_seconds,
            )
            return True, (
                f"MODULATION · {macro_id.upper()} · "
                f"{float(payload['value']):.2f} · {duration_bars} bars"
            )

        return False, f"Unsupported event type: {event.event_type}"

    def submit_control_event(self, event: ControlEvent) -> bool:
        """Submit a normalized event from an internal or future external source."""
        return self.control_events.submit(event)

    def process_control_events(self, max_events: int = 128) -> int:
        """Apply a bounded number of queued control events on the UI thread."""
        processed = 0
        for event in self.control_events.drain(max_events):
            try:
                first_external_bar = False
                if event.source == "sonic_pi" and event.kind == "transport.start":
                    # Sonic Pi is the clock authority while its session is active.
                    self.transport.stop()
                    self.transport.set_tempo(float(event.payload["bpm"]))
                    self.transport.set_meter(int(event.payload["beats_per_bar"]))
                    self._external_clock_bar_at = None
                elif event.source == "sonic_pi" and event.kind == "transport.tempo":
                    self.transport.set_tempo(float(event.payload["bpm"]))
                elif event.source == "midi" and event.kind == "transport.tempo":
                    self.transport.set_tempo(float(event.payload["bpm"]))
                    processed += 1
                elif event.source == "midi" and event.kind == "scene.intensity":
                    intensity = max(0.0, min(1.0, float(event.payload["intensity"])))
                    self.performance_control.intensity = intensity
                    self.events.publish(
                        "performance.scene.intensity", intensity=intensity
                    )
                    processed += 1
                elif event.source == "sonic_pi" and event.kind == "clock.bar":
                    # A start datagram can be lost while a later bar still arrives.
                    # Treat the first bar as an authority hand-off too, so the
                    # internal test clock can never run alongside Sonic Pi.
                    clock_bpm = float(event.payload["bpm"])
                    clock_meter = int(event.payload["beats_per_bar"])
                    bar_seconds = (60.0 / max(20.0, clock_bpm)) * max(1, clock_meter)
                    first_external_bar = (
                        self._external_clock_bar_at is None
                        or event.received_at - self._external_clock_bar_at
                        > max(1.0, bar_seconds * 1.5)
                    )
                    self.transport.stop()
                    self.transport.set_tempo(clock_bpm)
                    self.transport.set_meter(clock_meter)
                    self._external_clock_bar_at = event.received_at
                elif event.source == "sonic_pi" and event.kind == "transport.stop":
                    self.transport.stop()
                    self._external_clock_bar_at = None
                elif event.source != "sonic_pi" and event.kind == "transport.start":
                    self._external_clock_bar_at = None
                if self.performance_control.apply(event):
                    processed += 1
                    if event.kind == "scene.select":
                        scene_id = str(event.payload["scene_id"])
                        if scene_id in getattr(self, "performance_scenes", {}):
                            duration = getattr(
                                self, "_pending_scene_morph_seconds", {}
                            ).pop(scene_id, 0.0)
                            self.recall_performance_scene(
                                scene_id, morph_seconds=duration
                            )
                        else:
                            self._activate_scene_profile(scene_id)
                    elif event.kind == "cue.trigger":
                        self.trigger_performance_scene_cue(
                            str(event.payload.get("name", ""))
                        )
                    elif event.kind == "macro.set":
                        macro_id = str(event.payload.get("name", ""))
                        if macro_id in PERF_MACRO_IDS:
                            self.set_performance_macro_value(
                                macro_id,
                                float(event.payload.get("value", 0.0)),
                                hold_seconds=max(
                                    5.0,
                                    (
                                        60.0
                                        / max(20.0, float(self.performance_control.bpm))
                                    )
                                    * max(
                                        1, int(self.performance_control.beats_per_bar)
                                    )
                                    * 2.0,
                                ),
                                now=event.received_at,
                            )
                    if event.source == "sonic_pi" and event.kind == "clock.bar":
                        self._timeline_external_anchor_bar = max(
                            1, int(event.payload.get("bar_index", 1))
                        )
                        beats_per_bar = int(self.performance_control.beats_per_bar)
                        if first_external_bar and self.performance_timeline.armed:
                            self.performance_timeline.synchronize_position(
                                self._timeline_external_anchor_bar,
                                1,
                                beats_per_bar,
                            )
                        self._tick_performance_timeline(
                            self._timeline_external_anchor_bar,
                            1,
                            beats_per_bar,
                        )
                    elif event.source != "sonic_pi" and event.kind == "transport.start":
                        self._tick_performance_timeline(
                            self.transport.bar_index,
                            self.transport.beat_index + 1,
                            self.transport.beats_per_bar,
                        )
                    elif event.source != "sonic_pi" and event.kind in {
                        "clock.beat",
                        "clock.bar",
                    }:
                        self._tick_performance_timeline(
                            int(
                                event.payload.get("bar_index", self.transport.bar_index)
                            ),
                            int(event.payload.get("beat_index", 0)) + 1,
                            int(
                                event.payload.get(
                                    "beats_per_bar", self.transport.beats_per_bar
                                )
                            ),
                        )
                    if event.kind in {"clock.beat", "clock.bar"}:
                        self._fire_due_external_scene_recall()
                    self._handle_performance_mode_event(event)
            except (TypeError, ValueError, KeyError) as exc:
                _LOG.warning(
                    "Rejected performance control event %s from %s: %s",
                    event.kind,
                    event.source,
                    exc,
                )
        if processed:
            self.events.publish(
                "performance.control.updated",
                state=self.performance_control.snapshot(),
                processed=processed,
            )
        return processed

    def start_internal_transport(
        self,
        bpm: float | None = None,
        beats_per_bar: int | None = None,
    ) -> None:
        if bpm is not None:
            self.transport.set_tempo(bpm)
        if beats_per_bar is not None:
            self.transport.set_meter(beats_per_bar)
        for event in self.transport.start():
            self.submit_control_event(event)
        self.process_control_events()

    def pause_internal_transport(self) -> None:
        for event in self.transport.pause():
            self.submit_control_event(event)
        self.process_control_events()

    def resume_internal_transport(self) -> None:
        for event in self.transport.resume():
            self.submit_control_event(event)
        self.process_control_events()

    def stop_internal_transport(self) -> None:
        for event in self.transport.stop():
            self.submit_control_event(event)
        self.process_control_events()

    def set_internal_tempo(self, bpm: float) -> None:
        self.transport.set_tempo(bpm)
        self.submit_control_event(
            ControlEvent(
                "transport.tempo",
                "internal",
                {"bpm": self.transport.bpm},
            )
        )
        self.process_control_events()

    def set_transport_meter(self, beats_per_bar: int) -> None:
        self.transport.set_meter(beats_per_bar)
        self.submit_control_event(
            ControlEvent(
                "transport.meter",
                "internal",
                {"beats_per_bar": self.transport.beats_per_bar},
            )
        )
        self.process_control_events()

    def request_scene_selection(
        self,
        scene_id: str,
        quantization: Quantization = "bar",
    ) -> None:
        profile = self.scene_profiles.get(scene_id)
        if (
            not self.transport.running
            or self.transport.paused
            or quantization == "immediate"
        ):
            self.submit_control_event(
                ControlEvent(
                    "scene.select",
                    "internal",
                    {
                        "scene_id": profile.scene_id,
                        "intensity": profile.intensity,
                        "bar_index": self.performance_control.bar_index,
                    },
                )
            )
            self.process_control_events()
            return
        self.transport.schedule_scene(
            profile.scene_id,
            profile.intensity,
            quantization=quantization,
        )

    def update_scene_profile(self, profile: SceneProfile) -> None:
        self.scene_profiles.update(profile)
        self.events.publish("performance.scene_profiles.updated")

    def _activate_scene_profile(self, scene_id: str) -> None:
        profile = self.scene_profiles.get(scene_id)
        self.active_palette = profile.palette
        if profile.master_look:
            self.effects.apply_preset(profile.master_look)
        try:
            palette = palette_look(profile.palette)
        except KeyError:
            palette = None
        if palette:
            for layer in self.composition.layers:
                if layer.source_type != "generator" or not layer.generator_type:
                    continue
                values = dict(layer.generator_settings)
                for key in ("primary_color", "secondary_color", "background_color"):
                    if key in values and key in palette:
                        values[key] = palette[key]
                if layer.locked:
                    continue
                try:
                    self.visual_mutation_adapter.apply_changes(
                        layer.id,
                        {
                            "generator_settings": normalize_settings(
                                layer.generator_type, values
                            )
                        },
                        source="scene_profile_palette",
                        respect_lock=True,
                    )
                except (AttributeError, PermissionError, TypeError, ValueError) as exc:
                    _LOG.debug("Scene palette mutation skipped for %s: %s", layer.id, exc)
        self.events.publish(
            "performance.scene.activated",
            profile=profile.to_dict(),
            state=self.performance_control.snapshot(),
        )

    def set_layer_locked(self, layer_id: str, locked: bool) -> None:
        layer = self.composition.get_layer(layer_id)
        if layer is None or layer.locked == bool(locked):
            return
        target_ids = _SELECTED_LY_MODULATION_TARGETS
        if locked and layer_id == self._selected_layer_id:
            for target_id in target_ids:
                base = self._modulation_base_values.pop(target_id, None)
                if base is not None:
                    self._set_modulation_target(target_id, base)
                self.modulation.manual_override(target_id, 0.25)
        if locked:
            # Return temporary automation/modifier values to their baselines while
            # the layer is still writable, then commit the operator lock itself.
            self.automation.prepare_layer_lock(layer_id)
            self.performance_modifier_engine.release_layer(
                layer_id, self._set_layer_modifier_target
            )
        try:
            updated = self.visual_mutation_adapter.apply_changes(
                layer_id,
                {"locked": bool(locked)},
                source="operator_lock",
                # Explicit operator lock/unlock is the only mutation allowed to
                # change this field while a layer is currently locked.
                respect_lock=False,
            )
        except (AttributeError, PermissionError, TypeError, ValueError) as exc:
            _LOG.warning("Could not update layer lock for %s: %s", layer_id, exc)
            return
        self.events.publish(
            "layer.locked", layer_id=layer_id, locked=updated.locked
        )

    def set_selected_layer_id(self, layer_id: str | None) -> None:
        next_id = layer_id or None
        previous_id = self._selected_layer_id
        if next_id == previous_id:
            return
        target_ids = _SELECTED_LY_MODULATION_TARGETS
        if previous_id is not None:
            for target_id in target_ids:
                base = self._modulation_base_values.pop(target_id, None)
                if base is not None:
                    self._set_modulation_target(target_id, base)
                self.modulation.manual_override(target_id, 0.25)
        self._selected_layer_id = next_id

    def start_audio_capture(
        self, device_id: str | None = None, test_signal: bool = False
    ) -> None:
        if test_signal:
            self.audio_capture.start_test_signal(self.transport.bpm)
        elif device_id:
            self.audio_capture.start(device_id)
        else:
            raise ValueError("Select an audio input or system-loopback device first.")
        self._audio_sources.clear()
        self._latest_audio_frame = None
        self._audio_last_received_at = 0.0
        self.events.publish(
            "audio.capture.started",
            source=self.audio_capture.source_kind,
            device=self.audio_capture.selected_device_name,
        )

    def start_audio_replay(
        self,
        samples,
        sample_rate: int,
        repeat: bool = False,
    ) -> None:
        self.audio_capture.start_replay(samples, sample_rate, repeat=repeat)
        self._audio_sources.clear()
        self._latest_audio_frame = None
        self._audio_last_received_at = 0.0

    def stop_audio_capture(self) -> bool:
        stopped = self.audio_capture.stop()
        self._audio_sources.clear()
        self._latest_audio_frame = None
        self._audio_last_received_at = 0.0
        self.events.publish("audio.capture.stopped", stopped=stopped)
        return stopped

    def update_audio_analysis_settings(self, settings: AudioAnalysisSettings) -> None:
        settings.normalize()
        self.audio_capture.update_settings(settings)

    def process_audio_frames(self, max_frames: int = 4) -> int:
        frames = self.audio_capture.drain_frames(max_frames)
        if not frames:
            return 0
        self._latest_audio_frame = frames[-1]
        self._audio_sources = self._latest_audio_frame.sources()
        self._audio_last_received_at = time.monotonic()
        self._audio_last_received_at = time.monotonic()
        self.events.publish(
            "audio.analysis.updated",
            features=self._audio_sources.copy(),
            source=self.audio_capture.source_kind,
        )
        return len(frames)

    def audio_analysis_snapshot(self) -> dict[str, float | str | None]:
        frame = self._latest_audio_frame
        if frame is None:
            return {
                "rms": 0.0,
                "low": 0.0,
                "mid": 0.0,
                "high": 0.0,
                "onset": 0.0,
                "bpm": None,
                "beat_confidence": 0.0,
            }
        return {
            "rms": frame.rms,
            "low": frame.low,
            "mid": frame.mid,
            "high": frame.high,
            "onset": frame.onset,
            "bpm": frame.bpm,
            "beat_confidence": frame.beat_confidence,
        }

    def _modulation_sources(self) -> dict[str, float]:
        values = dict(self._audio_sources)
        now = time.monotonic()
        if (
            self._audio_last_received_at <= 0.0
            or now - self._audio_last_received_at > 1.5
        ):
            values = {
                key: value
                for key, value in values.items()
                if not key.startswith("audio.")
            }
        values["transport.intensity"] = self.performance_control.intensity
        external_clock_active = (
            self.performance_control.source_id == "sonic_pi"
            and self.performance_control.transport_running
            and self._external_clock_bar_at is not None
        )
        beat_index = 0
        beat_phase = 0.0
        bar_phase = 0.0
        clock_active = False
        phrase_bars = max(1, int(getattr(self.transport, "phrase_bars", 4)))
        beats_per_bar = max(1, int(self.performance_control.beats_per_bar))

        if external_clock_active:
            elapsed = max(0.0, time.monotonic() - self._external_clock_bar_at)
            beat_duration = 60.0 / max(20.0, self.performance_control.bpm)
            bar_duration = beat_duration * beats_per_bar
            fresh_for = max(5.0, bar_duration * 2.0)
            if elapsed <= fresh_for:
                clock_active = True
                beat_position = elapsed / beat_duration
                beat_index = int(beat_position) % beats_per_bar
                beat_phase = beat_position % 1.0
                bar_phase = (beat_index + beat_phase) / beats_per_bar
            else:
                external_clock_active = False

        if not external_clock_active:
            internal_running = self.transport.running and not self.transport.paused
            if internal_running:
                clock_active = True
                beat_phase = max(0.0, min(1.0, self.transport.phase))
                beat_index = int(self.transport.beat_index)
                beats_per_bar = max(1, int(self.transport.beats_per_bar))
                bar_phase = (beat_index + beat_phase) / beats_per_bar
                phrase_bars = max(1, int(self.transport.phrase_bars))
            else:
                beat_phase = 0.0
                beat_index = 0
                bar_phase = 0.0

        beat_pulse = max(0.0, 1.0 - beat_phase / 0.22) if clock_active else 0.0
        downbeat_pulse = beat_pulse if clock_active and beat_index == 0 else 0.0
        if external_clock_active:
            bar_index = max(1, int(self.performance_control.bar_index))
        elif self.transport.running and not self.transport.paused:
            bar_index = max(1, int(self.transport.bar_index))
        else:
            bar_index = 0
        phrase_start = (
            bar_index > 0
            and (bar_index - 1) % phrase_bars == 0
            and beat_index == 0
            and clock_active
        )
        phrase_pulse = beat_pulse if phrase_start else 0.0

        if clock_active:
            beat_position = (
                max(0, bar_index - 1) * beats_per_bar + beat_index + beat_phase
            )
        else:
            beat_position = 0.0
        values["transport.running"] = 1.0 if clock_active else 0.0
        values["transport.beat_position"] = beat_position
        values["transport.beats_per_bar"] = float(beats_per_bar)
        values["transport.phrase_beats"] = float(
            max(1, phrase_bars) * max(1, beats_per_bar)
        )
        values["transport.phase"] = beat_phase
        values["transport.bar_phase"] = bar_phase
        values["transport.beat_pulse"] = beat_pulse
        values["transport.downbeat_pulse"] = downbeat_pulse
        values["transport.phrase_pulse"] = phrase_pulse

        # SONATA sends energy/cutoff once per bar. Keep those controls live
        # across the bar, but release them after the same bounded freshness
        # window as the external clock instead of holding a stale macro forever.
        macro_fresh_for = max(
            5.0,
            (60.0 / max(20.0, float(self.performance_control.bpm)))
            * max(1, beats_per_bar)
            * 2.0,
        )
        macro_timestamps = getattr(self.performance_control, "macro_updated_at", {})
        for name, value in self.performance_control.macros.items():
            updated_at = macro_timestamps.get(name)
            if updated_at is None or now - float(updated_at) > macro_fresh_for:
                continue
            values[f"macro.{name}"] = value
        return values

    @staticmethod
    def _generator_modifier_setting_key(field: str) -> str | None:
        return {
            "animation_speed": "animation_speed",
            "animation_amount": "animation_amount",
            "density": "density",
            "rotation": "rotation",
            "text_animation_speed": "text_animation_speed",
            "text_animation_amount": "text_animation_amount",
            "font_size": "font_size",
            "letter_spacing": "letter_spacing",
            "waveform_amplitude": "amplitude",
            "waveform_frequency": "frequency",
            "particle_speed": "speed",
            "particle_size": "size",
            "particle_spread": "spread",
            "particle_trail": "trail",
            "text_animation_columns": "text_animation_columns",
            "particle_emission_rate": "emission_rate",
            "particle_system_size": "particle_size",
            "particle_lifetime": "lifetime",
            "particle_turbulence": "turbulence",
            "particle_force_strength": "force_strength",
            "particle_reform_strength": "reform_strength",
        }.get(field)

    def _get_layer_modifier_target(
        self,
        layer_id: str,
        target_id: str,
    ) -> float | None:
        layer = self.composition.get_layer(layer_id)
        if layer is None:
            return None
        if target_id.startswith("layer."):
            field = target_id.split(".", 1)[1]
            if field in {"opacity", "rotation"}:
                return float(getattr(layer, field))
            if field == "scale":
                return float(layer.scale[0])
            if field == "position_x":
                return float(layer.position[0])
            if field == "position_y":
                return float(layer.position[1])
            return None
        if target_id.startswith("layer_fx."):
            field = target_id.split(".", 1)[1]
            settings = normalize_layer_effects(layer.layer_effects)
            value = settings.get(field)
            return float(value) if isinstance(value, (int, float)) else None
        if target_id.startswith("generator."):
            if layer.source_type != "generator" or not layer.generator_type:
                return None
            field = target_id.split(".", 1)[1]
            setting_key = self._generator_modifier_setting_key(field)
            if setting_key is None:
                return None
            settings = normalize_settings(
                layer.generator_type, layer.generator_settings
            )
            value = settings.get(setting_key)
            return float(value) if isinstance(value, (int, float)) else None
        if target_id.startswith("overlay."):
            player = self._overlay_images.get(layer.id)
            if layer.source_type != "overlay" or player is None or not player.animated:
                return None
            field = target_id.split(".", 1)[1]
            if field == "playback_speed":
                return float(layer.overlay_speed)
            if field == "frame_hold":
                return float(layer.overlay_frame_hold)
        return None

    def _set_layer_modifier_target(
        self,
        layer_id: str,
        target_id: str,
        value: float,
        layer_override: Layer | None = None,
    ) -> bool:
        if layer_override is None:
            if self.visual_mutation_adapter is None:
                return False
            try:
                return (
                    self.visual_mutation_adapter.mutate_layer(
                        layer_id,
                        lambda candidate: self._set_layer_modifier_target(
                            layer_id, target_id, value, candidate
                        ),
                        source="performance_modifier",
                    )
                    is not None
                )
            except (AttributeError, PermissionError, TypeError, ValueError):
                return False

        layer = layer_override
        if layer.locked:
            return False
        if target_id.startswith("layer."):
            field = target_id.split(".", 1)[1]
            if field == "opacity":
                layer.opacity = max(0.0, min(1.0, float(value)))
            elif field == "rotation":
                layer.rotation = max(-180.0, min(180.0, float(value)))
            elif field == "scale":
                amount = max(0.05, min(2.0, float(value)))
                layer.scale = (amount, amount)
            elif field == "position_x":
                layer.position = (max(0.0, min(1.0, float(value))), layer.position[1])
            elif field == "position_y":
                layer.position = (layer.position[0], max(0.0, min(1.0, float(value))))
            else:
                return False
            return True
        if target_id.startswith("layer_fx."):
            field = target_id.split(".", 1)[1]
            settings = normalize_layer_effects(layer.layer_effects)
            if field not in settings or field in {"enabled", "stages"}:
                return False
            settings[field] = float(value)
            layer.layer_effects = normalize_layer_effects(settings)
            return True
        if target_id.startswith("generator."):
            if layer.source_type != "generator" or not layer.generator_type:
                return False
            setting_key = self._generator_modifier_setting_key(
                target_id.split(".", 1)[1]
            )
            if setting_key is None:
                return False
            settings = normalize_settings(
                layer.generator_type, layer.generator_settings
            )
            if setting_key not in settings:
                return False
            current = settings[setting_key]
            settings[setting_key] = (
                int(round(value))
                if isinstance(current, int) and not isinstance(current, bool)
                else float(value)
            )
            layer.generator_settings = normalize_settings(
                layer.generator_type, settings
            )
            return True
        if target_id.startswith("overlay."):
            player = self._overlay_images.get(layer.id)
            if layer.source_type != "overlay" or player is None or not player.animated:
                return False
            field = target_id.split(".", 1)[1]
            if field == "playback_speed":
                layer.overlay_speed = max(0.1, min(4.0, float(value)))
            elif field == "frame_hold":
                layer.overlay_frame_hold = max(1, min(24, int(round(value))))
            else:
                return False
            return True
        return False


    def add_layer_performance_modifier(
        self,
        layer_id: str,
        modifier: LayerPerformanceModifier | dict[str, object],
    ) -> str:
        layer = self.composition.get_layer(layer_id)
        if layer is None:
            raise KeyError(f"Unknown layer: {layer_id}")
        item = (
            modifier
            if isinstance(modifier, LayerPerformanceModifier)
            else LayerPerformanceModifier.from_dict(modifier)
        )
        item.normalize()
        if any(
            raw.get("modifier_id") == item.modifier_id
            for raw in layer.performance_modifiers
        ):
            raise ValueError(f"Duplicate modifier ID: {item.modifier_id}")
        layer.performance_modifiers.append(item.to_dict())
        self.events.publish(
            "layer.performance_modifiers.updated",
            layer_id=layer_id,
            modifier_id=item.modifier_id,
        )
        return item.modifier_id

    def remove_layer_performance_modifier(
        self, layer_id: str, modifier_id: str
    ) -> bool:
        layer = self.composition.get_layer(layer_id)
        if layer is None:
            return False
        before = len(layer.performance_modifiers)
        layer.performance_modifiers = [
            raw
            for raw in layer.performance_modifiers
            if str(raw.get("modifier_id", "")) != modifier_id
        ]
        removed = len(layer.performance_modifiers) != before
        if removed:
            self.events.publish(
                "layer.performance_modifiers.updated",
                layer_id=layer_id,
                modifier_id=modifier_id,
            )
        return removed

    def layer_performance_modifier_values(self, layer_id: str) -> dict[str, float]:
        return self.performance_modifier_engine.live_values(layer_id)

    def add_modulator(self, definition: ModulatorDefinition) -> str:
        modulator_id = self.modulator_bank.add(definition)
        self.events.publish(
            "performance.modulator_bank.updated",
            modulator_id=modulator_id,
        )
        return modulator_id

    def update_modulator(self, definition: ModulatorDefinition) -> None:
        self.modulator_bank.update(definition)
        self.modulator_bank_engine.reset_modulator(definition.modulator_id)
        self.events.publish(
            "performance.modulator_bank.updated",
            modulator_id=definition.modulator_id,
        )

    def remove_modulator(self, modulator_id: str) -> bool:
        source_id = f"modulator.{modulator_id}"
        removed = self.modulator_bank.remove(modulator_id)
        if not removed:
            return False
        removed_routes = [
            route.route_id
            for route in self.modulation.routes
            if route.source_id == source_id
        ]
        for route_id in removed_routes:
            self.modulation.remove_route(route_id)
        if removed_routes:
            self.events.publish(
                "performance.modulation.updated",
                removed_routes=removed_routes,
            )
        for layer in self.composition.layers:
            before = len(layer.performance_modifiers)
            layer.performance_modifiers = [
                raw
                for raw in layer.performance_modifiers
                if str(raw.get("source_id", "")) != source_id
            ]
            if len(layer.performance_modifiers) != before:
                self.events.publish(
                    "layer.performance_modifiers.updated",
                    layer_id=layer.id,
                    modulator_removed=modulator_id,
                )
        self.modulator_bank_engine.reset_modulator(modulator_id)
        for macro in self.performance_macro_engine.list_macros():
            if macro.input_source == source_id:
                updated = PerformanceMacro.from_dict(macro.to_dict())
                updated.input_source = ""
                self.performance_macro_engine.update_macro(updated)
        self.events.publish(
            "performance.modulator_bank.updated",
            modulator_id=modulator_id,
        )
        return True

    def _sanitize_performance_macro_sources(self) -> None:
        """Drop Modulator Bank references that are missing from a loaded project."""
        for macro in self.performance_macro_engine.list_macros():
            source_id = macro.input_source
            if (
                source_id.startswith("modulator.")
                and self.modulator_bank.get(source_id.removeprefix("modulator."))
                is None
            ):
                updated = PerformanceMacro.from_dict(macro.to_dict())
                updated.input_source = ""
                self.performance_macro_engine.update_macro(updated)

    def set_performance_macro_value(
        self,
        macro_id: str,
        value: float,
        hold_seconds: float = 1.5,
        now: float | None = None,
    ) -> float:
        """Set one normalized macro from a manual, MIDI, OSC or keyboard source."""
        result = self.performance_macro_engine.set_value(
            macro_id,
            value,
            hold_seconds=hold_seconds,
            now=now,
        )
        self.events.publish(
            "performance.macros.updated",
            macro_id=str(macro_id),
            value=result,
            source="manual",
        )
        return result

    def update_performance_macro(
        self,
        macro: PerformanceMacro | dict[str, object],
    ) -> None:
        item = (
            macro
            if isinstance(macro, PerformanceMacro)
            else PerformanceMacro.from_dict(macro)
        )
        self._validate_modulation_bank_source(item.input_source)
        self.performance_macro_engine.update_macro(item)
        self.events.publish(
            "performance.macros.updated",
            macro_id=item.macro_id,
            value=self.performance_macro_engine.values().get(item.macro_id, item.value),
            source="configuration",
        )

    def performance_macro_values(self) -> dict[str, float]:
        return self.performance_macro_engine.values()

    def duplicate_modulator(self, modulator_id: str) -> str:
        definition = self.modulator_bank.duplicate(modulator_id)
        self.events.publish(
            "performance.modulator_bank.updated",
            modulator_id=definition.modulator_id,
        )
        return definition.modulator_id

    def create_modulator_from_preset(self, preset_id: str) -> str:
        definition = self.modulator_bank.instantiate_preset(preset_id)
        self.events.publish(
            "performance.modulator_bank.updated",
            modulator_id=definition.modulator_id,
        )
        return definition.modulator_id

    def apply_modulator_preset(
        self,
        modulator_id: str,
        name: str,
        description: str = "",
    ) -> str:
        preset_id = self.modulator_bank.save_preset(modulator_id, name, description)
        self.events.publish(
            "performance.modulator_bank.updated",
            modulator_id=modulator_id,
            preset_id=preset_id,
        )
        return preset_id

    def delete_modulator_preset(self, preset_id: str) -> bool:
        removed = self.modulator_bank.delete_preset(preset_id)
        if removed:
            self.events.publish("performance.modulator_bank.updated")
        return removed

    def export_modulator_presets(self, path: str | Path) -> Path:
        return self.modulator_bank.export_presets(path)

    def import_modulator_presets(self, path: str | Path) -> int:
        imported = self.modulator_bank.import_presets(path)
        if imported:
            self.events.publish(
                "performance.modulator_bank.updated",
                imported=imported,
            )
        return imported

    def apply_layer_performance_modifiers(
        self,
        now: float | None = None,
    ) -> dict[tuple[str, str], float]:
        sources = self._modulation_sources()
        sources.update(
            self.modulator_bank_engine.evaluate(
                self.modulator_bank,
                sources,
                now=now,
            )
        )
        sources.update(self.performance_macro_engine.evaluate(sources, now=now))
        return self.performance_modifier_engine.evaluate(
            self.composition.layers,
            sources,
            self._get_layer_modifier_target,
            self._set_layer_modifier_target,
            now=now,
        )

    def _get_modulation_target(self, target_id: str) -> float | None:
        if target_id.startswith("master."):
            field = target_id.split(".", 1)[1]
            if field in _MASTER_MODULATION_FLDS:
                value = getattr(self.effects, field)
                return float(value) if isinstance(value, (int, float)) else None
            return None

        if target_id.startswith("selected_layer."):
            layer = self.composition.get_layer(self._selected_layer_id or "")
            if layer is None or layer.locked:
                return None
            field = target_id.split(".", 1)[1]
            if field in {"opacity", "rotation"}:
                return float(getattr(layer, field))
            if field == "position_x":
                return float(layer.position[0])
            if field == "position_y":
                return float(layer.position[1])
            if field == "scale":
                return float(layer.scale[0])
            return None

        if target_id.startswith("layer_fx."):
            layer = self.composition.get_layer(self._selected_layer_id or "")
            if layer is None or layer.locked:
                return None
            field = target_id.split(".", 1)[1]
            settings = normalize_layer_effects(layer.layer_effects)
            value = settings.get(field)
            return float(value) if isinstance(value, (int, float)) else None

        if target_id.startswith("generator."):
            layer = self.composition.get_layer(self._selected_layer_id or "")
            if layer is None or layer.locked or layer.source_type != "generator":
                return None
            field = target_id.split(".", 1)[1]
            settings = normalize_settings(
                layer.generator_type or "geometry",
                layer.generator_settings,
            )
            setting_key = self._generator_modifier_setting_key(field)
            value = settings.get(setting_key) if setting_key else None
            return float(value) if isinstance(value, (int, float)) else None

        if target_id.startswith("overlay."):
            layer = self.composition.get_layer(self._selected_layer_id or "")
            player = self._overlay_images.get(layer.id) if layer is not None else None
            if (
                layer is None
                or layer.locked
                or layer.source_type != "overlay"
                or player is None
                or not player.animated
            ):
                return None
            field = target_id.split(".", 1)[1]
            if field == "playback_speed":
                return float(layer.overlay_speed)
            if field == "frame_hold":
                return float(layer.overlay_frame_hold)
            return None

        if target_id.startswith("automation."):
            field = target_id.split(".", 1)[1]
            settings = self.automation.settings
            mapping = {
                "loop_probability": "loop_probability",
                "clip_switch_probability": "clip_switch_probability",
                "cut_interval": "min_cut_interval",
                "min_segment_seconds": "min_segment_seconds",
                "max_segment_seconds": "max_segment_seconds",
                "layout_interval": "min_layout_interval",
                "effect_interval": "min_effect_interval",
                "generator_interval": "min_generator_interval",
            }
            setting_key = mapping.get(field)
            value = getattr(settings, setting_key) if setting_key else None
            return float(value) if isinstance(value, (int, float)) else None
        return None

    def _apply_modulation_layer_candidate(
        self,
        layer: Layer,
        target_id: str,
        value: float,
    ) -> bool:
        if layer.locked:
            return False
        if target_id.startswith("selected_layer."):
            field = target_id.split(".", 1)[1]
            if field in {"opacity", "rotation"}:
                setattr(layer, field, float(value))
            elif field == "position_x":
                layer.position = (max(0.0, min(1.0, float(value))), layer.position[1])
            elif field == "position_y":
                layer.position = (layer.position[0], max(0.0, min(1.0, float(value))))
            elif field == "scale":
                scale = max(0.05, min(2.0, float(value)))
                layer.scale = (scale, scale)
            else:
                return False
            return True
        if target_id.startswith("layer_fx."):
            field = target_id.split(".", 1)[1]
            settings = normalize_layer_effects(layer.layer_effects)
            if field not in settings or field in {"enabled", "stages"}:
                return False
            settings[field] = float(value)
            layer.layer_effects = normalize_layer_effects(settings)
            return True
        if target_id.startswith("generator."):
            if layer.source_type != "generator" or not layer.generator_type:
                return False
            setting_key = self._generator_modifier_setting_key(
                target_id.split(".", 1)[1]
            )
            if setting_key is None:
                return False
            settings = normalize_settings(
                layer.generator_type, layer.generator_settings
            )
            if setting_key not in settings:
                return False
            current = settings[setting_key]
            settings[setting_key] = (
                int(round(value))
                if isinstance(current, int) and not isinstance(current, bool)
                else float(value)
            )
            layer.generator_settings = normalize_settings(
                layer.generator_type, settings
            )
            return True
        if target_id.startswith("overlay."):
            player = self._overlay_images.get(layer.id)
            if layer.source_type != "overlay" or player is None or not player.animated:
                return False
            field = target_id.split(".", 1)[1]
            if field == "playback_speed":
                layer.overlay_speed = max(0.1, min(4.0, float(value)))
            elif field == "frame_hold":
                layer.overlay_frame_hold = max(1, min(24, int(round(value))))
            else:
                return False
            return True
        return False

    def _set_modulation_target(self, target_id: str, value: float) -> bool:
        if target_id.startswith("master."):
            field = target_id.split(".", 1)[1]
            if field not in _MASTER_MODULATION_FLDS:
                return False
            current = getattr(self.effects, field)
            if isinstance(current, int) and not isinstance(current, bool):
                setattr(self.effects, field, int(round(value)))
            else:
                setattr(self.effects, field, float(value))
            self.effects.clamp()
            self.effects.preset_name = "Custom"
            return True

        if target_id.startswith(
            ("selected_layer.", "layer_fx.", "generator.", "overlay.")
        ):
            layer = self.composition.get_layer(self._selected_layer_id or "")
            if layer is None:
                return False
            if self.visual_mutation_adapter is None:
                return False
            try:
                updated = self.visual_mutation_adapter.mutate_layer(
                    layer.id,
                    lambda candidate: self._apply_modulation_layer_candidate(
                        candidate, target_id, value
                    ),
                    source="modulation",
                )
            except (AttributeError, PermissionError, TypeError, ValueError):
                return False
            if updated is None:
                return False
            self.events.publish(
                "layer.modulated", layer_id=updated.id, target=target_id
            )
            return True

        if target_id.startswith("automation."):
            field = target_id.split(".", 1)[1]
            settings = self.automation.settings
            if field in {"loop_probability", "clip_switch_probability"}:
                setattr(settings, field, max(0.0, min(1.0, float(value))))
            elif field == "cut_interval":
                minimum = max(1.0, min(60.0, float(value)))
                settings.min_cut_interval = minimum
                settings.max_cut_interval = max(minimum, settings.max_cut_interval)
            elif field == "min_segment_seconds":
                minimum = max(0.5, min(30.0, float(value)))
                settings.min_segment_seconds = minimum
                settings.max_segment_seconds = max(
                    minimum, settings.max_segment_seconds
                )
            elif field == "max_segment_seconds":
                maximum = max(0.5, min(60.0, float(value)))
                settings.max_segment_seconds = maximum
                settings.min_segment_seconds = min(
                    settings.min_segment_seconds, maximum
                )
            elif field in {"layout_interval", "effect_interval", "generator_interval"}:
                minimum = max(2.0, min(120.0, float(value)))
                field_map = {
                    "layout_interval": ("min_layout_interval", "max_layout_interval"),
                    "effect_interval": ("min_effect_interval", "max_effect_interval"),
                    "generator_interval": (
                        "min_generator_interval",
                        "max_generator_interval",
                    ),
                }
                low_field, high_field = field_map[field]
                setattr(settings, low_field, minimum)
                setattr(
                    settings, high_field, max(minimum, getattr(settings, high_field))
                )
            else:
                return False
            settings.normalize()
            return True
        return False


    def notify_layer_manual_override(
        self,
        layer_id: str,
        duration_seconds: float = 3.0,
    ) -> None:
        layer = self.composition.get_layer(layer_id)
        if layer is None:
            return
        self.automation.notify_layer_manual_override(layer_id, duration_seconds)
        local_targets = {
            str(raw.get("target_id", ""))
            for raw in layer.performance_modifiers
            if isinstance(raw, dict)
        }
        modifier_engine = getattr(self, "performance_modifier_engine", None)
        if modifier_engine is not None:
            modifier_engine.notify_manual_override(
                layer_id,
                local_targets,
                layer.performance_modifiers,
                duration_seconds,
            )
        if layer_id == self._selected_layer_id:
            self.notify_manual_override("selected_layer.*", duration_seconds)

    def notify_manual_override(
        self,
        target_id: str,
        duration_seconds: float = 3.0,
    ) -> None:
        targets = (
            [key for key, spec in TARGET_SPECS.items() if spec.category == "master"]
            if target_id == "master.*"
            else (
                [key for key in TARGET_SPECS if key.startswith(target_id[:-1])]
                if target_id.endswith(".*")
                else [target_id]
            )
        )
        selected = self.composition.get_layer(self._selected_layer_id or "")
        if selected is not None and target_id.startswith(
            ("selected_layer.", "generator.", "overlay.", "layer.")
        ):
            self.automation.notify_layer_manual_override(
                selected.id,
                duration_seconds,
                invalidate_peak_particle_base=target_id.startswith("generator."),
            )
        for key in targets:
            current = self._get_modulation_target(key)
            if current is not None:
                self._modulation_base_values[key] = current
            self.modulation.manual_override(key, duration_seconds)
        selected = self.composition.get_layer(self._selected_layer_id or "")
        modifier_engine = getattr(self, "performance_modifier_engine", None)
        if selected is not None and modifier_engine is not None:
            local_targets = set()
            for raw in selected.performance_modifiers:
                if not isinstance(raw, dict):
                    continue
                local_target = str(raw.get("target_id", ""))
                selected_layer_aliases = {
                    "selected_layer.opacity": "layer.opacity",
                    "selected_layer.rotation": "layer.rotation",
                    "selected_layer.scale": "layer.scale",
                    "selected_layer.position_x": "layer.position_x",
                    "selected_layer.position_y": "layer.position_y",
                }
                local_alias = selected_layer_aliases.get(target_id)
                if (
                    target_id == "generator.*"
                    and local_target.startswith("generator.")
                    or target_id == "overlay.*"
                    and local_target.startswith("overlay.")
                    or target_id == "selected_layer.*"
                    and local_target.startswith("layer.")
                    or local_target == local_alias
                    or target_id == local_target
                ):
                    local_targets.add(local_target)
            modifier_engine.notify_manual_override(
                selected.id,
                local_targets,
                selected.performance_modifiers,
                duration_seconds,
            )

    def apply_modulation(self) -> dict[str, float]:
        now = time.monotonic()
        sources = self._modulation_sources()
        sources.update(
            self.modulator_bank_engine.evaluate(
                self.modulator_bank,
                sources,
                now=now,
            )
        )
        sources.update(self.performance_macro_engine.evaluate(sources, now=now))
        selected = self.composition.get_layer(self._selected_layer_id or "")
        claimed = {
            target_id
            for target_id in self.performance_modifier_engine.claimed_targets(
                selected,
                now=now,
                available_sources=set(sources),
            )
            if selected is not None
            and self._get_layer_modifier_target(selected.id, target_id) is not None
        }
        global_aliases = {
            "layer.opacity": "selected_layer.opacity",
            "layer.rotation": "selected_layer.rotation",
            "layer.scale": "selected_layer.scale",
            "layer.position_x": "selected_layer.position_x",
            "layer.position_y": "selected_layer.position_y",
        }
        suppressed_global = {global_aliases.get(target, target) for target in claimed}

        # If a global route was already moving a parameter before a layer-local
        # modifier claimed it, return to the global route's baseline first. The
        # per-layer engine then captures the clean baseline, not a transient value.
        for target_id in suppressed_global:
            base = self._modulation_base_values.get(target_id)
            if base is not None:
                self._set_modulation_target(target_id, base)

        # Evaluate local modifiers first. When the last local modifier is disabled
        # or its source disappears, its baseline is restored before a global route
        # is allowed to take over on this same application tick.
        self.performance_modifier_engine.evaluate(
            self.composition.layers,
            sources,
            self._get_layer_modifier_target,
            self._set_layer_modifier_target,
            now=now,
        )

        outputs, released = self.modulation.evaluate(sources, now=now)
        for target_id in released:
            if target_id in suppressed_global:
                continue
            base = self._modulation_base_values.pop(target_id, None)
            if base is not None:
                self._set_modulation_target(target_id, base)
        for target_id, value in outputs.items():
            if target_id in suppressed_global:
                continue
            if target_id not in self._modulation_base_values:
                base = self._get_modulation_target(target_id)
                if base is None:
                    continue
                self._modulation_base_values[target_id] = base
            self._set_modulation_target(target_id, value)
        return outputs

    def _validate_modulation_bank_source(self, source_id: str) -> None:
        if source_id.startswith("modulator."):
            modulator_id = source_id.removeprefix("modulator.")
            if self.modulator_bank.get(modulator_id) is None:
                raise ValueError(f"Unknown Modulator Bank source: {source_id}")
        elif source_id.startswith("performance_macro."):
            macro_id = source_id.removeprefix("performance_macro.")
            if self.performance_macro_engine.get(macro_id) is None:
                raise ValueError(f"Unknown Performance Macro source: {source_id}")

    def add_modulation_route(self, route) -> None:
        self._validate_modulation_bank_source(str(route.source_id))
        self.modulation.add_route(route)
        self.events.publish("performance.modulation.updated")

    def update_modulation_route(
        self,
        route_id: str,
        changes: dict[str, object],
    ) -> None:
        existing = next(
            (route for route in self.modulation.routes if route.route_id == route_id),
            None,
        )
        if existing is None:
            raise KeyError(f"Unknown modulation route: {route_id}")
        next_source = str(changes.get("source_id", existing.source_id))
        self._validate_modulation_bank_source(next_source)
        previous_target = existing.target_id
        self.modulation.update_route(route_id, changes)
        updated = next(
            route for route in self.modulation.routes if route.route_id == route_id
        )
        if previous_target != updated.target_id:
            base = self._modulation_base_values.pop(previous_target, None)
            if base is not None:
                self._set_modulation_target(previous_target, base)
        self.events.publish("performance.modulation.updated")

    def remove_modulation_route(self, route_id: str) -> None:
        self.modulation.remove_route(route_id)
        outputs, released = self.modulation.evaluate(self._modulation_sources())
        for target_id in released:
            base = self._modulation_base_values.pop(target_id, None)
            if base is not None:
                self._set_modulation_target(target_id, base)
        self.events.publish("performance.modulation.updated")

    def tick_performance_control(self) -> int:
        visual_score_inputs = self.drain_pending_visual_score_inputs(max_items=64)
        midi_events = self.midi_input.drain(64)
        clock_events = self.transport.tick()
        for event in clock_events:
            self.submit_control_event(event)
        processed_events = self.process_control_events()
        self._tick_external_performance_timeline()
        processed_audio = self.process_audio_frames()
        self._tick_scene_morph()
        sources = self._modulation_sources()
        energy, cutoff = self._automation_musical_context(sources)
        # Evaluate the macro engine first so the director receives the latest
        # normalized values, including source-driven macros, on this same tick.
        self.apply_modulation()
        self.automation.set_performance_context(
            energy=energy,
            cutoff=cutoff,
            intensity=float(self.performance_control.intensity),
            bar_index=int(self.performance_control.bar_index),
            macro_values=self.performance_macro_values(),
        )
        self._monitor_performance_mode()
        return visual_score_inputs + processed_events + processed_audio + len(clock_events) + midi_events

    def visual_perceptual_snapshot(self) -> dict[str, object]:
        """Return current bounded metadata-derived perceptual estimates and intent."""
        estimate = self.visual_perception_engine.analyze(self.composition)
        snapshot = {
            "estimate": estimate.to_dict(),
            "context": self.composition.perceptual_context.to_dict(),
        }
        self.events.publish("visual.perception.updated", **snapshot)
        return snapshot

    def tick_automation(self) -> bool:
        # Refresh only lightweight authored inputs here; the bounded estimate is
        # evaluated only when AUTO PERF proposes a layout candidate.
        self.automation.set_perceptual_inputs(
            self.composition.perceptual_context,
            visual_objects=self.composition.visual_objects,
            width=self.composition.width,
            height=self.composition.height,
            background=self.composition.background,
        )
        changed = self.automation.tick()
        if self.performance_mode.enabled:
            self.performance_mode.set_automation_armed(
                self._performance_automation_armed,
                self.automation.running,
            )
            if not self.automation.running:
                self._performance_automation_owned = False
        if changed:
            for deck_id, deck in self.decks.items():
                if deck.current_frame is None:
                    self._frame_snapshots.pop(deck_id, None)
            self.events.publish(
                "automation.changed", action=self.automation.last_action
            )
        return changed

    # M5 — MIDI controls and complete performance sets.
    @staticmethod
    def discover_midi_inputs() -> list[str]:
        return MIDIInputService.discover()

    def start_midi_input(self, device_name: str) -> bool:
        started = self.midi_input.start(device_name)
        self.events.publish(
            "performance.midi.status",
            state=self.midi_input.state,
            device=self.midi_input.device_id,
            error=self.midi_input.error,
        )
        return started

    def stop_midi_input(self) -> None:
        self.midi_input.stop()
        self.events.publish(
            "performance.midi.status", state="stopped", device="", error=""
        )

    def begin_midi_learn(
        self,
        target: str,
        device_id: str = "*",
        minimum: float = 0.0,
        maximum: float = 1.0,
        curve: str = "linear",
        pickup: bool = True,
    ) -> None:
        mapping = MIDIMapping(
            device_id=device_id,
            message="cc",
            number=1,
            target=target,
            minimum=minimum,
            maximum=maximum,
            curve=curve,
            pickup=pickup,
        )
        mapping.normalize()
        self._midi_learn_request = {
            "device_id": mapping.device_id,
            "target": mapping.target,
            "minimum": mapping.minimum,
            "maximum": mapping.maximum,
            "curve": mapping.curve,
            "pickup": mapping.pickup,
        }
        self._midi_learn_last_event = ""
        self.events.publish(
            "performance.midi.learn.started", target=target, device=device_id
        )

    def cancel_midi_learn(self) -> None:
        self._midi_learn_request = None
        self.events.publish("performance.midi.learn.cancelled")

    def set_midi_mappings(self, mappings: list[MIDIMapping | dict[str, Any]]) -> None:
        self.midi_mapping_engine.replace_mappings(mappings)
        self.events.publish(
            "performance.midi.mappings.updated",
            count=len(self.midi_mapping_engine.mappings),
        )

    def _midi_target_values(self) -> dict[str, float]:
        values: dict[str, float] = {}
        for layer in self.composition.layers:
            for target in (
                "layer.opacity",
                "layer.rotation",
                "layer.scale",
                "layer.position_x",
                "layer.position_y",
                "generator.animation_speed",
                "generator.animation_amount",
                "generator.density",
                "generator.rotation",
                "generator.text_animation_speed",
                "generator.text_animation_amount",
                "generator.text_animation_columns",
                "generator.font_size",
                "generator.letter_spacing",
                "generator.waveform_amplitude",
                "generator.waveform_frequency",
                "generator.particle_speed",
                "generator.particle_size",
                "generator.particle_spread",
                "generator.particle_trail",
                "generator.particle_emission_rate",
                "generator.particle_system_size",
                "generator.particle_lifetime",
                "generator.particle_turbulence",
                "generator.particle_force_strength",
                "generator.particle_reform_strength",
                "layer_fx.mix",
                "layer_fx.monochrome",
                "layer_fx.threshold",
                "layer_fx.contrast",
                "layer_fx.brightness",
                "layer_fx.chromatic",
                "layer_fx.scanlines",
                "layer_fx.posterize",
                "layer_fx.invert",
                "layer_fx.hue",
                "layer_fx.saturation",
            ):
                current = self._get_layer_modifier_target(layer.id, target)
                if current is not None:
                    values[f"layer.{layer.id}.{target}"] = current
        for target in (
            "master.brightness",
            "master.exposure",
            "master.contrast",
            "master.saturation",
            "master.grain",
            "master.glitch",
            "master.vignette",
            "master.hue",
            "master.chromatic",
            "master.scanlines",
            "master.pixelate",
            "master.posterize",
            "master.invert",
            "master.halftone",
            "master.solarize",
            "master.transform_mix",
            "master.kaleidoscope_slices",
            "master.kaleidoscope_rotation",
            "master.kaleidoscope_zoom",
            "master.mosaic_tiles",
            "master.pixel_sort_amount",
            "master.pixel_sort_threshold",
            "master.edge_amount",
            "master.dither",
            "master.displacement_amount",
            "master.displacement_scale",
            "master.feedback_amount",
            "master.feedback_decay",
            "master.feedback_zoom",
            "master.feedback_rotation",
            "master.feedback_translate_x",
            "master.feedback_translate_y",
            "master.feedback_color_shift",
            "master.feedback_distortion",
            "master.feedback_motion_warp",
            "master.feedback_datamosh",
            "master.feedback_delay_frames",
        ):
            current = self._get_modulation_target(target)
            if current is not None:
                values[target] = current
        for macro_id, value in self.performance_macro_values().items():
            values[f"performance_macro.{macro_id}"] = float(value)
        values["scene.intensity"] = float(self.performance_control.intensity)
        values["transport.tempo"] = float(self.transport.bpm)
        settings = self.automation.settings
        values["automation.loop_probability"] = float(settings.loop_probability)
        values["automation.clip_switch_probability"] = float(
            settings.clip_switch_probability
        )
        values["automation.cut_interval"] = float(settings.min_cut_interval)
        values["automation.min_segment_seconds"] = float(settings.min_segment_seconds)
        values["automation.max_segment_seconds"] = float(settings.max_segment_seconds)
        values["automation.layout_interval"] = float(settings.min_layout_interval)
        values["automation.effect_interval"] = float(settings.min_effect_interval)
        values["automation.generator_interval"] = float(settings.min_generator_interval)
        for name, value in self.performance_control.macros.items():
            values[f"macro.{name}"] = float(value)
        return values

    def _handle_midi_event(
        self, device_id: str, message: str, channel: int, number: int, value: float
    ) -> None:
        request = self._midi_learn_request
        if request is not None and request["device_id"] in {"*", device_id}:
            learned = MIDIMapping(
                device_id=device_id,
                message=message,
                channel=channel,
                number=number,
                target=request["target"],
                minimum=request["minimum"],
                maximum=request["maximum"],
                curve=request["curve"],
                pickup=request["pickup"],
            )
            learned.normalize()
            self.midi_mapping_engine.replace_mappings(
                [*self.midi_mapping_engine.mappings, learned]
            )
            self._midi_learn_request = None
            self._midi_learn_last_event = (
                f"{device_id} · ch {channel + 1} · {message.upper()} {number} "
                f"→ {learned.target}"
            )
            self.events.publish(
                "performance.midi.learned",
                mapping=learned.to_dict(),
                description=self._midi_learn_last_event,
            )
            return
        for target, mapped in self.midi_mapping_engine.process(
            device_id, message, channel, number, value, self._midi_target_values()
        ):
            self._apply_midi_target(target, mapped)

    def _apply_midi_target(self, target: str, value: float) -> bool:
        if target.startswith("scene.trigger."):
            scene_id = target.removeprefix("scene.trigger.")
            active = float(value) > 0.0
            was_active = self._midi_scene_trigger_state.get(target, False)
            self._midi_scene_trigger_state[target] = active
            if active and not was_active:
                return self.schedule_performance_scene(scene_id)
            return False
        if target.startswith("performance_macro."):
            macro_id = target.removeprefix("performance_macro.")
            if macro_id not in PERF_MACRO_IDS:
                return False
            self.set_performance_macro_value(macro_id, value, hold_seconds=1.5)
            return True
        if target.startswith("macro."):
            name = target.removeprefix("macro.")
            if not name or not name.replace("_", "").isalnum():
                return False
            return self.submit_control_event(
                ControlEvent(
                    "macro.set",
                    "midi",
                    {"name": name, "value": max(0.0, min(1.0, value))},
                )
            )
        if target == "transport.tempo":
            return self.submit_control_event(
                ControlEvent(
                    "transport.tempo", "midi", {"bpm": max(20.0, min(300.0, value))}
                )
            )
        if target == "scene.intensity":
            return self.submit_control_event(
                ControlEvent(
                    "scene.intensity", "midi", {"intensity": max(0.0, min(1.0, value))}
                )
            )
        if target.startswith("layer."):
            remainder = target.removeprefix("layer.")
            layer_id, separator, parameter = remainder.partition(".")
            if not separator:
                return False
            layer = self.composition.get_layer(layer_id)
            if layer is None or layer.locked:
                return False
            return self._set_layer_modifier_target(layer_id, parameter, value)
        if target.startswith(("master.", "automation.")):
            return self._set_modulation_target(target, value)
        return False

    def capture_performance_scene(
        self,
        scene_id: str,
        label: str = "",
        quantization: Quantization = "bar",
        cue: str = "",
        tags: list[str] | None = None,
        transition: dict[str, Any] | None = None,
    ) -> PerformanceScene:
        """Capture a complete VJ scene without copying source media or runtime handles."""
        scene_id = str(scene_id).strip()
        if not scene_id:
            raise ValueError("Scene ID cannot be empty.")
        cue = str(cue).strip()[:128]
        duplicate_cue = next(
            (
                scene
                for existing_id, scene in self.performance_scenes.items()
                if existing_id != scene_id
                and cue
                and scene.cue.casefold() == cue.casefold()
            ),
            None,
        )
        if duplicate_cue is not None:
            raise ValueError(
                f"OSC cue '{cue}' is already assigned to scene '{duplicate_cue.label}'."
            )

        existing = self.performance_scenes.get(scene_id)
        selected_transition = (
            dict(transition)
            if isinstance(transition, dict)
            else dict(existing.transition) if existing else None
        )
        selected_tags = (
            list(tags)
            if tags is not None
            else (list(existing.tags) if existing else [])
        )
        snapshot = {
            "schema_version": 2,
            "composition": self.composition.to_dict(),
            "decks": [deck.to_dict() for deck in self.decks.values()],
            "effects": self.effects.to_dict(),
            "automation_settings": self.automation.settings.to_dict(),
            "transport": self.transport.to_dict(),
            "performance_control": {
                "intensity": self.performance_control.intensity,
                "macros": dict(self.performance_control.macros),
            },
            "modulation_routes": self.modulation.to_dict(),
            "modulator_bank": self.modulator_bank.to_dict(),
            "performance_macros": self.performance_macro_engine.to_dict(),
            "palette": self.active_palette,
        }
        scene = PerformanceScene(
            scene_id,
            label or scene_id.replace("_", " ").title(),
            snapshot,
            quantization=quantization,
            cue=cue,
            tags=selected_tags,
            transition=selected_transition
            or {
                "duration": 0.0,
                "curve": "smoothstep",
                "discrete": "cut",
            },
        )
        scene.normalize()
        self.performance_scenes[scene.scene_id] = scene
        self.events.publish(
            "performance.scene_bank.updated",
            scene_id=scene.scene_id,
            label=scene.label,
            layer_count=len(self.composition.layers),
            deck_count=len(self.decks),
        )
        return scene

    def schedule_performance_scene(
        self,
        scene_id: str,
        morph_seconds: float | None = None,
    ) -> bool:
        """Recall a scene immediately or at the selected internal/external clock boundary."""
        scene = self.performance_scenes.get(str(scene_id))
        if scene is None:
            return False
        requested_duration = (
            scene.transition.get("duration", 0.0)
            if morph_seconds is None
            else morph_seconds
        )
        duration = max(0.0, min(60.0, float(requested_duration)))
        if scene.quantization == "immediate":
            return self.recall_performance_scene(scene.scene_id, morph_seconds=duration)

        internal_clock = self.transport.running and not self.transport.paused
        external_clock = (
            self.performance_control.source_id == "sonic_pi"
            and self.performance_control.transport_running
            and not self.performance_control.transport_paused
        )
        if internal_clock:
            self._pending_scene_morph_seconds[scene.scene_id] = duration
            self.transport.schedule_scene(
                scene.scene_id,
                self.performance_control.intensity,
                quantization=scene.quantization,
            )
        elif external_clock:
            current_bar = max(1, int(self.performance_control.bar_index))
            current_beat = max(0, int(self.performance_control.beat_index))
            beats_per_bar = max(1, int(self.performance_control.beats_per_bar))
            if scene.quantization == "beat":
                if current_beat + 1 < beats_per_bar:
                    due_bar, due_beat = current_bar, current_beat + 1
                else:
                    due_bar, due_beat = current_bar + 1, 0
            elif scene.quantization == "bar":
                due_bar, due_beat = current_bar + 1, 0
            else:
                phrase_bars = max(1, int(self.transport.phrase_bars))
                due_bar = ((current_bar - 1) // phrase_bars + 1) * phrase_bars + 1
                due_beat = 0
            self._pending_external_scene_recall[scene.scene_id] = {
                "due_bar": float(due_bar),
                "due_beat": float(due_beat),
                "morph_seconds": duration,
            }
        else:
            return self.recall_performance_scene(scene.scene_id, morph_seconds=duration)

        self.events.publish(
            "performance.scene.scheduled",
            scene_id=scene.scene_id,
            quantization=scene.quantization,
            morph_seconds=duration,
        )
        return True

    def _fire_due_external_scene_recall(self) -> None:
        if not self._pending_external_scene_recall:
            return
        current_bar = max(0, int(self.performance_control.bar_index))
        current_beat = max(0, int(self.performance_control.beat_index))
        due = []
        for scene_id, request in self._pending_external_scene_recall.items():
            due_bar = int(request["due_bar"])
            due_beat = int(request["due_beat"])
            if (current_bar, current_beat) >= (due_bar, due_beat):
                due.append((scene_id, float(request["morph_seconds"])))
        for scene_id, duration in due:
            self._pending_external_scene_recall.pop(scene_id, None)
            self.recall_performance_scene(scene_id, morph_seconds=duration)

    def trigger_performance_scene_cue(self, cue: str) -> bool:
        """Resolve a user scene by its OSC cue, scene ID or exact display label."""
        key = str(cue).strip().casefold()
        if not key:
            return False
        matches = [
            scene
            for scene in self.performance_scenes.values()
            if key
            in {
                scene.cue.casefold(),
                scene.scene_id.casefold(),
                scene.label.casefold(),
            }
        ]
        if len(matches) != 1:
            if len(matches) > 1:
                _LOG.warning(
                    "Scene cue '%s' is ambiguous; no scene was triggered.", cue
                )
            return False
        return self.schedule_performance_scene(matches[0].scene_id)

    @staticmethod
    def _scene_compatibility_key(snapshot: dict[str, Any]) -> tuple[Any, ...]:
        composition_data = snapshot.get("composition", {})
        if not isinstance(composition_data, dict):
            return ()
        layers = composition_data.get("layers", [])
        if not isinstance(layers, list):
            return ()
        signature = []
        for raw in layers:
            if not isinstance(raw, dict):
                continue
            signature.append(
                (
                    str(raw.get("id", "")),
                    str(raw.get("source_type", "")),
                    str(raw.get("generator_type") or ""),
                    str(raw.get("overlay_kind") or ""),
                )
            )
        return (
            int(composition_data.get("width", 0)),
            int(composition_data.get("height", 0)),
            tuple(sorted(signature)),
        )

    def compatible_performance_scenes(self) -> list[PerformanceScene]:
        current = {"composition": self.composition.to_dict()}
        key = self._scene_compatibility_key(current)
        return [
            scene
            for scene in self.performance_scenes.values()
            if scene.scene_id and self._scene_compatibility_key(scene.snapshot) == key
        ]

    def random_performance_scene(self) -> PerformanceScene | None:
        """Choose a random scene with the same layer topology as the current composition."""
        candidates = self.compatible_performance_scenes()
        if not candidates:
            self.events.publish("performance.scene.random.empty")
            return None
        scene = random.choice(candidates)
        if self.schedule_performance_scene(scene.scene_id):
            self.events.publish(
                "performance.scene.random.selected", scene_id=scene.scene_id
            )
            return scene
        return None

    def remove_performance_scene(self, scene_id: str) -> bool:
        scene_id = str(scene_id)
        removed = self.performance_scenes.pop(scene_id, None) is not None
        self._pending_scene_morph_seconds.pop(scene_id, None)
        self._pending_external_scene_recall.pop(scene_id, None)
        self._midi_scene_trigger_state.pop(f"scene.trigger.{scene_id}", None)
        if removed:
            self.events.publish("performance.scene_bank.updated", scene_id=scene_id)
        return removed

    def _restore_scene_decks(self, values: object) -> None:
        """Restore saved deck assignments while respecting live deck locks and missing media."""
        if not isinstance(values, list):
            return
        for state in values:
            if not isinstance(state, dict):
                continue
            deck_id = str(state.get("id", ""))
            deck = self.decks.get(deck_id)
            if deck is None or deck.locked:
                continue
            media_path = state.get("path")
            if not media_path:
                deck.close()
                self._frame_snapshots.pop(deck_id, None)
                continue
            source = Path(str(media_path)).expanduser()
            if not source.is_file():
                _LOG.warning(
                    "VJ scene %s references missing media for %s: %s; keeping current deck source",
                    state.get("id", "unknown"),
                    deck_id,
                    source,
                )
                self.events.publish(
                    "performance.scene.media_missing",
                    deck_id=deck_id,
                    path=str(source),
                )
                continue
            try:
                deck.load(
                    source,
                    asset_id=state.get("asset_id"),
                    collection_id=state.get("collection_id"),
                    segment_start=float(state.get("segment_start", 0.0)),
                    segment_end=state.get("segment_end"),
                    loop=bool(state.get("loop", True)),
                )
                if not bool(state.get("playing", True)):
                    deck.pause()
                self._frame_snapshots.pop(deck_id, None)
            except (OSError, TypeError, ValueError) as exc:
                _LOG.warning("Could not restore scene deck %s: %s", deck_id, exc)

    def _restore_scene_modulators(self, snapshot: dict[str, Any]) -> None:
        bank_state = snapshot.get("modulator_bank")
        if isinstance(bank_state, dict):
            self.modulator_bank.load_dict(bank_state)
            self.modulator_bank_engine.reset()
        macro_state = snapshot.get("performance_macros")
        if isinstance(macro_state, list):
            self.performance_macro_engine.load_dict(macro_state)
            self._sanitize_performance_macro_sources()
        routes = snapshot.get("modulation_routes")
        if isinstance(routes, list):
            self.modulation.load_dict(routes)
            known_sources = {
                f"modulator.{definition.modulator_id}"
                for definition in self.modulator_bank.list_modulators()
            }
            self.modulation.routes = [
                route
                for route in self.modulation.routes
                if (
                    not route.source_id.startswith("modulator.")
                    or route.source_id in known_sources
                )
            ]
            self.modulation.reset_runtime()
        install_default_performance_macro_routes(self.modulation)

    def recall_performance_scene(
        self,
        scene_id: str,
        morph_seconds: float = 0.0,
    ) -> bool:
        scene = self.performance_scenes.get(str(scene_id))
        if scene is None:
            return False
        composition_data = scene.snapshot.get("composition")
        if not isinstance(composition_data, dict):
            return False
        try:
            candidate = Composition.from_dict(composition_data)
        except (TypeError, ValueError, KeyError) as exc:
            _LOG.warning(
                "VJ scene %s has invalid composition data: %s", scene.scene_id, exc
            )
            return False

        # Capture numeric start values before replacing the scene. Existing layer IDs
        # are morphed where target types are compatible; discrete payloads switch now.
        start_values = self._midi_target_values() if morph_seconds > 0.0 else {}
        for current in self.composition.layers:
            if not current.locked:
                continue
            # Locked layers keep their live visual identity when a scene snapshot
            # replaces the rest of the composition.
            visual_object = self.composition.visual_object_for_layer(current.id)
            candidate.replace_layer(current, visual_object=visual_object)

        self.composition = candidate
        self._bind_music_intelligence()
        self.layer_manager = LayerManager(self.composition, self.events)
        self.visual_mutation_adapter.set_layer_manager(self.layer_manager)
        self.automation.update_layers(self.composition.layers)
        install_default_performance_macro_modifiers(self.composition.layers)
        self.performance_modifier_engine.reset()
        self._restore_scene_decks(scene.snapshot.get("decks"))
        self._clear_overlays()
        for layer in self.composition.layers:
            if layer.source_type == "overlay":
                try:
                    self._attach_overlay_layer(layer)
                except Exception as exc:
                    _LOG.warning(
                        "Could not restore scene overlay %s: %s", layer.name, exc
                    )

        if isinstance(scene.snapshot.get("effects"), dict):
            loaded = EffectSettings.from_dict(scene.snapshot["effects"])
            for key, value in loaded.to_dict().items():
                setattr(self.effects, key, value)
        if isinstance(scene.snapshot.get("automation_settings"), dict):
            allowed = AutomationSettings.__dataclass_fields__
            values = {
                key: value
                for key, value in scene.snapshot["automation_settings"].items()
                if key in allowed
            }
            settings = AutomationSettings(**values)
            settings.normalize()
            self.automation.settings = settings
        transport_settings = scene.snapshot.get("transport")
        if isinstance(transport_settings, dict):
            try:
                self.transport.load_settings(transport_settings)
            except (TypeError, ValueError):
                _LOG.warning(
                    "Skipping invalid transport settings in scene %s", scene.scene_id
                )
        self._restore_scene_modulators(scene.snapshot)

        palette = str(scene.snapshot.get("palette", self.active_palette))
        if palette in palette_names():
            self.active_palette = palette

        control_state = scene.snapshot.get("performance_control")
        if isinstance(control_state, dict):
            requested_intensity = float(
                control_state.get("intensity", self.performance_control.intensity)
            )
            self.performance_control.intensity = max(0.0, min(1.0, requested_intensity))
            macros = control_state.get("macros")
            if isinstance(macros, dict):
                for name, value in macros.items():
                    if name in self.performance_control.macros:
                        self.performance_control.macros[name] = max(
                            0.0, min(1.0, float(value))
                        )

        self._active_scene_morph = None
        if morph_seconds > 0.0:
            end_values = self._midi_target_values()
            common = start_values.keys() & end_values.keys()
            morph_start = {key: start_values[key] for key in common}
            morph_end = {key: end_values[key] for key in common}
            if morph_start:
                self._active_scene_morph = SceneMorph(
                    morph_start,
                    morph_end,
                    time.monotonic(),
                    max(0.01, min(60.0, float(morph_seconds))),
                    curve=str(scene.transition.get("curve", "smoothstep")),
                )
                for target, value in morph_start.items():
                    self._apply_midi_target(target, value)
        self.events.publish(
            "performance.scene.recalled",
            scene_id=scene.scene_id,
            morph_seconds=max(0.0, float(morph_seconds)),
            discrete_mode=scene.transition.get("discrete", "cut"),
            palette=self.active_palette,
        )
        return True

    def _tick_scene_morph(self) -> None:
        morph = self._active_scene_morph
        if morph is None:
            return
        fraction, values = morph.value()
        for target, value in values.items():
            self._apply_midi_target(target, value)
        if fraction >= 1.0:
            self._active_scene_morph = None
            self.events.publish("performance.scene.morph.completed")

    def save_performance_set(self, path: str | Path) -> Path:
        # Reuse project snapshot logic so per-layer/global modulation baselines
        # are restored in the package without changing the live performance.
        previous_project_path = self.current_project_path
        try:
            with tempfile.TemporaryDirectory(prefix="eli-m5-set-") as temp_dir:
                project_path = Path(temp_dir) / "snapshot.eliav"
                self.save_project(project_path)
                project = json.loads(project_path.read_text(encoding="utf-8"))
        finally:
            self.current_project_path = previous_project_path
        app_state = project.get("app_state", {})
        payload = PerformanceSetStore.build_payload(
            project.get("composition", {}),
            project.get("decks", []),
            app_state.get("effects", self.effects.to_dict()),
            app_state.get("automation_settings", self.automation.settings.to_dict()),
            app_state.get("performance_settings", {}),
            list(self.performance_scenes.values()),
            self.midi_mapping_engine.mappings,
        )
        destination = PerformanceSetStore.save(path, payload)
        self.events.publish("performance.set.saved", path=destination)
        return destination

    def load_performance_set(self, path: str | Path) -> None:
        # Validate the complete package and all control definitions before mutation.
        payload = PerformanceSetStore.load(path)
        scenes = {}
        for raw in payload.get("scenes", []):
            scene = PerformanceScene(**raw)
            scene.normalize()
            scenes[scene.scene_id] = scene
        mappings = [
            MIDIMapping.from_dict(raw) for raw in payload.get("midi_mappings", [])
        ]
        with tempfile.TemporaryDirectory(prefix="eli-m5-restore-") as temp_dir:
            staged_project = Path(temp_dir) / "restore.eliav"
            project_payload = {
                "format": "eli_lab_av_translator",
                "schema_version": 2,
                "project": {
                    "name": payload.get("metadata", {}).get("name", "Performance Set")
                },
                "composition": payload["composition"],
                "decks": payload.get("decks", []),
                "app_state": {
                    "effects": payload.get("effects", {}),
                    "automation_settings": payload.get("automation_settings", {}),
                    "performance_settings": payload.get("performance_settings", {}),
                },
            }
            staged_project.write_text(
                json.dumps(project_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.load_project(staged_project)
        # The staged project file is temporary; do not retain its deleted path or
        # let a later ordinary project-save action overwrite the .eliset package.
        self.current_project_path = None
        self.set_midi_mappings(mappings)
        self.performance_scenes = scenes
        self.events.publish("performance.set.loaded", path=Path(path).resolve())

    def stop_automation(self) -> None:
        self.automation.stop()
        self._automation_collection_id = None
        if self.performance_mode.enabled:
            self._performance_automation_armed = False
            self._performance_automation_owned = False
            self.performance_mode.set_automation_armed(False, False)
        self.events.publish("automation.stopped")

    def save_project(self, path: str | Path) -> Path:
        deck_states = [deck.to_dict() for deck in self.decks.values()]
        app_state = {
            "effects": self.effects.to_dict(),
            "automation_settings": self.automation.settings.to_dict(),
            "performance_settings": {
                "transport": self.transport.to_dict(),
                "audio_analysis": self.audio_capture.settings.to_dict(),
                "modulation_routes": self.modulation.to_dict(),
                "scene_profiles": self.scene_profiles.to_dict(),
                "active_palette": self.active_palette,
                "modulator_bank": self.modulator_bank.to_dict(),
                "performance_macros": self.performance_macro_engine.to_dict(),
                "midi_mappings": getattr(
                    getattr(self, "midi_mapping_engine", None), "to_dict", lambda: []
                )(),
                "performance_scenes": [
                    scene.to_dict()
                    for scene in getattr(self, "performance_scenes", {}).values()
                ],
                "performance_mode_plan": self.performance_mode.plan.to_dict(),
                "performance_timeline": self.performance_timeline.to_dict(),
            },
        }
        composition_snapshot = Composition.from_dict(self.composition.to_dict())
        if Path(path).name == "session-recovery.eliav":
            # A recovered session restores the editable show but never resumes live
            # devices, transport or autonomous modulation without operator action.
            performance_settings = app_state["performance_settings"]
            transport_settings = performance_settings.get("transport", {})
            transport_settings["running"] = False
            transport_settings["paused"] = False
            performance_settings["performance_mode_plan"] = {
                **performance_settings.get("performance_mode_plan", {}),
                "start_automation": False,
            }
            for deck_state in deck_states:
                deck_state["playing"] = False
                deck_state["paused"] = False
        if self.performance_mode.enabled:
            # Persist a ready-to-edit project, not a show that starts modulating
            # immediately on open. The saved Performance Mode button remains off.
            performance_settings = app_state["performance_settings"]
            for route in performance_settings.get("modulation_routes", []):
                if str(route.get("route_id", "")).startswith("auto-performance-"):
                    route["enabled"] = False
            bank_state = performance_settings.get("modulator_bank", {})
            for definition in bank_state.get("modulators", []):
                if str(definition.get("name", "")).startswith("AUTO ·"):
                    definition["enabled"] = False
            for layer in composition_snapshot.layers:
                for modifier in layer.performance_modifiers:
                    if str(modifier.get("name", "")).startswith("AUTO ·"):
                        modifier["enabled"] = False
        for (
            layer_id,
            target_id,
        ), base_value in self.performance_modifier_engine.base_values().items():
            layer = composition_snapshot.get_layer(layer_id)
            if layer is None:
                continue
            if target_id.startswith("layer."):
                field = target_id.split(".", 1)[1]
                if field in {"opacity", "rotation"}:
                    setattr(layer, field, float(base_value))
                elif field == "scale":
                    layer.scale = (float(base_value), float(base_value))
                elif field == "position_x":
                    layer.position = (float(base_value), layer.position[1])
                elif field == "position_y":
                    layer.position = (layer.position[0], float(base_value))
            elif target_id.startswith("layer_fx."):
                field = target_id.split(".", 1)[1]
                fx_settings = normalize_layer_effects(layer.layer_effects)
                if field in fx_settings and field not in {"enabled", "stages"}:
                    fx_settings[field] = float(base_value)
                    layer.layer_effects = normalize_layer_effects(fx_settings)
            elif target_id.startswith("generator.") and layer.generator_type:
                setting_key = self._generator_modifier_setting_key(
                    target_id.split(".", 1)[1]
                )
                if setting_key:
                    settings = normalize_settings(
                        layer.generator_type,
                        layer.generator_settings,
                    )
                    current = settings.get(setting_key)
                    settings[setting_key] = (
                        int(round(base_value))
                        if isinstance(current, int) and not isinstance(current, bool)
                        else float(base_value)
                    )
                    layer.generator_settings = normalize_settings(
                        layer.generator_type,
                        settings,
                    )
            elif target_id == "overlay.playback_speed":
                layer.overlay_speed = max(0.1, min(4.0, float(base_value)))
            elif target_id == "overlay.frame_hold":
                layer.overlay_frame_hold = max(1, min(24, int(round(base_value))))

        # The global modulation matrix also writes into the live composition.
        # Save its pre-modulation values so a project never opens on a random beat peak.
        selected_layer = composition_snapshot.get_layer(
            getattr(self, "_selected_layer_id", None) or ""
        )
        effect_state = app_state["effects"]
        automation_state = app_state["automation_settings"]
        for target_id, base_value in getattr(
            self, "_modulation_base_values", {}
        ).items():
            if target_id.startswith("master."):
                field = target_id.split(".", 1)[1]
                if field in effect_state:
                    effect_state[field] = base_value
            elif selected_layer is not None and target_id.startswith("selected_layer."):
                field = target_id.split(".", 1)[1]
                if field in {"opacity", "rotation"}:
                    setattr(selected_layer, field, float(base_value))
                elif field == "scale":
                    selected_layer.scale = (float(base_value), float(base_value))
                elif field == "position_x":
                    selected_layer.position = (
                        float(base_value),
                        selected_layer.position[1],
                    )
                elif field == "position_y":
                    selected_layer.position = (
                        selected_layer.position[0],
                        float(base_value),
                    )
            elif selected_layer is not None and target_id.startswith("generator."):
                setting_key = self._generator_modifier_setting_key(
                    target_id.split(".", 1)[1]
                )
                if setting_key and selected_layer.generator_type:
                    settings = normalize_settings(
                        selected_layer.generator_type,
                        selected_layer.generator_settings,
                    )
                    current = settings.get(setting_key)
                    settings[setting_key] = (
                        int(round(base_value))
                        if isinstance(current, int) and not isinstance(current, bool)
                        else float(base_value)
                    )
                    selected_layer.generator_settings = normalize_settings(
                        selected_layer.generator_type,
                        settings,
                    )
            elif selected_layer is not None and target_id == "overlay.playback_speed":
                selected_layer.overlay_speed = max(0.1, min(4.0, float(base_value)))
            elif selected_layer is not None and target_id == "overlay.frame_hold":
                selected_layer.overlay_frame_hold = max(
                    1, min(24, int(round(base_value)))
                )
            elif target_id.startswith("automation."):
                field = {
                    "automation.loop_probability": "loop_probability",
                    "automation.clip_switch_probability": "clip_switch_probability",
                    "automation.cut_interval": "min_cut_interval",
                    "automation.min_segment_seconds": "min_segment_seconds",
                    "automation.max_segment_seconds": "max_segment_seconds",
                    "automation.layout_interval": "min_layout_interval",
                    "automation.effect_interval": "min_effect_interval",
                    "automation.generator_interval": "min_generator_interval",
                }.get(target_id)
                if field in automation_state:
                    automation_state[field] = base_value

        saved_path = self.project_manager.save(
            path,
            composition_snapshot,
            deck_states,
            app_state=app_state,
        )
        self.current_project_path = saved_path
        self.events.publish("project.saved", path=saved_path)
        return saved_path

    def load_project(self, path: str | Path) -> None:
        if self.performance_mode.enabled:
            self.stop_performance_mode()
        self._pending_scene_morph_seconds.clear()
        self._pending_external_scene_recall.clear()
        self._active_scene_morph = None
        composition, deck_states = self.project_manager.load(path)
        self.control_events.clear()
        self.performance_control.reset()
        self._external_clock_bar_at = None
        self.transport.stop()
        self.transport.load_settings(
            {
                "bpm": 120.0,
                "beats_per_bar": 4,
                "phrase_bars": 4,
            }
        )
        self.audio_capture.update_settings(AudioAnalysisSettings())
        self.scene_profiles = SceneProfileRegistry()
        self.modulation.reset_runtime()
        self.performance_modifier_engine.reset()
        self._modulation_base_values.clear()
        self.automation.stop()
        self._clear_overlays()
        for deck in self.decks.values():
            deck.close()
            deck.locked = False

        self._frame_snapshots.clear()
        self.generator_raster_service.invalidate_missing(set())
        self.composition = composition
        self._bind_music_intelligence()
        self.layer_manager = LayerManager(self.composition, self.events)
        self.visual_mutation_adapter.set_layer_manager(self.layer_manager)
        self.automation.update_layers(self.composition.layers)
        install_default_performance_macro_modifiers(self.composition.layers)
        for layer in self.composition.layers:
            if layer.source_type == "overlay":
                try:
                    self._attach_overlay_layer(layer)
                except Exception as exc:
                    _LOG.warning("Could not restore overlay %s: %s", layer.name, exc)

        for state in deck_states:
            deck_id = str(state.get("id", ""))
            if deck_id not in self.decks:
                continue
            deck = self.decks[deck_id]
            deck.set_loop(bool(state.get("loop", True)))
            deck.locked = bool(state.get("locked", False))
            media_path = state.get("path")
            if media_path and Path(media_path).exists():
                deck.load(
                    str(media_path),
                    asset_id=state.get("asset_id"),
                    collection_id=state.get("collection_id"),
                    segment_start=float(state.get("segment_start", 0.0)),
                    segment_end=state.get("segment_end"),
                    loop=bool(state.get("loop", True)),
                )
                if not bool(state.get("playing", True)):
                    deck.pause()
            elif media_path:
                _LOG.warning("Project media is missing: %s", media_path)

        app_state = self.project_manager.last_app_state
        self.audio_capture.stop()
        self._audio_sources.clear()
        self._latest_audio_frame = None
        self.modulation.reset_runtime()
        self.modulator_bank = ModulatorBank()
        self.modulator_bank_engine.reset()
        self.performance_modifier_engine.reset()
        self._modulation_base_values.clear()
        self.performance_macro_engine.reset()
        performance_settings = app_state.get("performance_settings", {})
        if not isinstance(performance_settings, dict):
            performance_settings = {}
        self.performance_mode.plan = PerformanceModePlan()
        if isinstance(performance_settings, dict):
            if isinstance(performance_settings.get("performance_mode_plan"), dict):
                try:
                    self.performance_mode.plan = PerformanceModePlan(
                        **performance_settings["performance_mode_plan"]
                    )
                    self.performance_mode.plan.normalize()
                except (TypeError, ValueError):
                    _LOG.warning("Skipping invalid saved Performance Mode preferences")
            if isinstance(performance_settings.get("transport"), dict):
                self.transport.load_settings(performance_settings["transport"])
            if isinstance(performance_settings.get("audio_analysis"), dict):
                allowed_audio = AudioAnalysisSettings.__dataclass_fields__
                audio_values = {
                    key: value
                    for key, value in performance_settings["audio_analysis"].items()
                    if key in allowed_audio
                }
                self.update_audio_analysis_settings(
                    AudioAnalysisSettings(**audio_values)
                )
            self.modulation.load_dict(performance_settings.get("modulation_routes", []))
            install_default_performance_macro_routes(self.modulation)
            self.scene_profiles.load_dict(
                performance_settings.get("scene_profiles", [])
            )
            active_palette = str(
                performance_settings.get("active_palette", self.active_palette)
            )
            if active_palette in palette_names():
                self.active_palette = active_palette
            self.modulator_bank.load_dict(
                performance_settings.get("modulator_bank", {})
            )
            self.performance_macro_engine.load_dict(
                performance_settings.get("performance_macros", [])
            )
            self._sanitize_performance_macro_sources()
            self.performance_timeline.load_dict(
                performance_settings.get("performance_timeline", {})
            )
            self._timeline_external_anchor_bar = 1
            known_modulator_sources = {
                f"modulator.{definition.modulator_id}"
                for definition in self.modulator_bank.list_modulators()
            }
            self.modulation.routes = [
                route
                for route in self.modulation.routes
                if (
                    not route.source_id.startswith("modulator.")
                    or route.source_id in known_modulator_sources
                )
            ]
            self.modulation.reset_runtime()
        self.performance_control.bpm = self.transport.bpm
        self.performance_control.beats_per_bar = self.transport.beats_per_bar
        if isinstance(app_state.get("effects"), dict):
            loaded_effects = EffectSettings.from_dict(app_state["effects"])
            for key, value in loaded_effects.to_dict().items():
                setattr(self.effects, key, value)
        if isinstance(app_state.get("automation_settings"), dict):
            allowed = AutomationSettings.__dataclass_fields__
            values = {
                key: value
                for key, value in app_state["automation_settings"].items()
                if key in allowed
            }
            self.automation.settings = AutomationSettings(**values)
            self.automation.settings.normalize()

        self.midi_mapping_engine.load_dict(
            performance_settings.get("midi_mappings", [])
        )
        scenes = []
        for raw in performance_settings.get("performance_scenes", []):
            if isinstance(raw, dict):
                try:
                    scene = PerformanceScene(**raw)
                    scene.normalize()
                    scenes.append(scene)
                except (TypeError, ValueError):
                    _LOG.warning("Skipping invalid performance scene definition")
        self.performance_scenes = {scene.scene_id: scene for scene in scenes}
        self.current_project_path = Path(path).resolve()
        self.events.publish("project.loaded", path=self.current_project_path)

    def shutdown(self) -> None:
        if self.performance_mode.enabled:
            self.stop_performance_mode()
        self.generator_raster_service.shutdown()
        self.midi_input.stop()
        self.osc_receiver.stop()
        self.control_events.clear()
        self.audio_capture.shutdown()
        self.transport.stop()
        self.modulation.reset_runtime()
        self.automation.stop()
        self._clear_overlays()
        for deck in self.decks.values():
            deck.close()
        self.events.publish("application.shutdown")
        self.events.clear()
