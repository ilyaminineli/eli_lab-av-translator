from __future__ import annotations

from dataclasses import dataclass

from context_model import RendererIndependentPlanningSnapshot
from director import (
    CandidateValidationResult,
    DirectorCandidate,
    OperatingMode,
)


@dataclass(frozen=True)
class AgencyDecision:
    authorized_for_proposal: bool
    requires_performer_acceptance: bool
    auto_commit_allowed: bool
    reason: str
    blockers: tuple[str, ...] = ()


@dataclass(frozen=True)
class OverrideReleaseDecision:
    authorized: bool
    reason: str
    require_new_snapshot: bool
    automatic_reclaim_immediately: bool
    restoration_requires_new_proposal: bool


def _frozen(snapshot: RendererIndependentPlanningSnapshot, object_id: str, path: str) -> str | None:
    scopes = set(snapshot.artist.freeze_scopes)
    if "global" in scopes:
        return "global freeze is active"
    if f"work:{snapshot.work_id}" in scopes:
        return "work freeze is active"
    if f"track:{snapshot.track_id}" in scopes:
        return "track freeze is active"
    if f"scene:{snapshot.visual.scene_id}" in scopes:
        return "scene freeze is active"
    if snapshot.musical.phrase_id and f"phrase:{snapshot.musical.phrase_id}" in scopes:
        return "phrase freeze is active"
    if f"object:{object_id}" in scopes:
        return f"object freeze is active for {object_id}"
    if f"parameter:{object_id}.{path}" in scopes:
        return f"parameter freeze is active for {object_id}.{path}"
    return None


def _lock_blocker(
    snapshot: RendererIndependentPlanningSnapshot,
    object_id: str,
    path: str,
) -> str | None:
    for lock in snapshot.artist.locks:
        matches = (
            (lock.scope == "object" and lock.target_id == object_id)
            or (lock.scope == "parameter" and lock.target_id == f"{object_id}.{path}")
            or (lock.scope == "scene" and lock.target_id == snapshot.visual.scene_id)
            or (lock.scope == "work" and lock.target_id == snapshot.work_id)
            or (lock.scope == "track" and lock.target_id == snapshot.track_id)
            or (
                lock.scope == "phrase"
                and lock.target_id == snapshot.musical.phrase_id
            )
        )
        if matches:
            return f"{lock.scope} lock is active for {lock.target_id}"
    return None


def _override_blocker(
    snapshot: RendererIndependentPlanningSnapshot,
    object_id: str,
    path: str,
) -> str | None:
    for override in snapshot.artist.overrides:
        if (
            override.active
            and override.target_id == object_id
            and override.parameter in {path, "*"}
        ):
            return (
                f"performer override owns {object_id}.{path} "
                f"(owner={override.owner})"
            )
    return None


def authorize_candidate(
    snapshot: RendererIndependentPlanningSnapshot,
    candidate: DirectorCandidate,
    validation: CandidateValidationResult,
    *,
    strategy_id: str,
    safety_validation_passed: bool,
    hybrid_auto_commit_strategies: tuple[str, ...] = (),
) -> AgencyDecision:
    """Resolve proposal/commit authority without taking ownership of runtime state."""
    blockers: list[str] = []

    if validation.candidate_id != candidate.candidate_id:
        blockers.append("validation result belongs to another candidate")
    if not validation.valid:
        blockers.extend(validation.reasons or ("candidate validation failed",))
    if candidate.trigger_id != snapshot.trigger_id:
        blockers.append("candidate trigger does not match the planning snapshot")
    if candidate.base_revision != snapshot.composition_revision:
        blockers.append("candidate composition revision is stale")
    if not isinstance(strategy_id, str) or not strategy_id.strip():
        blockers.append("strategy ID is required")
    elif strategy_id not in snapshot.artist.allowed_strategy_ids:
        blockers.append(f"strategy is not authorized by the VisualBrief: {strategy_id}")
    if not safety_validation_passed:
        blockers.append("runtime safety validation has not passed")
    if candidate.stochastic_variation and not snapshot.artist.stochastic_variation_allowed:
        blockers.append("stochastic variation is not authorized by the VisualBrief or performer")
    if candidate.kind == "hold":
        return AgencyDecision(
            authorized_for_proposal=not blockers,
            requires_performer_acceptance=False,
            auto_commit_allowed=False,
            reason="Hold is a no-mutation decision and does not require automatic commitment.",
            blockers=tuple(blockers),
        )

    object_ids = {item.object_id for item in snapshot.visual.objects}
    for change in candidate.changes:
        if change.object_id not in object_ids:
            blockers.append(f"target object is absent from VisualCompositionContext: {change.object_id}")
            continue
        frozen = _frozen(snapshot, change.object_id, change.path)
        locked = _lock_blocker(snapshot, change.object_id, change.path)
        overridden = _override_blocker(snapshot, change.object_id, change.path)
        if frozen:
            blockers.append(frozen)
        if locked:
            blockers.append(locked)
        if overridden:
            blockers.append(overridden)

    if blockers:
        return AgencyDecision(
            authorized_for_proposal=False,
            requires_performer_acceptance=False,
            auto_commit_allowed=False,
            reason="Candidate is blocked by validation or performer/runtime authority.",
            blockers=tuple(blockers),
        )

    mode = snapshot.artist.operating_mode
    if mode in {OperatingMode.MANUAL, OperatingMode.ASSISTED}:
        return AgencyDecision(
            authorized_for_proposal=True,
            requires_performer_acceptance=True,
            auto_commit_allowed=False,
            reason=f"{mode.value} mode requires explicit performer acceptance.",
        )
    if mode is OperatingMode.HYBRID:
        automatic = strategy_id in set(hybrid_auto_commit_strategies)
        return AgencyDecision(
            authorized_for_proposal=True,
            requires_performer_acceptance=not automatic,
            auto_commit_allowed=automatic,
            reason=(
                "Hybrid mode permits this explicitly pre-authorized strategy."
                if automatic
                else "Hybrid mode routes this strategy to performer acceptance."
            ),
        )
    if mode is OperatingMode.AUTOMATIC:
        return AgencyDecision(
            authorized_for_proposal=True,
            requires_performer_acceptance=False,
            auto_commit_allowed=True,
            reason="Automatic mode permits the validated authored strategy.",
        )
    return AgencyDecision(
        authorized_for_proposal=False,
        requires_performer_acceptance=False,
        auto_commit_allowed=False,
        reason="Unsupported operating mode.",
        blockers=("unsupported operating mode",),
    )


def authorize_override_release(
    snapshot: RendererIndependentPlanningSnapshot,
    *,
    target_id: str,
    parameter: str,
    performer_confirmed: bool,
) -> OverrideReleaseDecision:
    """Describe a safe release; never restores or reclaims a value immediately."""
    active = any(
        item.active
        and item.target_id == target_id
        and item.parameter in {parameter, "*"}
        for item in snapshot.artist.overrides
    )
    if not active:
        return OverrideReleaseDecision(
            authorized=False,
            reason="No matching active performer override exists.",
            require_new_snapshot=False,
            automatic_reclaim_immediately=False,
            restoration_requires_new_proposal=False,
        )
    if not performer_confirmed:
        return OverrideReleaseDecision(
            authorized=False,
            reason="Override release requires explicit performer confirmation.",
            require_new_snapshot=False,
            automatic_reclaim_immediately=False,
            restoration_requires_new_proposal=False,
        )
    return OverrideReleaseDecision(
        authorized=True,
        reason=(
            "Performer release is acknowledged. Capture a new snapshot and create "
            "a new restoration proposal if restoration is desired."
        ),
        require_new_snapshot=True,
        automatic_reclaim_immediately=False,
        restoration_requires_new_proposal=True,
    )
