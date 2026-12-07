from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

PERCEPTUAL_CONTEXT_SCHEMA_VERSION = 1
PERCEPTUAL_METRIC_SCHEMA_VERSION = 1
PERCEPTUAL_TARGET_SCHEMA_VERSION = 1

MAX_SCENE_OBJECTS = 128
MAX_SAFE_REGIONS = 8
MAX_RASTER_GRID_WIDTH = 64
MAX_RASTER_GRID_HEIGHT = 64
MAX_RASTER_SAMPLES = MAX_RASTER_GRID_WIDTH * MAX_RASTER_GRID_HEIGHT
MAX_METRICS = 32
MAX_TARGETS = 32

# Match the exact VisualObject.role vocabulary in core.visual_model.
ROLES = frozenset(
    {
        "foreground_anchor",
        "foreground_accent",
        "foreground_motif",
        "midground_motion",
        "midground_structure",
        "background_environment",
        "background_memory",
        "transition_material",
        "spatial_boundary",
        "latent_object",
        "negative_space",
        "unassigned",
    }
)
ROLE_METRIC_GROUPS = {
    "foreground": (
        "foreground_role_fraction",
        ("foreground_anchor", "foreground_motif"),
    ),
    "midground": (
        "midground_role_fraction",
        ("midground_motion", "midground_structure"),
    ),
    "background": (
        "background_role_fraction",
        ("background_environment", "background_memory"),
    ),
    "accent": (
        "accent_role_fraction",
        ("foreground_accent", "transition_material"),
    ),
    "latent": ("latent_role_fraction", ("latent_object",)),
    "spatial_boundary": (
        "spatial_boundary_role_fraction",
        ("spatial_boundary",),
    ),
    "negative_space": (
        "negative_space_role_fraction",
        ("negative_space",),
    ),
    "unassigned": ("unassigned_role_fraction", ("unassigned",)),
}
ROLE_SALIENCE_WEIGHTS = {
    "foreground_anchor": 1.0,
    "foreground_motif": 0.95,
    "foreground_accent": 0.9,
    "midground_motion": 0.68,
    "midground_structure": 0.62,
    "background_environment": 0.4,
    "background_memory": 0.35,
    "transition_material": 0.75,
    "spatial_boundary": 0.55,
    "latent_object": 0.15,
    "negative_space": 0.1,
    "unassigned": 0.5,
}
METRIC_UNITS = {
    "screen_coverage": "normalized_screen_area",
    "approximate_overlap": "normalized_overlapping_screen_area",
    "negative_space_estimate": "normalized_screen_area",
    "dominant_object_salience": "normalized_relative_salience",
    "luminance_contrast_range": "normalized_luminance_range",
    "mean_luminance": "normalized_luminance",
    "edge_activity": "normalized_edge_difference",
    "texture_activity": "normalized_local_variance",
    "motion_activity": "normalized_frame_difference",
    "text_safe_region_compliance": "ratio_of_text_objects",
    "text_legibility_proxy": "normalized_legibility_proxy",
    "foreground_role_fraction": "ratio_of_visible_objects",
    "midground_role_fraction": "ratio_of_visible_objects",
    "background_role_fraction": "ratio_of_visible_objects",
    "accent_role_fraction": "ratio_of_visible_objects",
    "latent_role_fraction": "ratio_of_visible_objects",
    "spatial_boundary_role_fraction": "ratio_of_visible_objects",
    "negative_space_role_fraction": "ratio_of_visible_objects",
    "unassigned_role_fraction": "ratio_of_visible_objects",
    "visible_object_count": "objects",
}


def _content_revision_token(
    canvas_width: int,
    canvas_height: int,
    objects: tuple[PerceptualObjectSample, ...],
) -> int:
    payload = json.dumps(
        {
            "canvas": [canvas_width, canvas_height],
            "objects": [asdict(item) for item in objects],
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    token = int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")
    return token or 1


def _identifier(value: object, label: str, maximum: int = 128) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string.")
    result = value.strip()
    if not result or len(result) > maximum:
        raise ValueError(f"{label} must be non-empty and at most {maximum} characters.")
    return result


def _number(
    value: object,
    label: str,
    low: float | None = None,
    high: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite.")
    if low is not None and result < low:
        raise ValueError(f"{label} is below its permitted range.")
    if high is not None and result > high:
        raise ValueError(f"{label} is above its permitted range.")
    return result


def _unit(value: object, label: str) -> float:
    return _number(value, label, 0.0, 1.0)


@dataclass(frozen=True)
class NormalizedRect:
    """A logical-canvas rectangle. Bounds may extend beyond 0..1 before clipping."""

    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        for name in ("x", "y"):
            object.__setattr__(self, name, _number(getattr(self, name), name, -8.0, 8.0))
        for name in ("width", "height"):
            object.__setattr__(
                self, name, _number(getattr(self, name), name, 0.0, 16.0)
            )

    @property
    def x1(self) -> float:
        return self.x + self.width

    @property
    def y1(self) -> float:
        return self.y + self.height

    @property
    def area(self) -> float:
        return self.width * self.height

    def clipped(self) -> NormalizedRect | None:
        left = max(0.0, self.x)
        top = max(0.0, self.y)
        right = min(1.0, self.x1)
        bottom = min(1.0, self.y1)
        if right <= left or bottom <= top:
            return None
        return NormalizedRect(left, top, right - left, bottom - top)

    def contains(self, other: NormalizedRect, *, tolerance: float = 1e-9) -> bool:
        return (
            other.x >= self.x - tolerance
            and other.y >= self.y - tolerance
            and other.x1 <= self.x1 + tolerance
            and other.y1 <= self.y1 + tolerance
        )


@dataclass(frozen=True)
class SafeRegion:
    region_id: str
    bounds: NormalizedRect
    purpose: str = "text_and_primary_content"

    def __post_init__(self) -> None:
        object.__setattr__(self, "region_id", _identifier(self.region_id, "Safe region ID"))
        if not isinstance(self.bounds, NormalizedRect):
            raise ValueError("Safe region bounds must be a NormalizedRect.")
        if not isinstance(self.purpose, str) or not self.purpose.strip():
            raise ValueError("Safe region purpose must be non-empty text.")
        clipped = self.bounds.clipped()
        if clipped is None or clipped.area <= 0.0:
            raise ValueError("Safe region must intersect the logical canvas.")


@dataclass(frozen=True)
class OutputProfile:
    output_profile_id: str
    width: int
    height: int
    refresh_hz: float | None = None
    safe_regions: tuple[SafeRegion, ...] = ()
    minimum_text_height_pixels: float | None = None
    minimum_text_contrast_ratio: float | None = None
    calibration_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "output_profile_id", _identifier(self.output_profile_id, "Output profile ID")
        )
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 16384:
                raise ValueError(f"Output profile {name} must be within 1..16384.")
        if self.refresh_hz is not None:
            object.__setattr__(
                self, "refresh_hz", _number(self.refresh_hz, "Output refresh rate", 1.0, 1000.0)
            )
        regions = tuple(self.safe_regions)
        if len(regions) > MAX_SAFE_REGIONS or any(
            not isinstance(item, SafeRegion) for item in regions
        ):
            raise ValueError(f"Output profile is limited to {MAX_SAFE_REGIONS} safe regions.")
        if len({item.region_id for item in regions}) != len(regions):
            raise ValueError("Safe region IDs must be unique.")
        object.__setattr__(self, "safe_regions", regions)
        if self.minimum_text_height_pixels is not None:
            object.__setattr__(
                self,
                "minimum_text_height_pixels",
                _number(self.minimum_text_height_pixels, "Minimum text height", 1.0, 2048.0),
            )
        if self.minimum_text_contrast_ratio is not None:
            object.__setattr__(
                self,
                "minimum_text_contrast_ratio",
                _number(
                    self.minimum_text_contrast_ratio,
                    "Minimum text contrast ratio",
                    1.0,
                    21.0,
                ),
            )
        if self.calibration_id:
            object.__setattr__(
                self, "calibration_id", _identifier(self.calibration_id, "Calibration ID")
            )


@dataclass(frozen=True)
class PerceptualObjectSample:
    object_id: str
    layer_id: str
    role: str
    material: str
    bounds: NormalizedRect
    visible: bool = True
    opacity: float = 1.0
    z_index: int = 0
    luminance: float | None = None
    edge_activity: float | None = None
    texture_activity: float | None = None
    motion_activity: float | None = None
    hint_confidence: float = 0.35
    is_text: bool = False
    text_height_pixels: float | None = None
    text_contrast_ratio: float | None = None

    def __post_init__(self) -> None:
        for name in ("object_id", "layer_id", "role", "material"):
            object.__setattr__(self, name, _identifier(getattr(self, name), name))
        if self.role not in ROLES:
            raise ValueError(f"Unsupported perceptual role: {self.role}.")
        if not isinstance(self.bounds, NormalizedRect):
            raise ValueError("Perceptual object bounds must be a NormalizedRect.")
        if not isinstance(self.visible, bool) or not isinstance(self.is_text, bool):
            raise ValueError("Perceptual object visibility/text flags must be boolean.")
        object.__setattr__(self, "opacity", _unit(self.opacity, "Object opacity"))
        if isinstance(self.z_index, bool) or not isinstance(self.z_index, int):
            raise ValueError("Object z_index must be an integer.")
        for name in ("luminance", "edge_activity", "texture_activity", "motion_activity"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _unit(value, name))
        object.__setattr__(self, "hint_confidence", _unit(self.hint_confidence, "Hint confidence"))
        if self.text_height_pixels is not None:
            object.__setattr__(
                self,
                "text_height_pixels",
                _number(self.text_height_pixels, "Text height", 0.0, 8192.0),
            )
        if self.text_contrast_ratio is not None:
            object.__setattr__(
                self,
                "text_contrast_ratio",
                _number(self.text_contrast_ratio, "Text contrast ratio", 1.0, 21.0),
            )


@dataclass(frozen=True)
class PerceptualRasterEvidence:
    """Bounded downsampled evidence, not a retained image or renderer resource."""

    source_id: str
    width: int
    height: int
    resolution: tuple[int, int]
    luminance_samples: tuple[float, ...]
    confidence: float
    motion_samples: tuple[float, ...] = ()
    captured_at_monotonic_seconds: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "source_id", _identifier(self.source_id, "Raster evidence source ID")
        )
        for name in ("width", "height"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 1 <= value <= MAX_RASTER_GRID_WIDTH
            ):
                raise ValueError(f"Raster grid {name} must be within 1..{MAX_RASTER_GRID_WIDTH}.")
        if self.width * self.height > MAX_RASTER_SAMPLES:
            raise ValueError("Raster evidence exceeds its sample budget.")
        if (
            not isinstance(self.resolution, (tuple, list))
            or len(self.resolution) != 2
            or any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in self.resolution)
        ):
            raise ValueError("Raster source resolution must be a positive width/height pair.")
        object.__setattr__(self, "resolution", tuple(self.resolution))
        luminance = tuple(
            _unit(value, "Raster luminance sample")
            for value in self.luminance_samples
        )
        if len(luminance) != self.width * self.height:
            raise ValueError("Luminance grid sample count does not match its dimensions.")
        motion = tuple(_unit(value, "Raster motion sample") for value in self.motion_samples)
        if motion and len(motion) != self.width * self.height:
            raise ValueError("Motion grid sample count does not match its dimensions.")
        object.__setattr__(self, "luminance_samples", luminance)
        object.__setattr__(self, "motion_samples", motion)
        object.__setattr__(self, "confidence", _unit(self.confidence, "Raster evidence confidence"))
        object.__setattr__(
            self,
            "captured_at_monotonic_seconds",
            _number(self.captured_at_monotonic_seconds, "Raster capture time", 0.0),
        )


@dataclass(frozen=True)
class PerceptualSceneSnapshot:
    scene_id: str
    composition_revision: int
    canvas_width: int
    canvas_height: int
    output_profile: OutputProfile
    objects: tuple[PerceptualObjectSample, ...]
    captured_at_monotonic_seconds: float
    raster_evidence: PerceptualRasterEvidence | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "scene_id", _identifier(self.scene_id, "Scene ID"))
        for name in ("composition_revision", "canvas_width", "canvas_height"):
            value = getattr(self, name)
            minimum = 0 if name == "composition_revision" else 1
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise ValueError(f"{name} must be an integer >= {minimum}.")
        if self.canvas_width > 16384 or self.canvas_height > 16384:
            raise ValueError("Canvas dimensions exceed the bounded limit.")
        if not isinstance(self.output_profile, OutputProfile):
            raise ValueError("Perceptual snapshot needs a typed OutputProfile.")
        objects = tuple(self.objects)
        if len(objects) > MAX_SCENE_OBJECTS or any(
            not isinstance(item, PerceptualObjectSample) for item in objects
        ):
            raise ValueError(f"Perceptual snapshot is limited to {MAX_SCENE_OBJECTS} objects.")
        if len({item.object_id for item in objects}) != len(objects):
            raise ValueError("Perceptual object IDs must be unique.")
        if len({item.layer_id for item in objects}) != len(objects):
            raise ValueError("Perceptual Layer IDs must be unique.")
        object.__setattr__(self, "objects", objects)
        object.__setattr__(
            self,
            "captured_at_monotonic_seconds",
            _number(self.captured_at_monotonic_seconds, "Snapshot capture time", 0.0),
        )
        if self.raster_evidence is not None and not isinstance(
            self.raster_evidence, PerceptualRasterEvidence
        ):
            raise ValueError("Raster evidence must be typed or None.")
        if (
            self.raster_evidence is not None
            and self.raster_evidence.captured_at_monotonic_seconds
            > self.captured_at_monotonic_seconds + 0.25
        ):
            raise ValueError("Raster evidence timestamp is later than the snapshot.")

    @classmethod
    def from_composition(
        cls,
        composition: object,
        *,
        scene_id: str,
        output_profile: OutputProfile,
        captured_at_monotonic_seconds: float,
        raster_evidence: PerceptualRasterEvidence | None = None,
    ) -> PerceptualSceneSnapshot:
        """Read the existing Composition/Layer/VisualObject model without mutation."""
        layers = getattr(composition, "layers", None)
        if not isinstance(layers, list):
            raise ValueError("Composition must expose a layer list.")
        if len(layers) > MAX_SCENE_OBJECTS:
            raise ValueError("Composition exceeds the C2 perceptual object bound.")
        samples: list[PerceptualObjectSample] = []
        for layer in layers:
            layer_id = str(getattr(layer, "id", "")).strip()
            lookup = getattr(composition, "visual_object_for_layer", None)
            visual_object = lookup(layer_id) if callable(lookup) else None
            object_id = str(
                getattr(visual_object, "object_id", "")
                or getattr(layer, "visual_object_id", "")
                or layer_id
            )
            role = str(getattr(visual_object, "role", "unassigned") or "unassigned")
            if role not in ROLES:
                role = "unassigned"
            position = tuple(getattr(layer, "position", (0.5, 0.5)))
            scale = tuple(getattr(layer, "scale", (1.0, 1.0)))
            rotation = float(getattr(layer, "rotation", 0.0))
            bounds = transformed_layer_bounds(position, scale, rotation)
            settings = getattr(layer, "generator_settings", {})
            settings = settings if isinstance(settings, dict) else {}
            hints = settings.get("perceptual_hints", {})
            hints = hints if isinstance(hints, dict) else {}
            luminance = _color_luminance(settings.get("primary_color"))
            samples.append(
                PerceptualObjectSample(
                    object_id=object_id,
                    layer_id=layer_id,
                    role=role,
                    material=str(
                        getattr(
                            visual_object,
                            "material",
                            getattr(layer, "source_type", "unspecified"),
                        )
                    ),
                    bounds=bounds,
                    visible=bool(getattr(layer, "visible", True)),
                    opacity=float(getattr(layer, "opacity", 1.0)),
                    z_index=int(getattr(layer, "z_index", 0)),
                    luminance=luminance,
                    edge_activity=hints.get("edge_activity"),
                    texture_activity=hints.get("texture_activity"),
                    motion_activity=hints.get("motion_activity"),
                    hint_confidence=hints.get("confidence", 0.35),
                    is_text=str(getattr(layer, "generator_type", "")) == "text",
                    text_height_pixels=settings.get("font_size_px"),
                    text_contrast_ratio=settings.get("text_contrast_ratio"),
                )
            )
        canvas_width = int(getattr(composition, "width", 0))
        canvas_height = int(getattr(composition, "height", 0))
        source_revision = getattr(composition, "revision", None)
        if (
            isinstance(source_revision, bool)
            or not isinstance(source_revision, int)
            or source_revision < 0
        ):
            # The current Composition model has no monotonic revision counter.
            # Use a stable content token so a later planning snapshot cannot be
            # mistaken for the same state solely because both revisions are 0.
            composition_revision = _content_revision_token(
                canvas_width, canvas_height, tuple(samples)
            )
        else:
            composition_revision = source_revision
        return cls(
            scene_id=scene_id,
            composition_revision=composition_revision,
            canvas_width=canvas_width,
            canvas_height=canvas_height,
            output_profile=output_profile,
            objects=tuple(samples),
            captured_at_monotonic_seconds=captured_at_monotonic_seconds,
            raster_evidence=raster_evidence,
        )


def transformed_layer_bounds(
    position: tuple[float, float],
    scale: tuple[float, float],
    rotation_degrees: float = 0.0,
) -> NormalizedRect:
    if len(position) != 2 or len(scale) != 2:
        raise ValueError("Layer transform needs two-dimensional position and scale.")
    center_x = _number(position[0], "Layer x position", -8.0, 8.0)
    center_y = _number(position[1], "Layer y position", -8.0, 8.0)
    width = _number(scale[0], "Layer x scale", 0.001, 16.0)
    height = _number(scale[1], "Layer y scale", 0.001, 16.0)
    angle = math.radians(_number(rotation_degrees, "Layer rotation", -360000.0, 360000.0))
    cosine = abs(math.cos(angle))
    sine = abs(math.sin(angle))
    aabb_width = cosine * width + sine * height
    aabb_height = sine * width + cosine * height
    return NormalizedRect(
        center_x - aabb_width / 2.0,
        center_y - aabb_height / 2.0,
        aabb_width,
        aabb_height,
    )


_HEX_COLOR = re.compile(r"^#?([0-9a-fA-F]{6})$")


def _color_luminance(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    match = _HEX_COLOR.fullmatch(value.strip())
    if not match:
        return None
    encoded = match.group(1)
    channels = [int(encoded[index:index + 2], 16) / 255.0 for index in (0, 2, 4)]
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _union_and_overlap_area(
    rectangles: Iterable[NormalizedRect],
) -> tuple[float, float]:
    rects = [item.clipped() for item in rectangles]
    rects = [item for item in rects if item is not None and item.area > 0.0]
    if not rects:
        return 0.0, 0.0
    x_edges = sorted({edge for rect in rects for edge in (rect.x, rect.x1)})
    union_area = 0.0
    overlap_area = 0.0
    for left, right in zip(x_edges, x_edges[1:]):
        width = right - left
        if width <= 0.0:
            continue
        midpoint = (left + right) / 2.0
        active = [rect for rect in rects if rect.x <= midpoint < rect.x1]
        events: list[tuple[float, int]] = []
        for rect in active:
            events.append((rect.y, 1))
            events.append((rect.y1, -1))
        events.sort(key=lambda item: (item[0], item[1]))
        count = 0
        previous_y: float | None = None
        covered = 0.0
        overlapped = 0.0
        for y, delta in events:
            if previous_y is not None and count > 0:
                segment = y - previous_y
                covered += segment
                if count > 1:
                    overlapped += segment
            count += delta
            previous_y = y
        union_area += width * covered
        overlap_area += width * overlapped
    return min(1.0, union_area), min(1.0, overlap_area)


def sample_rgba_frame(
    *,
    source_id: str,
    rgba_bytes: bytes | bytearray | memoryview,
    source_width: int,
    source_height: int,
    captured_at_monotonic_seconds: float,
    confidence: float,
    previous_rgba_bytes: bytes | bytearray | memoryview | None = None,
    grid_width: int = MAX_RASTER_GRID_WIDTH,
    grid_height: int = MAX_RASTER_GRID_HEIGHT,
) -> PerceptualRasterEvidence:
    """Downsample an already-copied, display-composited RGBA8 frame to CPU evidence.

    This function does not capture a frame, access Qt/GL, own a buffer, or schedule work.
    The existing output owner is responsible for copying the intended output into RGBA8
    bytes away from the render thread and supplying the measured confidence.
    """
    for name, value in (
        ("source_width", source_width),
        ("source_height", source_height),
        ("grid_width", grid_width),
        ("grid_height", grid_height),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer.")
    if not 1 <= source_width <= 16384 or not 1 <= source_height <= 16384:
        raise ValueError("RGBA source dimensions must be within 1..16384.")
    if not 1 <= grid_width <= MAX_RASTER_GRID_WIDTH:
        raise ValueError("Raster grid width is outside its permitted bound.")
    if not 1 <= grid_height <= MAX_RASTER_GRID_HEIGHT:
        raise ValueError("Raster grid height is outside its permitted bound.")
    if grid_width * grid_height > MAX_RASTER_SAMPLES:
        raise ValueError("Raster grid exceeds the sample budget.")

    expected_bytes = source_width * source_height * 4
    current = memoryview(rgba_bytes)
    if current.nbytes != expected_bytes:
        raise ValueError("RGBA8 frame byte count does not match source dimensions.")
    previous: memoryview | None = None
    if previous_rgba_bytes is not None:
        previous = memoryview(previous_rgba_bytes)
        if previous.nbytes != expected_bytes:
            raise ValueError("Previous RGBA8 frame byte count does not match current dimensions.")

    def to_linear(channel: int) -> float:
        value = channel / 255.0
        return (
            value / 12.92
            if value <= 0.04045
            else ((value + 0.055) / 1.055) ** 2.4
        )

    luminance: list[float] = []
    motion: list[float] = []
    for row in range(grid_height):
        y = min(
            source_height - 1,
            int((row + 0.5) * source_height / grid_height),
        )
        for column in range(grid_width):
            x = min(
                source_width - 1,
                int((column + 0.5) * source_width / grid_width),
            )
            offset = (y * source_width + x) * 4
            red = to_linear(current[offset])
            green = to_linear(current[offset + 1])
            blue = to_linear(current[offset + 2])
            value = (
                0.2126 * red
                + 0.7152 * green
                + 0.0722 * blue
            )
            luminance.append(value)
            if previous is not None:
                old_red = to_linear(previous[offset])
                old_green = to_linear(previous[offset + 1])
                old_blue = to_linear(previous[offset + 2])
                old_value = (
                    0.2126 * old_red
                    + 0.7152 * old_green
                    + 0.0722 * old_blue
                )
                motion.append(abs(value - old_value))

    return PerceptualRasterEvidence(
        source_id=source_id,
        width=grid_width,
        height=grid_height,
        resolution=(source_width, source_height),
        luminance_samples=tuple(luminance),
        motion_samples=tuple(motion),
        confidence=confidence,
        captured_at_monotonic_seconds=captured_at_monotonic_seconds,
    )


def _grid_edge_activity(evidence: PerceptualRasterEvidence) -> float:
    values = evidence.luminance_samples
    width, height = evidence.width, evidence.height
    differences: list[float] = []
    for row in range(height):
        for column in range(width):
            index = row * width + column
            if column + 1 < width:
                differences.append(abs(values[index] - values[index + 1]))
            if row + 1 < height:
                differences.append(abs(values[index] - values[index + width]))
    return sum(differences) / len(differences) if differences else 0.0


def _grid_texture_activity(evidence: PerceptualRasterEvidence) -> float:
    values = evidence.luminance_samples
    width, height = evidence.width, evidence.height
    local_variances: list[float] = []
    for row in range(height):
        for column in range(width):
            neighbourhood = [
                values[y * width + x]
                for y in range(max(0, row - 1), min(height, row + 2))
                for x in range(max(0, column - 1), min(width, column + 2))
            ]
            mean = sum(neighbourhood) / len(neighbourhood)
            variance = sum((value - mean) ** 2 for value in neighbourhood) / len(neighbourhood)
            local_variances.append(math.sqrt(variance))
    return sum(local_variances) / len(local_variances) if local_variances else 0.0


def _metric(
    metric_id: str,
    value: float,
    *,
    method: str,
    source: str,
    confidence: float,
    captured_at: float,
    freshness_seconds: float,
    resolution: tuple[int, int],
    evidence: dict[str, Any] | None = None,
) -> PerceptualMetricEstimate:
    return PerceptualMetricEstimate(
        metric_id=metric_id,
        value=value,
        unit=METRIC_UNITS[metric_id],
        method=method,
        source=source,
        confidence=confidence,
        captured_at_monotonic_seconds=captured_at,
        freshness_seconds=freshness_seconds,
        resolution=resolution,
        evidence=evidence or {},
    )


@dataclass(frozen=True)
class PerceptualMetricEstimate:
    metric_id: str
    value: float
    unit: str
    method: str
    source: str
    confidence: float
    captured_at_monotonic_seconds: float
    freshness_seconds: float
    resolution: tuple[int, int]
    evidence: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.metric_id not in METRIC_UNITS:
            raise ValueError(f"Unsupported perceptual metric ID: {self.metric_id}.")
        object.__setattr__(self, "value", _number(self.value, "Metric value", 0.0))
        for name in ("unit", "method", "source"):
            object.__setattr__(self, name, _identifier(getattr(self, name), name, 128))
        if self.unit != METRIC_UNITS[self.metric_id]:
            raise ValueError(f"Metric {self.metric_id} must use {METRIC_UNITS[self.metric_id]}.")
        object.__setattr__(self, "confidence", _unit(self.confidence, "Metric confidence"))
        object.__setattr__(
            self,
            "captured_at_monotonic_seconds",
            _number(self.captured_at_monotonic_seconds, "Metric timestamp", 0.0),
        )
        object.__setattr__(
            self,
            "freshness_seconds",
            _number(self.freshness_seconds, "Metric freshness", 0.01, 3600.0),
        )
        if (
            not isinstance(self.resolution, (tuple, list))
            or len(self.resolution) != 2
            or any(isinstance(v, bool) or not isinstance(v, int) or v < 1 for v in self.resolution)
        ):
            raise ValueError("Metric resolution must be a positive width/height pair.")
        object.__setattr__(self, "resolution", tuple(self.resolution))
        if not isinstance(self.evidence, dict) or len(self.evidence) > 16:
            raise ValueError("Metric evidence must be a bounded object.")
        object.__setattr__(self, "evidence", dict(self.evidence))

    def is_fresh(self, now: float) -> bool:
        current = _number(now, "Current monotonic time", 0.0)
        age = current - self.captured_at_monotonic_seconds
        return 0.0 <= age <= self.freshness_seconds


@dataclass(frozen=True)
class PerceptualContext:
    scene_id: str
    composition_revision: int
    output_profile_id: str
    captured_at_monotonic_seconds: float
    metrics: tuple[PerceptualMetricEstimate, ...]
    schema_version: int = PERCEPTUAL_CONTEXT_SCHEMA_VERSION
    method_version: str = "composition-perceptual-baseline-v1"

    def __post_init__(self) -> None:
        object.__setattr__(self, "scene_id", _identifier(self.scene_id, "Scene ID"))
        object.__setattr__(
            self, "output_profile_id", _identifier(self.output_profile_id, "Output profile ID")
        )
        if (
            isinstance(self.composition_revision, bool)
            or not isinstance(self.composition_revision, int)
            or self.composition_revision < 0
        ):
            raise ValueError("Perceptual composition revision must be a non-negative integer.")
        if self.schema_version != PERCEPTUAL_CONTEXT_SCHEMA_VERSION:
            raise ValueError("Unsupported PerceptualContext schema version.")
        object.__setattr__(
            self, "method_version", _identifier(self.method_version, "Perceptual method version")
        )
        object.__setattr__(
            self,
            "captured_at_monotonic_seconds",
            _number(self.captured_at_monotonic_seconds, "Context capture time", 0.0),
        )
        metrics = tuple(self.metrics)
        if len(metrics) > MAX_METRICS or any(
            not isinstance(item, PerceptualMetricEstimate) for item in metrics
        ):
            raise ValueError(f"PerceptualContext is limited to {MAX_METRICS} metrics.")
        if len({item.metric_id for item in metrics}) != len(metrics):
            raise ValueError("Perceptual metric IDs must be unique.")
        if any(
            item.captured_at_monotonic_seconds > self.captured_at_monotonic_seconds + 0.25
            for item in metrics
        ):
            raise ValueError("Metric timestamp is later than its context snapshot.")
        object.__setattr__(self, "metrics", metrics)

    def get(self, metric_id: str) -> PerceptualMetricEstimate | None:
        return next((item for item in self.metrics if item.metric_id == metric_id), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "method_version": self.method_version,
            "scene_id": self.scene_id,
            "composition_revision": self.composition_revision,
            "output_profile_id": self.output_profile_id,
            "captured_at_monotonic_seconds": self.captured_at_monotonic_seconds,
            "metrics": [asdict(item) for item in self.metrics],
        }

    @classmethod
    def from_dict(cls, raw: object) -> PerceptualContext:
        if not isinstance(raw, dict):
            raise ValueError("PerceptualContext must be an object.")
        allowed = {
            "schema_version",
            "method_version",
            "scene_id",
            "composition_revision",
            "output_profile_id",
            "captured_at_monotonic_seconds",
            "metrics",
        }
        if set(raw).difference(allowed):
            raise ValueError("PerceptualContext contains unknown fields.")
        metrics_raw = raw.get("metrics", [])
        if not isinstance(metrics_raw, list):
            raise ValueError("PerceptualContext metrics must be a list.")
        metrics = tuple(PerceptualMetricEstimate(**item) for item in metrics_raw)
        return cls(
            scene_id=raw.get("scene_id", ""),
            composition_revision=raw.get("composition_revision", 0),
            output_profile_id=raw.get("output_profile_id", ""),
            captured_at_monotonic_seconds=raw.get("captured_at_monotonic_seconds", 0.0),
            metrics=metrics,
            schema_version=raw.get("schema_version", 0),
            method_version=raw.get("method_version", ""),
        )


def estimate_perceptual_context(
    snapshot: PerceptualSceneSnapshot,
    *,
    now_monotonic_seconds: float,
    freshness_seconds: float = 1.5,
) -> PerceptualContext:
    if not isinstance(snapshot, PerceptualSceneSnapshot):
        raise ValueError("Perceptual estimation requires a typed scene snapshot.")
    now = _number(now_monotonic_seconds, "Estimator time", 0.0)
    freshness = _number(freshness_seconds, "Estimator freshness", 0.01, 3600.0)
    visible_pairs = [
        (item, clipped)
        for item in snapshot.objects
        if item.visible and item.opacity > 0.0
        for clipped in (item.bounds.clipped(),)
        if clipped is not None
    ]
    active = [item for item, _ in visible_pairs]
    rectangles = [rect for _, rect in visible_pairs]
    coverage, overlap = _union_and_overlap_area(rectangles)
    resolution = (snapshot.output_profile.width, snapshot.output_profile.height)
    metrics: list[PerceptualMetricEstimate] = []

    def add(
        metric_id: str,
        value: float,
        method: str,
        source: str,
        confidence: float,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        metrics.append(
            _metric(
                metric_id,
                value,
                method=method,
                source=source,
                confidence=confidence,
                captured_at=now,
                freshness_seconds=freshness,
                resolution=resolution,
                evidence=evidence,
            )
        )

    add(
        "screen_coverage",
        coverage,
        "rotated_layer_aabb_union_v1",
        "composition_geometry_proxy",
        0.45,
        {"active_object_count": len(active), "geometry": "normalized transformed layer bounds"},
    )
    add(
        "approximate_overlap",
        overlap,
        "rotated_layer_aabb_overlap_v1",
        "composition_geometry_proxy",
        0.45,
        {"active_object_count": len(active)},
    )
    add(
        "negative_space_estimate",
        1.0 - coverage,
        "logical_canvas_complement_v1",
        "composition_geometry_proxy",
        0.45,
    )
    add(
        "visible_object_count",
        float(len(active)),
        "visible_layer_count_v1",
        "composition_metadata",
        1.0,
    )
    role_counts = {role: 0 for role in ROLES}
    for item in active:
        role_counts[item.role] += 1
    for role_group, (metric_id, source_roles) in ROLE_METRIC_GROUPS.items():
        count = sum(role_counts[role] for role in source_roles)
        fraction = count / len(active) if active else 0.0
        add(
            metric_id,
            fraction,
            "authored_visual_role_count_v1",
            "visual_object_role_metadata",
            1.0,
            {
                "role_group": role_group,
                "source_roles": source_roles,
                "count": count,
                "denominator": len(active),
            },
        )

    salience_values: list[tuple[str, float]] = []
    for item, rect in visible_pairs:
        center_x = rect.x + rect.width / 2.0
        center_y = rect.y + rect.height / 2.0
        centrality = max(
            0.0,
            1.0 - math.sqrt((center_x - 0.5) ** 2 + (center_y - 0.5) ** 2) / math.sqrt(0.5),
        )
        role_weight = ROLE_SALIENCE_WEIGHTS[item.role]
        salience_values.append(
            (
                item.object_id,
                rect.area * item.opacity * (0.55 * role_weight + 0.45 * centrality),
            )
        )
    total_salience = sum(value for _, value in salience_values)
    dominant_salience = (
        max((value for _, value in salience_values), default=0.0) / total_salience
        if total_salience > 0.0
        else 0.0
    )
    add(
        "dominant_object_salience",
        dominant_salience,
        "role_area_centrality_proxy_v1",
        "composition_metadata_proxy",
        0.3,
        {
            "dominant_object_id": (
                max(salience_values, key=lambda item: item[1])[0]
                if salience_values
                else ""
            ),
            "warning": "Proxy only; not a prediction of audience attention.",
        },
    )

    luminance_items = [
        item for item in active if item.luminance is not None
    ]
    if luminance_items:
        values = [float(item.luminance) for item in luminance_items]
        add(
            "luminance_contrast_range",
            max(values) - min(values),
            "authored_generator_color_range_v1",
            "generator_color_metadata_proxy",
            0.45,
            {"sampled_objects": len(values), "not_frame_measured": True},
        )
        add(
            "mean_luminance",
            sum(values) / len(values),
            "authored_generator_color_mean_v1",
            "generator_color_metadata_proxy",
            0.45,
            {"sampled_objects": len(values), "not_frame_measured": True},
        )

    for metric_id, attribute in (
        ("edge_activity", "edge_activity"),
        ("texture_activity", "texture_activity"),
        ("motion_activity", "motion_activity"),
    ):
        values = [
            getattr(item, attribute)
            for item in active
            if getattr(item, attribute) is not None
        ]
        if values:
            confidence = min(
                item.hint_confidence
                for item in active
                if getattr(item, attribute) is not None
            )
            add(
                metric_id,
                sum(float(value) for value in values) / len(values),
                f"authored_{attribute}_hint_v1",
                "authored_perceptual_hint",
                confidence,
                {"sampled_objects": len(values), "not_frame_measured": True},
            )

    raster = snapshot.raster_evidence
    if raster is not None:
        values = raster.luminance_samples
        add(
            "mean_luminance",
            sum(values) / len(values),
            "downsampled_luminance_grid_mean_v1",
            raster.source_id,
            raster.confidence,
            {"grid_width": raster.width, "grid_height": raster.height},
        )
        add(
            "luminance_contrast_range",
            max(values) - min(values),
            "downsampled_luminance_grid_range_v1",
            raster.source_id,
            raster.confidence,
            {"grid_width": raster.width, "grid_height": raster.height},
        )
        add(
            "edge_activity",
            _grid_edge_activity(raster),
            "downsampled_luminance_neighbor_delta_v1",
            raster.source_id,
            raster.confidence,
            {"grid_width": raster.width, "grid_height": raster.height},
        )
        add(
            "texture_activity",
            _grid_texture_activity(raster),
            "downsampled_luminance_local_variance_v1",
            raster.source_id,
            raster.confidence,
            {"grid_width": raster.width, "grid_height": raster.height},
        )
        if raster.motion_samples:
            add(
                "motion_activity",
                sum(raster.motion_samples) / len(raster.motion_samples),
                "downsampled_temporal_frame_difference_v1",
                raster.source_id,
                raster.confidence,
                {"grid_width": raster.width, "grid_height": raster.height},
            )

    text_objects = [item for item in active if item.is_text]
    if text_objects and snapshot.output_profile.safe_regions:
        contained = [
            any(
                region.bounds.contains(item.bounds)
                for region in snapshot.output_profile.safe_regions
            )
            for item in text_objects
        ]
        add(
            "text_safe_region_compliance",
            sum(1.0 for item in contained if item) / len(contained),
            "text_object_bounds_in_safe_regions_v1",
            "output_profile_and_composition_metadata",
            0.95,
            {"text_object_count": len(text_objects), "outside_safe_region": contained.count(False)},
        )

    if (
        text_objects
        and snapshot.output_profile.minimum_text_height_pixels is not None
        and snapshot.output_profile.minimum_text_contrast_ratio is not None
        and all(
            item.text_height_pixels is not None and item.text_contrast_ratio is not None
            for item in text_objects
        )
    ):
        scores = [
            min(
                1.0,
                float(item.text_height_pixels)
                / snapshot.output_profile.minimum_text_height_pixels,
                float(item.text_contrast_ratio)
                / snapshot.output_profile.minimum_text_contrast_ratio,
            )
            for item in text_objects
        ]
        add(
            "text_legibility_proxy",
            sum(scores) / len(scores),
            "authored_text_size_and_contrast_proxy_v1",
            "generator_text_metadata_proxy",
            0.4,
            {
                "text_object_count": len(text_objects),
                "warning": "Does not replace viewing-distance or human legibility review.",
            },
        )

    # Drop any metrics with an older estimate if the raster evidence supplied a
    # stronger frame-derived estimate for the same dimension.
    deduplicated: dict[str, PerceptualMetricEstimate] = {}
    for metric in metrics:
        existing = deduplicated.get(metric.metric_id)
        if existing is None or metric.source != "generator_color_metadata_proxy":
            deduplicated[metric.metric_id] = metric
    return PerceptualContext(
        scene_id=snapshot.scene_id,
        composition_revision=snapshot.composition_revision,
        output_profile_id=snapshot.output_profile.output_profile_id,
        captured_at_monotonic_seconds=now,
        metrics=tuple(deduplicated.values()),
    )


@dataclass(frozen=True)
class PerceptualMetricTarget:
    metric_id: str
    preferred_minimum: float
    preferred_maximum: float
    soft_margin: float = 0.0
    hard_minimum: float | None = None
    hard_maximum: float | None = None
    minimum_confidence: float = 0.0
    priority: int = 0
    required: bool = True

    def __post_init__(self) -> None:
        if self.metric_id not in METRIC_UNITS:
            raise ValueError(f"Unsupported target metric: {self.metric_id}.")
        low = _number(self.preferred_minimum, "Preferred metric minimum", 0.0)
        high = _number(self.preferred_maximum, "Preferred metric maximum", low)
        if high < low:
            raise ValueError("Preferred metric range is reversed.")
        object.__setattr__(self, "preferred_minimum", low)
        object.__setattr__(self, "preferred_maximum", high)
        object.__setattr__(
            self,
            "soft_margin",
            _number(self.soft_margin, "Target soft margin", 0.0),
        )
        if self.hard_minimum is not None:
            object.__setattr__(
                self, "hard_minimum", _number(self.hard_minimum, "Hard minimum", 0.0)
            )
        if self.hard_maximum is not None:
            object.__setattr__(
                self, "hard_maximum", _number(self.hard_maximum, "Hard maximum", 0.0)
            )
        if (
            self.hard_minimum is not None
            and self.hard_maximum is not None
            and self.hard_minimum > self.hard_maximum
        ):
            raise ValueError("Hard metric range is reversed.")
        object.__setattr__(
            self, "minimum_confidence", _unit(self.minimum_confidence, "Target minimum confidence")
        )
        if not isinstance(self.required, bool):
            raise ValueError("Perceptual target required flag must be boolean.")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("Target priority must be an integer.")


@dataclass(frozen=True)
class PerceptualTargetProfile:
    profile_id: str
    name: str
    intent: str
    revision: int
    targets: tuple[PerceptualMetricTarget, ...]
    schema_version: int = PERCEPTUAL_TARGET_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "profile_id", _identifier(self.profile_id, "profile_id", 128))
        for name in ("name", "intent"):
            value = getattr(self, name)
            if (
                not isinstance(value, str)
                or not value.strip()
                or len(value) > 512
            ):
                raise ValueError(f"Perceptual profile {name} must be non-empty bounded text.")
        if (
            isinstance(self.revision, bool)
            or not isinstance(self.revision, int)
            or self.revision < 0
        ):
            raise ValueError("Target profile revision must be a non-negative integer.")
        if self.schema_version != PERCEPTUAL_TARGET_SCHEMA_VERSION:
            raise ValueError("Unsupported perceptual target profile schema version.")
        targets = tuple(self.targets)
        if len(targets) > MAX_TARGETS or any(
            not isinstance(item, PerceptualMetricTarget) for item in targets
        ):
            raise ValueError(f"Target profile is limited to {MAX_TARGETS} metrics.")
        if len({item.metric_id for item in targets}) != len(targets):
            raise ValueError("Perceptual target metric IDs must be unique.")
        object.__setattr__(self, "targets", targets)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile_id": self.profile_id,
            "name": self.name,
            "intent": self.intent,
            "revision": self.revision,
            "targets": [asdict(item) for item in self.targets],
        }

    @classmethod
    def from_dict(cls, raw: object) -> PerceptualTargetProfile:
        if not isinstance(raw, dict):
            raise ValueError("Perceptual target profile must be an object.")
        allowed = {"schema_version", "profile_id", "name", "intent", "revision", "targets"}
        if set(raw).difference(allowed):
            raise ValueError("Perceptual target profile contains unknown fields.")
        targets = raw.get("targets", [])
        if not isinstance(targets, list):
            raise ValueError("Perceptual target list must be an array.")
        return cls(
            profile_id=raw.get("profile_id", ""),
            name=raw.get("name", ""),
            intent=raw.get("intent", ""),
            revision=raw.get("revision", 0),
            targets=tuple(PerceptualMetricTarget(**item) for item in targets),
            schema_version=raw.get("schema_version", 0),
        )


@dataclass(frozen=True)
class PerceptualMetricFit:
    metric_id: str
    estimate_value: float
    preferred_minimum: float
    preferred_maximum: float
    fit: float
    within_preferred_range: bool
    hard_constraint_violated: bool
    explanation: str
    priority: int


@dataclass(frozen=True)
class PerceptualTargetAssessment:
    context_scene_id: str
    profile_id: str
    composition_revision: int
    metric_fits: tuple[PerceptualMetricFit, ...]
    missing_metrics: tuple[str, ...]
    blockers: tuple[str, ...]

    def fit_for(self, metric_id: str) -> PerceptualMetricFit | None:
        return next((item for item in self.metric_fits if item.metric_id == metric_id), None)


def assess_perceptual_targets(
    context: PerceptualContext,
    profile: PerceptualTargetProfile,
    *,
    now_monotonic_seconds: float,
) -> PerceptualTargetAssessment:
    now = _number(now_monotonic_seconds, "Assessment time", 0.0)
    fits: list[PerceptualMetricFit] = []
    missing: list[str] = []
    blockers: list[str] = []
    for target in sorted(profile.targets, key=lambda item: (-item.priority, item.metric_id)):
        metric = context.get(target.metric_id)
        if metric is None:
            missing.append(target.metric_id)
            if target.required:
                blockers.append(f"{target.metric_id} is required but no estimate is available.")
            continue
        if not metric.is_fresh(now):
            missing.append(target.metric_id)
            if target.required:
                blockers.append(f"{target.metric_id} is required but its estimate is stale.")
            continue
        if metric.confidence < target.minimum_confidence:
            missing.append(target.metric_id)
            if target.required:
                blockers.append(
                    f"{target.metric_id} is required but confidence "
                    f"{metric.confidence:.3f} is below {target.minimum_confidence:.3f}."
                )
            continue
        value = metric.value
        within = target.preferred_minimum <= value <= target.preferred_maximum
        if within:
            fit = 1.0
            explanation = "Estimate is inside the authored preferred range."
        else:
            distance = (
                target.preferred_minimum - value
                if value < target.preferred_minimum
                else value - target.preferred_maximum
            )
            fit = (
                max(0.0, 1.0 - distance / target.soft_margin)
                if target.soft_margin > 0.0
                else 0.0
            )
            explanation = (
                "Estimate is below the authored preferred range."
                if value < target.preferred_minimum
                else "Estimate is above the authored preferred range."
            )
        violated = (
            target.hard_minimum is not None and value < target.hard_minimum
        ) or (
            target.hard_maximum is not None and value > target.hard_maximum
        )
        if violated:
            blockers.append(
                f"{target.metric_id}={value:.4f} violates its authored hard constraint."
            )
        fits.append(
            PerceptualMetricFit(
                metric_id=target.metric_id,
                estimate_value=value,
                preferred_minimum=target.preferred_minimum,
                preferred_maximum=target.preferred_maximum,
                fit=fit,
                within_preferred_range=within,
                hard_constraint_violated=violated,
                explanation=explanation,
                priority=target.priority,
            )
        )
    return PerceptualTargetAssessment(
        context_scene_id=context.scene_id,
        profile_id=profile.profile_id,
        composition_revision=context.composition_revision,
        metric_fits=tuple(fits),
        missing_metrics=tuple(missing),
        blockers=tuple(blockers),
    )


@dataclass(frozen=True)
class PerceptualMetricDelta:
    metric_id: str
    before_value: float
    after_value: float
    before_fit: float
    after_fit: float
    value_delta: float
    fit_delta: float
    before_within_preferred_range: bool
    after_within_preferred_range: bool
    hard_constraint_introduced: bool
    hard_constraint_resolved: bool


@dataclass(frozen=True)
class PerceptualCandidateComparison:
    candidate_id: str
    profile_id: str
    before_revision: int
    after_revision: int
    metric_deltas: tuple[PerceptualMetricDelta, ...]
    missing_before: tuple[str, ...]
    missing_after: tuple[str, ...]
    new_hard_blockers: tuple[str, ...]
    resolved_hard_blockers: tuple[str, ...]

    @property
    def improved_metrics(self) -> tuple[str, ...]:
        return tuple(
            item.metric_id for item in self.metric_deltas if item.fit_delta > 1e-9
        )

    @property
    def degraded_metrics(self) -> tuple[str, ...]:
        return tuple(
            item.metric_id for item in self.metric_deltas if item.fit_delta < -1e-9
        )

    @property
    def no_new_hard_blockers(self) -> bool:
        return not self.new_hard_blockers

    # Deliberately no total_score or universal quality scalar exists here.


def compare_perceptual_candidate(
    candidate_id: str,
    before: PerceptualContext,
    after: PerceptualContext,
    profile: PerceptualTargetProfile,
    *,
    now_monotonic_seconds: float,
) -> PerceptualCandidateComparison:
    """Compare a candidate's per-metric target fit without collapsing trade-offs."""
    identity = _identifier(candidate_id, "Perceptual candidate ID")
    if before.scene_id != after.scene_id:
        raise ValueError("Candidate perceptual comparison must use the same scene ID.")
    if before.output_profile_id != after.output_profile_id:
        raise ValueError(
            "Candidate perceptual comparison must use the same output profile."
        )
    before_assessment = assess_perceptual_targets(
        before, profile, now_monotonic_seconds=now_monotonic_seconds
    )
    after_assessment = assess_perceptual_targets(
        after, profile, now_monotonic_seconds=now_monotonic_seconds
    )
    before_fits = {
        item.metric_id: item for item in before_assessment.metric_fits
    }
    after_fits = {
        item.metric_id: item for item in after_assessment.metric_fits
    }
    deltas: list[PerceptualMetricDelta] = []
    for target in profile.targets:
        old = before_fits.get(target.metric_id)
        new = after_fits.get(target.metric_id)
        if old is None or new is None:
            continue
        deltas.append(
            PerceptualMetricDelta(
                metric_id=target.metric_id,
                before_value=old.estimate_value,
                after_value=new.estimate_value,
                before_fit=old.fit,
                after_fit=new.fit,
                value_delta=new.estimate_value - old.estimate_value,
                fit_delta=new.fit - old.fit,
                before_within_preferred_range=old.within_preferred_range,
                after_within_preferred_range=new.within_preferred_range,
                hard_constraint_introduced=(
                    not old.hard_constraint_violated and new.hard_constraint_violated
                ),
                hard_constraint_resolved=(
                    old.hard_constraint_violated and not new.hard_constraint_violated
                ),
            )
        )
    before_blockers = set(before_assessment.blockers)
    after_blockers = set(after_assessment.blockers)
    return PerceptualCandidateComparison(
        candidate_id=identity,
        profile_id=profile.profile_id,
        before_revision=before.composition_revision,
        after_revision=after.composition_revision,
        metric_deltas=tuple(deltas),
        missing_before=before_assessment.missing_metrics,
        missing_after=after_assessment.missing_metrics,
        new_hard_blockers=tuple(sorted(after_blockers - before_blockers)),
        resolved_hard_blockers=tuple(sorted(before_blockers - after_blockers)),
    )
