from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from config import DEFAULT_CANVAS_HEIGHT, DEFAULT_CANVAS_WIDTH, DEFAULT_FPS, VID_DECK_IDS
from core.composition import Composition, Layer
from core.performance_timeline import PerformanceTimeline, PerformanceTimelineEvent
from core.project_manager import ProjectManager
from core.visual_grammar import MotionGesture, VisualPattern, VisualPatternStep
from core.visual_model import (
    VisualEvent,
    VisualIdentity,
    VisualLineage,
    VisualMotif,
    VisualObject,
)
from core.visual_variation import (
    VisualMotifVariation,
    VisualVariationEngine,
    VisualVariationRule,
)
from generators.catalog import default_generator_settings, normalize_settings

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "tests" / "fixtures" / "artistic_qa" / "manifest.json"
DEFAULT_OUTPUT = ROOT / "artistic-qa" / "projects"
DEFAULT_VIDEO_DIR = ROOT / "test-footage"


def load_manifest(path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("Artistic QA manifest must contain a root object with cases.")
    return payload


def _build_motifs(composition: Composition, values: list[dict[str, Any]]) -> None:
    for value in values:
        identity = VisualIdentity(**value.get("identity", {}))
        motif = VisualMotif(
            motif_id=value["motif_id"],
            name=value.get("name", "Artistic QA motif"),
            family=value.get("family", "composite"),
            identity=identity,
            parameters=dict(value.get("parameters", {})),
            description=value.get("description", ""),
            invariants=dict(value.get("invariants", {})),
            allowed_variations=list(value.get("allowed_variations", [])),
            seed=value.get("seed"),
        )
        composition.add_visual_motif(motif)


def _build_layer(layer_spec: dict[str, Any], composition: Composition) -> Layer:
    source = layer_spec["source"]
    generator_type = layer_spec.get("generator_type")
    if source == "generator":
        if not generator_type:
            raise ValueError(f"Generator layer {layer_spec['id']!r} has no generator_type.")
        settings = default_generator_settings(generator_type)
        settings.update(dict(layer_spec.get("settings", {})))
        settings = normalize_settings(generator_type, settings)
        source_id = f"generator:{layer_spec['id']}"
    elif source == "video":
        settings = {}
        generator_type = None
        source_id = str(layer_spec["deck_id"])
        if source_id not in VID_DECK_IDS:
            raise ValueError(f"Unsupported video deck ID: {source_id}")
    else:
        raise ValueError(f"Unsupported artistic QA source type: {source!r}")

    layer = Layer(
        id=str(layer_spec["id"]),
        visual_object_id=str(layer_spec["object_id"]),
        name=str(layer_spec.get("name", layer_spec["id"])),
        source_type=source,
        source_id=source_id,
        visible=bool(layer_spec.get("visible", True)),
        locked=bool(layer_spec.get("locked", False)),
        opacity=float(layer_spec.get("opacity", 1.0)),
        blend_mode=str(layer_spec.get("blend_mode", "normal")),
        position=tuple(layer_spec.get("position", [0.5, 0.5])),
        scale=tuple(layer_spec.get("scale", [1.0, 1.0])),
        rotation=float(layer_spec.get("rotation", 0.0)),
        z_index=int(layer_spec.get("z_index", len(composition.layers))),
        generator_type=generator_type,
        generator_settings=settings,
    )

    motif_id = layer_spec.get("motif_id")
    motif = composition.get_visual_motif(str(motif_id)) if motif_id else None
    if motif is not None:
        identity = VisualIdentity.from_dict(motif.identity.__dict__)
        material = str(layer_spec.get("material", "procedural"))
    else:
        primary = settings.get("primary_color", "") if settings else ""
        animation = settings.get("animation", "none") if settings else "none"
        identity = VisualIdentity(
            geometry_signature=str(generator_type or source),
            palette_identity=str(primary),
            motion_identity=str(animation),
            material_identity="procedural" if source == "generator" else "moving_image",
        )
        material = str(
            layer_spec.get("material", "procedural" if source == "generator" else "moving_image")
        )

    lineage_spec = layer_spec.get("lineage", {})
    lineage = VisualLineage(
        parent_object_id=lineage_spec.get("parent_object_id"),
        motif_id=motif_id,
        origin=str(lineage_spec.get("origin", "artistic_qa_authored")),
        source_object_ids=list(lineage_spec.get("source_object_ids", [])),
    )
    visual_object = VisualObject(
        object_id=layer.visual_object_id,
        layer_id=layer.id,
        role=str(layer_spec.get("role", "unassigned")),
        material=material,
        identity=identity,
        lineage=lineage,
    )
    composition.add_layer(layer, visual_object=visual_object)
    return layer


def _build_grammar(composition: Composition, visual: dict[str, Any]) -> None:
    for value in visual.get("gestures", []):
        composition.add_motion_gesture(
            MotionGesture(
                gesture_id=value["gesture_id"],
                name=value.get("name", "Artistic QA gesture"),
                kind=value.get("kind", "translate"),
                parameters=dict(value.get("parameters", {})),
                easing=value.get("easing", "linear"),
                reversible=bool(value.get("reversible", True)),
                revision=int(value.get("revision", 0)),
            )
        )
    for value in visual.get("patterns", []):
        steps = [
            VisualPatternStep(
                step_id=step["step_id"],
                gesture_id=step["gesture_id"],
                start_fraction=step.get("start_fraction", 0.0),
                duration_fraction=step.get("duration_fraction", 1.0),
                intensity=step.get("intensity", 1.0),
                group=step.get("group", ""),
            )
            for step in value.get("steps", [])
        ]
        composition.add_visual_pattern(
            VisualPattern(
                pattern_id=value["pattern_id"],
                name=value.get("name", "Artistic QA pattern"),
                family=value.get("family", "rotating_cycle"),
                cycle_length=value.get("cycle_length", 1.0),
                cycle_unit=value.get("cycle_unit", "seconds"),
                timing_basis=value.get("timing_basis", "visual_clock"),
                phase=value.get("phase", 0.0),
                steps=steps,
                seed=value.get("seed"),
                revision=int(value.get("revision", 0)),
            )
        )


def _build_timeline(case: dict[str, Any], composition: Composition) -> PerformanceTimeline:
    timeline = PerformanceTimeline()
    layer_by_id = {layer.id: layer for layer in composition.layers}
    for cue in case.get("timeline", []):
        event_type = cue["event_type"]
        payload: dict[str, object] = {}
        if event_type == "visual_event":
            layer = layer_by_id[str(cue["target_layer_id"])]
            visual_event = VisualEvent(
                event_type=str(cue["visual_action"]),
                object_id=layer.visual_object_id,
                time_domain="bar_beat",
                position={
                    "bar": int(cue["bar"]),
                    "beat": float(cue["beat"]),
                },
                payload=dict(cue.get("payload", {})),
                source_id="artistic_qa_fixture",
                sequence=len(timeline.events) + 1,
                event_id=f"visual-{cue['event_id']}",
            )
            payload = {"event": visual_event.to_dict()}
        timeline.add_event(
            PerformanceTimelineEvent(
                event_id=str(cue["event_id"]),
                bar=int(cue["bar"]),
                beat=int(cue["beat"]),
                event_type=event_type,
                label=str(cue.get("label", cue["event_id"])),
                payload=payload,
            )
        )
    return timeline


def _write_variation_candidate(
    case: dict[str, Any],
    composition: Composition,
    destination: Path,
) -> Path | None:
    visual = case["visual"]
    raw_rules = visual.get("variation_rules", [])
    if not raw_rules:
        return None
    motif_id = str(visual.get("variation_motif_id", "motif-fracture-memory"))
    source_object_id = str(visual["variation_source_object_id"])
    motif = composition.get_visual_motif(motif_id)
    if motif is None:
        raise ValueError(f"Variation fixture references missing motif {motif_id!r}.")
    if composition.get_visual_object(source_object_id) is None:
        raise ValueError(f"Variation fixture references missing object {source_object_id!r}.")
    rules = [VisualVariationRule(**rule) for rule in raw_rules]
    pattern = next(iter(composition.visual_patterns.values()), None)
    candidate = VisualVariationEngine().generate_candidate(
        motif,
        source_object_id,
        rules,
        pattern=pattern,
        seed_salt=int(visual.get("variation_seed_salt", 0)),
    )
    path = destination.with_suffix(".variation.json")
    path.write_text(
        json.dumps(candidate.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def build_project_file(
    case: dict[str, Any],
    output_path: Path,
    *,
    video_dir: Path = DEFAULT_VIDEO_DIR,
) -> dict[str, str | None]:
    output_path = output_path.expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    video_dir = video_dir.expanduser().resolve()

    music = case["music"]
    composition = Composition(
        name=str(case["title"]),
        width=DEFAULT_CANVAS_WIDTH,
        height=DEFAULT_CANVAS_HEIGHT,
        fps=DEFAULT_FPS,
        background="#08090b",
    )
    _build_motifs(composition, case["visual"].get("motifs", []))
    for layer_spec in case["visual"]["layers"]:
        _build_layer(layer_spec, composition)
    _build_grammar(composition, case["visual"])
    timeline = _build_timeline(case, composition)

    deck_states: list[dict[str, Any]] = []
    for asset in case.get("video_assets", []):
        deck_id = str(asset["deck_id"])
        if deck_id not in VID_DECK_IDS:
            raise ValueError(f"Unsupported video deck ID: {deck_id}")
        asset_path = (video_dir / str(asset["filename"])).resolve()
        deck_states.append(
            {
                "id": deck_id,
                "path": str(asset_path),
                "asset_id": f"artistic-qa-{asset['filename']}",
                "collection_id": "artistic-qa-synthetic",
                "segment_start": float(asset.get("segment_start", 0.0)),
                "segment_end": asset.get("segment_end"),
                "loop": bool(asset.get("loop", True)),
                "playing": True,
                "locked": False,
            }
        )

    app_state = {
        "performance_settings": {
            "transport": {
                "bpm": float(music["bpm"]),
                "beats_per_bar": int(music["meter"][0]),
                "phrase_bars": 4,
                "running": False,
                "paused": False,
            },
            "performance_timeline": timeline.to_dict(),
        }
    }
    ProjectManager().save(
        output_path,
        composition,
        decks=deck_states,
        app_state=app_state,
    )
    variation_path = _write_variation_candidate(case, composition, output_path)
    return {
        "project_path": str(output_path),
        "variation_path": str(variation_path) if variation_path else None,
    }


def ensure_synthetic_video_assets(video_dir: Path) -> None:
    expected = ("test-red.mp4", "test-green.mp4", "test-blue.mp4", "test-yellow.mp4")
    if all((video_dir / name).is_file() for name in expected):
        return
    generator = Path(__file__).with_name("generate_test_videos.py")
    subprocess.run(
        [sys.executable, str(generator), "--output", str(video_dir)],
        check=True,
        cwd=ROOT,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Generate native AVTranslator .eliav rehearsal projects "
            "from the Artistic QA manifest."
        )
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--video-dir", type=Path, default=DEFAULT_VIDEO_DIR)
    parser.add_argument(
        "--skip-video-generation",
        action="store_true",
        help="Do not generate the synthetic four-deck test footage.",
    )
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    if not args.skip_video_generation:
        ensure_synthetic_video_assets(args.video_dir)
    args.output.mkdir(parents=True, exist_ok=True)

    for case in manifest["cases"]:
        result = build_project_file(
            case,
            args.output / f"{case['id']}.eliav",
            video_dir=args.video_dir,
        )
        print(f"Created {result['project_path']}")
        if result["variation_path"]:
            print(f"Created {result['variation_path']}")
    print(f"Generated {len(manifest['cases'])} rehearsal projects in {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
