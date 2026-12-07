from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any


PERCEPTUAL_CONTEXT_SCHEMA_VERSION = 1
PERCEPTUAL_ESTIMATE_SCHEMA_VERSION = 1
PERCEPTUAL_EVALUATION_SCHEMA_VERSION = 1

ATTENTION_MODES = frozenset(
    {"unconstrained", "focused", "hierarchical", "distributed", "ambiguous", "overload"}
)
MAX_ANALYZED_OBJECTS = 256
GRID_WIDTH = 32
GRID_HEIGHT = 18


def _unit(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number in [0, 1].")
    result = float(value)
    if not math.isfinite(result) or not 0.0 <= result <= 1.0:
        raise ValueError(f"{label} must be a finite number in [0, 1].")
    return result


def _finite(value: object, label: str, *, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ValueError(f"{label} must be finite and in [{minimum}, {maximum}].")
    return result


def _pair(value: object, label: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} must contain exactly two numbers.")
    return (
        _finite(value[0], label, minimum=0.0, maximum=1_000_000.0),
        _finite(value[1], label, minimum=0.0, maximum=1_000_000.0),
    )


def _safe_region(value: object) -> tuple[float, float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError("Safe region must contain x, y, width and height.")
    x, y, width, height = (
        _unit(value[0], "Safe region x"),
        _unit(value[1], "Safe region y"),
        _unit(value[2], "Safe region width"),
        _unit(value[3], "Safe region height"),
    )
    if width <= 0.0 or height <= 0.0 or x + width > 1.0 or y + height > 1.0:
        raise ValueError("Safe region must be a non-empty rectangle inside the canvas.")
    return x, y, width, height


def _hex_luminance(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    token = value.strip().lstrip("#")
    if len(token) == 3:
        token = "".join(char * 2 for char in token)
    if len(token) != 6:
        return None
    try:
        channels = [int(token[index : index + 2], 16) / 255.0 for index in (0, 2, 4)]
    except ValueError:
        return None
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: float, second: float) -> float:
    high, low = max(first, second), min(first, second)
    return (high + 0.05) / (low + 0.05)


def _role_group(role: str) -> str:
    if role.startswith("foreground"):
        return "foreground"
    if role.startswith("midground"):
        return "midground"
    if role.startswith("background"):
        return "background"
    if role in {"latent_object", "negative_space"}:
        return "latent"
    if role in {"spatial_boundary", "transition_material"}:
        return "structural"
    return "unassigned"


@dataclass
class PerceptualContext:
    """Authored perceptual targets, deliberately independent of a universal sparse look."""

    density_min: float = 0.0
    density_max: float = 1.0
    attention_mode: str = "unconstrained"
    minimum_negative_space: float = 0.0
    maximum_motion_activity: float = 1.0
    minimum_contrast_ratio: float | None = None
    maximum_contrast_ratio: float | None = None
    safe_region: tuple[float, float, float, float] = (0.05, 0.05, 0.90, 0.90)
    minimum_safe_region_clearance: float = 0.0
    require_safe_region_clearance: bool = False
    maximum_foreground_figures: int = 0
    allow_intentional_overload: bool = False
    revision: int = 0

    def normalize(self) -> None:
        self.density_min = _unit(self.density_min, "Density minimum")
        self.density_max = _unit(self.density_max, "Density maximum")
        if self.density_min > self.density_max:
            raise ValueError("Density minimum cannot exceed density maximum.")
        self.attention_mode = str(self.attention_mode).strip()
        if self.attention_mode not in ATTENTION_MODES:
            raise ValueError(f"Unsupported perceptual attention mode: {self.attention_mode!r}")
        self.minimum_negative_space = _unit(
            self.minimum_negative_space, "Minimum negative space"
        )
        self.maximum_motion_activity = _unit(
            self.maximum_motion_activity, "Maximum motion activity"
        )
        if self.minimum_contrast_ratio is not None:
            self.minimum_contrast_ratio = _finite(
                self.minimum_contrast_ratio,
                "Minimum contrast ratio",
                minimum=1.0,
                maximum=21.0,
            )
        if self.maximum_contrast_ratio is not None:
            self.maximum_contrast_ratio = _finite(
                self.maximum_contrast_ratio,
                "Maximum contrast ratio",
                minimum=1.0,
                maximum=21.0,
            )
        if (
            self.minimum_contrast_ratio is not None
            and self.maximum_contrast_ratio is not None
            and self.minimum_contrast_ratio > self.maximum_contrast_ratio
        ):
            raise ValueError("Minimum contrast ratio cannot exceed maximum.")
        self.safe_region = _safe_region(self.safe_region)
        self.minimum_safe_region_clearance = _unit(
            self.minimum_safe_region_clearance, "Minimum safe-region clearance"
        )
        self.require_safe_region_clearance = bool(self.require_safe_region_clearance)
        if (
            isinstance(self.maximum_foreground_figures, bool)
            or not isinstance(self.maximum_foreground_figures, int)
            or not 0 <= self.maximum_foreground_figures <= 256
        ):
            raise ValueError("Maximum foreground figures must be an integer in [0, 256].")
        self.allow_intentional_overload = bool(self.allow_intentional_overload)
        if (
            isinstance(self.revision, bool)
            or not isinstance(self.revision, int)
            or self.revision < 0
        ):
            raise ValueError("Perceptual context revision must be a non-negative integer.")

    @property
    def has_authored_constraints(self) -> bool:
        return any(
            (
                self.density_min > 0.0,
                self.density_max < 1.0,
                self.attention_mode != "unconstrained",
                self.minimum_negative_space > 0.0,
                self.maximum_motion_activity < 1.0,
                self.minimum_contrast_ratio is not None,
                self.maximum_contrast_ratio is not None,
                self.require_safe_region_clearance,
                self.maximum_foreground_figures > 0,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {"schema_version": PERCEPTUAL_CONTEXT_SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: object) -> PerceptualContext:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("Perceptual context must be an object.")
        version = int(data.get("schema_version", PERCEPTUAL_CONTEXT_SCHEMA_VERSION))
        if version > PERCEPTUAL_CONTEXT_SCHEMA_VERSION:
            raise ValueError(
                f"Perceptual context schema {version} is newer than supported schema "
                f"{PERCEPTUAL_CONTEXT_SCHEMA_VERSION}."
            )
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in data.items() if key in allowed}
        if isinstance(values.get("safe_region"), list):
            values["safe_region"] = tuple(values["safe_region"])
        result = cls(**values)
        result.normalize()
        return result


@dataclass
class PerceptualEstimate:
    """Bounded composition-metadata estimate; never a claim about actual audience perception."""

    source: str = "composition_metadata_heuristic"
    confidence: float = 0.0
    resolution: tuple[int, int] = (0, 0)
    age_seconds: float = 0.0
    visible_object_count: int = 0
    screen_coverage: float = 0.0
    overlap: float = 0.0
    negative_space: float = 1.0
    role_distribution: dict[str, int] = field(default_factory=dict)
    foreground_figure_count: int = 0
    luminance_range: tuple[float, float] | None = None
    contrast_range: tuple[float, float] | None = None
    edge_texture_activity: float | None = None
    transform_activity: float = 0.0
    motion_activity: float | None = None
    dominant_object_id: str | None = None
    dominant_salience: float = 0.0
    salience_competition: float = 0.0
    safe_region_clearance: float = 1.0
    safe_region_violations: int = 0
    text_legibility_estimate: float | None = None
    density_score: float = 0.0
    metric_confidence: dict[str, float] = field(default_factory=dict)
    truncated: bool = False

    def normalize(self) -> None:
        self.source = str(self.source).strip() or "unknown"
        self.confidence = _unit(self.confidence, "Perceptual estimate confidence")
        if (
            not isinstance(self.resolution, (tuple, list))
            or len(self.resolution) != 2
            or any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in self.resolution)
        ):
            raise ValueError("Perceptual estimate resolution must be two non-negative integers.")
        self.resolution = (int(self.resolution[0]), int(self.resolution[1]))
        self.age_seconds = _finite(self.age_seconds, "Estimate age", minimum=0.0, maximum=1e9)
        if (
            isinstance(self.visible_object_count, bool)
            or not isinstance(self.visible_object_count, int)
            or self.visible_object_count < 0
        ):
            raise ValueError("Visible object count must be a non-negative integer.")
        for name in (
            "screen_coverage",
            "overlap",
            "negative_space",
            "transform_activity",
            "dominant_salience",
            "salience_competition",
            "safe_region_clearance",
            "density_score",
        ):
            setattr(self, name, _unit(getattr(self, name), f"Perceptual {name}"))
        if self.edge_texture_activity is not None:
            self.edge_texture_activity = _unit(self.edge_texture_activity, "Edge/texture activity")
        if self.motion_activity is not None:
            self.motion_activity = _unit(self.motion_activity, "Motion activity")
        if self.text_legibility_estimate is not None:
            self.text_legibility_estimate = _unit(
                self.text_legibility_estimate, "Text legibility estimate"
            )
        for name in ("luminance_range", "contrast_range"):
            value = getattr(self, name)
            if value is not None:
                if not isinstance(value, (list, tuple)) or len(value) != 2:
                    raise ValueError(f"{name} must be a two-value range or null.")
                minimum = 0.0 if name == "luminance_range" else 1.0
                maximum = 1.0 if name == "luminance_range" else 21.0
                normalized = tuple(
                    _finite(item, name, minimum=minimum, maximum=maximum) for item in value
                )
                if normalized[0] > normalized[1]:
                    raise ValueError(f"{name} minimum cannot exceed maximum.")
                setattr(self, name, normalized)
        if self.foreground_figure_count < 0 or self.safe_region_violations < 0:
            raise ValueError("Perceptual counts cannot be negative.")
        self.role_distribution = {
            str(key): max(0, int(value))
            for key, value in self.role_distribution.items()
        }
        self.metric_confidence = {
            str(key): _unit(value, f"Metric confidence {key}")
            for key, value in self.metric_confidence.items()
        }
        self.truncated = bool(self.truncated)

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {"schema_version": PERCEPTUAL_ESTIMATE_SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: object) -> PerceptualEstimate:
        if not isinstance(data, dict):
            raise ValueError("Perceptual estimate must be an object.")
        version = int(data.get("schema_version", PERCEPTUAL_ESTIMATE_SCHEMA_VERSION))
        if version > PERCEPTUAL_ESTIMATE_SCHEMA_VERSION:
            raise ValueError(
                f"Perceptual estimate schema {version} is newer than supported schema "
                f"{PERCEPTUAL_ESTIMATE_SCHEMA_VERSION}."
            )
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in data.items() if key in allowed}
        for name in ("resolution", "luminance_range", "contrast_range"):
            if isinstance(values.get(name), list):
                values[name] = tuple(values[name])
        result = cls(**values)
        result.normalize()
        return result


@dataclass(frozen=True)
class PerceptualCandidate:
    candidate_id: str
    action: str
    estimate: PerceptualEstimate


@dataclass
class PerceptualEvaluation:
    candidate_id: str
    action: str
    score: float
    component_scores: dict[str, float]
    hard_violations: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return not self.hard_violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": PERCEPTUAL_EVALUATION_SCHEMA_VERSION,
            **asdict(self),
            "accepted": self.accepted,
        }


class VisualPerceptionEngine:
    """Deterministic, bounded composition-metadata heuristics for M7-C2."""

    def __init__(self, *, grid_width: int = GRID_WIDTH, grid_height: int = GRID_HEIGHT) -> None:
        self.grid_width = max(8, min(64, int(grid_width)))
        self.grid_height = max(8, min(36, int(grid_height)))

    def analyze(self, composition: object) -> PerceptualEstimate:
        layers = list(getattr(composition, "layers", ()))
        visual_objects = getattr(composition, "visual_objects", {})
        width = max(1, int(getattr(composition, "width", 1920)))
        height = max(1, int(getattr(composition, "height", 1080)))
        background = getattr(composition, "background", "#000000")
        raw_context = getattr(composition, "perceptual_context", None)
        context = (
            raw_context
            if isinstance(raw_context, PerceptualContext)
            else PerceptualContext.from_dict(raw_context)
        )
        return self.analyze_layers(
            layers,
            visual_objects=visual_objects,
            width=width,
            height=height,
            background=background,
            safe_region=context.safe_region,
        )

    def analyze_layers(
        self,
        layers: list[object],
        *,
        visual_objects: dict[str, object] | None = None,
        width: int = 1920,
        height: int = 1080,
        background: object = "#000000",
        safe_region: tuple[float, float, float, float] = (0.05, 0.05, 0.90, 0.90),
    ) -> PerceptualEstimate:
        if not isinstance(layers, list):
            raise ValueError("Perceptual analysis layers must be a list.")
        selected = sorted(
            [
                layer for layer in layers
                if bool(getattr(layer, "visible", True))
                and float(getattr(layer, "opacity", 1.0)) > 0.001
            ],
            key=lambda layer: (int(getattr(layer, "z_index", 0)), str(getattr(layer, "id", ""))),
        )
        truncated = len(selected) > MAX_ANALYZED_OBJECTS
        selected = selected[:MAX_ANALYZED_OBJECTS]
        objects = visual_objects if isinstance(visual_objects, dict) else {}
        safe_x, safe_y, safe_w, safe_h = _safe_region(safe_region)
        safe_right, safe_bottom = safe_x + safe_w, safe_y + safe_h
        boxes: list[dict[str, Any]] = []
        role_distribution = {
            "foreground": 0,
            "midground": 0,
            "background": 0,
            "latent": 0,
            "structural": 0,
            "unassigned": 0,
        }
        foreground_count = 0
        color_luminances: list[float] = []
        background_luminance = _hex_luminance(background)
        contrast_values: list[float] = []
        texture_values: list[float] = []
        motion_values: list[float] = []
        text_legibility: list[float] = []
        safe_total = 0
        safe_pass = 0
        transform_values: list[float] = []

        for layer in selected:
            layer_id = str(getattr(layer, "id", ""))
            visual_id = str(getattr(layer, "visual_object_id", ""))
            visual_object = objects.get(visual_id)
            role = str(getattr(visual_object, "role", "unassigned"))
            group = _role_group(role)
            role_distribution[group] = role_distribution.get(group, 0) + 1
            is_foreground = group == "foreground"
            is_text = (
                str(getattr(layer, "generator_type", "") or "") == "text"
                or str(getattr(visual_object, "material", "")) == "typographic"
            )
            foreground_count += int(is_foreground)

            position = getattr(layer, "position", (0.5, 0.5))
            scale = getattr(layer, "scale", (1.0, 1.0))
            center_x = _finite(position[0], "Layer x position", minimum=-1e6, maximum=1e6)
            center_y = _finite(position[1], "Layer y position", minimum=-1e6, maximum=1e6)
            scale_x = max(
                0.001,
                min(8.0, abs(_finite(scale[0], "Layer x scale", minimum=-1e6, maximum=1e6))),
            )
            scale_y = max(
                0.001,
                min(8.0, abs(_finite(scale[1], "Layer y scale", minimum=-1e6, maximum=1e6))),
            )
            rotation = _finite(
                getattr(layer, "rotation", 0.0),
                "Layer rotation",
                minimum=-1e8,
                maximum=1e8,
            )
            angle = math.radians(rotation)
            half_width = 0.5 * (scale_x * abs(math.cos(angle)) + scale_y * abs(math.sin(angle)))
            half_height = 0.5 * (scale_y * abs(math.cos(angle)) + scale_x * abs(math.sin(angle)))
            box = {
                "id": visual_id or layer_id,
                "layer_id": layer_id,
                "left": center_x - half_width,
                "top": center_y - half_height,
                "right": center_x + half_width,
                "bottom": center_y + half_height,
                "area": max(0.0, min(64.0, 4.0 * half_width * half_height)),
                "opacity": _unit(getattr(layer, "opacity", 1.0), "Layer opacity"),
                "role": group,
                "is_text": is_text,
            }
            boxes.append(box)

            scale_activity = min(
                1.0,
                0.5 * (
                    abs(math.log(max(0.001, scale_x)))
                    + abs(math.log(max(0.001, scale_y)))
                ) / math.log(4.0),
            )
            rotation_activity = min(1.0, abs(rotation) / 180.0)
            displacement = min(1.0, math.hypot(center_x - 0.5, center_y - 0.5) / math.sqrt(0.5))
            transform_values.append(
                0.35 * scale_activity + 0.40 * rotation_activity + 0.25 * displacement
            )

            settings = getattr(layer, "generator_settings", {})
            layer_contrasts: list[float] = []
            if isinstance(settings, dict):
                proxy = self._texture_proxy(settings, is_text)
                if proxy is not None:
                    texture_values.append(proxy)
                motion_proxy = self._motion_proxy(settings)
                if motion_proxy is not None:
                    motion_values.append(motion_proxy)
                for key, value in settings.items():
                    if "color" in str(key).lower():
                        luminance = _hex_luminance(value)
                        if luminance is not None:
                            color_luminances.append(luminance)
                            if background_luminance is not None:
                                contrast = _contrast(luminance, background_luminance)
                                contrast_values.append(contrast)
                                layer_contrasts.append(contrast)
            if is_text:
                text_luminance = max(layer_contrasts, default=3.0)
                legibility = (
                    box["opacity"]
                    * min(1.0, max(0.0, (scale_y - 0.01) / 0.08))
                    * min(1.0, math.log2(max(1.0, text_luminance)) / 4.5)
                )
                text_legibility.append(legibility)

            important = is_foreground or is_text
            if important:
                safe_total += 1
                if (
                    box["left"] >= safe_x
                    and box["top"] >= safe_y
                    and box["right"] <= safe_right
                    and box["bottom"] <= safe_bottom
                ):
                    safe_pass += 1

        occupied_cells = 0
        overlapping_cells = 0
        if boxes:
            for grid_y in range(self.grid_height):
                y = (grid_y + 0.5) / self.grid_height
                for grid_x in range(self.grid_width):
                    x = (grid_x + 0.5) / self.grid_width
                    count = sum(
                        1
                        for box in boxes
                        if box["left"] <= x <= box["right"]
                        and box["top"] <= y <= box["bottom"]
                    )
                    if count:
                        occupied_cells += 1
                        if count > 1:
                            overlapping_cells += 1
        total_cells = self.grid_width * self.grid_height
        coverage = occupied_cells / total_cells
        overlap = overlapping_cells / occupied_cells if occupied_cells else 0.0
        negative_space = 1.0 - coverage

        salience_values: list[tuple[float, str]] = []
        for box in boxes:
            opacity = box["opacity"]
            area_term = min(1.0, math.sqrt(max(0.0, min(1.0, box["area"]))))
            role_term = {
                "foreground": 1.0,
                "midground": 0.65,
                "background": 0.4,
                "latent": 0.25,
                "structural": 0.45,
                "unassigned": 0.55,
            }[box["role"]]
            salience = opacity * (0.50 * area_term + 0.30 * role_term + 0.20 * 0.5)
            salience_values.append((salience, box["id"]))
        salience_values.sort(reverse=True)
        total_salience = sum(value for value, _item_id in salience_values)
        dominant_salience, dominant_id = salience_values[0] if salience_values else (0.0, None)
        dominance = dominant_salience / total_salience if total_salience > 0.0 else 0.0
        competition = 1.0 - dominance if total_salience > 0.0 else 0.0

        transform_activity = (
            sum(transform_values) / len(transform_values)
            if transform_values
            else 0.0
        )
        motion_activity = sum(motion_values) / len(motion_values) if motion_values else None
        texture_activity = sum(texture_values) / len(texture_values) if texture_values else None
        available_density_terms = [
            (0.35, coverage),
            (0.25, overlap),
            (0.20, texture_activity),
            (0.10, motion_activity),
            (0.10, min(1.0, len(boxes) / 12.0)),
        ]
        active_weight = sum(
            weight
            for weight, value in available_density_terms
            if value is not None
        )
        density_score = (
            sum(weight * value for weight, value in available_density_terms if value is not None)
            / active_weight
            if active_weight
            else 0.0
        )
        luminance_range = (
            (min(color_luminances), max(color_luminances)) if color_luminances else None
        )
        contrast_range = (
            (min(contrast_values), max(contrast_values)) if contrast_values else None
        )
        safe_clearance = safe_pass / safe_total if safe_total else 1.0

        metric_confidence = {
            "screen_coverage": 0.62,
            "overlap": 0.60,
            "role_distribution": 0.95 if visual_objects else 0.30,
            "salience": 0.28,
            "transform_activity": 0.86,
            "safe_region": 0.72,
            "luminance_contrast": 0.78 if contrast_values else 0.0,
            "edge_texture_activity": 0.35 if texture_values else 0.0,
            "motion_activity": 0.32 if motion_values else 0.0,
            "text_legibility": 0.30 if text_legibility else 0.0,
        }
        confidence = sum(metric_confidence.values()) / len(metric_confidence)
        return PerceptualEstimate(
            source="composition_metadata_heuristic",
            confidence=confidence,
            resolution=(max(0, int(width)), max(0, int(height))),
            visible_object_count=len(boxes),
            screen_coverage=coverage,
            overlap=overlap,
            negative_space=negative_space,
            role_distribution=role_distribution,
            foreground_figure_count=foreground_count,
            luminance_range=luminance_range,
            contrast_range=contrast_range,
            edge_texture_activity=texture_activity,
            transform_activity=transform_activity,
            motion_activity=motion_activity,
            dominant_object_id=dominant_id,
            dominant_salience=dominance,
            salience_competition=competition,
            safe_region_clearance=safe_clearance,
            safe_region_violations=safe_total - safe_pass,
            text_legibility_estimate=(
                sum(text_legibility) / len(text_legibility) if text_legibility else None
            ),
            density_score=max(0.0, min(1.0, density_score)),
            metric_confidence=metric_confidence,
            truncated=truncated,
        )

    @staticmethod
    def _texture_proxy(settings: dict[str, object], is_text: bool) -> float | None:
        proxies: list[float] = []
        scales = {
            "density": 60.0,
            "line_count": 400.0,
            "particle_count": 8192.0,
            "fragment_density": 1.0,
            "noise_amount": 1.0,
            "detail": 24.0,
            "turbulence": 1.0,
        }
        for key, divisor in scales.items():
            value = settings.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                proxies.append(max(0.0, min(1.0, float(value) / divisor)))
        text = settings.get("text")
        if is_text and isinstance(text, str):
            proxies.append(max(0.0, min(1.0, len(text) / 320.0)))
        return sum(proxies) / len(proxies) if proxies else None

    @staticmethod
    def _motion_proxy(settings: dict[str, object]) -> float | None:
        scales = {
            "animation_speed": 4.0,
            "speed": 4.0,
            "particle_speed": 4.0,
            "animation_amount": 1.0,
            "motion_amount": 1.0,
            "turbulence": 1.0,
        }
        proxies = []
        for key, divisor in scales.items():
            value = settings.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                proxies.append(max(0.0, min(1.0, abs(float(value)) / divisor)))
        return sum(proxies) / len(proxies) if proxies else None

    @staticmethod
    def evaluate_candidate(
        candidate: PerceptualCandidate,
        context: PerceptualContext,
    ) -> PerceptualEvaluation:
        context.normalize()
        estimate = PerceptualEstimate.from_dict(candidate.estimate.to_dict())
        components: dict[str, float] = {}
        hard_violations: list[str] = []

        if context.density_min == 0.0 and context.density_max == 1.0:
            components["density"] = 1.0
        elif context.density_min <= estimate.density_score <= context.density_max:
            components["density"] = 1.0
        else:
            gap = (
                context.density_min - estimate.density_score
                if estimate.density_score < context.density_min
                else estimate.density_score - context.density_max
            )
            components["density"] = max(0.0, 1.0 - gap)

        if context.minimum_negative_space == 0.0:
            components["negative_space"] = 1.0
        else:
            components["negative_space"] = min(
                1.0,
                estimate.negative_space / context.minimum_negative_space,
            )

        mode = context.attention_mode
        dominance = estimate.dominant_salience
        if mode == "unconstrained" or (mode == "overload" and context.allow_intentional_overload):
            attention_score = 1.0
        elif mode == "focused":
            attention_score = min(1.0, dominance / 0.60)
        elif mode == "hierarchical":
            attention_score = max(0.0, 1.0 - abs(dominance - 0.55) / 0.55)
        elif mode == "distributed":
            attention_score = max(0.0, 1.0 - max(0.0, dominance - 0.40) / 0.60)
        elif mode == "ambiguous":
            attention_score = max(0.0, 1.0 - max(0.0, dominance - 0.35) / 0.65)
        else:
            attention_score = estimate.density_score
        components["attention_hierarchy"] = attention_score

        if context.maximum_motion_activity >= 1.0 or estimate.motion_activity is None:
            components["motion"] = 1.0
        else:
            components["motion"] = max(
                0.0,
                1.0 - max(0.0, estimate.motion_activity - context.maximum_motion_activity),
            )

        if context.minimum_contrast_ratio is None and context.maximum_contrast_ratio is None:
            components["contrast"] = 1.0
        elif estimate.contrast_range is None:
            components["contrast"] = 0.5
        else:
            low, high = estimate.contrast_range
            deviations = []
            if context.minimum_contrast_ratio is not None:
                deviations.append(max(0.0, context.minimum_contrast_ratio - low) / 20.0)
            if context.maximum_contrast_ratio is not None:
                deviations.append(max(0.0, high - context.maximum_contrast_ratio) / 20.0)
            components["contrast"] = max(0.0, 1.0 - sum(deviations))

        components["safe_region"] = estimate.safe_region_clearance
        if (
            context.require_safe_region_clearance
            and estimate.safe_region_clearance < context.minimum_safe_region_clearance
        ):
            hard_violations.append(
                "important foreground/text objects violate the authored safe region"
            )

        if context.maximum_foreground_figures:
            components["foreground_count"] = max(
                0.0,
                1.0
                - max(
                    0,
                    estimate.foreground_figure_count - context.maximum_foreground_figures,
                )
                / max(1, context.maximum_foreground_figures),
            )
        else:
            components["foreground_count"] = 1.0

        weights = {
            "density": 0.24,
            "negative_space": 0.14,
            "attention_hierarchy": 0.27,
            "motion": 0.10,
            "contrast": 0.08,
            "safe_region": 0.12,
            "foreground_count": 0.05,
        }
        score = sum(weights[key] * components[key] for key in weights)
        if hard_violations:
            score = min(score, 0.0)
        return PerceptualEvaluation(
            candidate_id=str(candidate.candidate_id),
            action=str(candidate.action),
            score=max(0.0, min(1.0, score)),
            component_scores=components,
            hard_violations=hard_violations,
        )

    @classmethod
    def rank_candidates(
        cls,
        candidates: list[PerceptualCandidate],
        context: PerceptualContext,
    ) -> list[PerceptualEvaluation]:
        if not isinstance(candidates, list) or not candidates:
            raise ValueError("Perceptual ranking requires at least one candidate.")
        if len(candidates) > 64:
            raise ValueError("Perceptual ranking is limited to 64 candidates.")
        results = [cls.evaluate_candidate(item, context) for item in candidates]
        return sorted(
            results,
            key=lambda item: (
                item.accepted,
                item.score,
                item.action == "hold",
            ),
            reverse=True,
        )

    @staticmethod
    def has_meaningful_intent(context: PerceptualContext) -> bool:
        context.normalize()
        return context.has_authored_constraints
