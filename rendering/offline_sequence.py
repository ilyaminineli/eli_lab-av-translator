from __future__ import annotations

import hashlib
import json
import os
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from core.offline_render import FrameEvaluation, OfflineRenderContract, canonical_json

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class OfflineFrameRenderer(Protocol):
    """One-frame renderer; implementation must own its offline render context."""

    def render_frame(self, evaluation: FrameEvaluation) -> np.ndarray:
        """Return one RGBA8 image matching the evaluation resolution."""


@dataclass(frozen=True, slots=True)
class OfflineSequenceResult:
    output_dir: Path
    completed_frames: int
    total_frames: int
    cancelled: bool
    manifest_sha256: str

    @property
    def complete(self) -> bool:
        return not self.cancelled and self.completed_frames == self.total_frames


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    checksum = zlib.crc32(kind + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", checksum)


def encode_png_rgba8(pixels: np.ndarray, width: int, height: int) -> bytes:
    """Encode one RGBA8 array as a PNG without depending on a windowing context."""
    if not isinstance(pixels, np.ndarray):
        raise ValueError("Renderer output must be a NumPy array.")
    if pixels.dtype != np.uint8:
        raise ValueError("Renderer output must use uint8 RGBA channels.")
    if pixels.shape != (height, width, 4):
        raise ValueError(
            f"Renderer output shape must be {(height, width, 4)}, got {pixels.shape}."
        )
    contiguous = np.ascontiguousarray(pixels)
    raw = b"".join(
        b"\x00" + contiguous[row].tobytes(order="C") for row in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        _PNG_SIGNATURE
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=6))
        + _png_chunk(b"IEND", b"")
    )


def _atomic_write(path: Path, payload: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    try:
        with temporary.open("wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _file_digest(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size_bytes = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            size_bytes += len(chunk)
    return digest.hexdigest(), size_bytes


def _file_sha256(path: Path) -> str:
    return _file_digest(path)[0]


def _verify_asset_entry(asset) -> None:
    if asset.provenance != "external":
        return
    source = Path(asset.path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(source)
    digest, size_bytes = _file_digest(source)
    if digest != asset.sha256 or size_bytes != asset.size_bytes:
        raise ValueError(
            f"Asset content no longer matches its manifest: {asset.asset_id}"
        )


def _frame_name(frame_index: int) -> str:
    return f"frame_{frame_index:06d}.png"


def _frame_name_is_expected(name: str, contract: OfflineRenderContract) -> bool:
    if not name.startswith("frame_") or not name.endswith(".png"):
        return False
    try:
        frame_index = int(name[6:-4])
    except ValueError:
        return False
    return (
        name == _frame_name(frame_index)
        and contract.start_frame <= frame_index < contract.start_frame + contract.frame_count
    )


def render_image_sequence(
    contract: OfflineRenderContract,
    renderer: OfflineFrameRenderer,
    output_dir: str | Path,
    *,
    resume: bool = False,
    cancel_check: Callable[[], bool] | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> OfflineSequenceResult:
    """Render and atomically persist a bounded-memory PNG sequence.

    The caller constructs and closes the renderer in its dedicated context owner
    thread. This function never creates, borrows or makes a GL context current.
    """
    if contract.output_profile not in {"png-rgba8", "png-rgba8-srgb"}:
        raise ValueError(
            "PNG image sequences require output profile 'png-rgba8' or "
            "'png-rgba8-srgb'."
        )
    for asset in contract.assets:
        _verify_asset_entry(asset)

    destination = Path(output_dir).expanduser().resolve()
    destination.mkdir(parents=True, exist_ok=True)
    manifest_path = destination / "render_manifest.json"
    checksum_path = destination / "frame_checksums.json"
    manifest_json = contract.manifest_json()

    if manifest_path.exists():
        if not resume:
            raise FileExistsError(
                "Render output already has a manifest; use resume to verify it."
            )
        if manifest_path.read_text(encoding="utf-8") != manifest_json + "\n":
            raise ValueError("Existing output manifest does not match this render contract.")
        if not checksum_path.is_file():
            raise ValueError("Existing render is missing its frame checksum ledger.")
        try:
            ledger = json.loads(checksum_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Frame checksum ledger is unreadable: {exc}") from exc
        if not isinstance(ledger, dict) or ledger.get("schema_version") != 1:
            raise ValueError("Frame checksum ledger has an unsupported or invalid schema.")
        if ledger.get("manifest_sha256") != contract.manifest_sha256:
            raise ValueError("Frame checksum ledger belongs to a different render manifest.")
        checksums = ledger.get("frames")
        if not isinstance(checksums, dict):
            raise ValueError("Frame checksum ledger must contain a frames object.")
        unexpected_entries = [
            name for name in checksums if not _frame_name_is_expected(name, contract)
        ]
        if unexpected_entries:
            raise ValueError("Frame checksum ledger contains frames outside this render range.")
    else:
        existing_entries = list(destination.iterdir())
        if existing_entries:
            raise ValueError("Render output directory is not empty and has no manifest.")
        checksums: dict[str, str] = {}
        _atomic_write(manifest_path, (manifest_json + "\n").encode("utf-8"))
        _write_checksum_ledger(checksum_path, contract, checksums)

    extra_frames = [
        item.name
        for item in destination.glob("frame_*.png")
        if not _frame_name_is_expected(item.name, contract)
    ]
    if extra_frames:
        raise ValueError("Render directory contains unexpected frame files.")

    completed: set[str] = set()
    for name, expected_digest in checksums.items():
        if (
            not isinstance(expected_digest, str)
            or len(expected_digest) != 64
            or any(character not in "0123456789abcdef" for character in expected_digest)
        ):
            raise ValueError(f"Invalid checksum recorded for {name}.")
        frame_path = destination / name
        if frame_path.exists():
            if _file_sha256(frame_path) != expected_digest:
                raise ValueError(f"Existing frame failed checksum verification: {name}")
            completed.add(name)

    total_frames = contract.frame_count
    if progress_callback is not None:
        progress_callback(len(completed), total_frames)

    cancelled = False
    for evaluation in contract.iter_frames():
        name = _frame_name(evaluation.frame_index)
        if name in completed:
            continue
        if cancel_check is not None and cancel_check():
            cancelled = True
            break

        pixels = renderer.render_frame(evaluation)
        png_payload = encode_png_rgba8(
            pixels,
            contract.resolution.width,
            contract.resolution.height,
        )
        digest = hashlib.sha256(png_payload).hexdigest()
        recorded_digest = checksums.get(name)
        frame_path = destination / name

        if recorded_digest is not None and digest != recorded_digest:
            raise ValueError(
                f"Rerendered frame differs from its recorded checksum: {name}"
            )
        if frame_path.exists():
            if _file_sha256(frame_path) != digest:
                raise ValueError(
                    f"Unverified existing frame differs from rerendered output: {name}"
                )
        else:
            _atomic_write(frame_path, png_payload)

        checksums[name] = digest
        _write_checksum_ledger(checksum_path, contract, checksums)
        completed.add(name)
        if progress_callback is not None:
            progress_callback(len(completed), total_frames)

    return OfflineSequenceResult(
        output_dir=destination,
        completed_frames=len(completed),
        total_frames=total_frames,
        cancelled=cancelled,
        manifest_sha256=contract.manifest_sha256,
    )


def _write_checksum_ledger(
    path: Path,
    contract: OfflineRenderContract,
    checksums: dict[str, str],
) -> None:
    ledger = {
        "schema_version": 1,
        "manifest_sha256": contract.manifest_sha256,
        "frames": dict(sorted(checksums.items())),
    }
    _atomic_write(path, (canonical_json(ledger) + "\n").encode("utf-8"))
