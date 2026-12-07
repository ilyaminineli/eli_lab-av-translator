# Agent Prompt — M7-D through M7-G Visual Material and Renderer Development

## Mission

Create a small number of technically strong, compositionally coherent visual material families that AV Maestro can reuse as authored motifs and visual scores. Do not build an unrelated effect catalogue.

## Governing reading

Read Volume 11, docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md, docs/M7.md and docs/ARCHITECTURE.md. Inspect the ModernGL renderer, effect pipeline, generators, feedback history, particle systems, media layers, capability checks and tests.

## Material families

### M7-D — Geometric and vector drawing

Paths, Bézier geometry, contours, recursive systems, animated strokes, hatching, accumulation and field-driven drawing. Provide stable identity, bounded parameter vocabulary, deterministic seeds and transformation semantics.

### M7-E — Temporal and printmaking processes

Feedback, routed echoes, stutter, erosion, halftone, grain, thresholding, displacement and reorderable material stages. Define history lifetime, reset/freeze semantics, bounded buffers and per-output ownership.

### M7-F — Signal as visual material

Spectrogram, phase geometry, frequency-domain surfaces, spectral particles and waveform deformation. Treat these as deliberate signal visualisations; do not claim an audio feature identifies musical form or motif semantics.

### M7-G — Spatial and 3D foundation

Prototype depth, parallax, procedural meshes, instancing, displacement and camera work in a separately bounded renderer. Feed output into the existing compositor. Capability-detect required graphics features and preserve fallback.

## Contract for each generator/material

Specify artistic purpose; source inputs and units; output type; stable identity and motif compatibility; material family and permitted transformations; parameter ranges and seed policy; update clock/pause/freeze/reset; CPU/GPU/memory/history limits; preview/projector ownership; safe fallback; operator controls; tests, benchmarks and target-hardware acceptance.

## Non-negotiable constraints

Preserve Layer as renderable unit. Keep ontology free of Qt/OpenGL/GPU resources. Do not share GL resources or feedback histories across preview/projector. Keep OpenGL 3.3 live support and gate higher capabilities. Avoid unbounded feedback, particle growth, queues or history. Reuse existing abstractions where appropriate. No AI service is a render dependency.

## Acceptance

Each material needs a polished representative preset, motif/gesture use case, deterministic repeat tests, resource limits, dual-output lifecycle tests and target-GPU evidence. Measure performance rather than claim it from source inspection.
