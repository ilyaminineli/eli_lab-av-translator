from __future__ import annotations

import math
import struct
import wave

import pytest

import core.wav_feature_extraction as wav_module
from core.music_intelligence import MusicIntelligenceService
from core.offline_music_analysis import FeatureNoveltyHypothesisProvider
from core.wav_feature_extraction import WavFeatureFrameExtractor


def _write_pcm_wav(
    path,
    *,
    samples: list[int],
    channels: int = 1,
    sample_rate: int = 8000,
    sample_width: int = 2,
) -> None:
    if sample_width == 2:
        packed = struct.pack("<" + "h" * len(samples), *samples)
    elif sample_width == 3:
        packed_values = []
        for sample in samples:
            value = sample & 0xFFFFFF
            packed_values.extend(
                (
                    value & 0xFF,
                    (value >> 8) & 0xFF,
                    (value >> 16) & 0xFF,
                )
            )
        packed = bytes(packed_values)
    else:
        raise ValueError("test helper supports 16- and 24-bit PCM")
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(sample_width)
        writer.setframerate(sample_rate)
        writer.writeframes(packed)


def test_pcm_wav_extractor_returns_bounded_time_ordered_feature_frames(tmp_path) -> None:
    sample_rate = 8000
    samples = [
        int(0.7 * 32767 * math.sin(2.0 * math.pi * 220.0 * index / sample_rate))
        for index in range(8192)
    ]
    path = tmp_path / "idm-loop.wav"
    _write_pcm_wav(path, samples=samples)

    extractor = WavFeatureFrameExtractor(
        frame_size=512,
        hop_size=256,
        batch_size=7,
    )
    frames, metadata = extractor.extract_file(path)

    assert len(frames) > 1
    assert metadata["file_name"] == "idm-loop.wav"
    assert metadata["sample_rate_hz"] == sample_rate
    assert metadata["channels"] == 1
    assert metadata["analysis_mode"] == "offline_pcm_wav"
    assert metadata["feature_frame_count"] == len(frames)
    assert metadata["frame_size_samples"] == 512
    assert metadata["hop_size_samples"] == 256
    assert metadata["batch_size_frames"] == 7
    timestamps = [frame["performance_time_seconds"] for frame in frames]
    assert timestamps == sorted(timestamps)
    assert len(set(timestamps)) == len(timestamps)

    for frame in frames:
        assert set(frame["features"]) == {
            "audio.rms",
            "audio.peak",
            "audio.low",
            "audio.mid",
            "audio.high",
            "audio.onset",
        }
        assert all(0.0 <= value <= 1.0 for value in frame["features"].values())


def test_pcm_wav_extractor_downmixes_channels_before_feature_analysis(tmp_path) -> None:
    sample_rate = 8000
    interleaved: list[int] = []
    for index in range(4096):
        left = int(0.8 * 32767 * math.sin(2.0 * math.pi * 440.0 * index / sample_rate))
        interleaved.extend((left, 0))
    path = tmp_path / "stereo.wav"
    _write_pcm_wav(path, samples=interleaved, channels=2)

    frames, metadata = WavFeatureFrameExtractor(
        frame_size=512,
        hop_size=256,
    ).extract_file(path)

    assert metadata["channels"] == 2
    assert frames[0]["features"]["audio.rms"] > 0.0
    assert all(
        0.0 <= frame["features"]["audio.rms"] <= 1.0
        for frame in frames
    )


def test_pcm_wav_streaming_batches_preserve_cross_batch_spectral_flux(tmp_path) -> None:
    sample_rate = 16000
    samples = []
    for index in range(16384):
        frequency = 110.0 if index < 8192 else 1760.0
        amplitude = 0.55 if index < 8192 else 0.9
        samples.append(
            int(
                amplitude
                * 32767
                * math.sin(2.0 * math.pi * frequency * index / sample_rate)
            )
        )
    path = tmp_path / "batch-boundaries.wav"
    _write_pcm_wav(path, samples=samples, sample_rate=sample_rate)

    single_frame_batches, _ = WavFeatureFrameExtractor(
        frame_size=512,
        hop_size=256,
        batch_size=1,
    ).extract_file(path)
    multi_frame_batches, _ = WavFeatureFrameExtractor(
        frame_size=512,
        hop_size=256,
        batch_size=9,
    ).extract_file(path)

    assert len(single_frame_batches) == len(multi_frame_batches)
    for expected, actual in zip(
        single_frame_batches,
        multi_frame_batches,
        strict=True,
    ):
        assert actual["performance_time_seconds"] == pytest.approx(
            expected["performance_time_seconds"]
        )
        for feature_id, expected_value in expected["features"].items():
            assert actual["features"][feature_id] == pytest.approx(
                expected_value,
                rel=1e-7,
                abs=1e-9,
            )


def test_pcm_wav_to_offline_hypothesis_pipeline_stays_reviewable(tmp_path) -> None:
    sample_rate = 8000
    samples = []
    for index in range(8192):
        frequency = 100.0 if index < 4096 else 1600.0
        samples.append(
            int(
                0.6
                * 32767
                * math.sin(2.0 * math.pi * frequency * index / sample_rate)
            )
        )
    path = tmp_path / "structural-change.wav"
    _write_pcm_wav(path, samples=samples, sample_rate=sample_rate)

    frames, metadata = WavFeatureFrameExtractor(
        frame_size=512,
        hop_size=256,
        batch_size=8,
    ).extract_file(path)
    service = MusicIntelligenceService()
    identities = service.analyze_offline(
        FeatureNoveltyHypothesisProvider(
            window_size=3,
            novelty_threshold=0.18,
            minimum_interval_seconds=0.0,
        ),
        frames,
        provenance=metadata,
    )
    assert identities
    assert service.score.events == []
    assert all(
        hypothesis.status == "pending"
        and hypothesis.event_kind == "phrase_enter"
        and hypothesis.clock_domain == "performance_seconds"
        and hypothesis.performance_time_seconds is not None
        and hypothesis.musical_time == {}
        for hypothesis in service.score.hypotheses
    )


def test_pcm_wav_extractor_decodes_24_bit_signed_samples() -> None:
    raw_values = []
    for sample in (-8388608, -1, 0, 1, 8388607):
        value = sample & 0xFFFFFF
        raw_values.extend(
            (value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF)
        )

    decoded = WavFeatureFrameExtractor._decode_pcm(bytes(raw_values), 3, 1)
    assert decoded[0] == pytest.approx(-1.0)
    assert decoded[1] == pytest.approx(-1.0 / 8388608.0)
    assert decoded[2] == pytest.approx(0.0)
    assert decoded[3] == pytest.approx(1.0 / 8388608.0)
    assert decoded[4] == pytest.approx(8388607.0 / 8388608.0)


def test_pcm_wav_extractor_bounds_fft_workspace() -> None:
    with pytest.raises(ValueError, match="bounded workspace"):
        WavFeatureFrameExtractor(
            frame_size=65536,
            hop_size=32768,
            batch_size=1024,
        )


def test_pcm_wav_extractor_rejects_invalid_header_and_empty_audio(tmp_path) -> None:
    invalid = tmp_path / "not-a-wave.wav"
    invalid.write_bytes(b"not a wave")
    with pytest.raises(ValueError, match="Unable to read PCM WAV"):
        WavFeatureFrameExtractor().extract_file(invalid)

    empty = tmp_path / "empty.wav"
    with wave.open(str(empty), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(8000)
    with pytest.raises(ValueError, match="contains no audio"):
        WavFeatureFrameExtractor().extract_file(empty)


def test_pcm_wav_extractor_enforces_channel_sample_rate_and_frame_limits(
    tmp_path,
    monkeypatch,
) -> None:
    samples = [0] * 512
    too_many_channels = tmp_path / "many-channels.wav"
    _write_pcm_wav(too_many_channels, samples=samples * 9, channels=9)
    with pytest.raises(ValueError, match="channel count"):
        WavFeatureFrameExtractor(frame_size=256, hop_size=128).extract_file(
            too_many_channels
        )

    bad_rate = tmp_path / "bad-rate.wav"
    _write_pcm_wav(bad_rate, samples=samples, sample_rate=4000)
    with pytest.raises(ValueError, match="sample rate"):
        WavFeatureFrameExtractor(frame_size=256, hop_size=128).extract_file(
            bad_rate
        )

    long_enough = tmp_path / "too-many-feature-frames.wav"
    _write_pcm_wav(
        long_enough,
        samples=[0] * 4096,
        sample_rate=8000,
    )
    extractor = WavFeatureFrameExtractor(frame_size=256, hop_size=64)
    monkeypatch.setattr(wav_module, "MAX_FEATURE_FRAMES", 8)
    with pytest.raises(ValueError, match="feature frames"):
        extractor.extract_file(long_enough)


def test_pcm_decoder_supports_8_and_32_bit_integer_samples() -> None:
    decoded_8 = WavFeatureFrameExtractor._decode_pcm(
        bytes((0, 128, 255)),
        1,
        1,
    )
    assert decoded_8.tolist() == pytest.approx([-1.0, 0.0, 127.0 / 128.0])

    decoded_32 = WavFeatureFrameExtractor._decode_pcm(
        struct.pack("<iii", -2147483648, 0, 2147483647),
        4,
        1,
    )
    assert decoded_32.tolist() == pytest.approx(
        [-1.0, 0.0, 2147483647.0 / 2147483648.0]
    )


def test_pcm_wav_extractor_detects_a_truncated_data_chunk(tmp_path) -> None:
    path = tmp_path / "truncated.wav"
    _write_pcm_wav(path, samples=[1000] * 4096)
    path.write_bytes(path.read_bytes()[:-32])

    with pytest.raises(ValueError, match="ended before its declared sample count"):
        WavFeatureFrameExtractor(
            frame_size=512,
            hop_size=256,
        ).extract_file(path)


def test_pcm_wav_extractor_checks_header_frame_limit_before_reading_audio(
    tmp_path,
    monkeypatch,
) -> None:
    path = tmp_path / "header-cap.wav"
    _write_pcm_wav(path, samples=[0] * 8192)

    monkeypatch.setattr(wav_module, "MAX_FEATURE_FRAMES", 4)
    with pytest.raises(ValueError, match="feature frames"):
        WavFeatureFrameExtractor(
            frame_size=256,
            hop_size=64,
        ).extract_file(path)


def test_pcm_wav_extractor_rejects_unsupported_sample_width() -> None:
    with pytest.raises(ValueError, match="Only 8-, 16-, 24- and 32-bit"):
        WavFeatureFrameExtractor._decode_pcm(b"bad", 5, 1)

