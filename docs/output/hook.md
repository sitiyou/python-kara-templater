# Play and render a Hook

Export a scene as a standalone libplacebo shader hook to preview live in mpv or burn directly into video with FFmpeg. The hook bundles glyph coverage, gradients, clips, and animation parameters so the rendering machine needs neither Python nor your fonts.

For desktop overlays, `scene.export("song.hook", overlay=True)` includes conservative drawing bounds when the scene occupies part of the canvas. Supporting hosts can render that rectangle at native resolution. Ordinary players still render the entire canvas.

## Export and render with FFmpeg

![Shader gradient and eased motion](../examples/assets/gpu-gradient.gif)

Authoring requires Python and the chosen fonts. The machine that plays or encodes the Hook only needs mpv or FFmpeg with `libplacebo` and a working Vulkan device.

For a `Track`-based lyric scene, call `scene.export("song.hook")`. The self-contained example below builds a raw `Scene` with a vertical gradient and also saves a plain ASS fallback:

```python
from kara_templater import (
    Color, ColorRamp, ColorStop, Document, Lifetime, Line,
    LinearGradient, Scene, TextObject, Vec2, VisualState,
)

fallback = Document.create(width=640, height=360)
fallback.records.append(Line(
    text=r"{\an7\pos(100,140)\fs56}Sing in color", end_time=3000,
))
scene = Scene(fallback).add(TextObject(
    id="lyric", text="Sing in color", font_size=56, lifetime=Lifetime(0, 3),
    state=VisualState(position=Vec2(100, 140), border=2),
    material=LinearGradient(axis="y", space="local", fill=ColorRamp((
        ColorStop(5, Color.hex("#60E8FF")),
        ColorStop(65, Color.hex("#F075CB")),
    ))),
))
fallback.save("song.ass")
scene.export("song.hook")
```

See the full [gradient example](../../examples/gpu_gradient.py) for an animated version. To burn `song.hook` onto an opaque SDR video with a matching aspect ratio starting at song time zero:

```sh
ffmpeg -init_hw_device vulkan=vk -i video.mp4 \
  -vf 'fps=60,libplacebo=custom_shader_path=song.hook' \
  -c:v libx264 -pix_fmt yuv420p -c:a copy output.mp4
```

> [!WARNING]
> Use the Hook as the only subtitle layer. Loading the fallback `.ass` on top draws the lyrics twice. Copying audio with `-c:a copy` requires a compatible output container; otherwise re-encode with `-c:a aac`.

## Play and seek in mpv

Load the Hook directly in mpv while editing your template:

```sh
mpv --vo=gpu-next --gpu-api=vulkan --sub-auto=no --glsl-shader=song.hook video.mp4
```

mpv supplies each video frame's presentation timestamp (`PTS`) in seconds. A continuous Hook evaluates the scene at that timestamp, including on a backward seek. A frame-based Hook selects the corresponding frame on its export grid. The player determines which timestamps it presents.

When a paused seek lands between two video frames, mpv can display the following frame. Its reported playback position may still be the requested time. For a frame-for-frame comparison, seek to a source frame’s PTS and compare the scene at that PTS.

Open the original video on the same timeline as the lyrics. An interval Hook exported for 36–44 seconds draws only during 36–44 seconds of that video. For hosts that leave `PTS` unset, `export(fps=...)` converts sequential frame numbers to seconds. Align the first input frame to the exported `start`.

## Export a time interval

Export a slice of a song to preview a chorus quickly or to split a very large scene into smaller files:

```python
scene.export("chorus.hook", fps=60, start=36, duration=8)
```

With FFmpeg's sequential frame counter, seek the input video to the same `start` time and match the exported `fps`:

```sh
ffmpeg -init_hw_device vulkan=vk -ss 36 -i video.mp4 -t 8 \
  -vf 'fps=60,libplacebo=custom_shader_path=chorus.hook' \
  -c:v libx264 -pix_fmt yuv420p -c:a aac chorus.mp4
```

`start` and `duration` are song seconds. The window includes its start and ends at `start + duration`, or at the end of the scene if duration is omitted.

## Continuous-time export

The default export evaluates the scene at the presentation timestamp supplied by the host, in absolute song seconds. Export accepts any nonnegative start time within the supported clock range. The same resources can be drawn at 60 Hz, 120 Hz, or at a seek target between video frames.

```python
scene.export("chorus-timed.hook", start=36.003, duration=8)
scene.export_resources("chorus-resources", start=36.003, duration=8)
scene.preview("chorus.html", start=36.003, duration=8)
```

For FFmpeg hosts that supply only sequential frame counts, set `fps` to the constant rate of the input at the filter and align its first frame to the requested start. That rate converts the frame count into seconds. The animation curves and lifetime transitions are evaluated on the resulting timestamps.

A continuous resource folder contains the WebGL scene shader, the mask and draw-data textures, and a Vulkan GLSL vertex shader and fragment wrapper. Its manifest gives the half-open interval and the Vulkan layout version. All wrappers share the same draw records and shader logic. Boundaries use float32 song seconds. If distinct authored values round to one GPU timestamp, they take effect at that timestamp in authored order.

Portable combinations of built-in motions, GLSL motion and Naga-translated WGSL materials can run on the GPU. With export() and export_resources(), opaque Python affine, opacity and drawing rectangle callbacks are sampled locally at fps. For Python callbacks, `scene.prepare_live_hook().export_frame(directory, time=seconds)` evaluates one instant in the producer process and returns shader resources for that instant. Reuse the prepared hook across queries and give each result a fresh directory. The producer shares raster coverage across those queries. Path deformation and normal rectangle clips on drawings and groups use their original callbacks. Send the same time to the shader. Delivery time for these queries includes any new masks and the updated resource upload.

## Supported effects and limits

The Hook shader draws text and static paths in layer order with affine transforms, opacity, normal rectangle clips, fill and outline `LinearGradient` ramps (up to 16 stops), feathered wipes, soft scanlines, blended glows, 3D `Extrusion`, custom `ShaderMotion`, and WGSL `MaterialEffect`. See [Colour and materials](../guides/materials.md), [Animation and timing](../guides/animation.md), and [Shapes, clips and masks](../guides/geometry.md) to author those effects.

How the Hook handles common karaoke features:

- **Wipes and color bands** share glyph coverage across adjacent draws with matching geometry and motion. In a soft scanline, an opaque centre can require its own border mask. The translucent strips on either side still share one coverage pass per side.
- **Animations and easings**: static draws persist until changed. Linear rectangle keyframes interpolate on the GPU. Isolated `FadeIn`, `FadeOut`, `ScalePulse`, `Slide`, `Jump`, single-easing `DriftOut`, and `Tween` over `position`, `scale`, or `opacity` export directly with `linear_rate`, `smooth_rate`, `smoother_rate`, `ease_in`, `ease_out`, `ease_in_out`, or a `ProgressCurve` (including `ProgressCurve.cubic_bezier(0.17, 0.17, 0, 1).at` with control values in 0..1).
- **Outlines and fades**: fixed outlines stay in script pixels while scaling unless you set `scale_border=True`. Fading outlined text switches masks automatically so the border does not bleed through the face.
- **Group clips**: normal screen-space `RectangleClip` masks on an `ObjectGroup` (static or `RectangleKeyframes` on the group's clock) intersect every child clip, including lyric color layers and extrusion sides.


The Hook exporter rejects `AssDialogue` records, vector clips, inverse clips, group-local clips, deformed paths (`PathObject.deform`), reference-dependent transforms and unsupported animation channels or combinations. Each failure raises `SceneCompileError` with the object ID and timestamp.

To keep playback smooth, Hook export enforces hard resource limits:

| Limit | Maximum | If exceeded |
| --- | --- | --- |
| Opaque Python callback samples | 250,000 per window and callback | Shorten the window or supply a portable motion. |
| Continuous interval | `0 ≤ start < end ≤ 10,000,000` seconds | Choose endpoints that remain distinct after rounding to float32. |
| Gradient stops | `16` per ramp | Reduce stops on fill or outline. |
| Single coverage mask width | `2,048` px | Split or reduce object size. |
| Coverage atlas (`KARAMASK`) | `2,048 × 8,192` px | Export a shorter interval. |
| Data texture (`KARADATA`) | `2,048 × 8,192` `rgba32f` (67,108,864 floats, texel-aligned above 2²⁴) | Export a shorter interval. |
| Candidate planes per 64 × 64 px tile | `1,024` | Reuse masks or tighten motion bounds. |
| Per-frame pixel checks | `128 × min(scene area, 1920 × 1080)` | Reduce overlapping planes or split effects. |
| File size (`max_bytes`) | Optional positive integer | Checked before replacing the destination file. |

> [!TIP]
> Continuous export includes the draw in every tile when it cannot bound the motion between timestamps. Such motions can increase the candidate count, so check their rendering cost on the target GPU.

Because `.hook` files store textures as hexadecimal text, long or complex songs can produce large files. Compress `.hook` files for transfer and extract them before rendering.

## Repeated window exports

For a local browser player, call [`scene.preview()`](README.md#preview-live-in-a-browser). Custom preview hosts that scrub across a song can prepare the scene once and export multiple time windows without re-measuring glyphs:

```python
prepared = scene.prepare_hook()
defaults = prepared.material_inputs()
prepared.export_resources("preview-window", start=36.003, duration=8)
```

`prepared.material_inputs()` lists every named `PaintInput` default across the whole scene, including inputs that first appear later in the song. `prepared.export_resources` writes binary `.bin` textures, `textures.json`, and `scene.frag` to a new directory while reusing the resolved hierarchy and glyph cache across requests, including backward seeks. Preview hosts can update `PaintInput` uniforms declared in `textures.json` without re-exporting.

Create a new `PreparedHook` whenever you modify the `Scene`.

## Next steps

- [Preview and export](README.md)
- [Colour and materials](../guides/materials.md)
- [Animation and timing](../guides/animation.md)
- [Troubleshooting](troubleshooting.md)
