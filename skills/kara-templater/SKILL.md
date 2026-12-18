---
name: kara-templater
description: Design or revise karaoke templates with kara-templater, including typography, ruby, vocal tracks, sweep colours, transitions, and custom WGSL materials or motions. Verify the result in the target renderer.
---

# Design a karaoke template

For an open brief, name the visible change and when it should happen. Use the [visual index](../../docs/examples/README.md) to compare two ways to achieve it on the same phrase. Compare the attack with the middle of a held note. Look for a burst at onset, fresh dust at the moving front or ink peeling away behind it. For a targeted edit, preserve the rest of the design.

Read the lyrics, listen to a whole phrase and inspect the footage. Check the lettering at playback size. Choose the shape, spacing and material that express the voice.

Let the lettering shape the motion or respond to it. If replacing the glyphs with anchor points leaves the entire animation intact, revisit the interaction. Keep the lyric sweep aligned to the notes.

Use the default two-row layout for horizontal lyrics unless the user requests a change. Inherit library defaults and pass optional arguments only for deliberate design choices. Preserve the supplied lyric text, readings and timing.

For layered relief, set `layout_role="overlay"` on backing tracks and compare fitted glyph origins and sweep times before adding the deliberate offset. Match the space reserved for borders, share the wipe and motion, and check small readings for double edges. If only the body needs depth, draw the readings once. Check a dense glyph during its wipe and at the peak of the motion.

For fluid motion, carry speed through intermediate keyframes and let the gesture settle with the phrase. When lettering and a backing share a transform, check the pivot of each draw. Apply the same transform to the measured glyph origins relative to the shared pivot. Inspect a half-folded or half-turned frame with ruby, where drift is easiest to see. When a drawing answers a lyric accent, check both at the same song time. A standalone draw takes scene seconds. Use `Motion.from_relative_keyframes(draw_start, *frames)` for offsets from its entrance. Lyric effects follow their selected clock.

Use canvas pixels per em for text sizes. Compare the rendered ink when pairing typefaces. When multiple tracks share a region, inspect `scene.layout().conflicts` and verify the handoffs in playback.

## Read the guide for the change

| Design task | Start here |
| --- | --- |
| CLI, minimal wipe and Hook playback | [Getting started](../../docs/getting-started.md) shows `build(document) -> Scene` for `--effect`. |
| Vocal tracks, ruby and alternating rows | [Lay out vocal tracks](../../docs/guides/tracks.md). Use `TrackRow` or `SoloLine` for placement and `RowContinuity` or `RowFit` for shared row behaviour. |
| Lettering, depth and layered relief | Compare the hard shadow in `lollipop` with the blurred overlay in `porcelain-mincho` and separate aura in `frosted-coral`. See the [working recipes](../../examples/component_previews.py) and [materials guide](../../docs/guides/materials.md). |
| Count-ins | [Cue placement and sizes](../../docs/guides/text-and-cues.md). Attach a `LyricCue` or set a `ChapterCue`. Use `StepWipeCue` for one symbol per beat or `CountInClock` for timing alone. |
| Highlight progress | [Compare highlights on one phrase](../../docs/tutorials/lyric-highlights.md). Try `ContourHighlight` for outlines, `LyricWipe` for an independent sweep or `ScalePulse` for a note accent. |
| Onset particles, sweep-front dust and peeling ink | [Particle triggers](../../docs/guides/particles.md). Try `StippleWake` in [wake_track](../../examples/stipple.py) or `StippleDissolve` to remove swept ink. |
| Exits and line handoffs | [Row timing](../../docs/guides/effects.md) and [paired glyphs](../../examples/text_morph.py). Compare `PostSweep` with `TransitionPreset(morph=0.35)`. Use `morph_matching="shape"` to move matching glyphs and `morph_transform_mismatches=True` to morph the rest. |
| Custom paint or motion | [WGSL extensions](../../docs/guides/wgsl-and-extensions.md) and [measured ornaments](../../examples/wgsl_material.py) show `ShaderPaint` and `ShaderMotion`. |
| Multiple preview windows | [Scenes reference](../../docs/reference/scenes.md) and [prepared preview](../../examples/prepared_preview.py). |
| Desktop fonts | [Fonts reference](../../docs/reference/fonts.md) |

For [post-sweep exits](../../docs/guides/effects.md#start-each-exit-on-a-sweep-crossing), use `TransitionPreset(exit="unwrite", exit_timing=PostSweep(lag=1), exit_duration=0.6)` on a horizontal `WipeHighlight` track. Omit `lag` to erase each glyph as soon as its fill sweep finishes. If a sustained note breaks the trail, try holding the word and spacing exits on the accompaniment. Use measured sweep completions as the earliest safe times. For a custom exit with `clock="span"`, subtract the span onset from each chosen scene time for `clock_offset`. Start detached particles on the same scene clock. Check the last pair, shared ruby and next entrance at playback speed.

For a [radial flare](../../docs/guides/materials.md#reveal-a-line-with-a-radial-flare), pass `scene.radial_flare(...)` to a `LyricEffect` with `clock="display"`. Place the center over the lettering and keep the duration within the available lead-in. Use the same clip on simultaneous title draws to carry the light across rows.

For a continuous lighting effect across a line, use a shared time origin and sample the light in `ctx.screen` coordinates. Use `ctx.local` for details tied to each glyph. `ShaderPaint` exposes only `local`, `screen`, `coverage`, `time`, `progress`, and `component` (no `distance`/`normal` fields, no fragment derivatives such as `dpdx`, no custom texture or footage sampling, and paint stays clipped inside the glyph mask; do not multiply alpha by `ctx.coverage` again). Keep `wipe_mix=0.0` (sung-side only) on local optical effects unless intentionally tinting waiting text, so effects never leak ahead of the sweep boundary. When transitioning between complementary hues (e.g. cool blue to warm gold), route through a bright neutral/highlight midpoint rather than direct linear RGB mixing (which turns muddy gray), and keep end-state specular highlights alive instead of decaying them to zero. Check a held note beside a fast run to catch a pattern that restarts at every letter. See [WGSL coordinates](../../docs/guides/wgsl-and-extensions.md#shade-a-draw-with-wgsl).

For a phrase-specific material, motion or shatter, select the original text with `LyricSpan.text` and attach a `LyricEffect`. When a phrase effect shifts hue or color temperature, use `target="both"` so ruby stays in the same optical system as the body, and share the parent glyph's transition clock across multi-kana ruby so later kana do not restart the shift. Keep secondary/backing vocal tracks as live tracks in the same `Scene` (never baked into the base video plate while iterating) so typeface, material, and sweep revisions stay synchronized across all voices. Read glyph bounds and release times with `Scene.measure`. Use `LyricAnchor` on a sibling group to follow a glyph and `LyricReplacement` to replace text temporarily. Use a `PhaseMotion` cycle in `TransitionPreset.enter_by_line` to vary entrances. See [local effects and clocks](../../docs/guides/effects.md).

Use `ContourHighlight` as `Track.highlight` to color body and ruby glyphs along their outlines. Ruby follows its own timing. Add `scanline=Scanline(...)` to style the band along the contour.

Use `TransitionPreset(morph=0.65, morph_style="stipple")` for a particle handoff. Pass a closed `VectorPath` as `morph_particle_shape` to change the particles' silhouette, or as `particle_shape` on `Scene.morph_lines()`.

## Verify on representative lyrics

Use a passage with a held vowel, a quick row change and ruby when present. Include overlapping voices for multi-voice songs. Check layout, timing and font coverage in preview and verify the exported Hook against the intended footage at the target frame rate (`libplacebo=custom_shader_path=...`).

Inspect the first highlight, a mid-word sweep and the release. At a section change, compare three consecutive lines in each voice. Check that their display order follows the singing order. A free row can show the third line before the second even when the layout reports no collisions. When a custom exit replaces a row transition, check which layers still own an exit. Follow a character with ruby until both the last fragment and the reading have cleared. Check the longest line and densest reading before exporting the whole song.

Check meaning and function separately. What association would be lost by changing the shape, even if the timing stayed clear? At playback size, does the cue guide the eye or convey the intended accent? A simple timing mark can earn its place through legibility alone. Letter shape, depth and rhythm can each justify decoration. Cut redundant layers only when they obscure the beat, hinder reading or weaken the visual hierarchy.

Watch the same passage with and without extra layers, from the lead-in through the next phrase. Judge how the lettering and motion together shape the musical contrast and guide the eye across cuts. Resolve collisions with existing captions as locally as possible. Check the combined area, contrast and duration of layers that persist across cuts.

