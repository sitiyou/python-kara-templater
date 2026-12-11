# Overview

`kara-templater` turns timed lyrics into animated karaoke overlays using Python. Import an ASS file with `\k` syllable durations and optional ruby readings, then configure layout, animation, and count-ins on tracks. The native renderer and its WebAssembly build share OpenType shaping, glyph outlines, lyric placement and Hook compilation. The JavaScript wrapper accepts timed lyrics with font bytes or a portable scene saved from Python. [Compile in a browser](output/hook.md#compile-in-a-browser)

## How a template fits together

| Stage | API | Role |
| --- | --- | --- |
| Lyrics and canvas | `Document`, `LyricSource` | Timed ASS or structured lyrics in script coordinates |
| Voices | `Track`, `SourceFilter` | Select, place, style and highlight each vocal part |
| Composition | `Scene`, `TextDraw`, `PathDraw`, `Group`, `PathMorph` | Layer graphics and motion with the measured lyric tracks |
| Output | `export`, `export_portable`, `prepare` | Play a Hook, compile in a browser, or render short windows |

## Find the right guide

### Start here

- [Getting started](getting-started.md) — Install, write a template, export a Hook.
- [Core concepts](concepts.md) — Compare time units, coordinates and lyric lifetimes.
- [Example scripts](examples/README.md) — Browse runnable examples by visual goal.

### Tutorials

- [Design a song layout](tutorials/karaoke-design.md) — Lay out two voices, ruby and a count-in.
- [Animate the highlight](tutorials/lyric-highlights.md) — Combine the sung colour, band and note pulse.
- [Write a custom animation](tutorials/custom-animation.md) — Move staggered sparks along a reusable WGSL curve.
- [Effect recipes](tutorials/effect-recipes.md) — Try slit reveals, typewriter timing and a split final glyph.
- [Motion studies](tutorials/lyric-studies.md) — Compare eight motion studies on short and held notes.

### Guides

- [Import timed lyrics](guides/documents.md)
- [Lay out vocal tracks](guides/tracks.md)
- [Ruby readings and cues](guides/text-and-cues.md)
- [Choose and register fonts](guides/fonts.md)
- [Built-in karaoke effects](guides/karaoke-effects.md)
- [Colour and materials](guides/materials.md)
- [Animation and timing](guides/animation.md)
- [Scene objects and groups](guides/objects.md)
- [Shapes, clips and masks](guides/geometry.md)
- [Particles, copies and echoes](guides/particles.md)
- [Command line](guides/cli.md)
- [Karaoke effects](guides/effects.md)
- [WGSL shaders and custom extensions](guides/wgsl-and-extensions.md)

### Output and reference

- [Preview and export](output/README.md)
- [Play and render a Hook](output/hook.md)
- [Troubleshooting](output/troubleshooting.md)
- [Python API reference](reference/README.md)
- [Template authoring skill](../skills/kara-templater/SKILL.md) — Packaged guidance for authoring karaoke templates with `kara-templater`.

### For developers

- [Developer guide](contributing/README.md) — Local development setup, architecture, checks, documentation site, and releases.
