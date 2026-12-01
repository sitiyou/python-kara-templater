# 快速上手

## 安装

使用 Python 3.12 或更高版本。对应平台的预编译 Wheel 包含桌面库和
WebAssembly 文件。如果从仓库构建，请先按[开发环境搭建](contributing/setup.md)
安装工具链，再到仓库根目录运行：

```sh
python -m pip install .
```

下列命令使用仓库自带的示例文件。制作整曲时，可用自己的带时间轴的 ASS 文件
替换 `examples/karaoke.ass`。

## 编译 Hook

```sh
python -m kara_templater examples/karaoke.ass build/out.hook
```

用 `--help` 查看预设参数，或用 `--effect examples/basic_wipe.py` 加载
Python 模板。模板脚本需要提供 `build(document) -> Scene`。如需导出解包后的
渲染资源，请使用 `--resources` 并指定输出目录。v2.0 使用 ASS 作为歌词输入，
输出为 Hook 或渲染资源。

在 Python 中，可用 `Document`、`Track` 和 `Scene` 组装模板：

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

doc = Document.load("examples/karaoke.ass")
Scene(width=doc.width, height=doc.height).add(
    Track(source=doc, highlight=WipeHighlight(color=Color.hex("#ff5c8a")))
).export("build/out.hook")
```

若歌词已在内存中，可用 [`Document.from_lyrics` 和 `LyricSource`](../reference/documents.md)。
[字体参考](../reference/fonts.md)介绍如何选择或注册覆盖正文与注音的字形。

## 播放或渲染 Hook

```sh
mpv --vo=gpu-next --glsl-shader=build/out.hook video.mkv
```

使用 FFmpeg 渲染时，需要带 `libplacebo` 滤镜的 FFmpeg 和可用的 Vulkan 驱动。
以下命令假定输入视频为恒定 24 fps：

```sh
python -m kara_templater examples/karaoke.ass build/out.hook --fps 24
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk -i video.mkv \
  -vf "format=rgba,hwupload,libplacebo=custom_shader_path=build/out.hook,hwdownload,format=rgba" \
  out.mp4
```

渲染器提供显示时间戳时，Hook 优先使用时间戳。若渲染器只提供帧号，请通过
`--fps` 或 `Scene(fps=...)` 设置实际的恒定帧率。回退帧率默认为 60 fps。

## 运行示例

安装项目后，在仓库根目录运行 `python examples/basic_wipe.py`。以下脚本均将
结果写入 `build/` 目录。

| 脚本 | 演示内容 |
| --- | --- |
| [basic_wipe.py](../../examples/basic_wipe.py) | 扫色、扫描线、发光、双描边、渐变与入退场 |
| [bilingual_tracks.py](../../examples/bilingual_tracks.py) | 共用歌词源、上下分区的两条轨道 |
| [wgsl_material.py](../../examples/wgsl_material.py) | 依据排版结果定位的装饰，使用 WGSL 材质与动作 |
| [vertical_and_extrusion.py](../../examples/vertical_and_extrusion.py) | 竖排歌词、立体标题与采样关键帧 |
| [prepared_preview.py](../../examples/prepared_preview.py) | 预处理一次场景，分时段导出多个 Hook |
