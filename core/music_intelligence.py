from __future__ import annotations

import hashlib
import json
import math
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from typing import Any
from uuid import uuid4


MUSIC_EVENT_SCHEMA_VERSION = 1
AUDIO_OBSERVATION_SCHEMA_VERSION = 1
MAPPING_RULE_SCHEMA_VERSION = 1
VISUAL_CUE_SCHEMA_VERSION = 1
VISUAL_SCORE_SCHEMA_VERSION = 1

MAX_SCORE_MAPPINGS = 256
MAX_SCORE_CUES = 16384
MAX_SCORE_HYPOTHESES = 1024
MAX_EVENT_PAYLOAD_ITEMS = 64
MAX_EVENT_PAYLOAD_DEPTH = 4
MAX_EVENT_HISTORY = 4096

SOURCE_CLASSES = frozenset(
    {
        "authored",
        "imported_structured",
        "offline_analysis_hypothesis",
        "live_audio_observation",
        "performer",
    }
)
SOURCE_AUTHORITY = {
    "authored": 100,
    "imported_structured": 80,
    "offline_analysis_hypothesis": 60,
    "live_audio_observation": 40,
    "performer": 120,
}
EVENT_TYPES = frozenset(
    {
        "composition_start",
        "composition_end",
        "section_enter",
        "section_exit",
        "phrase_enter",
        "phrase_exit",
        "motif_entry",
        "motif_exit",
        "pattern_entry",
        "pattern_exit",
        "breakdown",
        "return",
        "transition",
        "tempo_change",
        "meter_change",
        "performer_cue",
        "custom",
    }
)
MUSIC_CLOCK_DOMAINS = frozenset(
    {"authored_music_bar_beat", "performance_monotonic"}
)
AUDIO_CLOCK_DOMAINS = frozenset({"audio_sample", "performance_monotonic"})
AUDIO_SOURCE_CLASSES = frozenset(
    {"live_audio_observation", "offline_analysis_hypothesis"}
)
AUDIO_FEATURES = frozenset(
    {
        "rms",
        "peak",
        "onset_strength",
        "spectral_flux",
        "spectral_centroid",
        "spectral_flatness",
        "low_band_energy",
        "mid_band_energy",
        "high_band_energy",
        "tempo_estimate",
        "beat_confidence",
        "custom",
    }
)
MAPPING_SOURCE_TYPES = frozenset(
    {"music_event", "audio_observation", "performer_event"}
)
MAPPING_MODES = frozenset(
    {"continuous", "event", "structural", "categorical", "gesture", "stochastic"}
)
MAPPING_TARGET_TYPES = frozenset(
    {"visual_object", "visual_motif", "visual_pattern", "scene", "macro"}
)
MAPPING_ACTIONS = frozenset(
    {
        "reveal",
        "conceal",
        "fade",
        "move",
        "rotate",
        "motif_return",
        "pattern_audition",
        "hold",
        "macro_set",
        "scene_select",
        "visual_intent",
    }
)
MAPPING_CURVES = frozenset(
    {"linear", "smoothstep", "ease_in", "ease_out", "ease_in_out", "step"}
)
MAPPING_CONFLICT_POLICIES = frozenset(
    {"highest_priority", "allow_parallel", "reject"}
)
MAPPING_SEED_POLICIES = frozenset(
    {"none", "fixed", "source_event", "composition_seed_plus_mapping_id"}
)
MISSING_DATA_BEHAVIORS = frozenset(
    {"ignore", "hold_last", "reset_to_default", "decay_to_safe"}
)
CUE_TIME_BASES = frozenset(
    {"authored_music", "performance_monotonic", "immediate"}
)
SCORE_TIME_BASES = frozenset({"authored_music", "visual_clock", "mixed"})


def _identifier(value: object, label: str, *, optional: bool = False) -> str:
    result = str(value or "").strip()
    if not result and not optional:
        raise ValueError(f"{label} cannot be empty.")
    if len(result) > 128:
        raise ValueError(f"{label} must be at most 128 characters.")
    return result


def _number(
    value: object,
    label: str,
    *,
    minimum: float = -1_000_000_000.0,
    maximum: float = 1_000_000_000.0,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise ValueError(f"{label} must be finite and in [{minimum}, {maximum}].")
    return result


def _confidence(value: object, label: str = "Confidence") -> float:
    return _number(value, label, minimum=0.0, maximum=1.0)


def _seed(value: object, label: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an unsigned 64-bit integer.")
    if not 0 <= value <= 18_446_744_073_709_551_615:
        raise ValueError(f"{label} must be an unsigned 64-bit integer.")
    return value


def _revision(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer.")
    return value


def _safe_json(value: object, label: str, depth: int = 0) -> object:
    if depth > MAX_EVENT_PAYLOAD_DEPTH:
        raise ValueError(f"{label} is nested too deeply.")
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        if len(value) > 512:
            raise ValueError(f"{label} strings must be at most 512 characters.")
        return value
    if isinstance(value, int):
        if abs(value) > 1_000_000_000:
            raise ValueError(f"{label} integer is outside its permitted range.")
        return value
    if isinstance(value, float):
        if not math.isfinite(value) or abs(value) > 1_000_000_000:
            raise ValueError(f"{label} number must be finite and bounded.")
        return value
    if isinstance(value, (list, tuple)):
        if len(value) > MAX_EVENT_PAYLOAD_ITEMS:
            raise ValueError(f"{label} arrays are limited to {MAX_EVENT_PAYLOAD_ITEMS} items.")
        return [
            _safe_json(item, label, depth + 1)
            for item in value
        ]
    if isinstance(value, dict):
        if len(value) > MAX_EVENT_PAYLOAD_ITEMS:
            raise ValueError(f"{label} objects are limited to {MAX_EVENT_PAYLOAD_ITEMS} keys.")
        result: dict[str, object] = {}
        for raw_key, raw_value in value.items():
            key = str(raw_key).strip()
            if not key or len(key) > 64:
                raise ValueError(f"{label} object keys must contain 1–64 characters.")
            if key in result:
                raise ValueError(f"{label} contains duplicate key {key!r}.")
            result[key] = _safe_json(raw_value, label, depth + 1)
        return result
    raise ValueError(f"{label} contains a non-JSON value.")


def _pair(value: object, label: str) -> tuple[float, float]:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError(f"{label} must contain two numeric values.")
    lower = _number(value[0], f"{label} minimum")
    upper = _number(value[1], f"{label} maximum")
    if lower >= upper:
        raise ValueError(f"{label} minimum must be less than maximum.")
    return lower, upper


def _musical_position(value: object) -> dict[str, int | float]:
    if not isinstance(value, dict):
        raise ValueError("Musical position must be an object.")
    bar = value.get("bar")
    beat = value.get("beat")
    beats_per_bar = value.get("beats_per_bar", 4)
    if isinstance(bar, bool) or not isinstance(bar, int) or not 1 <= bar <= 10_000_000:
        raise ValueError("Musical position bar must be in [1, 10,000,000].")
    if (
        isinstance(beats_per_bar, bool)
        or not isinstance(beats_per_bar, int)
        or not 1 <= beats_per_bar <= 16
    ):
        raise ValueError("Musical position beats_per_bar must be in [1, 16].")
    selected_beat = _number(beat, "Musical position beat", minimum=1.0, maximum=16.0)
    if selected_beat > beats_per_bar + 1e-9:
        raise ValueError("Musical position beat must be inside its meter.")
    return {
        "bar": bar,
        "beat": selected_beat,
        "beats_per_bar": beats_per_bar,
    }


def _source_class(value: object, label: str = "Source class") -> str:
    result = str(value).strip()
    if result not in SOURCE_CLASSES:
        raise ValueError(f"Unsupported {label.lower()}: {result!r}.")
    return result


@dataclass
class MusicEvent:
    """A structured musical fact or explicitly marked offline hypothesis."""

    event_id: str = field(default_factory=lambda: uuid4().hex)
    source_id: str = "authoring"
    source_class: str = "authored"
    event_type: str = "custom"
    clock_domain: str = "authored_music_bar_beat"
    musical_position: dict[str, int | float] | None = None
    timestamp_monotonic: float | None = None
    duration_seconds: float | None = None
    duration_beats: float | None = None
    source_entity_id: str = ""
    sequence: int | None = None
    confidence: float = 1.0
    accepted: bool | None = None
    payload: dict[str, object] = field(default_factory=dict)
    provenance: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.accepted is None:
            self.accepted = self.source_class != "offline_analysis_hypothesis"

    def normalize(self) -> None:
        self.event_id = _identifier(self.event_id, "Music event ID")
        self.source_id = _identifier(self.source_id, "Music event source ID")
        self.source_class = _source_class(self.source_class)
        if self.source_class == "live_audio_observation":
            raise ValueError(
                "Live audio measurements must use AudioObservation, not MusicEvent."
            )
        self.event_type = str(self.event_type).strip()
        if self.event_type not in EVENT_TYPES:
            raise ValueError(f"Unsupported music event type: {self.event_type!r}.")
        self.clock_domain = str(self.clock_domain).strip()
        if self.clock_domain not in MUSIC_CLOCK_DOMAINS:
            raise ValueError(f"Unsupported music clock domain: {self.clock_domain!r}.")
        if self.musical_position is not None:
            self.musical_position = _musical_position(self.musical_position)
        if (
            self.clock_domain == "authored_music_bar_beat"
            and self.musical_position is None
        ):
            raise ValueError("Authored music events require a musical bar/beat position.")
        if (
            self.clock_domain == "performance_monotonic"
            and self.timestamp_monotonic is None
        ):
            raise ValueError(
                "Performance-monotonic music events require a timestamp."
            )
        if self.timestamp_monotonic is not None:
            self.timestamp_monotonic = _number(
                self.timestamp_monotonic,
                "Music event monotonic timestamp",
                minimum=0.0,
                maximum=1e12,
            )
        for name in ("duration_seconds", "duration_beats"):
            value = getattr(self, name)
            if value is not None:
                selected = _number(value, f"Music event {name}", minimum=0.0, maximum=1e9)
                setattr(self, name, selected)
        self.source_entity_id = _identifier(
            self.source_entity_id,
            "Music source entity ID",
            optional=True,
        )
        if self.sequence is not None and (
            isinstance(self.sequence, bool)
            or not isinstance(self.sequence, int)
            or self.sequence < 0
        ):
            raise ValueError("Music event sequence must be a non-negative integer.")
        self.confidence = _confidence(self.confidence, "Music event confidence")
        if self.accepted is None:
            self.accepted = self.source_class != "offline_analysis_hypothesis"
        elif not isinstance(self.accepted, bool):
            raise ValueError("Music event accepted must be a boolean.")
        if not isinstance(self.payload, dict) or not isinstance(self.provenance, dict):
            raise ValueError("Music event payload and provenance must be objects.")
        self.payload = _safe_json(self.payload, "Music event payload")
        self.provenance = _safe_json(self.provenance, "Music event provenance")

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {"schema_version": MUSIC_EVENT_SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: object) -> MusicEvent:
        if not isinstance(data, dict):
            raise ValueError("Music event must be an object.")
        version = int(data.get("schema_version", MUSIC_EVENT_SCHEMA_VERSION))
        if version > MUSIC_EVENT_SCHEMA_VERSION:
            raise ValueError(
                f"Music event schema {version} is newer than supported schema "
                f"{MUSIC_EVENT_SCHEMA_VERSION}."
            )
        values = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__
        }
        result = cls(**values)
        result.normalize()
        return result


@dataclass
class AudioObservation:
    """A measured or inferred audio feature with a separate audio/monotonic clock."""

    observation_id: str = field(default_factory=lambda: uuid4().hex)
    source_id: str = "audio"
    source_class: str = "live_audio_observation"
    feature: str = "rms"
    clock_domain: str = "performance_monotonic"
    timestamp_monotonic: float | None = None
    sample_index: int | None = None
    sample_rate: int | None = None
    window_seconds: float = 0.05
    hop_seconds: float = 0.025
    value: float = 0.0
    units: str = "normalized"
    normalized_value: float | None = None
    confidence: float = 1.0
    accepted: bool | None = None
    provenance: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.accepted is None:
            self.accepted = self.source_class != "offline_analysis_hypothesis"

    def normalize(self) -> None:
        self.observation_id = _identifier(self.observation_id, "Audio observation ID")
        self.source_id = _identifier(self.source_id, "Audio observation source ID")
        self.source_class = _source_class(
            self.source_class,
            "Audio observation source class",
        )
        if self.source_class not in AUDIO_SOURCE_CLASSES:
            raise ValueError(
                "Audio observation source class must be live audio or offline analysis."
            )
        self.feature = str(self.feature).strip()
        if self.feature not in AUDIO_FEATURES:
            raise ValueError(f"Unsupported audio feature: {self.feature!r}.")
        self.clock_domain = str(self.clock_domain).strip()
        if self.clock_domain not in AUDIO_CLOCK_DOMAINS:
            raise ValueError(f"Unsupported audio clock domain: {self.clock_domain!r}.")
        if self.timestamp_monotonic is not None:
            self.timestamp_monotonic = _number(
                self.timestamp_monotonic,
                "Audio observation timestamp",
                minimum=0.0,
                maximum=1e12,
            )
        if self.sample_index is not None and (
            isinstance(self.sample_index, bool)
            or not isinstance(self.sample_index, int)
            or self.sample_index < 0
        ):
            raise ValueError("Audio sample index must be a non-negative integer.")
        if self.sample_rate is not None and (
            isinstance(self.sample_rate, bool)
            or not isinstance(self.sample_rate, int)
            or not 1 <= self.sample_rate <= 768_000
        ):
            raise ValueError("Audio sample rate must be in [1, 768000].")
        if self.clock_domain == "audio_sample" and (
            self.sample_index is None or self.sample_rate is None
        ):
            raise ValueError("Audio-sample clock observations require index and sample rate.")
        self.window_seconds = _number(
            self.window_seconds,
            "Audio observation window",
            minimum=0.001,
            maximum=60.0,
        )
        self.hop_seconds = _number(
            self.hop_seconds,
            "Audio observation hop",
            minimum=0.001,
            maximum=60.0,
        )
        self.value = _number(self.value, "Audio observation value")
        self.units = _identifier(self.units, "Audio observation units")
        if self.normalized_value is not None:
            self.normalized_value = _confidence(
                self.normalized_value,
                "Normalized audio observation value",
            )
        self.confidence = _confidence(
            self.confidence,
            "Audio observation confidence",
        )
        if self.accepted is None:
            self.accepted = self.source_class != "offline_analysis_hypothesis"
        elif not isinstance(self.accepted, bool):
            raise ValueError("Audio observation accepted must be a boolean.")
        if (
            self.clock_domain == "performance_monotonic"
            and self.timestamp_monotonic is None
        ):
            raise ValueError(
                "Performance-monotonic audio observations require a timestamp."
            )
        if not isinstance(self.provenance, dict):
            raise ValueError("Audio observation provenance must be an object.")
        self.provenance = _safe_json(
            self.provenance,
            "Audio observation provenance",
        )

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {
            "schema_version": AUDIO_OBSERVATION_SCHEMA_VERSION,
            **asdict(self),
        }

    @classmethod
    def from_dict(cls, data: object) -> AudioObservation:
        if not isinstance(data, dict):
            raise ValueError("Audio observation must be an object.")
        version = int(data.get("schema_version", AUDIO_OBSERVATION_SCHEMA_VERSION))
        if version > AUDIO_OBSERVATION_SCHEMA_VERSION:
            raise ValueError(
                f"Audio observation schema {version} is newer than supported schema "
                f"{AUDIO_OBSERVATION_SCHEMA_VERSION}."
            )
        values = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__
        }
        result = cls(**values)
        result.normalize()
        return result


@dataclass
class MappingRule:
    """Reusable, explicit source-to-visual mapping contract."""

    mapping_id: str = field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    enabled: bool = True
    source_type: str = "music_event"
    source_key: str = "motif_entry"
    source_classes: list[str] = field(default_factory=list)
    source_entity_id: str = ""
    source_value_key: str = ""
    target_type: str = "visual_object"
    target_id: str = ""
    target_object_ids: list[str] = field(default_factory=list)
    action: str = "reveal"
    mode: str = "event"
    input_units: str = "event"
    output_units: str = "visual_action"
    input_range: tuple[float, float] = (0.0, 1.0)
    output_range: tuple[float, float] = (0.0, 1.0)
    curve: str = "linear"
    smoothing_ms: float = 0.0
    threshold: float | None = None
    hysteresis: float = 0.0
    update_rate_hz: float = 30.0
    maximum_latency_ms: float = 100.0
    stale_after_seconds: float = 2.0
    minimum_confidence: float = 0.0
    priority: int = 50
    conflict_policy: str = "highest_priority"
    seed_policy: str = "source_event"
    seed: int | None = None
    safety_clamp: tuple[float, float] | None = None
    missing_data_behavior: str = "ignore"
    target_payload: dict[str, object] = field(default_factory=dict)
    intent: str = ""

    def normalize(self) -> None:
        self.mapping_id = _identifier(self.mapping_id, "Mapping rule ID")
        self.revision = _revision(self.revision, "Mapping rule revision")
        if not isinstance(self.enabled, bool):
            raise ValueError("Mapping rule enabled must be a boolean.")
        self.source_type = str(self.source_type).strip()
        if self.source_type not in MAPPING_SOURCE_TYPES:
            raise ValueError(f"Unsupported mapping source type: {self.source_type!r}.")
        self.source_key = _identifier(self.source_key, "Mapping source key")
        if not isinstance(self.source_classes, (tuple, list)):
            raise ValueError("Mapping source_classes must be a list.")
        normalized_classes = []
        for value in self.source_classes:
            selected = _source_class(value)
            if selected not in normalized_classes:
                normalized_classes.append(selected)
        allowed_source_classes = {
            "music_event": {
                "authored",
                "imported_structured",
                "offline_analysis_hypothesis",
            },
            "performer_event": {"performer"},
            "audio_observation": {
                "live_audio_observation",
                "offline_analysis_hypothesis",
            },
        }[self.source_type]
        unsupported_classes = set(normalized_classes) - allowed_source_classes
        if unsupported_classes:
            raise ValueError(
                "Mapping source classes are incompatible with source type: "
                + ", ".join(sorted(unsupported_classes))
            )
        self.source_classes = normalized_classes
        self.source_entity_id = _identifier(
            self.source_entity_id,
            "Mapping source entity ID",
            optional=True,
        )
        self.source_value_key = _identifier(
            self.source_value_key,
            "Mapping source value key",
            optional=True,
        )
        self.target_type = str(self.target_type).strip()
        if self.target_type not in MAPPING_TARGET_TYPES:
            raise ValueError(f"Unsupported mapping target type: {self.target_type!r}.")
        self.target_id = _identifier(self.target_id, "Mapping target ID")
        if not isinstance(self.target_object_ids, (tuple, list)):
            raise ValueError("Mapping target_object_ids must be a list.")
        targets = []
        for value in self.target_object_ids:
            selected = _identifier(value, "Mapping target visual object ID")
            if selected not in targets:
                targets.append(selected)
            if len(targets) > 32:
                raise ValueError("A mapping rule may target at most 32 visual objects.")
        self.target_object_ids = targets
        self.action = str(self.action).strip()
        if self.action not in MAPPING_ACTIONS:
            raise ValueError(f"Unsupported mapping action: {self.action!r}.")
        expected_target = {
            "pattern_audition": "visual_pattern",
            "motif_return": "visual_motif",
            "scene_select": "scene",
            "macro_set": "macro",
            "reveal": "visual_object",
            "conceal": "visual_object",
            "fade": "visual_object",
            "move": "visual_object",
            "rotate": "visual_object",
        }.get(self.action)
        if expected_target is not None and self.target_type != expected_target:
            raise ValueError(
                f"Mapping action {self.action!r} requires target type {expected_target!r}."
            )
        self.mode = str(self.mode).strip()
        if self.mode not in MAPPING_MODES:
            raise ValueError(f"Unsupported mapping mode: {self.mode!r}.")
        self.input_units = _identifier(self.input_units, "Mapping input units")
        self.output_units = _identifier(self.output_units, "Mapping output units")
        self.input_range = _pair(self.input_range, "Mapping input range")
        self.output_range = _pair(self.output_range, "Mapping output range")
        self.curve = str(self.curve).strip()
        if self.curve not in MAPPING_CURVES:
            raise ValueError(f"Unsupported mapping curve: {self.curve!r}.")
        self.smoothing_ms = _number(
            self.smoothing_ms,
            "Mapping smoothing",
            minimum=0.0,
            maximum=10_000.0,
        )
        if self.threshold is not None:
            self.threshold = _number(
                self.threshold,
                "Mapping threshold",
                minimum=0.0,
                maximum=1.0,
            )
        self.hysteresis = _number(
            self.hysteresis,
            "Mapping hysteresis",
            minimum=0.0,
            maximum=1.0,
        )
        self.update_rate_hz = _number(
            self.update_rate_hz,
            "Mapping update rate",
            minimum=0.1,
            maximum=240.0,
        )
        self.maximum_latency_ms = _number(
            self.maximum_latency_ms,
            "Mapping maximum latency",
            minimum=0.0,
            maximum=5000.0,
        )
        self.stale_after_seconds = _number(
            self.stale_after_seconds,
            "Mapping stale-after duration",
            minimum=0.0,
            maximum=3600.0,
        )
        self.minimum_confidence = _confidence(
            self.minimum_confidence,
            "Mapping minimum confidence",
        )
        if (
            isinstance(self.priority, bool)
            or not isinstance(self.priority, int)
            or not 0 <= self.priority <= 100
        ):
            raise ValueError("Mapping priority must be an integer in [0, 100].")
        self.conflict_policy = str(self.conflict_policy).strip()
        if self.conflict_policy not in MAPPING_CONFLICT_POLICIES:
            raise ValueError(
                f"Unsupported mapping conflict policy: {self.conflict_policy!r}."
            )
        self.seed_policy = str(self.seed_policy).strip()
        if self.seed_policy not in MAPPING_SEED_POLICIES:
            raise ValueError(f"Unsupported mapping seed policy: {self.seed_policy!r}.")
        self.seed = _seed(self.seed, "Mapping seed")
        if self.seed_policy == "fixed" and self.seed is None:
            raise ValueError("Fixed-seed mapping rules require an authored seed.")
        if self.mode == "stochastic" and self.seed_policy == "none":
            raise ValueError("Stochastic mapping rules require a deterministic seed policy.")
        if self.safety_clamp is not None:
            self.safety_clamp = _pair(self.safety_clamp, "Mapping safety clamp")
        self.missing_data_behavior = str(self.missing_data_behavior).strip()
        if self.missing_data_behavior not in MISSING_DATA_BEHAVIORS:
            raise ValueError(
                f"Unsupported missing-data behaviour: {self.missing_data_behavior!r}."
            )
        if not isinstance(self.target_payload, dict):
            raise ValueError("Mapping target payload must be an object.")
        self.target_payload = _safe_json(
            self.target_payload,
            "Mapping target payload",
        )
        if self.mode == "categorical":
            category_map = self.target_payload.get("category_map")
            if not isinstance(category_map, dict) or not category_map:
                raise ValueError("Categorical mappings require a non-empty category_map.")
        if self.mode == "stochastic":
            choices = self.target_payload.get("choices")
            if not isinstance(choices, list) or not 2 <= len(choices) <= 32:
                raise ValueError("Stochastic mappings require 2–32 authored choices.")
        self.intent = str(self.intent).strip()
        if len(self.intent) > 512:
            raise ValueError("Mapping intent must be at most 512 characters.")

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {"schema_version": MAPPING_RULE_SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: object) -> MappingRule:
        if not isinstance(data, dict):
            raise ValueError("Mapping rule must be an object.")
        version = int(data.get("schema_version", MAPPING_RULE_SCHEMA_VERSION))
        if version > MAPPING_RULE_SCHEMA_VERSION:
            raise ValueError(
                f"Mapping rule schema {version} is newer than supported schema "
                f"{MAPPING_RULE_SCHEMA_VERSION}."
            )
        values = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__
        }
        for name in ("input_range", "output_range", "safety_clamp"):
            if isinstance(values.get(name), list):
                values[name] = tuple(values[name])
        result = cls(**values)
        result.normalize()
        return result


@dataclass
class VisualCue:
    """One mapped visual intention, separate from measured music/audio inputs."""

    cue_id: str = field(default_factory=lambda: uuid4().hex)
    source_id: str = ""
    source_class: str = "authored"
    source_record_id: str = ""
    mapping_id: str = ""
    target_type: str = "visual_object"
    target_id: str = ""
    target_object_ids: list[str] = field(default_factory=list)
    action: str = "hold"
    mode: str = "event"
    time_basis: str = "authored_music"
    musical_position: dict[str, int | float] | None = None
    timestamp_monotonic: float | None = None
    duration_seconds: float | None = None
    value: float | None = None
    units: str = ""
    confidence: float = 1.0
    priority: int = 50
    seed: int | None = None
    payload: dict[str, object] = field(default_factory=dict)
    provenance: dict[str, object] = field(default_factory=dict)
    intent: str = ""

    def normalize(self) -> None:
        self.cue_id = _identifier(self.cue_id, "Visual cue ID")
        self.source_id = _identifier(self.source_id, "Visual cue source ID")
        self.source_class = _source_class(self.source_class)
        self.source_record_id = _identifier(
            self.source_record_id,
            "Visual cue source record ID",
        )
        self.mapping_id = _identifier(self.mapping_id, "Visual cue mapping ID")
        self.target_type = str(self.target_type).strip()
        if self.target_type not in MAPPING_TARGET_TYPES:
            raise ValueError(f"Unsupported visual cue target type: {self.target_type!r}.")
        self.target_id = _identifier(self.target_id, "Visual cue target ID")
        if not isinstance(self.target_object_ids, (tuple, list)):
            raise ValueError("Visual cue target_object_ids must be a list.")
        self.target_object_ids = [
            _identifier(value, "Visual cue target object ID")
            for value in self.target_object_ids
        ][:32]
        self.action = str(self.action).strip()
        if self.action not in MAPPING_ACTIONS:
            raise ValueError(f"Unsupported visual cue action: {self.action!r}.")
        self.mode = str(self.mode).strip()
        if self.mode not in MAPPING_MODES:
            raise ValueError(f"Unsupported visual cue mode: {self.mode!r}.")
        self.time_basis = str(self.time_basis).strip()
        if self.time_basis not in CUE_TIME_BASES:
            raise ValueError(f"Unsupported visual cue time basis: {self.time_basis!r}.")
        if self.musical_position is not None:
            self.musical_position = _musical_position(self.musical_position)
        if self.time_basis == "authored_music" and self.musical_position is None:
            raise ValueError("Authored-music cues require a musical position.")
        if self.time_basis == "performance_monotonic":
            if self.timestamp_monotonic is None:
                raise ValueError("Performance-monotonic cues require a timestamp.")
        if self.timestamp_monotonic is not None:
            self.timestamp_monotonic = _number(
                self.timestamp_monotonic,
                "Visual cue timestamp",
                minimum=0.0,
                maximum=1e12,
            )
        if self.duration_seconds is not None:
            self.duration_seconds = _number(
                self.duration_seconds,
                "Visual cue duration",
                minimum=0.0,
                maximum=1e9,
            )
        if self.value is not None:
            self.value = _number(self.value, "Visual cue value")
        self.units = _identifier(self.units, "Visual cue units", optional=True)
        self.confidence = _confidence(self.confidence, "Visual cue confidence")
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValueError("Visual cue priority must be an integer.")
        if not 0 <= self.priority <= 100:
            raise ValueError("Visual cue priority must be in [0, 100].")
        self.seed = _seed(self.seed, "Visual cue seed")
        if not isinstance(self.payload, dict) or not isinstance(self.provenance, dict):
            raise ValueError("Visual cue payload and provenance must be objects.")
        self.payload = _safe_json(self.payload, "Visual cue payload")
        self.provenance = _safe_json(self.provenance, "Visual cue provenance")
        self.intent = str(self.intent).strip()
        if len(self.intent) > 512:
            raise ValueError("Visual cue intent must be at most 512 characters.")

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {"schema_version": VISUAL_CUE_SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: object) -> VisualCue:
        if not isinstance(data, dict):
            raise ValueError("Visual cue must be an object.")
        version = int(data.get("schema_version", VISUAL_CUE_SCHEMA_VERSION))
        if version > VISUAL_CUE_SCHEMA_VERSION:
            raise ValueError(
                f"Visual cue schema {version} is newer than supported schema "
                f"{VISUAL_CUE_SCHEMA_VERSION}."
            )
        values = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__
        }
        if isinstance(values.get("musical_position"), dict):
            values["musical_position"] = dict(values["musical_position"])
        result = cls(**values)
        result.normalize()
        return result


SECTION_SCHEMA_VERSION = 1
MOTIF_RELATIONSHIP_SCHEMA_VERSION = 1
SECTION_FUNCTIONS = frozenset(
    {
        "introduction",
        "exposition",
        "development",
        "breakdown",
        "build",
        "drop",
        "interlude",
        "transition",
        "climax",
        "outro",
        "coda",
        "custom",
    }
)
MOTIF_RELATIONSHIPS = frozenset(
    {
        "reinforce",
        "contrast",
        "answer",
        "call_and_response",
        "counterpoint",
        "fragment",
        "transform",
        "return",
        "independent",
        "custom",
    }
)


@dataclass
class ScoreSection:
    """A source-aware section interval in the authored or imported musical form."""

    section_id: str = field(default_factory=lambda: uuid4().hex)
    label: str = "Untitled Section"
    function: str = "custom"
    start: dict[str, int | float] = field(
        default_factory=lambda: {"bar": 1, "beat": 1, "beats_per_bar": 4}
    )
    end: dict[str, int | float] | None = None
    source_class: str = "authored"
    confidence: float = 1.0
    accepted: bool | None = None
    provenance: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.accepted is None:
            self.accepted = self.source_class != "offline_analysis_hypothesis"

    def normalize(self) -> None:
        self.section_id = _identifier(self.section_id, "Score section ID")
        self.label = str(self.label).strip()
        if not self.label or len(self.label) > 128:
            raise ValueError("Score section label must contain 1–128 characters.")
        self.function = str(self.function).strip()
        if self.function not in SECTION_FUNCTIONS:
            raise ValueError(f"Unsupported score section function: {self.function!r}.")
        self.start = _musical_position(self.start)
        if self.end is not None:
            self.end = _musical_position(self.end)
            if (
                int(self.end["bar"]), float(self.end["beat"])
            ) <= (
                int(self.start["bar"]), float(self.start["beat"])
            ):
                raise ValueError("Score section end must follow its start position.")
        self.source_class = _source_class(self.source_class)
        self.confidence = _confidence(self.confidence, "Score section confidence")
        if self.accepted is None:
            self.accepted = self.source_class != "offline_analysis_hypothesis"
        elif not isinstance(self.accepted, bool):
            raise ValueError("Score section accepted must be a boolean.")
        if not isinstance(self.provenance, dict):
            raise ValueError("Score section provenance must be an object.")
        self.provenance = _safe_json(self.provenance, "Score section provenance")

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {"schema_version": SECTION_SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, data: object) -> ScoreSection:
        if not isinstance(data, dict):
            raise ValueError("Score section must be an object.")
        version = int(data.get("schema_version", SECTION_SCHEMA_VERSION))
        if version > SECTION_SCHEMA_VERSION:
            raise ValueError("Score section schema is newer than supported.")
        values = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__
        }
        result = cls(**values)
        result.normalize()
        return result


@dataclass
class MotifRelationship:
    """An explicit musical-motif to visual-motif relationship."""

    relationship_id: str = field(default_factory=lambda: uuid4().hex)
    music_motif_id: str = ""
    visual_motif_id: str = ""
    relationship: str = "reinforce"
    musical_position: dict[str, int | float] | None = None
    section_id: str = ""
    source_class: str = "authored"
    confidence: float = 1.0
    intent: str = ""
    provenance: dict[str, object] = field(default_factory=dict)

    def normalize(self) -> None:
        self.relationship_id = _identifier(
            self.relationship_id,
            "Motif relationship ID",
        )
        self.music_motif_id = _identifier(
            self.music_motif_id,
            "Music motif ID",
        )
        self.visual_motif_id = _identifier(
            self.visual_motif_id,
            "Visual motif ID",
        )
        self.relationship = str(self.relationship).strip()
        if self.relationship not in MOTIF_RELATIONSHIPS:
            raise ValueError(
                f"Unsupported motif relationship: {self.relationship!r}."
            )
        if self.musical_position is not None:
            self.musical_position = _musical_position(self.musical_position)
        self.section_id = _identifier(
            self.section_id,
            "Motif relationship section ID",
            optional=True,
        )
        self.source_class = _source_class(self.source_class)
        self.confidence = _confidence(
            self.confidence,
            "Motif relationship confidence",
        )
        self.intent = str(self.intent).strip()
        if len(self.intent) > 512:
            raise ValueError("Motif relationship intent must be at most 512 characters.")
        if not isinstance(self.provenance, dict):
            raise ValueError("Motif relationship provenance must be an object.")
        self.provenance = _safe_json(
            self.provenance,
            "Motif relationship provenance",
        )

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {
            "schema_version": MOTIF_RELATIONSHIP_SCHEMA_VERSION,
            **asdict(self),
        }

    @classmethod
    def from_dict(cls, data: object) -> MotifRelationship:
        if not isinstance(data, dict):
            raise ValueError("Motif relationship must be an object.")
        version = int(data.get("schema_version", MOTIF_RELATIONSHIP_SCHEMA_VERSION))
        if version > MOTIF_RELATIONSHIP_SCHEMA_VERSION:
            raise ValueError("Motif relationship schema is newer than supported.")
        values = {
            key: value
            for key, value in data.items()
            if key in cls.__dataclass_fields__
        }
        result = cls(**values)
        result.normalize()
        return result


@dataclass
class VisualScore:
    """Persisted authored visual score, mappings, cues and reviewable hypotheses."""

    score_id: str = field(default_factory=lambda: uuid4().hex)
    name: str = "Untitled Visual Score"
    time_basis: str = "authored_music"
    revision: int = 0
    mapping_rules: list[MappingRule] = field(default_factory=list)
    cues: list[VisualCue] = field(default_factory=list)
    music_hypotheses: list[MusicEvent] = field(default_factory=list)
    audio_hypotheses: list[AudioObservation] = field(default_factory=list)
    accepted_music_hypotheses: list[MusicEvent] = field(default_factory=list)
    accepted_audio_hypotheses: list[AudioObservation] = field(default_factory=list)
    rejected_hypotheses: list[dict[str, object]] = field(default_factory=list)
    sections: list[ScoreSection] = field(default_factory=list)
    motif_relationships: list[MotifRelationship] = field(default_factory=list)

    def normalize(self) -> None:
        self.score_id = _identifier(self.score_id, "Visual score ID")
        self.name = str(self.name).strip()
        if not self.name or len(self.name) > 128:
            raise ValueError("Visual score name must contain 1–128 characters.")
        self.time_basis = str(self.time_basis).strip()
        if self.time_basis not in SCORE_TIME_BASES:
            raise ValueError(f"Unsupported visual score time basis: {self.time_basis!r}.")
        self.revision = _revision(self.revision, "Visual score revision")
        self._normalize_collection(self.mapping_rules, MappingRule, MAX_SCORE_MAPPINGS)
        self._normalize_collection(self.cues, VisualCue, MAX_SCORE_CUES)
        self._normalize_collection(
            self.music_hypotheses,
            MusicEvent,
            MAX_SCORE_HYPOTHESES,
        )
        self._normalize_collection(
            self.audio_hypotheses,
            AudioObservation,
            MAX_SCORE_HYPOTHESES,
        )
        self._normalize_collection(
            self.accepted_music_hypotheses,
            MusicEvent,
            MAX_SCORE_HYPOTHESES,
        )
        self._normalize_collection(
            self.accepted_audio_hypotheses,
            AudioObservation,
            MAX_SCORE_HYPOTHESES,
        )
        self._normalize_collection(
            self.sections,
            ScoreSection,
            MAX_SCORE_HYPOTHESES,
        )
        self._normalize_collection(
            self.motif_relationships,
            MotifRelationship,
            MAX_SCORE_HYPOTHESES,
        )
        known_section_ids = {
            item.section_id for item in self.sections
        }
        orphaned_relationships = sorted(
            item.relationship_id
            for item in self.motif_relationships
            if item.section_id and item.section_id not in known_section_ids
        )
        if orphaned_relationships:
            raise ValueError(
                "Visual score motif relationships reference unknown sections: "
                + ", ".join(orphaned_relationships)
            )
        if (
            not isinstance(self.rejected_hypotheses, list)
            or len(self.rejected_hypotheses) > MAX_SCORE_HYPOTHESES
        ):
            raise ValueError("Visual score rejected_hypotheses must be a bounded list.")
        self.rejected_hypotheses = [
            _safe_json(value, "Visual score rejected_hypotheses")
            for value in self.rejected_hypotheses
        ]

    @staticmethod
    def _normalize_collection(
        values: list[object],
        model: type,
        limit: int,
    ) -> None:
        if not isinstance(values, list) or len(values) > limit:
            raise ValueError(f"Visual score collection is limited to {limit} entries.")
        seen: set[str] = set()
        normalized = []
        id_field = {
            MappingRule: "mapping_id",
            VisualCue: "cue_id",
            MusicEvent: "event_id",
            AudioObservation: "observation_id",
            ScoreSection: "section_id",
            MotifRelationship: "relationship_id",
        }[model]
        for value in values:
            item = value if isinstance(value, model) else model.from_dict(value)
            item.normalize()
            item_id = str(getattr(item, id_field))
            if item_id in seen:
                raise ValueError(f"Duplicate {id_field}: {item_id}")
            seen.add(item_id)
            normalized.append(item)
        values[:] = normalized

    def add_section(self, section: ScoreSection) -> None:
        item = section if isinstance(section, ScoreSection) else ScoreSection.from_dict(section)
        item.normalize()
        if any(existing.section_id == item.section_id for existing in self.sections):
            raise ValueError(f"Duplicate score section ID: {item.section_id}")
        if len(self.sections) >= MAX_SCORE_HYPOTHESES:
            raise ValueError("Visual score section limit reached.")
        self.sections.append(item)
        self.sections.sort(
            key=lambda value: (
                int(value.start["bar"]),
                float(value.start["beat"]),
                value.section_id,
            )
        )
        self.revision += 1

    def add_motif_relationship(
        self,
        relationship: MotifRelationship,
    ) -> None:
        item = (
            relationship
            if isinstance(relationship, MotifRelationship)
            else MotifRelationship.from_dict(relationship)
        )
        item.normalize()
        if any(
            existing.relationship_id == item.relationship_id
            for existing in self.motif_relationships
        ):
            raise ValueError(
                f"Duplicate motif relationship ID: {item.relationship_id}"
            )
        if item.section_id and not any(
            section.section_id == item.section_id
            for section in self.sections
        ):
            raise ValueError(
                f"Motif relationship references unknown section: {item.section_id}"
            )
        if len(self.motif_relationships) >= MAX_SCORE_HYPOTHESES:
            raise ValueError("Visual score motif relationship limit reached.")
        self.motif_relationships.append(item)
        self.revision += 1

    def add_mapping_rule(self, rule: MappingRule) -> None:
        if len(self.mapping_rules) >= MAX_SCORE_MAPPINGS:
            raise ValueError("Visual score mapping rule limit reached.")
        item = (
            rule
            if isinstance(rule, MappingRule)
            else MappingRule.from_dict(rule)
        )
        item.normalize()
        if any(existing.mapping_id == item.mapping_id for existing in self.mapping_rules):
            raise ValueError(f"Duplicate mapping rule ID: {item.mapping_id}")
        self.mapping_rules.append(item)
        self.revision += 1

    def update_mapping_rule(self, rule: MappingRule) -> MappingRule:
        """Replace one authored mapping rule while advancing its revision."""
        item = (
            rule
            if isinstance(rule, MappingRule)
            else MappingRule.from_dict(rule)
        )
        item.normalize()
        index = next(
            (
                i
                for i, existing in enumerate(self.mapping_rules)
                if existing.mapping_id == item.mapping_id
            ),
            None,
        )
        if index is None:
            raise KeyError(f"Unknown visual score mapping rule: {item.mapping_id}")
        item.revision = self.mapping_rules[index].revision + 1
        item.normalize()
        self.mapping_rules[index] = item
        self.revision += 1
        return item

    def remove_mapping_rule(self, mapping_id: str) -> bool:
        """Remove an authored mapping without rewriting previously committed cues."""
        index = next(
            (
                i
                for i, existing in enumerate(self.mapping_rules)
                if existing.mapping_id == str(mapping_id)
            ),
            None,
        )
        if index is None:
            return False
        self.mapping_rules.pop(index)
        self.revision += 1
        return True

    def add_cue(self, cue: VisualCue) -> None:
        item = cue if isinstance(cue, VisualCue) else VisualCue.from_dict(cue)
        item.normalize()
        if any(existing.cue_id == item.cue_id for existing in self.cues):
            raise ValueError(f"Duplicate visual cue ID: {item.cue_id}")
        if len(self.cues) >= MAX_SCORE_CUES:
            raise ValueError("Visual score cue limit reached.")
        self.cues.append(item)
        self.cues.sort(key=_cue_sort_key)
        self.revision += 1

    def add_music_hypothesis(self, event: MusicEvent) -> None:
        item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
        item.normalize()
        if any(existing.event_id == item.event_id for existing in self.music_hypotheses):
            return
        if len(self.music_hypotheses) >= MAX_SCORE_HYPOTHESES:
            raise ValueError("Visual score music hypothesis limit reached.")
        item.accepted = False
        self.music_hypotheses.append(item)
        self.revision += 1

    def add_audio_hypothesis(self, observation: AudioObservation) -> None:
        item = (
            observation
            if isinstance(observation, AudioObservation)
            else AudioObservation.from_dict(observation)
        )
        item.normalize()
        if any(
            existing.observation_id == item.observation_id
            for existing in self.audio_hypotheses
        ):
            return
        if len(self.audio_hypotheses) >= MAX_SCORE_HYPOTHESES:
            raise ValueError("Visual score audio hypothesis limit reached.")
        item.accepted = False
        self.audio_hypotheses.append(item)
        self.revision += 1

    def accept_music_hypothesis(
        self,
        event_id: str,
        *,
        reviewer: str = "operator",
        reviewed_at_monotonic: float | None = None,
    ) -> MusicEvent:
        index = next(
            (
                i
                for i, item in enumerate(self.music_hypotheses)
                if item.event_id == str(event_id)
            ),
            None,
        )
        if index is None:
            raise KeyError(f"Unknown music hypothesis: {event_id}")
        if len(self.accepted_music_hypotheses) >= MAX_SCORE_HYPOTHESES:
            raise ValueError("Accepted music hypothesis limit reached.")
        item = MusicEvent.from_dict(self.music_hypotheses.pop(index).to_dict())
        item.accepted = True
        item.provenance = {
            **item.provenance,
            "review_status": "accepted",
            "reviewer": _identifier(reviewer, "Hypothesis reviewer"),
            "reviewed_at_monotonic": (
                _number(
                    reviewed_at_monotonic,
                    "Hypothesis review timestamp",
                    minimum=0.0,
                    maximum=1e12,
                )
                if reviewed_at_monotonic is not None
                else None
            ),
        }
        item.normalize()
        self.accepted_music_hypotheses.append(item)
        self.revision += 1
        return item

    def reject_music_hypothesis(self, event_id: str, *, reviewer: str = "operator") -> bool:
        index = next(
            (
                i
                for i, item in enumerate(self.music_hypotheses)
                if item.event_id == str(event_id)
            ),
            None,
        )
        if index is None:
            return False
        event = self.music_hypotheses.pop(index)
        self.rejected_hypotheses.append(
            {
                "record_id": event.event_id,
                "record_type": "music_event",
                "source_class": event.source_class,
                "reviewer": _identifier(reviewer, "Hypothesis reviewer"),
                "provenance": event.provenance,
            }
        )
        if len(self.rejected_hypotheses) > MAX_SCORE_HYPOTHESES:
            del self.rejected_hypotheses[:-MAX_SCORE_HYPOTHESES]
        self.revision += 1
        return True

    def accept_audio_hypothesis(
        self,
        observation_id: str,
        *,
        reviewer: str = "operator",
    ) -> AudioObservation:
        index = next(
            (
                i
                for i, item in enumerate(self.audio_hypotheses)
                if item.observation_id == str(observation_id)
            ),
            None,
        )
        if index is None:
            raise KeyError(f"Unknown audio hypothesis: {observation_id}")
        if len(self.accepted_audio_hypotheses) >= MAX_SCORE_HYPOTHESES:
            raise ValueError("Accepted audio hypothesis limit reached.")
        item = AudioObservation.from_dict(self.audio_hypotheses.pop(index).to_dict())
        item.accepted = True
        item.provenance = {
            **item.provenance,
            "review_status": "accepted",
            "reviewer": _identifier(reviewer, "Hypothesis reviewer"),
        }
        item.normalize()
        self.accepted_audio_hypotheses.append(item)
        self.revision += 1
        return item

    def reject_audio_hypothesis(
        self,
        observation_id: str,
        *,
        reviewer: str = "operator",
    ) -> bool:
        index = next(
            (
                i
                for i, item in enumerate(self.audio_hypotheses)
                if item.observation_id == str(observation_id)
            ),
            None,
        )
        if index is None:
            return False
        item = self.audio_hypotheses.pop(index)
        self.rejected_hypotheses.append(
            {
                "record_id": item.observation_id,
                "record_type": "audio_observation",
                "source_class": item.source_class,
                "reviewer": _identifier(reviewer, "Hypothesis reviewer"),
                "provenance": item.provenance,
            }
        )
        if len(self.rejected_hypotheses) > MAX_SCORE_HYPOTHESES:
            del self.rejected_hypotheses[:-MAX_SCORE_HYPOTHESES]
        self.revision += 1
        return True

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {
            "schema_version": VISUAL_SCORE_SCHEMA_VERSION,
            "score_id": self.score_id,
            "name": self.name,
            "time_basis": self.time_basis,
            "revision": self.revision,
            "mapping_rules": [item.to_dict() for item in self.mapping_rules],
            "cues": [item.to_dict() for item in self.cues],
            "music_hypotheses": [item.to_dict() for item in self.music_hypotheses],
            "audio_hypotheses": [item.to_dict() for item in self.audio_hypotheses],
            "accepted_music_hypotheses": [
                item.to_dict()
                for item in self.accepted_music_hypotheses
            ],
            "accepted_audio_hypotheses": [
                item.to_dict()
                for item in self.accepted_audio_hypotheses
            ],
            "rejected_hypotheses": self.rejected_hypotheses,
            "sections": [item.to_dict() for item in self.sections],
            "motif_relationships": [
                item.to_dict() for item in self.motif_relationships
            ],
        }

    @classmethod
    def from_dict(cls, data: object) -> VisualScore:
        if not isinstance(data, dict):
            raise ValueError("Visual score must be an object.")
        version = int(data.get("schema_version", VISUAL_SCORE_SCHEMA_VERSION))
        if version > VISUAL_SCORE_SCHEMA_VERSION:
            raise ValueError(
                f"Visual score schema {version} is newer than supported schema "
                f"{VISUAL_SCORE_SCHEMA_VERSION}."
            )
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in data.items() if key in allowed}
        for name, model in (
            ("mapping_rules", MappingRule),
            ("cues", VisualCue),
            ("music_hypotheses", MusicEvent),
            ("audio_hypotheses", AudioObservation),
            ("accepted_music_hypotheses", MusicEvent),
            ("accepted_audio_hypotheses", AudioObservation),
            ("sections", ScoreSection),
            ("motif_relationships", MotifRelationship),
        ):
            raw_items = values.get(name, [])
            if not isinstance(raw_items, list):
                raise ValueError(f"Visual score {name} must be a list.")
            values[name] = [
                item if isinstance(item, model) else model.from_dict(item)
                for item in raw_items
            ]
        result = cls(**values)
        result.normalize()
        return result


def _cue_sort_key(cue: VisualCue) -> tuple[Any, ...]:
    if cue.time_basis == "authored_music" and cue.musical_position:
        position = cue.musical_position
        return (
            0,
            int(position["bar"]),
            float(position["beat"]),
            -cue.priority,
            cue.cue_id,
        )
    if cue.time_basis == "performance_monotonic":
        return (
            1,
            float(cue.timestamp_monotonic or 0.0),
            -cue.priority,
            cue.cue_id,
        )
    return (2, 0, 0.0, -cue.priority, cue.cue_id)


class MusicIntelligenceEngine:
    """Bounded deterministic mapping for authored facts and confidence-aware observations."""

    def __init__(self, score: VisualScore | None = None) -> None:
        self.score = score if score is not None else VisualScore()
        self.score.normalize()
        self._seen_records: OrderedDict[str, None] = OrderedDict()
        self._last_values: dict[str, tuple[float, float]] = {}
        self._last_update_at: dict[str, float] = {}
        self._hysteresis_active: dict[str, bool] = {}
        self.rejections: list[dict[str, str]] = []
        for cue in self.score.cues:
            self._seen_records[cue.source_record_id] = None

    def _remember(self, record_id: str) -> None:
        self._seen_records[record_id] = None
        self._seen_records.move_to_end(record_id)
        while len(self._seen_records) > MAX_EVENT_HISTORY:
            self._seen_records.popitem(last=False)

    def _reject(self, record_id: str, reason: str) -> None:
        self.rejections.append({"record_id": record_id, "reason": reason})
        if len(self.rejections) > 256:
            del self.rejections[:-256]

    def _matching_rules(
        self,
        source_type: str,
        source_key: str,
        source_class: str,
        source_entity_id: str = "",
    ) -> list[MappingRule]:
        candidates = []
        for rule in self.score.mapping_rules:
            rule.normalize()
            if not rule.enabled or rule.source_type != source_type:
                continue
            if rule.source_key != source_key:
                continue
            if rule.source_classes and source_class not in rule.source_classes:
                continue
            if rule.source_entity_id and rule.source_entity_id != source_entity_id:
                continue
            candidates.append(rule)
        return self._resolve_conflicts(candidates, source_class)

    @staticmethod
    def _resolve_conflicts(
        rules: list[MappingRule],
        source_class: str,
    ) -> list[MappingRule]:
        grouped: dict[tuple[str, str, str], list[MappingRule]] = {}
        for rule in rules:
            key = (rule.target_type, rule.target_id, rule.action)
            grouped.setdefault(key, []).append(rule)
        selected: list[MappingRule] = []
        for group in grouped.values():
            ordered = sorted(
                group,
                key=lambda item: (-item.priority, item.mapping_id),
            )
            if any(item.conflict_policy == "reject" for item in ordered) and len(ordered) > 1:
                continue
            selected.extend(
                item
                for item in ordered
                if item.conflict_policy == "allow_parallel"
            )
            exclusive = [
                item
                for item in ordered
                if item.conflict_policy != "allow_parallel"
            ]
            if exclusive:
                selected.append(exclusive[0])
        return selected

    def _cue_seed(self, rule: MappingRule, source_record_id: str) -> int | None:
        if rule.seed_policy == "none":
            return None
        if rule.seed_policy == "fixed":
            return rule.seed
        if rule.seed_policy == "composition_seed_plus_mapping_id":
            seed_material = (
                f"{self.score.score_id}|{rule.mapping_id}|"
                f"{rule.seed if rule.seed is not None else ''}"
            )
        else:
            seed_material = (
                f"{self.score.score_id}|{rule.mapping_id}|{source_record_id}|"
                f"{rule.seed if rule.seed is not None else ''}"
            )
        digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big", signed=False)

    def process_music_event(
        self,
        event: MusicEvent | dict[str, object],
        *,
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
        item.normalize()
        if item.event_id in self._seen_records:
            self._reject(item.event_id, "duplicate_event_id")
            return []
        if item.source_class == "offline_analysis_hypothesis" and not item.accepted:
            self.score.add_music_hypothesis(item)
            return []
        stamp = time.monotonic() if now_monotonic is None else _number(
            now_monotonic,
            "Mapping monotonic time",
            minimum=0.0,
            maximum=1e12,
        )
        if item.timestamp_monotonic is not None and item.timestamp_monotonic > stamp:
            self._reject(item.event_id, "future_monotonic_timestamp")
            return []
        source_type = (
            "performer_event"
            if item.source_class == "performer"
            else "music_event"
        )
        rules = self._matching_rules(
            source_type,
            item.event_type,
            item.source_class,
            item.source_entity_id,
        )
        cues: list[VisualCue] = []
        for rule in rules:
            if item.confidence < rule.minimum_confidence:
                self._reject(item.event_id, "below_mapping_confidence")
                continue
            if (
                item.timestamp_monotonic is not None
                and stamp - item.timestamp_monotonic > rule.stale_after_seconds
            ):
                self._reject(item.event_id, "stale_music_event")
                continue
            mapped_value: float | None = None
            mapped_payload: dict[str, object] = {}
            if rule.mode == "continuous":
                raw = item.payload.get(rule.source_value_key or "value")
                if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                    self._reject(item.event_id, "continuous_music_mapping_requires_numeric_value")
                    continue
                mapped_value = self._map_numeric_value(rule, float(raw))
                if mapped_value is None:
                    continue
            elif rule.mode == "categorical":
                category = item.payload.get(rule.source_value_key or "category")
                category_map = rule.target_payload.get("category_map")
                if not isinstance(category, str) or not isinstance(category_map, dict):
                    self._reject(item.event_id, "categorical_mapping_requires_category_map")
                    continue
                if category not in category_map:
                    self._reject(item.event_id, "unmapped_music_category")
                    continue
                mapped_payload["mapped_category"] = category_map[category]
            elif rule.mode == "stochastic":
                choices = rule.target_payload.get("choices")
                if (
                    not isinstance(choices, list)
                    or not 2 <= len(choices) <= 32
                ):
                    self._reject(item.event_id, "stochastic_mapping_requires_2_to_32_choices")
                    continue
                seed = self._cue_seed(rule, item.event_id)
                if seed is None:
                    self._reject(item.event_id, "stochastic_mapping_requires_seed")
                    continue
                mapped_payload["selected_choice"] = choices[seed % len(choices)]
            time_basis = (
                "authored_music"
                if item.musical_position is not None
                else (
                    "performance_monotonic"
                    if item.timestamp_monotonic is not None
                    else "immediate"
                )
            )
            cue = VisualCue(
                source_id=item.source_id,
                source_class=item.source_class,
                source_record_id=item.event_id,
                mapping_id=rule.mapping_id,
                target_type=rule.target_type,
                target_id=rule.target_id,
                target_object_ids=list(rule.target_object_ids),
                action=rule.action,
                mode=rule.mode,
                time_basis=time_basis,
                musical_position=(
                    dict(item.musical_position)
                    if item.musical_position is not None
                    else None
                ),
                timestamp_monotonic=item.timestamp_monotonic,
                duration_seconds=item.duration_seconds,
                value=mapped_value,
                units=rule.output_units if mapped_value is not None else "",
                confidence=item.confidence,
                priority=min(
                    100,
                    rule.priority + SOURCE_AUTHORITY[item.source_class] // 5,
                ),
                seed=self._cue_seed(rule, item.event_id),
                payload={
                    **rule.target_payload,
                    **mapped_payload,
                    "source_event_type": item.event_type,
                    "source_entity_id": item.source_entity_id,
                    "source_payload": item.payload,
                },
                provenance={
                    **item.provenance,
                    "source_class": item.source_class,
                    "source_event_id": item.event_id,
                    "mapping_revision": rule.revision,
                },
                intent=rule.intent,
            )
            cue.normalize()
            cues.append(cue)
        for cue in cues:
            self.score.add_cue(cue)
        self._remember(item.event_id)
        return cues

    def process_audio_observation(
        self,
        observation: AudioObservation | dict[str, object],
        *,
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        item = (
            observation
            if isinstance(observation, AudioObservation)
            else AudioObservation.from_dict(observation)
        )
        item.normalize()
        if item.observation_id in self._seen_records:
            self._reject(item.observation_id, "duplicate_observation_id")
            return []
        if item.source_class == "offline_analysis_hypothesis" and not item.accepted:
            self.score.add_audio_hypothesis(item)
            return []
        stamp = time.monotonic() if now_monotonic is None else _number(
            now_monotonic,
            "Mapping monotonic time",
            minimum=0.0,
            maximum=1e12,
        )
        if (
            item.clock_domain == "audio_sample"
            and item.timestamp_monotonic is None
        ):
            self._reject(item.observation_id, "audio_sample_clock_has_no_monotonic_anchor")
            return []
        if item.timestamp_monotonic is not None and item.timestamp_monotonic > stamp:
            self._reject(item.observation_id, "future_monotonic_timestamp")
            return []
        rules = self._matching_rules(
            "audio_observation",
            item.feature,
            item.source_class,
        )
        cues: list[VisualCue] = []
        for rule in rules:
            if item.confidence < rule.minimum_confidence:
                self._reject(item.observation_id, "below_mapping_confidence")
                continue
            if (
                rule.input_units not in {"event", "any"}
                and rule.input_units != item.units
                and item.normalized_value is None
            ):
                self._reject(item.observation_id, "audio_input_units_mismatch")
                continue
            age = (
                max(0.0, stamp - item.timestamp_monotonic)
                if item.timestamp_monotonic is not None
                else 0.0
            )
            stale = age > min(
                rule.stale_after_seconds,
                rule.maximum_latency_ms / 1000.0,
            )
            value = (
                item.normalized_value
                if item.normalized_value is not None
                else item.value
            )
            mapped = self._map_numeric_value(rule, float(value))
            if mapped is None:
                continue
            normalized_input = max(
                0.0,
                min(
                    1.0,
                    (float(value) - rule.input_range[0])
                    / (rule.input_range[1] - rule.input_range[0]),
                ),
            )
            if rule.threshold is not None:
                active = self._hysteresis_active.get(rule.mapping_id, False)
                threshold_on = rule.threshold
                threshold_off = threshold_on - rule.hysteresis
                next_active = (
                    normalized_input >= threshold_off
                    if active
                    else normalized_input >= threshold_on
                )
                self._hysteresis_active[rule.mapping_id] = next_active
                if not next_active:
                    continue
            previous = self._last_values.get(rule.mapping_id)
            if stale:
                if rule.missing_data_behavior == "ignore":
                    self._reject(item.observation_id, "stale_or_late_audio_observation")
                    continue
                safe_value = (
                    rule.safety_clamp[0]
                    if rule.safety_clamp is not None
                    else rule.output_range[0]
                )
                if rule.missing_data_behavior == "hold_last":
                    if previous is None:
                        self._reject(item.observation_id, "stale_input_without_last_value")
                        continue
                    mapped = previous[0]
                elif rule.missing_data_behavior == "reset_to_default":
                    mapped = safe_value
                elif rule.missing_data_behavior == "decay_to_safe":
                    if previous is None:
                        mapped = safe_value
                    else:
                        decay = math.exp(
                            -age / max(0.001, rule.smoothing_ms / 1000.0, 0.25)
                        )
                        mapped = safe_value + (previous[0] - safe_value) * decay
            if rule.smoothing_ms > 0.0 and previous is not None and not stale:
                previous_value, previous_at = previous
                elapsed = max(0.0, stamp - previous_at)
                alpha = (
                    1.0 - math.exp(-elapsed / max(0.001, rule.smoothing_ms / 1000.0))
                )
                mapped = previous_value + alpha * (mapped - previous_value)
            last_update = self._last_update_at.get(rule.mapping_id)
            if (
                last_update is not None
                and stamp - last_update < 1.0 / rule.update_rate_hz
            ):
                continue
            if not stale:
                self._last_values[rule.mapping_id] = (mapped, stamp)
                self._last_update_at[rule.mapping_id] = stamp
            cue = VisualCue(
                source_id=item.source_id,
                source_class=item.source_class,
                source_record_id=item.observation_id,
                mapping_id=rule.mapping_id,
                target_type=rule.target_type,
                target_id=rule.target_id,
                target_object_ids=list(rule.target_object_ids),
                action=rule.action,
                mode=rule.mode,
                time_basis="performance_monotonic",
                timestamp_monotonic=stamp,
                duration_seconds=item.window_seconds,
                value=mapped,
                units=rule.output_units,
                confidence=item.confidence,
                priority=min(
                    100,
                    rule.priority + SOURCE_AUTHORITY[item.source_class] // 5,
                ),
                seed=self._cue_seed(rule, item.observation_id),
                payload={
                    **rule.target_payload,
                    "feature": item.feature,
                    "raw_value": item.value,
                    "input_units": item.units,
                    "observation_age_seconds": age,
                    "window_seconds": item.window_seconds,
                    "hop_seconds": item.hop_seconds,
                    "missing_data_behavior": rule.missing_data_behavior,
                    "stale_input": stale,
                },
                provenance={
                    **item.provenance,
                    "source_class": item.source_class,
                    "observation_id": item.observation_id,
                    "mapping_revision": rule.revision,
                },
                intent=rule.intent,
            )
            cue.normalize()
            cues.append(cue)
        for cue in cues:
            self.score.add_cue(cue)
        self._remember(item.observation_id)
        return cues

    @staticmethod
    def accept_music_hypothesis(
        self,
        event_id: str,
        *,
        reviewer: str = "operator",
        reviewed_at_monotonic: float | None = None,
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        event = self.score.accept_music_hypothesis(
            event_id,
            reviewer=reviewer,
            reviewed_at_monotonic=reviewed_at_monotonic,
        )
        return self.process_music_event(event, now_monotonic=now_monotonic)

    def reject_music_hypothesis(
        self,
        event_id: str,
        *,
        reviewer: str = "operator",
    ) -> bool:
        return self.score.reject_music_hypothesis(event_id, reviewer=reviewer)

    def accept_audio_hypothesis(
        self,
        observation_id: str,
        *,
        reviewer: str = "operator",
        now_monotonic: float | None = None,
    ) -> list[VisualCue]:
        observation = self.score.accept_audio_hypothesis(
            observation_id,
            reviewer=reviewer,
        )
        return self.process_audio_observation(
            observation,
            now_monotonic=now_monotonic,
        )

    def reject_audio_hypothesis(
        self,
        observation_id: str,
        *,
        reviewer: str = "operator",
    ) -> bool:
        return self.score.reject_audio_hypothesis(
            observation_id,
            reviewer=reviewer,
        )

    @staticmethod
    def _map_numeric_value(rule: MappingRule, value: float) -> float | None:
        lower, upper = rule.input_range
        normalized = max(0.0, min(1.0, (value - lower) / (upper - lower)))
        if rule.curve == "smoothstep":
            normalized = normalized * normalized * (3.0 - 2.0 * normalized)
        elif rule.curve == "ease_in":
            normalized *= normalized
        elif rule.curve == "ease_out":
            normalized = 1.0 - (1.0 - normalized) ** 2
        elif rule.curve == "ease_in_out":
            normalized = (
                2.0 * normalized * normalized
                if normalized < 0.5
                else 1.0 - ((-2.0 * normalized + 2.0) ** 2) / 2.0
            )
        elif rule.curve == "step":
            normalized = 1.0 if normalized >= 0.5 else 0.0
        minimum, maximum = rule.output_range
        result = minimum + normalized * (maximum - minimum)
        if rule.safety_clamp is not None:
            safe_minimum, safe_maximum = rule.safety_clamp
            result = max(safe_minimum, min(safe_maximum, result))
        return result

