# Animate the highlight

Build the sung colour first, then add the moving band, pulse and reading. Inspect them separately on a held character before combining them.

Select **Edit Python** and drag the width slider at 2.35 seconds. Your edits appear on the left. The dust version on the right follows the same clock.

<!-- live-example id="lesson-scanline" compare="highlight-dust" -->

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

sung_color = "#68d8ff"
reading_color = "#ffe09a"
band_width = 0.12
band_softness = 0.05
highlight = WipeHighlight(color=Color.hex(sung_color), ruby_color=Color.hex(reading_color),
                          pulse="utopia",
                          scanline=Scanline(width=em(band_width), softness=em(band_softness)))
lead = Track(source=song, font="Noto Sans CJK JP", highlight=highlight,
             transitions=TransitionPreset(enter="fade", exit="fade"))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/highlight.hook")
```

## How arrival timing works

Pause at 1.5 seconds, then halfway through the held 声. The pulse marks the attack, the band shows progress, and the gold reading distinguishes pronunciation from the cyan body. To position a separate accent use the measured syllable positions and timing.

```python
row = scene.layout(include_syllables=True).tracks[0].lines[0]
for syllable in row.syllables:
    print(syllable.bounds.center, syllable.timing)
```

## Trade the scanline for dust on the same phrase

Keep the timing, colours and pulse of 星の声. Replace only the band with dust from the body strokes. Pause both Hooks at 2.35 seconds. Watch the front cross 声 while こえ changes colour without shedding dust. [Compare particle triggers](../guides/particles.md).

```python
from dataclasses import replace
from kara_templater import StippleWake

dust = replace(highlight, scanline=None, wake=StippleWake(seed=7, include_ruby=False))
alternate = Scene(width=song.width, height=song.height).add(replace(lead, highlight=dust))
alternate.export("build/wake.hook")
```

## Slant the sweep for italic text

Set `angle=0` for a vertical boundary or lean the front with `angle=12`. Compare the slant against the strokes of an italic letter. Use `reverse=True` to change direction and `feather` to soften the transition.

## Combine with line motion and custom animations

Keep the row readable during its entry. A short whole-row fade can finish before the first pulse. On a held note, adjust pulse and band width independently so the letter remains legible through the middle of the sweep.

## Place a glyph transition between sung intervals

A path morph draws the paired contours during its own handoff. Schedule it between the outgoing and incoming sung intervals, preserving the row’s original lyric clock. The [fast text transition](../guides/effects.md) shows the endpoint holds and explains how body and reading are paired in the song example.

## Next steps

- [Built-in karaoke effects](../guides/karaoke-effects.md)
- [Ruby readings and cues](../guides/text-and-cues.md)
