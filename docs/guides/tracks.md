# Lay out vocal tracks

Use one track for each voice you want to place or style independently. Set the canvas to the script resolution before measuring any line.

<!-- live-example id="karaoke-rows" -->

## Build a scene with Track

A track turns selected lines into a stream with its own font, cues and effects. The same source can be placed twice. With no region specified, a document track uses the source document’s dimensions. Keep the ASS script dimensions when creating the scene so placement and measurements use the original coordinate system.

```python
from kara_templater import Document, Scene, Track

song = Document.load("examples/karaoke.ass")
scene = Scene(width=song.width, height=song.height).add(Track(source=song))
```

The track defaults to 72 script px for lyrics and 36 script px for ruby.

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
print(layout.conflicts)
```

`Scene.layout()` measures tracks in painter order, including tracks inside groups. The `path` for each track gives its zero-based positions through the scene and its groups. For a fixed placement, use `track.transform.point(position)` to project a layout point to the canvas. Tracks in groups that move or follow a glyph have `transform=None`. The `visible` interval comes from the enclosing groups; an end of `None` means it is unbounded. When measuring structured lyrics on a custom canvas, create their document with `Document.from_lyrics(..., width=w, height=h)`.

Set `Track(..., id="harmony")` to identify a track across changes in painter order. IDs are unique across the scene, including nested groups. Use `scene.measure("harmony", {"verse": LyricSpan("line-2")})` to measure that track by name. The measured line's `ref` identifies the displayed instance even when several tracks share the same source line.

Match style and actor names to the ASS events in your song. A voice with no matching events contributes no lines. To compare two styles on exactly the same input, omit both filters, as in the [two-track example](../../examples/bilingual_tracks.py).

For structured lyrics that carry MIDI channels, use `SourceFilter(midi_channels=(2,))` to place lines assigned to channel 2 on a separate track. Use `SourceFilter(exclude_midi_channels=(2,))` for the other lines, including lines that combine voices. A timed segment can carry its own `midi_channel` and `color_channel`. Track selection uses the line's assignment, and channel styles use the segment's color channel.

## Alternate rows and place individual lines

The default track places consecutive lines on the upper left and lower right. Set `rows=1` for a single centered line. Use `anchor` to place the rows at the top, center or bottom of the track region, and `align` for a shared horizontal alignment. `row_step` sets a fixed step in canvas pixels from one row baseline to the next. With `row_reference="top"`, it sets the step between the tops of the measured boxes, including readings. For spacing based on visible lyrics, leave `row_step` unset and use `RowFit.clearance`.

By default, `reset_on_chapter=True` starts a new layout section on the first row of each chapter. Set `reset_on_chapter=False` to treat chapter boundaries as ordinary handoffs. `TrackRow(start_section=True)` still starts a new layout section. In a two-row track, an unpaired line at the end of a layout section appears centered in the upper row unless you set `center_unpaired_last_line=False`.

When an odd-length chapter runs straight into the next chapter, both lines can land in the upper row. If their required display windows overlap, continue the row cycle with `reset_on_chapter=False`. Use `TrackRow(start_section=True)` on the first line after a long instrumental break when you want to restart the cycle there.

Use `with_line_placement` with a source ID or a sequence of IDs to override placement. `TrackRow(row=1)` selects a row in the track's cycle. `SoloLine()` centers the line in the track's region and leaves the row cycle unchanged. Give `SoloLine` a `region`, `anchor` or `align` to place it elsewhere.

```python
from kara_templater import SoloLine

lead = lead.with_line_placement("line-42", SoloLine())
```

Use `row_offsets={1: Vec2(0, -12)}` on a track to raise its second row by twelve script pixels. A `TrackRow(offset=Vec2(...))` adds a position adjustment for that line after the row offset. Solo lines use their own region and anchor.

Later lyrics keep their assigned order. The compiler fits `preview` and `tail` around lyrics that share a row or intersect at fixed canvas placements. It uses the requested entrance and exit durations and protects required display time. If two lyrics still need the same fixed space, the error names the lines and the time.

Tracks in groups that move, rotate or change scale keep their own row schedules and skip cross-track handoff fitting. A change in opacity alone keeps the fixed placement eligible. Use `Track(..., layout_role="overlay")` for deliberate layering at a fixed placement, or for a lyric track in a glyph-anchored group.

`tail` requests time after the last note. Entrances and exits can shrink to fit the available space even when you set `tail`. Use `TransitionPreset(fit="preserve")` to require the full transition durations.

Use `track.with_line_placement(line_id, TrackRow(start_section=True))` to restart the row cycle at a particular line. Use it after an instrumental break within a chapter or when a phrase needs a fresh entrance. Lyric effects and chapter count-ins continue to use the original chapter.

Use `row_continuity=RowContinuity()` to bring in a section's first set of rows together and hold each row until the next lyric in that row is ready. At the end of the section, the remaining rows leave together. If the final lyric is alone on the upper row, the preceding lower lyric stays with it; set `RowContinuity(hold_unpaired_rows=False)` to let that lower lyric use its ordinary tail.

Select particular chapters with `RowContinuity(chapters=("verse", "chorus"))`. The rule operates only within each selected section. Chapter boundaries and `TrackRow(start_section=True)` start a new section under the conditions above. Between sections, the ordinary handoff rules apply. Singing and independently placed lyrics keep their required display time.

On a horizontal two-row track, `row_fit=RowFit()` balances extra horizontal space between short alternating pairs. It measures vertical clearance against lyrics that appear at the same time. A track or line alignment stays in effect. With a fixed `row_step`, `RowFit()` only balances horizontal space; leave `clearance` unset.
Use `RowFit(balance=False, clearance=em(0.2))` to keep the usual left and right positions and leave a fifth of the body em between simultaneously visible text boxes. With `row_reference="top"`, clearance is measured from each upper line's complete text box, including its readings.

| Layout field | How to read it |
| --- | --- |
| `timing` | Start and end of singing, in scene seconds |
| `display` | First and last visible time after fitting the preview and tail |
| `row` | Assigned row number, starting at zero |
| `origin` | Row origin in track coordinates |

Use the [component index](../examples/component-coverage.md) to find the track parameter behind a gallery card.

## Combine effects and attach drawings

Read each line’s fitted `display` and `origin` from the layout before attaching ornaments. This puts the ornament on the actual row even when another voice shortens the handoff. Add the ornament after its track to put it in front.

```python
from kara_templater import PathDraw, Vec2, VectorPath

for line in layout.tracks[0].lines:
    scene.add(PathDraw(VectorPath.circle(5), *line.display, position=line.origin + Vec2(-12, 0)))
```

### Attach a drawing to a timed word

Use `scene.layout(include_syllables=True)` to measure the body units. Each syllable’s `bounds` include the row offset within its track. Its `timing` includes rests between notes, and `segments` gives each note window.

```python
measured = Scene(width=w, height=h).add(lead)
for row in measured.layout(include_syllables=True).tracks[0].lines:
    for syllable in row.syllables:
        start, end = syllable.timing
        if start < end:
            position = syllable.bounds.center + Vec2(0, 28)
            measured.add(PathDraw(VectorPath.circle(4), start, end, position=position))
```

## Character spacing and outline clearance

Check the widest line with its actual outline and reading. `spacing` adds tracking in script pixels. `lane_gap` determines the time between successive lyrics in the same row, in seconds. Use `ruby_gap` for the clearance between lyrics and readings.

`space_width_percent` sets the word space as a percentage of the track's em. Use 10 to 100, or 0 to use the font's space advance. `min_outline_gap` sets the horizontal clearance in canvas pixels between neighboring outlines in the lyric and within a ruby group.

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
