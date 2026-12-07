# M7-C3 — SONATA Producer Rehearsal and Evidence Record

> **Historical C3 workstream reference.** Retained from `m7-c3-music-intelligence-visual-score-inputs`. The cumulative branch has a revised `MusicEvent`/`VisualScore` implementation. Treat the linked C3 schemas as archival producer-contract references and reconcile their fields against the current `core/music_intelligence.py` before use. Media-relative seconds are not host-monotonic timestamps and must not be promoted to the live timeline without explicit musical alignment.

**Status:** Source-level producer bridge and synthetic protocol fixture prepared; live Sonic Pi rehearsal not yet executed  
**AVTranslator branch:** `m7-c3-music-intelligence-visual-score-inputs`  
**Producer repository:** `ilyaminineli/sonicpi_eli_lab`  
**Producer branch:** `feature/m7-c3-sonata-semantic-events`  
**Producer patch:** `04_LIVE/SEULPIRLEAMBACY/SONATA_expanded.rb`  
**Producer patch source revision:** `6c3d9883fd24ddf229b5bb932dc1a520c44c55b9` (the code-bearing patch commit); **companion branch documentation head:** `0d2319d259dee40ee2581ded12ac3bf8ea16d9c6` (guide-only follow-up; the patch blob remains `f8d20278d6fc1871bb9788bc9e3940cb6f0c8e1a`)

This is a rehearsal runbook. It does not claim that a Sonic Pi session was run or that raw OSC packets have been captured. The AVTranslator-side synthetic fixture tests route/schema compatibility; the producer must still be exercised in Sonic Pi against a live M7-C3-enabled AVTranslator instance.

## 1. What the producer currently sends

The 384-bar patch is authored at 92 BPM in 4/4. It already has one OSC sender, one startup session ID and one mutex-protected sequence counter. The semantic bridge reuses that exact sender for `/eli_lab/v1/music/event`; it creates no second session, sequence, clock or OSC socket.

Existing legacy messages remain:

- `transport/start` and `transport/tempo`;
- `clock/bar` and `source/heartbeat`;
- `scene/select`;
- `macro/set`;
- `cue/trigger`;
- `transport/stop`.

Additional semantic messages:

| Event           | Trigger                                                                                | Payload                                     | Position            | Expected count |
| --------------- | -------------------------------------------------------------------------------------- | ------------------------------------------- | ------------------- | -------------: |
| `section_enter` | every call to `sp_scene`                                                               | `section_id` from the authored scene symbol | current bar, beat 1 |             16 |
| `phrase_enter`  | every fourth bar in the existing `:sx_prod_macro_motion` loop, before terminal bar 384 | `phrase_id=sonata-phrase-N`                 | current bar, beat 1 |             95 |

Both are `authored_fact`, source ID `sonata_expanded`, confidence 1.0, schema v1, duplicate policy `reject`, replay policy `per_pass`. Event IDs include the producer session. Provenance identifies `SONATA_expanded` and `SEULPIRLEAMBACY`.

No motif_enter event is emitted: the current patch does not author/register AVTranslator VisualMotif IDs. C3 must not invent visual motif identities from the section name or from audio features.

The 92 BPM patch does not contain a mid-song tempo change. Tempo-change behaviour must be verified with a controlled probe at a bar boundary, not by claiming the patch already changes tempo.

## 2. Preconditions

1. Use a clean AVTranslator checkout on the C3 branch and a clean Sonic Pi checkout on the producer branch.
2. Record both exact commit SHAs. Do not use a dirty working tree for the acceptance run.
3. Start AVTranslator and confirm its OSC receiver is listening on 127.0.0.1:57121 (or record the intentional configured host/port).
4. Confirm the final AVTranslator C3 Windows Quality run is green for the commit being rehearsed: [run #47807914676](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807914676), head `7a61e03fe41fba6caa99ea87c989515cac711942`, 153 tests.
5. Open the SONATA_expanded patch and verify the sample root. Record whether all local sample paths resolve.
6. Confirm the selected AVTranslator project contains the intended registered VisualMotifs/mapping rules if motif mapping is part of the downstream test. Do not fabricate motif IDs to satisfy the fixture.
7. Start raw OSC capture before the patch starts; capture address, OSC argument types/values and receive timestamp. Preserve the unmodified capture.

## 3. Full 384-bar rehearsal

Run the full patch without editing its source while it is running.

Expected evidence:

- One new producer session ID after patch start.
- Strictly increasing sequence numbers across legacy and semantic messages in the same session.
- One `transport/start` with 92 BPM and meter 4; a legacy `transport/tempo` remains present.
- 384 ordered `clock/bar` messages, with no missing or duplicated bar number.
- 16 `section_enter` messages, each aligned to the section transition and using the exact authored section symbol.
- 95 `phrase_enter` messages at bars 4, 8, …, 380; no event beyond the 384-bar form and no phrase event in the terminal `:end` section.
- Every semantic message decodes as a MusicEvent v1, has `source_class=authored_fact`, clock `bar_beat`, beat 1, confidence 1.0, the declared provenance and a unique session-scoped event ID.
- Legacy `scene/select`, macro and cue traffic continues to reach the same receiver and is not suppressed by semantic sends.
- One terminal `section_enter(end)`, `cue/trigger(end)` and `transport/stop`, with no repeated stop/terminal loop.

The event counts are expected source behaviour, not a claim that those packets have already been observed in a full performance. If scheduling races or packet loss change the counts/order, retain the raw capture and fix the producer or transport integration rather than adjusting the acceptance expectation to match an unexplained trace.

## 4. Controlled transport and clock probes

The producer patch is fixed at 92 BPM. Run the following probes as separate labelled test passes, with the original performance stopped or in a dedicated test copy:

### Tempo change

At a known current bar/beat, send one authored `tempo_change` MusicEvent and the existing `transport/tempo` message at the same declared position. Verify the current position is preserved and subsequent bar duration follows the new BPM. Restore 92 BPM before the full performance run.

### Pause/resume

Use the operator/performer command path to send immediate `transport_pause` and `transport_resume` events with:

- `source_class=performer_action`;
- `clock_domain=immediate`;
- `replay_policy=never`.

Verify the cursor stops during pause and resumes without skipping/duplicating a due score event.

### Rewind/replay

Send a `transport_rewind` performer-action event with a bar/beat destination and `replay_policy=never`. Verify the existing PerformanceTimeline replays the scheduled semantic event according to its `per_pass` policy while the rewind command itself is not replayed.

### Duplicate and stale events

Replay a previously captured semantic event with the same `(source_id, event_id)` and verify duplicate policy rejection. Deliver an event after its declared freshness window and verify it is rejected/ignored according to the C3 contract. Also test out-of-order OSC sequence numbers and invalid session IDs through the same adapter.

These are test probes, not additional semantic events authored by the existing musical arrangement.

## 5. Synthetic protocol fixture

AVTranslator repository fixture:

- `tests/fixtures/music_intelligence/sonata_expanded_semantic_trace.json`

Test:

- `tests/test_sonata_semantic_trace.py`

The fixture includes legacy routes, authored section/phrase events, a controlled tempo probe, pause/resume/rewind performer commands and a repeated phrase event for duplicate rejection. Its description explicitly states that it is synthetic and not a raw Sonic Pi capture.

Run the focused test:

```powershell
python -m pytest tests/test_sonata_semantic_trace.py -q
```

Then run full Windows Quality. Do not count the synthetic fixture as the live rehearsal pass.

## 6. Evidence package

For one live run, preserve:

```text
M7-C3-SONATA-Rehearsal/
  manifest.json
  avtranslator-commit.txt
  sonicpi-producer-commit.txt
  c3-windows-quality-url.txt
  producer-session-id.txt
  raw-osc-capture/
  decoded-semantic-events.jsonl
  decoded-legacy-events.jsonl
  event-count-summary.json
  tempo-probe/
  pause-resume-probe/
  rewind-replay-probe/
  duplicate-stale-probe/
  avtranslator-timeline-screenshots/
  performance-recording/
  failures-and-recovery.md
  reviewer-signoff.md
```

Minimum summary:

| Measure                             |      Expected | Actual |
| ----------------------------------- | ------------: | ------ |
| session ID                          |    1 fresh ID | record |
| sequence gaps                       |             0 | record |
| clock/bar packets                   |           384 | record |
| section_enter                       |            16 | record |
| phrase_enter                        |            95 | record |
| invalid semantic packets            |             0 | record |
| duplicate semantic IDs accepted     |             0 | record |
| pause holds cursor                  |           yes | record |
| resume continues from held position |           yes | record |
| rewind command replays itself       |            no | record |
| score event per-pass replay         | deterministic | record |
| legacy route regression             |          none | record |

A missing raw capture, a missing packet, a duplicate accepted identity, a clock jump, a replayed rewind command or a suppressed legacy route must be recorded as a failure, not silently omitted.

## 7. Acceptance decision

| Layer                              | Status                                                                                                                                                                                             |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| SONATA producer source bridge      | Implemented on separate producer branch                                                                                                                                                            |
| AVTranslator protocol/schema tests | Synthetic fixture and regression suite passed in Windows Quality run [#47807914676](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807914676) (153 tests); no live trace yet |
| 384-bar Sonic Pi execution         | Not run                                                                                                                                                                                            |
| Raw OSC packet trace               | Not captured                                                                                                                                                                                       |
| Tempo/pause/resume/rewind probes   | Not executed live                                                                                                                                                                                  |
| Operator/artistic review           | Not performed                                                                                                                                                                                      |

**C3 SONATA rehearsal remains OPEN** until the exact producer revision is played through the intended Sonic Pi/AVTranslator installation and the evidence bundle is reviewed. The actual producer currently has no authored mid-song tempo change and no VisualMotif IDs; do not mark either as covered by the full-playback trace.
