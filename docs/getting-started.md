# Getting started

## Build and install

Build the pure-Rust native library (`libkara_core.so` / `kara_core.dll` / `libkara_core.dylib`) into your environment:

```sh
python -m pip install .
```

For editable development builds:

```sh
python setup.py build_ext --inplace
```

See [development setup](contributing/setup.md) for Rust toolchain prerequisites.

## Compile your first Hook

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

doc = Document.load("examples/karaoke.ass")
Scene(width=doc.width, height=doc.height).add(
    Track(
        source=doc,
        font="sans-serif",
        highlight=WipeHighlight(color=Color.hex("#ff5c8a")),
    )
).export("build/out.hook")
```

Play the generated Hook in `mpv`:

```sh
mpv --glsl-shader=build/out.hook video.mkv
```

Or composite it with FFmpeg `libplacebo` (works out of the box thanks to `Scene`'s default `fps=60.0`):

```sh
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk -i video.mkv \
  -vf "format=rgba,hwupload,libplacebo=custom_shader_path=build/out.hook,hwdownload,format=rgba" \
  out.mp4
```

## Runnable examples

- [basic_wipe.py](../examples/basic_wipe.py) — wipe highlight, scanline, glow, double outline, and gradient.
- [bilingual_tracks.py](../examples/bilingual_tracks.py) — two coordinated vocal tracks in top/bottom regions.
- [wgsl_material.py](../examples/wgsl_material.py) — layout-driven ornaments using custom WGSL `ShaderPaint` + `ShaderMotion`.
- [vertical_and_extrusion.py](../examples/vertical_and_extrusion.py) — vertical track, 3D `Extrusion`, `DrawGradient`, and `sample_keyframes`.
- [prepared_preview.py](../examples/prepared_preview.py) — snapshot once with `PreparedScene` and export multiple time windows.
