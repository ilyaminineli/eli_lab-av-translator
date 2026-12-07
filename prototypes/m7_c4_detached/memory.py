from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from typing import Any

from director import (
    CandidateSession,
    CandidateStatus,
    DirectorDecision,
    PlanningSnapshot,
    SandboxObject,
    SandboxState,
)


MEMORY_SCHEMA_VERSION = 2
MAX_MEMORY_LIMIT = 4096


def _stable_entry_id(horizon: str, key: str, decision_id: str) -> str:
    raw = f"{MEMORY_SCHEMA_VERSION}|{horizon}|{key}|{decision_id}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _limit(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an integer.")
    if not 1 <= value <= MAX_MEMORY_LIMIT:
        raise ValueError(f"{label} must be between 1 and {MAX_MEMORY_LIMIT}.")
    return value


@dataclass(frozen=True)
class MemoryEntry:
    """Semantic, renderer-independent record of a committed director decision."""

    entry_id: str
    horizon: str
    horizon_key: str
    work_id: str
    track_id: str
    scene_id: str
    phrase_id: str
    decision_id: str
    snapshot_id: str
    trigger_id: str
    intent_id: str
    selected_candidate_id: str
    selected_action: str
    reason: str
    stochastic_variation_used: bool
    evaluator_version: str
    score_vector: tuple[float, ...]
    evaluation_evidence: tuple[str, ...]
    object_ids: tuple[str, ...]
    target_object_ids: tuple[str, ...]
    seed: int
    generator_version: str
    replay_fingerprint: str

    def __post_init__(self) -> None:
        if self.horizon not in {"immediate", "track", "work"}:
            raise ValueError("Memory horizon must be immediate, track or work.")
        for label, value in (
            ("entry_id", self.entry_id),
            ("horizon_key", self.horizon_key),
            ("work_id", self.work_id),
            ("track_id", self.track_id),
            ("scene_id", self.scene_id),
            ("phrase_id", self.phrase_id),
            ("decision_id", self.decision_id),
            ("snapshot_id", self.snapshot_id),
            ("trigger_id", self.trigger_id),
            ("intent_id", self.intent_id),
            ("selected_candidate_id", self.selected_candidate_id),
            ("selected_action", self.selected_action),
            ("reason", self.reason),
            ("evaluator_version", self.evaluator_version),
            ("generator_version", self.generator_version),
            ("replay_fingerprint", self.replay_fingerprint),
        ):
            if not isinstance(value, str) or not value.strip() or len(value) > 512:
                raise ValueError(f"Memory {label} must be a non-empty bounded string.")
        if not isinstance(self.stochastic_variation_used, bool):
            raise ValueError("Memory stochastic_variation_used must be boolean.")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int):
            raise ValueError("Memory seed must be an unsigned 64-bit integer.")
        if not 0 <= self.seed <= 18_446_744_073_709_551_615:
            raise ValueError("Memory seed must be an unsigned 64-bit integer.")
        if not isinstance(self.score_vector, (tuple, list)):
            raise ValueError("Memory score vector must be a sequence.")
        if not isinstance(self.evaluation_evidence, (tuple, list)):
            raise ValueError("Memory evaluation evidence must be a sequence.")
        if not isinstance(self.object_ids, (tuple, list)):
            raise ValueError("Memory object references must be a sequence.")
        if not isinstance(self.target_object_ids, (tuple, list)):
            raise ValueError("Memory target references must be a sequence.")
        score_vector = tuple(self.score_vector)
        evaluation_evidence = tuple(self.evaluation_evidence)
        if len(score_vector) != 7:
            raise ValueError("Memory score vector must contain seven dimensions.")
        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not 0.0 <= float(value) <= 1.0
            for value in score_vector
        ):
            raise ValueError("Memory score values must be between 0 and 1.")
        if len(evaluation_evidence) > 24 or any(
            not isinstance(value, str) or not value.strip() or len(value) > 512
            for value in evaluation_evidence
        ):
            raise ValueError("Memory evaluation evidence must be bounded non-empty text.")
        object_ids = tuple(self.object_ids)
        target_object_ids = tuple(self.target_object_ids)
        if len(object_ids) > 128 or len(target_object_ids) > 128:
            raise ValueError("Memory object references exceed the bounded limit.")
        for value in object_ids + target_object_ids:
            if not isinstance(value, str) or not value.strip() or len(value) > 128:
                raise ValueError("Memory object references must be non-empty bounded IDs.")
        object.__setattr__(self, "score_vector", tuple(float(value) for value in score_vector))
        object.__setattr__(self, "evaluation_evidence", evaluation_evidence)
        object.__setattr__(self, "object_ids", object_ids)
        object.__setattr__(self, "target_object_ids", target_object_ids)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: object) -> MemoryEntry:
        if not isinstance(raw, dict):
            raise ValueError("Memory entry must be an object.")
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in raw.items() if key in allowed}
        for key in ("score_vector", "evaluation_evidence", "object_ids", "target_object_ids"):
            value = values.get(key, ())
            if not isinstance(value, (list, tuple)):
                raise ValueError(f"Memory {key} must be a sequence.")
            values[key] = tuple(value)
        return cls(**values)


class VisualMemory:
    """Bounded three-horizon memory; it stores decision references, never runtime handles."""

    def __init__(
        self,
        *,
        immediate_limit: int = 8,
        track_limit: int = 32,
        work_limit: int = 64,
    ) -> None:
        self.immediate_limit = _limit(immediate_limit, "immediate_limit")
        self.track_limit = _limit(track_limit, "track_limit")
        self.work_limit = _limit(work_limit, "work_limit")
        self.immediate: list[MemoryEntry] = []
        self.track: list[MemoryEntry] = []
        self.work: list[MemoryEntry] = []

    def record_committed(
        self,
        snapshot: PlanningSnapshot,
        decision: DirectorDecision,
        session: CandidateSession,
    ) -> tuple[MemoryEntry, MemoryEntry, MemoryEntry]:
        """Record only after a matching candidate session has committed successfully."""
        if session.status is not CandidateStatus.COMMITTED:
            raise ValueError("Only a committed candidate may enter VisualMemory.")
        if session.candidate.candidate_id != decision.selected_candidate_id:
            raise ValueError("Decision does not describe the committed candidate.")
        if decision.trigger_id != snapshot.trigger_id:
            raise ValueError("Decision and snapshot trigger IDs do not match.")
        if decision.snapshot_id == "" or decision.decision_id == "":
            raise ValueError("Decision must carry stable snapshot and decision identities.")
        if decision.snapshot_id != self._snapshot_fingerprint(snapshot):
            raise ValueError("Decision snapshot fingerprint does not match the supplied snapshot.")

        specifications = (
            (
                "immediate",
                f"{snapshot.work_id}/{snapshot.track_id}/{snapshot.phrase_id}",
            ),
            ("track", f"{snapshot.work_id}/{snapshot.track_id}"),
            ("work", snapshot.work_id),
        )
        entries = tuple(
            self._entry(snapshot, decision, horizon, key)
            for horizon, key in specifications
        )
        self._append(self.immediate, entries[0], self.immediate_limit)
        self._append(self.track, entries[1], self.track_limit)
        self._append(self.work, entries[2], self.work_limit)
        return entries  # type: ignore[return-value]

    @staticmethod
    def _snapshot_fingerprint(snapshot: PlanningSnapshot) -> str:
        from director import _stable_id

        return _stable_id(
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

    @staticmethod
    def _entry(
        snapshot: PlanningSnapshot,
        decision: DirectorDecision,
        horizon: str,
        horizon_key: str,
    ) -> MemoryEntry:
        return MemoryEntry(
            entry_id=_stable_entry_id(horizon, horizon_key, decision.decision_id),
            horizon=horizon,
            horizon_key=horizon_key,
            work_id=snapshot.work_id,
            track_id=snapshot.track_id,
            scene_id=snapshot.scene_id,
            phrase_id=snapshot.phrase_id,
            decision_id=decision.decision_id,
            snapshot_id=decision.snapshot_id,
            trigger_id=decision.trigger_id,
            intent_id=decision.intent_id,
            selected_candidate_id=decision.selected_candidate_id,
            selected_action=decision.selected_action,
            reason=decision.reason,
            stochastic_variation_used=decision.stochastic_variation_used,
            evaluator_version=decision.evaluator_version,
            score_vector=(
                decision.score_vector.visual_intent,
                decision.score_vector.identity_continuity,
                decision.score_vector.musical_relationship,
                decision.score_vector.perceptual_hierarchy,
                decision.score_vector.variation_fit,
                decision.score_vector.resource_efficiency,
                decision.score_vector.source_confidence,
            ),
            evaluation_evidence=decision.evaluation_evidence,
            object_ids=decision.object_ids,
            target_object_ids=decision.target_object_ids,
            seed=decision.seed,
            generator_version=decision.generator_version,
            replay_fingerprint=decision.replay_fingerprint,
        )

    @staticmethod
    def _append(
        entries: list[MemoryEntry],
        entry: MemoryEntry,
        capacity: int,
    ) -> None:
        if any(existing.entry_id == entry.entry_id for existing in entries):
            return
        entries.append(entry)
        if len(entries) > capacity:
            del entries[: len(entries) - capacity]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": MEMORY_SCHEMA_VERSION,
            "limits": {
                "immediate": self.immediate_limit,
                "track": self.track_limit,
                "work": self.work_limit,
            },
            "immediate": [item.to_dict() for item in self.immediate],
            "track": [item.to_dict() for item in self.track],
            "work": [item.to_dict() for item in self.work],
        }

    @classmethod
    def from_dict(cls, raw: object) -> VisualMemory:
        if not isinstance(raw, dict):
            raise ValueError("VisualMemory payload must be an object.")
        if raw.get("schema_version") != MEMORY_SCHEMA_VERSION:
            raise ValueError("Unsupported VisualMemory schema version.")
        limits = raw.get("limits")
        if not isinstance(limits, dict):
            raise ValueError("VisualMemory limits must be an object.")
        result = cls(
            immediate_limit=limits.get("immediate"),
            track_limit=limits.get("track"),
            work_limit=limits.get("work"),
        )
        for horizon in ("immediate", "track", "work"):
            values = raw.get(horizon)
            if not isinstance(values, list):
                raise ValueError(f"VisualMemory {horizon} history must be a list.")
            capacity = getattr(result, f"{horizon}_limit")
            if len(values) > capacity:
                raise ValueError(f"VisualMemory {horizon} history exceeds its limit.")
            entries = [MemoryEntry.from_dict(item) for item in values]
            if any(item.horizon != horizon for item in entries):
                raise ValueError(f"VisualMemory {horizon} history contains another horizon.")
            if len({item.entry_id for item in entries}) != len(entries):
                raise ValueError(f"VisualMemory {horizon} history has duplicate entry IDs.")
            setattr(result, horizon, entries)
        return result

    def counts(self) -> dict[str, int]:
        return {
            "immediate": len(self.immediate),
            "track": len(self.track),
            "work": len(self.work),
        }



@dataclass(frozen=True)
class CommitFailureReport:
    trigger_id: str
    candidate_id: str
    stage: str
    error_type: str
    message: str
    fallback_action: str
    retained_revision: int


@dataclass(frozen=True)
class CommitResult:
    committed: bool
    decision_id: str
    before_revision: int
    after_revision: int
    memory_entry_ids: tuple[str, ...] = ()
    failure: CommitFailureReport | None = None


def commit_with_memory(
    snapshot: PlanningSnapshot,
    decision: DirectorDecision,
    session: CandidateSession,
    state: SandboxState,
    memory: VisualMemory,
) -> CommitResult:
    """Commit the sandbox mutation and memory together, restoring both on failure."""
    before_revision = state.revision
    before_objects = {
        object_id: SandboxObject(
            activity=item.activity,
            locked=item.locked,
            manual_override_fields=set(item.manual_override_fields),
        )
        for object_id, item in state.objects.items()
    }
    memory_before = memory.to_dict()

    stage = "commit"
    try:
        session.commit(state)
        stage = "memory"
        entries = memory.record_committed(snapshot, decision, session)
        return CommitResult(
            committed=True,
            decision_id=decision.decision_id,
            before_revision=before_revision,
            after_revision=state.revision,
            memory_entry_ids=tuple(item.entry_id for item in entries),
        )
    except Exception as exc:
        state.revision = before_revision
        state.objects = before_objects
        restored = VisualMemory.from_dict(memory_before)
        memory.immediate = restored.immediate
        memory.track = restored.track
        memory.work = restored.work
        if session.status is CandidateStatus.COMMITTED:
            session.status = CandidateStatus.EXPIRED
        session._commit_revision = None
        report = CommitFailureReport(
            trigger_id=snapshot.trigger_id,
            candidate_id=session.candidate.candidate_id,
            stage=stage,
            error_type=type(exc).__name__,
            message=str(exc)[:512] or "Commit failed.",
            fallback_action="retain_last_valid_composition",
            retained_revision=before_revision,
        )
        return CommitResult(
            committed=False,
            decision_id=decision.decision_id,
            before_revision=before_revision,
            after_revision=state.revision,
            failure=report,
        )
