# Artistic QA — Evidence and Rehearsal Report

> Copy this file for each review run. Keep the raw logs, project files, source assets and captures alongside the report. Never fill unknown values with estimates.

## 1. Run identity

| Field                        | Value                                                   |
| ---------------------------- | ------------------------------------------------------- |
| Run ID                       |                                                         |
| Date/time + timezone         |                                                         |
| Reviewer / operator          |                                                         |
| Repository                   | `ilyaminineli/eli_lab-av-translator`                    |
| Branch                       |                                                         |
| Commit SHA                   |                                                         |
| Application version/build    |                                                         |
| M7 milestone and revision    |                                                         |
| Project file(s) and revision |                                                         |
| Score / timeline revision    |                                                         |
| Random seed(s)               |                                                         |
| Evidence class               | CI / local inspection / target-GPU / venue              |
| Run duration                 |                                                         |
| Result                       | PASS / FAIL / BLOCKED / NOT RUN / PASS WITH LIMITATIONS |

## 2. Environment

| Field                                          | Value |
| ---------------------------------------------- | ----- |
| OS + build                                     |       |
| CPU                                            |       |
| RAM                                            |       |
| GPU                                            |       |
| GPU driver                                     |       |
| GPU API / version                              |       |
| Display / projector / LED                      |       |
| Output count                                   |       |
| Output resolution(s)                           |       |
| Output refresh rate(s)                         |       |
| Scaling / color mode                           |       |
| Audio interface / route                        |       |
| Audio sample rate / buffer                     |       |
| Application window / output mode               |       |
| Ambient / venue conditions relevant to the run |       |

## 3. Sources and reproducibility

| Asset role        | Filename / URI | Version or hash | License / permission | Notes |
| ----------------- | -------------- | --------------- | -------------------- | ----- |
| Music             |                |                 |                      |       |
| Video             |                |                 |                      |       |
| Images / textures |                |                 |                      |       |
| Fonts             |                |                 |                      |       |
| Project / score   |                |                 |                      |       |
| Other             |                |                 |                      |       |

Record whether the run used synthetic test footage or approved artistic material. Synthetic assets may support throughput and deck tests but do not support artistic-quality acceptance.

## 4. Cases executed

| Fixture ID                  | Started | Completed | Evidence path | Status | Notes |
| --------------------------- | ------- | --------- | ------------- | ------ | ----- |
| `01-complex-idm`            |         |           |               |        |       |
| `02-ambient-plateau`        |         |           |               |        |       |
| `03-polymetric-contrast`    |         |           |               |        |       |
| `04-motif-breakdown-return` |         |           |               |        |       |
| `05-live-multilayer-set`    |         |           |               |        |       |

For each case, record the complete source and score revision, seed, operator actions and any deviation from the brief.

### Per-case artistic review

**Fixture ID / title:**  
**Visual proposition:**  
**Primary figure and ground:**  
**Intended attention hierarchy:**  
**Expected visual form and musical relationship:**  
**Expected stillness / subtraction / contradiction:**

| Question                                                 | Observation and evidence | Status |
| -------------------------------------------------------- | ------------------------ | ------ |
| Is visual identity recognisable over time?               |                          |        |
| Can a motif return with meaningful change?               |                          |        |
| Can it develop, be interrupted, disappear and reappear?  |                          |        |
| Does the work choose stillness or subtraction?           |                          |        |
| Are phrases and transitions perceptible?                 |                          |        |
| Can visuals contradict or move independently from music? |                          |        |
| Are figure/ground and attention preserved?               |                          |        |
| Are mappings diverse rather than one-feature/one-effect? |                          |        |
| Can the artist understand and override the director?     |                          |        |

**Strongest artistic success:**  
**Most important artistic failure or uncertainty:**  
**Concrete backlog action:**

## 5. Technical observations

### Frame pacing

| Metric                    | Target | Observed | Evidence source |
| ------------------------- | -----: | -------: | --------------- |
| Target FPS                |        |          |                 |
| Nominal frame budget (ms) |        |          |                 |
| Achieved FPS              |        |          |                 |
| Frame time p50 (ms)       |        |          |                 |
| Frame time p95 (ms)       |        |          |                 |
| Frame time p99 (ms)       |        |          |                 |
| Maximum frame time (ms)   |        |          |                 |
| Dropped / missed frames   |        |          |                 |
| Run duration              |        |          |                 |

### Resource and output stability

| Metric                      | Start | Peak | End | Instrument / evidence |
| --------------------------- | ----: | ---: | --: | --------------------- |
| CPU process load            |       |      |     |                       |
| GPU utilization             |       |      |     |                       |
| GPU frame time              |       |      |     |                       |
| VRAM                        |       |      |     |                       |
| Process RAM                 |       |      |     |                       |
| Queue depth                 |       |      |     |                       |
| History / simulation memory |       |      |     |                       |

| Question                                                                      | Result / reproduction notes |
| ----------------------------------------------------------------------------- | --------------------------- |
| Are preview and projector coherent and GPU-resource independent?              |                             |
| Are queues, history and simulation memory bounded?                            |                             |
| Are pause, tempo change, rewind and event ordering correct?                   |                             |
| Are seed, project state and render reproducible within declared limits?       |                             |
| Are lock, override, freeze, undo and recovery dependable?                     |                             |
| Does offline rendering preserve exact frame timing and audio synchronization? |                             |
| Are errors, dropped sources and device loss recoverable?                      |                             |

Mark unavailable telemetry **NOT INSTRUMENTED**. Do not use CPU submission time as a substitute for GPU execution time.

## 6. Timing and determinism

| Test                        | Input / expected result | Observed result | Drift / sync error | Status |
| --------------------------- | ----------------------- | --------------- | ------------------ | ------ |
| Stable clock                |                         |                 |                    |        |
| Pause / resume              |                         |                 |                    |        |
| Tempo change                |                         |                 |                    |        |
| Rewind / seek               |                         |                 |                    |        |
| Duplicate event             |                         |                 |                    |        |
| Late / missing event        |                         |                 |                    |        |
| Same seed / same input      |                         |                 |                    |        |
| Cross-GPU render comparison |                         |                 |                    |        |
| Offline frame/audio sync    |                         |                 |                    |        |

State separately whether the claim is state determinism, render determinism or perceptual equivalence.

## 7. Safety and accessibility

**Safety profile/build:**  
**Screening tool + version:**  
**Manual reviewer:**  
**Test pattern set / seed set:**  
**Affected area and viewing conditions:**

| Hazard / accessibility area                   | Tested? | Result / evidence | Status |
| --------------------------------------------- | ------- | ----------------- | ------ |
| Flash frequency and luminance change          |         |                   |        |
| Saturated-red transitions                     |         |                   |        |
| High-contrast patterns / large-area changes   |         |                   |        |
| Periodic stripes, grids and spatial frequency |         |                   |        |
| Fast motion / camera movement                 |         |                   |        |
| Stochastic output across seeds                |         |                   |        |
| Macro extremes / transition bursts            |         |                   |        |
| Reduced motion / low-flash mode               |         |                   |        |
| Text and symbol legibility                    |         |                   |        |
| Runtime hard-limit precedence                 |         |                   |        |
| Safe fallback                                 |         |                   |        |

Any unverified hard runtime limit blocks public-projection acceptance. Record the exact safety intervention and confirm the final output, not only the generator input.

## 8. Failures and backlog

| ID  | Category | Status | Severity | Case / timestamp | Expected | Observed | Reproduction steps | Evidence | Owner / next action |
| --- | -------- | ------ | -------- | ---------------- | -------- | -------- | ------------------ | -------- | ------------------- |
| AQ- |          |        |          |                  |          |          |                    |          |                     |

Separate confirmed defects from missing instrumentation, unsupported capabilities and questions requiring further rehearsal.

## 9. Evidence inventory

| Evidence file | Type                                                 | SHA-256 | What it supports |
| ------------- | ---------------------------------------------------- | ------- | ---------------- |
|               | logs / capture / project / render / metrics / report |         |                  |

Suggested naming: `<run-id>_<case-id>_<evidence-type>_<sequence>.<ext>`.

## 10. Acceptance decision

| Dimension     | Status | Evidence links | Open blockers |
| ------------- | ------ | -------------- | ------------- |
| Artistic      |        |                |               |
| Operational   |        |                |               |
| Temporal      |        |                |               |
| Technical     |        |                |               |
| Safety        |        |                |               |
| Accessibility |        |                |               |

**Overall decision:** PASS / FAIL / BLOCKED / NOT RUN / PASS WITH LIMITATIONS

**Accepted scope and configuration:**

**Known limitations / exclusions:**

**Required follow-up before next gate:**

**Reviewer sign-off:**  
**Operator sign-off:**  
**Date:**

A green CI result or a screenshot alone cannot approve this run. Keep evidence class and acceptance scope explicit.
