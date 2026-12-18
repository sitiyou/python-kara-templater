# 快速上手

安装 kara-templater，从带时间轴的歌词编译第一个卡拉 OK Hook，并叠加到视频中预览或压制。

在文档站上，点击「编辑 Python」就能在浏览器中运行示例。试着修改颜色，暂停后逐帧比较。点击「工作台」可放大编辑区，下载代码或导出 Hook。只粘贴可信代码，修改会自动运行。

<!-- live-example id="gradient-outline-wipe" -->

## 安装

使用 Python 3.12 或更高版本。对应平台的预编译 Wheel 已包含桌面库和 WebAssembly 文件，直接安装即可：

```sh
python -m pip install kara-templater
```

从源码安装时，先按[开发环境指南](contributing/setup.md)准备构建工具，再到仓库根目录运行 `python -m pip install .`。

以下示例读取仓库中的 [karaoke.ass](../../examples/karaoke.ass)。通过 wheel 安装后，可将输入路径换成自己的带时间轴的 ASS 文件。

## 编译 Hook

```sh
python -m kara_templater examples/karaoke.ass build/out.hook
```

用 `--help` 查看预设选项，用 `--effect` 加载下文的 Python 模板。如需导出解包后的渲染资源，请使用 `--resources` 并指定输出目录。

在 Python 中，可用 `Document`、`Track` 和 `Scene` 组装模板：

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

doc = Document.load("examples/karaoke.ass")
scene = Scene(width=doc.width, height=doc.height).add(
    Track(source=doc, highlight=WipeHighlight(color=Color.hex("#ff5c8a")))
)
scene.export("build/out.hook")
```

若歌词已在内存中，可用 [`Document.from_lyrics` 和 `LyricSource`](../reference/documents.md)。
[字体参考](../reference/fonts.md)介绍如何选择或注册覆盖正文与注音的字形。

## 编写第一个 Python 模板

将下面的文件保存为 `lead.py`。CLI 读取输入后会调用 `build`，同一个模板可以用于不同歌曲。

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

先用这条最小走字轨核对歌词与节拍。再按[视觉问题速查表](examples/README.md)选择对照，在[同一句上比较光带和点彩](tutorials/lyric-highlights.md)，或试试[扫后退场与换句](guides/effects.md)。

## 在浏览器中预览

在文档站顶部打开「特效画廊」，选择「扫描线与辉光」。在最后一个音节上暂停，试着调整色带宽度。要加载自己的场景，参见[在浏览器中编译](output/hook.md#在浏览器中编译)。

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

从仓库根目录运行下列脚本，结果写入 `build/`。

| 脚本 | 演示内容 |
| --- | --- |
| [stipple.py](../../examples/stipple.py) | `--effect` 单用前沿点彩，直接运行可看插图与扫后剥离 |
| [basic_wipe.py](../../examples/basic_wipe.py) | 扫色、扫描线、发光、双描边、渐变与入退场 |
| [bilingual_tracks.py](../../examples/bilingual_tracks.py) | 共用歌词源、上下分区的两条轨道 |
| [wgsl_material.py](../../examples/wgsl_material.py) | 依据排版结果定位的装饰，使用 WGSL 材质与动作 |
| [vertical_and_extrusion.py](../../examples/vertical_and_extrusion.py) | 竖排歌词、立体标题与采样关键帧 |
| [prepared_preview.py](../../examples/prepared_preview.py) | 预处理一次场景，分时段导出多个 Hook |
| [path_morph.py](../../examples/path_morph.py) | 在独立 Hook 中连续完成圆 → 方形 → 五角星的轮廓变形 |
| [text_morph.py](../../examples/text_morph.py) | 使用思源宋体风格的 Noto Serif CJK SC，逐字变形两组中文 |

## 在两条矢量路径之间变形

用 `PathMorph` 指定轮廓变化的时间区间。起点和终点都可使用内联的
`VectorPath` 或通过 `scene.register_path()` 注册的路径名。

```python
from kara_templater import Scene, PathMorph, Vec2, VectorPath

scene = Scene(width=640, height=360)
scene.add(PathMorph(VectorPath.circle(90), VectorPath.rectangle(180, 180),
                    start=0, end=1.5, position=Vec2(320, 180)))
scene.export("build/morph.hook")
```

使用闭合的填充轮廓。编译器按声明顺序配对子路径，细分对应的三次贝塞尔曲线，
让两端段数相同，并保留各自的起点和绕向。多出的子路径从另一侧的最后一个锚点
展开或收拢。Hook 播放时对对应点插值，几何数据的存储量与时长和帧率无关。

用 `VectorPath.from_text(text, font, size=...)` 提取单一字体排版后的文字轮廓。
逐字变形可以像示例那样显式配对每个字。在变形前后放置 `PathDraw` 即可定格端点。

## 换成自己的计时 ASS

将输入文件替换为自己的歌曲。沿用脚本分辨率，并选用覆盖正文与注音的字体。同一文件包含主唱与和声时，可按样式或演员名拆成不同轨道，见[轨道指南](guides/tracks.md)。先检查最短的起音、最长的持续音和最紧凑的换行，再渲染整曲。
