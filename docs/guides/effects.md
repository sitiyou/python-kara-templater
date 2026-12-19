# Karaoke effects

<!-- live-example id="independent-wipes" -->

## Highlight and paint

`SwitchHighlight` changes the fill at syllable onset. `WipeHighlight`
sweeps across the shaped text. A `Scanline` draws a band on the glyphs of
the current timed unit, starting at its onset even when the glyphs pulse.
Ruby uses its own timing. Set `feather` to blend both color and opacity across
the boundary. For a translucent waiting fill and an opaque sung fill, give
`Track.color` an alpha below 255 and use an opaque `WipeHighlight.color`.
The ruby and outline colors work the same way. The alpha of `front_color` sets
the strength of its tint. `Scanline.color` alpha multiplies `Scanline.strength`.
Use `pulse` to animate the glyph at note onset or `Track.stroke_flash` to flash
its outline. See the [highlight parameters](../reference/tracks.md).

Set `Track.highlight` to `ContourHighlight(color=Color.hex("#78dbea"))` to
follow the glyph outlines during each sung interval. The fill takes on
the sung color as the front passes, using the nearest point on the contour.
Add `scanline=Scanline(color=Color.hex("#fff1c8"), width=em(0.2), softness=em(0.075))`
for a luminous band centered on the front. Width and softness measure along
the contour. Ruby follows its own timing for both the fill and the band.
With `reading_only=True`, the band lights the reading for units with a complete
reading and the body for units without one.

Use `pulse=ScalePulse(peak=1.1, peak_at=0.35)` to grow smoothly to 110% of
the glyph size at 35% of its sung interval and return to its original size
by the end of that interval.

For a tight row handoff, `TransitionPreset(fit="exit_first")` gives the outgoing
animation its available time first and fits the incoming animation in the remaining gap.

A track `Gradient` places its stops along a normalized 0–1 axis. `Glow` and
`SecondaryOutline` add a soft halo and a second outline. Use the track's
`after_*` settings for paint that changes with the sung state. See the
[basic wipe example](../../examples/basic_wipe.py) and [paint reference](../reference/paint.md).

Select a phrase with `LyricSpan.text` and add a `LyricEffect` to the track’s `effects`. The selection includes the body and its readings. Set only `sung_outline` to change the sung outline while keeping the track’s fill gradient and wipe.

```python
word = LyricSpan.text("verse", "茜色")
effects = (
    LyricEffect(word.slice(0, 1), target="body", sung_outline=Color.hex("#FF91A4")),
    LyricEffect(word.with_reading("あかね"), target="ruby", sung_fill=Color.hex("#FF91A4")),
)
```

Use `occurrence=2` to select the second match of a repeated phrase. Select the complete body unit before narrowing a shared reading. Add material and motion rules to the same selection. Use `LyricSpan()` for the whole track or `LyricSpan(chapter="coda")` for a chapter. Give a default effect a name such as `binding="halo"`. A later rule with the same name can replace it with `mode="replace"` or turn it off with `mode="remove"` on the selected cells. Rules apply in declaration order.

Motion uses seconds from each syllable’s onset by default. Choose `clock="span"` for the phrase onset, `"release"` for its end or `"display"` for the actual row entrance. Read the bounds in the track's layout coordinates, body and reading cells, and their clocks with `scene.measure(track, {"word": word})["word"]`. Each cell’s `local_center` anchors a glyph-local mask. Set `relative_to=word, clock="release", clock_offset=-0.04` to begin a fragment or motion 40 ms before that word ends. Until that instant, the track draws its ordinary glyph.

Use `occurrence="all"` for all non-overlapping matches. The default boundary check catches a selection that cuts through a shaped cluster or a shared reading. Pass `boundary="expand"` to include its full owner. `hit.readings_for(cell)` returns the measured readings for a body cell, including readings shared with neighboring cells.

A `Group` with `anchor=LyricAnchor(word)` follows the first selected body cell. Use `target="ruby"` or a zero-based `cell` to pick another anchor. The group's position is relative to the glyph center. The group and track must be siblings. If several sibling tracks display the same line, set `LyricAnchor(word, track="harmony")` to select the track by ID. Set `detach_at` to an absolute scene time to capture the target pose at birth and continue independently. A detached pose must be computable at compile time. A running custom GPU shader without CPU sampling support produces a diagnostic. [Runnable example](../../examples/phrase_overrides.py)

**Migrating from 2.1.** Replace a `SungAccent` entry with a `LyricEffect` in `Track.effects`. Select the body phrase and its readings and supply `sung_fill` or `sung_outline`. Replace the transition string `"four_way_in"` with the public recipe `four_way_in()`.

### Temporarily replace a word

For a horizontal left-to-right lyric track, add a `LyricReplacement` to `Track.replacements`. The replacement inherits the host’s sung paint. The rest of the line keeps its own note timing.

```python
from kara_templater import LyricReplacement, LyricSpan

title = LyricSpan.text("chorus", "Rewriter")
rewrite = LyricReplacement(title, "リライター", at="release", duration=0.6, layout="reflow")
```

During those 0.6 seconds the suffix, including its readings and punctuation, moves by the measured width difference. When the interval ends the original text and positions return. The default `layout="slot"` fits the new text to the original width. An empty string hides the selection. To backspace letters before a word starts, select a letter with `title.slice(7, 8)` and use `relative_to=title, offset=-0.3, duration=0.2`. Overlapping substitutions on the same cells and time are errors.

Set `reflow_duration` in seconds to ease the suffix into its new position. Use `motion` on the replacement for its own entrance or exit and `materials` for its fill, outline, or shadow. Material times are relative to the replacement’s start.

### Adjust the body sweep for segmented ruby

For a slanted wipe, the compiler projects the glyph outlines onto the sweep axis. The note runs from the first contact with the lettering to the last. The scanline, particle release and sweep bindings follow that same front. A tilted front can touch two letters at once within a shared syllable.

Each ruby segment sweeps over its assigned time. If several timed segments share one body sweep, `pacing="continuous"` sweeps the body at a constant speed from the first segment's start to the last segment's end. `pacing="notes"` divides that sweep equally across the timed segments. `pacing="readings"` weights each segment by its reading character count. Both segmented modes hold the front during pauses. All three modes preserve the ruby timing.

```text
{\k30}世|せ{\k40}界|か{\k20}#|い
```

When か finishes, continuous pacing has swept two thirds of 界 (40 out of 60 centiseconds). With `"notes"` or `"readings"` it has swept halfway. For horizontal lyrics, `"readings"` can also adjust the front at glyph boundaries when several characters share a reading.

To synchronize another effect with the same timing, call `Scene.measure(track, spans, sweep="fill")` on horizontal lyrics. Each measured body glyph reports `sweeps`, with absolute `enter`, `center`, and `complete` times for each repeat. These times describe the front before feathering or glyph motion. Use `sweep="outline"` when the independent outline and fill have different clocks.

### Build a motion at each crossing

Add a `SweepBinding` to a horizontal track. With a lyric source `song` and a `WipeHighlight` named `wipe`, this example makes each body glyph jump by one fifth of its height whenever the front reaches its center.

```python
from kara_templater import Animation, Keyframe, LyricSpan, Motion, SweepBinding, Track

def jump(hit):
    height = hit.target.bounds.height * 0.2
    motion = Motion((Keyframe(0), Keyframe(0.1, y=-height), Keyframe(0.2)))
    return Animation(at=hit.timing.center, motion=motion)

track = Track(song, highlight=wipe, bindings=(SweepBinding(LyricSpan(), jump),))
```

`hit.timing` uses absolute scene seconds. Keyframes use seconds from the start of the animation. Read the fitted display window from `hit.selection.display`. The binding follows the fill by default. Pass `channel="outline"` to follow the outline. Return one `Animation`, an iterable of animations, or an empty tuple to skip a target. Each animation can carry both a `motion` and a `material`.

`hit.relative(2)` looks two selected crossings ahead in the same round and returns `None` at the boundary. Each syllable or local wipe has its own range, and a repeated pass starts a new round. To look across syllables, set `scope="line"` on the binding. This orders all selected crossings on the line by entry time, including repeats, with ties in reading order. To visit each visible body glyph once in reading order, use `GlyphBinding(span, build)` and read its singing interval from `ctx.target.timing`.

### Set animation lengths from measured durations

`hit.timing.duration` measures the time from entry to completion on one glyph. `hit.timing.window.duration` measures the entire sweep round. To give wider glyphs more time to jump within a round, change the callback above.

```python
def jump(hit):
    d = hit.timing.duration
    if d == 0:
        return ()
    motion = Motion((Keyframe(0), Keyframe(d * 0.5, y=-12), Keyframe(d)))
    return Animation(at=hit.timing.enter, motion=motion)
```

Use `hit.target.timing.duration` for the singing interval, including rests, or `hit.selection.display.duration * 0.25` for a quarter of the fitted line window. Pass these seconds directly to the `duration` argument of `MaterialClip` or `Motion.shader`. To finish together after staggered starts, use `hit.selection.display.end - hit.timing.enter` and check the result is positive.

Each measured `Interval` unpacks into start and end seconds. `interval.at(0.5)` returns the midpoint in scene time. `interval.shifted(0.1)` moves both endpoints 100 milliseconds later.

Callbacks run when serializing or compiling a scene. Choose fonts first and pass any explicit faces to `Scene.to_portable(fonts=...)`. Rebuild after changing fonts, sizes or layout. `Scene.export_portable()` saves numeric results and fonts. WebAssembly compilation and window exports from a prepared scene reuse the results.

Use `span.body_ink_bounds().center` to place an effect over the visible body text. This geometry excludes ruby and whitespace. The measurement's `timing` still reflects the selected cells.

### Dissolve a glyph two crossings later

When the front reaches the third glyph, dissolve the first over the third glyph’s crossing. After singing ends, dissolve the last two in sequence, 200 ms each. Use a single pass and a wipe without its own dissolve. See the [runnable example](../../examples/timed_dissolve.py).

```python
from kara_templater import StippleDissolve, TransitionPreset

dust = StippleDissolve(lifetime=1.1)
step = 0.2

def disappear(hit):
    ahead = hit.relative(2)
    if ahead is not None:
        return dust.during(ahead.timing.interval)
    return dust.at(hit.line.end + hit.tail_index(2) * step, duration=step)

track = Track(
    song, highlight=wipe, tail=0,
    transitions=TransitionPreset(exit="none"),
    bindings=(SweepBinding(LyricSpan(), disappear, scope="line"),),
)
```

`hit.line.end` is the end of singing. The last two glyphs finish peeling even with `tail=0`. A one-glyph line starts peeling immediately at line end. Particles can drift past the display window. Extend the scene to see their full lifetime.

For a shared reading, the last selected glyph to start peeling sets its timing. Use `include_ruby=False` to leave readings intact. With a repeated note, choose one crossing per glyph for the dissolve. For example, jump on every pass and dissolve after the last jump.

```python
bounce = Motion((Keyframe(0), Keyframe(0.5, y=-12), Keyframe(1)))

def animate(hit):
    if hit.timing.duration <= 0:
        return ()
    jump = bounce.during(hit.timing.interval)
    if hit.timing == hit.target.sweeps[-1]:
        return jump, dust.at(jump.end, duration=0.2)
    return jump
```

Use `.at(start)` on a motion or material to preserve its local timing. An explicit `duration` or `.during(interval)` scales keyframe times from zero and replaces the local window for shaders and materials. A whole-glyph dissolve uses `feather` as its default duration. Only the sweep-front version uses `delay`.

`Animation.end` gives the latest explicit finish, excluding drifting particles. Use `jump.interval.shifted(0.1)` to repeat the same timing 100 ms later on another effect. Supply a duration for shaders and a duration or end for materials before reading it. Particles start at the glyph pose when the dissolve begins. Later movements leave them behind. Use keyframes for the moving glyph. The compiler cannot sample arbitrary WGSL motion at release. For lines without wipes, return the same animations from a `GlyphBinding`.

### Overlap an exit with the next line

To start an exit when the next line starts singing, read the next selection with `relative_line(1)`. Both binding types count only matching lines on the same track, in layout order. Negative offsets look back. An offset beyond the selection returns `None`.

```python
from kara_templater import GlyphBinding

def leave(ctx):
    following = ctx.relative_line(1)
    start = following.line.timing.start if following is not None else ctx.line.end
    return dust.at(start + 0.04 * ctx.index, duration=0.25)

binding = GlyphBinding(LyricSpan(), leave)
```

To use a specific phrase instead, name a reference. Here every glyph in the line `lead` dissolves while 声 is sung in the line `answer`.

```python
binding = GlyphBinding(
    LyricSpan("lead"),
    lambda ctx: dust.during(ctx.references["reply"].timing),
    references={"reply": LyricSpan.text("answer", "声")},
)
```

Each reference must match one line on this track. A `SweepBinding` measures the referenced glyphs on its own sweep channel. Reading a reference never schedules an animation on that phrase.

Run `python -m examples.timed_dissolve` to export both versions. In `build/timed_handoff.hook`, the last pair rises before the next line cues the dissolve.

The row handoff stays fixed. A bound motion, material or dissolve with an explicit end keeps its target on screen through that time. Other glyphs follow their own schedules. The author controls overlap. Use `TransitionPreset(exit="none")` when the binding handles the exit. A separate whole-line fade can hide the glyph early. Group and export windows still clip the result.

## Start each exit on a sweep crossing

Use `PostSweep()` to start each exit as the fill finishes sweeping that glyph. This example keeps one more glyph visible. In “夜空に”, 夜 starts to erase when 空 finishes its wipe. The contour takes 0.6 seconds to disappear.

```python
from kara_templater import Color, PostSweep, Track, TransitionPreset, WipeHighlight

track = Track(
    lyrics,
    highlight=WipeHighlight(color=Color.hex("#ffcf83")),
    transitions=TransitionPreset(
        exit="unwrite", exit_timing=PostSweep(lag=1), exit_duration=0.6,
    ),
)
```

| Start the exit | Setting |
| --- | --- |
| 120 ms after this glyph finishes | `PostSweep(delay=0.12)` |
| At the centre of the next glyph | `PostSweep(lag=1, at="center")` |
| When the third glyph starts, erase the first | `PostSweep(lag=2, at="enter", tail_step=0.2)` |

`lag` counts visible body glyphs in sweep order, skipping spaces. Only the last pass counts for repeated notes. Independent fill wipes use their own front. When wipes overlap, a lagged exit waits at least until its own glyph finishes. Shared ruby follows the last departing glyph of its unit.

For missing crossings at the end, take the later of the line release and the last fill completion. Give each remaining glyph a successive interval of `tail_step` seconds (default 0.18). Pick its start, middle or end with `at="enter"`, `"center"` or `"complete"` (default), then add `delay`. In the last example the final pair leave at release and 0.2 seconds later.

`exit_duration` sets the length per glyph, including for `utopia`. The sweep supplies the spacing. By default a tight row handoff shortens exits that would overrun it. Try `fade`, `rise`, `spin_flip`, `stretch_out`, `glow_out` or `petal` on the same clock. See [post-sweep effects](../examples/component-coverage.md#post-sweep-effects).

Use a horizontal `WipeHighlight` track with the default `exit_unit="preset"`. The row effects `scatter_out`, `converge_out` and custom `PhaseMotion` do not support this clock. For a continuous peel across each stroke, use [StippleDissolve](#emit-particles-from-a-wipe-or-a-silhouette).

## Layout and transitions

Use `ruby_font`, `ruby_size`, `ruby_border`, `ruby_bold`, and `ruby_italic`
to style readings independently. Set `vertical=True` for vertical lyrics
or `right_to_left=True` for right-to-left layout.

Attach `TransitionPreset` to a track to animate entering and exiting lines.
For example, `TransitionPreset(enter="char_fade")` staggers the entrance by
character while inheriting the default exit. See the
[transition reference](../reference/motion.md) for available presets.

For multiple voices, add one `Track` per voice and use `SourceFilter`
to select events by style, actor, effect, or chapter. Give each track a
`region` to place it separately. The scene coordinates handoffs between
tracks with fixed placements, including tracks in separate groups. Inspect `scene.layout().conflicts` for overlaps that
cannot be reconciled by adjusting display windows. Hook export reports an
unresolved overlap as an error with both line IDs and the time window.
See the [two-track example](../../examples/bilingual_tracks.py).

## Morph successive lyrics in each row

Set `morph` to the desired handoff duration in seconds. Each row starts its section with `enter`, morphs between successive lyrics and ends with `exit`. A row with one lyric uses both boundary effects. Omit `morph` to apply the entrance and exit to every lyric.

```python
track = Track(
    source=lyrics,
    rows=2,
    transitions=TransitionPreset(enter="wave_in", exit="char_drip", morph=0.35),
)
scene.add(track)
```

Set `TransitionPreset(morph=0.35, morph_matching="shape")` to move matching
glyphs into the next line and fade the rest in place. This is useful when a
phrase repeats at a different position in the line. Add
`morph_transform_mismatches=True` to morph the remaining glyphs as well.
See [Match glyph shapes](geometry.md#match-glyph-shapes).

Use `TransitionPreset(morph=0.65, morph_style="stipple")` to dissolve the
outgoing lyrics and ruby into particles that form the next line. Pass a
`Color` as `morph_accent` to tint some of the particles in flight. The color's
alpha controls the strength of that tint.

Pass a closed `VectorPath` as `morph_particle_shape` to give the particles a
custom silhouette. The longest dimension fits the particle diameter, and the
path keeps its proportions. Omit the shape for the default round dots.

```python
from kara_templater import TransitionPreset, VectorPath

transitions = TransitionPreset(
    morph=0.65,
    morph_style="stipple",
    morph_particle_shape=VectorPath.star(4, outer_radius=1, inner_radius=0.45),
)
```

The track pairs lines in the same row within each chapter by default. Set `reset_on_chapter=False` to pair across chapter boundaries. The outgoing lyric holds until the morph starts. The incoming lyric normally settles at its requested preview time. The scheduler delays that preview when necessary, shortens the morph to fit the available time and cuts directly when the singing windows touch. Required singing windows that overlap on the same row produce a layout error.

Inspect `scene.layout().tracks[0].morphs` for the source and target IDs and the actual window in seconds. A zero-length window identifies a cut. Cross-track handoff fitting does not reserve space for the morph; it can overlap another track as authored. For manually paired glyphs and paths, see [Shapes and morphing](geometry.md).

## Emit particles from a wipe or a silhouette

Pass `wake=StippleWake()` to `WipeHighlight` to release particles as the sweep
crosses filled glyph strokes. The wake follows repeated notes, local fill
wipes, and ruby timing. Set `include_ruby=False` to keep it on the body text.

Pass `dissolve=StippleDissolve()` to `WipeHighlight` to peel the swept ink
into drifting particles. `delay` and `feather` set the pause after the front
passes and the duration of the peel, in seconds. `lifetime` sets how long the
released particles remain. The delay starts as the front crosses each point
on the glyph. Each repeat starts a fresh peel. Give the lyric
enough display time for the peel to begin. Set `include_ruby=False` to keep
the ruby ink. A wipe can have a wake and a dissolve on the same track.

Add a `StippleVignette` to the scene for an illustration built from particles.
Give its `StippleMotif` entries ordered, non-overlapping time ranges. A motif
holds until its outgoing `transition` begins, including any gap between
motifs. The transition finishes at the next motif's `start` and starts no
earlier than the current motif's `start`. A zero duration cuts to the next
shape. The stage fades across the full interval from the first `start` to the
last `end`.

```python
from kara_templater import (
    Color, Icon, Scene, StippleDissolve, StippleMotif, StippleVignette,
    StippleWake, Track, Vec2, VectorPath, WipeHighlight, em,
)

palette = (Color.hex("#F6F3EC"), Color.hex("#D97757"), Color.hex("#B5ADA2"))
lead = Track(
    source=lyrics,
    tail=1.2,
    color=Color.hex("#CFC6B8"),
    highlight=WipeHighlight(
        color=Color.hex("#F3AA80"),
        front_color=palette[1],
        feather=em(0.14),
        wake=StippleWake(colors=palette, density=1.0, seed=7),
        dissolve=StippleDissolve(delay=0.40, feather=0.14, colors=palette, lifetime=1.1),
    ),
)
stage = StippleVignette(
    (
        StippleMotif(Icon("star", 160), 0.5, 3.0, transition=0.65, color=palette[0], accent=palette[1]),
        StippleMotif(VectorPath.circle(75), 3.0, 5.5, color=palette[1], accent=palette[2]),
    ),
    position=Vec2(960, 320),
)
scene = Scene(width=1920, height=1080).add(stage).add(lead)
```

All three effects take a closed `VectorPath` as `particle_shape`. The [stipple
example](../../examples/stipple.py) combines a custom particle shape with a
wipe wake, swept-ink dissolve, and an illustrated morph. Preview each effect
directly with the component script:

```sh
python -m examples.component_previews stipple-wake build/stipple-wake.hook
python -m examples.component_previews stipple-dissolve build/stipple-dissolve.hook
python -m examples.component_previews stipple-morph build/stipple-morph.hook
python -m examples.component_previews stipple-vignette build/stipple-vignette.hook
```

## Sweep the same line on independent clocks

With `WipeHighlight`, add a `LyricWipe` to `Track.wipes` for a phrase that needs its own sweep time. Use scene seconds for the start and end. Give voices that overlap on the same glyph different paint channels, such as fill and outline. Other words keep their note-based sweep.

```python
from kara_templater import Color, LyricSpan, LyricWipe, Track, WipeHighlight

phrase = LyricSpan(line="line-42")
lead = Track(
    source=lyrics,
    highlight=WipeHighlight(Color.hex("#FF9E3D")),
    wipes=(
        LyricWipe(phrase, 10.0, 12.0, Color.hex("#FF9E3D")),
        LyricWipe(phrase, 10.5, 12.5, Color.hex("#5ECEFF"), target="outline"),
    ),
)
```

Glow follows the fill sweep. A secondary outline follows the primary outline sweep. Both keep their own styles. If enabled, `scanline` and `front_color` follow the fill front; an independent outline sweep does not add another light. The glyph's scale pulse still follows its singing time.

## Morph vector paths at an explicit time

```python
from kara_templater import PathDraw, Scene, PathMorph, Vec2, VectorPath

scene = Scene(width=640, height=360, end=2.0, fps=60)
midpoint, duration = 1.0, 0.35
start, end = midpoint - duration / 2, midpoint + duration / 2

for x, before, after in [(280, "山", "星"), (360, "河", "海")]:
    position = Vec2(x, 270)
    source = VectorPath.from_text(before, "Noto Serif CJK SC", size=72)
    target = VectorPath.from_text(after, "Noto Serif CJK SC", size=72)
    scene.add(
        PathDraw(source, 0, start, position=position),
        PathMorph(source, target, start, end, position=position, easing="smooth"),
        PathDraw(target, end, 2.0, position=position),
    )

scene.export("build/fast-text-morph.hook")
```

To watch the example in your usual video player, render a two-second MP4 with
FFmpeg's `libplacebo` filter and Vulkan.

```sh
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk \
  -f lavfi -i color=s=640x360:r=60:d=2 \
  -vf 'format=rgba,hwupload,libplacebo=custom_shader_path=build/fast-text-morph.hook:format=rgba,hwdownload,format=rgba' \
  -c:v libx264 -pix_fmt yuv420p build/fast-text-morph.mp4
```

If you use mpv, you can also preview the Hook directly.

```sh
mpv --vo=gpu-next --glsl-shader=build/fast-text-morph.hook 'av://lavfi:color=s=640x360:r=60:d=2'
```
