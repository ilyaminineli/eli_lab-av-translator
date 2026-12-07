# AVTranslator Evolution Strategy

## From live visual rig to an intelligent audiovisual composition instrument

**Date:** 7 December 2026  
**Programme:** M7 — Unified Generative Audiovisual Instrument; M8 — Offline Music-Video Production  
**Status:** Product and architecture strategy; implementation remains governed by milestone checklists  
**Repository:** https://github.com/ilyaminineli/eli_lab-av-translator  
**Governing reference:** [Volume 11 — IDM Visual Instrument](guides/IDM_Visual_Instrument_Visual_Composition_Generative_Art_and_Live_Concert_Architecture.md)

---

## 1. The central decision

AVTranslator should evolve beyond a capable live VJ environment into an **IDM-oriented audiovisual composition instrument**: a system that understands authored musical structure, builds and remembers visual identity, develops motifs and phrases, manages attention and visual form, and can perform the same authored work live or render it as a finished music video.

The next major leap is not a bigger effect catalogue and not an autonomous AI that continually changes the screen. It is a compositional intelligence layer: an explainable, memory-bearing visual director that proposes and applies bounded decisions inside an artist-authored visual language.

The visual system must behave as a second compositional voice. It may synchronise with the music, move in counterpoint, anticipate, delay, contradict, preserve a long still passage, or deliberately ignore a local transient. It must not assume that every beat deserves a visible accent or that a louder signal means a larger visual event.

### Product identity

- A conventional audio visualizer maps signal values to visible parameters.
- A conventional VJ mixer gives the operator immediate control over clips, layers and effects.
- AVTranslator should combine those capabilities with an authored visual ontology, musical structure, recurring visual memory, perceptual orchestration, a controllable director and a reproducible visual score.

The goal is not to replace manual VJ practice. It is to make authored visual composition easier to design, perform, revise and reproduce.

## 2. One composition, two production modes

Live and Music Video production must share one authored visual work rather than grow into two separate applications.

The shared work contains VisualBrief, VisualIdentity, Composition, VisualScene, VisualObject, VisualMotif, MotionGesture, VisualPattern, VisualPhrase, VisualScore, VisualCue, MappingRule, musical references, timing declarations, performer intent, seeds, assets, provenance, locks and safety profile.

| Live performance                                          | Offline music-video production                        |
| --------------------------------------------------------- | ----------------------------------------------------- |
| Wall-clock / transport-driven execution                   | Frame-accurate project-time evaluation                |
| Strict frame and latency budgets                          | Quality and render-time budgets                       |
| Recoverable degradation and safe fallback                 | Deterministic rerender and render manifests           |
| Immediate performer intervention                          | Authored shot, camera and timeline decisions          |
| Preview/projector own independent GPU contexts            | Dedicated export renderer/context and render queue    |
| No heavy model or network dependency in the critical loop | Optional offline analysis and AI-assisted preparation |
| Live surface output                                       | Encoded master with synchronized audio                |

Both modes evaluate the same semantic composition and visual score. They may use different schedulers, resource policies and GPU contexts. Do not capture the application window as the final MV architecture. Offline mode must evaluate the composition at exact times/frames and write an export manifest.

M8 is not a mandate to build a general-purpose nonlinear editor. It should focus on AVTranslator's strengths: visual composition, generative material, recurring motifs, music structure, scene development and deterministic rendering.

## 3. AV Maestro: the intelligent visual director

Working name: **AV Maestro**. The name describes a role, not a requirement to use a language model at runtime.

AV Maestro is a hierarchical, composition-aware director that maintains a model of the current work and selects among bounded visual actions. M7-A already provides a unified director foundation; M7-C4 should deepen it after motif, perceptual and score contracts are stable.

### 3.1 Levels of direction

1. **Work / show:** proposition, identity, long-range arc, safety and output profile.
2. **Track / movement:** visual form, major contrasts, section plan, returns and transformations.
3. **Section:** dominant scene state, material family, density trajectory and visual role.
4. **Phrase / cycle:** motif development, gesture sequence, omissions, interruptions and returns.
5. **Object / frame:** bounded parameter changes, reveal, conceal, freeze, transformation and local composition.

High-level decisions should not be recomputed every frame. They update on authored structural events, performer actions, scene transitions or a bounded planning tick. Frame-level rendering stays deterministic and inexpensive.

### 3.2 Director state

A planning snapshot combines:

- **MusicalContext:** transport, time signature, section, phrase, motif/voice references, authored events and clock domain.
- **AudioObservationContext:** measured signal values, source, analysis window, timestamp, freshness, confidence and uncertainty.
- **VisualCompositionContext:** current scene, objects, motif membership, gesture/pattern state, identity, lineage and recent decisions.
- **PerceptualContext:** foreground/background roles, density, contrast, salience, motion activity, negative space and legibility estimates.
- **ArtistIntentContext:** VisualBrief, authored score, mapping rules, locks, overrides, preferred/forbidden materials and operating mode.
- **RuntimeContext:** frame budget, GPU/CPU budgets, queue pressure, output state, available generators and safety profile.
- **VisualMemory:** scene snapshots, motif appearances, phrase history, omissions, transformations, accepted decisions and rejected proposals.

The snapshot is data-only. It must not contain Qt or GPU resources.

### 3.3 Memory horizons

- **Immediate memory:** current phrase, active gestures, recent accents, pending transitions and temporary overrides.
- **Track memory:** motif appearances, scene returns, transformations, omissions, density arcs and section history.
- **Work memory:** VisualIdentity, preferred motif families, visual rules, authored constraints, scene templates and relationships among tracks or movements.

A returning motif may preserve geometry and motion identity while changing material, scale or spatial role. An interrupted return may deliberately omit a component. An object may be destroyed while its lineage or gesture identity survives.

Do not infer motif membership from visual similarity. Authored identity and provenance remain explicit.

### 3.4 Candidate-and-commit loop

1. Receive a meaningful input: authored event, section/phrase marker, audio observation, performer action, scene change or bounded planning tick.
2. Interpret it using declared source type, clock, freshness and confidence.
3. Form a VisualIntent describing the desired compositional relationship.
4. Generate a small candidate set from authored mappings, motif grammar, scene rules, gesture patterns and permitted director strategies.
5. Reject candidates that violate safety, locks, mutation contracts, assets, timing or runtime budgets.
6. Estimate identity continuity, visual density, salience, figure/ground, contrast, motion, continuity, musical relationship and resource cost.
7. Rank candidates against the VisualBrief and score. Holding the current image is a valid choice.
8. Preview or audition proposals where the mode permits. A proposal is not a committed mutation.
9. Commit through the existing mutation boundary and record the decision.
10. Preserve enough state to undo, replay or reproduce the decision.

Candidate generation must not mutate live Composition or Layer objects. Candidate state remains detached until validated and committed atomically.

### 3.5 Explainability, determinism and authorship

Each accepted decision should retain its triggering event or reason, source class/confidence, VisualIntent, mapping/score IDs, candidate summaries, selected action, seed, generator version, parameter changes, object/scene identity, performer override state, expected perceptual effect, resource estimate and undo/replay information.

A useful explanation is concrete: “The phrase boundary arrived; the FragmentField motif returned with its geometry preserved, but the secondary layer stayed concealed to maintain negative space.”

The director must support manual, assisted, hybrid and automatic operation. A performer can hold a scene, freeze a motif, override density, lock an object, accept or reject a proposal. A rejected proposal must not have changed the composition.

## 4. Music intelligence: distinguish facts from observations

Music understanding must not collapse into beat detection. The instrument needs structural information, rhythmic relationships and confidence-aware signal observations.

### 4.1 Input hierarchy

1. **Authored musical facts:** SONATA/OSC events, transport, tempo/meter maps, composition markers, section/phrase boundaries, motif/voice identity and performer cues.
2. **Imported structured material:** MIDI, cue sheets or annotations, preserving source identity and time domains.
3. **Offline audio analysis:** beat/downbeat and tempo hypotheses, onset maps, novelty, structural boundaries, timbral/texture descriptions, optional source separation and embeddings.
4. **Live audio observations:** existing RMS/peak/band/onset features and only additional low-latency features shown to be useful.

An offline model may propose a section boundary. It does not turn that hypothesis into an authored fact. The artist must be able to inspect, edit, accept or reject inferred markers.

### 4.2 Event and observation contract

Where applicable, each event/observation carries a stable event/source ID, source class (authored/imported/inferred/live-observed), event type/payload, clock domain/timestamp, musical time, duration or validity window, confidence/provenance, freshness and duplicate/replay policy.

Use musical time for score relationships and monotonic/wall-clock time for runtime scheduling. Do not pretend a bar/beat clock is frame-accurate video time. Tempo changes and pauses must not corrupt alignment.

### 4.3 Analysis strategy

Start with SONATA structured events, the current transport and existing low-level observations. Treat additional analysis packages and models as a separate evaluation. Verify current maintenance, Windows/Python compatibility, runtime cost, GPU/CPU requirements, model size, licence, redistribution terms, privacy and output quality on representative IDM material.

Do not add a large model to the live application just because it performs well offline. Do not make cloud access required. Do not send user audio to a remote service without explicit opt-in.

## 5. Visual composition ontology and perception

C0 establishes renderer-independent VisualObject identity, Layer association, lineage and mutation contracts. C1 adds composition-owned motif, gesture and pattern registries. Later work should make these entities useful to a visual composition.

Core entities:

- **VisualBrief:** artistic proposition, relationship to music, preferred material, constraints and output profile.
- **VisualIdentity:** stable palette, geometry, material, texture, motion principles and stylistic limits.
- **VisualObject:** identifiable authored/generated object associated with one existing renderable Layer.
- **VisualMotif:** recurring recognisable form, gesture, transformation or behaviour. Many object realizations may reference one motif.
- **MotionGesture:** reusable semantic motion such as orbit, drift, pulse, fall, rotate, fracture, gather, assemble, dissolve or hold.
- **VisualPattern:** repeatable ordered temporal arrangement with explicit time basis.
- **VisualPhrase:** perceptible visual unit with opening, development, interruption and ending.
- **VisualScene:** objects, spatial roles, attention plan, current state and transition intent.
- **VisualScore:** planned trajectory of scenes, motifs, phrases, cues and transformations over musical or project time.
- **VisualCue / MappingRule:** explicit source-event/intention to bounded visual action relationship.
- **VisualEvent:** timed occurrence such as reveal, conceal, spawn, morph, cut, freeze or camera change.
- **PerceptualEstimate:** estimated density, contrast, salience, motion activity, overlap, figure/ground and legibility.
- **DirectorDecision:** inspectable proposal, selection, commit or rejection with provenance and replay data.

Do not duplicate the musical ontology. A musical motif remains a musical entity; a VisualMotif has its own identity and may relate to multiple musical entities.

### 5.1 Perceptual orchestration

M7-C2 should begin with bounded, explainable measurements: occupied screen area, approximate object overlap, foreground/background roles, luminance/contrast range, edge/texture activity, motion/activity budget, negative-space estimate, dominant object and output-specific legibility.

The first version does not need a large vision model. The system should compare the composition to its authored target. Density may be intentionally high; accidental clutter, masking or loss of the anchor may not be.

### 5.2 Relationship modes

Make the audiovisual relationship explicit: synchronised accent, complementary counterpoint, independent parallel development, delayed response, anticipation, contradiction, omission/stillness, structural transition or performer-directed interruption. Literal synchronisation is not the default.

## 6. Visual material strategy

Build a few coherent material families rather than disconnected effects:

- **Geometric/vector drawing:** paths, Bézier geometry, contours, recursive systems, hatching, animated strokes and field-driven drawing.
- **Temporal/printmaking:** feedback, routed echoes, stutter, erosion, halftone, grain, thresholding, displacement and accumulation.
- **Fields/generative systems:** flow fields, curl-noise, particles, cellular patterns, reaction-diffusion-like systems and fragmentation/reassembly.
- **Signal materials:** spectrograms, phase geometry, spectral particles and waveform deformation.
- **Spatial/2.5D/3D:** depth layers, parallax, procedural meshes, instancing, displacement, camera movement and volumetric appearances.

A family needs identity, bounded parameter vocabulary, characteristic motion, transformation rules, persistence/reset semantics and known resource requirements. The existing OpenGL 3.3/ModernGL path remains the live baseline. Higher-end capabilities must be optional and gated. Do not require a renderer rewrite or OpenGL 4.x for the first useful M7 slice.

## 7. AI as a studio assistant

AI can help with offline track hypotheses, asset search, concept/reference boards, footage segmentation, depth/optical-flow preparation, masks, continuity checks and candidate explanations. It must not become a required live renderer or remote per-frame dependency.

The procedural visual system remains the core engine. Any model must be optional, replaceable and evaluated for maintenance, platform compatibility, latency, resource use, licensing, redistribution, privacy and quality. Preserve generated/external asset provenance and require consent before remote processing of user media.

## 8. Live performance requirements

- Bounded queues, event processing, planning cadence and simulation budgets.
- No remote model/network dependency in the critical path.
- Stable frame-time budget and measured GPU timing.
- Deterministic event/seed handling where requested.
- Recoverable decoder, asset, device and output failures.
- Immediate performer override and lock precedence.
- Safe fallback to a valid last-known composition.
- Independent preview/projector GL resources and histories.
- Explicit flash, luminance, high-motion and pattern safety profiles.
- Target-Windows and venue-style rehearsal before release claims.

Dropping an optional visual flourish is better than losing transport, freezing the interface or failing the projector.

## 9. M8 — Offline music-video production

M8 is a separate production stream built on shared composition/score records.

- **M8-A — Project-time/render contract:** exact frame/time evaluation, timebase, resolution, output profile, seed, asset manifest, generator versions and render manifest.
- **M8-B — Offline render backend:** dedicated context/service, exact-frame evaluation, bounded worker/queue, cancellation/resume and progress. Do not capture the application window.
- **M8-C — Shot/camera authoring:** sequence, shot duration, camera/framing keyframes, transitions and shot-specific overrides.
- **M8-D — Export/synchronization:** encode rendered frames, mux selected audio master, verify duration, frame count, offsets and sync.
- **M8-E — Production QA:** deterministic rerender, missing-asset preflight, continuity checks, long-run render and validated hardware profiles.

Do not turn M8 into a general NLE. Live and offline share the authored work, not necessarily their scheduler or resources.

## 10. Creative demonstrations

**Complex IDM live set — stable anchor, unstable surface:** a geometric anchor persists; a FragmentField develops through syncopation and phrase-level events. A breakdown removes secondary material while preserving the anchor. A later return uses the same motif identity in a seeded new arrangement. Performer can hold, freeze, adjust density, lock an object and accept/reject scene proposals.

**Slow cinematic MV — long plateau with internal change:** one environment develops over a long passage. Camera movement is slow; phrase/timbre changes alter material, texture and depth gradually. Structural events create authored shot boundaries. Stillness is active composition, not a failure to react.

**High-contrast rhythmic MV — counter-rhythms and false returns:** two motifs use different cycle lengths. Their phase relationship produces alignment, separation and temporary fusion. Transients trigger bounded gestures, not repetitive full-frame effects. A return deliberately omits one component before resolving.

## 11. Development sequence

| Order | Milestone  | Purpose                                                           | Effort | Dependency / exit                                                  |
| ----- | ---------- | ----------------------------------------------------------------- | ------ | ------------------------------------------------------------------ |
| 1     | M7-C1.6    | Lineage-preserving duplicate/fracture/assemble/return operations  | M      | C1.1–C1.5; mutation/lock tests                                     |
| 2     | M7-C1.7    | Artist workflow and acceptance vertical slice                     | M      | deterministic audition, pause/freeze, persistence, Windows Quality |
| 3     | M7-C2      | Perceptual density, salience, contrast and attention estimates    | M/L    | C1 entities; simple measurable baseline                            |
| 4     | M7-C3      | Music facts, audio observations, mappings and VisualScore         | L      | C1 grammar and explicit time/source contracts                      |
| 5     | M7-C4      | AV Maestro planning, memory, candidate lifecycle and explanations | L      | C2 and C3 contracts                                                |
| 6     | M7-D/E/F/G | Drawing, printmaking, signal and separate 3D material families    | M/L    | identity and resource contracts                                    |
| 7     | M7-H       | Safety, integration, performance and release validation           | L      | target Windows/GPU/projector evidence                              |
| 8     | M8-A/B     | Exact time evaluation and offline render foundation               | L      | shared composition/score and deterministic state                   |
| 9     | M8-C/D/E   | Shot/camera authoring, queue, export and muxing                   | L      | M8-A/B                                                             |

M7-A/B refinement and M5/M6 hardware validation continue independently. The Video Mixer Completion Gate remains separate.

### Smallest compelling vertical slice

Author Anchor and FragmentField motifs; bind distinct VisualObjects; define two gestures and a VisualPattern with explicit time basis; trigger motif entry via the existing timeline/SONATA path; preserve the Anchor through a breakdown; return FragmentField with seeded variation; lock one object; expose the decision reason/source/seed/lineage; replay and confirm reproducibility.

## 12. First backlog

**Priority 0:** audit/finish C1.6/1.7; add lineage/rollback/seed tests; expose motif/gesture/pattern inspection; verify locks, overrides, cancellation, rewind and persistence; create an example project/event fixture.

**Priority 1:** define PerceptualEstimate; implement bounded density/contrast/overlap/attention heuristics; score candidates using perceptual estimates; prove that hold can win.

**Priority 2:** audit SONATA and PerformanceTimeline; define source/time/confidence metadata additively; test section/phrase/motif/tempo/pause/rewind; create editable offline analysis hypotheses; compare analysis tools before selecting dependencies.

**Priority 3:** add detached planning snapshot, VisualIntent, DirectorCandidate, validation, scoring, proposal/preview/commit/reject/undo, bounded decision history and deterministic replay.

**Priority 4:** deliver polished path and temporal/printmaking materials; extend field/signal systems only for declared composition use; prototype 3D separately.

**Priority 5:** define project-time evaluation and render manifest; implement offscreen frame rendering; build shot list/camera keyframes; add queue, cancellation/resume and media preflight; add encoding/mux after frame timing is verified.

## 13. What not to build yet

- No LLM call per frame or remote generative video as the live engine.
- No large node editor before ontology/score workflows are useful.
- No silent conversion of inferred audio structure into authored facts.
- No catalogue of unrelated effects without identity/gesture/material semantics.
- No wholesale renderer rewrite or replacement of Layer as the renderable unit.
- No GPU resources in the ontology or shared GL context/history across outputs.
- No mandatory OpenGL 4.x for the first M7 slice.
- No general-purpose NLE disguised as M8.
- No claims of high-resolution export, hardware stability or venue readiness without measured acceptance.

## 14. Architecture sketch

```mermaid
flowchart TD
  A[Authored music / SONATA / transport] --> M[Music Context Adapter]
  B[Audio observations] --> M
  C[Performer controls / overrides] --> D[AV Maestro]
  M --> D
  E[VisualBrief / Identity / Composition] --> D
  F[Visual memory / lineage / score] --> D
  G[Safety and runtime budgets] --> D
  D --> H[Intent and candidate generation]
  H --> I[Validation and perceptual evaluation]
  I --> J[Proposal / audition / commit / decision log]
  J --> E
  E --> K[Shared visual composition and score]
  K --> L[Live evaluator]
  K --> N[Offline frame evaluator]
  L --> O[Compositor / preview / projector]
  N --> P[Offscreen renderer / render queue]
  P --> Q[Video encoding / audio mux / MV master]
```

This is a conceptual boundary diagram. It does not authorize a new clock, scheduler, runtime owner or renderer without a milestone specification.

## 15. Acceptance principles

A milestone completes only when it has artistic purpose; correct ontology and ownership; separate facts/observations/intentions/estimates; declared time/units/bounds/failure behaviour; identity/provenance/lineage; reproducibility; performer inspection and override; bounded resources; persistence tests; Windows Quality; honest target-hardware evidence; safety review; and artistic evaluation on representative IDM material.

## 16. Related documents and prompts

Volume 11 remains governing. Use the focused prompts in [docs/prompts](prompts/) after reading this strategy, the relevant sections of Volume 11, the active milestone and current source. The coordinator prompt assigns work; specialist prompts constrain each stream.

- [M7 implementation plan](M7.md)
- [Whole-product roadmap](ROADMAP.md)
- [Runtime architecture](ARCHITECTURE.md)
- [Volume 11 manual](guides/IDM_Visual_Instrument_Visual_Composition_Generative_Art_and_Live_Concert_Architecture.md)
- [Agent prompt pack](prompts/)

---

**Product principle:** AVTranslator should not merely react to a track. It should compose alongside it, remember what it has shown, and let an artist decide what that memory becomes.
