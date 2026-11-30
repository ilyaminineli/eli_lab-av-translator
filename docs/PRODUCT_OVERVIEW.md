# eli_lab AVTranslator

**A live audiovisual instrument for building video collages, generative graphics and typographic scenes that move with music.**

eli_lab AVTranslator is a Windows desktop application for live visual performance. It combines up to four video decks with text, procedural graphics, image and video overlays, and visual effects. The composition can respond to audio input or system loopback, follow musical time, receive MIDI or OSC control, and appear in a local preview or fullscreen projector output.

The application is intended for operating visuals during a performance. It is not a conventional video editor with a clip timeline, a DAW, or a full 3D authoring tool. Sonic Pi handles its own audio playback; AVTranslator receives control messages from it.

## What can it do?

### Build a live collage from footage

Load up to four independent video decks. Each deck has its own playback position, segment, loop, hold and lock controls. The media library indexes local footage; project files store media paths rather than copies of the source files.

### Add generated material and effects

A composition can contain video, image overlays, animated images, geometry, waveforms, text and GPU particle layers. Move, scale, blend and reorder layers. Apply master effects or effects to individual layers.

### Use typography as image material

Text Art supports multiline text, styled text runs, different writing directions, path layouts and animated treatments. The text pool can use English and Japanese material. Text is rasterized in the background; the compositor handles text motion.

### Control visuals with sound and time

AVTranslator can analyse an audio input or system loopback and expose level, peaks, frequency bands, onsets and tempo estimates. Six normalized Performance Macros can control several visual parameters. LFOs, envelopes, step sequences and followers provide additional modulation sources.

### Connect Sonic Pi, MIDI and scenes

The OSC receiver accepts the versioned `/eli_lab/v1` control protocol. Sonic Pi can send transport, cue and macro messages while remaining responsible for music playback. MIDI input and keyboard mappings can also control the performance. VJ scenes and the bar/beat timeline help organise a set.

### Use a separate projector output

The local preview and fullscreen projector output use the same composition state but have separate graphics resources. This lets the operator keep a preview on one display while sending the composition to another.

## Workspaces

**PREPARE** — Add footage folders to the media library and browse visual assets.

**COMPOSE** — Add and edit layers, text, generators, overlays, blend modes and effects.

**PERF** — Run the decks, change scenes, use the macros and connect audio or Sonic Pi during a performance.

All three workspaces operate on the same composition.

## Who is it for?

### VJs and live visual performers

The four-deck collage, layer controls, effects, scene recall, performance macros and projector output are designed for visuals that change during a set.

### Electronic musicians and Sonic Pi performers

Sonic Pi can send OSC messages that control visual scenes and parameters. AVTranslator complements a music setup; it does not replace a DAW or an audio playback engine.

### Audiovisual and media artists

Combine prepared footage with procedural layers, projection and real-time control.

### Generative artists and creative coders

Use the generators, modulation sources and composition controls without building a renderer or patching environment from scratch. AVTranslator is not a general-purpose node-based programming environment.

### Typography-led and bilingual visual artists

Text Art includes animated typography, vertical writing and an English/Japanese text pool. It can be used for titles, captions and other text-led visuals.

## When it is probably the wrong tool

- **Traditional film and video editing:** there is no conventional clip timeline or full finishing workflow.
- **Audio production:** AVTranslator does not replace a DAW, instrument, mixer or mastering system. Sonic Pi or another application handles sound playback.
- **Final master recording:** master-output recording and audio/video muxing are not implemented.
- **3D scene production:** the visual system uses 2D composition, generators, effects and particles rather than a full 3D authoring environment.
- **Unvalidated high-load installations:** projector hot-plug, long-duration stability and high-bitrate multi-stream performance still need to be checked on the target computer and GPU before a production-critical installation.

## System requirements

The packaged performance build targets **Windows 11 x64** and requires a current graphics driver with **OpenGL 3.3 Core Profile** support.

A practical starting point is 16 GB RAM for lighter sessions; 32 GB is recommended for multi-deck work, especially on integrated graphics. An SSD is recommended for the media index, thumbnails and footage. Start with H.264 720p or 1080p material. Four simultaneous high-bitrate 4K streams are not guaranteed on integrated graphics.

Sonic Pi is installed separately when OSC-driven music control is needed. MIDI hardware input is optional.

## Project and media files

Projects use the `.eliav` format and performance sets use `.eliset`. They store composition settings and media paths, not copies of the original video files. Keep the source media available and relink or re-import it after moving a project to another computer.

## Current development status

The repository contains the rendering, multi-deck video, generator, effects, audio-reactive, Sonic Pi, performance-control and central-workspace foundations. Some M6 and M7 areas remain in active development, and hardware acceptance is separate from automated code checks.

For implementation status and limitations, see the [Roadmap](ROADMAP.md), [M7 work plan](M7.md) and [Windows setup guide](SETUP_WINDOWS.md).

## Explore the project

- [Feature and milestone documentation](ROADMAP.md)
- [Windows setup](SETUP_WINDOWS.md)
- [Build the Windows executable](BUILD_PYINSTALLER_WINDOWS.md)
- [Architecture](ARCHITECTURE.md)
- [M2 — Generative visuals](M2_GENERATIVE_VISUALS.md)
- [M5 — Autonomous performance](M5_AUTONOMOUS_PERFORMANCE.md)
- [M5 — Performance environment](M5_PERFORMANCE_ENVIRONMENT.md)
- [M6 — Advanced VJ environment](M6_ADVANCED_VJ_ENVIRONMENT.md)
- [Sonic Pi / SONATA integration](SONIC_PI_SONATA_INTEGRATION.md)
- [Project file format](PROJECT_FORMAT.md)
- [Downloads and releases](https://github.com/ilyaminineli/eli_lab-av-translator/releases)
