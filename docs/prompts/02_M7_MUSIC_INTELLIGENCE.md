# Agent Prompt — M7-C3 Music Intelligence and Visual Score Inputs

## Mission

Design and implement a confidence-aware music-context and audiovisual mapping layer. Understand more than low-level beat activity without confusing measured audio properties with authored musical meaning.

## Read first

Read Volume 11, docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md, docs/M7.md, docs/ROADMAP.md, docs/ARCHITECTURE.md, existing SONATA protocol documents, transport, audio analysis and timeline code.

## Audit first

Map current OSC/SONATA parsing, transport and bar/beat clock, section/phrase markers, PerformanceTimeline events, RMS/peak/band/onset features, structured inputs and persistence. Identify what is authoritative, inferred, missing, duplicated or unsafe. Do not create a second transport, clock, scheduler or event queue without proving the existing one cannot support the requirement.

## Data contract requirements

Distinguish authored musical fact, imported structured fact, offline inferred hypothesis, live audio observation and performer action.

Where applicable, require stable source/event ID, source class, event kind, payload schema, clock domain, monotonic timestamp, musical time, duration/freshness, confidence, provenance and duplicate/replay policy.

Keep time units explicit. Tempo change, pause, resume, rewind and late events need declared behaviour. RMS, spectral flux and centroid do not reveal section, phrase or motif identity by themselves.

## Implementation sequence

1. Define a compact adapter for existing SONATA structured events.
2. Preserve legacy protocol compatibility; add fields/messages additively or through versioned extension.
3. Add fixtures for section, phrase, motif, pattern, tempo change, pause, rewind, duplicate and stale events.
4. Add offline analysis that stores hypotheses separately from authored facts. Allow inspection, editing, acceptance and rejection.
5. Evaluate optional tools as replaceable providers. Verify current licence, maintenance, Windows/Python compatibility, CPU/GPU needs, model size, performance and quality on representative IDM material before selecting dependencies.
6. Implement MappingRule contracts: source, target, units, bounds, mode, clock, latency, smoothing, priority, conflict and safety policies.
7. Persist mappings and VisualScore additively.
8. Add an operator inspection path for source, confidence, timing and mapping outcome.

## Live/offline separation

Live mode uses current low-latency features and structured events. Heavy segmentation, embeddings, source separation and multimodal models belong to offline preparation unless measured otherwise. Cloud analysis is optional, consent-based and never required for live playback.

## Acceptance

An authored motif-entry event activates the expected motif; an inferred section hypothesis remains visibly inferred until accepted; tempo change preserves score alignment; rewind/replay is deterministic; stale/malformed events are rejected safely; manual override retains authority; old projects continue to load.
