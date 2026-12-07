from __future__ import annotations

import math
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field

from core.composition import Layer
from core.layer_manager import LayerManager
from core.visual_grammar import MotionGesture

MAX_AUDITION_RESTORE_FIELDS = 8
MAX_AUDITION_PATTERN_STATES = 256


@dataclass
class VisualPatternControlState:
    """Ephemeral performer controls; runtime state is never serialized."""

    enabled: bool = True
    hold: bool = False
    frozen: bool = False
    active_layer_id: str | None = None
    restore_values: dict[str, object] = field(default_factory=dict)
    expected_values: dict[str, object] = field(default_factory=dict)
    last_result: str = ""


class VisualPatternAuditionService:
    """One-shot artist audition using existing LayerManager mutations.

    This service creates no clock, timer, event queue or background playback.
    Pattern cycle timing remains authored data. An audition applies one selected
    gesture immediately and may be cancelled back to its pre-audition values.
    """

    def __init__(
        self,
        layer_manager: LayerManager,
        *,
        on_manual_override: Callable[[str, set[str]], None] | None = None,
    ) -> None:
        self.layer_manager = layer_manager
        self.on_manual_override = on_manual_override
        self._states: dict[str, VisualPatternControlState] = {}

    @property
    def composition(self):
        return self.layer_manager.composition

    def set_layer_manager(self, layer_manager: LayerManager) -> None:
        """Rebind after project/session replacement; discard stale runtime state."""
        self.layer_manager = layer_manager
        self._states.clear()

    def state(self, pattern_id: str) -> VisualPatternControlState:
        if self.composition.get_visual_pattern(pattern_id) is None:
            raise KeyError(f"Unknown visual pattern: {pattern_id}")
        if pattern_id not in self._states:
            if len(self._states) >= MAX_AUDITION_PATTERN_STATES:
                raise ValueError(
                    f"Audition state is limited to {MAX_AUDITION_PATTERN_STATES} patterns."
                )
            self._states[pattern_id] = VisualPatternControlState()
        return self._states[pattern_id]

    def set_controls(
        self,
        pattern_id: str,
        *,
        enabled: bool | None = None,
        hold: bool | None = None,
        frozen: bool | None = None,
    ) -> VisualPatternControlState:
        state = self.state(pattern_id)
        for name, value in (("enabled", enabled), ("hold", hold), ("frozen", frozen)):
            if value is not None and not isinstance(value, bool):
                raise ValueError(f"Visual pattern {name} control must be boolean.")
        if enabled is False:
            state.enabled = False
            if state.restore_values:
                try:
                    self.cancel(pattern_id)
                except Exception as exc:
                    state.last_result = f"disabled; restoration blocked: {exc}"
                    raise
        elif enabled is not None:
            state.enabled = enabled
        if hold is not None:
            state.hold = hold
        if frozen is not None:
            state.frozen = frozen
        state.last_result = (
            "disabled" if not state.enabled
            else "held" if state.hold
            else "frozen" if state.frozen
            else "ready"
        )
        return state

    def audition_step(
        self,
        pattern_id: str,
        object_id: str,
        step_id: str | None = None,
    ) -> Layer:
        state = self.state(pattern_id)
        if not state.enabled:
            raise PermissionError("Visual pattern audition is disabled.")
        if state.hold:
            raise PermissionError("Visual pattern audition is held.")
        if state.frozen:
            raise PermissionError("Visual pattern audition is frozen.")

        pattern = self.composition.get_visual_pattern(pattern_id)
        if pattern is None:
            raise KeyError(f"Unknown visual pattern: {pattern_id}")
        if not pattern.steps:
            raise ValueError("The selected visual pattern has no auditionable steps.")
        step = (
            next((item for item in pattern.steps if item.step_id == step_id), None)
            if step_id is not None
            else pattern.steps[0]
        )
        if step is None:
            raise KeyError(f"Unknown visual pattern step: {step_id}")

        gesture = self.composition.get_motion_gesture(step.gesture_id)
        if gesture is None:
            raise RuntimeError(
                f"Visual pattern step references missing gesture {step.gesture_id!r}."
            )
        visual_object = self.composition.get_visual_object(object_id)
        if visual_object is None:
            raise KeyError(f"Unknown visual object: {object_id}")
        layer = self.composition.get_layer(visual_object.layer_id)
        if layer is None:
            raise RuntimeError("The selected visual object has no current Layer.")
        if layer.locked:
            raise PermissionError(f"Layer {layer.id!r} is locked.")
        if state.active_layer_id not in {None, layer.id}:
            raise RuntimeError(
                "Cancel or restore the current audition before targeting another Layer."
            )

        changes = self._gesture_changes(gesture, layer, step.intensity)
        if not changes:
            state.last_result = f"{gesture.name} · hold/no-op"
            return layer

        if self.on_manual_override is not None:
            self.on_manual_override(layer.id, set(changes))
            # The override callback may restore an automation baseline through
            # LayerManager, replacing the live Layer instance. Re-read before
            # computing the candidate and the cancellation snapshot.
            layer = self.composition.get_layer(layer.id)
            if layer is None:
                raise KeyError(
                    "The audition target Layer was removed by its override callback."
                )
            if layer.locked:
                raise PermissionError(f"Layer {layer.id!r} is locked.")

        # A later operator edit supersedes the old audition snapshot for that
        # field. Re-auditioning then uses the operator's value as its new baseline.
        for field_name, expected in list(state.expected_values.items()):
            if getattr(layer, field_name) != expected:
                state.restore_values.pop(field_name, None)
                state.expected_values.pop(field_name, None)

        changes = self._gesture_changes(gesture, layer, step.intensity)
        baseline = {
            name: deepcopy(getattr(layer, name))
            for name in changes
            if name not in state.restore_values
        }
        if len(set(state.restore_values) | set(baseline)) > MAX_AUDITION_RESTORE_FIELDS:
            raise ValueError(
                f"An audition may preserve at most {MAX_AUDITION_RESTORE_FIELDS} fields."
            )
        updated = self.layer_manager.update_layer(
            layer.id,
            operation="pattern_audition",
            respect_lock=True,
            **changes,
        )
        if state.active_layer_id is None:
            state.active_layer_id = layer.id
        state.restore_values.update(baseline)
        for field_name in changes:
            state.expected_values[field_name] = deepcopy(
                getattr(updated, field_name)
            )
        state.last_result = f"auditioned {gesture.name}"
        return updated

    def cancel(self, pattern_id: str) -> bool:
        state = self.state(pattern_id)
        if not state.restore_values:
            state.active_layer_id = None
            state.last_result = "nothing to restore"
            return False
        layer_id = state.active_layer_id
        if not layer_id:
            raise RuntimeError("Audition restoration has no target Layer.")
        layer = self.composition.get_layer(layer_id)
        if layer is None:
            raise KeyError(f"Audition target Layer was removed: {layer_id}")
        if layer.locked:
            raise PermissionError(
                f"Cannot restore audition state because Layer {layer_id!r} is locked."
            )
        restore_changes: dict[str, object] = {}
        preserved_fields: list[str] = []
        for field_name, baseline in state.restore_values.items():
            expected = state.expected_values.get(field_name)
            if expected is not None and getattr(layer, field_name) == expected:
                restore_changes[field_name] = deepcopy(baseline)
            else:
                preserved_fields.append(field_name)

        restored = None
        if restore_changes:
            if self.on_manual_override is not None:
                self.on_manual_override(layer_id, set(restore_changes))
                # The override callback can restore a temporary automation
                # baseline and replace the Layer. Recheck before applying undo.
                layer = self.composition.get_layer(layer_id)
                if layer is None:
                    raise KeyError(
                        f"Audition target Layer was removed during restore: {layer_id}"
                    )
                if layer.locked:
                    raise PermissionError(
                        f"Cannot restore audition state because Layer {layer_id!r} is locked."
                    )
                for field_name in tuple(restore_changes):
                    expected = state.expected_values.get(field_name)
                    if getattr(layer, field_name) != expected:
                        restore_changes.pop(field_name)
                        preserved_fields.append(field_name)
            if restore_changes:
                restored = self.layer_manager.update_layer(
                    layer_id,
                    operation="pattern_audition_restore",
                    respect_lock=True,
                    **restore_changes,
                )
        state.restore_values.clear()
        state.expected_values.clear()
        state.active_layer_id = None
        state.last_result = (
            "cancelled; preserved later operator changes"
            if preserved_fields
            else "cancelled and restored"
        )
        return bool(restore_changes or preserved_fields) and (
            restored is not None or not restore_changes
        )

    @staticmethod
    def _gesture_changes(
        gesture: MotionGesture,
        layer: Layer,
        intensity: float,
    ) -> dict[str, object]:
        values = dict(gesture.parameters)
        amount = max(0.0, min(1.0, float(intensity)))
        if gesture.kind == "hold":
            return {}
        if gesture.kind == "translate":
            dx = VisualPatternAuditionService._number(values.get("dx", 0.0), "dx")
            dy = VisualPatternAuditionService._number(values.get("dy", 0.0), "dy")
            if abs(dx) > 0.25 or abs(dy) > 0.25:
                raise ValueError(
                    "One-shot audition translation is limited to 0.25 per axis."
                )
            return {
                "position": (
                    max(0.0, min(1.0, layer.position[0] + dx * amount)),
                    max(0.0, min(1.0, layer.position[1] + dy * amount)),
                )
            }
        if gesture.kind == "rotate":
            angle = VisualPatternAuditionService._number(
                values.get("degrees", values.get("angle", 0.0)), "rotation"
            )
            if abs(angle) > 180.0:
                raise ValueError(
                    "One-shot audition rotation is limited to 180 degrees."
                )
            rotation = layer.rotation + angle * amount
            if not -3600.0 <= rotation <= 3600.0:
                raise ValueError("Audition rotation exceeds the permitted range.")
            return {"rotation": rotation}
        if gesture.kind == "scale":
            factor = VisualPatternAuditionService._number(
                values.get("factor", 1.0), "scale factor"
            )
            if not 0.5 <= factor <= 2.0:
                raise ValueError(
                    "One-shot audition scale factor must be between 0.5 and 2.0."
                )
            factor = 1.0 + (factor - 1.0) * amount
            result = (layer.scale[0] * factor, layer.scale[1] * factor)
            if not all(0.001 <= item <= 100.0 for item in result):
                raise ValueError("Audition scale exceeds the permitted range.")
            return {"scale": result}
        if gesture.kind == "opacity":
            target = VisualPatternAuditionService._number(
                values.get("opacity", values.get("target", layer.opacity)),
                "opacity",
            )
            if not 0.0 <= target <= 1.0:
                raise ValueError("Audition opacity must be between 0 and 1.")
            return {"opacity": layer.opacity + (target - layer.opacity) * amount}
        raise ValueError(
            f"Gesture kind {gesture.kind!r} has no safe one-shot audition mapping yet."
        )

    @staticmethod
    def _number(value: object, label: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Audition {label} must be numeric.")
        result = float(value)
        if not math.isfinite(result):
            raise ValueError(f"Audition {label} must be finite.")
        return result
