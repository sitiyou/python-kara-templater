# 快速上手

## 构建与安装

在虚拟环境中直接编译安装纯 Rust 核心（`libkara_core.so` / `kara_core.dll` / `libkara_core.dylib`）：

```sh
python -m pip install .
```

本地开发就地编译：

```sh
python setup.py build_ext --inplace
```

工具链要求见 [开发环境配置](contributing/setup.md)。

## 编译第一个 Hook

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

使用 `mpv` 播放：

```sh
mpv --glsl-shader=build/out.hook video.mkv
```

使用 FFmpeg `libplacebo` 合成（`Scene` 默认 `fps=60.0`，开箱即用）：

```sh
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk -i video.mkv \
  -vf "format=rgba,hwupload,libplacebo=custom_shader_path=build/out.hook,hwdownload,format=rgba" \
  out.mp4
```

## 可运行示例

- [basic_wipe.py](../../examples/basic_wipe.py) — 扫色高亮、扫描线、发光、双描边与渐变。
- [bilingual_tracks.py](../../examples/bilingual_tracks.py) — 上下双声部轨道协调排版。
- [wgsl_material.py](../../examples/wgsl_material.py) — 基于 `scene.layout()` 坐标的 WGSL `ShaderPaint` + `ShaderMotion` 装饰。
- [vertical_and_extrusion.py](../../examples/vertical_and_extrusion.py) — 竖排歌词、3D 挤压 `Extrusion`、`DrawGradient` 与 `sample_keyframes`。
- [prepared_preview.py](../../examples/prepared_preview.py) — 使用 `PreparedScene` 一次准备、快速导出多段窗口。
