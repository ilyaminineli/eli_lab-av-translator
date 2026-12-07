from __future__ import annotations

import argparse
import json
from math import isfinite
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
SUPPORTED_GENERATORS = {"geometry", "text", "waveform", "particles", "particle_system_2"}
SUPPORTED_SOURCES = {"generator", "video"}
SUPPORTED_TIMELINE_EVENTS = {"phrase_marker", "scene_marker", "visual_event"}
MAX_SEED = (1 << 64) - 1


def _positive_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value > 0
    )


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def load_manifest(path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Artistic QA manifest root must be an object.")
    return payload


def validate_manifest(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != 1:
        errors.append("schema_version must equal 1.")
    for field in ("suite_id", "title", "purpose"):
        if not isinstance(payload.get(field), str) or not payload[field].strip():
            errors.append(f"{field} must be a non-empty string.")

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
        if not case_id:
            errors.append(f"{prefix}.id must be a non-empty string.")
        for field in ("title", "category"):
            if not isinstance(case.get(field), str) or not case[field].strip():
                errors.append(f"{prefix}.{field} must be a non-empty string.")

        music, visual = case.get("music"), case.get("visual")
        if not isinstance(music, dict) or not isinstance(visual, dict):
            errors.append(f"{prefix} music and visual must be objects.")
            continue

        if not _positive_number(music.get("bpm")):
            errors.append(f"{prefix} music.bpm must be a finite positive number.")
        meter = music.get("meter")
        valid_meter = (
            isinstance(meter, list)
            and len(meter) == 2
            and all(_positive_int(value) for value in meter)
        )
        if not valid_meter:
            errors.append(
                f"{prefix} music.meter must be [numerator, denominator] "
                "with positive integers."
            )
        bars = music.get("bars")
        if not _positive_int(bars):
            errors.append(f"{prefix} music.bars must be a positive integer.")

        sections = music.get("sections", [])
        if not isinstance(sections, list) or not sections:
            errors.append(f"{prefix} music.sections must be a non-empty list.")
            sections = []
        names: set[str] = set()
        ranges: list[tuple[int, int, int]] = []
        for section_index, section in enumerate(sections):
            section_prefix = f"{prefix}.music.sections[{section_index}]"
            if not isinstance(section, dict):
                errors.append(f"{section_prefix} must be an object.")
                continue
            name = str(section.get("name", "")).strip()
            start, end = section.get("start_bar"), section.get("end_bar")
            if not name or name in names:
                errors.append(f"{section_prefix} has a missing or duplicate name.")
            names.add(name)
            if not _positive_int(start) or not _positive_int(end):
                errors.append(f"{section_prefix} start_bar/end_bar must be positive integers.")
                continue
            if end < start:
                errors.append(f"{section_prefix} ends before it starts.")
                continue
            if _positive_int(bars) and end > bars:
                errors.append(f"{section_prefix} ends beyond music.bars.")
            ranges.append((start, end, section_index))
        ordered = sorted(ranges)
        for previous, current in zip(ordered, ordered[1:]):
            if current[0] <= previous[1]:
                errors.append(
                    f"{prefix}.music.sections[{current[2]}] overlaps "
                    f"sections[{previous[2]}]."
                )

        for field in ("proposition", "figure_ground", "attention_policy", "stillness"):
            if not isinstance(visual.get(field), str) or not visual[field].strip():
                errors.append(f"{prefix}.visual.{field} must be a non-empty string.")

        layers = visual.get("layers", [])
        if not isinstance(layers, list) or not layers:
            errors.append(f"{prefix} visual.layers must be a non-empty list.")
            layers = []
        layer_ids = {
            str(layer.get("id", "")).strip() for layer in layers if isinstance(layer, dict)
        }
        object_ids = {
            str(layer.get("object_id", "")).strip()
            for layer in layers
            if isinstance(layer, dict)
        }
        if len(layer_ids) != len(layers) or "" in layer_ids:
            errors.append(f"{prefix} contains missing or duplicate layer IDs.")
        if len(object_ids) != len(layers) or "" in object_ids:
            errors.append(f"{prefix} contains missing or duplicate visual object IDs.")

        assets = case.get("video_assets", [])
        if not isinstance(assets, list):
            errors.append(f"{prefix}.video_assets must be a list.")
            assets = []
        deck_ids: set[str] = set()
        for asset_index, asset in enumerate(assets):
            asset_prefix = f"{prefix}.video_assets[{asset_index}]"
            if not isinstance(asset, dict):
                errors.append(f"{asset_prefix} must be an object.")
                continue
            deck_id = str(asset.get("deck_id", "")).strip()
            if not deck_id or deck_id in deck_ids:
                errors.append(f"{asset_prefix} has a missing or duplicate deck_id.")
            if not str(asset.get("filename", "")).strip():
                errors.append(f"{asset_prefix}.filename must be a non-empty string.")
            deck_ids.add(deck_id)

        for layer_index, layer in enumerate(layers):
            layer_prefix = f"{prefix}.visual.layers[{layer_index}]"
            if not isinstance(layer, dict):
                errors.append(f"{layer_prefix} must be an object.")
                continue
            source = layer.get("source")
            if not isinstance(source, str) or source not in SUPPORTED_SOURCES:
                errors.append(f"{layer_prefix} has an unsupported source.")
            if source == "generator":
                generator_type = layer.get("generator_type")
                if (
                    not isinstance(generator_type, str)
                    or generator_type not in SUPPORTED_GENERATORS
                ):
                    errors.append(f"{layer_prefix} has an unsupported generator_type.")
            if source == "video":
                deck_id = layer.get("deck_id")
                if not isinstance(deck_id, str) or deck_id not in deck_ids:
                    errors.append(f"{layer_prefix} references a missing video deck.")

        motifs = visual.get("motifs", [])
        if not isinstance(motifs, list):
            errors.append(f"{prefix}.visual.motifs must be a list.")
            motifs = []
        motif_ids = {
            str(item.get("motif_id", "")).strip() for item in motifs if isinstance(item, dict)
        }
        if len(motif_ids) != len(motifs) or "" in motif_ids:
            errors.append(f"{prefix} contains missing or duplicate motif IDs.")
        for motif_index, motif in enumerate(motifs):
            if not isinstance(motif, dict):
                errors.append(f"{prefix}.visual.motifs[{motif_index}] must be an object.")
                continue
            seed = motif.get("seed")
            if seed is not None and (
                not isinstance(seed, int)
                or isinstance(seed, bool)
                or not 0 <= seed <= MAX_SEED
            ):
                errors.append(
                    f"{prefix}.visual.motifs[{motif_index}].seed is outside uint64 range."
                )
        for layer_index, layer in enumerate(layers):
            if (
                isinstance(layer, dict)
                and layer.get("motif_id")
                and (
                    not isinstance(layer["motif_id"], str)
                    or layer["motif_id"] not in motif_ids
                )
            ):
                errors.append(
                    f"{prefix}.visual.layers[{layer_index}] references an undefined motif."
                )

        gestures = visual.get("gestures", [])
        if not isinstance(gestures, list):
            errors.append(f"{prefix}.visual.gestures must be a list.")
            gestures = []
        gesture_ids = {
            str(item.get("gesture_id", "")).strip()
            for item in gestures
            if isinstance(item, dict)
        }
        if len(gesture_ids) != len(gestures) or "" in gesture_ids:
            errors.append(f"{prefix} contains missing or duplicate gesture IDs.")

        patterns = visual.get("patterns", [])
        if not isinstance(patterns, list):
            errors.append(f"{prefix}.visual.patterns must be a list.")
            patterns = []
        pattern_ids = {
            str(item.get("pattern_id", "")).strip()
            for item in patterns
            if isinstance(item, dict)
        }
        if len(pattern_ids) != len(patterns) or "" in pattern_ids:
            errors.append(f"{prefix} contains missing or duplicate pattern IDs.")
        for pattern_index, pattern in enumerate(patterns):
            pattern_prefix = f"{prefix}.visual.patterns[{pattern_index}]"
            if not isinstance(pattern, dict):
                errors.append(f"{pattern_prefix} must be an object.")
                continue
            unit, basis = pattern.get("cycle_unit"), pattern.get("timing_basis")
            expected_basis = "visual_clock" if unit == "seconds" else "authored_music"
            if (
                not isinstance(unit, str)
                or unit not in {"seconds", "beats", "bars"}
                or not isinstance(basis, str)
                or basis != expected_basis
            ):
                errors.append(f"{pattern_prefix} has an invalid cycle unit/time basis.")
            if not _positive_number(pattern.get("cycle_length")):
                errors.append(f"{pattern_prefix}.cycle_length must be positive and finite.")
            phase = pattern.get("phase", 0.0)
            if (
                not isinstance(phase, (int, float))
                or isinstance(phase, bool)
                or not isfinite(phase)
            ):
                errors.append(f"{pattern_prefix}.phase must be finite.")
            steps = pattern.get("steps", [])
            if not isinstance(steps, list):
                errors.append(f"{pattern_prefix}.steps must be a list.")
                continue
            for step_index, step in enumerate(steps):
                step_prefix = f"{pattern_prefix}.steps[{step_index}]"
                if (
                    not isinstance(step, dict)
                    or not isinstance(step.get("gesture_id"), str)
                    or step.get("gesture_id") not in gesture_ids
                ):
                    errors.append(f"{step_prefix} references an undefined gesture.")
                    continue
                for field, value in (
                    ("start_fraction", step.get("start_fraction", 0.0)),
                    ("duration_fraction", step.get("duration_fraction", 1.0)),
                    ("intensity", step.get("intensity", 1.0)),
                ):
                    if (
                        not isinstance(value, (int, float))
                        or isinstance(value, bool)
                        or not isfinite(value)
                    ):
                        errors.append(f"{step_prefix}.{field} must be finite.")
                start = step.get("start_fraction", 0.0)
                duration = step.get("duration_fraction", 1.0)
                if isinstance(start, (int, float)) and not isinstance(start, bool):
                    if not 0.0 <= start <= 1.0:
                        errors.append(f"{step_prefix}.start_fraction must be within [0, 1].")
                if isinstance(duration, (int, float)) and not isinstance(duration, bool):
                    if not 0.0 < duration <= 1.0:
                        errors.append(f"{step_prefix}.duration_fraction must be within (0, 1].")

        timeline = case.get("timeline", [])
        if not isinstance(timeline, list):
            errors.append(f"{prefix}.timeline must be a list.")
            timeline = []
        timeline_ids: set[str] = set()
        for event_index, event in enumerate(timeline):
            event_prefix = f"{prefix}.timeline[{event_index}]"
            if not isinstance(event, dict):
                errors.append(f"{event_prefix} must be an object.")
                continue
            event_id = str(event.get("event_id", "")).strip()
            if not event_id or event_id in timeline_ids:
                errors.append(f"{prefix}.timeline contains a missing or duplicate event_id.")
            timeline_ids.add(event_id)
            event_type = event.get("event_type")
            if (
                not isinstance(event_type, str)
                or event_type not in SUPPORTED_TIMELINE_EVENTS
            ):
                errors.append(f"{event_prefix} has an unsupported fixture event_type.")
            bar, beat = event.get("bar"), event.get("beat")
            if not _positive_int(bar) or (_positive_int(bars) and bar > bars):
                errors.append(f"{event_prefix}.bar is outside the composition.")
            if not _positive_int(beat) or (
                valid_meter and isinstance(beat, int) and beat > meter[0]
            ):
                errors.append(f"{event_prefix}.beat is outside the authored meter.")
            if event_type == "visual_event":
                target_layer_id = event.get("target_layer_id")
                if (
                    not isinstance(target_layer_id, str)
                    or target_layer_id not in layer_ids
                ):
                    errors.append(f"{event_prefix} references a missing target layer.")
                visual_action = event.get("visual_action")
                if (
                    not isinstance(visual_action, str)
                    or visual_action not in EXECUTABLE_VISUAL_ACTIONS
                ):
                    errors.append(
                        f"{event_prefix} uses an action not executable in the current application."
                    )
                if not isinstance(event.get("payload", {}), dict):
                    errors.append(f"{event_prefix}.payload must be an object.")

        acceptance = case.get("acceptance")
        if not isinstance(acceptance, list) or not acceptance:
            errors.append(f"{prefix}.acceptance must be a non-empty list.")
        elif any(not isinstance(item, str) or not item.strip() for item in acceptance):
            errors.append(f"{prefix}.acceptance entries must be non-empty strings.")

    if len(ids) != len(set(ids)):
        errors.append("case IDs must be unique.")
    missing, extra = REQUIRED_CASE_IDS - set(ids), set(ids) - REQUIRED_CASE_IDS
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
    manifest_path = (
        args.manifest.relative_to(ROOT)
        if args.manifest.is_relative_to(ROOT)
        else args.manifest
    )
    print(f"Validated {len(payload['cases'])} Artistic QA cases from {manifest_path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
