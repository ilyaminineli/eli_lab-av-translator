# M7-C3 — Visual Score and Music Mapping

## Purpose

M7-C3 creates an explicit semantic bridge between musical structure, measured audio observations and visual intentions. It does not equate notes with colours, RMS with scene density or every onset with a cut.

The authority order is preserved in every event and cue:

1. Authored composition / SONATA / transport facts.
2. Imported structured musical facts.
3. Offline analysis hypotheses, only after explicit operator acceptance.
4. Live audio observations.

Performer intervention and hard safety limits remain higher-priority runtime constraints than mapped automation. Accepting an offline hypothesis does not change its source class: it remains marked as inferred and carries its reviewer/provenance record.

## Data contracts

Implemented in `core/music_intelligence.py`:

- `MusicEvent` schema v1: stable event/source IDs, source class, event type, clock domain, optional authored musical position, monotonic timestamp, duration, entity/sequence, confidence, payload and provenance.
- `AudioObservation` schema v1: stable observation/source IDs, source class, feature, audio or monotonic clock, sample index/rate where applicable, window/hop, raw and normalized values, units, confidence and provenance.
- `MappingRule` schema v1: source filter, explicit target, action/mode, input/output units and ranges, curve, threshold/hysteresis, smoothing, update-rate/latency/staleness bounds, confidence, priority, conflict/seed policies, safety clamp and missing-data behaviour.
- `VisualCue` schema v1: source and record IDs, mapping revision, target/action/mode, clock basis, musical or monotonic time, value/units, confidence, priority, seed, payload, provenance and intent.
- `VisualScore` schema v1: ordered mapping rules and cues, music/audio hypotheses, accepted records, rejected review history, section records and motif relationships.

All records validate bounded JSON-safe payloads, finite numeric values, stable IDs, explicit units and supported clock domains. The mapping engine bounds source history, cue count, mapping count, target fan-out and update rate. Duplicate source-record IDs are suppressed.

## Clock and source semantics

Authored and imported structured musical positions use `authored_music_bar_beat`. They are never converted to wall-clock seconds for persistence; therefore tempo changes do not rewrite their bar/beat positions. Offline hypotheses can carry an estimated musical position and confidence, but remain in their own source class until accepted. Acceptance is recorded with reviewer and review time, not silently promoted to authored truth.

Live observations use `performance_monotonic` or `audio_sample`. Sample-clock observations require sample index and sample rate. Monotonic observations require a timestamp. Their freshness is checked against the mapping's maximum latency and stale-after policy. Mappings may ignore stale input, hold the last value, reset to a safe default or decay toward a safe value. Continuous mappings enforce a bounded update rate and can apply smoothing and hysteresis.

The existing Performance Timeline is the only live bar/beat scheduler. A cue retains its exact authored beat (including fractional beat values) in the VisualScore. The current Performance Timeline has an integer-beat grid, so the live cue is placed at the next integer beat; the original beat position remains in the cue payload. No independent clock or secondary scheduler is introduced.

## Mapping and conflict rules

A mapping must declare a source type/key and a visual target/action. Visual targets are not guessed from similar names or generator settings. A mapping may restrict source classes, entity IDs and target objects. Conflicting rules resolve deterministically by priority and mapping ID; explicit `allow_parallel` is required for multiple rules to act on the same target/action, while `reject` suppresses that conflict group.

Deterministic seeds are derived from the score, mapping and source-record identity, or use an explicitly authored fixed seed. Input/output units and ranges are explicit. Audio features are clamped and normalized only through their declared ranges; a mapping cannot reinterpret an audio observation as an authored musical event.

## Application workflow

Open the **VISUAL SCORE** dock.

- Add mapping rules for music events, audio observations or performer events.
- Inspect mapping rules and the generated cue history, including each cue's source class, time basis, confidence and provenance.
- Inspect offline music/audio hypotheses before changing project state.
- Accept or reject each hypothesis explicitly. Acceptance records the reviewer and preserves the inferred source class.
- Authored bar/beat cues enter the existing Performance Timeline and execute through the Application's existing layer mutation boundary.
- Live audio observations are mapped at their observation callback and applied synchronously through the same mutation adapter. No second scheduler or wall-clock transport is created.
- Layer locks and the current manual-override window suppress mapped changes. Unsupported actions are reported rather than guessed.

The first live execution adapter supports reveal, conceal, fade, move and rotate on a single explicit VisualObject. Pattern-audition cues can schedule the existing VisualPattern audition builder. Motif-return cues use the existing lineage-preserving operation engine. Scene-selection and arbitrary macro actions remain explicit unsupported adapters until their conflicts/resource/safety policies are implemented.

## Persistence

`Composition.visual_score` is an additive field in the shared Composition serializer. Project schema version 2 and performance-set version 1 remain unchanged. Mapping rules, cues, accepted/unaccepted/rejected hypotheses, provenance, section records and motif relationships therefore persist through .eliav projects, .eliset sets and embedded scene snapshots.

Runtime deduplication history, monotonic clocks, smoothing state, hysteresis state, audio capture buffers and device handles are not persisted. On project/session restore, the mapping engine is rebound to the restored Composition-owned VisualScore and recreates its runtime state.

## Acceptance

The C3 unit and Application integration tests cover:

- authored motif-entry mapping to the expected VisualPattern cue with exact source/time/provenance;
- source-class priority, deterministic conflict resolution and duplicate-event suppression;
- unaccepted offline hypotheses remaining reviewable and unmapped until accepted;
- acceptance/rejection provenance without changing the original inferred source class;
- audio feature unit/range conversion, confidence, update rate, latency/staleness and missing-data fallback;
- tempo-independent authored bar/beat positions and Performance Timeline rewind/replay;
- project, performance-set and embedded-scene VisualScore persistence;
- Application dispatch of authored cues through the existing Performance Timeline;
- synchronous audio-observation mapping through the shared layer mutation adapter;
- lock/manual-override protection and pattern audition scheduling through the existing timeline.

Windows Quality is the software acceptance gate. Hardware audio-device tests, live SONATA rehearsal and physical projector validation remain part of M7-H / artistic QA. No cloud service or heavyweight offline analysis is required for live operation.

### Timeline cue reference model

The Performance Timeline does not carry a second mutable copy of each VisualCue. It stores only the `score_id` and `cue_id`. At execution, Application resolves that stable reference against the active Composition-owned VisualScore and verifies the score identity. Missing/stale references fail safely with an inspectable error. The VisualScore remains the single authoritative record for source, exact musical position, confidence, mapping revision, deterministic seed and provenance.

The timeline's bar/beat event is quantized to the next integer beat because the existing live scheduler is integer-beat based. The cue's authored fractional beat remains unchanged in the score and in its provenance; the timeline reference records only its scheduled execution point.

### Executable mapping modes

- `event`, `structural` and `gesture` mappings produce discrete cues from explicit MusicEvent types and source/entity filters.
- `continuous` music-event mappings read a declared `source_value_key`, convert the authored/imported numeric value through explicit input/output ranges and curves, and emit a bounded cue value.
- `categorical` mappings read a declared source payload key and resolve it through an authored `target_payload.category_map`; an unknown category is rejected rather than guessed.
- `stochastic` mappings choose from an authored 2–32 item `target_payload.choices` list using the mapping's deterministic seed policy. Stochastic mappings must declare a reproducible seed policy.
- Audio-observation continuous mappings use their feature value/units, normalized value where available, bounded curve, smoothing, threshold/hysteresis, rate limit and missing/stale policy.

The VISUAL SCORE dock exposes the source-value key, numeric ranges, curve, smoothing, threshold, hysteresis, update rate, conflict policy, seed policy/fixed seed, stale policy and JSON target payload. This makes category maps, stochastic choices and axis-based move payloads inspectable authored settings rather than hidden engine constants.

### SONATA / structured-transport ingress

A structured SONATA or internal transport adapter can call `Application.submit_sonata_music_event` with event type, authored bar/beat, meter, source/entity ID, optional sequence/duration, confidence, payload and provenance. The method creates a `source_class=authored` MusicEvent and submits it through the same VisualScore mapping/Performance Timeline path. Imported structured records can use `Application.submit_music_event` with `source_class=imported_structured`.

This is an explicit Python/Application adapter boundary; it does not change or reinterpret existing `/eli_lab/v1` OSC addresses. Live OSC routing of semantic SONATA messages requires a separately versioned transport contract and remains distinct from the existing normalized performance-control macro inputs.

### Existing audio-analyser ingress

Existing audio capture/feature-analysis callbacks can publish a bounded snapshot through `Application.submit_audio_feature_snapshot`. The adapter stamps one monotonic capture time, sequence, source ID, window and hop, and turns each supported feature into a typed `AudioObservation`. Optional per-feature normalized values, units and confidence can be supplied. The normal music-intelligence engine then enforces mapping confidence, input units, freshness, threshold/hysteresis, smoothing and update rate before the shared Application mutation boundary runs.

The adapter is an ingress API for the existing analyser; it does not create a second capture worker or clock. When no producer sequence is available, it creates unique observation IDs, so callers should pass the analyser's monotonic sequence when available to preserve duplicate suppression across callback retries.

Mapping-rule edits preserve the stable `mapping_id` and increment the rule revision. Previously created cues retain the mapping revision and provenance under which they were generated; removing a rule does not rewrite cue history or erase accepted/rejected hypotheses.

### Callback-thread ingress and bounded queue

Music and audio producers may run on network or capture callback threads. Those threads normalize the immutable incoming record and enqueue it into a bounded, thread-safe Application queue (maximum 512 pending records). They do not mutate VisualScore, Composition, layers, timeline state or Qt widgets. When the existing MainWindow/application tick runs, it drains at most 64 records and processes them on the captured Application thread. Overflow preferentially evicts the oldest pending audio observation to preserve structured music/performer events. If a full queue contains only music events, the oldest music event is evicted for a new music event; an incoming audio observation is dropped instead of evicting music. The Application publishes an explicit `visual.score.input_overflow` event with the dropped count and exposes cumulative queue diagnostics in the VISUAL SCORE dock. Malformed/failed records publish `visual.score.input_rejected`. No extra timer, transport clock or scheduler is created.

### Typed visual-score structure

VisualScore sections are versioned `ScoreSection` records with stable ID, label/function, explicit start and optional end bar/beat, source class, confidence and provenance. Sections are sorted by authored musical start; inferred sections remain marked as `offline_analysis_hypothesis` until accepted in the source record.

Musical-to-visual associations are versioned `MotifRelationship` records with stable ID, music-motif ID, visual-motif ID, relationship type (reinforce, contrast, answer, call/response, counterpoint, fragment, transform, return, independent or custom), optional musical position/section, source class, confidence, intent and provenance. A relationship with a section ID must reference a registered VisualScore section. These records remain distinct from the renderer-independent VisualMotif registry: they describe the relationship between a musical entity and an authored visual motif, not a new renderable object.

### Structured import and review

The VISUAL SCORE dock can import bounded JSON arrays of structured `MusicEvent` records and offline `AudioObservation` records. Music imports must be explicitly marked `imported_structured` or `offline_analysis_hypothesis`; the importer refuses to relabel a file record as an authored SONATA fact. Offline audio imports must be marked `offline_analysis_hypothesis`. Imported hypotheses remain in the appropriate review list and do not generate cues until accepted. Accepted imported structured music can map directly while retaining `source_class=imported_structured` and source provenance.
