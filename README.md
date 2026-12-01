# kara-templater v2.0

A single-path, pure-Rust karaoke shader engine with a thin, strongly typed Python API and WebAssembly runtime.

`kara-templater` compiles timed ASS karaoke tracks, declarative vector graphics, and custom WGSL shaders directly into standalone `libplacebo` `.hook` files for `mpv`, FFmpeg, and Vulkan/WebGL renderers—with **zero C++ code** and **zero C font library dependencies** (`libfreetype`, `libharfbuzz`, `libfribidi`, `libfontconfig`).

## Quick start

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

doc = Document.load("examples/karaoke.ass")
scene = Scene(width=doc.width, height=doc.height).add(
    Track(
        source=doc,
        font="sans-serif",
        highlight=WipeHighlight(color=Color.hex("#ff5c8a"), pulse="utopia"),
    )
)
scene.export("build/out.hook")
```

Or via the CLI:

```sh
python -m kara_templater examples/karaoke.ass build/out.hook
```

## Documentation

- [Documentation index](docs/README.md) ([中文文档](docs/zh-cn/README.md))
- [Getting started](docs/getting-started.md)
- [Karaoke effects guide](docs/guides/effects.md)
- [WGSL shaders & custom extensions](docs/guides/wgsl-and-extensions.md)
- [API reference](docs/reference/README.md)
- [Contributing & architecture](docs/contributing/README.md)
