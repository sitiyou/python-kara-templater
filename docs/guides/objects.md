# Scene objects and groups

Use scene draws for titles, word backgrounds, and ornaments with their own lifetimes. Keep the timed lyrics in a track so those additions can be moved separately.

<!-- live-example id="azure-sweep" -->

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

## Time an azure sweep to the singing

Azure sweep aligns a blurred copy and a sharp face on one lyric row. The outline of each letter emerges from the haze and straightens. During singing the copy is transparent. `WipeHighlight` and `Scanline` follow the syllable timing. After the final note the letters drift up and left, dissolving into the haze in reading order.

Install Noto Serif CJK JP and download `azure_sweep.py` from the gallery. Run the first command in the script directory for the sample. Use the second with an ASS file containing `\k` timing.

```sh
python azure_sweep.py
python -m kara_templater lyrics.ass build/lyrics.hook --effect azure_sweep.py
```

Inspect the entrance at 0.5 seconds, the middle of the held 響 at 2.32 seconds and the exit at 3.96 seconds. The template limits the entrance and exit with `lead` and `tail`, set to 0.94 and 0.76 seconds. `PhaseMotion` controls travel and tilt. The material fits each reveal to the available time and skips it when adjacent lines leave no gap.

## Compose a caption

Of the six studies in the caption lab, only ink development uses a dedicated preset. `InkDevelop` controls the order in which stroke cores, tips and fine joins appear. Focus moves a variable blur boundary. Letter settling uses `ClusterMotion` and `Stagger` to offset cluster keyframes. Colour development fades a tint with `MaterialClip`.

Here the glow animates only the opacity of a blurred copy. On exit, `erase` wipes the text with a feathered mask and `move` shifts the line left. Remove either from `compose` to inspect the other.

```python
from kara_templater import (
    BackingLayer, Brush, Color, Keyframe, LinearField, Motion,
    OpacityMask, Scene, Vec2, compose,
)

scene = Scene(width=800, height=240, end=3)
glow = BackingLayer(
    Brush(Color.hex("#48a4ff"), blur=11),
    Motion((Keyframe(0, opacity=0), Keyframe(0.4, opacity=0.7), Keyframe(1.2, opacity=0))),
)
erase = OpacityMask(LinearField(), start=2.4, duration=0.6, feather=45)
move = Motion((Keyframe(2.4), Keyframe(3, x=-30)))
line = compose(glow, erase, move)
scene.add(*line.draws(
    scene, "夜空に響く声", "Noto Serif CJK JP", 82, 0, 3,
    Vec2(160, 150), brush=Brush(Color.hex("#162457")),
))
scene.export("build/caption.hook")
```

The mask starts relative to the line. Motion keyframes use scene time. Each draw has one variable blur field. Use `InkDevelop(blur=(0, 0))` to free that field for a focus sweep.

## Next steps

- [Shapes, clips and masks](geometry.md)
- [Animation and timing](animation.md)
- [Lay out vocal tracks](tracks.md)
