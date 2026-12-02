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
    "lamps": {"type": "signal", "duration": 1.0, "lead": 1.0},
})
```

The marker selects the preset by name. The lamps occupy the second before the first unit. Inline placement reserves space beside the text. To align the lamps above the start of a horizontal line, change the marker and its preset together:

```python
marked = replace(line, cues=(LyricCue("pickup", "lamps", placement="independent"),))
lead = Track(source=(marked,), cues={
    "lamps": {"type": "signal", "lineEdge": "above", "duration": 1.0, "lead": 1.0},
})
```

Use `"below"` for the lower edge. The layout measures the body and readings under the lamps and leaves a gap. Use `gap` to adjust that clearance. A separate `PathDraw` has its own position and does not reserve lyric space.

Signal lamps, wipe icons and the tallest volume column default to the body font size (`sizeRatio: 1.0`). Set `sizeRatio` to scale them with the lyrics. For a fixed size in pixels, use `size` for lamps and icons or `height` for volume columns. Text countdowns inherit the body font size unless you set `fontSize`. Compare all three placements in the `cue-placement` [component example](../examples/component-coverage.md).

### Choose a cue

Set the preset’s `type` to one of the following values. Use `size` for a lamp, `fontSize` for a label and `height` for a column in script pixels.

| Factory | Before the lyric starts | At the cue end |
| --- | --- | --- |
| `wipe` | One icon sweeps from waiting to sung color, continuously or in steps. The default is a circle swept from left to right. | The icon clears. |
| `volume` | Descending columns pulse together (`flashes=3`), then fill to the highlight color left to right (`count=4`). | All columns clear. |
| `signal` | A row of icons extinguishes one at a time. It shares the same icon choices as `wipe`. | The last lamp clears. |
| `bars` | A descending bar countdown drops one bar per step. | The last bar clears. |
| `text` | Each step displays its text label (default `("3", "2", "1")`). | The last label clears. |

A signal extinguishes lamps one by one. Set `direction="left_to_right"` to reverse the default order, `spacing` to separate the lamps and `slide` to move them while they fade. A wipe can use a circle, star or petal with continuous or stepped progress.

```python
stars = {"type": "wipe", "shape": "star", "progress": "stepped",
         "direction": "right_to_left", "count": 3, "lead": 1, "duration": 1}
lead = replace(lead, cues={"lamps": stars})
```

## Timing, BPM, and cue placement

Set the lead and duration explicitly to match a pickup already measured in seconds. Set `Track.bpm` when the cue should derive its default timing from the beat. Pause on the final lamp and on the first sung frame to check the join.

## Cue marker syntax

```text
{kara:v1 cue id=pickup preset=lamps placement=inline}{\k50}星|ほし
```

Use the same preset key in the ASS marker and in `Track.cues`. A timed symbol such as ◆ can also be part of the lyric itself. Give it its own timing tag and choose a font that contains it.

## Next steps

- [Import timed lyrics](documents.md)
- [Animate the highlight](../tutorials/lyric-highlights.md)
