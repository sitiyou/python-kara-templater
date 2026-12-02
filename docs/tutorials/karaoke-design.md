# Design a song layout

Build a lead vocal with readable ruby, a separate harmony and a one-second count-in. Begin with the short structured phrase below so all three elements are visible.

## Start with a main vocal track

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

## Add ruby readings

```python
from dataclasses import replace
from kara_templater import Color, LyricCue, Rect, Scene, Track, TransitionPreset, WipeHighlight
lead_line = replace(line, cues=(LyricCue("pickup", "lamps", placement="inline"),))
lead = Track(source=(lead_line,), font="Noto Sans CJK JP", size=52, ruby_size=22, rows=1,
             region=Rect(32, 160, 576, 180),
             highlight=WipeHighlight(color=Color.hex("#ffe09a"), reading_units=True),
             transitions=TransitionPreset(enter="fade", exit="fade"),
             cues={"lamps": {"type": "signal", "duration": 1.0, "lead": 1.0}})
```

## Separate harmony onto its own track

```python
answer = LyricSource("answer", 1.7, 3, "こえ", (
    LyricUnit(0, 2, (LyricSegment(1.7, 3),)),
))
harmony = Track(source=(answer,), font="Noto Sans CJK JP", anchor="top", rows=1,
                region=Rect(32, 32, 576, 100), size=32,
                highlight=WipeHighlight(color=Color.hex("#cbacff")))
scene = Scene(width=song.width, height=song.height).add(lead, harmony)
print(scene.layout()["conflicts"])
scene.export("build/song-layout.hook")
```

## Add a rhythmic count-in

The lead starts at 1.0 s, so this cue starts at zero and finishes at the onset of the first sung note. To reuse the design on an ASS song, put the marker in the appropriate line and keep the same preset name in the template. [Cue syntax](../guides/text-and-cues.md)

## Put the whole song together

Give both tracks the same `Document` and separate them by `SourceFilter` when your ASS contains both voices. The [track guide](../guides/tracks.md) shows how to filter by style and actor. Use [the runnable two-track template](../../examples/bilingual_tracks.py) to compare regions on one input.

## Tune placement and verify readability

Check a short syllable and a held vowel over bright and dark frames. At a dense handoff, the outgoing row should remain readable and the next row should be ready by pickup. Listen to the final count-in against the first note.

## Next steps

- [Choose and register fonts](../guides/fonts.md)
- [Lay out vocal tracks](../guides/tracks.md)
- [Effect recipes](effect-recipes.md)
