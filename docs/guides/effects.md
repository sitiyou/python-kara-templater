# Karaoke effects

## Highlight and paint

`SwitchHighlight` changes the fill at syllable onset. `WipeHighlight`
sweeps across the shaped text. Set `reading_units=True` to time the body
sweep to the ruby segments, or attach a `Scanline` to draw a band at the
active front. Use `feather` for a soft color boundary and `pulse` for an
onset animation. See the [highlight parameters](../reference/tracks.md).

A track `Gradient` places its stops along a normalized 0–1 axis. `Glow` and
`SecondaryOutline` add a soft halo and a second outline. Use the track's
`after_*` settings for paint that changes with the sung state. See the
[basic wipe example](../../examples/basic_wipe.py) and [paint reference](../reference/paint.md).

## Layout and transitions

Use `ruby_font`, `ruby_size`, `ruby_border`, `ruby_bold`, and `ruby_italic`
to style readings independently. Set `vertical=True` for vertical lyrics
or `right_to_left=True` for right-to-left layout.

Attach `TransitionPreset` to a track to animate entering and exiting lines.
For example, `TransitionPreset(enter="char_fade")` staggers the entrance by
character while inheriting the default exit. See the
[transition reference](../reference/motion.md) for available presets.

For multiple voices, add one `Track` per voice and use `SourceFilter`
to select events by style, actor, effect, or chapter. Give each track a
`region` to place it separately. Track handoff coordination is enabled
by default for Hook compilation. Inspect `scene.layout()["conflicts"]`
for overlaps that cannot be reconciled by adjusting display windows.
See the [two-track example](../../examples/bilingual_tracks.py).

## Fast text morph in a lyric row

In *Rewriter*, the upper row morphs into the next lyric assigned to the upper row.
The lower row changes on its own turn. Each morph lasts **0.35 seconds (21 frames
at 60 fps)**, centered on the existing handoff. The outgoing lyric stays readable
until 0.175 seconds before that point, and the incoming lyric settles 0.175 seconds
after it. Shorten the duration around the same midpoint to make the switch faster.

To try the timing with the public API, pair glyph outlines at the row position.
This two-second example changes 山河 into 星海 at the one-second mark. It uses
the Noto Serif CJK SC font. The two `PathDraw` intervals hold the words on screen
before and after the `Transform`.

```python
from kara_templater import PathDraw, Scene, Transform, Vec2, VectorPath

scene = Scene(width=640, height=360, end=2.0, fps=60)
midpoint, duration = 1.0, 0.35
start, end = midpoint - duration / 2, midpoint + duration / 2

for x, before, after in [(280, "山", "星"), (360, "河", "海")]:
    position = Vec2(x, 270)
    source = VectorPath.from_text(before, "Noto Serif CJK SC", size=72)
    target = VectorPath.from_text(after, "Noto Serif CJK SC", size=72)
    scene.add(
        PathDraw(source, 0, start, position=position),
        Transform(source, target, start, end, position=position, easing="smooth"),
        PathDraw(target, end, 2.0, position=position),
    )

scene.export("build/fast-text-morph.hook")
```

The exported Hook runs in any renderer that supports libplacebo user shaders.
To watch the example in your usual video player, render a two-second MP4 with
FFmpeg's `libplacebo` filter and Vulkan.

```sh
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk \
  -f lavfi -i color=s=640x360:r=60:d=2 \
  -vf 'format=rgba,hwupload,libplacebo=custom_shader_path=build/fast-text-morph.hook:format=rgba,hwdownload,format=rgba' \
  -c:v libx264 -pix_fmt yuv420p build/fast-text-morph.mp4
```

If you use mpv, you can also preview the Hook directly.

```sh
mpv --vo=gpu-next --glsl-shader=build/fast-text-morph.hook 'av://lavfi:color=s=640x360:r=60:d=2'
```

The full-song version uses a custom Hook to pair body glyphs and ruby separately
at their laid-out positions. It replaces the outgoing and incoming text for that
row during the handoff, so the other row, sung highlights, and beat decorations
can follow the original template. Automatic row pairing is specific to that Hook.
See the [glyph-by-glyph example](../../examples/text_transform.py) and the
[`Transform` reference](../reference/scenes.md#transform).
