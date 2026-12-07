from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

MAX_SIGNAL_SAMPLES = 65_536
MAX_SIGNAL_POINTS = 2_048
MAX_SPECTRAL_BINS = 256
MAX_SPECTROGRAM_COLUMNS = 256


def _mono(samples: np.ndarray, *, maximum: int = MAX_SIGNAL_SAMPLES) -> np.ndarray:
    values = np.asarray(samples, dtype=np.float32)
    if values.ndim == 2:
        if values.shape[1] == 0:
            return np.zeros(0, dtype=np.float32)
        values = np.mean(values, axis=1, dtype=np.float32)
    if values.ndim != 1:
        raise ValueError("Signal samples must be a one- or two-dimensional array.")
    if values.size > maximum:
        raise ValueError(f"Signal windows are limited to {maximum} samples.")
    values = np.nan_to_num(values, copy=True, nan=0.0, posinf=0.0, neginf=0.0)
    return np.ascontiguousarray(np.clip(values, -1.0, 1.0), dtype=np.float32)


@dataclass(frozen=True)
class SignalSpectrum:
    """Measured window spectrum; values are relative magnitudes, not musical labels."""

    sample_rate_hz: int
    window_samples: int
    frequencies_hz: tuple[float, ...]
    magnitudes: tuple[float, ...]

    def __post_init__(self) -> None:
        if self.sample_rate_hz < 1 or self.window_samples < 1:
            raise ValueError("Spectrum sample rate and window size must be positive.")
        if len(self.frequencies_hz) != len(self.magnitudes):
            raise ValueError("Spectrum frequencies and magnitudes must have equal lengths.")
        if len(self.magnitudes) > MAX_SPECTRAL_BINS:
            raise ValueError(f"Spectrum output is limited to {MAX_SPECTRAL_BINS} bins.")
        if any(
            not math.isfinite(float(value)) or float(value) < 0.0
            for value in self.magnitudes
        ):
            raise ValueError("Spectrum magnitudes must be finite and non-negative.")
        if any(
            not math.isfinite(float(value)) or float(value) < 0.0
            for value in self.frequencies_hz
        ):
            raise ValueError("Spectrum frequencies must be finite and non-negative.")


def waveform_points(
    samples: np.ndarray,
    *,
    max_points: int = 1_024,
) -> np.ndarray:
    """Return bounded normalized XY waveform points from an amplitude window."""
    data = _mono(samples)
    count = max(2, min(MAX_SIGNAL_POINTS, int(max_points)))
    if data.size == 0:
        return np.zeros((0, 2), dtype=np.float32)
    if data.size > count:
        blocks = np.array_split(data, count)
        amplitudes = np.asarray([float(np.mean(block)) for block in blocks], dtype=np.float32)
    else:
        amplitudes = data.copy()
    x = np.linspace(0.0, 1.0, amplitudes.size, dtype=np.float32)
    y = 0.5 - amplitudes * 0.5
    return np.ascontiguousarray(np.column_stack((x, y)), dtype=np.float32)


def phase_geometry(
    samples: np.ndarray,
    *,
    lag_samples: int = 1,
    max_points: int = 1_024,
) -> np.ndarray:
    """Build a phase-plot point cloud from delayed samples of one signal channel."""
    data = _mono(samples)
    lag = max(1, min(MAX_SIGNAL_SAMPLES - 1, int(lag_samples)))
    if data.size <= lag:
        return np.zeros((0, 2), dtype=np.float32)
    x_values = data[:-lag]
    y_values = data[lag:]
    count = max(2, min(MAX_SIGNAL_POINTS, int(max_points)))
    if x_values.size > count:
        indices = np.linspace(0, x_values.size - 1, count, dtype=np.int64)
        x_values = x_values[indices]
        y_values = y_values[indices]
    return np.ascontiguousarray(
        np.column_stack((0.5 + x_values * 0.5, 0.5 - y_values * 0.5)),
        dtype=np.float32,
    )


def spectral_magnitudes(
    samples: np.ndarray,
    sample_rate_hz: int,
    *,
    bins: int = 128,
    minimum_frequency_hz: float = 20.0,
) -> SignalSpectrum:
    """Return log-spaced spectral magnitudes for one measured signal window.

    The magnitude values are window-normalized amplitudes. The output does not
    classify notes, motifs, sections, beats, or musical form.
    """
    data = _mono(samples)
    rate = max(1, int(sample_rate_hz))
    count = max(1, min(MAX_SPECTRAL_BINS, int(bins)))
    nyquist = rate / 2.0
    if data.size < 2 or nyquist <= 0.0:
        return SignalSpectrum(rate, int(data.size), (), ())
    window = np.hanning(data.size).astype(np.float32)
    weighted = data * window
    spectrum = np.abs(np.fft.rfft(weighted)).astype(np.float64)
    normalization = max(1.0, float(np.sum(window)) / 2.0)
    spectrum /= normalization
    frequencies = np.fft.rfftfreq(data.size, d=1.0 / rate)
    low = max(0.0, min(float(minimum_frequency_hz), nyquist))
    edges = np.geomspace(max(1e-6, low), nyquist, count + 1)
    result_frequency: list[float] = []
    result_magnitude: list[float] = []
    for index in range(count):
        lower, upper = float(edges[index]), float(edges[index + 1])
        mask = (frequencies >= lower) & (
            frequencies < upper if index < count - 1 else frequencies <= upper
        )
        if np.any(mask):
            magnitude = float(np.sqrt(np.mean(np.square(spectrum[mask]))))
            center = math.sqrt(max(lower, 1e-6) * max(upper, 1e-6))
        else:
            magnitude = 0.0
            center = math.sqrt(max(lower, 1e-6) * max(upper, 1e-6))
        result_frequency.append(center)
        result_magnitude.append(magnitude)
    return SignalSpectrum(
        sample_rate_hz=rate,
        window_samples=int(data.size),
        frequencies_hz=tuple(result_frequency),
        magnitudes=tuple(result_magnitude),
    )


@dataclass
class SpectrogramHistory:
    """Fixed-bin, fixed-column signal history; own one instance per output/consumer."""

    bins: int = 128
    max_columns: int = 128
    columns: list[np.ndarray] = field(default_factory=list, repr=False)
    frozen: bool = False

    def __post_init__(self) -> None:
        self.bins = max(1, min(MAX_SPECTRAL_BINS, int(self.bins)))
        self.max_columns = max(1, min(MAX_SPECTROGRAM_COLUMNS, int(self.max_columns)))

    def append(self, spectrum: SignalSpectrum | np.ndarray) -> bool:
        if self.frozen:
            return False
        values = (
            np.asarray(spectrum.magnitudes, dtype=np.float32)
            if isinstance(spectrum, SignalSpectrum)
            else np.asarray(spectrum, dtype=np.float32)
        )
        if values.ndim != 1:
            raise ValueError("A spectrogram column must be one-dimensional.")
        values = np.nan_to_num(values, copy=True, nan=0.0, posinf=0.0, neginf=0.0)
        if values.size != self.bins:
            raise ValueError(f"Spectrogram columns must contain exactly {self.bins} bins.")
        self.columns.append(np.clip(values, 0.0, 1.0).copy())
        if len(self.columns) > self.max_columns:
            del self.columns[: len(self.columns) - self.max_columns]
        return True

    def snapshot(self) -> np.ndarray:
        if not self.columns:
            return np.zeros((self.bins, 0), dtype=np.float32)
        return np.ascontiguousarray(np.stack(self.columns, axis=1), dtype=np.float32)

    def freeze(self, value: bool = True) -> None:
        self.frozen = bool(value)

    def reset(self) -> None:
        self.columns.clear()
        self.frozen = False
