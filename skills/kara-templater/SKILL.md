---
name: kara-templater
description: Design or revise karaoke templates with kara-templater, including typography, ruby, vocal tracks, sweep colours, transitions, and custom WGSL materials or motions. Verify the result in the target renderer.
---

# Design a karaoke template

Read the lyric phrasing and mood, listen for rhythmic accents and section changes, and inspect the footage's composition, palette, and cuts. Pick a coherent visual direction for this song and carry it through the type, placement, highlight colour, and motion. Let a salient lyric, musical accent, or visual transition motivate a change of treatment. Check that the timing guide and readings remain easy to follow against the footage.

Use the default two-row layout for horizontal lyrics unless the user requests a change. Inherit library defaults and pass optional arguments only for deliberate design choices. Preserve the supplied lyric text, readings and timing.

Use canvas pixels per em for text sizes. Compare the rendered ink when pairing typefaces. When multiple tracks share a region, inspect `scene.layout()["conflicts"]` and verify the handoffs in playback.

Use the [quickstart](../../docs/getting-started.md) for the CLI and a minimal Python template. Template scripts can define `build(document) -> Scene` for use with `--effect`.

## Read the guide for the change

| Design task | Start here |
| --- | --- |
| Quick start, CLI & Hook playback | [Getting started](../../docs/getting-started.md) and [basic wipe example](../../examples/basic_wipe.py) |
| Vocal tracks, ruby & alternating rows | [Tracks reference](../../docs/reference/tracks.md) and [bilingual tracks example](../../examples/bilingual_tracks.py) |
| Morphing from one styled lyric line to the next | Set `TransitionPreset(enter=..., exit=..., morph=0.35)` on one track for automatic same-row handoffs within each section. See [row timing](../../docs/guides/effects.md). For a single hand-authored pair use `Scene.morph_lines(outgoing_id, incoming_id)` in its display gap. See [Shapes and morphing](../../docs/guides/geometry.md). |
| Count-ins beside, above or below a lyric | [Cue placement and sizes](../../docs/guides/text-and-cues.md). Attach a `LyricCue` and set `steps` and `step_duration_hint` (seconds). The track handles beat snapping, preview, placement and omission when the countdown cannot fit. |
| Sweep colours, scanlines, glow, gradients & transitions | [Effects & highlights guide](../../docs/guides/effects.md) and [vertical & extrusion example](../../examples/vertical_and_extrusion.py) |
| Custom WGSL fragment shaders (`ShaderPaint` + `PaintInput`) and WGSL motion (`ShaderMotion`) | [WGSL & extensions guide](../../docs/guides/wgsl-and-extensions.md) and [WGSL material example](../../examples/wgsl_material.py) |
| Fast multi-window preview & `PreparedScene` | [Scenes reference](../../docs/reference/scenes.md) and [prepared preview example](../../examples/prepared_preview.py) |
| Desktop fonts | [Fonts reference](../../docs/reference/fonts.md) |

For a phrase-specific material, motion or shatter, select the original text with `LyricSpan.text` and attach a `LyricEffect` to the track. Its readings follow their own timing. See [phrase effects](../../docs/guides/wgsl-and-extensions.md#style-a-phrase-on-its-original-track).

## Verify on representative lyrics

Use a passage with a held vowel, a quick row change and ruby when present. Include overlapping voices for multi-voice songs. Check layout, timing and font coverage in preview and verify the exported Hook against the intended footage at the target frame rate (`libplacebo=custom_shader_path=...`).

Inspect the first highlight, a mid-word sweep, a row handoff and the release. Check the longest line and densest reading before exporting the whole song.

Use a shared `LyricSpan` for a phrase and its readings. Override sung fill or outline with `LyricEffect`. Read glyph bounds and release times with `Scene.measure`. Use `LyricAnchor` on a sibling group to follow a moving glyph or detach at birth. Use `LyricReplacement` for an interval of fixed-slot or reflowed text. To vary a display entrance, supply a `PhaseMotion` cycle in `TransitionPreset.enter_by_line`. [Local effects and clocks](../../docs/guides/effects.md)
