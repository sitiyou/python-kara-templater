# Lay out vocal tracks

Use one track for each voice you want to place or style independently. Set the canvas to the script resolution before measuring any line.

## Build a scene with Track

A track turns selected lines into a stream with its own font, cues and effects. The same source can be placed twice. With no region specified, a document track uses the source document’s dimensions. Keep the ASS script dimensions when creating the scene so placement and measurements use the original coordinate system.

```python
from kara_templater import Document, Scene, Track

song = Document.load("examples/karaoke.ass")
scene = Scene(width=song.width, height=song.height).add(Track(source=song))
```

Use `row_policy="strict"` to rotate through rows continuously. Set `row_gap` to the distance between row origins in canvas pixels and `row_alignment` to `"left"`, `"center"`, `"right"` or `"alternating"`. Adjust `ruby_gap` for the clearance between lyrics and readings. Use `row_offsets` to shift each row in canvas pixels, in row order. For continuously rotating rows, `bottom_align_rows=True` aligns each line by its lower edge inside the region.

Both voices use the track defaults of 72 script px for lyrics and 36 script px for ruby.

## Separate multiple vocal tracks

```python
from kara_templater import Document, Rect, Scene, SourceFilter, Track

song = Document.load("examples/karaoke.ass")
w, h = song.width, song.height
lead = Track(source=song, select=SourceFilter(styles=("Default",)),
             region=Rect(0, h * 0.55, w, h * 0.45), rows=2)
harmony = Track(source=song, select=SourceFilter(actors=("Harmony",)),
                region=Rect(0, 0, w, h * 0.35), anchor="top")
scene = Scene(width=w, height=h).add(lead, harmony)
layout = scene.layout()
print(layout["conflicts"])
```

`Scene.layout()` measures top-level `Track` objects. When measuring structured lyrics on a custom canvas, create their document with `Document.from_lyrics(..., width=w, height=h)`. This gives measurement and export the same source dimensions.

Match style and actor names to the ASS events in your song. A voice with no matching events contributes no lines. To compare two styles on exactly the same input, omit both filters, as in the [two-track example](../../examples/bilingual_tracks.py).

## Row presets and page timing

The default horizontal track alternates two rows. Use `rows=1` for a single fixed lane. `anchor` places the lanes at the top, centre or bottom of their region. `preview` sets the desired reading lead in seconds. The layout can shorten optional lead and tail when the next line needs that space.

### Fixed lanes and custom layouts

To keep the lead at the bottom across a duet, give it a region and one row. To alternate within that region, give it two rows. Each track retains its own row rotation. Compare the occupied window with the required singing time when you see an abrupt handoff. The default preview request is five seconds; a shorter gap gives the incoming line less reading time.

| Layout field | How to read it |
| --- | --- |
| `timing` | Start and end of singing, in scene seconds |
| `display` | First and last visible time after fitting the preview and tail |
| `row`, `page` | Which lane and page received the line |
| `position` | Row origin in scene coordinates |

Use the [component index](../examples/component-coverage.md) to find the track parameter behind a gallery card.

## Combine effects and attach drawings

Read each line’s fitted `display` and `position` from the layout before attaching ornaments. This puts the ornament on the actual row even when another voice shortens the handoff. Add the ornament after its track to put it in front.

```python
from kara_templater import PathDraw, Vec2, VectorPath

for line in layout["tracks"][0]["lines"]:
    x, y = line["position"]
    scene.add(PathDraw(VectorPath.circle(5), *line["display"], position=Vec2(x - 12, y)))
```

### Attach a drawing to a timed word

Set `include_targets=True` to request measured syllables. Their offsets are local to the row. Add the row origin once to draw a mark on the canvas. The `syllable` target spans the first segment through the last, including any rest between them. For individual note windows, use `segment` targets. Their `nodeId` identifies the parent syllable.

```python
from dataclasses import replace

measured = Scene(width=w, height=h).add(replace(lead, include_targets=True))
for row in measured.layout()["tracks"][0]["lines"]:
    rx, ry = row["position"]
    for target in row["targets"]["targets"]:
        if target["role"] == "syllable":
            x, y = target["position"]
            for start, end in target["timing"]:
                if start < end:
                    measured.add(PathDraw(VectorPath.circle(4), start, end,
                                          position=Vec2(rx + x, ry + y + 28)))
```

## Character spacing and outline clearance

Check the widest line with its actual outline and reading. `spacing` adds tracking in script pixels. `lane_gap` determines the time between successive lyrics in the same row, in seconds. If two voices coincide during required singing time, use separate regions and measure again.

## Vertical Japanese lyrics

Use `vertical=True` for vertical Japanese. Compare the longest column, its reading and the next column together. The [vertical example](../../examples/vertical_and_extrusion.py) combines a vertical track, a separate title and a badge.

## Render a short preview interval

Export the last sung note of one line and the pickup of the next in a single window. When comparing several intervals, prepare the scene once and reuse it. The [prepared preview example](../../examples/prepared_preview.py) writes one Hook per window.

```python
from pathlib import Path

out = Path("build/handoff.hook")
out.parent.mkdir(parents=True, exist_ok=True)
with scene.prepare() as prepared:
    out.write_bytes(prepared.export_hook(start=0.75, end=1.75))
```

## Next steps

- [Design a song layout](../tutorials/karaoke-design.md)
- [Choose and register fonts](fonts.md)
- [Play and render a Hook](../output/hook.md)
