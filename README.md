# kara-templater v2.0

Compile timed ASS or structured lyrics into standalone libplacebo Hooks.
The Python API composes vocal tracks, vector graphics, and WGSL effects.
The same Rust compiler runs on desktop and in WebAssembly.

From a source checkout with the library installed:

```sh
python -m kara_templater examples/karaoke.ass build/out.hook
mpv --vo=gpu-next --glsl-shader=build/out.hook video.mkv
```

See the [quickstart](docs/getting-started.md) for installation, a Python
template, FFmpeg rendering, and runnable examples. Browse the
[documentation index](docs/README.md) or [中文文档](docs/zh-cn/README.md).
