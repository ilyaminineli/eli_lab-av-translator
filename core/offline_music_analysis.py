from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from core.music_intelligence import (
    AUDIO_FEATURE_IDS,
    OfflineHypothesis,
    _finite_number,
    _identifier,
)

OFFLINE_FRAME_LIMIT = 20_000
OFFLINE_FEATURES = frozenset(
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


@dataclass
class FeatureNoveltyHypothesisProvider:
    """Dependency-free, low-confidence phrase-boundary candidate provider.

    The provider detects abrupt changes in a sequence of already-computed,
    normalized audio features. It does not infer motif/pattern identity, and it
    does not claim that novelty is a phrase boundary. Every result remains a
    pending OfflineHypothesis for operator review.
    """

    provider_id: str = "feature-novelty-heuristic-v1"
    window_size: int = 4
    novelty_threshold: float = 0.24
    minimum_interval_beats: float = 8.0
    minimum_interval_seconds: float = 8.0
    beats_per_bar: int = 4
    maximum_confidence: float = 0.68

    def _validate_configuration(self) -> None:
        _identifier(self.provider_id, "Offline analysis provider ID")
        if (
            isinstance(self.window_size, bool)
            or not isinstance(self.window_size, int)
            or not 2 <= self.window_size <= 16
        ):
            raise ValueError("Offline feature window_size must be 2–16.")
        _finite_number(
            self.novelty_threshold,
            "Offline novelty threshold",
            0.01,
            1.0,
        )
        _finite_number(
            self.minimum_interval_beats,
            "Minimum interval in beats",
            0.0,
            1024.0,
        )
        _finite_number(
            self.minimum_interval_seconds,
            "Minimum interval in seconds",
            0.0,
            86_400.0,
        )
        _finite_number(
            self.maximum_confidence,
            "Maximum hypothesis confidence",
            0.0,
            0.68,
        )
        if (
            isinstance(self.beats_per_bar, bool)
            or not isinstance(self.beats_per_bar, int)
            or not 1 <= self.beats_per_bar <= 16
        ):
            raise ValueError("Offline analysis beats_per_bar must be 1–16.")

    def _normalize_frames(
        self,
        source: object,
    ) -> tuple[str, list[dict[str, Any]]]:
        if not isinstance(source, (list, tuple)):
            raise ValueError("Offline feature analysis expects a sequence of feature frames.")
        if len(source) > OFFLINE_FRAME_LIMIT:
            raise ValueError("Offline feature sequence exceeds its frame limit.")

        frames: list[dict[str, Any]] = []
        clock_domain = ""
        previous_position = -1.0
        for index, raw in enumerate(source):
            if not isinstance(raw, dict):
                raise ValueError(f"Offline feature frame {index} must be an object.")
            features = raw.get("features")
            if not isinstance(features, dict):
                raise ValueError(f"Offline feature frame {index} has no features object.")
            normalized_features: dict[str, float] = {}
            for feature_id, raw_value in features.items():
                if feature_id not in OFFLINE_FEATURES or feature_id not in AUDIO_FEATURE_IDS:
                    raise ValueError(
                        f"Unsupported offline audio feature: {feature_id!r}."
                    )
                normalized_features[feature_id] = _finite_number(
                    raw_value,
                    f"Offline feature {feature_id}",
                    0.0,
                    1.0,
                )
            if len(normalized_features) < 2:
                raise ValueError(
                    f"Offline feature frame {index} needs at least two normalized features."
                )

            if "musical_time" in raw:
                frame_clock = "bar_beat"
                musical_time = raw["musical_time"]
                if not isinstance(musical_time, dict) or set(musical_time) != {"bar", "beat"}:
                    raise ValueError("Offline musical_time needs exactly bar and beat.")
                bar = musical_time["bar"]
                if isinstance(bar, bool) or not isinstance(bar, int) or not 1 <= bar <= 1_000_000:
                    raise ValueError("Offline feature frame bar must be a positive integer.")
                beat = _finite_number(
                    musical_time["beat"],
                    "Offline feature frame beat",
                    1.0,
                    float(self.beats_per_bar),
                )
                position = float((bar - 1) * self.beats_per_bar) + beat
                location: dict[str, Any] = {
                    "clock_domain": "bar_beat",
                    "musical_time": {"bar": bar, "beat": beat},
                }
            elif "performance_time_seconds" in raw:
                frame_clock = "performance_seconds"
                seconds = _finite_number(
                    raw["performance_time_seconds"],
                    "Offline feature frame performance time",
                    0.0,
                    86_400_000.0,
                )
                position = seconds
                location = {
                    "clock_domain": "performance_seconds",
                    "performance_time_seconds": seconds,
                }
            else:
                raise ValueError(
                    "Offline feature frames need musical_time or performance_time_seconds."
                )

            if clock_domain and frame_clock != clock_domain:
                raise ValueError("Offline feature frames must use one consistent clock domain.")
            if position <= previous_position:
                raise ValueError("Offline feature frames must be strictly time ordered.")
            clock_domain = frame_clock
            previous_position = position
            frames.append(
                {
                    **location,
                    "position": position,
                    "features": normalized_features,
                }
            )
        return clock_domain, frames

    def analyze(
        self,
        source: object,
        *,
        provenance: dict[str, Any],
    ) -> list[OfflineHypothesis]:
        self._validate_configuration()
        clock_domain, frames = self._normalize_frames(source)
        if len(frames) < self.window_size + 2:
            return []

        scores: list[float] = [0.0] * len(frames)
        deltas_by_frame: list[dict[str, float]] = [{} for _ in frames]
        for index in range(self.window_size, len(frames)):
            previous = frames[index - self.window_size:index]
            current = frames[index]["features"]
            common = set(current).intersection(
                *(set(frame["features"]) for frame in previous)
            )
            if len(common) < 2:
                continue
            deltas: dict[str, float] = {}
            for feature_id in common:
                baseline = sum(
                    frame["features"][feature_id]
                    for frame in previous
                ) / self.window_size
                deltas[feature_id] = abs(current[feature_id] - baseline)
            novelty = sum(deltas.values()) / len(deltas)
            scores[index] = novelty
            deltas_by_frame[index] = deltas

        analysis_id = _identifier(
            provenance.get("analysis_id", "offline-analysis"),
            "Offline analysis ID",
        )
        minimum_interval = (
            self.minimum_interval_beats
            if clock_domain == "bar_beat"
            else self.minimum_interval_seconds
        )
        hypotheses: list[OfflineHypothesis] = []
        last_position = -1.0
        for index in range(self.window_size, len(frames) - 1):
            score = scores[index]
            if score < self.novelty_threshold:
                continue
            if score < scores[index - 1] or score <= scores[index + 1]:
                continue
            frame = frames[index]
            position = float(frame["position"])
            if last_position >= 0.0 and position - last_position < minimum_interval:
                continue

            identity_material = (
                f"{self.provider_id}|{analysis_id}|{clock_domain}|"
                f"{position:.6f}|{self.window_size}|"
                f"{self.novelty_threshold:.6f}|"
                f"{minimum_interval:.6f}|{self.beats_per_bar}|"
                f"{self.maximum_confidence:.6f}"
            ).encode("utf-8")
            identity = hashlib.sha256(identity_material).hexdigest()[:16]
            confidence = min(
                self.maximum_confidence,
                0.28 + score * 0.45,
            )
            evidence_deltas = {
                key: round(value, 4)
                for key, value in sorted(deltas_by_frame[index].items())
            }
            payload: dict[str, Any] = {
                "phrase_id": f"candidate-phrase-{identity}",
                "label": "Unreviewed audio-feature change candidate",
                "candidate_kind": "phrase_boundary",
            }
            musical_time = dict(frame.get("musical_time", {}))
            performance_time_seconds = (
                float(frame["performance_time_seconds"])
                if clock_domain == "performance_seconds"
                else None
            )

            hypotheses.append(
                OfflineHypothesis(
                    hypothesis_id=f"feature-novelty-{identity}",
                    event_kind="phrase_enter",
                    payload=payload,
                    confidence=confidence,
                    evidence={
                        "novelty_score": round(score, 4),
                        "feature_deltas": evidence_deltas,
                        "baseline_window_frames": self.window_size,
                        "minimum_interval": minimum_interval,
                    },
                    provenance={
                        "provider_id": self.provider_id,
                        "algorithm": "weighted-mean-feature-delta-v1",
                        "analysis_id": analysis_id,
                        "semantic_limit": (
                            "Feature novelty is not proof of a phrase boundary "
                            "and cannot identify a motif, pattern or section."
                        ),
                    },
                    status="pending",
                    clock_domain=clock_domain,
                    musical_time=musical_time,
                    performance_time_seconds=performance_time_seconds,
                )
            )
            last_position = position

        return hypotheses
