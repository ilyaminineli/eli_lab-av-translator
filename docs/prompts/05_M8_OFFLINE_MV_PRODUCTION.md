# Agent Prompt — M8 Offline Music-Video Production

## Mission

Build an offline music-video production path on AVTranslator's shared visual composition and score model. It is a focused generative MV environment, not a general-purpose nonlinear editor and not a window-capture recorder.

## Read first

Read Volume 11, docs/AVTRANSLATOR_EVOLUTION_STRATEGY.md, docs/M7.md, docs/ROADMAP.md, docs/ARCHITECTURE.md and docs/PROJECT_FORMAT.md. Inspect renderer, video decks, media path persistence, timeline, generator state, clocks and output handling.

## Core decision

Live and offline share VisualBrief, VisualIdentity, Composition, VisualScene, VisualObject, motif/gesture/pattern grammar and VisualScore. They may have distinct schedulers, render contexts and resource policies. Do not destabilise live mode.

## M8-A — project-time and render contract

Define exact evaluation inputs: project time/frame index, frame rate/timebase, resolution, output profile, seed, asset manifest, project revision and generator versions. Generators must evaluate at an explicit time or expose a deterministic stepping contract. Identify simulations that cannot yet be rendered deterministically.

## M8-B — offline renderer

Create a separate render service/context that evaluates one frame or bounded frame batch, uses its own resource ownership, writes frames/image sequences/video stream, supports cancellation/resume and reports progress. It must not capture the application window. Record exact project/asset/generator state in a render manifest. Do not assume the preview GL context can be reused off-thread.

## M8-C — shot and camera authoring

Add a minimal shot/sequence model for scene order, shot duration, camera/framing keyframes, transitions, source-media references and per-shot overrides. Reuse the visual ontology. Preserve exact timing and deterministic sequence playback.

## M8-D — export and synchronization

Encode rendered frames and mux the selected audio master. Define start offset, duration, frame count, codec/container, sample rate and channel layout. Verify duration, frame count and audio/video alignment. A successful file write does not prove synchronization.

## M8-E — QA

Test exact frame evaluation, deterministic rerender, missing/relinked media, seed/version capture, cancellation/resume, memory stability, audio/video sync and output integrity. Add higher-resolution profiles only after measurements on supported Windows hardware.

## Constraints

Do not add a second ontology, rewrite the live renderer, claim unsupported 4K/60 output, hide missing assets, omit render manifests or require AI-generated content. Preserve provenance for external and generated assets.

## First vertical slice

Render a short VisualScore to a deterministic image sequence using an explicit frame timebase and saved seed. Verify reproducibility within a declared target. Add audio muxing only after frame/time integrity is demonstrated.
