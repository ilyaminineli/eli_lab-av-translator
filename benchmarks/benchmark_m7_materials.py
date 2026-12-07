from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from generators.materials import build_bezier_paths, build_flow_field_paths
from rendering.signal_visuals import SignalMaterialRenderer


def _measure(
    function: Callable[[], object],
    *,
    warmups: int,
    repeats: int,
) -> dict[str, float | int]:
    for _ in range(warmups):
        function()
    values: list[float] = []
    for _ in range(repeats):
        started = time.perf_counter()
        function()
        values.append((time.perf_counter() - started) * 1000.0)
    ordered = sorted(values)
    p95_index = min(len(ordered) - 1, int(round((len(ordered) - 1) * 0.95)))
    return {
        "repeats": repeats,
        "median_ms": statistics.median(values),
        "p95_ms": ordered[p95_index],
        "min_ms": ordered[0],
        "max_ms": ordered[-1],
    }


def run_benchmarks(warmups: int = 3, repeats: int = 25) -> dict[str, object]:
    sample_rate = 48_000
    time_axis = np.arange(8192, dtype=np.float32) / sample_rate
    samples = (
        0.6 * np.sin(2.0 * np.pi * 440.0 * time_axis)
        + 0.2 * np.sin(2.0 * np.pi * 1200.0 * time_axis)
    ).astype(np.float32)

    waveform = SignalMaterialRenderer(bins=96, history_columns=160)
    phase = SignalMaterialRenderer(bins=96, history_columns=160)
    spectrum = SignalMaterialRenderer(bins=96, history_columns=160)
    spectrogram = SignalMaterialRenderer(bins=96, history_columns=160)
    timestamp = 0

    def render_signal(renderer: SignalMaterialRenderer, mode: str) -> None:
        nonlocal timestamp
        timestamp += 1
        renderer.render(
            samples,
            sample_rate,
            float(timestamp),
            {"mode": mode},
        )

    results = {
        "bezier_12x256": _measure(
            lambda: build_bezier_paths(731, path_count=12, segments=256),
            warmups=warmups,
            repeats=repeats,
        ),
        "flow_vortex_12x256": _measure(
            lambda: build_flow_field_paths(
                731,
                path_count=12,
                segments=256,
                field="vortex",
                motif_id="benchmark",
            ),
            warmups=warmups,
            repeats=repeats,
        ),
        "flow_wave_12x256": _measure(
            lambda: build_flow_field_paths(
                731,
                path_count=12,
                segments=256,
                field="wave",
                frequency=3.2,
                motif_id="benchmark",
            ),
            warmups=warmups,
            repeats=repeats,
        ),
        "signal_waveform_640x360": _measure(
            lambda: render_signal(waveform, "waveform"),
            warmups=warmups,
            repeats=repeats,
        ),
        "signal_phase_640x360": _measure(
            lambda: render_signal(phase, "phase"),
            warmups=warmups,
            repeats=repeats,
        ),
        "signal_spectrum_640x360": _measure(
            lambda: render_signal(spectrum, "spectrum"),
            warmups=warmups,
            repeats=repeats,
        ),
        "signal_spectrogram_640x360": _measure(
            lambda: render_signal(spectrogram, "spectrogram"),
            warmups=warmups,
            repeats=repeats,
        ),
    }
    return {
        "schema_version": 1,
        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor() or "unknown",
            "cpu_count": os.cpu_count(),
            "python": sys.version,
            "numpy": np.__version__,
        },
        "parameters": {
            "warmups": warmups,
            "repeats": repeats,
            "sample_rate_hz": sample_rate,
            "samples_per_window": int(samples.size),
        },
        "results": results,
        "gpu_rendering_measured": False,
        "notes": [
            "These are CPU-side generation/raster timings, not end-to-end compositor FPS.",
            "Run on the target Windows machine and retain the JSON artifact for comparison.",
            (
                "M7-G GPU acceptance still requires a real GL 3.3 context "
                "and separate preview/projector measurements."
            ),
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark AVTranslator M7 material primitives.")
    parser.add_argument("--warmups", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=25)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 0 <= args.warmups <= 20 or not 3 <= args.repeats <= 500:
        parser.error("warmups must be 0–20 and repeats 3–500")
    report = run_benchmarks(args.warmups, args.repeats)
    encoded = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
