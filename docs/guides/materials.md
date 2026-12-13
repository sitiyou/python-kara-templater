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

## Reveal a line with a radial flare

A flash spreads across the lettering. Gold highlights move inside the strokes and fade back to the original ink. For a timed document named `song`, start the effect when each row appears. The body, readings and halo share that clock.

```python
from kara_templater import Color, Glow, LyricEffect, LyricSpan, Scene, Track, Vec2

scene = Scene(width=1280, height=720)
flare = scene.radial_flare(center=Vec2(640, 360), radius=400, duration=1.2)
ink = Color.hex("#4b210a")
scene.add(Track(
    song, rows=1, anchor="center", preview=1.2,
    color=ink, outline_color=ink, border=1,
    glow=Glow(Color.hex("#ffffff"), border=7, blur=5, opacity=1),
    effects=(LyricEffect(LyricSpan(), clock="display", material=flare),),
))
```

Place `center` in screen pixels and set `radius` to the distance from the center to the farthest stroke. Beyond this radius the delay stops increasing. The defaults use the canvas center, one third of its width and 1.5 seconds. Set `flash` and `color` to opaque colours for the opening flash and moving highlights.

Keep `duration` within the available lead-in to finish before the wipe starts. For titles or shapes, reuse the same clip in `TextDraw` or `PathDraw` with `materials=(flare,)`. Give the draws the same start time for one continuous flare.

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
