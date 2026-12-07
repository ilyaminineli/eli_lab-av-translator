from __future__ import annotations

import math
from dataclasses import dataclass
from uuid import uuid4

from core.composition import Composition
from core.performance_timeline import MAX_TMLN_BR, PerformanceTimelineEvent
from core.visual_model import VisualEvent


@dataclass(frozen=True)
class VisualAuditionPlan:
    audition_id: str
    pattern_id: str
    target_object_id: str
    events: tuple[PerformanceTimelineEvent, ...]
    executable_steps: int
    marker_steps: int


def build_visual_pattern_audition(
    composition: Composition,
    pattern_id: str,
    target_object_id: str,
    *,
    start_bar: int = 1,
    start_beat: int = 1,
    beats_per_bar: int = 4,
) -> VisualAuditionPlan:
    """Translate a visual pattern into bounded, one-shot authored timeline cues.

    Only translate, rotate and opacity gestures currently map to executable
    layer mutations. Other gesture kinds become explicit hold markers. Easing
    and duration are retained as cue metadata but are not interpolated by the
    current one-shot Performance Timeline executor.
    """
    pattern = composition.get_visual_pattern(pattern_id)
    if pattern is None:
        raise ValueError(f"Unknown visual pattern: {pattern_id!r}")
    pattern.normalize()
    if pattern.timing_basis != "authored_music" or pattern.cycle_unit not in {
        "beats",
        "bars",
    }:
        raise ValueError(
            "Live pattern audition currently requires authored musical beats or bars."
        )
    if not pattern.steps:
        raise ValueError("The selected visual pattern has no steps to audition.")
    if (
        isinstance(start_bar, bool)
        or not isinstance(start_bar, int)
        or not 1 <= start_bar <= MAX_TMLN_BR
    ):
        raise ValueError("Audition start bar is outside the permitted timeline range.")
    if (
        isinstance(beats_per_bar, bool)
        or not isinstance(beats_per_bar, int)
        or not 1 <= beats_per_bar <= 16
    ):
        raise ValueError("Audition beats per bar must be between 1 and 16.")
    if (
        isinstance(start_beat, bool)
        or not isinstance(start_beat, int)
        or not 1 <= start_beat <= beats_per_bar
    ):
        raise ValueError("Audition start beat is outside the current meter.")

    visual_object = composition.get_visual_object(target_object_id)
    if visual_object is None:
        raise KeyError(f"Unknown visual object: {target_object_id}")
    layer = composition.get_layer(visual_object.layer_id)
    if layer is None or layer.visual_object_id != visual_object.object_id:
        raise RuntimeError("Audition target has no valid layer association.")
    if layer.locked:
        raise PermissionError(f"Audition target layer {layer.id!r} is locked.")

    beats_per_cycle = (
        pattern.cycle_length
        if pattern.cycle_unit == "beats"
        else pattern.cycle_length * beats_per_bar
    )
    base_beat = (start_bar - 1) * beats_per_bar + (start_beat - 1)
    ordered_steps: list[tuple[int, int, object, object]] = []
    for index, step in enumerate(pattern.steps):
        gesture = composition.get_motion_gesture(step.gesture_id)
        if gesture is None:
            raise ValueError(
                f"Pattern step {step.step_id!r} references a missing gesture."
            )
        gesture.normalize()
        phase_fraction = (step.start_fraction + pattern.phase) % 1.0
        offset = math.floor(phase_fraction * beats_per_cycle + 0.5)
        absolute_beat = base_beat + offset
        bar = absolute_beat // beats_per_bar + 1
        beat = absolute_beat % beats_per_bar + 1
        if bar > MAX_TMLN_BR:
            raise ValueError("Audition cues exceed the permitted timeline range.")
        ordered_steps.append((absolute_beat, index, step, gesture))
    ordered_steps.sort(key=lambda item: (item[0], item[1]))

    audition_id = uuid4().hex
    events: list[PerformanceTimelineEvent] = []
    state = {
        "position": tuple(layer.position),
        "rotation": float(layer.rotation),
        "opacity": float(layer.opacity),
    }
    executable = 0
    markers = 0
    for absolute_beat, index, step, gesture in ordered_steps:
        bar = absolute_beat // beats_per_bar + 1
        beat = absolute_beat % beats_per_bar + 1
        payload: dict[str, object] = {
            "audition_id": audition_id,
            "pattern_id": pattern.pattern_id,
            "step_id": step.step_id,
            "duration_fraction": step.duration_fraction,
            "intensity": step.intensity,
            "easing": gesture.easing,
        }
        event_type = "hold"
        if gesture.kind == "translate":
            params = gesture.parameters
            x, y = params.get("x"), params.get("y")
            dx, dy = params.get("dx", 0.0), params.get("dy", 0.0)
            has_absolute = "x" in params or "y" in params
            has_delta = "dx" in params or "dy" in params
            if has_absolute and not _finite_pair(x, y):
                raise ValueError("Translate gesture requires finite x and y values together.")
            if has_delta and not _finite_pair(dx, dy):
                raise ValueError("Translate gesture dx/dy values must be finite numbers.")
            if has_absolute or has_delta:
                if has_absolute:
                    target_position = (float(x), float(y))
                    next_position = (
                        state["position"][0]
                        + (target_position[0] - state["position"][0]) * step.intensity,
                        state["position"][1]
                        + (target_position[1] - state["position"][1]) * step.intensity,
                    )
                else:
                    next_position = (
                        state["position"][0] + float(dx) * step.intensity,
                        state["position"][1] + float(dy) * step.intensity,
                    )
                if not all(-4.0 <= value <= 4.0 for value in next_position):
                    raise ValueError(
                        "Translate audition coordinates must remain within [-4, 4]."
                    )
                if any(
                    abs(next_value - current_value) > 0.25
                    for next_value, current_value in zip(
                        next_position, state["position"], strict=True
                    )
                ):
                    raise ValueError(
                        "One-shot audition translation is limited to 0.25 per axis."
                    )
                state["position"] = next_position
                payload["position"] = list(next_position)
                event_type = "move"
        elif gesture.kind == "rotate":
            params = gesture.parameters
            if "rotation" in params:
                target_rotation = _finite_value(params["rotation"], "rotation")
                next_rotation = state["rotation"] + (
                    target_rotation - state["rotation"]
                ) * step.intensity
            else:
                delta = _finite_value(
                    params.get("degrees", params.get("angle", 0.0)),
                    "rotation degrees",
                )
                next_rotation = state["rotation"] + delta * step.intensity
            if not -3600.0 <= next_rotation <= 3600.0:
                raise ValueError("Rotate audition must remain within ±3600 degrees.")
            if abs(next_rotation - state["rotation"]) > 180.0:
                raise ValueError(
                    "One-shot audition rotation is limited to 180 degrees."
                )
            state["rotation"] = next_rotation
            payload["rotation"] = next_rotation
            event_type = "rotate"
        elif gesture.kind == "opacity":
            target_opacity = _finite_value(
                gesture.parameters.get("opacity", state["opacity"]),
                "opacity",
            )
            if not 0.0 <= target_opacity <= 1.0:
                raise ValueError("Opacity audition target must be between 0 and 1.")
            next_opacity = state["opacity"] + (
                target_opacity - state["opacity"]
            ) * step.intensity
            state["opacity"] = next_opacity
            payload["opacity"] = next_opacity
            event_type = "fade"

        if event_type == "hold":
            markers += 1
            payload["marker_reason"] = (
                "authored hold" if gesture.kind == "hold"
                else f"no live executor for {gesture.kind}"
            )
        else:
            executable += 1

        visual_event = VisualEvent(
            event_type=event_type,
            object_id=visual_object.object_id,
            time_domain="bar_beat",
            position={"bar": bar, "beat": float(beat)},
            payload=payload,
            source_id="visual_pattern_audition",
            sequence=index,
        )
        label = f"{pattern.name} · {gesture.name}"[:80]
        events.append(
            PerformanceTimelineEvent(
                bar=bar,
                beat=beat,
                event_type="visual_event",
                label=label,
                payload={"event": visual_event.to_dict()},
            )
        )

    return VisualAuditionPlan(
        audition_id=audition_id,
        pattern_id=pattern.pattern_id,
        target_object_id=visual_object.object_id,
        events=tuple(events),
        executable_steps=executable,
        marker_steps=markers,
    )


def _finite_value(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Audition {label} must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"Audition {label} must be finite.")
    return result


def _finite_pair(first: object, second: object) -> bool:
    if first is None or second is None:
        return False
    if isinstance(first, bool) or isinstance(second, bool):
        return False
    if not isinstance(first, (int, float)) or not isinstance(second, (int, float)):
        return False
    return math.isfinite(float(first)) and math.isfinite(float(second))
