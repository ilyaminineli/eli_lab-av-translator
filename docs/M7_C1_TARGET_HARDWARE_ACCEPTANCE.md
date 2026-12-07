# M7-C1 Target Hardware, Projector and Venue Acceptance

> This runbook is retained from the C1 workstream and updated for the cumulative branch. The legacy Anchor/FragmentField script on the source branch uses superseded audition/operation APIs; construct the test composition with the current `VisualOperationEngine` and `build_visual_pattern_audition` APIs. A Windows CI pass is not physical hardware acceptance.

**Status:** Prepared for target-machine execution; not yet executed or accepted  
**Software baseline:** Consolidated baseline `ab62e0b178ffc76cb3f148d238c2150350097afc`; Windows Quality [run #47829897584](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47829897584) passed compile, Ruff, **206 tests** and Japanese typography proof.  
**Current branch:** `feature/avtranslator-evolution` (canonical consolidation destination)  
**Purpose:** Close the remaining target-GPU/projector, long-session and venue-safety acceptance item without confusing automated software CI with physical-output evidence.

This document is a runbook and evidence contract. It is not a report that target hardware has already been tested. Complete it on the intended performance computer, GPU, projector and venue output path. Attach raw evidence and record failures as well as passes.

## 1. Acceptance boundary

C1 software acceptance is substantially complete. The outstanding item is:

- projector/target-GPU rendering;
- long-session stability;
- venue-specific safety review for flashing, strobing, high motion and dense visual patterns.

The GitHub Windows Quality workflow does not prove that a specific GPU driver, projector, cable/adapter chain, display mode, venue lighting or audience-facing installation is safe. A CI pass must remain separate from this hardware sign-off.

**Do not change the C1.7 checklist to complete until all required evidence below is attached and reviewed.**

## 2. Freeze the test build

Before connecting the projector, create a test manifest and freeze the exact build.

Record:

| Field                    | Required value                                                                  |
| ------------------------ | ------------------------------------------------------------------------------- |
| Git commit SHA           | Exact commit used for the physical test                                         |
| Branch and dirty state   | Branch name; clean/dirty; patch hash if dirty                                   |
| Release/package identity | Executable/build artifact hash and version                                      |
| OS and build             | Windows edition, version and build number                                       |
| Python/runtime           | Python version and packaged/unpackaged mode                                     |
| GPU                      | Vendor, exact adapter/model, device ID and dedicated/shared VRAM                |
| GPU driver               | Driver version/date                                                             |
| OpenGL                   | Runtime version, vendor, renderer and required capabilities                     |
| Displays                 | Every connected display ID, mode, resolution, refresh and scaling               |
| Projector                | Manufacturer/model, native resolution, refresh, input and signal mode           |
| Signal path              | GPU port, adapters, extenders, cable type/length, switchers and capture devices |
| Color/output             | Pixel format, color range, HDR/SDR, scaling and orientation                     |
| Application config       | Window/fullscreen mode, preview/projector configuration and all output settings |
| Test operator/reviewer   | Names/roles and local time zone                                                 |
| Venue constraints        | Audience distance, ambient light, screen size and required safety policy        |

Photograph the physical signal chain and display settings where practical. Do not publish serial numbers or other private device identifiers in public logs.

## 3. Pre-flight checks

1. Start from the frozen clean build and verify the build hash.
2. Run the C1.6/C1.7 focused tests and the full Windows Quality suite for that exact SHA; capture the workflow URL and test summary.
3. Connect the actual projector through the intended venue signal chain. Confirm its native resolution and supported refresh rate in Windows before launching AVTranslator.
4. Verify the application reports the intended GPU adapter and OpenGL renderer. Do not infer the active device from the device list alone when a hybrid GPU system is used.
5. Open the intended preview and projector outputs. Confirm they are stable, correctly oriented, correctly scaled and independently usable.
6. Load a copy of the Anchor/FragmentField fixture. Verify stable VisualObject IDs, motif references and expected Layer associations before audition.
7. Confirm the operator can cancel an audition and that restoration does not overwrite a later operator edit.
8. Confirm a newly locked Layer rejects the attempted operation. Confirm freeze/hold/enable controls behave as documented.

Any wrong output routing, unexpected identity change, locked-object write, crash, driver reset, visual corruption or failure to cancel is a stop condition.

## 4. GPU and projector rendering checks

Run each scenario at the actual output mode. Capture the desktop/output signal and the AVTranslator application state at the same time.

| Scenario                     | Procedure                                                            | Pass condition                                                         |
| ---------------------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| Cold start                   | Start application with projector connected and selected              | No GL initialization error, crash, blank output or wrong adapter       |
| Warm restart                 | Close/reopen outputs and reload the same project                     | Both outputs recover and composition identity persists                 |
| Static composition           | Hold Anchor and FragmentField with no audition                       | No unexplained drift, scaling, color or geometry mismatch              |
| One-step audition            | Trigger each supported gesture family once                           | Correct bounded transform; no flash/strobe or unintended repetition    |
| Cancel/restore               | Cancel each audition from the UI                                     | Only audition-owned fields restore; subsequent operator edits remain   |
| Locked target                | Lock the target immediately before audition/commit                   | Operation is rejected without partial mutation                         |
| Preview/projector separation | Change preview and projector output under the normal workflow        | No cross-output resource destruction, stale texture or context failure |
| Display mode change          | Change resolution/refresh only through the normal supported workflow | App either recovers correctly or fails safely with a clear message     |
| Recovery                     | Disconnect/reconnect the projector once, only if safe for the rig    | No persistent corruption; app can safely reselect output               |

Record GL errors, driver resets, missing frames, visible tearing, flicker, unexpected alpha/blend behaviour, scaling artefacts, texture corruption and output loss. Do not dismiss a failure because it disappears after restarting.

## 5. Long-session stability run

**Proposed minimum rehearsal duration: 90 minutes.** This is a proposed test duration for review, not an already accepted project-wide threshold.

Use the same project and output chain throughout. Keep the actual projector active. A suggested sequence:

1. 10 minutes: idle/static Anchor and FragmentField.
2. 20 minutes: repeated one-shot gesture audition across supported transform types.
3. 15 minutes: fracture/return fixture inspection and deterministic same-input replay.
4. 15 minutes: deliberate breakdown concealment, hold/freeze and cancel/restore.
5. 15 minutes: repeated lock rejection, manual edit after audition, and safe restoration.
6. 15 minutes: mixed normal operation, pause/rewind/replay through the existing PerformanceTimeline and controlled output restart if required.

At a minimum capture the following at start, every 15 minutes and end:

- CPU use and process working set/private bytes;
- GPU engine use, dedicated/shared GPU memory and temperature if the driver exposes them;
- output refresh/resolution and application-reported frame rate if available;
- frame-time distribution or equivalent diagnostic capture (p50/p95/p99);
- dropped/stalled frames and visible output defects;
- GL errors, Python exceptions, Qt warnings and driver/device resets;
- operation count, audition/cancel count and lock-rejection count;
- composition revision and object/Layer identity checks;
- application responsiveness and ability to stop/cancel safely.

**Pass condition:** no crash, hang, memory/resource growth that prevents continued safe operation, GPU context loss, output corruption, unexpected mutation, stuck audition or unbounded autonomous activity. Any numerical performance target must be agreed against the actual output refresh budget before the run; record the target and measured values rather than retroactively choosing a threshold.

## 6. Venue and audience-safety review

C1 audition is one gesture step at a time and does not loop patterns or synthesize a strobe. The code-level transform bounds do not guarantee that a particular composition, projector, screen size, contrast, ambient light or viewing distance is safe.

The venue reviewer must:

- inspect the complete authored fixture and every supported audition transform at the actual projected size;
- confirm no rapid luminance alternation, full-field flash, stroboscopic pattern, unintended repetition or high-contrast sequence is introduced;
- evaluate perceived motion, screen occupancy, contrast and audience viewing distance in the real installation;
- inspect the densest intended composition and the fastest supported motion;
- verify hold, freeze, cancel and safe output stop are reachable by the operator;
- evaluate any additional audience, venue or jurisdictional photosensitivity requirements;
- document any excluded gesture/material/setting and ensure it is disabled for the venue configuration.

No safety claim should be inferred from the bounded transform constants or unit tests. If a sequence is questionable, remove it from the venue configuration and obtain qualified venue/safety review.

## 7. Evidence package

Create one evidence folder per physical run. Suggested contents:

```text
M7-C1-Hardware-Acceptance/
  manifest.json
  windows-quality-run.txt
  gpu-opengl-report.txt
  display-projector-settings/
  signal-chain-photos/
  cold-warm-start/
  anchor-fragmentfield/
  preview-projector-separation/
  long-session/
  venue-safety/
  failures-and-recovery/
  reviewer-signoff.md
```

Use this JSON structure for the top-level manifest (populate real values; do not leave placeholders in a submitted pass report):

```json
{
  "schema_version": 1,
  "run_id": "replace-with-unique-run-id",
  "status": "not_run",
  "tested_commit": "replace-with-exact-commit-sha",
  "quality_workflow_url": "replace-with-windows-quality-run-url",
  "operator": "",
  "reviewer": "",
  "test_started_local": "",
  "test_ended_local": "",
  "computer": {
    "os_build": "",
    "cpu": "",
    "gpu": "",
    "gpu_driver": "",
    "opengl_version": "",
    "opengl_renderer": ""
  },
  "projector": {
    "model": "",
    "native_resolution": "",
    "refresh_hz": 0,
    "input": "",
    "signal_chain": []
  },
  "outputs": [],
  "long_session": {
    "duration_minutes": 0,
    "crashes": 0,
    "hangs": 0,
    "driver_resets": 0,
    "gl_errors": 0,
    "dropped_frames": null,
    "frame_time_p95_ms": null,
    "memory_growth_bytes": null
  },
  "safety_review": {
    "reviewed": false,
    "photosensitivity_review": "",
    "motion_review": "",
    "venue_conditions": "",
    "restrictions": []
  },
  "results": [],
  "failures": [],
  "artifacts": [],
  "signoff": {
    "hardware_operator": "",
    "runtime_owner": "",
    "venue_safety_reviewer": "",
    "c1_owner": ""
  }
}
```

A `null` measurement means it was not measured. Do not convert missing data to zero. A run with unresolved failures, missing safety review or missing sign-off remains `not_accepted`.

## 8. Acceptance decision

All rows must be evidenced:

| Gate                                                   | Current evidence                                                                                                                                                                                              | State   |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- |
| C1.6/C1.7 current-head Windows Quality, lint, tests    | [Run #47807462965](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47807462965), commit `12a98e1bee4c71cabcb80ff91f6e9cf1b6dfa5cc`, compile + Ruff + 113 tests + Japanese typography proof | Pass    |
| Target GPU identified and OpenGL capabilities recorded | Requires target machine report                                                                                                                                                                                | Not run |
| Actual projector signal path and output modes          | Requires physical projector                                                                                                                                                                                   | Not run |
| Preview/projector resource separation                  | Requires dual-output test                                                                                                                                                                                     | Not run |
| Anchor/FragmentField output and audition behaviour     | Automated example exists; projected output review outstanding                                                                                                                                                 | Partial |
| Long-session stability                                 | Requires 90-minute target run                                                                                                                                                                                 | Not run |
| Venue photosensitivity/motion review                   | Requires venue-specific reviewer                                                                                                                                                                              | Not run |
| Evidence bundle and owner sign-off                     | Requires completed run package                                                                                                                                                                                | Not run |

**C1 hardware acceptance status: OPEN.** Close only after the evidence package is attached, failures resolved or explicitly dispositioned, and the hardware/runtime/venue/C1 owners sign the result.
