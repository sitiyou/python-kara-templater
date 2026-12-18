# Shapes, clips and masks

Build closed contours for lettering, badges and animated transitions. Keeping the shape in local coordinates lets several draws reuse it at different positions.

<!-- live-example id="morph-path" -->

## Build shapes and convert text to paths

```python
from kara_templater import Brush, Color, Extrusion, PathDraw, Scene, PathMorph, Vec2, VectorPath

a = VectorPath.circle(54)
b = VectorPath.star(5, 64, 30)
center = Vec2(160, 120)
scene = Scene(width=320, height=240, end=2)
scene.add(PathDraw(a, 0, 0.8, position=center),
          PathMorph(a, b, 0.8, 1.2, position=center),
          PathDraw(b, 1.2, 2, position=center))
```

Rectangles, stars, circles and polygons return a `VectorPath`. For hand-drawn curves, use a `Contour` with line or cubic Bézier segments. `VectorPath.from_text("星", "Noto Sans CJK JP", size=72)` shapes text with one chosen face. Select a font covering all characters.

## Extruded lettering and shapes

```python
side = Extrusion(offset=Vec2(4, 6), color=Color.hex("#784531"),
                 back_color=Color.hex("#382b34"))
letter = VectorPath.from_text("声", "Noto Sans CJK JP", size=56)
scene.add(PathDraw(letter, 0, 2, position=Vec2(60, 65), brush=Brush(extrusion=side)))
```

The offset runs from the front face towards the back in local pixels. Inspect the counters inside a letter as well as its outer edge. See the [vertical title example](../../examples/vertical_and_extrusion.py).

## Clip and mask drawings

For a fixed reveal, gate the material alpha with `ctx.screen` or `ctx.local`. A screen-space boundary stays fixed when the letter moves. A local boundary moves with the letter. See the slit recipe in [Effect recipes](../tutorials/effect-recipes.md).

## Path trails, writing and morphing

For a motion timed from a draw's entrance, use
`Motion.from_relative_keyframes(draw_start, *frames)`. Each `Keyframe.time` is
an offset in seconds from `draw_start`; the poses and easing stay the same.

For a morph, declare source and target subpaths in corresponding order with similar winding and starting anchors. The compiler aligns segment counts and the GPU interpolates points. Draw an endpoint outside the interval when it should stay on screen. For words, pair glyphs individually to control where each one lands.

For automatic handoffs across a track, set [the morph duration on its transition preset](effects.md). For a manually paired lyric handoff, add the tracks to the scene, then call `scene.morph_lines("verse-1", "verse-3")` with the outgoing and incoming line IDs. When tracks share a source line, qualify the instance with `LineRef("harmony", "verse-3")`. Choose two lines with a positive gap between their display windows. The morph uses the measured body and ruby glyphs and carries their sung and waiting colours, gradients, outlines, shadows and glow through the gap.

The default pairs glyphs in reading order. When the lengths differ, each extra
glyph branches from a glyph in the shorter line or merges back into one. Body
and ruby are paired separately.

Add `style="stipple"` to `scene.morph_lines()` to dissolve the outgoing text
into particles that form the incoming line. Set `accent` to tint some of the
particles in flight.
Set `particle_shape` to a closed `VectorPath` to change their silhouette.

## Match glyph shapes

Use shape matching to keep a glyph as it moves into a new position. For example,
when 星の声 becomes 夜空に光る星, 星 moves from the first position to the last.
Add the tracks first and use the IDs of their source lines.

```python
scene.morph_lines("verse-1", "verse-3", matching="shape")
```

Matching compares shaped outlines after removing translation and uniform
scale. A different font or alternate glyph may produce a different outline
for the same character. Repeated outlines pair once per occurrence in reading
order, with separate matches for body and ruby. Unmatched glyphs fade in place.
For automatic handoffs, use `TransitionPreset(morph=0.35, morph_matching="shape")`.

To morph unmatched glyphs in reading order, add `transform_mismatches=True`
to `scene.morph_lines()`, or `morph_transform_mismatches=True` to the preset.
When the unmatched counts differ, glyphs split or merge within that set. If
only one line has unmatched glyphs, those glyphs fade in place.

## Next steps

- [Scene objects and groups](objects.md)
- [Colour and materials](materials.md)
- [Quickstart](../getting-started.md)
