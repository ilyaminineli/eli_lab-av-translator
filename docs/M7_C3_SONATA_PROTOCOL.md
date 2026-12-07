# M7-C3 SONATA Semantic Event Protocol

> **Historical C3 workstream reference.** Retained from `m7-c3-music-intelligence-visual-score-inputs`. The cumulative branch has a revised `MusicEvent`/`VisualScore` implementation. Treat the linked C3 schemas as archival producer-contract references and reconcile their fields against the current `core/music_intelligence.py` before use. Media-relative seconds are not host-monotonic timestamps and must not be promoted to the live timeline without explicit musical alignment.

**Protocol namespace:** `/eli_lab/v1`  
**Semantic route:** `/eli_lab/v1/music/event`  
**Payload contract:** [MusicEvent v1 JSON Schema](schemas/music-event-v1.schema.json)  
**Implementation:** `core/osc_protocol.py`, `core/music_intelligence.py`

This document specifies the additive semantic-event extension for SONATA producers. It does not replace the established transport, clock, scene, macro, cue or heartbeat messages.

## 1. OSC envelope and delivery

Every message in the namespace begins with the same two OSC arguments:

| Argument     | Type    | Contract                                                                                  |
| ------------ | ------- | ----------------------------------------------------------------------------------------- |
| `session_id` | string  | 1–64 characters from `A–Z a–z 0–9 _ . : -`. Generate a new ID when the producer restarts. |
| `sequence`   | integer | Strictly increasing positive integer, 1–2,147,483,647, for the active session.            |

The semantic route appends exactly one more argument:

| Argument     | Type              | Contract                                                  |
| ------------ | ----------------- | --------------------------------------------------------- |
| `event_json` | UTF-8 JSON string | One complete MusicEvent v1 object; at most 8 KiB encoded. |

Example OSC argument tuple:

```text
/session_id, sequence, JSON_STRING
```

The OSC adapter enforces the existing session and sequence rules before the event enters the existing bounded `ControlEventQueue`. A session ID cannot be reused while retained in adapter history. Messages from a non-active session, duplicate or out-of-order sequence numbers, unknown routes and malformed payloads are rejected. This sequence check is independent from MusicEvent's source/event identity and replay policy.

**Do not create a new sender clock, event queue or transport for semantic messages.** The adapter, `ControlEventQueue`, `InternalTransport` and `PerformanceTimeline` remain the authorities.

## 2. MusicEvent identity and provenance

Every semantic event JSON received through the SONATA route must explicitly contain `event_id`, `source_id`, `source_class`, `event_kind`, `payload`, `clock_domain`, `confidence`, `provenance`, `duplicate_policy`, `replay_policy` and `schema_version`. Clock-specific position is required by the selected clock domain. `monotonic_timestamp_seconds` is assigned by the receiver, not copied from a remote sender.

The five source classes are intentionally non-interchangeable:

| `source_class`                | Meaning                                                                                                            |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `authored_fact`               | Explicitly authored musical/compositional intent.                                                                  |
| `imported_structured_fact`    | A fact imported from a score, sequencer or structured source. Preserve import provenance.                          |
| `offline_inferred_hypothesis` | A proposed interpretation from offline preparation. It remains outside live dispatch until an operator accepts it. |
| `live_audio_observation`      | A measurement from a live audio-analysis path. It is not a section, phrase, pattern or motif label.                |
| `performer_action`            | Explicit operator/performer command, including manual override and transport action.                               |

`source_id` identifies the producer; `event_id` is stable within that source. Duplicate identity is the pair `(source_id, event_id)`, not the OSC sequence number. The default duplicate policy is `reject`; `ignore` is only for a deliberately idempotent producer. Replay policy is separately declared as `never`, `once`, `per_pass` or `idempotent`.

`monotonic_timestamp_seconds` is a receiving-host timestamp. Producers must not use a remote machine's monotonic clock as if it were comparable to the AVTranslator host. The receiver replaces the value with its own monotonic receipt time. Put source time, patch identity, track, file, take and other source-specific details in bounded `provenance` fields instead.

## 3. Clock domains

| `clock_domain`        | Required position                                  | Use                                                                                                                            |
| --------------------- | -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `immediate`           | No musical or performance position                 | Performer actions, transport commands and live observations applied on receipt.                                                |
| `bar_beat`            | `musical_time: { "bar": integer, "beat": number }` | Authored/imported musical structure and score events. Bars are 1-based.                                                        |
| `performance_seconds` | `performance_time_seconds: number`                 | Absolute position on the current performance-time axis; currently validated and stored for offline review, not live-scheduled. |

The position fields are mutually exclusive. Units are seconds, BPM, bars and beats as named; do not encode milliseconds in a seconds field.

The current `PerformanceTimeline` executes bar/beat events at **whole-beat resolution**. Fractional beat values may be preserved in a MusicEvent but are not live-scheduled by this version. A future fractional-beat implementation must extend the existing timeline deliberately; it must not add another scheduler.

A bar/beat event received before its scheduled position is inserted into the existing `PerformanceTimeline`. A target earlier than the current transport cursor is late and is rejected. An event at the current position may execute immediately. Same-position events retain insertion order.

## 4. Semantic event kinds

Structural events require a stable identity field in their payload:

| Event kind                      | Required payload field |
| ------------------------------- | ---------------------- |
| `section_enter`, `section_exit` | `section_id`           |
| `phrase_enter`, `phrase_exit`   | `phrase_id`            |
| `motif_enter`, `motif_exit`     | `motif_id`             |
| `pattern_enter`, `pattern_exit` | `pattern_id`           |

The IDs are authored or imported identities. The audio analyser must not invent them from RMS, peak, spectral flux, centroid, onset, beat confidence or band energy.

Other event kinds:

- `tempo_change`: payload contains `bpm` in the inclusive range 20–300. It is a declared musical fact or imported structured fact, not a conclusion drawn from a live audio BPM estimate.
- `transport_pause` and `transport_resume`: immediate `performer_action` commands. Both require `replay_policy: "never"`.
- `transport_rewind`: a `performer_action` with a bar/beat destination and `replay_policy: "never"`. The rewind command itself must never be replayed by the timeline.
- `audio_feature`: an immediate `live_audio_observation` with a supported `feature_id` and a normalized `value` in [0, 1]. It can drive only a bounded numeric visual-parameter mapping. A `live_audio_observation` cannot assert section, phrase, motif, pattern or tempo facts.
- `manual_override`: immediate `performer_action` with `target_id` and boolean `active`; it is never replayed.

All events must pass runtime schema, type, finite-number, payload-size, provenance-size and cross-field clock validation. Unknown fields, unsupported classes/kinds, malformed positions and invalid ranges are rejected.

## 5. Examples

### Authored motif entry

```json
{
  "schema_version": 1,
  "event_id": "sonata-motif-entry-001",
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

Send this JSON string as the third argument to `/eli_lab/v1/music/event`, after the session ID and sequence integer.

### Tempo change at a score position

```json
{
  "schema_version": 1,
  "event_id": "sonata-tempo-001",
  "source_id": "sonic_pi",
  "source_class": "authored_fact",
  "event_kind": "tempo_change",
  "payload": { "bpm": 124.0 },
  "clock_domain": "bar_beat",
  "musical_time": { "bar": 40, "beat": 1 },
  "confidence": 1.0,
  "provenance": { "patch": "SONATA", "automation_lane": "tempo" },
  "duplicate_policy": "reject",
  "replay_policy": "per_pass"
}
```

The application applies the tempo to the existing transport and re-anchors the external Sonic Pi clock at the current musical position. The bar/beat position is preserved while the new beat duration takes effect.

### Performer pause

```json
{
  "schema_version": 1,
  "event_id": "performer-pause-001",
  "source_id": "performer",
  "source_class": "performer_action",
  "event_kind": "transport_pause",
  "payload": {},
  "clock_domain": "immediate",
  "confidence": 1.0,
  "provenance": { "interface": "operator" },
  "duplicate_policy": "reject",
  "replay_policy": "never"
}
```

### Performer rewind to bar 17, beat 1

```json
{
  "schema_version": 1,
  "event_id": "performer-rewind-001",
  "source_id": "performer",
  "source_class": "performer_action",
  "event_kind": "transport_rewind",
  "payload": {},
  "clock_domain": "bar_beat",
  "musical_time": { "bar": 17, "beat": 1 },
  "confidence": 1.0,
  "provenance": { "interface": "operator" },
  "duplicate_policy": "reject",
  "replay_policy": "never"
}
```

## 6. Legacy route compatibility

The following routes remain valid and retain their established argument shape after `session_id, sequence`:

| Route                          | Remaining arguments              | Meaning                                                                                                                  |
| ------------------------------ | -------------------------------- | ------------------------------------------------------------------------------------------------------------------------ |
| `/eli_lab/v1/transport/start`  | `bpm, beats_per_bar`             | Start a new external Sonic Pi session. BPM 20–300; meter 1–16.                                                           |
| `/eli_lab/v1/transport/stop`   | none                             | Stop the existing external clock.                                                                                        |
| `/eli_lab/v1/transport/tempo`  | `bpm`                            | Set legacy transport tempo.                                                                                              |
| `/eli_lab/v1/clock/bar`        | `bar_index, bpm, beats_per_bar`  | Authoritative external bar packet. AVTranslator interpolates beat position between bar packets using the received tempo. |
| `/eli_lab/v1/scene/select`     | `scene_id, intensity, bar_index` | Select an existing SONATA scene and intensity.                                                                           |
| `/eli_lab/v1/scene/intensity`  | `intensity`                      | Update current scene intensity.                                                                                          |
| `/eli_lab/v1/macro/set`        | `name, value`                    | Set an allowlisted normalized macro.                                                                                     |
| `/eli_lab/v1/cue/trigger`      | `name`                           | Trigger an existing cue.                                                                                                 |
| `/eli_lab/v1/source/heartbeat` | none                             | Refresh producer liveness.                                                                                               |
| `/eli_lab/v1/music/event`      | `event_json`                     | Additive structured semantic-event extension.                                                                            |

Do not rename, remove or reinterpret a legacy route when adding semantic events. Old producers may continue sending bar clock and scene/macro messages without emitting MusicEvent objects.

## 7. Mapping and visual authority

Semantic events may be mapped only by explicitly configured `MappingRule` records. A motif target is resolved against the current composition's registered `VisualMotif` IDs; an unknown motif is rejected. A mapped `motif_enter` publishes `visual.motif.activated`; an authored `motif_exit` clears the matching active motif and publishes `visual.motif.deactivated`. Audio-feature mappings are restricted to numeric visual parameters with declared units, ranges, confidence threshold, freshness, latency, smoothing, priority, conflict and safety settings.

An offline-inferred hypothesis is never a live event while pending. The operator must inspect and explicitly accept it; a mapping must also set `allow_inferred: true`. Accepting a hypothesis does not change its provenance into an authored fact.

Manual HOLD/RELEASE remains authoritative over automatic mappings. Transport, score and mapping data are persisted additively under the existing performance settings. Loading a project without `visual_score` yields an empty score and preserves legacy project compatibility.

## 8. Operational verification

Before a SONATA producer is declared accepted, capture and retain a trace showing:

1. A new session, increasing sequence numbers and a legacy `clock/bar` message.
2. Section, phrase, motif and pattern events with stable IDs and expected bar/beat positions.
3. A tempo change while running, verifying that the score cursor does not jump.
4. Pause and resume, verifying that the cursor remains fixed while paused.
5. Rewind and replay, verifying deterministic per-pass events and that the rewind command does not self-trigger.
6. Duplicate, stale, out-of-order, malformed JSON and malformed clock messages, verifying safe rejection.
7. Manual HOLD/RELEASE while automatic mappings are active.

Unit fixtures do not substitute for a real SONATA patch trace, a long rehearsal or target-machine performance validation.

## 9. Current companion-producer audit

The companion patch is maintained in the separate repository [`ilyaminineli/sonicpi_eli_lab`](https://github.com/ilyaminineli/sonicpi_eli_lab), file [`04_LIVE/SEULPIRLEAMBACY/SONATA_expanded.rb`](https://github.com/ilyaminineli/sonicpi_eli_lab/blob/feature/m7-c3-sonata-semantic-events/04_LIVE/SEULPIRLEAMBACY/SONATA_expanded.rb). Its default `main` branch remains legacy-only; the dedicated producer branch `feature/m7-c3-sonata-semantic-events` contains the additive semantic bridge at commit `6c3d9883fd24ddf229b5bb932dc1a520c44c55b9`.

That producer branch reuses the patch's existing session ID, mutex-protected sequence counter and `sp_av_send` function. It adds a compact `sp_av_music_event` helper that emits versioned JSON through `/eli_lab/v1/music/event`, adds `section_enter` events at each authored `sp_scene` transition, and emits `phrase_enter` events from the existing authored phrase loop. Expected source counts are 16 section events and 95 phrase events over the 384-bar arrangement. The messages identify `sonata_expanded` as source and preserve explicit `authored_fact`, bar/beat position, confidence, provenance, duplicate policy and replay policy.

The current patch does not author AVTranslator `VisualMotif` IDs and has no mid-song tempo change. It must not infer motif identity from scene names or audio features. Tempo-change behaviour therefore requires a separately labelled controlled probe.

The checked-in `tests/fixtures/music_intelligence/sonata_expanded_semantic_trace.json` is explicitly a synthetic protocol fixture, not a packet capture. It verifies adapter shape, additive legacy compatibility and deterministic event identity behaviour; it is not evidence that the producer has been run in Sonic Pi against AVTranslator.

**Remaining producer acceptance:** run the full 384-bar patch from the dedicated producer branch against the C3 AVTranslator branch; capture actual OSC packets; verify the expected section/phrase counts, legacy route continuity, pause/resume, tempo probe, rewind/replay, duplicate/stale delivery and sequence integrity; preserve the full evidence package described in [the SONATA rehearsal runbook](M7_C3_SONATA_REHEARSAL.md). The producer repository is separate and was not modified by this AVTranslator branch.

## 10. Implementation boundaries

- One ingress adapter, one bounded control queue, one internal/external transport authority and one timeline cursor.
- Immediate and bar/beat event execution are implemented; live performance-seconds scheduling is not.
- Whole-beat bar/beat scheduling is implemented; fractional subdivision is not.
- Audio analysis supplies observations only; semantic section/phrase/motif/pattern identities remain authored/imported facts or explicitly accepted offline hypotheses.
- The EventBus motif activation and score-cue notifications are downstream integration contracts. They do not certify that an M7-C1/C4 renderer or visual-director consumer has been implemented.
