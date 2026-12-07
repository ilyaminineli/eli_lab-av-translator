from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from core.performance_timeline import PerformanceTimeline
from core.project_manager import ProjectManager
from core.visual_variation import VisualMotifVariation
from scripts.generate_artistic_qa_projects import build_project_file, load_manifest
from scripts.validate_artistic_qa import validate_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = REPO_ROOT / "tests" / "fixtures" / "artistic_qa" / "manifest.json"


@pytest.fixture(scope="module")
def manifest() -> dict:
    return load_manifest(MANIFEST_PATH)


def test_artistic_qa_manifest_covers_all_five_rehearsal_families(manifest: dict) -> None:
    assert validate_manifest(manifest) == []
    assert len(manifest["cases"]) == 5
    assert {case["category"] for case in manifest["cases"]} == {
        "complex-idm",
        "slow-ambient",
        "high-contrast-polymetric",
        "motif-lineage-return",
        "multi-layer-live-set",
    }


@pytest.mark.parametrize(
    "case_id",
    [
        "01-complex-idm",
        "02-ambient-plateau",
        "03-polymetric-contrast",
        "04-motif-breakdown-return",
        "05-live-multilayer-set",
    ],
)
def test_artistic_qa_case_builds_and_round_trips_native_project(
    case_id: str,
    manifest: dict,
    tmp_path: Path,
) -> None:
    case = next(item for item in manifest["cases"] if item["id"] == case_id)
    project_path = tmp_path / f"{case_id}.eliav"
    video_dir = tmp_path / "synthetic-footage"

    result = build_project_file(case, project_path, video_dir=video_dir)
    restored, decks = ProjectManager().load(project_path)

    assert Path(result["project_path"]) == project_path.resolve()
    assert restored.name == case["title"]
    assert restored.width == 1920
    assert restored.height == 1080
    assert restored.fps == 60
    assert len(restored.layers) == len(case["visual"]["layers"])
    assert len(restored.visual_motifs) == len(case["visual"].get("motifs", []))
    assert len(restored.motion_gestures) == len(case["visual"].get("gestures", []))
    assert len(restored.visual_patterns) == len(case["visual"].get("patterns", []))

    for spec in case["visual"]["layers"]:
        layer = restored.get_layer(spec["id"])
        assert layer is not None
        assert layer.visual_object_id == spec["object_id"]
        visual_object = restored.visual_object_for_layer(layer.id)
        assert visual_object is not None
        assert visual_object.object_id == spec["object_id"]
        assert visual_object.role == spec.get("role", "unassigned")
        if spec.get("motif_id"):
            assert visual_object.lineage.motif_id == spec["motif_id"]
        if spec.get("lineage", {}).get("source_object_ids"):
            assert visual_object.lineage.source_object_ids == spec["lineage"]["source_object_ids"]

    app_state = ProjectManager()
    app_state.load(project_path)
    saved_app_state = app_state.last_app_state
    performance = saved_app_state["performance_settings"]
    assert performance["transport"]["bpm"] == case["music"]["bpm"]
    timeline = PerformanceTimeline()
    timeline.load_dict(performance["performance_timeline"])
    assert len(timeline.events) == len(case["timeline"])

    if case_id == "05-live-multilayer-set":
        assert {item["id"] for item in decks} == {
            "deck_a", "deck_b", "deck_c", "deck_d"
        }
        assert all(item["path"].endswith(".mp4") for item in decks)
        assert sum(layer.source_type == "video" for layer in restored.layers) == 4

    if case_id == "04-motif-breakdown-return":
        motif_id = "motif-fracture-memory"
        realizations = restored.get_visual_objects_for_motif(motif_id)
        assert len(realizations) == 5
        assert len({item.object_id for item in realizations}) == 5
        return_object = restored.get_visual_object("obj-motif-return")
        assert return_object is not None
        assert return_object.lineage.origin == "motif_return"
        assert set(return_object.lineage.source_object_ids) == {
            "obj-motif-fragment-a",
            "obj-motif-fragment-b",
            "obj-motif-fragment-c",
        }
        variation_path = Path(str(result["variation_path"]))
        variation = VisualMotifVariation.from_dict(
            json.loads(variation_path.read_text(encoding="utf-8"))
        )
        assert variation.motif_id == motif_id
        assert variation.source_object_id == "obj-motif-original"
        assert variation.seed == VisualMotifVariation.from_dict(
            json.loads(variation_path.read_text(encoding="utf-8"))
        ).seed
    else:
        assert result["variation_path"] is None


def test_visual_timeline_fixtures_use_only_currently_executable_actions(
    manifest: dict,
) -> None:
    supported = {"reveal", "conceal", "fade", "move", "rotate"}
    for case in manifest["cases"]:
        for cue in case["timeline"]:
            if cue["event_type"] == "visual_event":
                assert cue["visual_action"] in supported


def test_motif_variation_sidecar_is_reproducible(
    manifest: dict,
    tmp_path: Path,
) -> None:
    case = next(
        item for item in manifest["cases"] if item["id"] == "04-motif-breakdown-return"
    )
    first = build_project_file(
        case, tmp_path / "first.eliav", video_dir=tmp_path / "media-a"
    )
    second = build_project_file(
        case, tmp_path / "second.eliav", video_dir=tmp_path / "media-b"
    )
    first_data = json.loads(Path(str(first["variation_path"])).read_text(encoding="utf-8"))
    second_data = json.loads(Path(str(second["variation_path"])).read_text(encoding="utf-8"))
    assert first_data == second_data



def test_validator_rejects_overlapping_musical_sections(manifest: dict) -> None:
    invalid = deepcopy(manifest)
    case = invalid["cases"][0]
    case["music"]["sections"][1]["start_bar"] = 16

    errors = validate_manifest(invalid)

    assert any("overlaps" in error for error in errors)


def test_validator_rejects_events_outside_the_composition(manifest: dict) -> None:
    invalid = deepcopy(manifest)
    case = invalid["cases"][0]
    case["timeline"][0]["bar"] = case["music"]["bars"] + 1

    errors = validate_manifest(invalid)

    assert any(".bar is outside the composition" in error for error in errors)


def test_validator_requires_a_reviewable_visual_brief(manifest: dict) -> None:
    invalid = deepcopy(manifest)
    case = invalid["cases"][0]
    case["visual"]["figure_ground"] = " "
    case["acceptance"] = []

    errors = validate_manifest(invalid)

    assert any("visual.figure_ground" in error for error in errors)
    assert any(".acceptance must be a non-empty list" in error for error in errors)


def test_validator_rejects_video_layers_without_deck_assets(manifest: dict) -> None:
    invalid = deepcopy(manifest)
    case = invalid["cases"][-1]
    case["visual"]["layers"][0]["deck_id"] = "deck_missing"

    errors = validate_manifest(invalid)

    assert any("references a missing video deck" in error for error in errors)



def test_validator_reports_malformed_enum_types_without_crashing(manifest: dict) -> None:
    invalid = deepcopy(manifest)
    case = invalid["cases"][0]
    case["visual"]["layers"][0]["source"] = []
    case["visual"]["patterns"][0]["cycle_unit"] = []
    cue = case["timeline"][0]
    cue["event_type"] = "visual_event"
    cue["target_layer_id"] = []
    cue["visual_action"] = []

    errors = validate_manifest(invalid)

    assert any("unsupported source" in error for error in errors)
    assert any("invalid cycle unit/time basis" in error for error in errors)
    assert any("missing target layer" in error for error in errors)
    assert any("not executable" in error for error in errors)
