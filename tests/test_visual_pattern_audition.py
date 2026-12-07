from __future__ import annotations

import pytest

from core.composition import Composition, Layer
from core.layer_manager import LayerManager
from core.visual_grammar import MotionGesture, VisualPattern, VisualPatternStep
from core.visual_pattern_audition import VisualPatternAuditionService


def _service():
    composition = Composition()
    layer = Layer(
        id="audition-layer",
        visual_object_id="audition-object",
        source_type="video",
        source_id="source",
        position=(0.5, 0.5),
    )
    composition.add_layer(layer)
    composition.add_motion_gesture(
        MotionGesture(
            gesture_id="translate-right",
            name="Translate right",
            kind="translate",
            parameters={"dx": 0.2, "dy": -0.1},
        )
    )
    composition.add_visual_pattern(
        VisualPattern(
            pattern_id="audition-pattern",
            name="Audition",
            family="rotating_cycle",
            cycle_length=4,
            cycle_unit="bars",
            timing_basis="authored_music",
            steps=[
                VisualPatternStep(
                    step_id="audition-step",
                    gesture_id="translate-right",
                    start_fraction=0.0,
                    duration_fraction=0.25,
                    intensity=0.5,
                )
            ],
        )
    )
    return composition, layer, VisualPatternAuditionService(LayerManager(composition))


def test_one_shot_audition_uses_layer_manager_and_cancel_restores_original_state():
    composition, layer, service = _service()
    updated = service.audition_step(
        "audition-pattern",
        "audition-object",
        "audition-step",
    )

    assert updated.position == pytest.approx((0.6, 0.45))
    assert service.state("audition-pattern").active_layer_id == layer.id
    assert service.cancel("audition-pattern") is True
    assert composition.get_layer(layer.id).position == (0.5, 0.5)
    assert service.state("audition-pattern").restore_values == {}


@pytest.mark.parametrize(
    "control,expected",
    [
        ({"enabled": False}, "disabled"),
        ({"hold": True}, "held"),
        ({"frozen": True}, "frozen"),
    ],
)
def test_enable_hold_and_freeze_controls_gate_audition(control, expected):
    _, _, service = _service()
    state = service.set_controls("audition-pattern", **control)
    assert state.last_result == expected
    with pytest.raises(PermissionError):
        service.audition_step(
            "audition-pattern",
            "audition-object",
            "audition-step",
        )


def test_disabling_pattern_restores_an_active_audition():
    composition, layer, service = _service()
    service.audition_step("audition-pattern", "audition-object")
    service.set_controls("audition-pattern", enabled=False)

    assert composition.get_layer(layer.id).position == (0.5, 0.5)
    assert service.state("audition-pattern").enabled is False
    assert service.state("audition-pattern").active_layer_id is None


def test_locked_layer_rejects_audition_and_cannot_be_unlocked_by_restore():
    composition, layer, service = _service()
    service.audition_step("audition-pattern", "audition-object")
    composition.get_layer(layer.id).locked = True

    with pytest.raises(PermissionError, match="locked"):
        service.audition_step("audition-pattern", "audition-object")
    with pytest.raises(PermissionError, match="locked"):
        service.cancel("audition-pattern")

    assert composition.get_layer(layer.id).locked is True


def test_audition_cannot_silently_switch_target_before_restoration():
    composition, layer, service = _service()
    other = Layer(
        id="other-layer",
        visual_object_id="other-object",
        source_type="video",
        source_id="other",
    )
    composition.add_layer(other)
    service.audition_step("audition-pattern", "audition-object")

    with pytest.raises(RuntimeError, match="Cancel or restore"):
        service.audition_step("audition-pattern", "other-object")


def test_pattern_audition_is_manual_and_does_not_add_a_scheduler_or_timeline():
    composition, _, service = _service()
    service.audition_step("audition-pattern", "audition-object")

    assert not hasattr(service, "tick")
    assert not hasattr(service, "queue")
    assert (
        composition.get_visual_pattern("audition-pattern").timing_basis
        == "authored_music"
    )


def test_manual_override_callback_runs_before_audition_snapshot_and_restore():
    composition, layer, _ = _service()
    manager = LayerManager(composition)
    notifications = []

    def prepare_manual(layer_id: str, fields: set[str]) -> None:
        notifications.append((layer_id, set(fields)))
        # Model an automation baseline restoration that replaces the live Layer.
        manager.update_layer(layer_id, position=(0.4, 0.55))

    service = VisualPatternAuditionService(
        manager,
        on_manual_override=prepare_manual,
    )
    service.audition_step("audition-pattern", "audition-object")

    assert notifications == [(layer.id, {"position"})]
    assert composition.get_layer(layer.id).position == pytest.approx((0.5, 0.5))
    service.cancel("audition-pattern")
    assert notifications == [
        (layer.id, {"position"}),
        (layer.id, {"position"}),
    ]
    assert composition.get_layer(layer.id).position == pytest.approx((0.4, 0.55))


@pytest.mark.parametrize(
    "kind,parameters",
    [
        ("translate", {"dx": 0.26, "dy": 0.0}),
        ("rotate", {"degrees": 181.0}),
        ("scale", {"factor": 2.01}),
    ],
)
def test_one_shot_audition_rejects_high_motion_parameters(kind, parameters):
    composition, layer, _ = _service()
    composition.motion_gestures["translate-right"].kind = kind
    composition.motion_gestures["translate-right"].parameters = parameters

    with pytest.raises(ValueError, match="One-shot audition"):
        VisualPatternAuditionService(LayerManager(composition)).audition_step(
            "audition-pattern",
            "audition-object",
            "audition-step",
        )

    assert composition.get_layer(layer.id).position == (0.5, 0.5)


def test_cancel_preserves_operator_edit_made_after_audition():
    composition, layer, service = _service()
    service.audition_step(
        "audition-pattern",
        "audition-object",
        "audition-step",
    )
    LayerManager(composition).update_layer(
        layer.id,
        position=(0.91, 0.18),
    )

    assert service.cancel("audition-pattern") is True
    assert composition.get_layer(layer.id).position == (0.91, 0.18)
    assert service.state("audition-pattern").restore_values == {}
    assert service.state("audition-pattern").expected_values == {}
    assert service.state("audition-pattern").last_result == (
        "cancelled; preserved later operator changes"
    )
