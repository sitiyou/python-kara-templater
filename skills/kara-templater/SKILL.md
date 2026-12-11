---
name: kara-templater
description: Design or revise karaoke templates with kara-templater, including typography, ruby, vocal tracks, sweep colours, transitions, and custom WGSL materials or motions. Verify the result in the target renderer.
---

# Design a karaoke template

Read the lyric phrasing and mood, listen for rhythmic accents and section changes, and inspect the footage's composition, palette, and cuts. Pick a coherent visual direction for this song and carry it through the type, placement, highlight colour, and motion. Let a salient lyric, musical accent, or visual transition motivate a change of treatment. Check that the timing guide and readings remain easy to follow against the footage.

Use the default two-row layout for horizontal lyrics unless the user requests a change. Inherit library defaults and pass optional arguments only for deliberate design choices. Preserve the supplied lyric text, readings and timing.

Use canvas pixels per em for text sizes. Compare the rendered ink when pairing typefaces. When multiple tracks share a region, inspect `scene.layout().conflicts` and verify the handoffs in playback.

Use the [quickstart](../../docs/getting-started.md) for the CLI and a minimal Python template. Template scripts can define `build(document) -> Scene` for use with `--effect`.

## Read the guide for the change

| Design task | Start here |
| --- | --- |
| Quick start, CLI & Hook playback | [Getting started](../../docs/getting-started.md) and [basic wipe example](../../examples/basic_wipe.py) |
| Vocal tracks, ruby & alternating rows | [Lay out vocal tracks](../../docs/guides/tracks.md). Use `TrackRow` or `SoloLine` for individual placements, `RowContinuity` and `RowFit` for shared row behavior, and `layout_role="overlay"` for intentional overlap. |
| Morphing from one styled lyric line to the next | Set `TransitionPreset(morph=0.35)` for automatic same-row handoffs. Use `morph_matching="shape"` to move matching glyphs, and `morph_transform_mismatches=True` to morph the rest. See [row timing](../../docs/guides/effects.md). For a hand-authored pair, use `Scene.morph_lines(outgoing_id, incoming_id, matching="shape")` in its display gap. See [Shapes and morphing](../../docs/guides/geometry.md). |
| Count-ins beside, above or below a lyric | [Cue placement and sizes](../../docs/guides/text-and-cues.md). Attach a `LyricCue` or set a `ChapterCue` on the track. Use `StepWipeCue` for one swept symbol per beat or `CountInClock` for timing without a built-in drawing. |
| Sweep colours, scanlines, glow, gradients & transitions | [Effects & highlights guide](../../docs/guides/effects.md) and [basic wipe example](../../examples/basic_wipe.py). Use `ChannelStyle` for channel paint, `LyricWipe` for an independent phrase sweep, `ScalePulse` for note scaling, and `WipeHighlight.pacing` for segmented ruby. |
| Custom WGSL fragment shaders (`ShaderPaint` + `PaintInput`) and WGSL motion (`ShaderMotion`) | [WGSL & extensions guide](../../docs/guides/wgsl-and-extensions.md) and [WGSL material example](../../examples/wgsl_material.py) |
| Fast multi-window preview & `PreparedScene` | [Scenes reference](../../docs/reference/scenes.md) and [prepared preview example](../../examples/prepared_preview.py) |
| Desktop fonts | [Fonts reference](../../docs/reference/fonts.md) |

For a phrase-specific material, motion or shatter, select the original text with `LyricSpan.text` and attach a `LyricEffect`. Read glyph bounds and release times with `Scene.measure`. Use `LyricAnchor` on a sibling group to follow a glyph and `LyricReplacement` to replace text temporarily. Use a `PhaseMotion` cycle in `TransitionPreset.enter_by_line` to vary entrances. See [local effects and clocks](../../docs/guides/effects.md).

Use `ContourHighlight` as `Track.highlight` to color body and ruby glyphs along their outlines. Ruby follows its own timing. Add `scanline=Scanline(...)` to style the band along the contour.

Use `TransitionPreset(morph=0.65, morph_style="stipple")` for a particle handoff. Pass a closed `VectorPath` as `morph_particle_shape` to change the particles' silhouette, or as `particle_shape` on `Scene.morph_lines()`.

## Verify on representative lyrics

Use a passage with a held vowel, a quick row change and ruby when present. Include overlapping voices for multi-voice songs. Check layout, timing and font coverage in preview and verify the exported Hook against the intended footage at the target frame rate (`libplacebo=custom_shader_path=...`).

Inspect the first highlight, a mid-word sweep, a row handoff and the release. Check the longest line and densest reading before exporting the whole song.

