# M7-D–G — Visual Material and Renderer Foundation

**Implementation branch:** `feature/m7-dg-visual-material-renderer`  
**Base:** `main`  
**Scope:** first bounded implementation slice for M7-D, M7-E, M7-F and M7-G.  
**Status:** implementation foundation; full milestone acceptance remains open.

This document records implemented contracts and explicit gaps. A material family is not accepted merely because a helper or shader exists. Artistic presets, deterministic fixtures, resource ceilings, output lifecycle tests and target-GPU measurements remain separate acceptance evidence.

## Governing source and constraints

The branch follows `docs/M7.md`, `docs/ARCHITECTURE.md`, and the Volume 11 IDM Visual Instrument manual at `docs/guides/IDM_Visual_Instrument_Visual_Composition_Generative_Art_and_Live_Concert_Architecture.md`. The referenced `docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md` is not present on the branch and must be reconciled when that document becomes available.

Non-negotiable architecture:

- `Layer` remains the renderable unit. New generators are ordinary composition layers and enter through the existing compositor.
- VisualObject, VisualMotif, signal records and material descriptors remain CPU-side/authored data. They do not own Qt widgets, GL contexts, textures, framebuffers or renderer handles.
- Every preview/projector `RenderEngine` owns a `Compositor`; each compositor owns its own per-Layer spatial renderers, feedback engine, textures, framebuffers and simulation resources. No GL object or mutable history is shared across outputs.
- OpenGL 3.3 is the baseline. The new spatial shaders are `#version 330`; required capabilities are checked against the output context. A failed spatial path leaves the ordinary Layer/compositor path available.
- CPU work is bounded, and no AI service is a render dependency.

## M7-D — Geometric and vector drawing

### Current implementation

The existing geometry generator now accepts four new material patterns alongside its established ring/grid vocabulary:

- **Bézier:** deterministic, seeded cubic curve families rendered as a static source plate; motion remains a layer/compositor transform, not a second timing system.
- **Contours:** seeded, multi-harmonic closed contours with a stable geometry signature when the seed and parameters are unchanged.
- **Recursive:** bounded nested geometric subdivisions and diagonals.
- **Hatching:** line sets clipped to the generator canvas.

`generators.materials` provides a reusable vector contract:

| Contract                 |                   Bound |
| ------------------------ | ----------------------: |
| Bézier paths per request |                      12 |
| Segments per path        |                     256 |
| Points per path          |                   2,048 |
| Hatch segments           |                   2,048 |
| Coordinate space         |    normalized [0, 1] XY |
| Seed                     | unsigned 31-bit integer |

The geometry seed and optional motif ID are authored in generator settings, exposed in the generator inspector, and participate in the raster fingerprint. A generated path carries a stable path ID independent of its variation seed; changing the seed changes geometry but not path identity. Bounded affine transforms preserve the path ID, motif ID and seed. If the artist leaves motif ID blank, the rasterizer supplies a layer-scoped identity.

### Remaining M7-D acceptance

The first drawing slice uses the established CPU rasterizer for geometry authoring and the existing GPU compositor for animation and transforms. It does not yet provide a dedicated GPU vector-path renderer, runtime field-driven path deformation, editable path handles, or a target-hardware benchmark. Those are follow-on M7-D tasks, not completed claims.

## M7-E — Temporal and printmaking processes

### Current implementation

The existing ordered per-layer stage chain is extended with **halftone, seeded grain, erosion and displacement**. Each stage preserves an optional stable `stage_id`, a bounded seed and authored order. Legacy stages receive deterministic IDs when loaded. The live stack remains capped at eight stages and is evaluated in the existing layer shader; it is not a second effect engine.

Available authoring presets:

- **Riso Plate:** monochrome reduction, halftone screen and seeded paper grain.
- **Worn Master:** erosion, threshold and seeded grain.

`generators.materials.apply_material_stages` is a deterministic CPU reference implementation for offline preview and golden-fixture work. It preserves alpha and refuses images above 2,073,600 pixels. It is not called on the live per-frame render path.

The global `FeedbackEngine` remains the post-composition output-level temporal accumulator, with its own five-frame ring per compositor/output. It is separate from the live per-Layer `LayerFeedbackBank`, which stores copied GPU source textures before the global post pass. `TemporalMaterialHistory` and `LayerHistoryBank` are CPU reference utilities, not the live Layer echo/stutter storage. The spatial renderer registry is compositor-local: each active spatial Layer owns a distinct renderer and output target, with at most four renderers per output.

### Remaining M7-E acceptance

The live compositor routes one temporal stage per Layer through an output-local GPU `LayerFeedbackBank`. `echo` adds a decayed prior source frame; `stutter` blends toward a selected prior frame. Delay is bounded to 1–5 frames, decay to 0–1, and the Layer panel exposes route settings, capture freeze/resume and reset. Each Compositor has its own GL-context-bound history textures and source framebuffers; source replacement, Layer removal, reset generation, memory pressure and Compositor release have explicit cleanup paths. Temporary Layer-slot or history-budget pressure produces a capacity warning and retries on later frames; GPU-copy errors are separately cached and fall back to ordinary Layer compositing. The CPU `LayerHistoryBank` remains a reference utility and is not the live feedback store.

Remaining M7-E acceptance is visual rehearsal across representative compositions, confirming stage ordering and mask/alpha behavior, and measuring the cost of multiple temporal Layers on the intended GPU. The separate output-level `FeedbackEngine` remains independent from Layer-routed echo/stutter.

## M7-F — Signal as visual material

### Current implementation

`rendering.signal_visuals` provides bounded, renderer-independent conversion of supplied sample windows into:

- normalized waveform polylines;
- phase-plot point geometry from a delayed sample pair;
- log-spaced spectral magnitudes with frequency values in Hz;
- fixed-bin, fixed-column spectrogram history.

| Input/output          | Contract                                                                  |
| --------------------- | ------------------------------------------------------------------------- |
| Sample format         | finite mono or interleaved/multichannel float samples, clipped to [-1, 1] |
| Maximum sample window | 65,536 samples                                                            |
| Waveform/phase output | at most 2,048 normalized XY points                                        |
| Spectrum              | at most 256 spectral bins, frequencies reported in Hz                     |
| Spectrogram           | at most 256 bins × 256 columns                                            |
| History semantics     | explicit append, freeze and reset                                         |

The spectrum is a measurement of a finite signal window. It does **not** identify musical notes, motifs, sections, phrase roles or compositional intent. The functions accept a caller-supplied sample block and have no AI dependency. The existing `AudioCaptureService` now publishes raw windows through a read-only `AudioBlockQueue` alongside feature frames: at most four blocks, 8,192 samples per block, eight channels and 1 MiB total. Each block carries sample rate and monotonic timestamp. `Application.audio_signal_block()` exposes the latest consumed block to future signal-material consumers.

### Remaining M7-F acceptance

These functions and the bounded raw-block handoff are signal-data foundations, not yet an integrated live signal visualizer layer. Add operator-selected window/hop/calibration and a compositor-visible signal material before claiming the full M7-F milestone.

## M7-G — Spatial and 3D foundation

### Current implementation

`rendering.spatial.SpatialMeshRenderer` is a bounded renderer instantiated by a per-output `SpatialRendererRegistry`, one per active spatial Layer. It draws a procedural displaced plane with camera projection, normals/light response and a limited number of instances, then exposes its output texture to the existing layer compositor. It does not create a second scene graph or bypass Layer ordering, blending, opacity, effects or the final output transform.

| Resource           |                                                                                                  Limit |
| ------------------ | -----------------------------------------------------------------------------------------------------: |
| OpenGL requirement |                                                                                                    3.3 |
| Mesh resolution    |                                                                                    8–64 cells per axis |
| Instances          |                                                                                                   1–16 |
| Internal output    |                                                                 ≤ 1,920 × 1,080 and ≤ 2,073,600 pixels |
| Renderer owner     | one per active spatial `Layer`, inside its output's `Compositor` / GL context; at most four per output |
| Fallback           |                                            cached 2D geometry plate through ordinary Layer compositing |

The renderer detects the context's GL version and does not attempt the spatial shader path below GL 3.3. Each active spatial Layer has a distinct target texture, depth buffer, mesh buffers and shader program. Preview and projector therefore own separate renderers even when their Layer IDs match. A per-layer 2D geometry source is kept available by RenderEngine as a fallback when the spatial path is unavailable or fails. Hidden/removed/over-budget spatial renderers are released, and GPU resources are also released by the owning compositor on output teardown.

### Remaining M7-G acceptance

The initial renderer is a single displaced-surface family, not a general 3D engine. Mesh families, user camera controls beyond the bounded prototype, instanced motif/material variety, renderer telemetry and target GPU/device validation remain open. Test both preview and projector on the intended Windows GPU; source inspection is not performance evidence.

## Tests and acceptance evidence

New deterministic tests cover:

- seeded Bézier equality and stable path IDs;
- vector/hatch geometry bounds and resource caps;
- deterministic printmaking output and alpha preservation;
- ordered material-stage IDs/seeds and legacy stage normalization;
- temporal history frame/byte caps, freeze, pause, reset and copy isolation;
- bounded waveform/phase/spectrum output and spectrogram freeze/reset/independent instances;
- OpenGL capability decisions, bounded procedural mesh generation, per-Layer renderer caps, failure-cache behavior, and fake-context preview/projector registry isolation;
- spatial generator setting clamps.

The test suite does not prove shader compilation on every driver, preview/projector GL-context separation at runtime, or target-GPU frame times. Those require native Windows CI and device acceptance. Capture both CPU submission time and GPU execution time; do not infer GPU performance from the existing CPU render timer alone.

## Acceptance status

| Area | Foundation                                                                                                                       | Remaining evidence                                                                                                |
| ---- | -------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| M7-D | deterministic vector geometry patterns                                                                                           | GPU path renderer/field deformation, presets in rehearsal, target-GPU benchmark                                   |
| M7-E | live per-Layer GPU echo/stutter routing, delay/decay/freeze/reset, output-local history ownership and ordered printmaking stages | visual rehearsal, temporal-stage ordering/mask-alpha review, multi-Layer GPU cost and output lifecycle acceptance |
| M7-F | waveform/phase/spectrum/spectrogram data transforms                                                                              | explicit live sample-window routing and compositor/operator integration                                           |
| M7-G | GL 3.3 displaced mesh renderer and 2D fallback                                                                                   | native driver/shader checks, dual-output lifecycle and target-GPU measurements                                    |

No milestone is marked complete by this foundation commit.

## Target-machine GPU validation

Run on the intended Windows/GPU machine from the repository root:

```powershell
python benchmarks/validate_m7_gpu.py --iterations 120 --output artifacts/m7-gpu-validation.json
```

This creates two independent headless OpenGL 3.3 contexts on separate worker threads, compiles the compositor and spatial renderer shaders on both, and measures GPU Layer-history copy plus `ctx.finish()` at 1280×720 and 1920×1080. It records the actual vendor, renderer, GL version and per-output median/p95/max copy latency. The JSON report is a GPU microbenchmark, not an end-to-end AVTranslator frame-rate or long-session acceptance result. Run it on the target device and attach the report before closing M7-G.

### Hosted Windows smoke result (not target acceptance)

The hosted Windows runner executed the GPU validation script but both standalone WGL context attempts failed before shader compilation with `wglCreateContextAttribsARB not found`. The JSON report is attached to [Actions run 47805459466](https://github.com/ilyaminineli/eli_lab-av-translator/actions/runs/47805459466). This is a hosted-runner context-creation limitation, not a measurement of the intended Windows GPU. Run the validation command on the actual target device or a self-hosted Windows runner with a working OpenGL 3.3 driver; no GPU performance figures are claimed from the hosted attempt.

## Reproducible CPU benchmark

Run from the repository root on the target Windows machine:

```powershell
python benchmarks/benchmark_m7_materials.py --warmups 3 --repeats 25 --output artifacts/m7-material-benchmark.json
```

The report records median/p95 CPU timings and the runner environment for deterministic Bézier path generation, waveform point reduction, phase geometry, spectral magnitude calculation and bounded spectrogram-history appends. It does not render 640×360 signal plates or measure GPU work. It explicitly marks GPU rendering as unmeasured. M7-G acceptance still requires a live OpenGL 3.3 context, independent preview/projector render measurements, frame-time distributions, and device/driver details; do not substitute this CPU benchmark for those measurements.
