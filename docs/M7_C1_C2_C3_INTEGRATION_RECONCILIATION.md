# M7 C1/C2/C3 Integration Reconciliation

**Integration destination:** `integration/avtranslator-consolidation`  
**Starting cumulative base:** `feature/avtranslator-evolution` at `8ea46f3248b66fec75edbe0e34b96080568abdc5`  
**Reconciliation date:** 2026-12-07

This record documents the selective reconciliation of C1, C2 and C3 against the cumulative evolution implementation. It is an integration audit, not a claim that all three workstreams are production-accepted.

## Integration decisions

| Workstream                                      | Integrated                                                                                                                       | Preserved / deferred                                                                                                                                                                                                                                                                               |
| ----------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| C1 — motif grammar and visual memory            | Legacy variation provenance migration; preservation of path/value deltas; defensive atomic composition staging; regression tests | The older manual pattern-audition service was not restored. The cumulative timeline-based audition and cancellation path remains authoritative.                                                                                                                                                    |
| C2 — perceptual orchestration                   | Standalone perceptual evidence model, its 27 focused tests, two versioned JSON schemas and target-profile examples               | C2 remains a separate renderer-independent analysis layer. It is not substituted for the existing live `core.visual_perception` service.                                                                                                                                                           |
| C3 — music intelligence and visual-score inputs | Bounded PCM WAV feature extraction and 11 focused extractor tests                                                                | The older `MusicIntelligenceService`, `FeatureNoveltyHypothesisProvider` and `MusicIntelligencePanel` were not copied into the cumulative application. They target superseded API contracts and media-relative clocks that must not be misrepresented as live monotonic or authored bar/beat time. |

## Shared model and composition changes

### C1 lineage compatibility

The earlier C1 representation stored variation identity, seed and path/value data on `VisualLineage`. The cumulative model owns the variation ID and seed on `VisualObject`. Loading a legacy visual-object payload now migrates the lineage-level ID and seed into the current object-level fields. The detailed `variation_values` path/value record remains on lineage and is retained on subsequent serialization.

New motif-return operations persist the candidate variation values into lineage as well as the current object-level variation identity. Validation bounds the number and size of path/value entries and reserves this detailed variation record for `motif_return`.

### Atomic composition staging

`Composition.add_layers_atomic` keeps its cumulative signature and registry/list ownership. It now deep-copies and normalizes candidate layers and supplied visual objects before validation. The shared layer list and visual-object registry are updated only after every candidate pair has passed. This prevents late batch failures from partially mutating caller-owned candidate objects.

### Application and audition ownership

The cumulative application already provides the current music-intelligence ingress queue, application-thread ownership, timeline execution, and the artist-facing grammar panel's bounded audition path. C1's older audition service was not reintroduced because that would create a second scheduling and restoration owner.

The real `Application.__init__` initializes the visual-score input thread/queue state. Tests that use `object.__new__(Application)` now initialize the same state explicitly, so the fixture exercises the actual constructor contract rather than reporting a false application regression.

`PerformanceTimelineEvent` now normalizes its payload at construction, so malformed visual-cue references fail at the event boundary rather than only when an event is later inserted into the timeline.

## C2 boundary

The C2 perceptual module is imported as a pure model/evidence layer. Its composition adapter reads existing layer and visual-object identities without mutation. It does not acquire renderer, Qt, timeline or application ownership. Keep this module distinct from the existing live visual-perception service until there is an explicit integration contract between perceptual evidence, target profiles and the live workflow.

## C3 boundary and next contract

The PCM WAV extractor produces bounded, normalized feature frames. It is a measurement utility and does not assign semantic labels to audio. Its output is suitable input for a later offline analysis/review stage.

The old C3 offline provider emits candidates in file-relative `performance_seconds` or authored `bar_beat` clocks. The cumulative live engine uses `performance_monotonic` and authored music bar/beat positions. File-relative seconds are not host monotonic timestamps and must not be converted implicitly. The old provider and panel also depend on old service/application methods that are not present in the cumulative architecture.

Before the remaining C3 workflow is integrated, define a typed, persisted offline-media hypothesis with its own media clock and provenance; expose edit/review/accept/reject operations through the cumulative visual-score model; and require explicit alignment to authored bar/beat before promotion to timeline scheduling. Preserve the distinction between measured audio features, inferred hypotheses and authored musical facts.

## Regression coverage added

- Legacy C1 lineage variation metadata migration and round-trip.
- Motif-return path/value provenance persistence.
- Atomic composition staging with caller-object immutability on late failure.
- C2 perceptual model and target assessment tests.
- Bounded PCM WAV decoding, streaming batches, channel handling, integer sample formats and malformed/truncated input tests.
- Timeline visual-cue payload validation at construction.
- Application test fixture initialization matching the production worker-queue contract.

The Windows Quality workflow is enabled for `integration/**`. Record its final run result separately from this design/integration decision log.

## Final branch consolidation record

The canonical retained development branch is `feature/avtranslator-evolution`. The tested consolidation tree is being merged into it with the following source tips retained as merge parents:

- C1 motif grammar / visual memory: `c267527e63b5f91d0e369a31eba6579ca6066767`
- C1 conflict reconciliation: `46afdf3d011cfe58f9918f1769907e039b58b74f`
- C2 perceptual orchestration: `6278dcdba6b174ef54e5ba2b0c9bd60f574d6f12`
- C3 music intelligence / visual score inputs: `a1fa449d56871c6f71281ec4e7409850c907d211`
- Cumulative evolution baseline: `8ea46f3248b66fec75edbe0e34b96080568abdc5` (already an ancestor of the integration tree)

The merge resolution retains the cumulative integration tree as authoritative for the shared application, Composition, Layer/VisualObject, VisualScore, visual audition and timeline contracts. Conflicting earlier implementations are not restored over those contracts. Their original commits remain reachable through the merge parents.

The C1 target-hardware/projector runbook and the C3 music-intelligence, SONATA protocol and rehearsal documents are retained in the consolidated tree. The C3 schema files are explicitly marked as historical producer-contract references pending revalidation against the cumulative Python models. The old C3 offline-hypothesis provider and panel remain deferred because their media-relative clock and service APIs are not drop-in compatible; their source commits remain in the merged history.

**Validation evidence:** Windows Quality run [#47829897584](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47829897584) passed compilation, Ruff, the full test suite (**206 passed**) and Japanese UI typography proof on `ab62e0b178ffc76cb3f148d238c2150350097afc`.

`main` is not changed by this consolidation. The separate source branch refs can be removed after confirming this merge commit is present on `feature/avtranslator-evolution`.
