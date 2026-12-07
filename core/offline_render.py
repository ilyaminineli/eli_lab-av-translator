from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

_SHA256_LENGTH = 64
_MAX_SEED = 2**64 - 1


def _required_text(value: object, label: str, *, max_length: int = 256) -> str:
    result = str(value or "").strip()
    if not result:
        raise ValueError(f"{label} cannot be empty.")
    if len(result) > max_length:
        raise ValueError(f"{label} must be at most {max_length} characters.")
    return result


def _sha256_text(value: object, label: str) -> str:
    result = str(value or "").strip().lower()
    if len(result) != _SHA256_LENGTH or any(
        character not in "0123456789abcdef" for character in result
    ):
        raise ValueError(f"{label} must be a 64-character SHA-256 hex digest.")
    return result


def canonical_json(value: Any) -> str:
    """Serialize JSON-compatible project data in a stable, hashable form."""
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Value is not canonical JSON data: {exc}") from exc


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class FrameRate:
    """A reduced rational frame rate; never store render timing as float FPS."""

    numerator: int = 30
    denominator: int = 1

    def __post_init__(self) -> None:
        if (
            isinstance(self.numerator, bool)
            or isinstance(self.denominator, bool)
            or not isinstance(self.numerator, int)
            or not isinstance(self.denominator, int)
        ):
            raise ValueError("Frame-rate numerator and denominator must be integers.")
        if self.numerator <= 0 or self.denominator <= 0:
            raise ValueError("Frame rate must be a positive rational number.")
        reduced = Fraction(int(self.numerator), int(self.denominator))
        object.__setattr__(self, "numerator", reduced.numerator)
        object.__setattr__(self, "denominator", reduced.denominator)

    @property
    def value(self) -> Fraction:
        return Fraction(self.numerator, self.denominator)

    @property
    def frame_duration(self) -> Fraction:
        return Fraction(self.denominator, self.numerator)

    def time_at(self, frame_index: int) -> Fraction:
        if isinstance(frame_index, bool) or not isinstance(frame_index, int):
            raise ValueError("Frame index must be an integer.")
        if frame_index < 0:
            raise ValueError("Frame index cannot be negative.")
        return Fraction(int(frame_index) * self.denominator, self.numerator)

    def to_dict(self) -> dict[str, int]:
        return {"numerator": self.numerator, "denominator": self.denominator}


@dataclass(frozen=True, slots=True)
class RenderResolution:
    width: int
    height: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.width, bool)
            or isinstance(self.height, bool)
            or not isinstance(self.width, int)
            or not isinstance(self.height, int)
        ):
            raise ValueError("Render dimensions must be positive integers.")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Render dimensions must be positive integers.")
        object.__setattr__(self, "width", int(self.width))
        object.__setattr__(self, "height", int(self.height))

    def to_dict(self) -> dict[str, int]:
        return {"width": self.width, "height": self.height}


@dataclass(frozen=True, slots=True)
class AssetManifestEntry:
    """Content identity and provenance for one render dependency."""

    asset_id: str
    asset_kind: str
    provenance: str
    sha256: str
    size_bytes: int
    path: str | None = None
    generator_id: str | None = None
    generator_version: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "asset_id", _required_text(self.asset_id, "Asset ID"))
        object.__setattr__(self, "asset_kind", _required_text(self.asset_kind, "Asset kind"))
        if self.provenance not in {"external", "generated"}:
            raise ValueError("Asset provenance must be 'external' or 'generated'.")
        object.__setattr__(self, "sha256", _sha256_text(self.sha256, "Asset SHA-256"))
        if isinstance(self.size_bytes, bool) or not isinstance(self.size_bytes, int):
            raise ValueError("Asset size must be a non-negative integer.")
        if self.size_bytes < 0:
            raise ValueError("Asset size must be a non-negative integer.")
        object.__setattr__(self, "size_bytes", int(self.size_bytes))
        if self.provenance == "external":
            object.__setattr__(
                self,
                "path",
                _required_text(self.path, "External asset path", max_length=4096),
            )
            if self.generator_id or self.generator_version:
                raise ValueError("External assets cannot declare generator provenance.")
        else:
            object.__setattr__(
                self, "generator_id", _required_text(self.generator_id, "Generator ID")
            )
            object.__setattr__(
                self,
                "generator_version",
                _required_text(self.generator_version, "Generator version"),
            )

    @classmethod
    def from_file(
        cls,
        asset_id: str,
        asset_kind: str,
        path: str | Path,
    ) -> AssetManifestEntry:
        source = Path(path).expanduser().resolve(strict=True)
        if not source.is_file():
            raise FileNotFoundError(source)
        digest = hashlib.sha256()
        size_bytes = 0
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size_bytes += len(chunk)
        return cls(
            asset_id=asset_id,
            asset_kind=asset_kind,
            provenance="external",
            sha256=digest.hexdigest(),
            size_bytes=size_bytes,
            path=str(source),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "asset_kind": self.asset_kind,
            "provenance": self.provenance,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "path": self.path,
            "generator_id": self.generator_id,
            "generator_version": self.generator_version,
        }


@dataclass(frozen=True, slots=True)
class FrameEvaluation:
    """All authoritative inputs needed to evaluate one offline frame."""

    frame_index: int
    frame_rate: FrameRate
    resolution: RenderResolution
    seed: int
    project_revision: str
    project_sha256: str
    output_profile: str
    assets: tuple[AssetManifestEntry, ...]
    generator_versions: tuple[tuple[str, str], ...]
    manifest_sha256: str

    @property
    def project_time(self) -> Fraction:
        return self.frame_rate.time_at(self.frame_index)

    @property
    def time_seconds(self) -> float:
        """Convert to float only at the renderer boundary."""
        return float(self.project_time)

    @property
    def frame_seed(self) -> int:
        payload = f"{self.seed}:{self.frame_index}".encode("ascii")
        return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


@dataclass(frozen=True, slots=True)
class OfflineRenderContract:
    """Immutable, serializable inputs for a deterministic frame sequence."""

    project_revision: str
    project_sha256: str
    frame_rate: FrameRate
    frame_count: int
    resolution: RenderResolution
    output_profile: str
    seed: int
    assets: tuple[AssetManifestEntry, ...] = ()
    generator_versions: tuple[tuple[str, str], ...] | Mapping[str, str] = ()
    start_frame: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "project_revision",
            _required_text(self.project_revision, "Project revision"),
        )
        object.__setattr__(
            self,
            "project_sha256",
            _sha256_text(self.project_sha256, "Project SHA-256"),
        )
        object.__setattr__(
            self, "output_profile", _required_text(self.output_profile, "Output profile")
        )
        for name, value in (
            ("frame_count", self.frame_count),
            ("start_frame", self.start_frame),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(
                    f"{name.replace('_', ' ').capitalize()} must be an integer."
                )
        if self.frame_count <= 0:
            raise ValueError("Frame count must be positive.")
        if self.start_frame < 0:
            raise ValueError("Start frame cannot be negative.")
        if (
            isinstance(self.seed, bool)
            or not isinstance(self.seed, int)
            or not 0 <= self.seed <= _MAX_SEED
        ):
            raise ValueError("Render seed must be an unsigned 64-bit integer.")

        assets = tuple(self.assets)
        if any(not isinstance(item, AssetManifestEntry) for item in assets):
            raise ValueError("Asset manifest entries must be AssetManifestEntry records.")
        asset_ids = [item.asset_id for item in assets]
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("Asset manifest contains duplicate asset IDs.")
        object.__setattr__(
            self, "assets", tuple(sorted(assets, key=lambda item: item.asset_id))
        )

        raw_versions = self.generator_versions
        version_items = (
            raw_versions.items() if isinstance(raw_versions, Mapping) else raw_versions
        )
        normalized_versions: list[tuple[str, str]] = []
        seen_generators: set[str] = set()
        for generator_id, version in version_items:
            key = _required_text(generator_id, "Generator ID")
            value = _required_text(version, f"Generator version for {key}")
            if key in seen_generators:
                raise ValueError(f"Duplicate generator version entry: {key}")
            seen_generators.add(key)
            normalized_versions.append((key, value))
        object.__setattr__(
            self, "generator_versions", tuple(sorted(normalized_versions))
        )

    def frame_evaluation(self, frame_index: int) -> FrameEvaluation:
        if (
            isinstance(frame_index, bool)
            or not isinstance(frame_index, int)
            or frame_index < self.start_frame
            or frame_index >= self.start_frame + self.frame_count
        ):
            raise ValueError("Frame index is outside this render contract.")
        return FrameEvaluation(
            frame_index=frame_index,
            frame_rate=self.frame_rate,
            resolution=self.resolution,
            seed=self.seed,
            project_revision=self.project_revision,
            project_sha256=self.project_sha256,
            output_profile=self.output_profile,
            assets=self.assets,
            generator_versions=self.generator_versions,
            manifest_sha256=self.manifest_sha256,
        )

    def iter_frames(self) -> Iterator[FrameEvaluation]:
        for frame_index in range(self.start_frame, self.start_frame + self.frame_count):
            yield self.frame_evaluation(frame_index)

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "project_revision": self.project_revision,
            "project_sha256": self.project_sha256,
            "frame_rate": self.frame_rate.to_dict(),
            "start_frame": self.start_frame,
            "frame_count": self.frame_count,
            "resolution": self.resolution.to_dict(),
            "output_profile": self.output_profile,
            "seed": self.seed,
            "assets": [item.to_dict() for item in self.assets],
            "generator_versions": [
                {"generator_id": key, "version": version}
                for key, version in self.generator_versions
            ],
        }

    def manifest_json(self) -> str:
        return canonical_json(self.to_manifest_dict())

    @property
    def manifest_sha256(self) -> str:
        return hashlib.sha256(self.manifest_json().encode("utf-8")).hexdigest()
