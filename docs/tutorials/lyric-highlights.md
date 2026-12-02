# Animate the highlight

Build the sung colour first, then add the moving band, pulse and reading. Inspect them separately on a held character before combining them.

## Bind motion to the sweep front

```python
from kara_templater import Document, LyricSegment, LyricSource, LyricUnit

line = LyricSource("lead-1", 1, 3, "星の声", (
    LyricUnit(0, 1, (LyricSegment(1, 1.5, "ほし"),)),
    LyricUnit(1, 2, (LyricSegment(1.5, 1.7),)),
    LyricUnit(2, 3, (LyricSegment(1.7, 3, "こえ"),)),
))
song = Document.from_lyrics([line], width=640, height=360)
```

```python
from kara_templater import Color, Scanline, Scene, Track, TransitionPreset, WipeHighlight, em

highlight = WipeHighlight(color=Color.hex("#68d8ff"), ruby_color=Color.hex("#ffe09a"),
                          reading_units=True, pulse="utopia",
                          scanline=Scanline(width=em(0.12), softness=em(0.05)))
lead = Track(source=song, font="Noto Sans CJK JP", highlight=highlight, include_targets=True,
             transitions=TransitionPreset(enter="fade", exit="fade"))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/highlight.hook")
```

## How arrival timing works

Pause at 1.5 seconds, then halfway through the held 声. The pulse marks the attack, the band shows progress, and the gold reading distinguishes pronunciation from the cyan body. To position a separate accent use the measured syllable positions and timing.

```python
row = scene.layout()["tracks"][0]["lines"][0]
for item in row["targets"]["targets"]:
    if item["role"] == "syllable":
        print(item["position"], item["timing"])
```

## Slant the sweep for italic text

Set `angle=0` for a vertical boundary or lean the front with `angle=12`. Compare the slant against the strokes of an italic letter. Use `reverse=True` to change direction and `feather` to soften the transition.

## Combine with line motion and custom animations

Keep the row readable during its entry. A short whole-row fade can finish before the first pulse. On a held note, adjust pulse and band width independently so the letter remains legible through the middle of the sweep.

## Place a glyph transition between sung intervals

A path transform draws the paired contours during its own handoff. Schedule it between the outgoing and incoming sung intervals, preserving the row’s original lyric clock. The [fast text transition](../guides/effects.md) shows the endpoint holds and explains how body and reading are paired in the song example.

## Next steps

- [Built-in karaoke effects](../guides/karaoke-effects.md)
- [Ruby readings and cues](../guides/text-and-cues.md)
