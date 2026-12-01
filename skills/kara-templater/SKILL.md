---
name: kara-templater
description: Design or revise karaoke templates with kara-templater v2.0, including typography, ruby, vocal tracks, sweep colours, transitions, and custom WGSL materials or motions. Verify the result in the target renderer.
---

# Design a karaoke template

Read the lyric phrasing and mood, listen for rhythmic accents and section changes, and inspect the footage's composition, palette, and cuts. Pick a coherent visual direction for this song and carry it through the type, placement, highlight colour, and motion. Let a salient lyric, musical accent, or visual transition motivate a change of treatment. Check that the timing guide and readings remain easy to follow against the footage.

Use the default two-row karaoke layout that alternates left and right. Change the layout only when the user explicitly asks for it. Inherit library defaults and pass optional arguments only for deliberate design choices. Preserve the supplied lyric text, readings and timing.

**Optical font size varies across typefaces.** Identical nominal `size` values do not guarantee matching visual ink height across different font families or scripts (for instance, playful display faces can appear 20–30% smaller than bold pop or gothic faces at the same `size`, especially between Latin and CJK/kana). When pairing multiple fonts (such as distinct fonts per vocal track), calibrate each font's `size` independently against rendered ink height and verify them side-by-side rather than sharing a single size value. When multiple tracks share a screen region, inspect `scene.layout()["conflicts"]` and verify track handoffs directly.

The CLI compiles timed ASS into standalone libplacebo Hooks (`python -m kara_templater input.ass output.hook`) using either preset flags or `--effect script.py`. Python scripts construct a `Scene` with `Track`, `TextDraw`, `PathDraw`, `Group`, `ShaderPaint`, and `ShaderMotion`, then call `scene.export("out.hook")`, `scene.prepare()` (for fast multi-window export), or `scene.export_portable()` (for WebAssembly preview). [Getting started](../../docs/getting-started.md) · [API reference](../../docs/reference/README.md)

## Read the guide for the change

| Design task | Start here |
| --- | --- |
| Quick start, CLI & Hook playback | [Getting started](../../docs/getting-started.md) and [basic wipe example](../../examples/basic_wipe.py) |
| Vocal tracks, ruby & alternating rows | [Tracks reference](../../docs/reference/tracks.md) and [bilingual tracks example](../../examples/bilingual_tracks.py) |
| Sweep colours, scanlines, glow, gradients & transitions | [Effects & highlights guide](../../docs/guides/effects.md) and [vertical & extrusion example](../../examples/vertical_and_extrusion.py) |
| Custom WGSL fragment shaders (`ShaderPaint` + `PaintInput`) and WGSL motion (`ShaderMotion`) | [WGSL & extensions guide](../../docs/guides/wgsl-and-extensions.md) and [WGSL material example](../../examples/wgsl_material.py) |
| Fast multi-window preview & `PreparedScene` | [Scenes reference](../../docs/reference/scenes.md) and [prepared preview example](../../examples/prepared_preview.py) |
| Desktop fonts (`fontdb` / `load_font` / `FontSource`) | [Fonts reference](../../docs/reference/fonts.md) |

For custom WGSL fragment shading, register a `ShaderPaint` on the `Scene`, attach a `MaterialClip` to a `TextDraw` or `PathDraw`, and wrap live-adjustable parameters in `PaintInput(name, default)`. For custom WGSL motion, register a `ShaderMotion` and bind it via `Motion.shader(name, parameters=...)`. Use `scene.layout()` to query exact Rust-measured line, syllable, and glyph positions when placing layout-driven vector or text decorations.

## Verify on representative lyrics

Use a passage with a held vowel, a quick row change and ruby when present. Include overlapping voices for multi-voice songs. Check layout, timing and font coverage in preview and verify the exported Hook against the intended footage at the target frame rate (`libplacebo=custom_shader_path=...`).

Inspect the first highlight, a mid-word sweep, a row handoff and the release. Check the longest line and densest reading before exporting the whole song.
