from __future__ import annotations

import json
import math
import re
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol
from uuid import uuid4

MUSIC_EVENT_SCHEMA_VERSION = 1
VISUAL_SCORE_SCHEMA_VERSION = 1
MAX_SCORE_EVENTS = 2048
MAX_HYPOTHESES = 512
MAX_MAPPING_RULES = 256
MAX_EVENT_JSON_BYTES = 8192
MAX_SEEN_EVENT_IDS = 4096
MAX_MANUAL_OVERRIDES = 256

MUSIC_SOURCE_CLASSES = frozenset(
    {
        "authored_fact",
        "imported_structured_fact",
        "offline_inferred_hypothesis",
        "live_audio_observation",
        "performer_action",
    }
)
MUSIC_EVENT_KINDS = frozenset(
    {
        "section_enter",
        "section_exit",
        "phrase_enter",
        "phrase_exit",
        "motif_enter",
        "motif_exit",
        "pattern_enter",
        "pattern_exit",
        "tempo_change",
        "transport_pause",
        "transport_resume",
        "transport_rewind",
        "audio_feature",
        "manual_override",
    }
)
MUSIC_CLOCK_DOMAINS = frozenset({"immediate", "performance_seconds", "bar_beat"})
DUPLICATE_POLICIES = frozenset({"reject", "ignore"})
REPLAY_POLICIES = frozenset({"never", "once", "per_pass", "idempotent"})
HYPOTHESIS_STATUSES = frozenset({"pending", "accepted", "rejected"})
MAPPING_SOURCE_KINDS = frozenset({"event", "audio_feature"})
MAPPING_TARGET_KINDS = frozenset({"visual_motif", "visual_parameter", "score_cue"})
MAPPING_MODES = frozenset({"trigger", "linear", "gate"})
MAPPING_CONFLICT_POLICIES = frozenset(
    {"highest_priority", "last_wins", "reject", "manual_override"}
)
MAPPING_CLOCK_DOMAINS = MUSIC_CLOCK_DOMAINS | {"any"}
STRUCTURAL_EVENT_IDS = {
    "section_enter": "section_id",
    "section_exit": "section_id",
    "phrase_enter": "phrase_id",
    "phrase_exit": "phrase_id",
    "motif_enter": "motif_id",
    "motif_exit": "motif_id",
    "pattern_enter": "pattern_id",
    "pattern_exit": "pattern_id",
}


AUDIO_FEATURE_IDS = frozenset(
    {
        "audio.rms",
        "audio.peak",
        "audio.low",
        "audio.mid",
        "audio.high",
        "audio.onset",
        "audio.beat_confidence",
        "audio.bpm_normalized",
    }
)
_IDENTIFIER = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def _identifier(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string identifier.")
    result = value.strip()
    if not _IDENTIFIER.fullmatch(result):
        raise ValueError(f"{label} must be a short stable identifier.")
    return result


def _finite_number(
    value: object,
    label: str,
    low: float | None = None,
    high: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    try:
        result = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be a finite number.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite.")
    if low is not None and result < low:
        raise ValueError(f"{label} is below its permitted range.")
    if high is not None and result > high:
        raise ValueError(f"{label} is above its permitted range.")
    return result


def _json_value(value: object, depth: int = 0) -> object:
    """Copy a deliberately small JSON value; reject opaque objects and huge payloads."""
    if depth > 4:
        raise ValueError("Music event data is nested too deeply.")
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if abs(value) > 2_147_483_647:
            raise ValueError("Music event integer is outside its permitted range.")
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Music event numbers must be finite.")
        return value
    if isinstance(value, str):
        if len(value) > 1024:
            raise ValueError("Music event text is limited to 1024 characters.")
        return value
    if isinstance(value, (list, tuple)):
        if len(value) > 64:
            raise ValueError("Music event lists are limited to 64 items.")
        return [_json_value(item, depth + 1) for item in value]
    if isinstance(value, dict):
        if len(value) > 32:
            raise ValueError("Music event objects are limited to 32 fields.")
        result: dict[str, object] = {}
        for raw_key, item in value.items():
            if not isinstance(raw_key, str):
                raise ValueError("Music event object keys must be strings.")
            key = raw_key.strip()
            if not key or len(key) > 64:
                raise ValueError("Music event data contains an invalid field name.")
            result[key] = _json_value(item, depth + 1)
        return result
    raise ValueError("Music event data must contain JSON-compatible values.")


def _bounded_object(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object.")
    normalized = _json_value(value)
    if not isinstance(normalized, dict):
        raise ValueError(f"{label} must be an object.")
    try:
        encoded = json.dumps(
            normalized,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, UnicodeError, ValueError) as exc:
        raise ValueError(f"{label} must be valid UTF-8 JSON.") from exc
    if len(encoded) > MAX_EVENT_JSON_BYTES:
        raise ValueError(f"{label} exceeds the 8 KiB limit.")
    return normalized


def _read_path(values: dict[str, Any], path: str) -> object:
    current: object = values
    for part in str(path).split("."):
        if not isinstance(current, dict) or part not in current:
            raise KeyError(path)
        current = current[part]
    return current


@dataclass
class MusicEvent:
    """A semantic music event with explicit provenance and independent clock metadata.

    monotonic_timestamp_seconds is assigned by the receiving process. It is a local
    monotonic arrival timestamp, not a remote sender's clock and not musical time.
    """

    event_id: str
    source_id: str
    source_class: str
    event_kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    clock_domain: str = ""
    musical_time: dict[str, int | float] = field(default_factory=dict)
    performance_time_seconds: float | None = None
    monotonic_timestamp_seconds: float | None = None
    duration_seconds: float | None = None
    freshness_seconds: float | None = None
    confidence: float = 1.0
    provenance: dict[str, Any] = field(default_factory=dict)
    duplicate_policy: str = "reject"
    replay_policy: str = "per_pass"
    accepted: bool = False
    schema_version: int = MUSIC_EVENT_SCHEMA_VERSION

    def normalize(self) -> None:
        if (
            isinstance(self.schema_version, bool)
            or not isinstance(self.schema_version, int)
            or self.schema_version < 1
            or self.schema_version > MUSIC_EVENT_SCHEMA_VERSION
        ):
            raise ValueError(f"Unsupported music event schema: {self.schema_version}.")
        self.event_id = _identifier(self.event_id, "Music event ID")
        self.source_id = _identifier(self.source_id, "Music source ID")
        if (
            not isinstance(self.source_class, str)
            or self.source_class not in MUSIC_SOURCE_CLASSES
        ):
            raise ValueError(f"Unsupported music source class: {self.source_class!r}.")
        if (
            not isinstance(self.event_kind, str)
            or self.event_kind not in MUSIC_EVENT_KINDS
        ):
            raise ValueError(f"Unsupported music event kind: {self.event_kind!r}.")
        if not isinstance(self.accepted, bool):
            raise ValueError("Music event accepted state must be true or false.")
        if self.source_class == "offline_inferred_hypothesis" and not self.accepted:
            raise ValueError(
                "Unaccepted offline hypotheses must remain outside the MusicEvent stream."
            )
        if (
            not isinstance(self.clock_domain, str)
            or self.clock_domain not in MUSIC_CLOCK_DOMAINS
        ):
            raise ValueError(f"Unsupported music clock domain: {self.clock_domain!r}.")
        if not isinstance(self.musical_time, dict):
            raise ValueError("Music event musical_time must be an object.")
        if self.event_kind == "transport_pause" and self.clock_domain != "immediate":
            raise ValueError("Transport pause must use the immediate clock.")
        transport_commands = {
            "transport_pause",
            "transport_resume",
            "transport_rewind",
        }
        if (
            self.event_kind in transport_commands
            and self.source_class != "performer_action"
        ):
            raise ValueError("Transport commands must be performer actions.")
        if (
            self.event_kind in transport_commands
            and self.replay_policy != "never"
        ):
            raise ValueError("Transport commands must be non-replayable.")
        if self.event_kind == "transport_rewind":
            if self.clock_domain != "bar_beat":
                raise ValueError(
                    "Transport rewind events must declare a bar_beat destination."
                )
            if (
                not isinstance(self.musical_time, dict)
                or set(self.musical_time) != {"bar", "beat"}
            ):
                raise ValueError(
                    "Transport rewind destination requires exactly bar and beat."
                )
            raw_beat = _finite_number(
                self.musical_time["beat"],
                "Transport rewind beat",
                1.0,
                16.0,
            )
            if not raw_beat.is_integer():
                raise ValueError("Transport rewind destinations must use whole beats.")
        if self.event_kind == "transport_resume" and self.clock_domain != "immediate":
            raise ValueError("Transport resume must use the immediate clock.")
        if self.clock_domain == "immediate":
            if self.musical_time or self.performance_time_seconds is not None:
                raise ValueError("Immediate events must not declare musical or performance time.")
        elif self.clock_domain == "performance_seconds":
            if self.performance_time_seconds is None:
                raise ValueError("Performance-time events require performance_time_seconds.")
            self.performance_time_seconds = _finite_number(
                self.performance_time_seconds, "Performance time", 0.0, 86_400_000.0
            )
            if self.musical_time:
                raise ValueError("Performance-time events must not also declare bar/beat.")
        else:
            if set(self.musical_time) != {"bar", "beat"}:
                raise ValueError("Bar/beat events require exactly bar and beat.")
            bar = self.musical_time["bar"]
            beat = self.musical_time["beat"]
            if isinstance(bar, bool) or not isinstance(bar, int) or not 1 <= bar <= 1_000_000:
                raise ValueError("Musical bar must be an integer from 1 to 1,000,000.")
            beat_value = _finite_number(beat, "Musical beat", 1.0, 16.0)
            self.musical_time = {"bar": bar, "beat": beat_value}
            if self.performance_time_seconds is not None:
                raise ValueError("Bar/beat events must not also declare performance seconds.")
        if self.monotonic_timestamp_seconds is not None:
            self.monotonic_timestamp_seconds = _finite_number(
                self.monotonic_timestamp_seconds, "Monotonic timestamp", 0.0
            )
        if self.duration_seconds is not None:
            self.duration_seconds = _finite_number(
                self.duration_seconds, "Event duration", 0.0, 86_400.0
            )
        if self.freshness_seconds is not None:
            self.freshness_seconds = _finite_number(
                self.freshness_seconds, "Event freshness", 0.01, 3600.0
            )
        self.confidence = _finite_number(self.confidence, "Event confidence", 0.0, 1.0)
        if (
            not isinstance(self.duplicate_policy, str)
            or self.duplicate_policy not in DUPLICATE_POLICIES
        ):
            raise ValueError("Duplicate policy must be reject or ignore.")
        if (
            not isinstance(self.replay_policy, str)
            or self.replay_policy not in REPLAY_POLICIES
        ):
            raise ValueError("Unsupported event replay policy.")
        if self.event_kind == "transport_rewind" and self.replay_policy != "never":
            raise ValueError(
                "Transport rewind events must use replay_policy='never' to prevent "
                "self-triggering rewind loops."
            )
        self.payload = _bounded_object(self.payload, "Music event payload")
        if self.event_kind in transport_commands and self.payload:
            raise ValueError("Transport commands must not carry a semantic payload.")
        self.provenance = _bounded_object(
            self.provenance, "Music event provenance"
        )
        _bounded_object(
            {"payload": self.payload, "provenance": self.provenance},
            "Music event metadata",
        )
        if (
            self.source_class == "live_audio_observation"
            and self.event_kind != "audio_feature"
        ):
            raise ValueError(
                "Live audio observations cannot assert semantic music events."
            )
        if self.event_kind == "tempo_change":
            if self.source_class == "live_audio_observation":
                raise ValueError(
                    "Measured audio observations cannot assert an authored tempo change."
                )
            _finite_number(self.payload.get("bpm"), "Tempo", 20.0, 300.0)
        if self.event_kind == "manual_override":
            if self.source_class != "performer_action":
                raise ValueError("Manual override events must be performer actions.")
            if self.clock_domain != "immediate":
                raise ValueError("Manual override events must use the immediate clock.")
            self.payload["target_id"] = _identifier(
                self.payload.get("target_id"),
                "Manual override target ID",
            )
            if not isinstance(self.payload.get("active"), bool):
                raise ValueError("Manual override events need an explicit active boolean.")
            if self.replay_policy != "never":
                raise ValueError("Manual override events must be non-replayable.")
        if self.event_kind == "audio_feature":
            if self.source_class != "live_audio_observation":
                raise ValueError("Audio feature events must be live audio observations.")
            if self.clock_domain != "immediate":
                raise ValueError("Live audio feature events must use the immediate clock.")
            feature_id = self.payload.get("feature_id")
            if not isinstance(feature_id, str) or feature_id not in AUDIO_FEATURE_IDS:
                raise ValueError("Audio feature event needs a supported feature_id.")
            _finite_number(self.payload.get("value"), "Audio feature value", 0.0, 1.0)
        required_id = STRUCTURAL_EVENT_IDS.get(self.event_kind)
        if required_id and required_id not in self.payload:
            raise ValueError(
                f"{self.event_kind} requires a stable {required_id} in its payload."
            )
        for key in ("section_id", "phrase_id", "motif_id", "pattern_id"):
            if key in self.payload:
                self.payload[key] = _identifier(
                    self.payload[key],
                    key.replace("_", " "),
                )

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return asdict(self)

    @classmethod
    def from_dict(cls, values: object) -> MusicEvent:
        if not isinstance(values, dict):
            raise ValueError("Music event must be an object.")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(values).difference(allowed)
        if unknown:
            raise ValueError(
                "Music event contains unknown fields: "
                + ", ".join(sorted(str(key) for key in unknown))
            )
        try:
            result = cls(**values)
        except TypeError as exc:
            raise ValueError(
                "Music event is missing required fields or has invalid types."
            ) from exc
        result.normalize()
        return result

    @classmethod
    def from_json(cls, raw: str) -> MusicEvent:
        if not isinstance(raw, str):
            raise ValueError("Music event OSC payload must be a JSON string.")
        try:
            encoded = raw.encode("utf-8")
            if len(encoded) > MAX_EVENT_JSON_BYTES:
                raise ValueError("Music event OSC payload exceeds the 8 KiB limit.")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("Music event JSON must contain an object.")
            required_contract_fields = {
                "event_id",
                "source_id",
                "source_class",
                "event_kind",
                "payload",
                "clock_domain",
                "confidence",
                "provenance",
                "duplicate_policy",
                "replay_policy",
                "schema_version",
            }
            missing = required_contract_fields.difference(value)
            if missing:
                raise ValueError(
                    "Music event JSON is missing required contract fields: "
                    + ", ".join(sorted(missing))
                )
        except (json.JSONDecodeError, UnicodeError) as exc:
            raise ValueError(
                "Music event OSC payload is not valid UTF-8 JSON; expected valid JSON."
            ) from exc
        except ValueError:
            raise
        return cls.from_dict(value)


@dataclass
class OfflineHypothesis:
    """A proposed musical interpretation that remains distinct from authored fact."""

    hypothesis_id: str = field(default_factory=lambda: uuid4().hex)
    event_kind: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.5
    evidence: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"
    clock_domain: str = ""
    musical_time: dict[str, int | float] = field(default_factory=dict)
    performance_time_seconds: float | None = None

    def normalize(self) -> None:
        self.hypothesis_id = _identifier(self.hypothesis_id, "Hypothesis ID")
        if not isinstance(self.musical_time, dict):
            raise ValueError("Hypothesis musical_time must be an object.")
        if not isinstance(self.event_kind, str) or self.event_kind not in {
            "section_enter",
            "section_exit",
            "phrase_enter",
            "phrase_exit",
            "motif_enter",
            "motif_exit",
            "pattern_enter",
            "pattern_exit",
        }:
            raise ValueError("Offline hypotheses must describe musical structure.")
        if (
            not isinstance(self.status, str)
            or self.status not in HYPOTHESIS_STATUSES
        ):
            raise ValueError("Hypothesis status must be pending, accepted or rejected.")
        if (
            not isinstance(self.clock_domain, str)
            or self.clock_domain not in {"bar_beat", "performance_seconds"}
        ):
            raise ValueError("Offline hypotheses need a musical or performance clock.")
        self.confidence = _finite_number(self.confidence, "Hypothesis confidence", 0.0, 1.0)
        self.payload = _bounded_object(
            self.payload, "Offline hypothesis payload"
        )
        self.evidence = _bounded_object(
            self.evidence, "Offline hypothesis evidence"
        )
        self.provenance = _bounded_object(
            self.provenance, "Offline hypothesis provenance"
        )
        required_id = STRUCTURAL_EVENT_IDS.get(self.event_kind)
        if required_id not in self.payload:
            raise ValueError(
                f"{self.event_kind} hypothesis requires {required_id}."
            )
        for key in ("section_id", "phrase_id", "motif_id", "pattern_id"):
            if key in self.payload:
                self.payload[key] = _identifier(
                    self.payload[key],
                    key.replace("_", " "),
                )
        _bounded_object(
            {
                "payload": self.payload,
                "evidence": self.evidence,
                "provenance": self.provenance,
            },
            "Offline hypothesis metadata",
        )
        if self.clock_domain == "bar_beat":
            if set(self.musical_time) != {"bar", "beat"}:
                raise ValueError("Bar/beat hypothesis requires bar and beat.")
            bar = self.musical_time["bar"]
            if isinstance(bar, bool) or not isinstance(bar, int) or bar < 1:
                raise ValueError("Hypothesis bar must be a positive integer.")
            self.musical_time = {
                "bar": bar,
                "beat": _finite_number(
                    self.musical_time["beat"], "Hypothesis beat", 1.0, 16.0
                ),
            }
            if self.performance_time_seconds is not None:
                raise ValueError(
                    "Bar/beat hypotheses cannot declare performance_time_seconds."
                )
        else:
            # Backward compatibility: earlier C3 drafts stored this timestamp in
            # payload. Promote it into the typed clock-specific field on load.
            legacy_seconds = self.payload.pop("performance_time_seconds", None)
            if self.performance_time_seconds is None:
                self.performance_time_seconds = legacy_seconds
            self.performance_time_seconds = _finite_number(
                self.performance_time_seconds,
                "Hypothesis performance time seconds",
                0.0,
                86_400_000.0,
            )
            if self.musical_time:
                raise ValueError(
                    "Performance-seconds hypotheses cannot also declare musical_time."
                )
    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return asdict(self)

    @classmethod
    def from_dict(cls, values: object) -> OfflineHypothesis:
        if not isinstance(values, dict):
            raise ValueError("Offline hypothesis must be an object.")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(values).difference(allowed)
        if unknown:
            raise ValueError(
                "Offline hypothesis contains unknown fields: "
                + ", ".join(sorted(str(key) for key in unknown))
            )
        try:
            result = cls(**values)
        except TypeError as exc:
            raise ValueError("Offline hypothesis has invalid fields or types.") from exc
        result.normalize()
        return result

    def to_music_event(self, source_id: str = "offline_analysis") -> MusicEvent:
        self.normalize()
        if self.status != "accepted":
            raise ValueError("Only an accepted hypothesis can enter the music event stream.")
        return MusicEvent(
            event_id=self.hypothesis_id,
            source_id=source_id,
            source_class="offline_inferred_hypothesis",
            event_kind=self.event_kind,
            payload=dict(self.payload),
            clock_domain=self.clock_domain,
            musical_time=dict(self.musical_time),
            performance_time_seconds=(
                float(self.performance_time_seconds)
                if self.clock_domain == "performance_seconds"
                else None
            ),
            confidence=self.confidence,
            provenance={
                **self.provenance,
                "hypothesis_id": self.hypothesis_id,
                "operator_acceptance": True,
            },
            accepted=True,
            duplicate_policy="ignore",
            replay_policy="per_pass",
        )


@dataclass
class MappingRule:
    """Declarative, unit-aware mapping from semantic events or audio features."""

    rule_id: str
    source_kind: str
    target_kind: str
    target_id: str
    source_unit: str
    target_unit: str
    event_kind: str = ""
    source_class: str = ""
    source_id: str = ""
    feature_id: str = ""
    source_field: str = "value"
    minimum_confidence: float = 0.0
    input_min: float = 0.0
    input_max: float = 1.0
    output_min: float = 0.0
    output_max: float = 1.0
    mode: str = "linear"
    clock_domain: str = "any"
    latency_ms: float = 100.0
    smoothing_ms: float = 0.0
    priority: int = 0
    conflict_policy: str = "highest_priority"
    safety_min: float = 0.0
    safety_max: float = 1.0
    allow_inferred: bool = False
    enabled: bool = True

    def normalize(self) -> None:
        self.rule_id = _identifier(self.rule_id, "Mapping rule ID")
        if (
            not isinstance(self.source_kind, str)
            or self.source_kind not in MAPPING_SOURCE_KINDS
        ):
            raise ValueError("Mapping source kind must be event or audio_feature.")
        if (
            not isinstance(self.target_kind, str)
            or self.target_kind not in MAPPING_TARGET_KINDS
        ):
            raise ValueError("Unsupported mapping target kind.")
        if not isinstance(self.target_id, str):
            raise ValueError("Mapping target ID must be a string.")
        self.target_id = _identifier(self.target_id, "Mapping target ID")
        if any(not part for part in self.target_id.split(".")):
            raise ValueError("Mapping target ID contains an empty path segment.")
        if not isinstance(self.source_unit, str) or not isinstance(
            self.target_unit, str
        ):
            raise ValueError("Mapping units must be strings.")
        self.source_unit = self.source_unit.strip()
        self.target_unit = self.target_unit.strip()
        if not self.source_unit or not self.target_unit:
            raise ValueError("Mapping rules must declare source and target units.")
        if len(self.source_unit) > 32 or len(self.target_unit) > 32:
            raise ValueError("Mapping units must be at most 32 characters.")
        if self.source_kind == "event":
            if (
                not isinstance(self.event_kind, str)
                or self.event_kind not in MUSIC_EVENT_KINDS
            ):
                raise ValueError("Event mapping needs a supported event_kind.")
            if self.source_class is None:
                self.source_class = ""
            if not isinstance(self.source_class, str):
                raise ValueError("Mapping source_class must be a string.")
            self.source_class = self.source_class.strip()
            if self.source_class and self.source_class not in MUSIC_SOURCE_CLASSES:
                raise ValueError("Mapping has an unsupported source_class.")
            if self.source_id is None:
                self.source_id = ""
            if not isinstance(self.source_id, str):
                raise ValueError("Mapping source ID must be a string.")
            self.source_id = self.source_id.strip()
            if self.source_id:
                self.source_id = _identifier(self.source_id, "Mapping source ID")
            if (
                not isinstance(self.source_field, str)
                or not self.source_field
                or len(self.source_field) > 96
            ):
                raise ValueError("Mapping source_field is invalid.")
        else:
            if (
                not isinstance(self.feature_id, str)
                or self.feature_id not in AUDIO_FEATURE_IDS
            ):
                raise ValueError("Audio-feature mapping needs a supported feature_id.")
            if self.clock_domain != "immediate":
                raise ValueError("Live audio-feature mappings must use the immediate clock.")
            if self.target_kind != "visual_parameter":
                raise ValueError("Audio observations may map only to numeric visual parameters.")
            if self.mode == "trigger":
                raise ValueError("Audio-feature mappings must use linear or gate mode.")
        self.minimum_confidence = _finite_number(
            self.minimum_confidence, "Mapping minimum confidence", 0.0, 1.0
        )
        if not isinstance(self.mode, str) or self.mode not in MAPPING_MODES:
            raise ValueError("Unsupported mapping mode.")
        if self.mode == "trigger" and self.source_kind != "event":
            raise ValueError("Trigger mappings require semantic events.")
        if (
            not isinstance(self.clock_domain, str)
            or self.clock_domain not in MAPPING_CLOCK_DOMAINS
        ):
            raise ValueError("Mapping clock domain is invalid.")
        for name in (
            "input_min", "input_max", "output_min", "output_max",
            "safety_min", "safety_max",
        ):
            setattr(self, name, _finite_number(getattr(self, name), name))
        if self.input_max <= self.input_min:
            raise ValueError("Mapping input_max must be greater than input_min.")
        if self.safety_max < self.safety_min:
            raise ValueError("Mapping safety_max must be greater than or equal to safety_min.")
        if (
            self.mode == "trigger"
            and self.target_kind != "visual_motif"
            and self.output_min == self.output_max
        ):
            raise ValueError("Numeric trigger output must have a non-zero configured range.")
        self.latency_ms = _finite_number(self.latency_ms, "Mapping latency", 0.0, 5000.0)
        self.smoothing_ms = _finite_number(self.smoothing_ms, "Mapping smoothing", 0.0, 5000.0)
        if (
            isinstance(self.priority, bool)
            or not isinstance(self.priority, int)
            or not -1000 <= self.priority <= 1000
        ):
            raise ValueError("Mapping priority must be an integer from -1000 to 1000.")
        if not isinstance(self.allow_inferred, bool) or not isinstance(self.enabled, bool):
            raise ValueError("Mapping rule flags must be booleans.")
        if (
            not isinstance(self.conflict_policy, str)
            or self.conflict_policy not in MAPPING_CONFLICT_POLICIES
        ):
            raise ValueError("Unsupported mapping conflict policy.")
        if self.target_kind == "visual_motif" and (
            self.source_kind != "event" or self.mode != "trigger"
        ):
            raise ValueError("Visual motif mappings require semantic event triggers.")
        if self.target_kind == "score_cue" and self.mode != "trigger":
            raise ValueError("Score cues require semantic trigger mappings.")
        if self.target_kind in {"visual_motif", "score_cue"} and self.smoothing_ms > 0:
            raise ValueError("Discrete motif and score-cue targets cannot be smoothed.")

    def matches_event(self, event: MusicEvent) -> bool:
        self.normalize()
        return (
            self.enabled
            and self.source_kind == "event"
            and self.event_kind == event.event_kind
            and (not self.source_class or self.source_class == event.source_class)
            and (not self.source_id or self.source_id == event.source_id)
            and (self.clock_domain == "any" or event.clock_domain == self.clock_domain)
            and event.confidence >= self.minimum_confidence
            and (
                event.source_class != "offline_inferred_hypothesis"
                or (self.allow_inferred and event.accepted)
            )
        )

    def resolve_target(self, payload: dict[str, Any]) -> str:
        value: object = self.target_id
        if self.target_id.startswith("payload."):
            value = _read_path(payload, self.target_id[8:])
        return _identifier(value, "Resolved mapping target")

    def map_value(self, source_value: object | None = None) -> float:
        self.normalize()
        if self.mode == "trigger":
            mapped = self.output_max
        else:
            value = _finite_number(source_value, "Mapping source value")
            clamped = max(self.input_min, min(self.input_max, value))
            if self.mode == "gate":
                mapped = self.output_max if value >= self.input_max else self.output_min
            else:
                fraction = (clamped - self.input_min) / (self.input_max - self.input_min)
                mapped = self.output_min + fraction * (self.output_max - self.output_min)
        return max(self.safety_min, min(self.safety_max, mapped))

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return asdict(self)

    @classmethod
    def from_dict(cls, values: object) -> MappingRule:
        if not isinstance(values, dict):
            raise ValueError("Mapping rule must be an object.")
        allowed = set(cls.__dataclass_fields__)
        unknown = set(values).difference(allowed)
        if unknown:
            raise ValueError(
                "Mapping rule contains unknown fields: "
                + ", ".join(sorted(str(key) for key in unknown))
            )
        try:
            result = cls(**values)
        except TypeError as exc:
            raise ValueError(
                "Mapping rule is missing required fields or has invalid types."
            ) from exc
        result.normalize()
        return result


@dataclass
class MusicMappingResult:
    rule_id: str
    target_kind: str
    target_id: str
    value: float
    source_event_id: str
    source_class: str
    confidence: float
    clock_domain: str
    monotonic_timestamp_seconds: float
    latency_ms: float
    status: str = "applied"
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AudioObservation:
    """Measured, host-timestamped audio features; never a musical fact."""

    source_id: str
    monotonic_timestamp_seconds: float
    features: dict[str, float]
    freshness_seconds: float = 1.5
    source_class: str = "live_audio_observation"
    clock_domain: str = "monotonic"
    musical_time: dict[str, int | float] = field(default_factory=dict)
    analysis_window_seconds: float | None = None
    confidence: float | None = None
    feature_confidence: dict[str, float] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)

    def normalize(self) -> None:
        self.source_id = _identifier(self.source_id, "Audio observation source ID")
        if self.source_class != "live_audio_observation":
            raise ValueError(
                "Audio observations must retain the live_audio_observation source class."
            )
        if self.clock_domain != "monotonic":
            raise ValueError(
                "Audio observation capture timestamp must use the monotonic clock domain."
            )
        self.monotonic_timestamp_seconds = _finite_number(
            self.monotonic_timestamp_seconds, "Audio observation timestamp", 0.0
        )
        self.freshness_seconds = _finite_number(
            self.freshness_seconds, "Audio observation freshness", 0.05, 10.0
        )
        if self.analysis_window_seconds is not None:
            self.analysis_window_seconds = _finite_number(
                self.analysis_window_seconds,
                "Audio observation analysis window",
                0.001,
                10.0,
            )
        if self.confidence is not None:
            self.confidence = _finite_number(
                self.confidence, "Audio observation confidence", 0.0, 1.0
            )
        if not isinstance(self.musical_time, dict):
            raise ValueError("Audio observation musical_time must be an object.")
        if self.musical_time:
            if set(self.musical_time) != {"bar", "beat"}:
                raise ValueError("Audio observation musical_time needs bar and beat.")
            bar = self.musical_time["bar"]
            if isinstance(bar, bool) or not isinstance(bar, int) or bar < 1:
                raise ValueError("Audio observation musical bar must be a positive integer.")
            self.musical_time = {
                "bar": bar,
                "beat": _finite_number(
                    self.musical_time["beat"], "Audio observation musical beat", 1.0, 16.0
                ),
            }
        if (
            not isinstance(self.features, dict)
            or not 1 <= len(self.features) <= len(AUDIO_FEATURE_IDS)
        ):
            raise ValueError("Audio observation features must be a non-empty bounded object.")
        clean: dict[str, float] = {}
        for key, value in self.features.items():
            if key not in AUDIO_FEATURE_IDS:
                raise ValueError(f"Unsupported audio observation feature: {key!r}.")
            clean[key] = _finite_number(value, key, 0.0, 1.0)
        self.features = clean
        if not isinstance(self.feature_confidence, dict):
            raise ValueError("Audio feature confidence must be an object.")
        if set(self.feature_confidence).difference(clean):
            raise ValueError("Audio feature confidence references an absent feature.")
        self.feature_confidence = {
            key: _finite_number(value, f"{key} confidence", 0.0, 1.0)
            for key, value in self.feature_confidence.items()
        }
        self.provenance = _bounded_object(
            self.provenance, "Audio observation provenance"
        )

    def fresh(self, now: float | None = None) -> bool:
        stamp = time.monotonic() if now is None else float(now)
        return stamp >= self.monotonic_timestamp_seconds and (
            stamp - self.monotonic_timestamp_seconds <= self.freshness_seconds
        )

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return asdict(self)


@dataclass
class VisualScore:
    """Persistable semantic events, mappings and reviewable offline hypotheses."""

    name: str = "Untitled Visual Score"
    events: list[MusicEvent] = field(default_factory=list)
    mapping_rules: list[MappingRule] = field(default_factory=list)
    hypotheses: list[OfflineHypothesis] = field(default_factory=list)
    schema_version: int = VISUAL_SCORE_SCHEMA_VERSION

    def normalize(self) -> None:
        if (
            isinstance(self.schema_version, bool)
            or not isinstance(self.schema_version, int)
            or self.schema_version < 1
            or self.schema_version > VISUAL_SCORE_SCHEMA_VERSION
        ):
            raise ValueError(f"Unsupported VisualScore schema: {self.schema_version}.")
        if not isinstance(self.name, str):
            raise ValueError("VisualScore name must be a string.")
        self.name = self.name.strip()[:128] or "Untitled Visual Score"
        for key, collection, limit in (
            ("events", self.events, MAX_SCORE_EVENTS),
            ("mapping_rules", self.mapping_rules, MAX_MAPPING_RULES),
            ("hypotheses", self.hypotheses, MAX_HYPOTHESES),
        ):
            if not isinstance(collection, list):
                raise ValueError(f"VisualScore {key} must be a list.")
            if len(collection) > limit:
                raise ValueError(f"VisualScore {key} exceeds its collection limit.")

        normalized_events: list[MusicEvent] = []
        for item in self.events:
            event = (
                item
                if isinstance(item, MusicEvent)
                else MusicEvent.from_dict(item)
            )
            event.normalize()
            normalized_events.append(event)
        self.events = normalized_events

        normalized_rules: list[MappingRule] = []
        for item in self.mapping_rules:
            rule = (
                item
                if isinstance(item, MappingRule)
                else MappingRule.from_dict(item)
            )
            rule.normalize()
            normalized_rules.append(rule)
        self.mapping_rules = normalized_rules

        normalized_hypotheses: list[OfflineHypothesis] = []
        for item in self.hypotheses:
            hypothesis = (
                item
                if isinstance(item, OfflineHypothesis)
                else OfflineHypothesis.from_dict(item)
            )
            hypothesis.normalize()
            normalized_hypotheses.append(hypothesis)
        self.hypotheses = normalized_hypotheses
        event_identities = [
            (item.source_id, item.event_id)
            for item in self.events
        ]
        if len(event_identities) != len(set(event_identities)):
            raise ValueError("VisualScore contains duplicate source/event IDs.")
        for values, label, key in (
            (self.mapping_rules, "mapping rule", "rule_id"),
            (self.hypotheses, "hypothesis", "hypothesis_id"),
        ):
            identities = [getattr(item, key) for item in values]
            if len(identities) != len(set(identities)):
                raise ValueError(f"VisualScore contains duplicate {label} IDs.")

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "events": [item.to_dict() for item in self.events],
            "mapping_rules": [item.to_dict() for item in self.mapping_rules],
            "hypotheses": [item.to_dict() for item in self.hypotheses],
        }

    @classmethod
    def from_dict(cls, values: object) -> VisualScore:
        if not isinstance(values, dict):
            raise ValueError("VisualScore must be an object.")
        allowed = {"schema_version", "name", "events", "mapping_rules", "hypotheses"}
        unknown = set(values).difference(allowed)
        if unknown:
            raise ValueError(
                "VisualScore contains unknown fields: "
                + ", ".join(sorted(str(key) for key in unknown))
            )
        collections: dict[str, list[object]] = {}
        for key in ("events", "mapping_rules", "hypotheses"):
            value = values.get(key, [])
            if not isinstance(value, list):
                raise ValueError(f"VisualScore {key} must be a list.")
            collections[key] = value
        version = values.get("schema_version", VISUAL_SCORE_SCHEMA_VERSION)
        if isinstance(version, bool) or not isinstance(version, int):
            raise ValueError("VisualScore schema_version must be an integer.")
        name = values.get("name", "Untitled Visual Score")
        if not isinstance(name, str):
            raise ValueError("VisualScore name must be a string.")
        result = cls(
            name=name,
            events=collections["events"],
            mapping_rules=collections["mapping_rules"],
            hypotheses=collections["hypotheses"],
            schema_version=version,
        )
        result.normalize()
        return result


class OfflineAnalysisProvider(Protocol):
    """Replaceable offline analyzer contract; implementations are never required live."""

    provider_id: str

    def analyze(self, source: object, *, provenance: dict[str, Any]) -> list[OfflineHypothesis]:
        """Return hypotheses; implementations must not promote them to authored facts."""
        ...


class MusicIntelligenceService:
    """Bounded event, hypothesis, observation and mapping state around existing clocks."""

    def __init__(self, score: VisualScore | None = None) -> None:
        self.score = score or VisualScore()
        self.score.normalize()
        self.latest_audio_observation: AudioObservation | None = None
        self.active_motif_id = ""
        self.manual_overrides: set[str] = set()
        self._seen_event_ids: OrderedDict[tuple[str, str], None] = OrderedDict()
        self._execution_counts: dict[tuple[str, str], int] = {}
        self._executed_this_pass: set[tuple[str, str]] = set()
        self._pass_index = 0
        self._smoothing_state: dict[str, tuple[float, float]] = {}
        self._recent_results: list[MusicMappingResult] = []
        self.last_error = ""

    def reset(self) -> None:
        self.score = VisualScore()
        self.latest_audio_observation = None
        self.active_motif_id = ""
        self.manual_overrides.clear()
        self._seen_event_ids.clear()
        self._execution_counts.clear()
        self._executed_this_pass.clear()
        self._pass_index = 0
        self._smoothing_state.clear()
        self._recent_results.clear()
        self.last_error = ""

    def load_score(self, values: object) -> None:
        self.score = VisualScore.from_dict(values)
        # monotonic clocks do not survive process restarts; re-stamp only on replay.
        for event in self.score.events:
            event.monotonic_timestamp_seconds = None
        self.latest_audio_observation = None
        self.active_motif_id = ""
        self.manual_overrides.clear()
        self._seen_event_ids.clear()
        for event in self.score.events:
            self._seen_event_ids[(event.source_id, event.event_id)] = None
        while len(self._seen_event_ids) > MAX_SEEN_EVENT_IDS:
            self._seen_event_ids.popitem(last=False)
        self._execution_counts.clear()
        self._executed_this_pass.clear()
        self._pass_index = 0
        self._smoothing_state.clear()
        self._recent_results.clear()
        self.last_error = ""

    def add_mapping_rule(self, rule: MappingRule | dict[str, Any]) -> str:
        item = rule if isinstance(rule, MappingRule) else MappingRule.from_dict(rule)
        item.normalize()
        if any(existing.rule_id == item.rule_id for existing in self.score.mapping_rules):
            raise ValueError(f"Duplicate mapping rule ID: {item.rule_id}")
        if len(self.score.mapping_rules) >= MAX_MAPPING_RULES:
            raise ValueError("VisualScore has reached its mapping-rule limit.")
        self.score.mapping_rules.append(item)
        self.score.normalize()
        return item.rule_id

    def update_mapping_rule(self, rule_id: str, changes: dict[str, Any]) -> None:
        index = next(
            (
                i
                for i, item in enumerate(self.score.mapping_rules)
                if item.rule_id == rule_id
            ),
            None,
        )
        if index is None:
            raise KeyError(f"Unknown mapping rule: {rule_id}")
        values = self.score.mapping_rules[index].to_dict()
        values.update(dict(changes))
        values["rule_id"] = rule_id
        candidate = MappingRule.from_dict(values)
        self.score.mapping_rules[index] = candidate
        self.score.normalize()

    def remove_mapping_rule(self, rule_id: str) -> bool:
        before = len(self.score.mapping_rules)
        self.score.mapping_rules = [
            item for item in self.score.mapping_rules if item.rule_id != str(rule_id)
        ]
        self._smoothing_state.pop(str(rule_id), None)
        return len(self.score.mapping_rules) != before

    def ingest_json(
        self,
        raw: str,
        *,
        received_at: float | None = None,
        now: float | None = None,
    ) -> MusicEvent | None:
        return self.ingest(
            MusicEvent.from_json(raw),
            received_at=received_at,
            now=now,
        )

    def ingest(
        self,
        event: MusicEvent,
        *,
        received_at: float | None = None,
        now: float | None = None,
    ) -> MusicEvent | None:
        item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
        item.normalize()
        stamp = (
            time.monotonic()
            if received_at is None
            else _finite_number(received_at, "Received timestamp", 0.0)
        )
        current = (
            time.monotonic()
            if now is None
            else _finite_number(now, "Current monotonic time", 0.0)
        )
        if stamp > current + 0.25:
            raise ValueError("Music event arrival timestamp is in the future.")
        if item.freshness_seconds is not None and current - stamp > item.freshness_seconds:
            raise ValueError("Stale music event was rejected before mapping.")
        item.monotonic_timestamp_seconds = stamp
        key = (item.source_id, item.event_id)
        if key in self._seen_event_ids:
            self._seen_event_ids.move_to_end(key)
            if item.duplicate_policy == "ignore":
                return None
            raise ValueError(f"Duplicate music event ID: {item.source_id}/{item.event_id}")
        if len(self.score.events) >= MAX_SCORE_EVENTS:
            raise ValueError("VisualScore has reached its event-history limit.")
        self._seen_event_ids[key] = None
        while len(self._seen_event_ids) > MAX_SEEN_EVENT_IDS:
            self._seen_event_ids.popitem(last=False)
        self.score.events.append(item)
        self.score.normalize()
        self.last_error = ""
        return item

    def add_hypothesis(self, hypothesis: OfflineHypothesis | dict[str, Any]) -> str:
        item = (
            hypothesis
            if isinstance(hypothesis, OfflineHypothesis)
            else OfflineHypothesis.from_dict(hypothesis)
        )
        item.normalize()
        if any(existing.hypothesis_id == item.hypothesis_id for existing in self.score.hypotheses):
            raise ValueError(f"Duplicate hypothesis ID: {item.hypothesis_id}")
        if len(self.score.hypotheses) >= MAX_HYPOTHESES:
            raise ValueError("VisualScore has reached its hypothesis limit.")
        self.score.hypotheses.append(item)
        self.score.normalize()
        return item.hypothesis_id

    def analyze_offline(
        self,
        provider: OfflineAnalysisProvider,
        source: object,
        *,
        provenance: dict[str, Any] | None = None,
    ) -> list[str]:
        """Run a replaceable offline provider and atomically store pending hypotheses."""
        provider_id = _identifier(
            getattr(provider, "provider_id", ""),
            "Offline analysis provider ID",
        )
        if provenance is not None and not isinstance(provenance, dict):
            raise ValueError("Offline analysis provenance must be an object.")
        supplied_provenance = _bounded_object(
            provenance or {},
            "Offline analysis provenance",
        )
        generated = provider.analyze(source, provenance=supplied_provenance)
        if not isinstance(generated, list):
            raise ValueError("Offline analysis providers must return a list of hypotheses.")
        if len(generated) > MAX_HYPOTHESES:
            raise ValueError("Offline analysis provider returned too many hypotheses.")

        candidates: list[OfflineHypothesis] = []
        for raw in generated:
            item = (
                OfflineHypothesis.from_dict(raw.to_dict())
                if isinstance(raw, OfflineHypothesis)
                else OfflineHypothesis.from_dict(raw)
            )
            if item.status != "pending":
                raise ValueError(
                    "Offline analysis providers may only create pending hypotheses."
                )
            item.provenance = {
                **item.provenance,
                **supplied_provenance,
                "provider_id": provider_id,
                "analysis_mode": "offline",
            }
            item.normalize()
            candidates.append(item)

        known_ids = {item.hypothesis_id for item in self.score.hypotheses}
        generated_ids = [item.hypothesis_id for item in candidates]
        if len(generated_ids) != len(set(generated_ids)) or any(
            identity in known_ids for identity in generated_ids
        ):
            raise ValueError("Offline analysis provider returned duplicate hypothesis IDs.")
        if len(self.score.hypotheses) + len(candidates) > MAX_HYPOTHESES:
            raise ValueError("VisualScore has reached its hypothesis limit.")

        self.score.hypotheses.extend(candidates)
        self.score.normalize()
        return generated_ids

    def edit_hypothesis(self, hypothesis_id: str, changes: dict[str, Any]) -> None:
        index = next(
            (
                i
                for i, item in enumerate(self.score.hypotheses)
                if item.hypothesis_id == hypothesis_id
            ),
            None,
        )
        if index is None:
            raise KeyError(f"Unknown offline hypothesis: {hypothesis_id}")
        if self.score.hypotheses[index].status != "pending":
            raise ValueError("Only pending offline hypotheses can be edited.")
        values = self.score.hypotheses[index].to_dict()
        for key in (
            "event_kind", "payload", "confidence", "evidence", "provenance",
            "clock_domain", "musical_time", "performance_time_seconds",
        ):
            if key in changes:
                values[key] = changes[key]
        values["status"] = self.score.hypotheses[index].status
        values["hypothesis_id"] = hypothesis_id
        self.score.hypotheses[index] = OfflineHypothesis.from_dict(values)
        self.score.normalize()

    def set_hypothesis_status(self, hypothesis_id: str, status: str) -> None:
        if status not in HYPOTHESIS_STATUSES:
            raise ValueError("Hypothesis status must be pending, accepted or rejected.")
        item = next(
            (
                value
                for value in self.score.hypotheses
                if value.hypothesis_id == hypothesis_id
            ),
            None,
        )
        if item is None:
            raise KeyError(f"Unknown offline hypothesis: {hypothesis_id}")
        if item.status != "pending" and item.status != status:
            raise ValueError("Accepted and rejected hypothesis decisions are final.")
        item.status = status
        item.normalize()

    def promote_hypothesis(
        self,
        hypothesis_id: str,
        *,
        received_at: float | None = None,
    ) -> MusicEvent:
        item = next(
            (
                value
                for value in self.score.hypotheses
                if value.hypothesis_id == hypothesis_id
            ),
            None,
        )
        if item is None:
            raise KeyError(f"Unknown offline hypothesis: {hypothesis_id}")
        existing = next(
            (
                value
                for value in self.score.events
                if value.source_id == "offline_analysis"
                and value.event_id == item.hypothesis_id
            ),
            None,
        )
        if existing is not None:
            return existing
        event = item.to_music_event()
        promoted = self.ingest(event, received_at=received_at)
        if promoted is None:
            raise ValueError("Accepted hypothesis was already promoted.")
        return promoted

    def set_manual_override(self, target_id: str, active: bool = True) -> None:
        key = _identifier(target_id, "Manual override target ID")
        if not isinstance(active, bool):
            raise ValueError("Manual override state must be boolean.")
        if active:
            if (
                key not in self.manual_overrides
                and len(self.manual_overrides) >= MAX_MANUAL_OVERRIDES
            ):
                raise ValueError("The manual override limit has been reached.")
            self.manual_overrides.add(key)
        else:
            self.manual_overrides.discard(key)

    def begin_pass(self) -> int:
        self._smoothing_state.clear()
        """Advance the replay pass; per-pass events become eligible once again."""
        self._pass_index += 1
        self._executed_this_pass.clear()
        return self._pass_index

    def can_execute_event(self, event: MusicEvent) -> bool:
        """Check replay policy without changing the execution ledger."""
        item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
        item.normalize()
        key = (item.source_id, item.event_id)
        count = self._execution_counts.get(key, 0)
        if item.replay_policy == "never" and count >= 1:
            return False
        if item.replay_policy == "once" and count >= 2:
            return False
        return not (
            item.replay_policy == "per_pass" and key in self._executed_this_pass
        )

    def prepare_execution(
        self,
        event: MusicEvent,
        *,
        now: float | None = None,
    ) -> MusicEvent | None:
        """Claim one execution according to its explicit pass/replay policy."""
        item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
        item.normalize()
        if not self.can_execute_event(item):
            return None
        key = (item.source_id, item.event_id)
        self._execution_counts[key] = self._execution_counts.get(key, 0) + 1
        self._executed_this_pass.add(key)
        stamp = time.monotonic() if now is None else _finite_number(now, "Execution timestamp", 0.0)
        prepared = MusicEvent.from_dict(item.to_dict())
        prepared.monotonic_timestamp_seconds = stamp
        return prepared

    def replay_event(
        self,
        source_id: str,
        event_id: str,
        *,
        now: float | None = None,
    ) -> MusicEvent:
        key = (_identifier(source_id, "Music source ID"), _identifier(event_id, "Music event ID"))
        item = next(
            (
                value
                for value in self.score.events
                if (value.source_id, value.event_id) == key
            ),
            None,
        )
        if item is None:
            raise KeyError(f"Unknown music event: {source_id}/{event_id}")
        replayed = self.prepare_execution(item, now=now)
        if replayed is None:
            raise ValueError("The event's replay policy does not permit another execution.")
        return replayed

    def update_audio_observation(
        self,
        features: dict[str, float],
        *,
        source_id: str = "live_audio",
        timestamp: float | None = None,
        freshness_seconds: float = 1.5,
        musical_time: dict[str, int | float] | None = None,
        analysis_window_seconds: float | None = None,
        confidence: float | None = None,
        feature_confidence: dict[str, float] | None = None,
        provenance: dict[str, Any] | None = None,
    ) -> AudioObservation:
        observation = AudioObservation(
            source_id=source_id,
            monotonic_timestamp_seconds=time.monotonic() if timestamp is None else timestamp,
            features=dict(features),
            freshness_seconds=freshness_seconds,
            musical_time=dict(musical_time or {}),
            analysis_window_seconds=analysis_window_seconds,
            confidence=confidence,
            feature_confidence=dict(feature_confidence or {}),
            provenance=dict(provenance or {}),
        )
        observation.normalize()
        self.latest_audio_observation = observation
        return observation

    def _smooth_value(
        self,
        rule: MappingRule,
        value: float,
        now: float,
    ) -> float:
        if rule.smoothing_ms <= 0.0:
            return value
        previous = self._smoothing_state.get(rule.rule_id)
        if previous is None:
            self._smoothing_state[rule.rule_id] = (value, now)
            return value
        previous_value, previous_at = previous
        elapsed = max(0.0, now - previous_at)
        alpha = 1.0 - math.exp(
            -elapsed / max(0.001, rule.smoothing_ms / 1000.0)
        )
        smoothed = previous_value + alpha * (value - previous_value)
        self._smoothing_state[rule.rule_id] = (smoothed, now)
        return smoothed

    def apply_event_mappings(
        self,
        event: MusicEvent,
        *,
        visual_motif_ids: set[str] | None = None,
        now: float | None = None,
    ) -> list[MusicMappingResult]:
        item = event if isinstance(event, MusicEvent) else MusicEvent.from_dict(event)
        item.normalize()
        current = (
            time.monotonic()
            if now is None
            else _finite_number(now, "Mapping timestamp", 0.0)
        )
        candidates: list[tuple[int, MappingRule, str, float, float]] = []
        motifs = visual_motif_ids or set()
        for index, rule in enumerate(self.score.mapping_rules):
            if not rule.matches_event(item):
                continue
            try:
                target_id = rule.resolve_target(item.payload)
                source_value = None
                if rule.mode != "trigger":
                    source_value = _read_path(item.payload, rule.source_field)
                value = self._smooth_value(
                    rule,
                    rule.map_value(source_value),
                    current,
                )
            except (KeyError, TypeError, ValueError):
                continue
            if rule.target_kind == "visual_motif" and target_id not in motifs:
                continue
            candidates.append((index, rule, target_id, value, item.confidence))
        return self._resolve_mappings(candidates, event=item, now=current)

    def apply_audio_mappings(self, *, now: float | None = None) -> list[MusicMappingResult]:
        current = (
            time.monotonic()
            if now is None
            else _finite_number(now, "Audio mapping timestamp", 0.0)
        )
        observation = self.latest_audio_observation
        if observation is None or not observation.fresh(current):
            return []
        candidates: list[tuple[int, MappingRule, str, float, float]] = []
        for index, rule in enumerate(self.score.mapping_rules):
            if not rule.enabled or rule.source_kind != "audio_feature":
                continue
            if rule.feature_id not in observation.features:
                continue
            confidence = observation.feature_confidence.get(
                rule.feature_id, observation.confidence
            )
            # Unknown confidence is represented as 0.0, never promoted to certainty.
            confidence = 0.0 if confidence is None else confidence
            if confidence < rule.minimum_confidence:
                continue
            age_ms = max(0.0, (current - observation.monotonic_timestamp_seconds) * 1000.0)
            if rule.latency_ms > 0.0 and age_ms > rule.latency_ms:
                continue
            value = self._smooth_value(
                rule,
                rule.map_value(observation.features[rule.feature_id]),
                current,
            )
            candidates.append((index, rule, rule.target_id, value, confidence))
        synthetic = MusicEvent(
            event_id=f"audio-{int(observation.monotonic_timestamp_seconds * 1000)}",
            source_id=observation.source_id,
            source_class=observation.source_class,
            event_kind="audio_feature",
            payload={
                "features": dict(observation.features),
                "feature_confidence": dict(observation.feature_confidence),
                "analysis_window_seconds": observation.analysis_window_seconds,
                "musical_time": dict(observation.musical_time),
            },
            clock_domain="immediate",
            monotonic_timestamp_seconds=observation.monotonic_timestamp_seconds,
            confidence=0.0 if observation.confidence is None else observation.confidence,
            provenance={
                **observation.provenance,
                "observation_clock_domain": observation.clock_domain,
                "analysis_window_seconds": observation.analysis_window_seconds,
            },
            duplicate_policy="ignore",
        )
        return self._resolve_mappings(candidates, event=synthetic, now=current)

    def _resolve_mappings(
        self,
        candidates: list[tuple[int, MappingRule, str, float, float]],
        *,
        event: MusicEvent,
        now: float,
    ) -> list[MusicMappingResult]:
        grouped: dict[
            tuple[str, str], list[tuple[int, MappingRule, float, float]]
        ] = {}
        for index, rule, target_id, value, confidence in candidates:
            grouped.setdefault((rule.target_kind, target_id), []).append(
                (index, rule, value, confidence)
            )
        results: list[MusicMappingResult] = []
        for (target_kind, target_id), values in grouped.items():
            if target_id in self.manual_overrides:
                continue
            policies = {rule.conflict_policy for _, rule, _, _ in values}
            if len(values) > 1 and "reject" in policies:
                continue
            policy = next(iter(policies)) if len(policies) == 1 else "highest_priority"
            if policy in {"highest_priority", "manual_override"}:
                selected = max(values, key=lambda item: (item[1].priority, -item[0]))
            else:
                selected = max(values, key=lambda item: item[0])
            _, rule, value, confidence = selected
            if rule.latency_ms > 0.0 and event.monotonic_timestamp_seconds is not None:
                age_ms = max(0.0, (now - event.monotonic_timestamp_seconds) * 1000.0)
                if age_ms > rule.latency_ms:
                    continue
            if target_kind == "visual_motif" and event.event_kind != "motif_exit":
                self.active_motif_id = target_id
            results.append(
                MusicMappingResult(
                    rule_id=rule.rule_id,
                    target_kind=target_kind,
                    target_id=target_id,
                    value=value,
                    source_event_id=event.event_id,
                    source_class=event.source_class,
                    confidence=confidence,
                    clock_domain=event.clock_domain,
                    monotonic_timestamp_seconds=(
                        event.monotonic_timestamp_seconds
                        if event.monotonic_timestamp_seconds is not None
                        else now
                    ),
                    latency_ms=rule.latency_ms,
                )
            )
        self._recent_results.extend(results)
        self._recent_results = self._recent_results[-64:]
        return results

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        current = time.monotonic() if now is None else float(now)
        events = self.score.events[-12:]
        observation = self.latest_audio_observation
        return {
            "active_motif_id": self.active_motif_id,
            "pass_index": self._pass_index,
            "event_count": len(self.score.events),
            "mapping_rule_count": len(self.score.mapping_rules),
            "hypothesis_count": len(self.score.hypotheses),
            "pending_hypothesis_count": sum(
                item.status == "pending" for item in self.score.hypotheses
            ),
            "manual_overrides": sorted(self.manual_overrides),
            "latest_event": events[-1].to_dict() if events else None,
            "recent_events": [item.to_dict() for item in events],
            "hypotheses": [item.to_dict() for item in self.score.hypotheses[-32:]],
            "mapping_results": [item.to_dict() for item in self._recent_results[-16:]],
            "audio_observation": (
                {
                    **observation.to_dict(),
                    "age_seconds": max(0.0, current - observation.monotonic_timestamp_seconds),
                    "fresh": observation.fresh(current),
                }
                if observation is not None
                else None
            ),
            "last_error": self.last_error,
        }
