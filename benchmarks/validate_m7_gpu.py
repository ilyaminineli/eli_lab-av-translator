from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import moderngl

from rendering.compositor import (
    _COMPOSITE_FRAG,
)
from rendering.compositor import (
    _VERTEX_SHADER as COMPOSITE_VERTEX_SHADER,
)
from rendering.layer_feedback import LayerFeedbackBank
from rendering.spatial import (
    _FRAGMENT_SHADER as SPATIAL_FRAGMENT_SHADER,
)
from rendering.spatial import (
    _VERTEX_SHADER as SPATIAL_VERTEX_SHADER,
)


OUTPUT_NAMES = ("preview", "projector")
TARGET_SIZES = ((1280, 720), (1920, 1080))


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((len(ordered) - 1) * fraction)))
    return ordered[index]


def _compile_program(
    context: moderngl.Context,
    vertex_shader: str,
    fragment_shader: str,
) -> float:
    started = time.perf_counter()
    program = context.program(
        vertex_shader=vertex_shader,
        fragment_shader=fragment_shader,
    )
    context.finish()
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    program.release()
    return elapsed_ms


def _validate_output(output_name: str, iterations: int) -> dict[str, Any]:
    """Create and exercise a standalone GL context on this worker thread."""
    context: moderngl.Context | None = None
    bank: LayerFeedbackBank | None = None
    source_fbo = None
    source_texture = None
    results: dict[str, Any] = {
        "output": output_name,
        "status": "failed",
    }
    try:
        # On Windows ModernGL's default standalone backend is WGL.
        context = moderngl.create_context(require=330, standalone=True)
        info = context.info
        results["context"] = {
            "vendor": str(info.get("GL_VENDOR", info.get("GL_VENDOR_STRING", "unknown"))),
            "renderer": str(info.get("GL_RENDERER", "unknown")),
            "version": str(info.get("GL_VERSION", "unknown")),
            "version_code": int(context.version_code),
            "glsl": str(info.get("GL_SHADING_LANGUAGE_VERSION", "unknown")),
        }
        if context.version_code < 330:
            raise RuntimeError(
                f"OpenGL 3.3 is required, got version code {context.version_code}."
            )

        results["shader_compile_ms"] = {
            "compositor": _compile_program(
                context, COMPOSITE_VERTEX_SHADER, _COMPOSITE_FRAG
            ),
            "spatial": _compile_program(
                context, SPATIAL_VERTEX_SHADER, SPATIAL_FRAGMENT_SHADER
            ),
        }
        bank = LayerFeedbackBank(context)
        resolution_results: list[dict[str, Any]] = []
        for width, height in TARGET_SIZES:
            bank.reset("m7-g-benchmark-layer")
            if source_fbo is not None:
                source_fbo.release()
                source_fbo = None
            if source_texture is not None:
                source_texture.release()
                source_texture = None

            source_texture = context.texture(
                (width, height),
                components=4,
                dtype="f1",
            )
            source_texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
            source_texture.repeat_x = False
            source_texture.repeat_y = False
            source_fbo = context.framebuffer(color_attachments=[source_texture])
            frame_times_ms: list[float] = []
            accepted = 0
            for frame_index in range(iterations):
                source_fbo.use()
                level = (frame_index % 255) / 255.0
                source_fbo.clear(level, 1.0 - level, 0.25, 1.0)
                context.finish()
                started = time.perf_counter()
                recorded = bank.record(
                    "m7-g-benchmark-layer",
                    source_texture,
                    float(frame_index + 1),
                )
                context.finish()
                frame_times_ms.append((time.perf_counter() - started) * 1000.0)
                accepted += int(recorded)

            frame_count = bank.frame_count("m7-g-benchmark-layer")
            if accepted != iterations or frame_count != min(iterations, 5):
                raise RuntimeError(
                    f"Unexpected history result for {width}x{height}: "
                    f"accepted={accepted}, retained={frame_count}."
                )
            resolution_results.append(
                {
                    "resolution": f"{width}x{height}",
                    "iterations": iterations,
                    "history_frames_retained": frame_count,
                    "history_bytes": bank.total_bytes,
                    "frame_bytes": width * height * 4,
                    "copy_and_finish_ms": {
                        "median": statistics.median(frame_times_ms),
                        "p95": _percentile(frame_times_ms, 0.95),
                        "max": max(frame_times_ms),
                    },
                }
            )
        results["resolutions"] = resolution_results
        results["status"] = "passed"
        return results
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {exc}"
        return results
    finally:
        if bank is not None:
            bank.release()
        if source_fbo is not None:
            source_fbo.release()
        if source_texture is not None:
            source_texture.release()
        if context is not None:
            context.release()


def run_validation(iterations: int = 120) -> dict[str, Any]:
    """Validate GL3.3 shader compilation and two independent output contexts."""
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_validate_output, output_name, iterations)
            for output_name in OUTPUT_NAMES
        ]
        outputs = [future.result() for future in futures]
    return {
        "schema_version": 1,
        "validation": "m7-g-layer-feedback-gpu-smoke",
        "execution_environment": {
            "platform": platform.platform(),
            "python": sys.version,
            "processor": platform.processor() or "unknown",
        },
        "iterations_per_resolution_per_output": iterations,
        "outputs": outputs,
        "all_contexts_passed": all(
            item.get("status") == "passed" for item in outputs
        ),
        "scope": [
            "Creates two independent standalone OpenGL 3.3 contexts on separate worker threads.",
            "Compiles the live compositor and spatial renderer shaders on each context.",
            "Measures GPU Layer-history copy plus ctx.finish latency at 1280x720 and 1920x1080.",
            "Checks the five-frame per-Layer history ring and context-local resource release.",
        ],
        "not_measured": [
            "End-to-end AVTranslator compositor FPS and full UI frame pacing.",
            "Actual application preview/projector widgets and capture-device behavior.",
            "Long-session venue stability and thermal/power throttling.",
        ],
        "target_machine_confirmation_required": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate M7-G OpenGL shaders and Layer feedback copies."
    )
    parser.add_argument("--iterations", type=int, default=120)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 5 <= args.iterations <= 5000:
        parser.error("iterations must be between 5 and 5000")
    report = run_validation(args.iterations)
    encoded = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0 if report["all_contexts_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
