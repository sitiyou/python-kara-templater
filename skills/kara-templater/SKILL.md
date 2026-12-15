---
name: kara-templater
description: Design or revise karaoke templates with kara-templater, including typography, ruby, vocal tracks, sweep colours, transitions, and custom WGSL materials or motions. Verify the result in the target renderer.
---

# Design a karaoke template

Read the lyrics, listen to a whole phrase and inspect the footage. Compare two lettering treatments on the same ordinary line at playback size. Choose the shape, spacing and material that express the voice.

Let the lettering shape the motion or respond to it. If replacing the glyphs with anchor points leaves the entire animation intact, revisit the interaction. Keep the lyric sweep aligned to the notes.

Use the default two-row layout for horizontal lyrics unless the user requests a change. Inherit library defaults and pass optional arguments only for deliberate design choices. Preserve the supplied lyric text, readings and timing.

When layering lyric tracks for relief, compare fitted glyph origins and sweep times before adding the deliberate offset. Match the space reserved for borders, share the wipe and motion, and check small readings for double edges. If only the body needs depth, draw the readings once. Check a dense glyph during its wipe and at the peak of the motion.

For fluid motion, carry speed through intermediate keyframes and let the gesture settle with the phrase. When lettering and a backing share a transform, check the pivot of each draw. Apply the same transform to the measured glyph origins relative to the shared pivot. Inspect a half-folded or half-turned frame with ruby, where drift is easiest to see. When a drawing answers a lyric accent, check both at the same song time. A standalone draw takes scene seconds. Use `Motion.from_relative_keyframes(draw_start, *frames)` for offsets from its entrance. Lyric effects follow their selected clock.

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

For [post-sweep exits](../../docs/guides/effects.md#start-each-exit-on-a-sweep-crossing), use `TransitionPreset(exit="unwrite", exit_timing=PostSweep(lag=1), exit_duration=0.6)` on a horizontal `WipeHighlight` track. Omit `lag` to erase each glyph as soon as its fill sweep finishes. Check the last pair and shared ruby at the handoff.

For a [radial flare](../../docs/guides/materials.md#reveal-a-line-with-a-radial-flare), pass `scene.radial_flare(...)` to a `LyricEffect` with `clock="display"`. Place the center over the lettering and keep the duration within the available lead-in. Use the same clip on simultaneous title draws to carry the light across rows.

For a continuous lighting effect across a line, use a shared time origin and sample the light in `ctx.screen` coordinates. Use `ctx.local` for details tied to each glyph. Check a held note beside a fast run to catch a pattern that restarts at every letter. See [WGSL coordinates](../../docs/guides/wgsl-and-extensions.md#shade-a-draw-with-wgsl).

For a phrase-specific material, motion or shatter, select the original text with `LyricSpan.text` and attach a `LyricEffect`. Read glyph bounds and release times with `Scene.measure`. Use `LyricAnchor` on a sibling group to follow a glyph and `LyricReplacement` to replace text temporarily. Use a `PhaseMotion` cycle in `TransitionPreset.enter_by_line` to vary entrances. See [local effects and clocks](../../docs/guides/effects.md).

Use `ContourHighlight` as `Track.highlight` to color body and ruby glyphs along their outlines. Ruby follows its own timing. Add `scanline=Scanline(...)` to style the band along the contour.

Use `TransitionPreset(morph=0.65, morph_style="stipple")` for a particle handoff. Pass a closed `VectorPath` as `morph_particle_shape` to change the particles' silhouette, or as `particle_shape` on `Scene.morph_lines()`.

## Verify on representative lyrics

Use a passage with a held vowel, a quick row change and ruby when present. Include overlapping voices for multi-voice songs. Check layout, timing and font coverage in preview and verify the exported Hook against the intended footage at the target frame rate (`libplacebo=custom_shader_path=...`).

Inspect the first highlight, a mid-word sweep and the release. At a section change, compare three consecutive lines in each voice. Check that their display order follows the singing order. A free row can show the third line before the second even when the layout reports no collisions. When a custom exit replaces a row transition, check which layers still own an exit. Follow a character with ruby until both the last fragment and the reading have cleared. Check the longest line and densest reading before exporting the whole song.

Check meaning and function separately. What association would be lost by changing the shape, even if the timing stayed clear? At playback size, does the cue guide the eye or convey the intended accent? A simple timing mark can earn its place through legibility alone. Cut decoration that contributes neither meaning nor guidance.

Watch the same passage with and without extra layers, from the lead-in through the next phrase. Judge how the lettering and motion together shape the musical contrast and guide the eye across cuts. Resolve collisions with existing captions as locally as possible. Check the combined area, contrast and duration of layers that persist across cuts.

