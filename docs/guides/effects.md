# Karaoke effects

## Highlight and paint

`SwitchHighlight` changes the fill at syllable onset. `WipeHighlight`
sweeps across the shaped text. Attach a `Scanline` to draw a band at the
active front. Use `feather` for a soft color boundary and `pulse` for an
onset animation. See the [highlight parameters](../reference/tracks.md).

A track `Gradient` places its stops along a normalized 0–1 axis. `Glow` and
`SecondaryOutline` add a soft halo and a second outline. Use the track's
`after_*` settings for paint that changes with the sung state. See the
[basic wipe example](../../examples/basic_wipe.py) and [paint reference](../reference/paint.md).

To accent a name as it is sung, give the track a `SungAccent` in `sung_accents`. Select a half-open character range in the body and, independently, in the line’s concatenated ruby. The selected glyphs use your fill and outline during the normal sweep and as the starting colours of a row morph.

### Adjust the body sweep for segmented ruby

Each ruby segment sweeps over its assigned time. When several ruby segments share a continuous body sweep, the default `reading_units=False` sweeps the body at a constant speed from the first segment's start to the last segment's end, including pauses between them. Set `reading_units=True` to divide the body sweep by the number of reading characters in each segment and hold it during pauses. The ruby timing stays the same.

```text
{\k30}世|せ{\k40}界|か{\k20}#|い
```

When か finishes, the default has swept two thirds of 界 (40 out of 60 centiseconds). With `reading_units=True` it has swept halfway, since か and い each contain one kana. For horizontal lyrics, `True` can also adjust the sweep at glyph boundaries when several body characters share one reading.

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

## Morph successive lyrics in each row

Set `morph` to the desired handoff duration in seconds. Each row starts its section with `enter`, morphs between successive lyrics and ends with `exit`. A row with one lyric uses both boundary effects. Omit `morph` to apply the entrance and exit to every lyric.

```python
track = Track(
    source=lyrics,
    rows=2,
    section_gap=5.0,
    transitions=TransitionPreset(enter="wave_in", exit="char_drip", morph=0.35),
)
scene.add(track)
```

The track pairs the measured rows within each section. Chapter changes and rests longer than `section_gap` start a new section. Set the gap to zero to disable rest-based splitting. The outgoing lyric holds until the morph starts. The incoming lyric normally settles at its requested preview time. The scheduler delays that preview when necessary, shortens the morph to fit the available time and cuts directly when the singing windows touch. Required singing windows that overlap on the same row produce a layout error.

Inspect `scene.layout()["tracks"][0].get("morphs", [])` for the source and target IDs and the actual window in seconds. A zero-length window identifies a cut. For manually paired glyphs and paths, see [Shapes and morphing](geometry.md).

## Morph vector paths at an explicit time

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
