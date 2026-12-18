# Write a custom animation

Send four sparks across a line on a wave. One WGSL function defines the trajectory, and each star starts on its own clock.

<!-- live-example id="wave-sparks" -->

## Animate a row of sparks

```python
from kara_templater import Brush, Color, Motion, PathDraw, Scene, ShaderMotion, Vec2, VectorPath

scene = Scene(width=480, height=240, end=3)
scene.register_motion(ShaderMotion("wave", """
fn offset(p: f32, height: f32) -> vec2<f32> {
    return vec2<f32>(100.0 * p, height * sin(p * 6.2831853));
}
""", arity=1))
spark = VectorPath.star(4, 8, 3)
for i in range(4):
    start = i * 0.12
    scene.add(PathDraw(spark, start, start + 2, position=Vec2(100 + i*28, 120),
                       brush=Brush(color=Color.hex("#ed92ba")),
                       motion=Motion.shader("wave", start=start, duration=2, parameters=(18,))))
scene.export("build/sparks.hook")
```

## How the motion clock works

The argument `p` rises from zero to one over two seconds. It covers one full sine cycle while x travels 100 script pixels. The draw’s position provides the starting point. Staggering both the draw window and the motion clock prevents the next star from appearing halfway through the first star’s wave.

## Customize the animation

Change the parameter 18 to adjust the peak without defining another program. Reverse its sign on alternate stars to mirror the wave. To anchor the sparks to a song, read the fitted positions and display times with `scene.layout()`. The [WGSL example](../../examples/wgsl_material.py) does this for ornaments on each line.

## Next steps

- [Animation and timing](../guides/animation.md)
- [Colour and materials](../guides/materials.md)
- [Motion studies](lyric-studies.md)
