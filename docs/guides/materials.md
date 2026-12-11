# Colour and materials

Style lyrics and shapes with RGB colours, gradients, outlines, glows and custom WGSL shaders. Use this guide to move beyond flat fills and write per-pixel effects.

## Colours and visual roles

Set a lyric’s waiting fill with `Track.color` and its sung fill on the highlight. Give small readings a separate border when their counters close up. Standalone text and paths use `Brush`. Its opacity runs from zero to one.

## Gradients on lyrics and objects

```python
from kara_templater import Color, DrawGradient, Glow, Gradient, SecondaryOutline

blue, pink = Color.hex("#68d8ff"), Color.hex("#ed92ba")
ramp = Gradient(((0.18, blue), (0.63, pink)), target="fill")
pixels = DrawGradient(fill=((0, blue), (48, pink)), space="local")
```

A lyric gradient uses fractions of its span. This ramp holds blue to 18% and reaches pink at 63%. Set `Track.gradient` for waiting text and `after_gradient` for sung text. A draw gradient instead uses positions in script pixels. Choose local space to keep the ramp attached to moving lettering.

A gradient stop's alpha multiplies the fill or outline opacity. Use a
transparent stop to fade that channel across the ramp.

## Lyric highlight passes and halos

```python
rim = SecondaryOutline(width=2, color=blue)
waiting = Glow(color=blue, border=3, blur=6)
sung = Glow(color=pink, border=3, blur=6)
```

Pass these to `secondary_outline`, `glow` and `after_glow` on the lyric track. Matching positive blur and matching border allow the two glow colours to blend at the moving front. Watch the halo outside the letter as well as the fill.

## Write a WGSL material

```python
from kara_templater import Color, MaterialClip, PaintInput, Scene, ShaderPaint, TextDraw, Vec2

scene = Scene(width=640, height=360, end=3)
scene.register_material(ShaderPaint("band", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>) -> vec4<f32> {
    let k = 0.5 + 0.5 * sin(ctx.local.x * 0.08 - ctx.time * 6.0);
    return vec4<f32>(mix(ink.rgb, tint, k), ink.a);
}
"""))
scene.add(TextDraw("揺らめく旋律", 0, 3, font="Noto Sans CJK JP",
                   position=Vec2(320, 180), materials=(MaterialClip("band",
                   arguments=(PaintInput("tint", Color.hex("#68d8ff")),)),)))
```

## Live parameters with PaintInput

`ink.a` carries the paint opacity. The renderer multiplies the shader result by
glyph coverage and the draw's animated opacity. `PaintInput` names a parameter
that a preview host can expose. Inspect `scene.material_inputs()` to build a
colour control. The gallery ribbon uses the same mechanism for width, softness
and strength. [WGSL and extensions](wgsl-and-extensions.md)

## Next steps

- [Shapes, clips and masks](geometry.md)
- [Effect recipes](../tutorials/effect-recipes.md)
