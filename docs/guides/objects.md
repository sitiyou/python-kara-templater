# Scene objects and groups

Use scene draws for titles, word backgrounds, and ornaments with their own lifetimes. Keep the timed lyrics in a track so those additions can be moved separately.

## Build objects and add them to a Scene

```python
from kara_templater import Brush, Color, Group, PathDraw, Scene, TextDraw, Vec2, VectorPath

plate = PathDraw(VectorPath.rectangle(220, 64), 0, 3,
                 brush=Brush(color=Color.hex("#362a42")))
label = TextDraw("星の声", 0, 3, size=38, font="Noto Sans CJK JP")
badge = Group(draws=(plate, label), position=Vec2(320, 180))
scene = Scene(width=640, height=360, end=3).add(badge)
```

The plate is centred at the group origin. The label is added second and paints over it. Both use the same three-second window. Increase the plate width for longer text, or measure the lyric first when the plate must follow a timed word.

## Group hierarchies and pivots

Children use group-local coordinates. Move the group to place the whole badge. For an offset pivot, place the child away from the group origin and rotate the parent. Child scale, rotation and opacity compose with the parent. Use `Group.motion` to animate the badge around its common origin. Scaling the group also scales the distance between its children. Keyframe times are scene seconds.

## Reuse a group at a second position

```python
from dataclasses import replace
from kara_templater import Keyframe, Motion

pulse = Motion((Keyframe(0), Keyframe(1, scale_x=1.2, scale_y=1.2), Keyframe(2)))
echo = replace(badge, position=Vec2(320, 250), opacity=0.4, motion=pulse)
scene.add(echo)
```

The two placements share the same immutable drawing definitions. Give the copied group its own display window or animate the draws inside it. Overlay the resulting Hook on a video containing separate dialogue when you need both layers.

## Place a bilingual puzzle caption

Install [Pinyon Script](https://fonts.google.com/specimen/Pinyon+Script), Noto Serif CJK JP and Noto Sans CJK JP. Run this example from the repository root to place the 800 × 240 group in the bottom left of a 1080p frame. With the standalone gallery download, import the function from `puzzle_caption`.

```python
from examples.component_previews import puzzle_caption
from kara_templater import Vec2

scene = puzzle_caption(
    ((0, 3, "Stars", "Stars above the sea", "海の上の星"),),
    canvas=(1920, 1080), origin=Vec2(0, 840),
)
scene.export("build/stars.hook")
```

Each tuple gives the start and end in seconds, script heading, body and translation. Order the intervals without overlaps. Pass an empty string to omit a translation. Use short headings. Long lines shrink to fit. The emblem and meter stay visible across gaps. Adjacent cues overlap during the handoff. The centres of thick strokes darken first. Soft tips sharpen at different rates before fine joins close. Body letters straighten in sequence and the translation sharpens from top to bottom.

Set `meter_speed=0` to hide the meter. To replace the synthetic rhythm with measured levels, pass `meter_levels` as evenly spaced samples across the full scene. Each sample contains eight integers from 1 to 18 in left-to-right order.

Use an opaque RGB colour for `haze_color` to tint the entrance glow. Strokes return to their normal colours as they sharpen. The lower part of the translation stays lighter during the transition.

Move and size the group with `origin` and `scale`. Set `fonts` in row order, choose `ink` and `accent` colours, or pass a vector path centred at the origin as `emblem`. The entrance takes `transition` seconds. Short captions compress both transitions.

## Next steps

- [Shapes, clips and masks](geometry.md)
- [Animation and timing](animation.md)
- [Lay out vocal tracks](tracks.md)
