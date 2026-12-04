# Effect recipes

Choose an entrance, note accent or exit to adjust. Run the recipe on a short phrase and compare the first beat, the held note and the handoff.

## Combine built-in entry, highlight, exit, and ornaments

![Four combinations of lyric entrances, timing highlights, and exits](../examples/assets/karaoke-builtins.gif)

```python
from dataclasses import replace
from kara_templater import Color, Document, Glow, Scanline, Track, TransitionPreset, WipeHighlight, em

song = Document.load("examples/karaoke.ass")
gold = Color.hex("#ffe09a")
lead = Track(source=song, highlight=WipeHighlight(
    color=gold, feather=em(0.12), scanline=Scanline(width=em(0.16)),
))
```

```python
lead = replace(lead, transitions=TransitionPreset(enter="wave_in", exit="fade"),
               particles={"kind": "twinkle", "seed": 4})
```

## Mark timing without a color wipe

![A small amber diamond hops between Chinese lyrics over a night street](../examples/assets/lyric-no-sweep.gif)

Change a whole syllable at its onset. Read the measured syllable centre for the diamond above it. The example keeps each marker visible until the segment ends.

```python
from kara_templater import Brush, Color, Document, PathDraw, Scene, SwitchHighlight, Track, Vec2, VectorPath

doc = Document.load("examples/karaoke.ass")
track = Track(source=doc, include_targets=True,
              highlight=SwitchHighlight(color=Color.hex("#ffe09a")))
scene = Scene(width=doc.width, height=doc.height).add(track)
diamond = VectorPath.polygon([(0, -6), (6, 0), (0, 6), (-6, 0)])
amber = Brush(color=Color.hex("#ffbf55"))
for row in scene.layout()["tracks"][0]["lines"]:
    rx, ry = row["position"]
    targets = row["targets"]["targets"]
    positions = {t["id"]: t["position"] for t in targets if t["role"] == "syllable"}
    for segment in targets:
        if segment["role"] == "segment":
            x, y = positions[segment["nodeId"]]
            for a, b in segment["timing"]:
                if b > a:
                    scene.add(PathDraw(diamond, a, b, brush=amber,
                                       position=Vec2(rx + x, ry + y - 44)))
scene.export("build/onsets.hook")
```

## Reveal a phrase from narrow openings

Each character slides horizontally out of a stationary invisible cut just past its final ink edge, so letters appear to emerge from beneath the surface before the first note.

![Japanese lyrics slide through invisible cuts from right to left](../examples/assets/slit-reveal.gif)

```python
from kara_templater import Keyframe, MaterialClip, Motion, Scene, ShaderPaint, TextDraw, Vec2

scene = Scene(width=480, height=240, end=3)
scene.register_material(ShaderPaint("slit", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, edge: f32) -> vec4<f32> {
    return vec4<f32>(ink.rgb, ink.a * (1.0 - smoothstep(edge, edge + 1.0, ctx.screen.x)));
}
"""))
for i, ch in enumerate("星の庭へ"):
    x = 135 + 56*i
    scene.add(TextDraw(ch, 0, 3, position=Vec2(x, 120), size=48, font="Noto Sans CJK JP",
                       motion=Motion((Keyframe(i*0.08, x=64, easing="smooth"),
                                      Keyframe(i*0.08 + 0.36))),
                       materials=(MaterialClip("slit", arguments=(float(x+28),)),)))
scene.export("build/slit.hook")
```

## Frame stationary lyrics with glow echoes

The entry and exit add horizontal glow echoes around each glyph. The central text stays sharp.

```python
from kara_templater import TransitionPreset
glow = TransitionPreset(enter="glow_in", exit="glow_out",
                        enter_duration=0.36, exit_duration=0.36)
lead = replace(lead, transitions=glow)
```

## Type the lyric in and erase it after timing

Reveal shaped units left to right before pickup with a caret travelling beside the last visible glyph, hide the caret once the line is ready, and erase the line right to left after the final note.

```python
from kara_templater import PathDraw, Scene, TextDraw, Vec2, VectorPath

scene = Scene(width=480, height=240, end=3)
for i, ch in enumerate("夜空に響く"):
    at, until = 0.15 + i*0.09, 2.85 - i*0.09
    x = 126 + i*56
    scene.add(TextDraw(ch, at, until, position=Vec2(x, 120),
                       font="Noto Sans CJK JP", size=48))
    caret = VectorPath.rectangle(2, 48)
    for a, b in ((at, at+0.09), (until-0.09, until)):
        scene.add(PathDraw(caret, a, b, position=Vec2(x+27, 120)))
scene.export("build/typewriter.hook")
```

The short example uses equally spaced Japanese characters. For proportional type or readings, use the positions reported by the lyric layout.

## Bring syllables in from different edges

Use `four_way_in()` to cycle the starting direction of each lyric unit through left, top, bottom and right. The units and their ruby fade in and slide into place together. The entrance fits the time available before the first note.

```python
from kara_templater import PhaseMotion, Slide, TransitionPreset, Vec2, four_way_in

vertical = PhaseMotion((Slide(Vec2(0, -0.7)), Slide(Vec2(0, 0.7))))
lead = replace(lead, transitions=TransitionPreset(
    enter="fade", enter_duration=0.48,
    enter_by_line={"verse": four_way_in(), "chorus": vertical},
))
```

Use line IDs from your own lyrics for `verse` and `chorus`. Other lines inherit the default fade. A `PhaseMotion` cycle also accepts a keyframe or shader `Motion` with time from 0 to 1 over the allocated entrance or exit.

## Give each timing state its own outline

Switch both the fill and the outline color at the sweep front—for example, white fill with a cyan outline while waiting, turning deep blue with a white outline when sung—over a small dark shadow that stays visible beneath both states.

```python
lead = replace(lead, outline_color=Color.hex("#65d6f7"),
               shadow=Vec2(2, 2), shadow_color=Color.hex("#22192d"),
               highlight=WipeHighlight(color=Color.hex("#3757a5"),
                                       outline_color=Color.hex("#fffaf2")))
```

## Break only the last glyph after release

Keep the last glyph intact during the held note. After release, split its image into bands by applying disjoint local-coordinate masks to copies of the same text draw. Give each copy a different offset and fade.

```python
from kara_templater import Keyframe, MaterialClip, Motion, Scene, ShaderPaint, TextDraw, Vec2
scene = Scene(width=480, height=240, end=3)
scene.register_material(ShaderPaint("shard", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, lo: f32, hi: f32) -> vec4<f32> {
    let p = ctx.local.y + 0.25 * ctx.local.x;
    return vec4<f32>(ink.rgb, ink.a * select(0.0, 1.0, p >= lo && p < hi));
}
"""))
def glyph(text, x, start, end, **style):
    return TextDraw(text, start, end, position=Vec2(x, 120), size=64,
                    font="Noto Sans CJK JP", **style)
scene.add(glyph("夜", 200, 0, 3), glyph("空", 272, 0, 2))
for i, (lo, hi) in enumerate(((-1000, 18), (18, 40), (40, 1000))):
    scene.add(glyph("空", 272, 2, 3,
                    materials=(MaterialClip("shard", arguments=(float(lo), float(hi))),),
                    motion=Motion((Keyframe(2), Keyframe(3, x=(i-1)*32, y=18, opacity=0)))))
scene.export("build/shards.hook")
```

## Next steps

- [Shapes, clips and masks](../guides/geometry.md)
- [Built-in karaoke effects](../guides/karaoke-effects.md)
- [Motion studies](lyric-studies.md)
