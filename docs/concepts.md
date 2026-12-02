# Core concepts

Follow a syllable from the timed source to the pixels drawn over video. The same scene can drive a browser preview and a standalone Hook.

## Document → Track → Scene

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#FFE09A")))
scene = Scene(width=song.width, height=song.height).add(lead)
```

The document holds the script resolution and timed input. Each track selects a vocal stream, places its lines and chooses their paint and motion. Add the tracks to a scene together so the compiler can coordinate their handoffs. Add titles or ornaments after a track to draw over it.

## Time units

| Input | Unit | Example |
| --- | --- | --- |
| ASS karaoke tags | Centiseconds | `{\k50}` lasts half a second |
| `LyricSegment`, draw start/end, preview and tail | Seconds | `LyricSegment(2, 2.5)` |
| CLI fade options | Milliseconds | `--fade-in-ms 250` |

## Reading time and display time

A singer can read the next line while singing the current one. `Track.preview` gives the next line time on screen before its first note. `tail` controls its hold after singing. Inspect the fitted display interval when a crowded handoff leaves less room than requested.

```python
print(scene.layout()["tracks"][0]["lines"][0]["display"])
```

## Coordinates and fonts

The origin is the upper left. Distances are script pixels, x grows right and y grows down. A group transforms its children together. A region reserves space for a track. Measure the actual font, outline and ruby together before placing a decoration against a line.

## Next steps

- [Import timed lyrics](guides/documents.md)
- [Lay out vocal tracks](guides/tracks.md)
- [Preview and export](output/README.md)
