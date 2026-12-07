from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from director import (
    DetachedDirector,
    PlanResult,
    PlanningSnapshot,
    SandboxObject,
    SandboxState,
)


@dataclass(frozen=True)
class PlanningFailureReport:
    trigger_id: str
    stage: str
    error_type: str
    message: str
    fallback_action: str
    retained_revision: int
    retained_state_fingerprint: str


@dataclass(frozen=True)
class SafePlanOutcome:
    plan: PlanResult | None
    failure: PlanningFailureReport | None

    @property
    def succeeded(self) -> bool:
        return self.plan is not None and self.failure is None


def _state_payload(state: SandboxState) -> dict[str, object]:
    return {
        "revision": state.revision,
        "objects": {
            object_id: {
                "activity": item.activity,
                "locked": item.locked,
                "manual_override_fields": sorted(item.manual_override_fields),
            }
            for object_id, item in sorted(state.objects.items())
        },
    }


def _fingerprint(state: SandboxState) -> str:
    payload = json.dumps(
        _state_payload(state),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _restore(state: SandboxState, before: dict[str, object]) -> None:
    objects = before["objects"]
    assert isinstance(objects, dict)
    state.revision = int(before["revision"])
    state.objects = {
        object_id: SandboxObject(
            activity=float(value["activity"]),
            locked=bool(value["locked"]),
            manual_override_fields=set(value["manual_override_fields"]),
        )
        for object_id, value in objects.items()
    }


def plan_with_fallback(
    snapshot: PlanningSnapshot,
    retained_state: SandboxState,
    director: DetachedDirector | None = None,
) -> SafePlanOutcome:
    """Run planning against an immutable input and verify no live state was changed."""
    before = _state_payload(retained_state)
    before_fingerprint = _fingerprint(retained_state)

    def failure(stage: str, error_type: str, message: str) -> SafePlanOutcome:
        _restore(retained_state, before)
        report = PlanningFailureReport(
            trigger_id=snapshot.trigger_id,
            stage=stage,
            error_type=error_type,
            message=message[:512] or "Planning failed.",
            fallback_action="retain_last_valid_composition",
            retained_revision=retained_state.revision,
            retained_state_fingerprint=_fingerprint(retained_state),
        )
        return SafePlanOutcome(plan=None, failure=report)

    if retained_state.revision != snapshot.composition_revision:
        return failure(
            "snapshot",
            "StalePlanningSnapshot",
            "Planning snapshot revision does not match the retained composition.",
        )

    planner = director or DetachedDirector()
    try:
        result = planner.plan(snapshot)
    except Exception as exc:
        return failure("planning", type(exc).__name__, str(exc))

    after_fingerprint = _fingerprint(retained_state)
    if after_fingerprint != before_fingerprint:
        return failure(
            "purity_guard",
            "PlannerMutatedComposition",
            "Detached planner changed the retained composition during planning.",
        )
    return SafePlanOutcome(plan=result, failure=None)
