from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "tests" / "fixtures" / "artistic_qa" / "manifest.json"
REQUIRED_CASE_IDS = {
    "01-complex-idm",
    "02-ambient-plateau",
    "03-polymetric-contrast",
    "04-motif-breakdown-return",
    "05-live-multilayer-set",
}
EXECUTABLE_VISUAL_ACTIONS = {"reveal", "conceal", "fade", "move", "rotate"}


def load_manifest(path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Artistic QA manifest root must be an object.")
    return payload


def validate_manifest(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version must equal 1.")
    cases = payload.get("cases")
    if not isinstance(cases, list):
        return errors + ["cases must be a list."]

    ids: list[str] = []
    for index, case in enumerate(cases):
        prefix = f"cases[{index}]"
        if not isinstance(case, dict):
            errors.append(f"{prefix} must be an object.")
            continue
        case_id = str(case.get("id", "")).strip()
        ids.append(case_id)
        for field in ("title", "category", "music", "visual", "timeline", "acceptance"):
            if field not in case:
                errors.append(f"{prefix} is missing {field!r}.")
        music = case.get("music", {})
        visual = case.get("visual", {})
        if not isinstance(music, dict) or not isinstance(visual, dict):
            errors.append(f"{prefix} music and visual must be objects.")
            continue
        bpm = music.get("bpm")
        if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or bpm <= 0:
            errors.append(f"{prefix} music.bpm must be positive.")
        meter = music.get("meter")
        if not (
            isinstance(meter, list)
            and len(meter) == 2
            and all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in meter)
        ):
            errors.append(f"{prefix} music.meter must be [numerator, denominator] with positive integers.")

        layers = visual.get("layers", [])
        if not isinstance(layers, list) or not layers:
            errors.append(f"{prefix} visual.layers must be a non-empty list.")
            layers = []
        layer_ids = {str(layer.get("id", "")) for layer in layers if isinstance(layer, dict)}
        object_ids = {str(layer.get("object_id", "")) for layer in layers if isinstance(layer, dict)}
        if len(layer_ids) != len(layers):
            errors.append(f"{prefix} contains missing or duplicate layer IDs.")
        if len(object_ids) != len(layers):
            errors.append(f"{prefix} contains missing or duplicate visual object IDs.")

        motifs = visual.get("motifs", [])
        motif_ids = {str(item.get("motif_id", "")) for item in motifs if isinstance(item, dict)}
        if len(motif_ids) != len(motifs):
            errors.append(f"{prefix} contains missing or duplicate motif IDs.")
        for layer_index, layer in enumerate(layers):
            if not isinstance(layer, dict):
                errors.append(f"{prefix}.visual.layers[{layer_index}] must be an object.")
                continue
            if layer.get("source") == "generator":
                if layer.get("generator_type") not in {
                    "geometry", "text", "waveform", "particles", "particle_system_2"
                }:
                    errors.append(
                        f"{prefix}.visual.layers[{layer_index}] has an unsupported generator_type."
                    )
            if layer.get("motif_id") and layer["motif_id"] not in motif_ids:
                errors.append(
                    f"{prefix}.visual.layers[{layer_index}] references an undefined motif."
                )

        gestures = visual.get("gestures", [])
        gesture_ids = {
            str(item.get("gesture_id", "")) for item in gestures if isinstance(item, dict)
        }
        if len(gesture_ids) != len(gestures):
            errors.append(f"{prefix} contains missing or duplicate gesture IDs.")
        patterns = visual.get("patterns", [])
        pattern_ids = {
            str(item.get("pattern_id", "")) for item in patterns if isinstance(item, dict)
        }
        if len(pattern_ids) != len(patterns):
            errors.append(f"{prefix} contains missing or duplicate pattern IDs.")
        for pattern_index, pattern in enumerate(patterns):
            if not isinstance(pattern, dict):
                errors.append(f"{prefix}.visual.patterns[{pattern_index}] must be an object.")
                continue
            unit = pattern.get("cycle_unit")
            basis = pattern.get("timing_basis")
            expected_basis = "visual_clock" if unit == "seconds" else "authored_music"
            if basis != expected_basis:
                errors.append(
                    f"{prefix}.visual.patterns[{pattern_index}] has a mismatched cycle time basis."
                )
            if not isinstance(pattern.get("cycle_length"), (int, float)) or pattern["cycle_length"] <= 0:
                errors.append(
                    f"{prefix}.visual.patterns[{pattern_index}].cycle_length must be positive."
                )
            for step_index, step in enumerate(pattern.get("steps", [])):
                if not isinstance(step, dict) or step.get("gesture_id") not in gesture_ids:
                    errors.append(
                        f"{prefix}.visual.patterns[{pattern_index}].steps[{step_index}] references an undefined gesture."
                    )

        timeline = case.get("timeline", [])
        if not isinstance(timeline, list):
            errors.append(f"{prefix}.timeline must be a list.")
            continue
        timeline_ids: set[str] = set()
        for event_index, event in enumerate(timeline):
            if not isinstance(event, dict):
                errors.append(f"{prefix}.timeline[{event_index}] must be an object.")
                continue
            event_id = str(event.get("event_id", "")).strip()
            if not event_id or event_id in timeline_ids:
                errors.append(f"{prefix}.timeline contains a missing or duplicate event_id.")
            timeline_ids.add(event_id)
            if event.get("event_type") not in {"phrase_marker", "scene_marker", "visual_event"}:
                errors.append(
                    f"{prefix}.timeline[{event_index}] has an unsupported fixture event_type."
                )
            if event.get("event_type") == "visual_event":
                if event.get("target_layer_id") not in layer_ids:
                    errors.append(
                        f"{prefix}.timeline[{event_index}] references a missing target layer."
                    )
                if event.get("visual_action") not in EXECUTABLE_VISUAL_ACTIONS:
                    errors.append(
                        f"{prefix}.timeline[{event_index}] uses a visual action that is not executable in the current application."
                    )

    if len(ids) != len(set(ids)):
        errors.append("case IDs must be unique.")
    missing = REQUIRED_CASE_IDS - set(ids)
    extra = set(ids) - REQUIRED_CASE_IDS
    if missing:
        errors.append("missing required cases: " + ", ".join(sorted(missing)))
    if extra:
        errors.append("unexpected cases: " + ", ".join(sorted(extra)))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate AVTranslator's Artistic QA rehearsal manifest."
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    try:
        payload = load_manifest(args.manifest)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    errors = validate_manifest(payload)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(
        f"Validated {len(payload['cases'])} Artistic QA cases "
        f"from {args.manifest.relative_to(ROOT) if args.manifest.is_relative_to(ROOT) else args.manifest}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
