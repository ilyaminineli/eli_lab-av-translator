from __future__ import annotations

import numpy as np
import pytest

from rendering.signal_visuals import (
    SpectrogramHistory,
    phase_geometry,
    spectral_magnitudes,
    waveform_points,
)


def test_waveform_points_are_bounded_and_downsampled() -> None:
    samples = np.sin(np.linspace(0.0, 20.0 * np.pi, 4096, dtype=np.float32))
    points = waveform_points(samples, max_points=256)

    assert points.shape == (256, 2)
    assert np.isfinite(points).all()
    assert np.all((points >= 0.0) & (points <= 1.0))


def test_waveform_downmixes_stereo_channels() -> None:
    left = np.linspace(-1.0, 1.0, 128, dtype=np.float32)
    right = -left
    points = waveform_points(np.column_stack((left, right)), max_points=128)
    np.testing.assert_allclose(points[:, 1], 0.5, atol=1e-6)


def test_signal_helpers_reject_unbounded_sample_windows() -> None:
    with pytest.raises(ValueError, match="limited"):
        waveform_points(np.zeros(65_537, dtype=np.float32))


def test_phase_geometry_is_finite_and_normalized() -> None:
    samples = np.sin(np.linspace(0.0, 16.0 * np.pi, 2048, dtype=np.float32))
    points = phase_geometry(samples, lag_samples=7, max_points=512)

    assert points.shape == (512, 2)
    assert np.isfinite(points).all()
    assert np.all((points >= 0.0) & (points <= 1.0))


def test_spectral_magnitudes_report_measured_frequency_bins() -> None:
    sample_rate = 48_000
    time = np.arange(8192, dtype=np.float32) / sample_rate
    samples = 0.7 * np.sin(2.0 * np.pi * 1000.0 * time)
    spectrum = spectral_magnitudes(samples, sample_rate, bins=96)

    assert spectrum.sample_rate_hz == sample_rate
    assert spectrum.window_samples == samples.size
    assert len(spectrum.frequencies_hz) == 96
    assert len(spectrum.magnitudes) == 96
    assert all(value >= 0.0 for value in spectrum.magnitudes)
    peak = int(np.argmax(spectrum.magnitudes))
    assert 700.0 <= spectrum.frequencies_hz[peak] <= 1300.0


def test_spectrogram_history_has_bounded_columns_freeze_and_reset() -> None:
    history = SpectrogramHistory(bins=32, max_columns=3)
    column = np.linspace(0.0, 1.0, 32, dtype=np.float32)

    assert history.append(column)
    assert history.append(column * 0.5)
    history.freeze()
    assert not history.append(column)
    history.freeze(False)
    assert history.append(column * 0.25)
    assert history.append(column * 0.75)
    snapshot = history.snapshot()
    assert snapshot.shape == (32, 3)
    history.reset()
    assert history.snapshot().shape == (32, 0)


def test_spectrogram_outputs_are_independent_per_consumer() -> None:
    first = SpectrogramHistory(bins=8)
    second = SpectrogramHistory(bins=8)
    first.append(np.ones(8, dtype=np.float32))

    assert first.snapshot().shape == (8, 1)
    assert second.snapshot().shape == (8, 0)
