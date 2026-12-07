# Agent Prompt — M7-C4 AV Maestro: Hierarchical Visual Director and Memory

## Mission

Develop AV Maestro as an explainable, composition-aware director. Its intelligence comes from structured state, memory, candidate generation, perceptual evaluation and bounded commitment, not opaque real-time prompting.

## Prerequisites

Do not begin full implementation until M7-C1, C2 and C3 contracts are accepted. An independent architecture audit or detached candidate prototype is allowed, but do not bypass unfinished dependencies.

Read Volume 11, docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md, docs/M7.md, docs/ARCHITECTURE.md and current director/automation/mutation code.

## Required director model

Build a renderer-independent planning snapshot containing:

- MusicalContext: source, section/phrase/motif IDs, musical position and confidence.
- AudioObservationContext: measurements, source, analysis window, freshness, time and confidence.
- VisualCompositionContext: current scene, object identities, motif/gesture/pattern state, lineage and recent history.
- PerceptualContext: density, contrast, salience, role distribution, motion and negative-space estimates.
- ArtistIntentContext: VisualBrief, VisualIdentity, authored score, locks, overrides and operating mode.
- RuntimeContext: frame budget, resource pressure, output/safety profile and capabilities.
- VisualMemory: immediate, track-level and work-level memory.

## Candidate lifecycle

Implement explicit contracts for VisualIntent, DirectorCandidate, CandidateValidationResult, CandidateEvaluation and DirectorDecision, including proposal/preview/accept/reject/commit/undo states.

Generate a bounded candidate set from authored mappings, motif grammar, scene rules and permitted director strategies. Validate before scoring. Scoring accounts for visual intent, identity continuity, musical relationship, perceptual hierarchy, variation, resource cost and source confidence. Include “hold current state” as a valid candidate.

Candidate generation is detached from live composition. A commit uses the established mutation boundary and rechecks locks. Rejection leaves no mutation.

## Explainability and reproducibility

Store trigger, source class/confidence, intent, candidate summary, selected action, seed, generator version, parameter changes, object/scene IDs, override state and undo/replay data. Explanations name the reason and action.

Use deterministic seeds and stable identities. Permit stochastic variation only where authorized by the VisualBrief or performer.

## Performer agency

Support manual, assisted, hybrid and automatic use. Include hold/freeze, lock, override, proposal acceptance/rejection and safe release/restoration. Automation must not reclaim a manually controlled parameter while its override is active.

## Runtime discipline

Do not replan every frame. Schedule decisions on meaningful events or a bounded planning tick. No remote model calls in the live loop. Bound candidates, history, planning time and memory. On planning failure retain the last valid composition and report the failure.

## Acceptance

Use Anchor/FragmentField to demonstrate phrase-level return, deliberate omission, perceptual-density decision and an explainable hold decision. Prove deterministic replay, lock/override precedence, persistence, fallback and absence of new GPU/clock ownership.
