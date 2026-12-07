from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TriggerKind(str, Enum):
    AUTHORED_MUSIC_EVENT = "authored_music_event"
    COMPOSITION_REVISION = "composition_revision"
    PERFORMER_ACTION = "performer_action"
    SAFETY_OR_CAPABILITY_CHANGE = "safety_or_capability_change"
    PERCEPTUAL_CHANGE = "perceptual_change"
    BOUNDED_PLANNING_TICK = "bounded_planning_tick"
    AUDIO_FRAME = "audio_frame"
    RENDER_FRAME = "render_frame"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ExternalPlanningEvent:
    event_id: str
    kind: TriggerKind
    subtype: str
    source_class: str
    source_owner: str
    accepted: bool = True
    valid: bool = True
    duplicate: bool = False
    semantic_change: bool = True
    external_sequence: int = 0

    def __post_init__(self) -> None:
        for field_name in ("event_id", "subtype", "source_class", "source_owner"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip() or len(value) > 256:
                raise ValueError(f"{field_name} must be non-empty bounded text.")
        if not isinstance(self.kind, TriggerKind):
            object.__setattr__(self, "kind", TriggerKind(self.kind))
        for field_name in ("accepted", "valid", "duplicate", "semantic_change"):
            if not isinstance(getattr(self, field_name), bool):
                raise ValueError(f"{field_name} must be boolean.")
        if (
            isinstance(self.external_sequence, bool)
            or not isinstance(self.external_sequence, int)
            or self.external_sequence < 0
        ):
            raise ValueError("External sequence must be a non-negative integer.")


@dataclass(frozen=True)
class PlanningOpportunity:
    request_planning: bool
    event_id: str
    reason: str
    scheduler_owner: str
    hold_must_remain_available: bool = True


_AUTHORED_SUBTYPES = {
    "section_enter",
    "phrase_enter",
    "motif_enter",
    "score_cue",
    "track_start",
}
_PERFORMER_SUBTYPES = {
    "lock_change",
    "override_change",
    "freeze_change",
    "proposal_accept",
    "proposal_reject",
    "hold",
    "override_release",
    "safe_restore_request",
}
_SAFETY_SUBTYPES = {
    "safety_profile_change",
    "capability_change",
    "resource_pressure_band_change",
}


def classify_planning_event(event: ExternalPlanningEvent) -> PlanningOpportunity:
    """Classify an externally delivered event; never schedules or measures time."""
    def skip(reason: str) -> PlanningOpportunity:
        return PlanningOpportunity(False, event.event_id, reason, event.source_owner)

    if not event.accepted:
        return skip("event has not been accepted by its source owner")
    if not event.valid:
        return skip("event is invalid or expired according to its source owner")
    if event.duplicate:
        return skip("duplicate event ID")
    if not event.semantic_change:
        return skip("event does not represent a meaningful semantic change")

    if event.kind is TriggerKind.AUDIO_FRAME:
        return skip("raw audio frames do not trigger replanning")
    if event.kind is TriggerKind.RENDER_FRAME:
        return skip("render frames do not trigger replanning")
    if event.kind is TriggerKind.AUTHORED_MUSIC_EVENT:
        if event.source_class not in {"authored", "imported_structured_fact"}:
            return skip("music event is not an accepted authored/structured fact")
        if event.subtype not in _AUTHORED_SUBTYPES:
            return skip("music event subtype is not a planning trigger")
        return PlanningOpportunity(
            True,
            event.event_id,
            f"accepted authored musical event: {event.subtype}",
            event.source_owner,
        )
    if event.kind is TriggerKind.COMPOSITION_REVISION:
        if event.subtype != "revision_changed":
            return skip("composition event is not a revision change")
        return PlanningOpportunity(
            True, event.event_id, "composition revision changed", event.source_owner
        )
    if event.kind is TriggerKind.PERFORMER_ACTION:
        if event.subtype not in _PERFORMER_SUBTYPES:
            return skip("performer action subtype is not a planning trigger")
        return PlanningOpportunity(
            True, event.event_id, f"performer action: {event.subtype}", event.source_owner
        )
    if event.kind is TriggerKind.SAFETY_OR_CAPABILITY_CHANGE:
        if event.subtype not in _SAFETY_SUBTYPES:
            return skip("runtime change is not a safety/capability planning trigger")
        return PlanningOpportunity(
            True, event.event_id, f"runtime state changed: {event.subtype}", event.source_owner
        )
    if event.kind is TriggerKind.PERCEPTUAL_CHANGE:
        if event.subtype not in {"threshold_crossed", "estimate_invalidated"}:
            return skip("perceptual event is not a declared threshold/invalidation")
        if event.source_class != "accepted_c2_estimate":
            return skip("perceptual trigger requires an accepted C2 estimate")
        return PlanningOpportunity(
            True, event.event_id, f"perceptual state changed: {event.subtype}", event.source_owner
        )
    if event.kind is TriggerKind.BOUNDED_PLANNING_TICK:
        if event.subtype != "planning_opportunity":
            return skip("tick is not a bounded planning opportunity")
        if event.source_owner != "application_scheduler":
            return skip("planning tick must be delivered by the Application scheduler")
        return PlanningOpportunity(
            True,
            event.event_id,
            "externally scheduled bounded planning opportunity",
            event.source_owner,
        )
    return skip("unknown event kind")
