# Getting started

Install kara-templater, compile your first karaoke Hook from timed lyrics, and preview or render it over video.

On the documentation site, select **Edit Python** to run the example in your browser. Change a colour and pause to compare frames. Select **Playground** to expand the editor, save the script or export a Hook. Only paste trusted code. Edits run automatically.

<!-- live-example id="gradient-outline-wipe" -->

## Install

Use Python 3.12 or later. Install a prebuilt wheel for your platform, which includes both the desktop library and WebAssembly assets:

```sh
python -m pip install kara-templater
```

For a source build, install the [build prerequisites](contributing/setup.md) and run `python -m pip install .` from the repository root.

The examples use [karaoke.ass](../examples/karaoke.ass) in the checkout. With an installed wheel, substitute the path to your own timed ASS file.

## Compile a Hook

```sh
python -m kara_templater examples/karaoke.ass build/out.hook
```

Use `--help` for preset options or `--effect` to load the Python template below. Use `--resources` with an output directory to export unpacked renderer resources.

The equivalent building blocks in Python are `Document`, `Track`, and `Scene`:

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

doc = Document.load("examples/karaoke.ass")
scene = Scene(width=doc.width, height=doc.height).add(
    Track(source=doc, highlight=WipeHighlight(color=Color.hex("#ff5c8a")))
)
scene.export("build/out.hook")
```

For in-memory lyrics, use [`Document.from_lyrics` and `LyricSource`](reference/documents.md).
See the [fonts reference](reference/fonts.md) for choosing or registering faces
that cover both the lyric and ruby scripts.

## Write your first Python template

Save this file as `lead.py`. The CLI reads the timed input and calls `build` so the template can be used on another song.

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

def build(document: Document) -> Scene:
    lead = Track(source=document, font="Noto Sans CJK JP",
                 highlight=WipeHighlight(color=Color.hex("#ffe09a")))
    return Scene(width=document.width, height=document.height).add(lead)
```

```sh
python -m kara_templater examples/multi_reading.ass build/lead.hook --effect lead.py
```

Check the words and timing with this minimal wipe. Use the [visual index](examples/README.md) to pick a comparison. Try [a band and dust on the same phrase](tutorials/lyric-highlights.md) or explore [post-sweep exits and line handoffs](guides/effects.md).

## Preview in your browser

Open the effect gallery from the site header and choose Scanline and glow. Pause on the final syllable and try changing the band width. To load your own scene, follow [Compile in a browser](output/hook.md#compile-in-a-browser).

## Play or render a Hook

```sh
mpv --vo=gpu-next --glsl-shader=build/out.hook video.mkv
```

For FFmpeg, use a build with the `libplacebo` filter and a working Vulkan driver.
This example assumes the input video has a constant rate of 24 fps:

```sh
python -m kara_templater examples/karaoke.ass build/out.hook --fps 24
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk -i video.mkv \
  -vf "format=rgba,hwupload,libplacebo=custom_shader_path=build/out.hook,hwdownload,format=rgba" \
  out.mp4
```

Hooks use presentation timestamps when the renderer supplies them. For a
renderer that supplies only frame numbers, set `--fps` or `Scene(fps=...)`
to the actual constant frame rate. The fallback defaults to 60 fps.

## Run the examples

Run these scripts from the checkout root. Each writes under `build/`.

| Script | Demonstrates |
| --- | --- |
| [stipple.py](../examples/stipple.py) | Sweep-front dust with `--effect`, plus illustrations and peeling ink when run directly |
| [basic_wipe.py](../examples/basic_wipe.py) | Sweep, scanline, glow, double outline, gradient, and transitions |
| [bilingual_tracks.py](../examples/bilingual_tracks.py) | Two tracks sharing one lyric source in top and bottom regions |
| [wgsl_material.py](../examples/wgsl_material.py) | Layout-driven ornaments with WGSL paint and motion |
| [vertical_and_extrusion.py](../examples/vertical_and_extrusion.py) | Vertical lyrics, an extruded title, and sampled keyframes |
| [prepared_preview.py](../examples/prepared_preview.py) | Export multiple Hook windows from a single prepared scene |
| [path_morph.py](../examples/path_morph.py) | Continuous circle → square → star morph in a standalone Hook |
| [text_morph.py](../examples/text_morph.py) | Morph the individual glyphs of two Chinese phrases using Noto Serif CJK SC |

## Morph two vector paths

Add a `PathMorph` for the interval during which the outline changes. Its endpoints
can be inline `VectorPath` objects or names registered with `scene.register_path()`.

```python
from kara_templater import Scene, PathMorph, Vec2, VectorPath

scene = Scene(width=640, height=360)
scene.add(PathMorph(VectorPath.circle(90), VectorPath.rectangle(180, 180),
                    start=0, end=1.5, position=Vec2(320, 180)))
scene.export("build/morph.hook")
```

Use closed, filled contours. The compiler pairs subpaths in declaration order
and subdivides corresponding cubic curves to a common segment count. It keeps
the original first anchors and winding. Additional subpaths grow from or shrink
to the last anchor on the shorter side. The Hook interpolates corresponding
points at playback time. Geometry storage is independent of duration and frame rate.

Use `VectorPath.from_text(text, font, size=...)` to shape a run with a single
font. For a character-by-character morph, pair each glyph explicitly, as in
the text example. A `PathDraw` before or after the morph holds an endpoint.

## Use your own timed ASS file

Replace the input path with your timed song. Keep the script resolution and use a font that covers the body and readings. If lead and harmony share the file, separate them by ASS style or actor in the [track guide](guides/tracks.md). Check the shortest pickup, longest held note and fastest row handoff before rendering the full song.
