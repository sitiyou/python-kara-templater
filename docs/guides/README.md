# Guides overview

Task-focused guides walk through importing timed lyrics, styling karaoke effects, and running the command line. Start with the minimal template below, then pick the topic you need.

## Start from a timed ASS file

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#FFE09A")))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/karaoke.hook")
```

A document supplies timed input. Each track chooses a voice, its row and its appearance. Add another filtered track for a harmony or translation.

## Lyrics and layout

- [Import timed lyrics](documents.md)
- [Lay out vocal tracks](tracks.md)
- [Ruby readings and cues](text-and-cues.md)
- [Choose and register fonts](fonts.md)

## Effects

- [Built-in karaoke effects](karaoke-effects.md)
- [Colour and materials](materials.md)
- [Animation and timing](animation.md)
- [Scene objects and groups](objects.md)
- [Shapes, clips and masks](geometry.md)
- [Particles, copies and echoes](particles.md)
- [Karaoke effects](effects.md)
- [WGSL shaders and custom extensions](wgsl-and-extensions.md)

## Tools

- [Command line](cli.md)

## Next steps

- [Core concepts](../concepts.md)
- [Tutorials](../tutorials/README.md)
- [Preview and export](../output/README.md)
