from __future__ import annotations

import hashlib
import os
import wave
from pathlib import Path
from typing import Any

import numpy as np

MAX_WAV_BYTES = 256 * 1024 * 1024
MAX_FEATURE_FRAMES = 20_000
MAX_CHANNELS = 8
MAX_SAMPLE_RATE = 192_000


class WavFeatureFrameExtractor:
    """Extract normalized, non-semantic feature frames from local PCM WAV audio.

    Audio is decoded in overlapping batches. The output is suitable for the
    FeatureNoveltyHypothesisProvider and remains on the performance-seconds
    clock until a structured musical alignment is supplied.
    """

    def __init__(
        self,
        *,
        frame_size: int = 4096,
        hop_size: int = 2048,
        batch_size: int = 128,
    ) -> None:
        for value, label, low, high in (
            (frame_size, "frame_size", 256, 65536),
            (hop_size, "hop_size", 64, 65536),
            (batch_size, "batch_size", 1, 1024),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not low <= value <= high
            ):
                raise ValueError(f"WAV extractor {label} must be {low}–{high}.")
        if hop_size > frame_size:
            raise ValueError("WAV extractor hop_size cannot exceed frame_size.")
        if frame_size * batch_size > 8_388_608:
            raise ValueError(
                "WAV extractor frame_size × batch_size exceeds its bounded workspace."
            )
        self.frame_size = frame_size
        self.hop_size = hop_size
        self.batch_size = batch_size

    @staticmethod
    def _decode_pcm(raw: bytes, sample_width: int, channels: int) -> np.ndarray:
        if sample_width == 1:
            samples = np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
            samples = (samples - 128.0) / 128.0
        elif sample_width == 2:
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
            samples /= 32768.0
        elif sample_width == 3:
            packed = np.frombuffer(raw, dtype=np.uint8)
            if packed.size % 3:
                raise ValueError("24-bit PCM WAV contains an incomplete sample.")
            bytes3 = packed.reshape(-1, 3).astype(np.int32)
            signed = (
                bytes3[:, 0]
                | (bytes3[:, 1] << 8)
                | (bytes3[:, 2] << 16)
            )
            signed = (signed ^ 0x800000) - 0x800000
            samples = signed.astype(np.float32) / 8388608.0
        elif sample_width == 4:
            samples = np.frombuffer(raw, dtype="<i4").astype(np.float32)
            samples /= 2147483648.0
        else:
            raise ValueError(
                "Only 8-, 16-, 24- and 32-bit integer PCM WAV is supported."
            )

        if samples.size == 0 or samples.size % channels:
            raise ValueError("WAV audio contains incomplete interleaved samples.")
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1)
        if not np.all(np.isfinite(samples)):
            raise ValueError("Decoded WAV samples contain non-finite values.")
        return np.clip(samples, -1.0, 1.0).astype(np.float32, copy=False)

    def _extract_batch(
        self,
        batch: np.ndarray,
        *,
        first_frame_index: int,
        sample_rate: int,
        duration_seconds: float,
        window: np.ndarray,
        frequencies: np.ndarray,
        previous_power: np.ndarray | None,
    ) -> tuple[list[dict[str, Any]], np.ndarray]:
        transformed = np.fft.rfft(batch * window[None, :], axis=1)
        power = np.square(np.abs(transformed)).astype(np.float64)
        nyquist = sample_rate / 2.0
        low_mask = (frequencies >= 25.0) & (frequencies < min(250.0, nyquist))
        mid_mask = (frequencies >= 250.0) & (frequencies < min(2000.0, nyquist))
        high_mask = (frequencies >= 2000.0) & (
            frequencies <= min(12000.0, nyquist)
        )
        analysis_mask = low_mask | mid_mask | high_mask
        band_masks = (low_mask, mid_mask, high_mask)

        total_power = np.sum(power[:, analysis_mask], axis=1)
        total_power = np.maximum(total_power, 1e-18)
        band_values = [
            np.sum(power[:, mask], axis=1) / total_power
            if np.any(mask)
            else np.zeros(power.shape[0], dtype=np.float64)
            for mask in band_masks
        ]
        rms = np.sqrt(np.mean(np.square(batch), axis=1))
        peak = np.max(np.abs(batch), axis=1)

        flux = np.zeros(power.shape[0], dtype=np.float64)
        if previous_power is not None:
            flux[0] = np.sum(
                np.maximum(
                    power[0, analysis_mask] - previous_power[analysis_mask],
                    0.0,
                )
            ) / total_power[0]
        if power.shape[0] > 1:
            positive_delta = np.maximum(
                power[1:, analysis_mask] - power[:-1, analysis_mask],
                0.0,
            )
            flux[1:] = np.sum(positive_delta, axis=1) / total_power[1:]

        output: list[dict[str, Any]] = []
        for offset in range(batch.shape[0]):
            frame_index = first_frame_index + offset
            frame_center = (
                frame_index * self.hop_size + self.frame_size / 2.0
            ) / sample_rate
            timestamp = min(duration_seconds, frame_center)
            output.append(
                {
                    "performance_time_seconds": float(timestamp),
                    "features": {
                        "audio.rms": float(np.clip(rms[offset], 0.0, 1.0)),
                        "audio.peak": float(np.clip(peak[offset], 0.0, 1.0)),
                        "audio.low": float(np.clip(band_values[0][offset], 0.0, 1.0)),
                        "audio.mid": float(np.clip(band_values[1][offset], 0.0, 1.0)),
                        "audio.high": float(np.clip(band_values[2][offset], 0.0, 1.0)),
                        "audio.onset": float(np.clip(flux[offset], 0.0, 1.0)),
                    },
                }
            )
        return output, power[-1].copy()

    def extract_file(
        self,
        file_path: str | os.PathLike[str],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        path = Path(file_path)
        if not path.is_file():
            raise ValueError("WAV source must be an existing local file.")
        initial_stat = path.stat()
        file_size = initial_stat.st_size
        if file_size <= 0 or file_size > MAX_WAV_BYTES:
            raise ValueError("WAV file must be between 1 byte and 256 MiB.")

        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        analysis_id = digest.hexdigest()[:16]

        output: list[dict[str, Any]] = []
        try:
            with wave.open(str(path), "rb") as reader:
                channels = reader.getnchannels()
                sample_width = reader.getsampwidth()
                sample_rate = reader.getframerate()
                frame_count = reader.getnframes()
                compression = reader.getcomptype()
                if compression != "NONE":
                    raise ValueError("Compressed WAV audio is not supported.")
                if not 1 <= channels <= MAX_CHANNELS:
                    raise ValueError("WAV channel count must be between 1 and 8.")
                if not 8000 <= sample_rate <= MAX_SAMPLE_RATE:
                    raise ValueError("WAV sample rate must be 8–192 kHz.")
                if frame_count <= 0:
                    raise ValueError("WAV file contains no audio frames.")
                if sample_width not in {1, 2, 3, 4}:
                    raise ValueError(
                        "Only 8-, 16-, 24- and 32-bit integer PCM WAV is supported."
                    )

                expected_bytes = frame_count * channels * sample_width
                if expected_bytes > MAX_WAV_BYTES:
                    raise ValueError("Decoded WAV data exceeds the 256 MiB limit.")

                if frame_count < self.frame_size:
                    expected_feature_frames = 1
                else:
                    expected_feature_frames = (
                        (frame_count - self.frame_size) // self.hop_size
                    ) + 1
                if expected_feature_frames > MAX_FEATURE_FRAMES:
                    raise ValueError(
                        f"WAV produces {expected_feature_frames} feature frames; "
                        f"the current limit is {MAX_FEATURE_FRAMES}. Increase "
                        "hop_size or analyze a shorter excerpt."
                    )

                duration_seconds = frame_count / sample_rate
                bytes_per_frame = channels * sample_width
                window = np.hanning(self.frame_size).astype(np.float32)
                frequencies = np.fft.rfftfreq(
                    self.frame_size,
                    d=1.0 / sample_rate,
                )
                previous_power: np.ndarray | None = None
                first_frame_index = 0
                samples_read = 0

                if frame_count < self.frame_size:
                    raw = reader.readframes(frame_count)
                    actual_frames = len(raw) // bytes_per_frame
                    if (
                        actual_frames != frame_count
                        or len(raw) != frame_count * bytes_per_frame
                    ):
                        raise ValueError(
                            "WAV file ended before its declared sample count."
                        )
                    samples = self._decode_pcm(raw, sample_width, channels)
                    padded = np.pad(
                        samples,
                        (0, self.frame_size - samples.size),
                    )
                    output, _ = self._extract_batch(
                        padded[None, :],
                        first_frame_index=0,
                        sample_rate=sample_rate,
                        duration_seconds=duration_seconds,
                        window=window,
                        frequencies=frequencies,
                        previous_power=None,
                    )
                else:
                    buffer = np.empty(0, dtype=np.float32)
                    while True:
                        remaining_windows = (
                            (frame_count - self.frame_size - first_frame_index * self.hop_size)
                            // self.hop_size
                        ) + 1
                        if remaining_windows <= 0:
                            break
                        batch_count = min(self.batch_size, remaining_windows)
                        required_end = (
                            first_frame_index * self.hop_size
                            + (batch_count - 1) * self.hop_size
                            + self.frame_size
                        )
                        frames_needed = required_end - samples_read
                        if frames_needed > 0:
                            raw = reader.readframes(frames_needed)
                            actual_frames = len(raw) // bytes_per_frame
                            if actual_frames != frames_needed or len(raw) != (
                                actual_frames * bytes_per_frame
                            ):
                                raise ValueError(
                                    "WAV file ended before its declared sample count."
                                )
                            decoded = self._decode_pcm(
                                raw,
                                sample_width,
                                channels,
                            )
                            buffer = (
                                np.concatenate((buffer, decoded))
                                if buffer.size
                                else decoded
                            )
                            samples_read += actual_frames

                        views = np.lib.stride_tricks.sliding_window_view(
                            buffer,
                            self.frame_size,
                        )[:: self.hop_size]
                        batch = np.asarray(
                            views[:batch_count],
                            dtype=np.float32,
                        )
                        if batch.shape[0] != batch_count:
                            raise ValueError(
                                "WAV sample stream could not form the declared feature frames."
                            )
                        batch_output, previous_power = self._extract_batch(
                            batch,
                            first_frame_index=first_frame_index,
                            sample_rate=sample_rate,
                            duration_seconds=duration_seconds,
                            window=window,
                            frequencies=frequencies,
                            previous_power=previous_power,
                        )
                        output.extend(batch_output)
                        first_frame_index += batch_count

                        drop_samples = batch_count * self.hop_size
                        buffer = buffer[drop_samples:]

        except (wave.Error, EOFError) as exc:
            raise ValueError(f"Unable to read PCM WAV file: {exc}") from exc

        if not output:
            raise ValueError("WAV analysis produced no feature frames.")
        final_stat = path.stat()
        if (
            final_stat.st_size != initial_stat.st_size
            or final_stat.st_mtime_ns != initial_stat.st_mtime_ns
        ):
            raise ValueError("WAV source changed during offline analysis.")
        metadata = {
            "analysis_id": analysis_id,
            "file_name": path.name,
            "file_size_bytes": file_size,
            "channels": channels,
            "sample_width_bytes": sample_width,
            "sample_rate_hz": sample_rate,
            "duration_seconds": duration_seconds,
            "frame_size_samples": self.frame_size,
            "hop_size_samples": self.hop_size,
            "batch_size_frames": self.batch_size,
            "feature_frame_count": len(output),
            "analysis_mode": "offline_pcm_wav",
        }
        return output, metadata
