"""Per-output GPU texture histories for Layer-routed temporal FX."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any

import moderngl

MAX_LAYER_FEEDBACK_LAYERS = 8
MAX_LAYER_FEEDBACK_FRAMES = 5
MAX_LAYER_FEEDBACK_FRAME_BYTES = 8 * 1024 * 1024
MAX_LAYER_FEEDBACK_TOTAL_BYTES = 40 * 1024 * 1024

_DTYPE_BYTES = {
    "f1": 1,
    "f2": 2,
    "f4": 4,
    "i1": 1,
    "i2": 2,
    "i4": 4,
    "u1": 1,
    "u2": 2,
    "u4": 4,
}


@dataclass(slots=True)
class LayerTextureFrame:
    timestamp: float
    texture: Any
    nbytes: int


@dataclass(slots=True)
class _LayerTextureHistory:
    signature: tuple[tuple[int, int], int, str]
    frames: deque[LayerTextureFrame]
    source_glo: int | None = None
    source_framebuffer: Any | None = None


class LayerFeedbackBank:
    """Bounded, GPU-only delayed texture history scoped to one GL context.

    The bank copies source textures with a cached source framebuffer and
    Context.copy_framebuffer; it never reads pixels back to CPU memory.
    Construct one bank per Compositor/output. Every copied texture is created
    and released by that same context.
    """

    def __init__(
        self,
        context: Any,
        *,
        max_layers: int = MAX_LAYER_FEEDBACK_LAYERS,
        max_frames: int = MAX_LAYER_FEEDBACK_FRAMES,
        max_frame_bytes: int = MAX_LAYER_FEEDBACK_FRAME_BYTES,
        max_total_bytes: int = MAX_LAYER_FEEDBACK_TOTAL_BYTES,
    ) -> None:
        self.context = context
        self.max_layers = max(1, min(MAX_LAYER_FEEDBACK_LAYERS, int(max_layers)))
        self.max_frames = max(1, min(MAX_LAYER_FEEDBACK_FRAMES, int(max_frames)))
        self.max_frame_bytes = max(1, min(MAX_LAYER_FEEDBACK_FRAME_BYTES, int(max_frame_bytes)))
        self.max_total_bytes = max(
            1,
            min(MAX_LAYER_FEEDBACK_TOTAL_BYTES, int(max_total_bytes)),
        )
        self._histories: dict[str, _LayerTextureHistory] = {}
        self._total_bytes = 0

    @property
    def total_bytes(self) -> int:
        return self._total_bytes

    @property
    def layer_count(self) -> int:
        return len(self._histories)

    def frame_count(self, layer_id: str) -> int:
        history = self._histories.get(str(layer_id))
        return len(history.frames) if history is not None else 0

    def _texture_signature(self, source: Any) -> tuple[tuple[int, int], int, str]:
        size = (int(source.size[0]), int(source.size[1]))
        components = int(source.components)
        dtype = str(source.dtype)
        return size, components, dtype

    def _frame_size(self, signature: tuple[tuple[int, int], int, str]) -> int:
        (width, height), components, dtype = signature
        bytes_per_component = _DTYPE_BYTES.get(dtype)
        if bytes_per_component is None:
            raise ValueError(f"Unsupported feedback texture dtype: {dtype}")
        return width * height * components * bytes_per_component

    def _release_frame(self, frame: LayerTextureFrame) -> None:
        self._total_bytes = max(0, self._total_bytes - frame.nbytes)
        frame.texture.release()

    def _evict_oldest(self) -> bool:
        oldest: tuple[float, str] | None = None
        for layer_id, history in self._histories.items():
            if not history.frames:
                continue
            candidate = (history.frames[0].timestamp, layer_id)
            if oldest is None or candidate < oldest:
                oldest = candidate
        if oldest is None:
            return False
        history = self._histories[oldest[1]]
        self._release_frame(history.frames.popleft())
        if not history.frames:
            if history.source_framebuffer is not None:
                history.source_framebuffer.release()
                history.source_framebuffer = None
            history.source_glo = None
            self._histories.pop(oldest[1], None)
        return True

    def texture(self, layer_id: str, delay_frames: int = 1) -> Any | None:
        """Return a same-context texture; delay=1 means the latest prior frame."""
        history = self._histories.get(str(layer_id))
        delay = max(1, min(self.max_frames, int(delay_frames)))
        if history is None or len(history.frames) < delay:
            return None
        return history.frames[-delay].texture

    def record(self, layer_id: str, source: Any, timestamp: float) -> bool:
        """GPU-copy one source frame into the Layer's bounded history ring."""
        key = str(layer_id).strip()
        stamp = float(timestamp)
        if not key:
            raise ValueError("Layer feedback requires a non-empty Layer ID.")
        if not math.isfinite(stamp):
            raise ValueError("Layer feedback timestamp must be finite.")
        source_context = getattr(source, "ctx", self.context)
        if source_context is not self.context:
            raise ValueError("Source texture belongs to a different GL context.")
        signature = self._texture_signature(source)
        frame_bytes = self._frame_size(signature)
        if frame_bytes > self.max_frame_bytes or frame_bytes > self.max_total_bytes:
            return False

        history = self._histories.get(key)
        if history is not None and history.signature != signature:
            self.reset(key)
            history = None
        if history is not None and history.frames:
            if stamp <= history.frames[-1].timestamp:
                return False
        elif history is None and len(self._histories) >= self.max_layers:
            return False

        # Make room before allocating the next GPU texture. Eviction can remove
        # this Layer's final frame, so re-fetch its history before FBO setup.
        if history is not None:
            while history.frames and len(history.frames) >= self.max_frames:
                self._release_frame(history.frames.popleft())
        while self._total_bytes + frame_bytes > self.max_total_bytes:
            if not self._evict_oldest():
                return False

        history = self._histories.get(key)
        if history is None:
            if len(self._histories) >= self.max_layers:
                return False
            history = _LayerTextureHistory(signature, deque())
            self._histories[key] = history

        source_glo = int(source.glo)
        copied = None
        try:
            if history.source_glo != source_glo:
                if history.source_framebuffer is not None:
                    history.source_framebuffer.release()
                history.source_framebuffer = self.context.framebuffer(
                    color_attachments=[source]
                )
                history.source_glo = source_glo

            copied = self.context.texture(
                signature[0],
                signature[1],
                dtype=signature[2],
            )
            copied.filter = (moderngl.LINEAR, moderngl.LINEAR)
            copied.repeat_x = False
            copied.repeat_y = False
            self.context.copy_framebuffer(copied, history.source_framebuffer)
        except Exception:
            if copied is not None:
                copied.release()
            self.reset(key)
            raise

        history.frames.append(LayerTextureFrame(stamp, copied, frame_bytes))
        self._total_bytes += frame_bytes
        return True
    def reset(self, layer_id: str) -> None:
        history = self._histories.pop(str(layer_id), None)
        if history is not None:
            while history.frames:
                self._release_frame(history.frames.popleft())
            if history.source_framebuffer is not None:
                history.source_framebuffer.release()
                history.source_framebuffer = None

    def invalidate_source(self, source: Any) -> tuple[str, ...]:
        """Reset histories using a source texture that is about to be replaced."""
        source_glo = int(source.glo)
        invalidated: list[str] = []
        for layer_id, history in tuple(self._histories.items()):
            if history.source_glo == source_glo:
                invalidated.append(layer_id)
                self.reset(layer_id)
        return tuple(invalidated)

    def prune(self, active_layer_ids: set[str]) -> None:
        active = {str(value) for value in active_layer_ids}
        for layer_id in tuple(self._histories):
            if layer_id not in active:
                self.reset(layer_id)

    def release(self) -> None:
        for layer_id in tuple(self._histories):
            self.reset(layer_id)
        self._total_bytes = 0
