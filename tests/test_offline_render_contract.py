from __future__ import annotations

import hashlib

import pytest

from core.offline_render import (
    AssetManifestEntry,
    FrameRate,
    OfflineRenderContract,
    RenderResolution,
    canonical_sha256,
)


def _contract(**overrides) -> OfflineRenderContract:
    values = {
        "project_revision": "revision-17",
        "project_sha256": "a" * 64,
        "frame_rate": FrameRate(30, 1),
        "frame_count": 3,
        "resolution": RenderResolution(640, 360),
        "output_profile": "png-rgba8-srgb",
        "seed": 731,
    }
    values.update(overrides)
    return OfflineRenderContract(**values)


def test_rational_frame_rate_keeps_exact_project_time() -> None:
    rate = FrameRate(60_000, 2_002)

    assert rate == FrameRate(30_000, 1_001)
    assert rate.time_at(0).numerator == 0
    assert rate.time_at(30).numerator == 1001
    assert rate.time_at(30).denominator == 1000
    assert rate.frame_duration.numerator == 1001
    assert rate.frame_duration.denominator == 30_000


def test_render_contract_yields_exact_indexed_frame_evaluations() -> None:
    contract = _contract(frame_rate=FrameRate(24, 1), start_frame=10, frame_count=2)

    frames = list(contract.iter_frames())

    assert [frame.frame_index for frame in frames] == [10, 11]
    assert [frame.project_time for frame in frames] == [
        FrameRate(24, 1).time_at(10),
        FrameRate(24, 1).time_at(11),
    ]
    with pytest.raises(ValueError, match="outside this render contract"):
        contract.frame_evaluation(12)


def test_frame_seed_is_stable_and_independent_of_evaluation_order() -> None:
    contract = _contract(frame_count=5)
    sequential = {frame.frame_index: frame.frame_seed for frame in contract.iter_frames()}
    reverse = {
        index: contract.frame_evaluation(index).frame_seed
        for index in reversed(range(5))
    }

    assert sequential == reverse
    assert len(set(sequential.values())) == 5


def test_manifest_is_canonical_and_sorts_assets_and_generator_versions() -> None:
    asset_a = AssetManifestEntry(
        asset_id="source-a",
        asset_kind="video",
        provenance="external",
        sha256="b" * 64,
        size_bytes=20,
        path="media/a.mp4",
    )
    asset_b = AssetManifestEntry(
        asset_id="source-b",
        asset_kind="generated_image",
        provenance="generated",
        sha256="c" * 64,
        size_bytes=30,
        generator_id="geometry",
        generator_version="2.1",
    )
    first = _contract(
        assets=(asset_b, asset_a),
        generator_versions={"waveform": "3", "geometry": "2"},
    )
    second = _contract(
        assets=(asset_a, asset_b),
        generator_versions={"geometry": "2", "waveform": "3"},
    )

    assert first.manifest_json() == second.manifest_json()
    assert first.manifest_sha256 == second.manifest_sha256
    assert [item[0] for item in first.generator_versions] == ["geometry", "waveform"]
    assert first.frame_evaluation(0).manifest_sha256 == first.manifest_sha256
    assert first.frame_evaluation(0).assets == first.assets
    assert first.frame_evaluation(0).generator_versions == first.generator_versions


def test_external_asset_manifest_hashes_file_contents(tmp_path) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"offline-render-asset")

    entry = AssetManifestEntry.from_file("source-1", "binary", source)

    assert entry.sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
    assert entry.size_bytes == len(source.read_bytes())
    assert entry.path == str(source.resolve())
    source.write_bytes(b"changed")
    changed = AssetManifestEntry.from_file("source-1", "binary", source)
    assert changed.sha256 != entry.sha256


def test_contract_rejects_missing_identity_duplicate_assets_and_invalid_seed() -> None:
    asset = AssetManifestEntry(
        asset_id="same",
        asset_kind="image",
        provenance="external",
        sha256="d" * 64,
        size_bytes=10,
        path="image.png",
    )
    with pytest.raises(ValueError, match="duplicate asset IDs"):
        _contract(assets=(asset, asset))
    with pytest.raises(ValueError, match="unsigned 64-bit"):
        _contract(seed=-1)
    with pytest.raises(ValueError, match="SHA-256"):
        _contract(project_sha256="not-a-hash")
    with pytest.raises(ValueError, match="Generator ID"):
        AssetManifestEntry(
            asset_id="missing-provenance",
            asset_kind="image",
            provenance="generated",
            sha256="e" * 64,
            size_bytes=4,
        )


def test_canonical_project_hash_rejects_non_json_nan_values() -> None:
    with pytest.raises(ValueError, match="canonical JSON"):
        canonical_sha256({"invalid": float("nan")})
