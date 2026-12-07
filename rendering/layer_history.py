"""Bounded output-local histories for temporal material stages."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

MAX_LAYER_HISTORY_COUNT = 8
MAX_LAYER_HISTORY_FRAMES = 5
MAX_LAYER_HISTORY_FRAME_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_HISTORY_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class HistoryFrame:
    timestamp: float
    pixels: np.ndarray

    @property
    def nbytes(self) -> int:
        return int(self.pixels.nbytes)


class LayerHistoryBank:
    """One bank per Compositor/output; no Qt or GL resources are stored here.

    A history is keyed by Layer ID. The bank limits Layer count, frame count,
    frame size and total bytes. It provides the data/lifecycle contract needed
    by routed echo and stutter stages; the current global feedback pass remains
    a separate output-level mechanism.
    """

    def __init__(
        self,
        *,
        max_layers: int = MAX_LAYER_HISTORY_COUNT,
        max_frames: int = MAX_LAYER_HISTORY_FRAMES,
        max_frame_bytes: int = MAX_LAYER_HISTORY_FRAME_BYTES,
        max_total_bytes: int = MAX_OUTPUT_HISTORY_BYTES,
    ) -> None:
        self.max_layers = max(1, min(MAX_LAYER_HISTORY_COUNT, int(max_layers)))
        self.max_frames = max(1, min(MAX_LAYER_HISTORY_FRAMES, int(max_frames)))
        self.max_frame_bytes = max(
            4, min(MAX_LAYER_HISTORY_FRAME_BYTES, int(max_frame_bytes))
        )
        self.max_total_bytes = max(
            self.max_frame_bytes,
            min(MAX_OUTPUT_HISTORY_BYTES, int(max_total_bytes)),
        )
        self._histories: dict[str, deque[HistoryFrame]] = {}
        self._frozen: set[str] = set()
        self._total_bytes = 0

    @property
    def total_bytes(self) -> int:
        return self._total_bytes

    @property
    def layer_count(self) -> int:
        return len(self._histories)

    def frozen(self, layer_id: str) -> bool:
        return str(layer_id) in self._frozen

    def append(
        self,
        layer_id: str,
        pixels: np.ndarray,
        timestamp: float,
    ) -> bool:
        key = str(layer_id).strip()
        stamp = float(timestamp)
        if not key:
            raise ValueError("Layer history requires a non-empty Layer ID.")
        if not math.isfinite(stamp):
            raise ValueError("Layer history timestamp must be finite.")
        frame = np.asarray(pixels)
        if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] != 4:
            raise ValueError("Layer history frames must be uint8 RGBA arrays.")
        if frame.nbytes > self.max_frame_bytes:
            raise ValueError("Layer history frame exceeds its per-frame byte limit.")
        if key in self._frozen:
            return False
        current_history = self._histories.get(key)
        if current_history and stamp <= current_history[-1].timestamp:
            return False
        if key not in self._histories:
            if len(self._histories) >= self.max_layers:
                raise RuntimeError("Layer history bank reached its Layer limit.")
            self._histories[key] = deque()

        detached = np.ascontiguousarray(frame).copy()
        detached.setflags(write=False)
        entry = HistoryFrame(stamp, detached)
        history = self._histories[key]
        while history and (
            len(history) >= self.max_frames
            or self._total_bytes + entry.nbytes > self.max_total_bytes
        ):
            removed = history.popleft()
            self._total_bytes -= removed.nbytes
        while self._total_bytes + entry.nbytes > self.max_total_bytes:
            oldest_key = self._oldest_layer()
            if oldest_key is None:
                raise RuntimeError("Layer history bank cannot satisfy its byte limit.")
            removed = self._histories[oldest_key].popleft()
            self._total_bytes -= removed.nbytes
        history.append(entry)
        self._total_bytes += entry.nbytes
        return True

    def frame(self, layer_id: str, delay_frames: int = 1) -> np.ndarray | None:
        """Return a detached frame, where delay_frames=1 means previous frame."""
        key = str(layer_id)
        history = self._histories.get(key)
        delay = int(delay_frames)
        if (
            history is None
            or delay < 1
            or delay > self.max_frames
            or len(history) < delay
        ):
            return None
        return history[-delay].pixels.copy()

    def freeze(self, layer_id: str, frozen: bool = True) -> None:
        key = str(layer_id)
        if key not in self._histories:
            return
        if frozen:
            self._frozen.add(key)
        else:
            self._frozen.discard(key)

    def reset(self, layer_id: str) -> None:
        key = str(layer_id)
        history = self._histories.get(key)
        if history is not None:
            self._total_bytes -= sum(frame.nbytes for frame in history)
            history.clear()
        self._frozen.discard(key)

    def remove(self, layer_id: str) -> None:
        key = str(layer_id)
        history = self._histories.pop(key, None)
        if history is not None:
            self._total_bytes -= sum(frame.nbytes for frame in history)
        self._frozen.discard(key)

    def prune(self, active_layer_ids: set[str]) -> None:
        active = {str(value) for value in active_layer_ids}
        for key in tuple(self._histories):
            if key not in active:
                self.remove(key)

    def release(self) -> None:
        self._histories.clear()
        self._frozen.clear()
        self._total_bytes = 0

    def _oldest_layer(self) -> str | None:
        candidates = [
            (history[0].timestamp, key)
            for key, history in self._histories.items()
            if history
        ]
        return min(candidates)[1] if candidates else None
