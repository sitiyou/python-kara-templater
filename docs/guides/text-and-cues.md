# Ruby readings and cues

Readings belong to timed segments. Count-ins use a separate marker, so the first sung unit keeps its own start time.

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

## Add count-in cues to a Track

```python
from dataclasses import replace
from kara_templater import LyricCue, Track

marked = replace(line, cues=(LyricCue("pickup", "lamps", placement="inline"),))
lead = Track(source=(marked,), cues={
    "lamps": {"type": "signal", "steps": 3, "step_duration_hint": 1 / 3},
})
```

The marker selects the preset by name. Inline placement reserves space beside the text. The lamps count down for one second, with the lamp nearest the first syllable going out last.

Set `lineEdge` to `"above"` on an independent cue to align the lamps above the start of a horizontal line. With `direction="right_to_left"`, the countdown ends at the lamp above the line start.

```python
marked = replace(line, cues=(LyricCue("pickup", "lamps", placement="independent"),))
lead = Track(source=(marked,), cues={
    "lamps": {"type": "signal", "lineEdge": "above", "direction": "right_to_left",
              "steps": 3, "step_duration_hint": 1 / 3},
})
```

Use `"below"` for the lower edge. The layout measures the body and readings under the lamps and leaves a gap. Use `gap` to adjust that clearance. A separate `PathDraw` has its own position and does not reserve lyric space.

Signal lamps, wipe icons and the tallest volume column default to the body font size (`sizeRatio: 1.0`). Set `sizeRatio` to scale them with the lyrics. For a fixed size in pixels, use `size` for lamps and icons or `height` for volume columns. Text countdowns inherit the body font size unless you set `fontSize`. Compare all three placements in the `cue-placement` [component example](../examples/component-coverage.md).

All five built-in cues inherit the body fill, outline, secondary outline, shadow, blur, glow and track-wide gradients. Their strokes and shadows scale with the cue size. Wipes use the corresponding waiting and sung paint on each side of the sweep. Set `before`, `after` or `outlineColor` in the cue preset to override that color.

### Choose a cue

Set the preset’s `type` to one of the following values. Use `size` for a lamp, `fontSize` for a label and `height` for a column in script pixels.

| Factory | Before the lyric starts | At the cue end |
| --- | --- | --- |
| `wipe` | A row of icons (one per step by default) sweeps from waiting to sung color, continuously or in steps. The default is a circle swept from left to right. | The icon clears. |
| `volume` | Descending columns pulse together on each step except the last, then fill to the highlight color left to right (`count=4`). | All columns clear. |
| `signal` | A row of icons extinguishes from left to right by default. It shares the same icon choices as `wipe`. | The last lamp clears. |
| `bars` | A descending bar countdown drops one bar per step. | The last bar clears. |
| `text` | Each step displays its text label (default counts down from `steps` to 1). | The last label clears. |

Set `direction="right_to_left"` to extinguish lamps from right to left. Use `spacing` to adjust the distance between lamps and `slide` to move them while they fade. A wipe can use a circle, star or petal with continuous or stepped progress.

For a row of wipe icons, the default pitch leaves at least one eighth of the icon size between adjacent outlines, counting any space already inside the icon canvas. To position the canvases yourself, set `spacing` in script pixels. At `spacing: 0`, their edges touch.

```python
stars = {"type": "wipe", "shape": "star", "progress": "stepped",
         "direction": "right_to_left", "steps": 3, "step_duration_hint": 1 / 3}
lead = replace(lead, cues={"lamps": stars})
```

## Timing, BPM, and cue placement

All five presets use `steps` (default 3) and `step_duration_hint` in seconds (default 1). Without BPM, each step lasts exactly the hint. With BPM, the compiler selects the closest duration of the form `(60 / bpm) × 2ⁿ` for any integer n, choosing the shorter duration on a tie. At 120 BPM, a 0.3-second hint gives a 0.25-second step.

The countdown ends at the first sung note. When the lyric row appears earlier, it shows the initial cue until the countdown starts. If the full countdown cannot fit since the previous sung line on the track or the start of the song, the compiler omits the entire cue and its reserved space.

## Cue marker syntax

```text
{kara:v1 cue id=pickup preset=lamps placement=inline}{\k50}星|ほし
```

Use the same preset key in the ASS marker and in `Track.cues`. A timed symbol such as ◆ can also be part of the lyric itself. Give it its own timing tag and choose a font that contains it.

## Next steps

- [Import timed lyrics](documents.md)
- [Animate the highlight](../tutorials/lyric-highlights.md)

A signal can use a registered vector path. Draw the symbol in a unit square, register it with `scene.register_path("sun", path)`, and set `"shape": "custom", "path": "sun"` in the signal preset. The lamp size scales the path. Its outline and glow use the same canvas units as built-in signals.
