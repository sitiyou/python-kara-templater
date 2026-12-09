# Import timed lyrics

Load timed ASS or describe a phrase directly in Python. Both inputs use the same track layout and renderer.

## Load or create a Document

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#FFE09A")))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/lyrics.hook")
```

`Document.load` reads a file. `Document.parse` accepts the same ASS as a string. Inspect `song.events` for the original style, actor, effect and timing. Set the scene width and height from the document to keep positions in script pixels.

## Karaoke timing tags

In ASS each `\k` duration counts centiseconds from the previous boundary. An empty unit advances the clock. In the line below the first 0.30 seconds are silent, 星 lasts 0.50 seconds and 声 holds for 1.30 seconds.

```text
{\k30}{\k50}星|ほし{\k20}の{\k130}声|こえ
```

## Ruby and repeated-timing syntax

```text
{\k40}影|か{\k20}{\k40}#|げ
```

The continuation attaches the second reading to the same body character. Listen through the rest between か and げ before comparing the two sweeps. See [ruby and cues](text-and-cues.md).

## Build structured lyrics

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

`LyricUnit(start, end, ...)` selects a half-open range of Unicode code points in the body text. Each segment uses absolute song seconds. This preserves timing between ASS centiseconds and lets you give a single character several readings. Pass the document or a sequence of sources to `Track(source=...)`.

Use chapter labels from the timed source for layout and count-ins. For a recording that needs different chapter boundaries, use `song.with_chapter_starts({"line-1": "verse", "line-20": "chorus"})`. Each chapter begins at the named line and continues until the next listed line in source order. The copy retains the original lyrics, note timing and readings.

Use `Document.from_lyrics(..., channel_colors={...})` to attach a palette keyed by colour channel ID. Read it as `song.channel_colors` in your template and apply the colours explicitly, for example through `ChannelStyle`. The palette is template metadata; adding it alone does not change the rendered colours.

### Rests, continuations and ranges

The timing tags `\k`, `\K`, `\kf` and `\ko` supply a duration in centiseconds. Use an empty timed chunk for a rest. A continuation `#` extends the preceding body unit. In a structured `LyricUnit`, `repeat=True` restarts the body sweep for each segment.

Count the decoded body text when choosing ranges. A kanji with two reading kana occupies one body code point. Space advances the pen even when it produces no ink. Check combining marks and multi-character clusters on the shaped line before adding per-character decorations.

## Next steps

- [Lay out vocal tracks](tracks.md)
- [Ruby readings and cues](text-and-cues.md)
