from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import moderngl
import numpy as np

from core.composition import Composition
from core.offline_render import (
    AssetManifestEntry,
    FrameEvaluation,
    FrameRate,
    OfflineRenderContract,
    RenderResolution,
    canonical_sha256,
)
from effects.settings import EffectSettings

OFFLINE_GENERATOR_VERSIONS = {
    "geometry": "geometry-raster-v1",
    "text": "qt-text-raster-v1",
    "waveform": "waveform-raster-v1",
    "particles": "stateless-particle-shader-v1",
}
OFFLINE_COMPOSITOR_VERSION = "glsl330-compositor-v1"
OFFLINE_RENDERER_VERSION = "render-engine-explicit-time-v1"


def _normalized_effects(effects: EffectSettings | None) -> EffectSettings:
    return EffectSettings.from_dict((effects or EffectSettings()).to_dict())


def project_render_sha256(
    composition: Composition,
    effects: EffectSettings | None = None,
) -> str:
    """Hash the complete immutable visual state accepted by this renderer."""
    selected_effects = _normalized_effects(effects)
    return canonical_sha256(
        {
            "composition": composition.to_dict(),
            "effects": selected_effects.to_dict(),
        }
    )


def _used_generator_versions(composition: Composition) -> dict[str, str]:
    used = {
        str(layer.generator_type)
        for layer in composition.layers
        if layer.visible
        and layer.opacity > 0.0
        and layer.source_type == "generator"
    }
    versions = {
        f"generator.{kind}": OFFLINE_GENERATOR_VERSIONS[kind]
        for kind in sorted(used)
        if kind in OFFLINE_GENERATOR_VERSIONS
    }
    versions["rendering.compositor"] = OFFLINE_COMPOSITOR_VERSION
    versions["core.render_engine"] = OFFLINE_RENDERER_VERSION
    return versions


def validate_offline_composition(
    composition: Composition,
    effects: EffectSettings | None = None,
) -> None:
    """Reject runtime features that are not yet random-access deterministic."""
    unsupported: list[str] = []
    for layer in composition.layers:
        if not layer.visible or layer.opacity <= 0.0:
            continue
        if layer.source_type != "generator":
            unsupported.append(
                f"{layer.name}: source type {layer.source_type!r} has no "
                "timestamp-addressable offline source adapter"
            )
            continue
        if layer.generator_type == "particle_system_2":
            unsupported.append(
                f"{layer.name}: Particle System 2.0 is stateful and needs "
                "an exact reset/replay contract"
            )
        elif layer.generator_type not in OFFLINE_GENERATOR_VERSIONS:
            unsupported.append(
                f"{layer.name}: unsupported generator {layer.generator_type!r}"
            )

    selected_effects = _normalized_effects(effects)
    if (
        selected_effects.feedback_enabled
        and selected_effects.feedback_amount > 0.0001
    ):
        unsupported.append(
            "master temporal feedback requires a replay/checkpoint contract"
        )
    if selected_effects.feedback_delay_frames > 0:
        unsupported.append(
            "delayed feedback history requires a replay/checkpoint contract"
        )
    if selected_effects.displacement_source_id:
        unsupported.append(
            "master displacement source requires a frozen, frame-addressable "
            "source texture adapter"
        )

    if unsupported:
        raise ValueError(
            "Composition is outside the deterministic offline-render subset: "
            + "; ".join(unsupported)
        )


def build_offline_render_contract(
    composition: Composition,
    *,
    project_revision: str,
    frame_rate: FrameRate,
    frame_count: int,
    resolution: RenderResolution,
    output_profile: str,
    seed: int,
    effects: EffectSettings | None = None,
    assets: tuple[AssetManifestEntry, ...] = (),
    start_frame: int = 0,
) -> OfflineRenderContract:
    selected_effects = _normalized_effects(effects)
    validate_offline_composition(composition, selected_effects)
    return OfflineRenderContract(
        project_revision=project_revision,
        project_sha256=project_render_sha256(composition, selected_effects),
        frame_rate=frame_rate,
        frame_count=frame_count,
        start_frame=start_frame,
        resolution=resolution,
        output_profile=output_profile,
        seed=seed,
        assets=assets,
        generator_versions=_used_generator_versions(composition),
    )


class OffscreenSurfaceLease:
    """GUI-thread-created Qt surface that a worker-owned GL context can use.

    Qt requires QOffscreenSurface.create()/destroy() to run on the GUI thread
    on platforms where it is backed by a hidden QWindow. The surface can then
    be used by a QOpenGLContext owned by another thread.
    """

    def __init__(
        self,
        surface: Any,
        gui_thread_id: int,
        screen: Any | None = None,
        surface_format: Any | None = None,
    ) -> None:
        self.surface = surface
        self.screen = screen
        self.surface_format = surface_format
        self._gui_thread_id = gui_thread_id
        self._closed = False
        self._active_contexts = 0
        self._lock = threading.Lock()

    @classmethod
    def create(cls, reference_context: Any | None = None) -> OffscreenSurfaceLease:
        from PySide6.QtCore import QThread
        from PySide6.QtGui import (
            QGuiApplication,
            QOffscreenSurface,
            QOpenGLContext,
            QSurfaceFormat,
        )

        application = QGuiApplication.instance()
        if application is None:
            raise RuntimeError(
                "Create a QGuiApplication before creating the offline GL surface."
            )
        if QThread.currentThread() != application.thread():
            raise RuntimeError(
                "QOffscreenSurface must be created on the Qt GUI thread."
            )

        gui_thread_id = threading.get_ident()
        probe_context = None
        screen = (
            reference_context.screen()
            if reference_context is not None and reference_context.isValid()
            else None
        )
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            raise RuntimeError("No Qt screen is available for the offscreen GL surface.")

        if reference_context is not None and reference_context.isValid():
            actual_format = reference_context.format()
        else:
            requested = QSurfaceFormat()
            requested.setRenderableType(QSurfaceFormat.OpenGL)
            requested.setVersion(3, 3)
            requested.setProfile(QSurfaceFormat.CoreProfile)
            probe_context = QOpenGLContext()
            probe_context.setScreen(screen)
            probe_context.setFormat(requested)
            if not probe_context.create() or not probe_context.isValid():
                raise RuntimeError(
                    "Could not create a format-probe OpenGL context for the "
                    "offline surface."
                )
            actual_format = probe_context.format()

        if (actual_format.majorVersion(), actual_format.minorVersion()) < (3, 3):
            probe_context = None
            raise RuntimeError(
                "Offline rendering requires an OpenGL 3.3 context; the selected "
                "screen/context exposes "
                f"{actual_format.majorVersion()}.{actual_format.minorVersion()}."
            )

        surface = QOffscreenSurface()
        surface.setFormat(actual_format)
        surface.setScreen(screen)
        surface.create()
        # QOpenGLContext is a QObject; dropping the final Python reference
        # releases its native context. It has no destroy() method.
        probe_context = None
        if not surface.isValid():
            surface.destroy()
            raise RuntimeError("Qt could not create a valid offscreen surface.")
        return cls(surface, gui_thread_id, screen, surface.format())

    @property
    def gui_thread_id(self) -> int:
        return self._gui_thread_id

    @property
    def is_closed(self) -> bool:
        return self._closed

    def acquire_context(self) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("Cannot acquire a context from a closed surface lease.")
            self._active_contexts += 1

    def release_context(self) -> None:
        with self._lock:
            if self._active_contexts <= 0:
                raise RuntimeError("Offscreen surface context lease underflow.")
            self._active_contexts -= 1

    def close(self) -> None:
        if threading.get_ident() != self._gui_thread_id:
            raise RuntimeError(
                "QOffscreenSurface must be destroyed on the GUI thread."
            )
        with self._lock:
            if self._closed:
                return
            if self._active_contexts:
                raise RuntimeError(
                    "Cannot destroy the offscreen surface while offline GL "
                    "contexts are still active."
                )
            self.surface.destroy()
            self._closed = True

    def __enter__(self) -> OffscreenSurfaceLease:
        if self._closed:
            raise RuntimeError("Offscreen surface lease is already closed.")
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()


class OfflineOpenGLFrameRenderer:
    """Dedicated, unshared Qt/OpenGL context connected to AVTranslator's compositor.

    Construct this object in the thread that will render and destroy it in that
    same thread. Its QOffscreenSurface must be created/destroyed by the GUI
    thread through OffscreenSurfaceLease. No preview/projector GL object is
    shared with this renderer.
    """

    def __init__(
        self,
        composition: Composition,
        contract: OfflineRenderContract,
        surface_lease: OffscreenSurfaceLease,
        effects: EffectSettings | None = None,
    ) -> None:
        self._owner_thread_id = threading.get_ident()
        self.contract = contract
        self.composition = Composition.from_dict(composition.to_dict())
        self.effects = EffectSettings.from_dict(
            (effects or EffectSettings()).to_dict()
        )
        if not isinstance(surface_lease, OffscreenSurfaceLease) or surface_lease.is_closed:
            raise ValueError("An active OffscreenSurfaceLease is required.")
        self.surface_lease = surface_lease
        self.surface = surface_lease.surface
        self._qt_context = None
        self._engine = None
        self._target_texture = None
        self._target_framebuffer = None
        self._closed = False
        self._lease_acquired = False

        validate_offline_composition(self.composition, self.effects)
        expected_hash = project_render_sha256(self.composition, self.effects)
        if expected_hash != contract.project_sha256:
            raise ValueError(
                "Composition/effect snapshot does not match the render manifest."
            )

        required_versions = _used_generator_versions(self.composition)
        provided_versions = dict(contract.generator_versions)
        missing_or_changed = {
            key: value
            for key, value in required_versions.items()
            if provided_versions.get(key) != value
        }
        if missing_or_changed:
            raise ValueError(
                "Render manifest has missing or incompatible renderer/generator "
                f"versions: {missing_or_changed}"
            )

        try:
            from PySide6.QtGui import QOpenGLContext

            surface_lease.acquire_context()
            self._lease_acquired = True
            if (
                threading.get_ident() != surface_lease.gui_thread_id
                and not QOpenGLContext.supportsThreadedOpenGL()
            ):
                raise RuntimeError(
                    "This Qt platform/driver does not support OpenGL rendering "
                    "outside the GUI thread."
                )
            self._qt_context = QOpenGLContext()
            self._qt_context.setScreen(surface_lease.screen)
            self._qt_context.setFormat(surface_lease.surface_format)
            if not self._qt_context.create() or not self._qt_context.isValid():
                raise RuntimeError("Could not create the dedicated offline GL context.")
            actual = self._qt_context.format()
            if (actual.majorVersion(), actual.minorVersion()) < (3, 3):
                raise RuntimeError(
                    "Offline GL context is below OpenGL 3.3: "
                    f"{actual.majorVersion()}.{actual.minorVersion()}."
                )
            if not self._qt_context.makeCurrent(self.surface):
                raise RuntimeError("Could not make the offline GL context current.")

            from core.render_engine import RenderEngine

            self._engine = RenderEngine(strict_generators=True)
            self._engine.initialize()
            self._target_texture = self._engine.context.texture(
                (contract.resolution.width, contract.resolution.height),
                components=4,
                dtype="f1",
            )
            self._target_texture.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self._target_framebuffer = self._engine.context.framebuffer(
                color_attachments=[self._target_texture]
            )
        except Exception:
            self.close()
            raise

    def _assert_owner_thread(self) -> None:
        if threading.get_ident() != self._owner_thread_id:
            raise RuntimeError(
                "OfflineOpenGLFrameRenderer must be used only from its context "
                "owner thread."
            )
        if self._closed:
            raise RuntimeError("Offline OpenGL renderer is closed.")

    def render_frame(self, evaluation: FrameEvaluation) -> np.ndarray:
        self._assert_owner_thread()
        if self._engine is None or self._target_framebuffer is None:
            raise RuntimeError("Offline OpenGL renderer is not initialized.")
        expected = self.contract.frame_evaluation(evaluation.frame_index)
        if evaluation != expected:
            raise ValueError(
                "Frame evaluation does not belong to this renderer's immutable "
                "render contract."
            )
        if (
            evaluation.resolution != self.contract.resolution
            or evaluation.frame_rate != self.contract.frame_rate
        ):
            raise ValueError("Frame evaluation timebase/resolution changed mid-render.")

        self._engine.render(
            self.composition,
            frames={},
            target_fbo=int(self._target_framebuffer.glo),
            width=self.contract.resolution.width,
            height=self.contract.resolution.height,
            effects=self.effects,
            time_seconds=evaluation.time_seconds,
        )
        self._engine.context.finish()
        raw = self._target_framebuffer.read(
            components=4,
            alignment=1,
            dtype="f1",
        )
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(
            (
                self.contract.resolution.height,
                self.contract.resolution.width,
                4,
            )
        )
        # OpenGL readback starts at the lower-left; PNG rows are top-to-bottom.
        return np.flipud(frame).copy()

    def close(self) -> None:
        if self._closed:
            return
        if threading.get_ident() != self._owner_thread_id:
            raise RuntimeError(
                "Offline OpenGL resources must be released on the context owner thread."
            )
        try:
            if self._target_framebuffer is not None:
                self._target_framebuffer.release()
                self._target_framebuffer = None
            if self._target_texture is not None:
                self._target_texture.release()
                self._target_texture = None
            if self._engine is not None:
                self._engine.release()
                self._engine = None
        finally:
            try:
                if self._qt_context is not None:
                    context = self._qt_context
                    self._qt_context = None
                    context.doneCurrent()
                    del context
            finally:
                if self._lease_acquired:
                    self.surface_lease.release_context()
                    self._lease_acquired = False
                self._closed = True

    def __enter__(self) -> OfflineOpenGLFrameRenderer:
        self._assert_owner_thread()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()



def render_composition_sequence(
    composition: Composition,
    contract: OfflineRenderContract,
    surface_lease: OffscreenSurfaceLease,
    output_dir: str | Path,
    *,
    effects: EffectSettings | None = None,
    resume: bool = False,
    cancel_check: Callable[[], bool] | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
):
    """Render a frozen composition through its own GL context into a PNG sequence."""
    from rendering.offline_sequence import render_image_sequence

    with OfflineOpenGLFrameRenderer(
        composition,
        contract,
        surface_lease,
        effects=effects,
    ) as renderer:
        return render_image_sequence(
            contract,
            renderer,
            output_dir,
            resume=resume,
            cancel_check=cancel_check,
            progress_callback=progress_callback,
        )
