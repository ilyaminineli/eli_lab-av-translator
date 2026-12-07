from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from enum import Enum


GENERATOR_VERSION = "m7-c4-detached-prototype-0.1.0"
EVALUATOR_VERSION = "m7-c4-detached-evaluator-prototype-0.1.0"
MAX_CANDIDATES = 8
MAX_CHANGES_PER_CANDIDATE = 16
MAX_OBJECTS = 128
MIN_ACTION_CONFIDENCE = 0.35


class OperatingMode(str, Enum):
    MANUAL = "manual"
    ASSISTED = "assisted"
    HYBRID = "hybrid"
    AUTOMATIC = "automatic"


class CandidateStatus(str, Enum):
    PROPOSED = "proposed"
    PREVIEWED = "previewed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    COMMITTED = "committed"
    UNDONE = "undone"
    EXPIRED = "expired"


class CandidateTransitionError(RuntimeError):
    pass


class CandidateCommitError(RuntimeError):
    pass


def _finite_unit(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be numeric.")
    result = float(value)
    if not math.isfinite(result) or not 0.0 <= result <= 1.0:
        raise ValueError(f"{label} must be finite and within 0..1.")
    return result


def _stable_seed(*parts: object) -> int:
    payload = "|".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


def _stable_id(*parts: object) -> str:
    payload = "|".join(str(part) for part in parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:20]


@dataclass(frozen=True)
class VisualIntent:
    """Provisional intent record for this detached experiment only."""

    trigger_id: str
    proposition: str
    target_activity: float
    target_density: float
    variation_target: float = 0.15
    intent_id: str = ""

    def __post_init__(self) -> None:
        if not self.trigger_id.strip():
            raise ValueError("VisualIntent trigger_id cannot be empty.")
        if not self.proposition.strip():
            raise ValueError("VisualIntent proposition cannot be empty.")
        if not self.intent_id.strip():
            object.__setattr__(
                self,
                "intent_id",
                _stable_id("intent", self.trigger_id, self.proposition),
            )
        object.__setattr__(
            self, "target_activity", _finite_unit(self.target_activity, "target_activity")
        )
        object.__setattr__(
            self, "target_density", _finite_unit(self.target_density, "target_density")
        )
        object.__setattr__(
            self, "variation_target", _finite_unit(self.variation_target, "variation_target")
        )


@dataclass(frozen=True)
class ObjectSnapshot:
    object_id: str
    activity: float
    role: str = "support"
    locked: bool = False
    mutable: bool = True
    manual_override_fields: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not self.object_id.strip():
            raise ValueError("ObjectSnapshot object_id cannot be empty.")
        if not self.role.strip():
            raise ValueError("ObjectSnapshot role cannot be empty.")
        object.__setattr__(self, "activity", _finite_unit(self.activity, "activity"))
        object.__setattr__(
            self, "manual_override_fields", frozenset(self.manual_override_fields)
        )


@dataclass(frozen=True)
class PlanningSnapshot:
    """Immutable, CPU-only input. It contains no live Composition or Layer objects."""

    composition_revision: int
    trigger_id: str
    source_class: str
    source_confidence: float
    intent: VisualIntent
    current_density: float
    resource_budget: float
    seed: int
    mode: OperatingMode
    objects: tuple[ObjectSnapshot, ...]
    work_id: str = "prototype-work"
    track_id: str = "prototype-track"
    scene_id: str = "prototype-scene"
    phrase_id: str = "prototype-phrase"
    stochastic_variation_allowed: bool = True

    def __post_init__(self) -> None:
        if self.composition_revision < 0:
            raise ValueError("composition_revision cannot be negative.")
        if not self.trigger_id.strip() or not self.source_class.strip():
            raise ValueError("Snapshot trigger and source class are required.")
        if not all(
            value.strip()
            for value in (self.work_id, self.track_id, self.scene_id, self.phrase_id)
        ):
            raise ValueError("Snapshot work, track, scene and phrase IDs are required.")
        if not isinstance(self.stochastic_variation_allowed, bool):
            raise ValueError("Stochastic variation permission must be boolean.")
        if self.intent.trigger_id != self.trigger_id:
            raise ValueError("Snapshot and intent trigger IDs must match.")
        object.__setattr__(
            self, "source_confidence", _finite_unit(self.source_confidence, "source_confidence")
        )
        object.__setattr__(
            self, "current_density", _finite_unit(self.current_density, "current_density")
        )
        object.__setattr__(
            self, "resource_budget", _finite_unit(self.resource_budget, "resource_budget")
        )
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("seed must be an unsigned 64-bit integer.")
        if not 0 <= self.seed <= 18_446_744_073_709_551_615:
            raise ValueError("seed must be an unsigned 64-bit integer.")
        object.__setattr__(self, "mode", OperatingMode(self.mode))
        object.__setattr__(self, "objects", tuple(self.objects))
        if len(self.objects) > MAX_OBJECTS:
            raise ValueError(f"Snapshot is limited to {MAX_OBJECTS} objects.")
        ids = [item.object_id for item in self.objects]
        if len(set(ids)) != len(ids):
            raise ValueError("Snapshot object IDs must be unique.")


@dataclass(frozen=True)
class ParameterChange:
    object_id: str
    path: str
    before: float
    after: float

    def __post_init__(self) -> None:
        if not self.object_id.strip():
            raise ValueError("Change object_id cannot be empty.")
        if self.path != "activity":
            raise ValueError("Prototype only supports the activity path.")
        object.__setattr__(self, "before", _finite_unit(self.before, "before"))
        object.__setattr__(self, "after", _finite_unit(self.after, "after"))


@dataclass(frozen=True)
class DirectorCandidate:
    candidate_id: str
    kind: str
    trigger_id: str
    base_revision: int
    seed: int
    generator_version: str
    summary: str
    changes: tuple[ParameterChange, ...]
    estimated_resource_cost: float
    stochastic_variation: bool = False

    def __post_init__(self) -> None:
        if not self.candidate_id or not self.trigger_id or not self.summary:
            raise ValueError("Candidate identity, trigger and summary are required.")
        if self.kind not in {"hold", "adjust", "reduce_density"}:
            raise ValueError(f"Unsupported prototype candidate kind: {self.kind}")
        object.__setattr__(self, "changes", tuple(self.changes))
        if len(self.changes) > MAX_CHANGES_PER_CANDIDATE:
            raise ValueError("Candidate has too many changes.")
        object.__setattr__(
            self,
            "estimated_resource_cost",
            _finite_unit(self.estimated_resource_cost, "estimated_resource_cost"),
        )
        if not isinstance(self.stochastic_variation, bool):
            raise ValueError("Candidate stochastic_variation must be boolean.")
        if self.kind == "hold" and (self.changes or self.stochastic_variation):
            raise ValueError("A hold candidate cannot contain mutations.")
        if self.kind != "hold" and not self.changes:
            raise ValueError("A mutating candidate must contain at least one change.")


@dataclass(frozen=True)
class CandidateValidationResult:
    candidate_id: str
    valid: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScoreVector:
    visual_intent: float
    identity_continuity: float
    musical_relationship: float
    perceptual_hierarchy: float
    variation_fit: float
    resource_efficiency: float
    source_confidence: float

    def ranking_key(self) -> tuple[float, ...]:
        """Ordered objectives, not a collapsed universal visual-quality score."""
        return (
            self.visual_intent,
            self.perceptual_hierarchy,
            self.identity_continuity,
            self.musical_relationship,
            self.variation_fit,
            self.resource_efficiency,
            self.source_confidence,
        )


@dataclass(frozen=True)
class CandidateEvaluation:
    candidate_id: str
    scores: ScoreVector
    explanation: str
    evaluator_version: str
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class CandidateSummary:
    candidate_id: str
    kind: str
    valid: bool
    summary: str
    reasons: tuple[str, ...]
    scores: ScoreVector | None = None
    evaluation_evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class DirectorDecision:
    trigger_id: str
    source_class: str
    source_confidence: float
    selected_candidate_id: str
    selected_action: str
    reason: str
    seed: int
    generator_version: str
    candidate_summaries: tuple[CandidateSummary, ...]
    score_vector: ScoreVector
    decision_id: str = ""
    snapshot_id: str = ""
    intent_id: str = ""
    intent_proposition: str = ""
    work_id: str = ""
    track_id: str = ""
    scene_id: str = ""
    phrase_id: str = ""
    object_ids: tuple[str, ...] = ()
    target_object_ids: tuple[str, ...] = ()
    parameter_changes: tuple[ParameterChange, ...] = ()
    stochastic_variation_used: bool = False
    override_state: tuple[str, ...] = ()
    undo_payload: tuple[ParameterChange, ...] = ()
    replay_fingerprint: str = ""
    evaluator_version: str = ""
    evaluation_evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlanResult:
    candidates: tuple[DirectorCandidate, ...]
    validations: tuple[CandidateValidationResult, ...]
    evaluations: tuple[CandidateEvaluation, ...]
    decision: DirectorDecision


@dataclass
class SandboxObject:
    activity: float
    locked: bool = False
    manual_override_fields: set[str] = field(default_factory=set)


@dataclass
class SandboxState:
    """An explicitly detached state store used only to exercise commit/undo semantics."""

    revision: int
    objects: dict[str, SandboxObject]


class DetachedDirector:
    """Pure candidate generator/evaluator. It cannot access application state."""

    generator_version = GENERATOR_VERSION

    def generate_candidates(
        self, snapshot: PlanningSnapshot
    ) -> tuple[DirectorCandidate, ...]:
        hold = self._candidate(snapshot, "hold", (), 0.0, "Hold the current composition.")
        candidates = [hold]

        if snapshot.mode == OperatingMode.MANUAL:
            return tuple(candidates)
        if snapshot.source_confidence < MIN_ACTION_CONFIDENCE:
            return tuple(candidates)

        eligible = [
            item for item in snapshot.objects
            if item.mutable
            and not item.locked
            and "activity" not in item.manual_override_fields
        ]
        eligible.sort(key=lambda item: item.object_id)

        for item in eligible:
            if len(candidates) >= MAX_CANDIDATES:
                break
            candidate_seed = _stable_seed(
                snapshot.seed,
                snapshot.trigger_id,
                snapshot.composition_revision,
                item.object_id,
                self.generator_version,
            )
            rng = random.Random(candidate_seed)
            target = snapshot.intent.target_activity
            jitter = (
                rng.uniform(-0.025, 0.025)
                if snapshot.stochastic_variation_allowed
                else 0.0
            )
            after = min(1.0, max(0.0, item.activity + (target - item.activity) * 0.6 + jitter))
            if math.isclose(after, item.activity, abs_tol=1e-9):
                continue
            change = ParameterChange(item.object_id, "activity", item.activity, after)
            candidates.append(
                self._candidate(
                    snapshot,
                    "adjust",
                    (change,),
                    0.08,
                    f"Adjust {item.object_id} toward the authored activity intent.",
                    seed=candidate_seed,
                    stochastic_variation=snapshot.stochastic_variation_allowed,
                )
            )

        if (
            snapshot.current_density > snapshot.intent.target_density + 0.08
            and len(candidates) < MAX_CANDIDATES
        ):
            support = [item for item in eligible if item.role != "anchor"]
            changes = tuple(
                ParameterChange(
                    item.object_id,
                    "activity",
                    item.activity,
                    max(
                        0.0,
                        item.activity
                        - min(0.18, (snapshot.current_density - snapshot.intent.target_density) * 0.35),
                    ),
                )
                for item in support
                if item.activity > 0.02
            )
            if changes:
                candidates.append(
                    self._candidate(
                        snapshot,
                        "reduce_density",
                        changes[:MAX_CHANGES_PER_CANDIDATE],
                        0.12,
                        "Reduce secondary activity to restore the authored density target.",
                    )
                )

        return tuple(candidates[:MAX_CANDIDATES])

    def validate(
        self, snapshot: PlanningSnapshot, candidate: DirectorCandidate
    ) -> CandidateValidationResult:
        reasons: list[str] = []
        if candidate.trigger_id != snapshot.trigger_id:
            reasons.append("candidate trigger does not match the snapshot")
        if candidate.base_revision != snapshot.composition_revision:
            reasons.append("candidate was generated from a different composition revision")
        if candidate.generator_version != self.generator_version:
            reasons.append("generator version is not supported")
        if candidate.kind != "hold" and snapshot.source_confidence < MIN_ACTION_CONFIDENCE:
            reasons.append("source confidence is below the action threshold")
        if candidate.stochastic_variation and not snapshot.stochastic_variation_allowed:
            reasons.append("stochastic variation is not authorized by the planning snapshot")
        if candidate.estimated_resource_cost > snapshot.resource_budget:
            reasons.append("resource estimate exceeds the available budget")
        if len(candidate.changes) > MAX_CHANGES_PER_CANDIDATE:
            reasons.append("candidate change count exceeds the bound")

        objects = {item.object_id: item for item in snapshot.objects}
        seen: set[tuple[str, str]] = set()
        for change in candidate.changes:
            key = (change.object_id, change.path)
            if key in seen:
                reasons.append(f"duplicate target path: {change.object_id}.{change.path}")
                continue
            seen.add(key)
            target = objects.get(change.object_id)
            if target is None:
                reasons.append(f"unknown object: {change.object_id}")
                continue
            if target.locked:
                reasons.append(f"object is locked: {change.object_id}")
            if not target.mutable:
                reasons.append(f"object is not mutable: {change.object_id}")
            if change.path in target.manual_override_fields:
                reasons.append(f"manual override owns {change.object_id}.{change.path}")
            if not math.isclose(change.before, target.activity, abs_tol=1e-9):
                reasons.append(f"candidate base value is stale: {change.object_id}.{change.path}")

        if candidate.kind == "hold" and candidate.changes:
            reasons.append("hold candidate contains mutations")
        if candidate.kind != "hold" and not candidate.changes:
            reasons.append("mutating candidate has no changes")
        return CandidateValidationResult(
            candidate.candidate_id, not reasons, tuple(reasons)
        )

    def evaluate(
        self, snapshot: PlanningSnapshot, candidate: DirectorCandidate
    ) -> CandidateEvaluation:
        objects = {item.object_id: item for item in snapshot.objects}
        after_values = {key: item.activity for key, item in objects.items()}
        deltas: list[float] = []
        for change in candidate.changes:
            after_values[change.object_id] = change.after
            deltas.append(abs(change.after - change.before))

        mean_activity = (
            sum(after_values.values()) / len(after_values) if after_values else 0.5
        )
        visual_intent = 1.0 - abs(mean_activity - snapshot.intent.target_activity)
        identity_continuity = 1.0 - (
            sum(deltas) / len(deltas) if deltas else 0.0
        )
        signed_deltas = [
            change.after - change.before for change in candidate.changes
        ]
        mean_delta = sum(signed_deltas) / len(signed_deltas) if signed_deltas else 0.0
        predicted_density = min(
            1.0, max(0.0, snapshot.current_density + mean_delta * 0.5)
        )
        perceptual_hierarchy = 1.0 - abs(
            predicted_density - snapshot.intent.target_density
        )
        actual_variation = sum(deltas) / len(deltas) if deltas else 0.0
        variation_fit = 1.0 - abs(
            actual_variation - snapshot.intent.variation_target
        )
        if candidate.estimated_resource_cost == 0.0:
            resource_efficiency = 1.0
        elif snapshot.resource_budget <= 0.0:
            resource_efficiency = 0.0
        else:
            resource_efficiency = 1.0 - min(
                1.0, candidate.estimated_resource_cost / snapshot.resource_budget
            )
        if snapshot.source_class in {"authored_music", "imported_music"}:
            musical_relationship = snapshot.source_confidence
        elif snapshot.source_class in {"inferred_music", "live_audio"}:
            musical_relationship = snapshot.source_confidence * 0.7
        else:
            musical_relationship = 0.5

        scores = ScoreVector(
            visual_intent=min(1.0, max(0.0, visual_intent)),
            identity_continuity=min(1.0, max(0.0, identity_continuity)),
            musical_relationship=min(1.0, max(0.0, musical_relationship)),
            perceptual_hierarchy=min(1.0, max(0.0, perceptual_hierarchy)),
            variation_fit=min(1.0, max(0.0, variation_fit)),
            resource_efficiency=min(1.0, max(0.0, resource_efficiency)),
            source_confidence=snapshot.source_confidence,
        )
        explanation = (
            "No parameter changes; preserve the current composition."
            if candidate.kind == "hold"
            else candidate.summary
        )
        evidence = (
            f"Mean activity {mean_activity:.3f}; authored target "
            f"{snapshot.intent.target_activity:.3f}.",
            f"Estimated density {predicted_density:.3f}; authored target "
            f"{snapshot.intent.target_density:.3f}.",
            f"Mean absolute parameter delta {actual_variation:.3f}; "
            f"requested variation {snapshot.intent.variation_target:.3f}.",
            f"Estimated resource cost {candidate.estimated_resource_cost:.3f}; "
            f"available budget {snapshot.resource_budget:.3f}.",
            f"Source class {snapshot.source_class}; confidence "
            f"{snapshot.source_confidence:.3f}.",
        )
        return CandidateEvaluation(
            candidate_id=candidate.candidate_id,
            scores=scores,
            explanation=explanation,
            evaluator_version=EVALUATOR_VERSION,
            evidence=evidence,
        )

    def plan(self, snapshot: PlanningSnapshot) -> PlanResult:
        candidates = self.generate_candidates(snapshot)
        validations = tuple(self.validate(snapshot, item) for item in candidates)
        valid_ids = {item.candidate_id for item in validations if item.valid}
        evaluations = tuple(
            self.evaluate(snapshot, item)
            for item in candidates
            if item.candidate_id in valid_ids
        )
        if not evaluations:
            raise RuntimeError("The mandatory hold candidate unexpectedly failed validation.")

        score_by_id = {item.candidate_id: item for item in evaluations}
        selected = max(
            (item for item in candidates if item.candidate_id in valid_ids),
            key=lambda item: (
                score_by_id[item.candidate_id].scores.ranking_key(),
                item.candidate_id,
            ),
        )
        selected_evaluation = score_by_id[selected.candidate_id]
        summaries = tuple(
            CandidateSummary(
                candidate_id=item.candidate_id,
                kind=item.kind,
                valid=next(v.valid for v in validations if v.candidate_id == item.candidate_id),
                summary=item.summary,
                reasons=next(v.reasons for v in validations if v.candidate_id == item.candidate_id),
                scores=(
                    score_by_id[item.candidate_id].scores
                    if item.candidate_id in score_by_id
                    else None
                ),
                evaluation_evidence=(
                    score_by_id[item.candidate_id].evidence
                    if item.candidate_id in score_by_id
                    else ()
                ),
            )
            for item in candidates
        )
        if selected.kind == "hold":
            if snapshot.mode == OperatingMode.MANUAL:
                reason = "Hold selected because manual mode leaves visual changes to the performer."
            elif snapshot.source_confidence < MIN_ACTION_CONFIDENCE:
                reason = (
                    f"Hold selected because source confidence {snapshot.source_confidence:.2f} "
                    f"is below the {MIN_ACTION_CONFIDENCE:.2f} action threshold."
                )
            elif not any(item.kind != "hold" for item in candidates):
                reason = (
                    "Hold selected because every mutable target is locked, overridden, "
                    "or unavailable."
                )
            else:
                reason = (
                    "Hold selected: no permitted candidate improves the authored target "
                    "without violating the current evidence and control constraints."
                )
        else:
            reason = selected.summary
        snapshot_fingerprint = _stable_id(
            "snapshot",
            snapshot.composition_revision,
            snapshot.trigger_id,
            snapshot.source_class,
            snapshot.source_confidence,
            snapshot.intent.intent_id,
            snapshot.intent.trigger_id,
            snapshot.intent.proposition,
            snapshot.intent.target_activity,
            snapshot.intent.target_density,
            snapshot.intent.variation_target,
            snapshot.mode.value,
            snapshot.work_id,
            snapshot.track_id,
            snapshot.scene_id,
            snapshot.phrase_id,
            snapshot.seed,
            snapshot.stochastic_variation_allowed,
            snapshot.current_density,
            snapshot.resource_budget,
            tuple(
                (
                    item.object_id,
                    item.activity,
                    item.role,
                    item.locked,
                    item.mutable,
                    tuple(sorted(item.manual_override_fields)),
                )
                for item in snapshot.objects
            ),
        )
        target_ids = tuple(sorted({change.object_id for change in selected.changes}))
        override_state = tuple(sorted(
            [f"locked:{item.object_id}" for item in snapshot.objects if item.locked]
            + [
                f"override:{item.object_id}.{path}"
                for item in snapshot.objects
                for path in item.manual_override_fields
            ]
        ))
        decision = DirectorDecision(
            trigger_id=snapshot.trigger_id,
            source_class=snapshot.source_class,
            source_confidence=snapshot.source_confidence,
            selected_candidate_id=selected.candidate_id,
            selected_action=selected.kind,
            reason=reason,
            seed=selected.seed,
            generator_version=selected.generator_version,
            candidate_summaries=summaries,
            score_vector=selected_evaluation.scores,
            decision_id=_stable_id(
                "decision",
                snapshot_fingerprint,
                selected.candidate_id,
                selected.kind,
                selected.seed,
                selected.generator_version,
                selected_evaluation.evaluator_version,
            ),
            snapshot_id=snapshot_fingerprint,
            intent_id=snapshot.intent.intent_id,
            intent_proposition=snapshot.intent.proposition,
            work_id=snapshot.work_id,
            track_id=snapshot.track_id,
            scene_id=snapshot.scene_id,
            phrase_id=snapshot.phrase_id,
            object_ids=tuple(item.object_id for item in snapshot.objects),
            target_object_ids=target_ids,
            parameter_changes=selected.changes,
            stochastic_variation_used=selected.stochastic_variation,
            override_state=override_state,
            undo_payload=selected.changes,
            replay_fingerprint=_stable_id(
                snapshot_fingerprint,
                selected.candidate_id,
                selected.seed,
                selected.generator_version,
                selected_evaluation.evaluator_version,
            ),
            evaluator_version=selected_evaluation.evaluator_version,
            evaluation_evidence=selected_evaluation.evidence,
        )
        return PlanResult(candidates, validations, evaluations, decision)

    def _candidate(
        self,
        snapshot: PlanningSnapshot,
        kind: str,
        changes: tuple[ParameterChange, ...],
        cost: float,
        summary: str,
        *,
        seed: int | None = None,
        stochastic_variation: bool = False,
    ) -> DirectorCandidate:
        change_key = ";".join(
            f"{item.object_id}:{item.path}:{item.before:.9f}:{item.after:.9f}"
            for item in changes
        )
        # Each candidate owns an independent stream identity. Recording only a
        # trigger-wide seed would not reproduce the target-specific jitter.
        candidate_seed = (
            _stable_seed(
                snapshot.seed,
                snapshot.trigger_id,
                snapshot.composition_revision,
                kind,
                change_key,
                self.generator_version,
            )
            if seed is None
            else seed
        )
        candidate_id = _stable_id(
            snapshot.trigger_id,
            snapshot.composition_revision,
            candidate_seed,
            kind,
            change_key,
            self.generator_version,
            stochastic_variation,
        )
        return DirectorCandidate(
            candidate_id=candidate_id,
            kind=kind,
            trigger_id=snapshot.trigger_id,
            base_revision=snapshot.composition_revision,
            seed=candidate_seed,
            generator_version=self.generator_version,
            summary=summary,
            changes=changes,
            estimated_resource_cost=cost,
            stochastic_variation=stochastic_variation,
        )


class CandidateSession:
    """Exercise proposal/preview/accept/reject/commit/undo on detached state."""

    def __init__(
        self,
        candidate: DirectorCandidate,
        validation: CandidateValidationResult,
    ) -> None:
        if validation.candidate_id != candidate.candidate_id:
            raise ValueError("Validation result belongs to a different candidate.")
        self.candidate = candidate
        self.validation = validation
        self.status = CandidateStatus.PROPOSED
        self.rejection_reason: str | None = None
        self._commit_revision: int | None = None

    def preview(self) -> None:
        self._require_valid()
        if self.status != CandidateStatus.PROPOSED:
            raise CandidateTransitionError("Only a proposed candidate can be previewed.")
        self.status = CandidateStatus.PREVIEWED

    def accept(self) -> None:
        self._require_valid()
        if self.status not in {CandidateStatus.PROPOSED, CandidateStatus.PREVIEWED}:
            raise CandidateTransitionError("Candidate cannot be accepted from its current state.")
        self.status = CandidateStatus.ACCEPTED

    def reject(self, reason: str) -> None:
        if self.status not in {
            CandidateStatus.PROPOSED,
            CandidateStatus.PREVIEWED,
            CandidateStatus.ACCEPTED,
        }:
            raise CandidateTransitionError("Candidate cannot be rejected from its current state.")
        self.rejection_reason = reason.strip() or "Rejected by performer."
        self.status = CandidateStatus.REJECTED

    def commit(self, state: SandboxState) -> None:
        self._require_valid()
        if self.status != CandidateStatus.ACCEPTED:
            raise CandidateTransitionError("Candidate must be accepted before commit.")
        if state.revision != self.candidate.base_revision:
            self.status = CandidateStatus.EXPIRED
            raise CandidateCommitError("Composition revision changed after proposal.")
        if self.candidate.kind == "hold":
            self._commit_revision = state.revision
            self.status = CandidateStatus.COMMITTED
            return

        # Validate every target before writing any target: failure is all-or-nothing.
        targets: list[tuple[SandboxObject, ParameterChange]] = []
        for change in self.candidate.changes:
            target = state.objects.get(change.object_id)
            if target is None:
                self.status = CandidateStatus.EXPIRED
                raise CandidateCommitError(f"Object disappeared: {change.object_id}")
            if target.locked:
                self.status = CandidateStatus.EXPIRED
                raise CandidateCommitError(f"Object became locked: {change.object_id}")
            if change.path in target.manual_override_fields:
                self.status = CandidateStatus.EXPIRED
                raise CandidateCommitError(
                    f"Manual override took ownership of {change.object_id}.{change.path}"
                )
            if not math.isclose(target.activity, change.before, abs_tol=1e-9):
                self.status = CandidateStatus.EXPIRED
                raise CandidateCommitError(
                    f"Target changed after proposal: {change.object_id}.{change.path}"
                )
            targets.append((target, change))

        for target, change in targets:
            target.activity = change.after
        state.revision += 1
        self._commit_revision = state.revision
        self.status = CandidateStatus.COMMITTED

    def undo(self, state: SandboxState) -> None:
        if self.status != CandidateStatus.COMMITTED:
            raise CandidateTransitionError("Only a committed candidate can be undone.")
        if self.candidate.kind == "hold":
            raise CandidateTransitionError("A hold decision has no mutation to undo.")
        if state.revision != self._commit_revision:
            raise CandidateCommitError("Undo is unsafe because a later edit changed the state.")
        targets: list[tuple[SandboxObject, ParameterChange]] = []
        for change in self.candidate.changes:
            target = state.objects.get(change.object_id)
            if target is None:
                raise CandidateCommitError("Undo target no longer exists.")
            if target.locked:
                raise CandidateCommitError(
                    f"Undo is blocked because {change.object_id} became locked."
                )
            if change.path in target.manual_override_fields:
                raise CandidateCommitError(
                    f"Undo is blocked by manual override on {change.object_id}.{change.path}."
                )
            if not math.isclose(target.activity, change.after, abs_tol=1e-9):
                raise CandidateCommitError("Undo target no longer matches the committed result.")
            targets.append((target, change))
        for target, change in targets:
            target.activity = change.before
        state.revision += 1
        self.status = CandidateStatus.UNDONE

    def _require_valid(self) -> None:
        if not self.validation.valid:
            raise CandidateTransitionError("An invalid candidate cannot be advanced.")
