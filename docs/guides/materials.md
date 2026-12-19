# Colour and materials

Style lyrics and shapes with RGB colours, gradients, outlines, glows and custom WGSL shaders. Use this guide to move beyond flat fills and write per-pixel effects.

<!-- live-example id="dry-ink" -->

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

## Give the strokes a dry ink texture

`scene.dry_ink()` cuts short streaks and irregular gaps into the fill. For a timed document named `song`, pair bold Mincho lettering with a pink and ivory gradient. Set `clock="display"` to show the texture from the moment the line appears. The gaps stay in place through the wipe.

```python
from kara_templater import Color, Gradient, LyricEffect, LyricSpan, Scene, Track, WipeHighlight

scene = Scene(width=1280, height=720)
ink = scene.dry_ink(scale=1.2, strength=0.9, seed=3)
pink, ivory = Color.hex("#ffc4d4"), Color.hex("#fff3ed")
scene.add(Track(
    song, font="Noto Serif CJK JP", bold=True, size=110, border=0, blur=0.85,
    color=Color.hex("#928aa2"), highlight=WipeHighlight(color=pink, feather=5),
    after_gradient=Gradient(((0, pink), (1, ivory))),
    effects=(LyricEffect(LyricSpan(), material=ink, clock="display", target="body"),),
))
```

Increase `scale` to enlarge the grain. Set `strength` from 0 for untouched ink to 1 for the deepest gaps. Change the integer `seed` to shift the pattern. The example uses `target="body"` to keep small readings intact. For standalone text and paths, use `materials=(ink,)`.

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

## Pull focus across a glyph

Let the upper strokes sharpen while the lower strokes remain soft. At 0.75 seconds the focus boundary passes through the centre of the text.

```python
from kara_templater import Brush, Scene, TextDraw, VariableBlur, Vec2

focus = VariableBlur(((0, -70), (1.5, 70)), max_blur=10, feather=44)
scene = Scene(width=640, height=240, end=2).add(
    TextDraw("揺らめく旋律", 0, 2, Vec2(320, 120), size=86,
             font="Noto Serif CJK JP", brush=Brush(variable_blur=focus))
)
```

Each `VariableBlur` keyframe pairs elapsed draw seconds with a boundary position in local pixels. Positions interpolate linearly and hold at the ends. The default axis is vertical. Positive `feather` blurs below the boundary. Negate it to reverse the direction. Its magnitude sets the transition width. Use `axis="horizontal"` for a sideways move or `axis="radial"` for distance from `center`. With `axis="uniform"`, the second value gives the radius directly from zero to `max_blur`.

Use a `Brush` on a `TextDraw` or `PathDraw`. On a `Track`, pass `variable_blur=focus` to affect body and ruby in each glyph’s own coordinates and draw clock. Use one `TextDraw` for a boundary across the whole line. See the [caption composition guide](objects.md#compose-a-caption) and the `variable-blur` [component preview](../examples/component-coverage.md).

The mask includes any fixed `blur`. Extra blur levels use 1/8, 1/4, 1/2 and the full `max_blur`. Each pixel interpolates between adjacent levels. Broad levels use reduced resolution.

With `axis="uniform"`, the compiler stores only the levels needed across the entire radius range. For `max_blur=8`, a constant radius of 4 needs one level, while a radius of 7 blends levels 4 and 8. A moving focus boundary can use all five levels in one frame. Extra masks consume atlas space.

On a track, variable blur can run with a wipe scanline, a stipple dissolve or contour highlighting. The shader samples the blurred mask before peeling or colouring the glyph. Outlines scale with the object. Extrusion, colour bands and custom coverage cannot share this draw. Ordinary `ShaderPaint` materials receive the resulting coverage.

## Next steps

- [Shapes, clips and masks](geometry.md)
- [Effect recipes](../tutorials/effect-recipes.md)
