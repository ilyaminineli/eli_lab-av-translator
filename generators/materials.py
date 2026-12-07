from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

MAX_VECTOR_PATHS = 12
MAX_FLOW_SEGMENTS = 256
MAX_VECTOR_SEGMENTS = MAX_FLOW_SEGMENTS
MAX_VECTOR_POINTS = 2_048
MAX_MATERIAL_STAGES = 8
MAX_MATERIAL_PIXELS = 2_073_600
MAX_HISTORY_FRAMES = 8
MAX_HISTORY_BYTES = 32 * 1024 * 1024

MATERIAL_STAGE_TYPES = frozenset(
    {"threshold", "posterize", "halftone", "grain", "erosion", "displacement"}
)


@dataclass(frozen=True)
class VectorStroke:
    """A normalized vector path whose identity is independent of its variation seed."""

    path_id: str
    points: tuple[tuple[float, float], ...]
    closed: bool = False
    seed: int = 0
    motif_id: str | None = None

    def __post_init__(self) -> None:
        if not self.path_id or len(self.path_id) > 128:
            raise ValueError("Vector path identity must contain 1–128 characters.")
        if self.motif_id is not None and (
            not str(self.motif_id).strip() or len(str(self.motif_id)) > 128
        ):
            raise ValueError("Vector motif identity must contain 1–128 characters.")
        if isinstance(self.seed, bool) or not 0 <= int(self.seed) <= 2**31 - 1:
            raise ValueError("Vector path seed must be an unsigned 31-bit integer.")
        if not 2 <= len(self.points) <= MAX_VECTOR_POINTS:
            raise ValueError("Vector paths must contain 2–2048 points.")
        for point in self.points:
            if len(point) != 2 or any(
                not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0
                for value in point
            ):
                raise ValueError("Vector path points must be finite normalized coordinates.")


def cubic_bezier(
    control_points: tuple[tuple[float, float], ...] | list[tuple[float, float]],
    *,
    segments: int = 96,
) -> np.ndarray:
    """Evaluate a cubic Bézier curve as normalized XY coordinates."""
    if len(control_points) != 4:
        raise ValueError("A cubic Bézier curve requires exactly four control points.")
    if isinstance(segments, bool) or not 2 <= int(segments) <= MAX_FLOW_SEGMENTS:
        raise ValueError(f"segments must be between 2 and {MAX_FLOW_SEGMENTS}.")
    points = np.asarray(control_points, dtype=np.float64)
    if points.shape != (4, 2) or not np.isfinite(points).all():
        raise ValueError("Bézier control points must be four finite XY pairs.")
    if np.any(points < 0.0) or np.any(points > 1.0):
        raise ValueError("Bézier control points must be normalized to [0, 1].")
    t = np.linspace(0.0, 1.0, int(segments), dtype=np.float64)[:, None]
    one_minus = 1.0 - t
    curve = (
        one_minus**3 * points[0]
        + 3.0 * one_minus**2 * t * points[1]
        + 3.0 * one_minus * t**2 * points[2]
        + t**3 * points[3]
    )
    return np.ascontiguousarray(curve, dtype=np.float32)


def build_bezier_paths(
    seed: int,
    *,
    path_count: int = 6,
    segments: int = 96,
    motif_id: str | None = None,
) -> tuple[VectorStroke, ...]:
    """Build reproducible curves with motif-stable path IDs across seed variations."""
    if isinstance(seed, bool) or not 0 <= int(seed) <= 2**31 - 1:
        raise ValueError("seed must be an unsigned 31-bit integer.")
    if isinstance(path_count, bool) or not 1 <= int(path_count) <= MAX_VECTOR_PATHS:
        raise ValueError(f"path_count must be between 1 and {MAX_VECTOR_PATHS}.")
    identity = str(motif_id or "standalone").strip()
    if not identity or len(identity) > 96:
        raise ValueError("motif_id must contain 1–96 characters when supplied.")
    curves: list[VectorStroke] = []
    rng = np.random.default_rng(int(seed))
    for index in range(int(path_count)):
        start = rng.uniform(0.08, 0.92, size=2)
        end = rng.uniform(0.08, 0.92, size=2)
        first = rng.uniform(0.08, 0.92, size=2)
        second = rng.uniform(0.08, 0.92, size=2)
        coordinates = cubic_bezier(
            (tuple(start), tuple(first), tuple(second), tuple(end)),
            segments=segments,
        )
        curves.append(
            VectorStroke(
                path_id=f"bezier-v1:{identity}:{index:02d}",
                points=tuple((float(x), float(y)) for x, y in coordinates),
                seed=int(seed),
                motif_id=identity if motif_id is not None else None,
            )
        )
    return tuple(curves)



def transform_stroke(
    stroke: VectorStroke,
    *,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    rotation_degrees: float = 0.0,
    translate_x: float = 0.0,
    translate_y: float = 0.0,
) -> VectorStroke:
    """Apply a bounded center-relative affine variation without changing identity.

    Geometry remains in normalized canvas coordinates. Points outside the unit
    square are clipped, and the original motif/path IDs and seed are preserved.
    """
    values = (scale_x, scale_y, rotation_degrees, translate_x, translate_y)
    if any(not math.isfinite(float(value)) for value in values):
        raise ValueError("Vector transform values must be finite.")
    sx = max(0.05, min(2.0, float(scale_x)))
    sy = max(0.05, min(2.0, float(scale_y)))
    angle = math.radians(max(-360.0, min(360.0, float(rotation_degrees))))
    tx = max(-1.0, min(1.0, float(translate_x)))
    ty = max(-1.0, min(1.0, float(translate_y)))
    cosine, sine = math.cos(angle), math.sin(angle)
    points = np.asarray(stroke.points, dtype=np.float64) - 0.5
    points *= np.array([sx, sy], dtype=np.float64)
    rotated = np.column_stack(
        (
            points[:, 0] * cosine - points[:, 1] * sine,
            points[:, 0] * sine + points[:, 1] * cosine,
        )
    )
    rotated += np.array([0.5 + tx, 0.5 + ty], dtype=np.float64)
    rotated = np.clip(rotated, 0.0, 1.0)
    return VectorStroke(
        path_id=stroke.path_id,
        points=tuple((float(x), float(y)) for x, y in rotated),
        closed=stroke.closed,
        seed=stroke.seed,
        motif_id=stroke.motif_id,
    )

def _clip_line(
    first: np.ndarray, second: np.ndarray, width: float, height: float
) -> tuple[np.ndarray, np.ndarray] | None:
    """Clip a line segment to the image rectangle with Liang–Barsky."""
    dx, dy = second - first
    p = (-dx, dx, -dy, dy)
    q = (first[0], width - first[0], first[1], height - first[1])
    lower, upper = 0.0, 1.0
    for p_value, q_value in zip(p, q, strict=True):
        if abs(float(p_value)) < 1e-12:
            if q_value < 0:
                return None
            continue
        ratio = float(q_value / p_value)
        if p_value < 0:
            lower = max(lower, ratio)
        else:
            upper = min(upper, ratio)
        if lower > upper:
            return None
    return first + lower * (second - first), first + upper * (second - first)


def hatch_segments(
    width: int,
    height: int,
    *,
    spacing: float = 24.0,
    angle_degrees: float = 45.0,
    max_segments: int = MAX_VECTOR_POINTS,
) -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
    """Return bounded, clipped normalized hatch lines for printmaking materials."""
    width, height = max(1, int(width)), max(1, int(height))
    spacing = max(4.0, min(128.0, float(spacing)))
    max_segments = max(1, min(MAX_VECTOR_POINTS, int(max_segments)))
    angle = math.radians(float(angle_degrees) % 180.0)
    direction = np.array([math.cos(angle), math.sin(angle)], dtype=np.float64)
    normal = np.array([-direction[1], direction[0]], dtype=np.float64)
    center = np.array([width / 2.0, height / 2.0], dtype=np.float64)
    span = math.hypot(width, height)
    offset_count = max(1, min(max_segments, int(math.ceil(span / spacing)) + 1))
    offsets = np.linspace(-span / 2.0, span / 2.0, offset_count, dtype=np.float64)
    result = []
    for offset in offsets[:max_segments]:
        origin = center + normal * offset
        clipped = _clip_line(
            origin - direction * span,
            origin + direction * span,
            float(width - 1),
            float(height - 1),
        )
        if clipped is None:
            continue
        start, end = clipped
        result.append(
            (
                (
                    float(np.clip(start[0] / width, 0.0, 1.0)),
                    float(np.clip(start[1] / height, 0.0, 1.0)),
                ),
                (
                    float(np.clip(end[0] / width, 0.0, 1.0)),
                    float(np.clip(end[1] / height, 0.0, 1.0)),
                ),
            )
        )
    return tuple(result)


@dataclass(frozen=True)
class MaterialStage:
    """One ordered printmaking operation; identity and random seed are authored."""

    stage_id: str
    kind: str
    amount: float = 0.5
    seed: int = 0
    enabled: bool = True

    def normalize(self) -> MaterialStage:
        if not self.stage_id or len(self.stage_id) > 64:
            raise ValueError("Material stage ID must contain 1–64 characters.")
        if self.kind not in MATERIAL_STAGE_TYPES:
            raise ValueError(f"Unsupported material stage: {self.kind}")
        if not math.isfinite(float(self.amount)):
            raise ValueError("Material stage amount must be finite.")
        if isinstance(self.seed, bool) or not 0 <= int(self.seed) <= 2**31 - 1:
            raise ValueError("Material stage seed must be an unsigned 31-bit integer.")
        return MaterialStage(
            stage_id=str(self.stage_id),
            kind=str(self.kind),
            amount=max(0.0, min(1.0, float(self.amount))),
            seed=int(self.seed),
            enabled=bool(self.enabled),
        )


def normalize_material_stages(raw_stages: object) -> tuple[MaterialStage, ...]:
    """Normalize at most eight ordered stages without losing authored stage IDs."""
    if not isinstance(raw_stages, list | tuple):
        return ()
    stages: list[MaterialStage] = []
    used_ids: set[str] = set()
    for index, raw in enumerate(raw_stages[:MAX_MATERIAL_STAGES]):
        if isinstance(raw, MaterialStage):
            stage = raw
        elif isinstance(raw, dict):
            kind = str(raw.get("kind", raw.get("type", ""))).strip()
            stage_id = str(raw.get("stage_id", f"{kind}-{index + 1}")).strip()
            try:
                amount = float(raw.get("amount", 0.5))
                seed = int(raw.get("seed", 0))
            except (TypeError, ValueError, OverflowError):
                continue
            stage = MaterialStage(
                stage_id=stage_id,
                kind=kind,
                amount=amount,
                seed=seed,
                enabled=bool(raw.get("enabled", True)),
            )
        else:
            continue
        stage = stage.normalize()
        stage_id = stage.stage_id
        if stage_id in used_ids:
            raise ValueError(f"Duplicate material stage ID: {stage_id}")
        used_ids.add(stage_id)
        stages.append(stage)
    return tuple(stages)


def _shift_without_wrap(array: np.ndarray, dx: int, dy: int) -> np.ndarray:
    height, width = array.shape[:2]
    padded = np.pad(
        array,
        ((abs(dy), abs(dy)), (abs(dx), abs(dx)), (0, 0)),
        mode="edge",
    )
    y_start = abs(dy) + dy
    x_start = abs(dx) + dx
    return padded[y_start : y_start + height, x_start : x_start + width]


def apply_material_stages(
    pixels: np.ndarray,
    stages: object,
    *,
    seed: int = 0,
) -> np.ndarray:
    """Apply a deterministic bounded CPU reference stack to an RGB/RGBA uint8 image.

    This is intended for authored previews, offline rendering and golden fixtures.
    It is not a per-frame live-render substitute for the GPU compositor.
    """
    frame = np.asarray(pixels)
    if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] not in (3, 4):
        raise ValueError("Material input must be an HxWx3 or HxWx4 uint8 array.")
    height, width = frame.shape[:2]
    if height < 1 or width < 1 or height * width > MAX_MATERIAL_PIXELS:
        raise ValueError(
            f"Material image must contain 1–{MAX_MATERIAL_PIXELS} pixels."
        )
    if isinstance(seed, bool) or not 0 <= int(seed) <= 2**31 - 1:
        raise ValueError("seed must be an unsigned 31-bit integer.")
    output = np.ascontiguousarray(frame.copy())
    alpha = output[:, :, 3:4].copy() if output.shape[2] == 4 else None
    stages_normalized = normalize_material_stages(stages)
    if len(stages_normalized) > MAX_MATERIAL_STAGES:
        raise ValueError(f"At most {MAX_MATERIAL_STAGES} material stages are allowed.")

    for index, stage in enumerate(stages_normalized):
        if not stage.enabled or stage.amount <= 0.0:
            continue
        rgb = output[:, :, :3].astype(np.float32) / 255.0
        luma = (
            rgb[:, :, 0] * 0.2126
            + rgb[:, :, 1] * 0.7152
            + rgb[:, :, 2] * 0.0722
        )
        amount = stage.amount
        if stage.kind == "threshold":
            binary = (luma >= (0.5 + (amount - 0.5) * 0.8)).astype(np.float32)
            rgb = rgb * (1.0 - amount) + binary[:, :, None] * amount
        elif stage.kind == "posterize":
            levels = max(2, round(16.0 - 14.0 * amount))
            rgb = np.floor(np.clip(rgb, 0.0, 1.0) * levels + 0.5) / levels
        elif stage.kind == "halftone":
            yy, xx = np.indices((height, width), dtype=np.float32)
            cell = max(4.0, 8.0 + amount * 24.0)
            pattern = 0.5 + 0.5 * np.cos(
                (xx / cell) * math.tau
            ) * np.cos((yy / cell) * math.tau)
            dots = (luma >= pattern).astype(np.float32)
            rgb = rgb * (1.0 - amount) + dots[:, :, None] * amount
        elif stage.kind == "grain":
            rng = np.random.default_rng((int(seed) ^ stage.seed ^ index) & 0x7FFFFFFF)
            noise = rng.normal(0.0, amount * 0.09, size=(height, width, 1))
            rgb = rgb + noise
        elif stage.kind == "erosion":
            padded = np.pad(luma, 1, mode="edge")
            neighbourhood = [
                padded[1 + dy : 1 + dy + height, 1 + dx : 1 + dx + width]
                for dy in (-1, 0, 1)
                for dx in (-1, 0, 1)
            ]
            minimum = np.minimum.reduce(neighbourhood)
            scale = np.minimum(1.0, minimum / np.maximum(luma, 1e-4))
            rgb = rgb * (1.0 - amount) + (rgb * scale[:, :, None]) * amount
        elif stage.kind == "displacement":
            maximum = max(1, min(12, round(amount * 12.0)))
            dx = (stage.seed % (2 * maximum + 1)) - maximum
            dy = ((stage.seed // 7) % (2 * maximum + 1)) - maximum
            shifted = _shift_without_wrap(output[:, :, :3], dx, dy).astype(np.float32) / 255.0
            rgb = rgb * (1.0 - amount) + shifted * amount
        output[:, :, :3] = np.clip(rgb * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
    if alpha is not None:
        output[:, :, 3:4] = alpha
    return output


class TemporalMaterialHistory:
    """A bounded CPU history for offline previews; instantiate once per output owner."""

    def __init__(
        self,
        *,
        max_frames: int = MAX_HISTORY_FRAMES,
        max_bytes: int = MAX_HISTORY_BYTES,
    ) -> None:
        self.max_frames = max(1, min(MAX_HISTORY_FRAMES, int(max_frames)))
        self.max_bytes = max(1, min(MAX_HISTORY_BYTES, int(max_bytes)))
        self._frames: list[np.ndarray] = []
        self._bytes = 0
        self.frozen = False

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    @property
    def byte_count(self) -> int:
        return self._bytes

    def push(self, pixels: np.ndarray, *, paused: bool = False) -> bool:
        if paused or self.frozen:
            return False
        frame = np.asarray(pixels)
        if frame.dtype != np.uint8 or frame.ndim != 3 or frame.shape[2] not in (3, 4):
            raise ValueError("History frames must be HxWx3 or HxWx4 uint8 arrays.")
        if frame.nbytes > self.max_bytes:
            raise ValueError("One history frame exceeds the configured byte budget.")
        stored = np.ascontiguousarray(frame.copy())
        while self._frames and (
            len(self._frames) >= self.max_frames
            or self._bytes + stored.nbytes > self.max_bytes
        ):
            removed = self._frames.pop(0)
            self._bytes -= removed.nbytes
        self._frames.append(stored)
        self._bytes += stored.nbytes
        return True

    def sample(self, delay_frames: int = 0) -> np.ndarray | None:
        delay = max(0, min(self.max_frames - 1, int(delay_frames)))
        index = len(self._frames) - 1 - delay
        if index < 0:
            return None
        return self._frames[index].copy()

    def freeze(self, value: bool = True) -> None:
        self.frozen = bool(value)

    def reset(self) -> None:
        self._frames.clear()
        self._bytes = 0
        self.frozen = False
