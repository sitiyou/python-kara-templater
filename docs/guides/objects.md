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

## Next steps

- [Shapes, clips and masks](geometry.md)
- [Animation and timing](animation.md)
- [Lay out vocal tracks](tracks.md)
