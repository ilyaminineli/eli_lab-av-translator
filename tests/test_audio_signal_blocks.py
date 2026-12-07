from __future__ import annotations

import numpy as np
import pytest

from core.audio_capture import AudioBlockQueue, AudioCaptureService


def test_audio_block_queue_copies_and_freezes_bounded_sample_windows() -> None:
    queue = AudioBlockQueue(
        capacity=2,
        max_samples=8,
        max_channels=2,
        max_bytes=256,
    )
    source = np.linspace(-2.0, 2.0, 20, dtype=np.float32).reshape(10, 2)
    queue.push_latest(source, sample_rate=48000, timestamp=1.25)
    source[:] = 0.0

    block = queue.latest()
    assert block is not None
    assert block.samples.shape == (8, 2)
    assert block.sample_rate == 48000
    assert block.timestamp == 1.25
    assert not block.samples.flags.writeable
    assert np.max(np.abs(block.samples)) == 1.0
    with pytest.raises(ValueError):
        block.samples[0, 0] = 0.5


def test_audio_block_queue_drops_oldest_and_tracks_memory() -> None:
    queue = AudioBlockQueue(capacity=2, max_samples=8, max_channels=2, max_bytes=256)
    first = np.zeros((8, 2), dtype=np.float32)
    second = np.ones((8, 2), dtype=np.float32) * 0.25
    third = np.ones((8, 2), dtype=np.float32) * 0.75

    queue.push_latest(first, 48000, 1.0)
    queue.push_latest(second, 48000, 2.0)
    queue.push_latest(third, 48000, 3.0)

    assert len(queue) == 2
    assert queue.dropped == 1
    assert queue.latest().timestamp == 3.0
    drained = queue.drain(1)
    assert len(drained) == 1
    assert len(queue) == 1
    assert queue.drain(8)[0].timestamp == 3.0
    assert len(queue) == 0


def test_audio_block_queue_downmixes_channel_counts_above_limit() -> None:
    queue = AudioBlockQueue(max_samples=8, max_channels=2)
    samples = np.ones((8, 6), dtype=np.float32) * 0.4

    queue.push_latest(samples, 44100, 9.0)
    block = queue.latest()
    assert block is not None
    assert block.samples.shape == (8, 1)
    np.testing.assert_allclose(block.samples, 0.4)


def test_audio_block_queue_rejects_non_audio_and_memory_overflow() -> None:
    queue = AudioBlockQueue(max_samples=8, max_channels=2, max_bytes=16)
    with pytest.raises(ValueError, match="non-empty"):
        queue.push_latest(np.zeros((0, 2), dtype=np.float32), 48000, 0.0)
    with pytest.raises(ValueError, match="memory budget"):
        queue.push_latest(np.zeros((8, 2), dtype=np.float32), 48000, 0.0)


def test_audio_capture_stop_discards_queued_raw_windows() -> None:
    service = AudioCaptureService()
    service.signal_blocks.push_latest(
        np.zeros((256, 2), dtype=np.float32), sample_rate=48000, timestamp=1.0
    )
    assert service.latest_audio_block() is not None

    assert service.stop()
    assert service.latest_audio_block() is None
    assert len(service.signal_blocks) == 0
