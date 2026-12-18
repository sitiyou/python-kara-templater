# Ruby readings and cues

Readings belong to timed segments. Count-ins use a separate marker, so the first sung unit keeps its own start time.

<!-- live-example id="sweep-ruby" -->

## Position and group ruby readings

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

A long body unit can have multiple segments, each with its own reading. Use `ruby_size` and `ruby_border` to keep small kana legible. Choose a distinct `ruby_color` on the highlight and scrub the held note to check its timing.

Use `Track.symbols` to draw a timed lyric character as a vector glyph. Each key is
one character and its `LyricSymbol` supplies the path and advance. The path uses
em units relative to the baseline with positive y pointing down. The character
keeps its own timing and reading.

## Add count-in cues to a Track

```python
from kara_templater import CuePath, LyricCue, SignalCue, Track, WipeCue

lead = Track(
    source=song,
    cues={"lamps": SignalCue(step_duration_hint=1 / 3)},
    line_cues={line.id: (LyricCue("pickup", "lamps", placement="inline"),)},
)
```

`line_cues` attaches the named preset to a line ID on this track. The source lyrics stay intact. A marker at offset zero attaches to the start of the body, and offsets count characters in the body. Inline placement reserves room beside the text. The lamps count down for one second, with the lamp nearest the first syllable going out last.

Set `line_edge` to `"above"` on an independent cue to align the lamps above the start of a horizontal line. With `direction="right_to_left"`, the countdown ends at the lamp above the line start.

```python
lead = Track(
    source=song,
    cues={"lamps": SignalCue(line_edge="above", direction="right_to_left", step_duration_hint=1 / 3)},
    line_cues={line.id: (LyricCue("pickup", "lamps", placement="independent"),)},
)
```

Use `"below"` for the lower edge. The layout measures the body and readings under the lamps and leaves a gap. Use `gap` to adjust that clearance. A separate `PathDraw` has its own position and does not reserve lyric space.

Signal lamps, wipe icons and the tallest volume column default to the body font size (`size_ratio=1.0`). Set `size_ratio` to scale them with the lyrics. For a fixed size in pixels, use `size` for lamps and icons or `height` for volume columns. Text countdowns inherit the body font size unless you set `font_size`. Compare all three placements in the `cue-placement` [component example](../examples/component-coverage.md).

Visible cues use the body's paint by default. Standard cues scale strokes and shadows with the cue size and can use the track's gradients. `StepWipeCue` instead uses the track's brush widths for the supplied vector path. Wipes use the corresponding waiting and sung paint on each side. Set `before`, `after` or `outline_color` in the cue preset to override the color.

### Choose a cue

Choose a preset for the desired countdown. Use `size` for a lamp, `font_size` for a label and `height` for a column in script pixels.

| Preset | Before the lyric starts | At the cue end |
| --- | --- | --- |
| `WipeCue` | A row of icons (one per step by default) sweeps from waiting to sung color, continuously or in steps. The default is a circle swept from left to right. | The icon clears. |
| `VolumeCue` | Descending columns pulse together on each step except the last, then fill to the highlight color left to right (`count=4`). | All columns clear. |
| `SignalCue` | A row of icons extinguishes from left to right by default. It shares the same icon choices as `WipeCue`. | The last lamp clears. |
| `StepWipeCue` | Each step sweeps its own vector symbol. Symbols already filled stay visible. | The whole row clears at the end of the countdown. |
| `BarsCue` | A descending bar countdown drops one bar per step. | The last bar clears. |
| `TextCue` | Each step displays its text label (default counts down from `steps` to 1). | The last label clears. |

Set `direction="right_to_left"` to extinguish lamps from right to left. Use `spacing` to adjust the distance between lamps and `slide` to move them while they fade.

Use the same [icon names](../reference/documents.md#cueicon) with `SignalCue`, `WipeCue` and standalone `Icon` draws. For example, `SignalCue(shape="petal")` extinguishes one tilted cherry blossom petal per beat. Use `WipeCue(shape="petal")` to sweep across the row instead.

| Shape | Names |
| --- | --- |
| Geometric | `circle`, `star`, `sparkle` (four points), `diamond`, `heart` |
| Nature | `petal`, `crescent`, `leaf`, `bolt` |
| Musical notes | `note8`, `note16`, `notepair` |

For a row of wipe icons, the default pitch leaves at least one eighth of the icon size between adjacent outlines, counting any space already inside the icon canvas. To position the canvases yourself, set `spacing` in script pixels. At `spacing=0`, their edges touch.

```python
stars = WipeCue(shape="star", progress="stepped", direction="right_to_left", step_duration_hint=1 / 3)
lead = replace(lead, cues={"lamps": stars})
```

## Timing, BPM, and cue placement

Presets use `steps` (default 3) and `step_duration_hint` in seconds (default 1). Without BPM, each step lasts exactly the hint. With BPM, the compiler selects the closest duration of the form `(60 / bpm) × 2ⁿ` for any integer n, choosing the shorter duration on a tie. At 120 BPM, a 0.3-second hint gives a 0.25-second step.

The countdown ends at the first sung note by default. Use `end_offset` in seconds to move the countdown earlier or later relative to the note. When the lyric row appears earlier, it shows the initial cue until the countdown starts. If the full countdown cannot fit since the previous sung line on the track or the start of the song, the compiler omits the entire cue and its reserved space.

For an automatic count-in at each chapter, give the track a `ChapterCue`. It uses inline placement by default. If the first line also has a `line_cues` entry, the chapter countdown ends when the first line countdown starts. The line count-in can bring forward the lyric entrance and its entrance animation; singing and highlight timing stay anchored to the lyrics.

```python
from kara_templater import ChapterCue, Color, Track

lead = Track(source=song, chapter_cue=ChapterCue(WipeCue(after=Color.hex("#D97070"))))
```

Place the chapter cue above the line with `placement="independent"` and a preset with `line_edge="above"`. It can play on its own before the lyric enters. Set `start_with_cue=True` to bring the lyric in with the chapter cue instead. When both count-ins run, the line cue starts with its own countdown, even if the lyric is already visible.

If there is too little time for both, the compiler keeps the line count-in and skips the chapter count-in. In a pair, the chapter preset's `end_offset` is relative to the first line countdown's start; a negative offset leaves a gap. The chapter countdown cannot end after the line countdown starts.

Count-ins are configured on `Track` for both ASS and structured lyrics. A timed symbol such as ◆ can also be part of the lyric itself. Give it its own timing tag and choose a font that contains it.

## Use a custom icon

Draw the icon in a unit square and register it with `scene.register_path("sun", path)`. Use `SignalCue(shape=CuePath("sun"))` to extinguish the icon or `WipeCue(shape=CuePath("sun"))` to fill it. The cue size scales the path. The wipe uses the path’s bounds when reserving space between icons.

Use `StepWipeCue(shape=CuePath("sun"), size=36, advance=1.2, reserve=Vec2(130, 36))` for one separately timed sweep per step. The advance is relative to the symbol size. `reserve` sets the inline box in script pixels. `offset` sets the first symbol's position relative to that box and `feather` softens each moving edge in script pixels.

## Time custom count-in artwork

Use `ChapterCue(CountInClock(...), chapters=("verse", "bridge"))` to resolve steps at selected chapter openings. Measure the opening line with `Scene.measure` and read `measurement.line.count_ins`. Each count-in provides the resolved step intervals in scene seconds. Place the artwork independently using the line's `origin`, `bounds` and `display`.

The same measurement exposes the resolved step intervals of built-in count-ins.
Set `ChapterCue(..., start_with_cue=True)` to show the opening lyric when its
count-in starts. If the countdown cannot fit, the line keeps its normal preview.

## Next steps

- [Import timed lyrics](documents.md)
- [Animate the highlight](../tutorials/lyric-highlights.md)
