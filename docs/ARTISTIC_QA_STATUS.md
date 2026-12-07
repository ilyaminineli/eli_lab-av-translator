# Artistic QA — Initial Workstream Audit

**Date:** 7 December 2026  
**Branch:** `m7-artistic-qa-rehearsal-acceptance`  
**Base:** `main`  
**Purpose:** establish what is prepared, what can be verified automatically, and what remains blocked by runtime integration or physical testing.

## 1. Current baseline

The repository already contains the five reference composition definitions in `tests/fixtures/artistic_qa/manifest.json`, a native project generator, a manifest validator and a dedicated fixture test module.

The fixtures cover:

- 64-bar complex IDM with syncopation, seven-beat counter-cycle, subtraction and return;
- 64-bar ambient form with a long plateau and gradual development;
- 64-bar polymetric form with four- and five-beat cycles and deliberate omissions;
- 64-bar motif fracture / lineage / seeded return;
- 48-bar four-deck live set with geometry, particles and typography.

The test module exercises native project creation and round-trip persistence, timeline serialization, visual object identity and motif lineage, multi-deck state, and deterministic variation sidecar generation.

## 2. What this baseline proves — and does not prove

| Area                                   | Current evidence in repository                                                                                                    | Workstream assessment                                        |
| -------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| Scenario coverage                      | Five required fixture families and acceptance statements exist                                                                    | Prepared                                                     |
| Manifest validation                    | A Python validator checks required scenarios and several data contracts                                                           | Prepared; validator hardening belongs to this branch         |
| Project construction                   | Generator builds native `.eliav` project recipes                                                                                  | Prepared                                                     |
| Identity / lineage persistence         | Fixture tests assert object and motif associations after load                                                                     | Automated coverage exists; execution must be confirmed by CI |
| Seeded variation                       | Test checks deterministic variation artifact generation                                                                           | Automated coverage exists; execution must be confirmed by CI |
| Runtime pattern playback               | Manifest explicitly says MotionGesture / VisualPattern are persisted declarative models, not an accepted autonomous playback path | Not established; do not claim playback acceptance            |
| Artistic visual quality                | No completed human review record is present in the initial fixture suite                                                          | Not run                                                      |
| Pause / tempo / rewind / live override | Fixture serialization alone cannot validate runtime behaviour                                                                     | Not run / blocked by runtime test                            |
| Frame pacing / GPU / memory            | No target-machine telemetry is attached to the fixture definitions                                                                | Not run                                                      |
| Preview / projector independence       | Requires separate real output contexts and target hardware                                                                        | Not run                                                      |
| Runtime safety                         | No dedicated safety acceptance evidence is included in this fixture set                                                           | Blocked pending verifiable implementation and screening      |
| Offline audio/frame sync               | No accepted audio-mux/render measurement is included in the fixture suite                                                         | Not run                                                      |

**Important:** the presence of a test function is not the same as a successful test execution. This audit does not claim that pytest, Ruff, Windows CI, local playback or target hardware were run during this workstream.

## 3. Repository observations

1. `docs/M7.md` names the Volume 11 visual-instrument guide as the governing M7 creative and architectural reference.
2. The prompt-mentioned `docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md` path is not present in this repository snapshot. The checked-in Volume 11 guide and active M7 / roadmap documents are used as the canonical references.
3. The Quality workflow's push branch filters originally covered `m7/**` but not the hyphenated `m7-artistic-qa-rehearsal-acceptance` branch. This workstream should add a matching branch filter so direct pushes receive CI.
4. The initial fixture test module contains an unused import; remove it so Ruff can validate the new test file.
5. Synthetic `test-*.mp4` assets are throughput fixtures, not material for an artistic-quality decision.

## 4. Acceptance status at audit start

| Evidence class          | Status                | Reason                                                                        |
| ----------------------- | --------------------- | ----------------------------------------------------------------------------- |
| Automated CI            | NOT RUN in this audit | Must be confirmed by a branch-specific Windows Quality run                    |
| Local visual inspection | NOT RUN               | Requires opening projects in AVTranslator and recording observations          |
| Target-GPU rehearsal    | NOT RUN               | Requires named target machine, driver, GPU telemetry and output configuration |
| Venue rehearsal         | NOT RUN               | Requires the actual projector / LED / audio chain and physical surface        |

**Overall workstream status: BLOCKED for artistic and live acceptance.** This is not a claim that the product failed; those tests have not yet been performed. Fixture and test infrastructure can be accepted independently once CI passes.

## 5. Verification backlog

These are evaluation requirements and implementation dependencies, not all confirmed product defects. Keep product fixes on their owning M7 implementation branches.

| ID    | Work item                                                                                                        | Type                         | Exit evidence                                                     |
| ----- | ---------------------------------------------------------------------------------------------------------------- | ---------------------------- | ----------------------------------------------------------------- |
| AQ-01 | Run and retain branch-specific Windows Quality evidence for the fixture generator, validator and tests           | CI verification              | Successful run linked to exact commit                             |
| AQ-02 | Rehearse all five cases with approved artistic source material and complete evidence reports                     | Artistic verification        | One completed report per case, with reviewer notes and captures   |
| AQ-03 | Verify pattern / gesture runtime scheduling and behaviour only after the owning M7 integration exists            | Integration dependency       | Expected vs observed phrase, pause, freeze and override behaviour |
| AQ-04 | Measure frame-time percentiles, missed frames, GPU time, VRAM and memory growth under realistic multi-layer load | Instrumentation / target-GPU | Repeatable three-pass benchmark with target configuration         |
| AQ-05 | Test independent preview and projector GPU resource ownership                                                    | Target-GPU                   | Simultaneous output recording plus device/context evidence        |
| AQ-06 | Verify transport pause, tempo change, rewind, late events and deterministic replay                               | Temporal verification        | Timing matrix with drift, event order and repeatability evidence  |
| AQ-07 | Verify lock, override, freeze, undo, cancel, fallback and device-loss recovery                                   | Operational verification     | Recorded control/recovery rehearsal                               |
| AQ-08 | Establish a verifiable runtime safety profile and final-output screening path                                    | Safety dependency            | Hard-limit precedence tests, recorded screening and manual review |
| AQ-09 | Measure offline frame timestamps/count and synchronized audio output                                             | Render verification          | Decoded output measurements and declared sync tolerance           |
| AQ-10 | Validate legibility, contrast, reduced motion and visual hierarchy on the actual audience surface                | Accessibility / venue        | Viewing-distance inspection and sign-off                          |

## 6. Workstream rules

- Keep test infrastructure and evidence documents on this branch.
- Do not implement M7-C1/C2/C3 product features here.
- Never convert a missing test or missing capability into a pass.
- Do not use synthetic footage as the sole basis for artistic acceptance.
- Preserve failing logs, captures and reproduction steps.
- Update this status file only when new evidence has actually been produced.

## 7. CI run record

- **Quality run #823** on commit `6bf3cbecb1f6184594e79a6e02afe48624ec041f` reached compilation but failed at Ruff. The test suite and typography proof were skipped. Findings were one unused import in the project generator and three line-length violations.
- The unused import and formatting violations were corrected in subsequent commits, including `f8950a2b58c53f34a4f8af8859dbaca745a12ca1`.
- **Quality run #836** was started on the corrected commit `f8950a2b58c53f34a4f8af8859dbaca745a12ca1`. Its final result must be recorded after completion; no test pass is claimed here.
