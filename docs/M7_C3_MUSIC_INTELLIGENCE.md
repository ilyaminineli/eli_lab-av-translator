# M7-C3 — Music Intelligence and Visual Score Inputs

> **Historical C3 workstream reference.** Retained from `m7-c3-music-intelligence-visual-score-inputs`. The cumulative branch has a revised `MusicEvent`/`VisualScore` implementation. Treat the linked C3 schemas as archival producer-contract references and reconcile their fields against the current `core/music_intelligence.py` before use. Media-relative seconds are not host-monotonic timestamps and must not be promoted to the live timeline without explicit musical alignment.

**Status:** implementation and automated Windows Quality verified on `m7-c3-music-intelligence-visual-score-inputs`; external acceptance remains open pending the companion SONATA producer extension, representative IDM evaluation and downstream C1/C4 renderer integration.

## Governing reading and audit result

Read in this implementation branch:

- [Volume 11 — IDM Visual Instrument](guides/IDM_Visual_Instrument_Visual_Composition_Generative_Art_and_Live_Concert_Architecture.md), especially §§11, 16–25, 61, 65, 75, 88, 92 and 97.
- [M7 programme and acceptance requirements](M7.md).
- [Project format](PROJECT_FORMAT.md).
- Existing implementation: `core/osc_protocol.py`, `core/performance_control.py`, `core/performance_transport.py`, `core/performance_timeline.py`, `core/audio_analysis.py`, `core/application.py`, `core/composition.py` and `core/visual_model.py`.

The separate path `docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md` and a standalone SONATA protocol document were not present in this repository tree at the audit commit. The versioned Volume 11 guide and the current code-level `/eli_lab/v1` SONATA parser were used as the available sources of truth. Do not silently treat a missing strategy file as read.

### Existing authority map

| Concern                      | Existing authority                                                        | C3 decision                                                                                        |
| ---------------------------- | ------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| SONATA and OSC ingress       | `OSCProtocolAdapter` and the bounded `ControlEventQueue`                  | Add one versioned semantic-event route; retain session/sequence guards and every legacy address    |
| Transport and bar/beat clock | `InternalTransport` plus the external Sonic Pi bar clock in `Application` | Rebase the existing clock for tempo changes; pause/resume/rewind its existing state                |
| Scheduled performance events | `PerformanceTimeline`                                                     | Schedule future bar/beat semantic events on this cursor; do not create a second queue or scheduler |
| Live audio observations      | `AudioAnalysisFrame.sources()` / `process_audio_frames()`                 | Publish measured values as observations, never as section, phrase, pattern or motif identity       |
| Visual motif identity        | Composition-owned `VisualMotif` registry                                  | Resolve motif targets only against registered motif IDs                                            |
| Layer parameter mutation     | `Application._set_modulation_target` and `VisualMutationAdapter`          | Dispatch numeric targets through the existing allowlist and lock/contract path                     |
| Project persistence          | `app_state.performance_settings` and shared project serializer            | Add `visual_score` without changing project schema v2                                              |

### Epistemic categories

C3 keeps these categories separate:

1. `authored_fact`: explicit score/composition facts, including section, phrase, motif, pattern and tempo events.
2. `imported_structured_fact`: structured data imported from another score or sequencer, preserving its origin.
3. `offline_inferred_hypothesis`: proposed structure from offline preparation, never promoted silently.
4. `live_audio_observation`: bounded measured features with a host-monotonic receipt time and freshness.
5. `performer_action`: explicit human control or transport action.

A transient, RMS peak, spectral flux, centroid or band-energy value may inform a numeric material parameter. It does not identify a musical section, phrase, motif or pattern. The system must not synthesize semantic music facts from those measurements alone.

## Data contracts

Implementation lives in `core/music_intelligence.py` and uses schema version 1 for `MusicEvent` and `VisualScore`. Producer-facing machine-readable contracts are maintained alongside the code:

- [MusicEvent v1 JSON Schema](schemas/music-event-v1.schema.json)
- [MappingRule v1 JSON Schema](schemas/mapping-rule-v1.schema.json)
- [OfflineHypothesis v1 JSON Schema](schemas/offline-hypothesis-v1.schema.json)
- [VisualScore v1 JSON Schema](schemas/visual-score-v1.schema.json)
- [Offline feature-frame v1 JSON Schema](schemas/offline-feature-frame-v1.schema.json)
- [SONATA semantic event route and delivery contract](M7_C3_SONATA_PROTOCOL.md)

The JSON Schemas document the interoperable shape; runtime validation in the Python model remains authoritative for cross-field constraints and bounded payload size.

### MusicEvent

Every semantic event JSON received on the SONATA route must explicitly provide `event_id`, `source_id`, `source_class`, `event_kind`, `payload`, `clock_domain`, `confidence`, `provenance`, `duplicate_policy`, `replay_policy` and `schema_version`. The receiver stamps the host-local monotonic timestamp; a remote sender's monotonic value is not trusted. Legacy persisted VisualScore decoding remains a separate migration path.

The SONATA JSON ingress requires the complete producer contract: `event_id`, `source_id`, `source_class`, `event_kind`, `payload`, explicit `clock_domain`, `confidence`, `provenance`, `duplicate_policy`, `replay_policy` and `schema_version`. Clock-specific positions are required conditionally. Host-monotonic receipt timestamps are stamped by AVTranslator and are not trusted from remote producers. Legacy persisted-score decoding remains a migration path, separate from strict external JSON ingress.

Every semantic event carries:

- Stable `event_id` and `source_id`.
- `source_class` and `event_kind`.
- Bounded JSON `payload` and structured `provenance`.
- Explicit `clock_domain`: `immediate`, `bar_beat` or `performance_seconds`.
- A clock-specific position: no position for immediate events, `{bar, beat}` for bar/beat events, or `performance_time_seconds` for performance-clock events.
- Host-local `monotonic_timestamp_seconds`, set on receipt/execution. It is never interpreted as a remote machine's monotonic clock.
- Optional `duration_seconds` and `freshness_seconds`, bounded `confidence`, `duplicate_policy` and `replay_policy`.
- `accepted` and `schema_version`.

Payloads are size-, depth-, type- and finite-number-bounded. Tempo is 20–300 BPM. Audio features must use a supported feature ID and normalized value. Unknown event kinds, unknown source classes, malformed clock combinations, duplicate identities and stale host-received events are rejected or ignored according to their explicit policy.

Duplicate identity is `(source_id, event_id)`. `reject` is the default; `ignore` is available for explicitly idempotent ingestion. Replay policy is separate from transport sequence deduplication:

- `per_pass`: at most once in the current replay pass.
- `once`: initial execution plus one replay.
- `never`: execute at most once.
- `idempotent`: replay is allowed, with target-side idempotence still required.

A `transport_rewind` event must use `never`; allowing a rewind command to replay itself from a later score position could create a rewind loop.

### OfflineHypothesis

Offline analysis writes `OfflineHypothesis` records into a separate hypothesis collection. A hypothesis includes its event kind, editable payload, evidence, provider provenance, confidence, clock position and status (`pending`, `accepted`, `rejected`).

Only pending hypotheses are editable. Accepted and rejected decisions are terminal. A provider batch is validated atomically and copied into the review queue with provider ID and preparation provenance; it cannot partially mutate the score or promote a candidate. Only an explicitly accepted hypothesis can be promoted into the event stream; the promoted event remains classified as `offline_inferred_hypothesis`. A mapping rule must explicitly set `allow_inferred=true` before such an event can drive a target.

The review panel exposes hypothesis provenance, confidence and timing, and supports inspect/edit/accept/reject. It does not disguise an inference as a supplied fact.

### AudioObservation

A live observation is a measurement envelope, not a semantic MusicEvent or a musical section/motif assertion. It carries:

- Stable `source_id`, fixed `source_class=live_audio_observation`, and `clock_domain=monotonic`.
- Host-local `monotonic_timestamp_seconds`; this is stamped at ingestion and is never treated as a remote device clock.
- A bounded `features` object using normalized values from the allowlist: RMS, peak, low/mid/high band activity, onset, beat confidence and normalized BPM.
- `freshness_seconds`, optional `analysis_window_seconds`, and optional associated `musical_time` when the host can supply a trustworthy bar/beat association. The monotonic capture time remains authoritative for age/latency even when musical position is present.
- Optional overall `confidence` and per-feature `feature_confidence`. Unknown confidence remains unknown; it is not promoted to 1.0. A rule's `minimum_confidence` is applied to the corresponding feature confidence, falling back to overall confidence; when both are unknown the effective mapping confidence is 0.0.
- Bounded `provenance`, including the capture adapter/source and analyser identity when known.

A stale observation or a rule whose confidence threshold is not met is not mapped. Audio-feature rules can target numeric `visual_parameter` values only; they cannot directly activate motifs or assert musical structure. Mapping results preserve the confidence of the feature selected by the rule. Analysis-window duration may remain absent when the capture source does not provide it; C3 must not invent a duration.

## SONATA protocol extension

The new additive route is:

`/eli_lab/v1/music/event`

The route receives the existing SONATA session ID and sequence number plus one UTF-8 JSON string containing a versioned `MusicEvent`. The adapter validates and canonicalizes the payload, then passes it through the existing bounded control queue as `music.event`. The existing session/sequence validation remains authoritative. The older `transport/start`, `transport/stop`, `transport/tempo`, `clock/bar`, `scene/intensity`, macro, cue and heartbeat paths are unchanged.

A representative payload:

```json
{
  "schema_version": 1,
  "event_id": "sonata-motif-entry-01",
  "source_id": "sonic_pi",
  "source_class": "authored_fact",
  "event_kind": "motif_enter",
  "payload": { "motif_id": "motif-alpha" },
  "clock_domain": "bar_beat",
  "musical_time": { "bar": 33, "beat": 1 },
  "confidence": 1.0,
  "provenance": { "patch": "SONATA", "track": "metal-pattern" },
  "duplicate_policy": "reject",
  "replay_policy": "per_pass"
}
```

Structured events arriving in the future on the bar/beat clock are wrapped as `music_event` entries in the existing `PerformanceTimeline`. Events for an already-passed bar/beat are rejected as late. Whole-beat scheduling is supported by the current timeline; fractional beats are preserved in the data contract but are not scheduled live until the existing timeline has a deliberate subdivision extension.

Immediate events execute on receipt. `performance_seconds` events are validated and stored for offline review, but are not dispatched live: the current timeline is bar/beat-based and C3 deliberately does not add a parallel seconds scheduler. Do not describe this as live performance-seconds support.

### Transport semantics

Semantic tempo-change messages update `InternalTransport` and, when Sonic Pi is the active clock, compute the current bar/beat before rebasing the existing external clock anchor at the new beat duration. Musical score position therefore remains stable across the tempo update.

Pause is an immediate command that captures the current external or internal position and disables clock advancement; resume is also immediate and restores that position using the existing tempo. If the external clock is paused before its first bar message, the armed timeline cursor or declared anchor is retained. Rewind advances the music replay pass and rewinds the existing transport/timeline state. No second transport, clock, event queue or scheduler is introduced.

## MappingRule and bounded dispatch

A `MappingRule` declares:

- Source kind: semantic event or live audio feature.
- Event kind/source class/source ID or a supported audio feature ID.
- Target kind: registered `visual_motif`, allowlisted `visual_parameter` or `score_cue`.
- Source and target units, input/output ranges and safety bounds.
- Mode: `trigger`, `linear` or `gate`.
- Clock domain, latency budget, smoothing interval, priority and conflict policy.
- A minimum-confidence threshold and explicit permission for accepted inferred events.

Conflict policies are `highest_priority`, `last_wins`, `reject` and `manual_override`. Multiple rules for one target resolve deterministically; reject wins over an ambiguous mixed policy, and operator overrides suppress automatic results. Audio rules support linear/gate numeric modulation only.

Operator HOLD/RELEASE is a first-class `performer_action` MusicEvent (`manual_override`) with a stable event ID, explicit target, active state, immediate clock and `replay_policy=never`. It is retained in VisualScore event history for inspection, but the active latch itself is runtime operator state and is not restored as an automatic action on project load. The Application wrapper synchronizes the C3 mapping service with the existing `ModulationMatrix`, `LayerPerformanceModifierEngine` and `AutomationDirector` manual-override engines. HOLD suppresses competing automatic writes until explicit RELEASE; project reset clears runtime latches with the existing engines.

Dispatch uses existing application surfaces:

- Motif targets are validated against `Composition.visual_motifs`. Mapped entry events update the active motif state and publish `visual.motif.activated`; a matching authored exit clears that state and publishes `visual.motif.deactivated`.
- Numeric visual-parameter targets pass through `_set_modulation_target`, preserving the existing target allowlist and visual mutation/lock controls.
- Score cues publish `music.score.cue` for the visual director or other registered consumers.

The event-bus cue and motif notifications are integration contracts, not a claim that C3 already implements C1 motif transformation/rendering or the full C4 director. The existing composition/renderer remains the owner of those downstream actions.

## Persistence and compatibility

`VisualScore` serializes to `app_state.performance_settings.visual_score` and includes bounded event history, mapping rules and offline hypotheses. Existing project schema v2 remains unchanged. Projects without this additive field load with an empty VisualScore. Host-monotonic timestamps and live audio observations are not trusted across process restarts; event receipt/execution timing is re-established after loading.

Timeline semantic events validate their embedded MusicEvent and reject duplicate embedded `(source_id, event_id)` identities in addition to the timeline row ID. Invalid VisualScore data is surfaced as a load warning; it is not silently rewritten as authored structure.

## Optional offline analysis providers

The core contract is the small `OfflineAnalysisProvider` protocol. Providers must return hypotheses with evidence and provenance; they must not mutate live transport state or turn measurements into authored facts. Heavy segmentation, embeddings, source separation and multimodal inference remain offline preparation. Cloud services are neither required nor used for live playback.

The branch includes `FeatureNoveltyHypothesisProvider`, a dependency-free baseline for already-computed, normalized feature-frame sequences. It computes a rolling-window equal-weight mean feature-delta score and proposes only generic `phrase_enter` hypotheses on the input's declared bar/beat or performance-seconds clock. It emits stable candidate IDs, feature deltas, window evidence, the exact provider-parameter configuration, analysis provenance and a heuristic confidence score capped at 0.68 (not a calibrated probability). It does not label sections, motifs or patterns, and it explicitly states that novelty is not proof of a phrase boundary. The Application exposes `analyze_offline_music(provider, source, provenance)`; results are appended atomically to the pending review queue and surfaced to the operator dock. This is a preparation baseline, not a replacement for trained MIR segmentation or annotated IDM review.

### Optional provider evaluation gate

No external MIR package or downloaded model is currently a required dependency. The in-tree feature-novelty provider is the reference implementation and uses the application's existing NumPy stack; it has no model weights, no GPU requirement and no separate licensing surface. Its CPU runtime and candidate quality still need measurement on representative IDM material before it should be treated as production segmentation.

Potential providers such as librosa-based feature/segmentation pipelines, Essentia algorithms and madmom models remain candidates only. No one has been selected on name recognition alone. Before a dependency or model is accepted, record its exact version/commit; authoritative license and redistribution terms; upstream release/maintenance status; supported Python versions and Windows wheel/build path; transitive dependencies; CPU/GPU requirements; model artifact size and download source; offline reproducibility; measured throughput and memory; and boundary/section/motif quality on an annotated IDM evaluation set. If any of these fields cannot be verified, mark the provider unqualified rather than silently adding it to the live application.

The initial benchmark corpus should include sparse and dense IDM, irregular or shifting meters, half-time/double-time ambiguity, long evolving textures, abrupt edits, noise/drone passages, and tracks with no clear section boundaries. Report precision/recall or boundary F-score with a declared tolerance, per-track results, false-positive rate, CPU time versus audio duration, peak memory, and failure cases. A provider may propose a section/phrase hypothesis, but it cannot author or activate motif identity without a separate explicit mapping and operator acceptance.

The operator dock's **ANALYZE FEATURE JSON** action accepts either a top-level frame array or an object with a `frames` array, limited to 8 MiB and 20,000 frames. Each frame contains at least two normalized feature values in `[0,1]` and either a `musical_time: {bar, beat}` or `performance_time_seconds`; one file must use one ordered clock domain throughout. A bar/beat import object may declare `beats_per_bar` (1–16; default 4) so the provider validates musical beats against the authored meter. Default settings use a four-frame baseline window, a 0.24 novelty threshold, an eight-beat minimum separation, and a confidence ceiling of 0.68. The analysis ID is derived from the file content for deterministic duplicate detection.

The operator dock also provides **ANALYZE PCM WAV**. `WavFeatureFrameExtractor` decodes local uncompressed integer PCM WAV (8/16/24/32-bit, 1–8 channels, 8–192 kHz), downmixes channels, and extracts RMS, peak, low/mid/high normalized band-energy shares and positive spectral flux in bounded batches. Output remains on the `performance_seconds` clock; no bar alignment is fabricated. The current limits are 256 MiB per source, 20,000 feature frames, and an 8,388,608-sample frame-size × batch-size workspace ceiling. This is local offline preparation and introduces no new package dependency; it does not provide source separation, beat tracking or semantic segmentation. The resulting feature frames are passed to the same pending-hypothesis provider and review path.

WAV extraction parameters (frame size, hop size and batch size) are recorded in analysis provenance so a preparation can be reproduced. A content digest supplies the stable analysis ID. Non-PCM/compressed WAV, invalid channel/sample rate, truncated data and unsupported sample widths are rejected.

Example:

```json
{
  "beats_per_bar": 4,
  "frames": [
    {
      "musical_time": { "bar": 1, "beat": 1 },
      "features": {
        "audio.rms": 0.12,
        "audio.onset": 0.08,
        "audio.low": 0.22
      }
    }
  ]
}
```

Assessment date: **7 December 2026**.

| Candidate                                                | License / maintenance signal                                                                                                                                                                                      | Windows / Python / runtime considerations                                                                                                                                                                                                                                                | Decision                                                                                                                                                                                               |
| -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [librosa 1.0.1](https://pypi.org/project/librosa/1.0.1/) | ISC; PyPI release 12 Nov 2026; production/stable metadata.                                                                                                                                                        | Requires Python ≥3.12. Its 301.5 KiB wheel is platform-independent, but it depends on Numba, NumPy, SciPy, scikit-learn, SoundFile and Soxr; those native/runtime dependencies still need an actual Windows install test. CPU DSP/Numba; no shipped pretrained model or GPU requirement. | Best first evaluation candidate for an optional CPU offline provider. Not added as a mandatory dependency. No IDM quality/performance benchmark was possible without a licensed representative corpus. |
| [Essentia](https://essentia.upf.edu/documentation.html)  | AGPL-3.0-only for the open edition; current PyPI line is a 2.1-beta6 development build. A separate proprietary license is offered by its maintainers.                                                             | C++ core and Python bindings. Official install instructions surfaced Linux x86_64/i686 wheels; PyPI classifiers are POSIX/macOS, not Windows. Optional TensorFlow model integration changes model size and runtime substantially.                                                        | Not selected: license review and a supported Windows distribution path are unresolved for this application.                                                                                            |
| [madmom](https://pypi.org/project/madmom/)               | Original PyPI release 0.16.1 dates to 14 Nov 2018. Package metadata reports BSD code plus CC BY-NC-SA model assets; the current source setup lists Python 3.12 but this alone does not establish release support. | Python/Cython processors with NumPy/SciPy and bundled model files; compiler/build and model distribution need target-Windows verification. CPU inference is possible; model sizes and latency have not been measured here.                                                               | Not selected: release/maintenance confidence, model licensing for redistribution and Windows build support need resolution.                                                                            |

No candidate has passed the required representative-IDM benchmark. Before selecting one, run a fixed, licence-cleared corpus covering dense breakbeat, polyrhythm, sparse IDM, long-form drones, heavy distortion, silence/dropouts and multi-section arrangements. Record cold/warm runtime, real-time factor, peak RAM, model/download size, CPU/GPU use, determinism, confidence calibration and annotated-boundary agreement. Have an operator review whether each proposed boundary or repeated-pattern hypothesis is compositionally useful. Do not promote a feature novelty peak to a named phrase or motif.

## Operator diagnostics

The new MUSIC INTELLIGENCE dock shows recent event source/class/kind, clock and confidence; event ID and provenance (full event JSON is available in the event-row tooltip); the active visual motif name and count of composition objects bound to it; offline hypotheses and their review status; the latest mapping outcome; freshness of live audio observations; last rejected input; and explicit manual HOLD/RELEASE controls. Mapping rule editing and provider configuration remain a later operator workflow.

## Verification and acceptance state

The branch adds focused tests for:

- Section, phrase, motif, pattern, tempo, pause, resume, rewind, duplicate and stale event fixtures.
- Clock/data validation, bounded JSON and malformed OSC payload rejection.
- Existing SONATA legacy route compatibility.
- Motif-entry activation through the Application and PerformanceTimeline; matching motif-exit deactivation and live-audio/semantic-source separation.
- Inferred-hypothesis review and explicit mapping opt-in.
- Mapping units/ranges/safety, priority/conflicts, stale audio and manual override.
- Tempo re-anchoring, pause/resume and deterministic per-pass replay.
- VisualScore round-trip and missing-score legacy project defaults.
- Duplicate embedded semantic event IDs on the existing timeline.

Final Windows Quality passed on the current C3 head `7a61e03fe41fba6caa99ea87c989515cac711942` (GitHub Actions run [#47807914676](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807914676)): Python compilation, Ruff, **153 unit/regression tests**, Japanese font preparation, typography rendering and artifact upload all succeeded. A software test pass is not a sustained live-rehearsal, machine-performance or venue safety certification.

### Explicit remaining work

1. Final C3 Windows Quality is green on branch head `7a61e03fe41fba6caa99ea87c989515cac711942`; run [#47807914676](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807914676) passed compile, Ruff, all 153 tests and the typography proof on 7 December 2026.
2. Run the already-implemented Sonic Pi producer bridge on `feature/m7-c3-sonata-semantic-events` (commit `6c3d9883fd24ddf229b5bb932dc1a520c44c55b9`) through a full 384-bar rehearsal. It emits authored section/phrase events while preserving the existing session/sequence and legacy routes; the default companion `main` branch remains legacy-only.
3. Capture the real OSC trace and validate the full SONATA producer contract, including section/phrase counts, sequence integrity, tempo probe, pause/resume, rewind, duplicate and stale delivery. Preserve raw packets and the accepted event/timeline trace. The checked-in AVTranslator trace fixture is synthetic, not a live capture.
4. Run a licensed IDM corpus evaluation before adding an offline analysis dependency.
5. Extend the existing timeline for declared fractional beat subdivisions if the music generator needs them; do not add a parallel scheduler.
6. Complete downstream director/renderer consumption for motif activations and score cues under the dependent M7-C1/C4 contracts.
7. Decide whether performance-seconds live scheduling belongs in a future extension of the existing timeline clock abstraction.

## SONATA_expanded producer bridge — source integration

The companion Sonic Pi repository now has a separate producer branch:
`https://github.com/ilyaminineli/sonicpi_eli_lab/tree/feature/m7-c3-sonata-semantic-events`

The patch `04_LIVE/SEULPIRLEAMBACY/SONATA_expanded.rb` emits additive `/eli_lab/v1/music/event` envelopes:

- `section_enter` from the existing authored `sp_scene` transitions;
- `phrase_enter` at the existing four-bar boundaries before bar 384.

The bridge reuses the producer's existing session, mutex and sequence counter, while retaining all legacy transport, clock, scene, macro and cue routes. It does not invent motif IDs. The authored arrangement remains 92 BPM, 4/4 and 384 bars; no mid-song tempo change is present in the source.

The expected source trace is 16 section-enter events and 95 phrase-enter events (bars 4 through 380). The AVTranslator branch contains a synthetic protocol fixture and `tests/test_sonata_semantic_trace.py` that validate route compatibility, event semantics, ordering and duplicate rejection. The fixture is explicitly not a raw Sonic Pi capture.

The producer-specific run sheet is `docs/M7_C3_SONATA_REHEARSAL.md`. Full playback, raw OSC capture, tempo probe, live pause/resume/rewind, and operator/artistic review remain outstanding. **C3 rehearsal is not accepted** until that evidence is collected and reviewed.
