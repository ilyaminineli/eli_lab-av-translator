from __future__ import annotations

import json
import struct
import zlib

import numpy as np
import pytest

from core.offline_render import (
    AssetManifestEntry,
    FrameRate,
    OfflineRenderContract,
    RenderResolution,
)
from rendering.offline_sequence import render_image_sequence


class _DeterministicRenderer:
    def __init__(self) -> None:
        self.rendered: list[int] = []

    def render_frame(self, evaluation):
        self.rendered.append(evaluation.frame_index)
        frame = np.zeros(
            (evaluation.resolution.height, evaluation.resolution.width, 4),
            dtype=np.uint8,
        )
        frame[:, :, 0] = evaluation.frame_index % 255
        frame[:, :, 1] = evaluation.frame_seed & 0xFF
        frame[:, :, 2] = int(evaluation.project_time * 100) % 255
        frame[:, :, 3] = 255
        return frame


def _contract(**overrides) -> OfflineRenderContract:
    values = {
        "project_revision": "revision-17",
        "project_sha256": "a" * 64,
        "frame_rate": FrameRate(30, 1),
        "frame_count": 3,
        "resolution": RenderResolution(8, 4),
        "output_profile": "png-rgba8-srgb",
        "seed": 731,
    }
    values.update(overrides)
    return OfflineRenderContract(**values)


def test_image_sequence_writes_png_frames_and_verified_manifest(tmp_path) -> None:
    renderer = _DeterministicRenderer()
    progress: list[tuple[int, int]] = []

    result = render_image_sequence(
        _contract(),
        renderer,
        tmp_path / "sequence",
        progress_callback=lambda done, total: progress.append((done, total)),
    )

    assert result.complete
    assert result.completed_frames == 3
    assert renderer.rendered == [0, 1, 2]
    png = (result.output_dir / "frame_000000.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    offset = 8
    image_data = bytearray()
    image_size = None
    while offset < len(png):
        chunk_size = struct.unpack(">I", png[offset : offset + 4])[0]
        chunk_kind = png[offset + 4 : offset + 8]
        chunk_data = png[offset + 8 : offset + 8 + chunk_size]
        if chunk_kind == b"IHDR":
            image_size = struct.unpack(">II", chunk_data[:8])
        elif chunk_kind == b"IDAT":
            image_data.extend(chunk_data)
        offset += chunk_size + 12
    decoded = zlib.decompress(bytes(image_data))
    assert image_size == (8, 4)
    assert len(decoded) == 4 * (1 + 8 * 4)
    assert decoded[0] == 0
    first_pixel = decoded[1:5]
    expected_seed = _contract().frame_evaluation(0).frame_seed & 0xFF
    assert first_pixel == bytes((0, expected_seed, 0, 255))
    manifest = json.loads((result.output_dir / "render_manifest.json").read_text())
    ledger = json.loads((result.output_dir / "frame_checksums.json").read_text())
    assert manifest["frame_rate"] == {"numerator": 30, "denominator": 1}
    assert ledger["manifest_sha256"] == result.manifest_sha256
    assert len(ledger["frames"]) == 3
    assert progress[0] == (0, 3)
    assert progress[-1] == (3, 3)


def test_resume_skips_only_frames_that_match_the_manifest_and_checksums(tmp_path) -> None:
    output = tmp_path / "sequence"
    first_renderer = _DeterministicRenderer()
    render_image_sequence(_contract(), first_renderer, output)

    second_renderer = _DeterministicRenderer()
    resumed = render_image_sequence(_contract(), second_renderer, output, resume=True)

    assert resumed.complete
    assert resumed.completed_frames == 3
    assert second_renderer.rendered == []


def test_resume_rejects_changed_manifest_and_corrupted_frame(tmp_path) -> None:
    output = tmp_path / "sequence"
    render_image_sequence(_contract(), _DeterministicRenderer(), output)

    with pytest.raises(ValueError, match="manifest does not match"):
        render_image_sequence(
            _contract(seed=732), _DeterministicRenderer(), output, resume=True
        )

    frame = output / "frame_000001.png"
    frame.write_bytes(frame.read_bytes() + b"corrupt")
    with pytest.raises(ValueError, match="checksum verification"):
        render_image_sequence(_contract(), _DeterministicRenderer(), output, resume=True)


def test_cancellation_preserves_completed_frames_and_resume_finishes(tmp_path) -> None:
    output = tmp_path / "sequence"
    checks = 0

    def cancel_after_one_frame() -> bool:
        nonlocal checks
        checks += 1
        return checks > 1

    cancelled = render_image_sequence(
        _contract(),
        _DeterministicRenderer(),
        output,
        cancel_check=cancel_after_one_frame,
    )
    assert cancelled.cancelled
    assert cancelled.completed_frames == 1

    resumed = render_image_sequence(
        _contract(), _DeterministicRenderer(), output, resume=True
    )
    assert resumed.complete
    assert resumed.completed_frames == 3


def test_renderer_output_must_match_contract_rgba8_dimensions(tmp_path) -> None:
    class InvalidRenderer:
        def render_frame(self, evaluation):
            return np.zeros((2, 2, 3), dtype=np.uint8)

    with pytest.raises(ValueError, match="Renderer output shape"):
        render_image_sequence(_contract(), InvalidRenderer(), tmp_path / "bad")


def test_sequence_refuses_missing_or_changed_external_assets(tmp_path) -> None:
    media = tmp_path / "source.bin"
    media.write_bytes(b"original media")
    asset = AssetManifestEntry.from_file("source-media", "video", media)
    contract = _contract(assets=(asset,))
    media.write_bytes(b"relinked or changed media")

    with pytest.raises(ValueError, match="no longer matches"):
        render_image_sequence(
            contract, _DeterministicRenderer(), tmp_path / "sequence"
        )
    assert not (tmp_path / "sequence" / "render_manifest.json").exists()


def test_resume_recreates_a_missing_frame_and_verifies_its_expected_checksum(
    tmp_path,
) -> None:
    output = tmp_path / "sequence"
    render_image_sequence(_contract(), _DeterministicRenderer(), output)
    (output / "frame_000001.png").unlink()

    renderer = _DeterministicRenderer()
    resumed = render_image_sequence(_contract(), renderer, output, resume=True)

    assert resumed.complete
    assert renderer.rendered == [1]
    assert (output / "frame_000001.png").is_file()


def test_sequence_rejects_output_profile_that_is_not_png_rgba8(tmp_path) -> None:
    contract = _contract(output_profile="mp4-h264")
    with pytest.raises(ValueError, match="PNG image sequences currently support only"):
        render_image_sequence(
            contract,
            _DeterministicRenderer(),
            tmp_path / "wrong-profile",
        )
    assert not (tmp_path / "wrong-profile" / "render_manifest.json").exists()
