from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from typing import Any

from director import OperatingMode


def _text(value: object, label: str, maximum: int = 256) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{label} must be non-empty text up to {maximum} characters.")
    return value


def _number(value: object, label: str, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite.")
    if minimum is not None and result < minimum:
        raise ValueError(f"{label} must be at least {minimum}.")
    return result


def _unit(value: object, label: str) -> float:
    result = _number(value, label)
    if not 0.0 <= result <= 1.0:
        raise ValueError(f"{label} must be within 0..1.")
    return result


def _ids(values: object, label: str, maximum: int = 128) -> tuple[str, ...]:
    if not isinstance(values, (tuple, list)):
        raise ValueError(f"{label} must be a sequence.")
    result = tuple(_text(item, label, 128) for item in values)
    if len(result) > maximum:
        raise ValueError(f"{label} exceeds the {maximum}-item bound.")
    if len(set(result)) != len(result):
        raise ValueError(f"{label} must contain unique IDs.")
    return result


@dataclass(frozen=True)
class MusicalContext:
    source_id: str
    source_class: str
    clock_domain: str
    confidence: float
    section_id: str = ""
    phrase_id: str = ""
    motif_ids: tuple[str, ...] = ()
    musical_position: tuple[int, float] | None = None
    provenance_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "source_id", _text(self.source_id, "Musical source ID"))
        object.__setattr__(self, "source_class", _text(self.source_class, "Musical source class"))
        object.__setattr__(self, "clock_domain", _text(self.clock_domain, "Musical clock domain"))
        object.__setattr__(self, "confidence", _unit(self.confidence, "Musical confidence"))
        if self.section_id:
            object.__setattr__(self, "section_id", _text(self.section_id, "Section ID"))
        if self.phrase_id:
            object.__setattr__(self, "phrase_id", _text(self.phrase_id, "Phrase ID"))
        object.__setattr__(self, "motif_ids", _ids(self.motif_ids, "Musical motif IDs"))
        if self.musical_position is not None:
            if not isinstance(self.musical_position, (tuple, list)) or len(self.musical_position) != 2:
                raise ValueError("Musical position must be a (bar, beat) pair.")
            bar, beat = self.musical_position
            if isinstance(bar, bool) or not isinstance(bar, int) or bar < 1:
                raise ValueError("Musical bar must be a positive integer.")
            object.__setattr__(self, "musical_position", (bar, _number(beat, "Musical beat", 0.0)))
        if self.provenance_id:
            object.__setattr__(self, "provenance_id", _text(self.provenance_id, "Musical provenance ID"))


@dataclass(frozen=True)
class AudioFeatureMeasurement:
    feature_id: str
    value: float
    unit: str
    confidence: float
    evidence_id: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "feature_id", _text(self.feature_id, "Audio feature ID"))
        object.__setattr__(self, "value", _number(self.value, "Audio feature value"))
        object.__setattr__(self, "unit", _text(self.unit, "Audio feature unit", 32))
        object.__setattr__(self, "confidence", _unit(self.confidence, "Audio feature confidence"))
        if self.evidence_id:
            object.__setattr__(self, "evidence_id", _text(self.evidence_id, "Audio evidence ID"))


@dataclass(frozen=True)
class AudioObservationContext:
    source_id: str
    source_class: str
    clock_domain: str
    analysis_window_seconds: float
    captured_at_seconds: float
    age_seconds: float
    freshness_seconds: float
    confidence: float
    measurements: tuple[AudioFeatureMeasurement, ...]

    def __post_init__(self) -> None:
        for field_name in ("source_id", "source_class", "clock_domain"):
            object.__setattr__(self, field_name, _text(getattr(self, field_name), field_name))
        object.__setattr__(
            self, "analysis_window_seconds",
            _number(self.analysis_window_seconds, "Audio analysis window", 0.001),
        )
        object.__setattr__(
            self, "captured_at_seconds",
            _number(self.captured_at_seconds, "Audio capture timestamp", 0.0),
        )
        object.__setattr__(self, "age_seconds", _number(self.age_seconds, "Audio observation age", 0.0))
        object.__setattr__(
            self, "freshness_seconds",
            _number(self.freshness_seconds, "Audio freshness limit", 0.001),
        )
        object.__setattr__(self, "confidence", _unit(self.confidence, "Audio observation confidence"))
        measurements = tuple(self.measurements)
        if len(measurements) > 64 or any(
            not isinstance(item, AudioFeatureMeasurement) for item in measurements
        ):
            raise ValueError("Audio measurements must be typed and bounded to 64 items.")
        if len({item.feature_id for item in measurements}) != len(measurements):
            raise ValueError("Audio feature IDs must be unique within one observation.")
        object.__setattr__(self, "measurements", measurements)

    @property
    def is_fresh(self) -> bool:
        return self.age_seconds <= self.freshness_seconds


@dataclass(frozen=True)
class VisualObjectContext:
    object_id: str
    layer_id: str
    revision: int
    role: str
    motif_ids: tuple[str, ...] = ()
    gesture_ids: tuple[str, ...] = ()
    pattern_ids: tuple[str, ...] = ()
    lineage_parent_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("object_id", "layer_id", "role"):
            object.__setattr__(self, field_name, _text(getattr(self, field_name), field_name))
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < 0:
            raise ValueError("Visual object revision must be a non-negative integer.")
        for field_name in ("motif_ids", "gesture_ids", "pattern_ids", "lineage_parent_ids"):
            object.__setattr__(self, field_name, _ids(getattr(self, field_name), field_name))


@dataclass(frozen=True)
class VisualCompositionContext:
    scene_id: str
    composition_revision: int
    objects: tuple[VisualObjectContext, ...]
    recent_history_ids: tuple[str, ...] = ()
    active_transition_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "scene_id", _text(self.scene_id, "Scene ID"))
        if isinstance(self.composition_revision, bool) or not isinstance(self.composition_revision, int) or self.composition_revision < 0:
            raise ValueError("Composition revision must be a non-negative integer.")
        objects = tuple(self.objects)
        if len(objects) > 128 or any(not isinstance(item, VisualObjectContext) for item in objects):
            raise ValueError("Visual composition objects must be typed and bounded to 128.")
        if len({item.object_id for item in objects}) != len(objects):
            raise ValueError("Visual object identities must be unique.")
        if len({item.layer_id for item in objects}) != len(objects):
            raise ValueError("Layer IDs must remain one-to-one with visual object IDs.")
        object.__setattr__(self, "objects", objects)
        object.__setattr__(self, "recent_history_ids", _ids(self.recent_history_ids, "Recent history IDs"))
        object.__setattr__(self, "active_transition_ids", _ids(self.active_transition_ids, "Transition IDs"))


@dataclass(frozen=True)
class PerceptualMetricEstimate:
    metric_id: str
    value: float
    unit: str
    method: str
    confidence: float
    age_seconds: float
    freshness_seconds: float
    resolution: tuple[int, int] = (0, 0)

    def __post_init__(self) -> None:
        for field_name in ("metric_id", "unit", "method"):
            object.__setattr__(self, field_name, _text(getattr(self, field_name), field_name, 96))
        object.__setattr__(self, "value", _number(self.value, "Perceptual metric value"))
        object.__setattr__(self, "confidence", _unit(self.confidence, "Perceptual metric confidence"))
        object.__setattr__(self, "age_seconds", _number(self.age_seconds, "Perceptual metric age", 0.0))
        object.__setattr__(
            self, "freshness_seconds",
            _number(self.freshness_seconds, "Perceptual metric freshness", 0.001),
        )
        if (
            not isinstance(self.resolution, (tuple, list))
            or len(self.resolution) != 2
            or any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in self.resolution)
        ):
            raise ValueError("Perceptual resolution must be a non-negative width/height pair.")
        object.__setattr__(self, "resolution", tuple(self.resolution))

    @property
    def is_fresh(self) -> bool:
        return self.age_seconds <= self.freshness_seconds


@dataclass(frozen=True)
class PerceptualContext:
    metrics: tuple[PerceptualMetricEstimate, ...]

    def __post_init__(self) -> None:
        metrics = tuple(self.metrics)
        if len(metrics) > 32 or any(not isinstance(item, PerceptualMetricEstimate) for item in metrics):
            raise ValueError("Perceptual metrics must be typed and bounded to 32.")
        if len({item.metric_id for item in metrics}) != len(metrics):
            raise ValueError("Perceptual metric IDs must be unique.")
        object.__setattr__(self, "metrics", metrics)

    def get(self, metric_id: str) -> PerceptualMetricEstimate | None:
        return next((item for item in self.metrics if item.metric_id == metric_id), None)


@dataclass(frozen=True)
class ControlLock:
    target_id: str
    scope: str
    reason: str = "performer_lock"

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_id", _text(self.target_id, "Lock target ID"))
        object.__setattr__(self, "scope", _text(self.scope, "Lock scope", 96))
        object.__setattr__(self, "reason", _text(self.reason, "Lock reason", 128))


@dataclass(frozen=True)
class ParameterOverride:
    target_id: str
    parameter: str
    owner: str
    active: bool = True

    def __post_init__(self) -> None:
        for field_name in ("target_id", "parameter", "owner"):
            object.__setattr__(self, field_name, _text(getattr(self, field_name), field_name, 128))
        if not isinstance(self.active, bool):
            raise ValueError("Override active flag must be boolean.")


@dataclass(frozen=True)
class ArtistIntentContext:
    visual_brief_id: str
    visual_brief_revision: int
    visual_identity_id: str
    visual_identity_revision: int
    authored_score_id: str
    operating_mode: OperatingMode
    locks: tuple[ControlLock, ...] = ()
    overrides: tuple[ParameterOverride, ...] = ()
    freeze_scopes: tuple[str, ...] = ()
    allowed_strategy_ids: tuple[str, ...] = ()
    stochastic_variation_allowed: bool = False

    def __post_init__(self) -> None:
        for field_name in ("visual_brief_id", "visual_identity_id", "authored_score_id"):
            object.__setattr__(self, field_name, _text(getattr(self, field_name), field_name))
        for field_name in ("visual_brief_revision", "visual_identity_revision"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative integer.")
        object.__setattr__(self, "operating_mode", OperatingMode(self.operating_mode))
        locks = tuple(self.locks)
        overrides = tuple(self.overrides)
        if len(locks) > 128 or any(not isinstance(item, ControlLock) for item in locks):
            raise ValueError("Artist locks must be typed and bounded to 128.")
        if len(overrides) > 128 or any(not isinstance(item, ParameterOverride) for item in overrides):
            raise ValueError("Artist overrides must be typed and bounded to 128.")
        object.__setattr__(self, "locks", locks)
        object.__setattr__(self, "overrides", overrides)
        object.__setattr__(self, "freeze_scopes", _ids(self.freeze_scopes, "Freeze scopes"))
        object.__setattr__(self, "allowed_strategy_ids", _ids(self.allowed_strategy_ids, "Allowed strategies"))
        if not isinstance(self.stochastic_variation_allowed, bool):
            raise ValueError("Stochastic variation permission must be boolean.")


@dataclass(frozen=True)
class RuntimeContext:
    frame_budget_ms: float
    planning_budget_ms: float
    cpu_pressure: float
    gpu_pressure: float
    memory_pressure: float
    output_profile_id: str
    safety_profile_id: str
    capabilities: tuple[str, ...]
    candidate_limit: int = 8

    def __post_init__(self) -> None:
        object.__setattr__(self, "frame_budget_ms", _number(self.frame_budget_ms, "Frame budget", 0.1))
        object.__setattr__(self, "planning_budget_ms", _number(self.planning_budget_ms, "Planning budget", 0.1))
        for field_name in ("cpu_pressure", "gpu_pressure", "memory_pressure"):
            object.__setattr__(self, field_name, _unit(getattr(self, field_name), field_name))
        object.__setattr__(self, "output_profile_id", _text(self.output_profile_id, "Output profile ID"))
        object.__setattr__(self, "safety_profile_id", _text(self.safety_profile_id, "Safety profile ID"))
        object.__setattr__(self, "capabilities", _ids(self.capabilities, "Runtime capabilities", 64))
        if isinstance(self.candidate_limit, bool) or not isinstance(self.candidate_limit, int) or not 1 <= self.candidate_limit <= 8:
            raise ValueError("Runtime candidate_limit must be within 1..8.")


@dataclass(frozen=True)
class VisualMemoryContext:
    """Bounded semantic references to existing memory horizons."""

    work_key: str
    track_key: str
    phrase_key: str
    immediate_entry_ids: tuple[str, ...] = ()
    track_entry_ids: tuple[str, ...] = ()
    work_entry_ids: tuple[str, ...] = ()
    recent_decision_ids: tuple[str, ...] = ()
    immediate_capacity: int = 8
    track_capacity: int = 32
    work_capacity: int = 64
    schema_version: int = 1

    def __post_init__(self) -> None:
        for field_name in ("work_key", "track_key", "phrase_key"):
            object.__setattr__(
                self, field_name, _text(getattr(self, field_name), field_name)
            )
        for field_name in (
            "immediate_entry_ids",
            "track_entry_ids",
            "work_entry_ids",
            "recent_decision_ids",
        ):
            object.__setattr__(
                self, field_name, _ids(getattr(self, field_name), field_name, 128)
            )
        for field_name in (
            "immediate_capacity",
            "track_capacity",
            "work_capacity",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4096:
                raise ValueError(f"{field_name} must be between 1 and 4096.")
        if len(self.immediate_entry_ids) > self.immediate_capacity:
            raise ValueError("Immediate memory references exceed configured capacity.")
        if len(self.track_entry_ids) > self.track_capacity:
            raise ValueError("Track memory references exceed configured capacity.")
        if len(self.work_entry_ids) > self.work_capacity:
            raise ValueError("Work memory references exceed configured capacity.")
        if self.schema_version != 1:
            raise ValueError("Unsupported VisualMemoryContext schema version.")


@dataclass(frozen=True)
class RendererIndependentPlanningSnapshot:
    trigger_id: str
    work_id: str
    track_id: str
    composition_revision: int
    captured_at_monotonic_seconds: float
    seed: int
    musical: MusicalContext
    audio: AudioObservationContext | None
    visual: VisualCompositionContext
    perceptual: PerceptualContext
    artist: ArtistIntentContext
    runtime: RuntimeContext
    memory: VisualMemoryContext
    schema_version: int = 1

    def __post_init__(self) -> None:
        for field_name in ("trigger_id", "work_id", "track_id"):
            object.__setattr__(self, field_name, _text(getattr(self, field_name), field_name))
        if isinstance(self.composition_revision, bool) or not isinstance(self.composition_revision, int) or self.composition_revision < 0:
            raise ValueError("Snapshot composition revision must be non-negative.")
        object.__setattr__(
            self,
            "captured_at_monotonic_seconds",
            _number(self.captured_at_monotonic_seconds, "Snapshot capture time", 0.0),
        )
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or not 0 <= self.seed <= 18_446_744_073_709_551_615:
            raise ValueError("Snapshot seed must be an unsigned 64-bit integer.")
        if self.schema_version != 1:
            raise ValueError("Unsupported detached planning snapshot schema version.")
        if not isinstance(self.musical, MusicalContext):
            raise ValueError("Snapshot needs a typed MusicalContext.")
        if self.audio is not None and not isinstance(self.audio, AudioObservationContext):
            raise ValueError("Snapshot audio context must be typed or None.")
        if not isinstance(self.visual, VisualCompositionContext):
            raise ValueError("Snapshot needs a typed VisualCompositionContext.")
        if self.visual.composition_revision != self.composition_revision:
            raise ValueError("Visual and snapshot composition revisions must match.")
        if not isinstance(self.perceptual, PerceptualContext):
            raise ValueError("Snapshot needs a typed PerceptualContext.")
        if not isinstance(self.artist, ArtistIntentContext):
            raise ValueError("Snapshot needs a typed ArtistIntentContext.")
        if not isinstance(self.runtime, RuntimeContext):
            raise ValueError("Snapshot needs a typed RuntimeContext.")
        if not isinstance(self.memory, VisualMemoryContext):
            raise ValueError("Snapshot needs a typed VisualMemoryContext.")

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["artist"]["operating_mode"] = self.artist.operating_mode.value
        return result

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()
