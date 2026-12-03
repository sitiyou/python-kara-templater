# 布置声部轨道

为需要独立排版或着色的声部分配轨道。测量歌词之前，将场景尺寸设为脚本分辨率。

## 用 Track 构建场景

每条轨道从输入中选取一组歌词，并分别设置字体、提示和特效。同一组歌词也可以放置两次。省略区域时，文档轨道使用源文档的尺寸。创建场景时沿用 ASS 的脚本分辨率，排版和测量就能使用原来的坐标。

```python
from kara_templater import Document, Scene, Track

song = Document.load("examples/karaoke.ass")
scene = Scene(width=song.width, height=song.height).add(Track(source=song))
```

用 `row_policy="strict"` 让歌词逐行轮换。用 `row_gap` 指定行起点之间的画布像素距离，`row_alignment` 控制左对齐、居中、右对齐或左右交替，对应 `"left"`、`"center"`、`"right"` 和 `"alternating"`。用 `ruby_gap` 调整注音与正文的间距。 每行可通过 `row_offsets` 单独设置画布像素平移，值按行序给出。 连续轮换的行可通过 `bottom_align_rows=True` 从区域底端按行高对齐。

主唱和和声均沿用轨道默认字号，正文 72 脚本像素，注音 36 脚本像素。

## 分离多个声部轨道

```python
from kara_templater import Document, Rect, Scene, SourceFilter, Track

song = Document.load("examples/karaoke.ass")
w, h = song.width, song.height
lead = Track(source=song, select=SourceFilter(styles=("Default",)),
             region=Rect(0, h * 0.55, w, h * 0.45), rows=2)
harmony = Track(source=song, select=SourceFilter(actors=("Harmony",)),
                region=Rect(0, 0, w, h * 0.35), anchor="top")
scene = Scene(width=w, height=h).add(lead, harmony)
layout = scene.layout()
print(layout["conflicts"])
```

`Scene.layout()` 测量直接加入场景的 `Track` 对象。在自定义尺寸的画布上测量结构化歌词时，用 `Document.from_lyrics(..., width=w, height=h)` 指定文档尺寸，让测量和导出使用相同的坐标系。

样式名和演员名要与歌曲中的 ASS 事件一致。没有匹配的事件时，对应声部为空。若要用同一份歌词对比两种样式，两个轨道都可以省略筛选器，见[双轨示例](../../../examples/bilingual_tracks.py)。

## 行预设与分页时机

横排默认使用两行轮换显示。指定 `rows=1` 可固定为单行；用 `anchor` 将行组放在区域的顶部、中间或底部。`preview` 指定期望的预读秒数，下一句需要相同空间时，布局会收短可选的预读和留屏。

### 固定行位和自定义布局

要让主唱在二重唱时一直待在下方，可以给它单独划出一个区域，并设置一行。在同一区域交替显示则设置两行。各轨道分别轮换行位。若交接看起来突兀，可以对照实际显示区间和必须保留的演唱区间。默认会请求五秒预读时间，两句间隔较短时，下一句能预先显示的时间也会缩短。

| 排版字段 | 含义 |
| --- | --- |
| `timing` | 开始和结束演唱的时间，单位为场景秒 |
| `display` | 调整预读和唱后停留后的可见区间 |
| `row`、`page` | 这一句所在的行位和页 |
| `position` | 歌词行原点在画布上的坐标 |

在[组件索引](../examples/component-coverage.md)可按画廊卡片查找对应的轨道参数。

## 组合特效与挂接图形

添加装饰前，从布局读取每行最终的 `display` 和 `position`。另一声部缩短换行时间时，装饰仍会跟随实际行位和显示窗口。后添加的装饰绘制在轨道前方。

```python
from kara_templater import PathDraw, Vec2, VectorPath

for line in layout["tracks"][0]["lines"]:
    x, y = line["position"]
    scene.add(PathDraw(VectorPath.circle(5), *line["display"], position=Vec2(x - 12, y)))
```

### 将图形挂接到计时音节

设置 `include_targets=True` 取得实测音节位置。音节使用行内坐标，加一次行原点即可放到画布上。`syllable` 的时段从首段起点延伸到末段终点，包含中间的休止。需要逐段计时时，读取 `segment` 目标，通过其 `nodeId` 找到所属音节。

```python
from dataclasses import replace

measured = Scene(width=w, height=h).add(replace(lead, include_targets=True))
for row in measured.layout()["tracks"][0]["lines"]:
    rx, ry = row["position"]
    for target in row["targets"]["targets"]:
        if target["role"] == "syllable":
            x, y = target["position"]
            for start, end in target["timing"]:
                if start < end:
                    measured.add(PathDraw(VectorPath.circle(4), start, end,
                                          position=Vec2(rx + x, ry + y + 28)))
```

## 字符间距与描边避让

查看最宽一行连同描边和注音后的边界。`spacing` 按脚本像素加字距，`lane_gap` 控制同一行换句的时间间隔（秒）。两个声部在必须演唱的时间内冲突时，请为它们划分不同区域并重新测量。

## 竖排日语歌词

竖排日语使用 `vertical=True`。核对最长一列的高度，并检查注音和下一列之间的间距。[竖排示例](../../../examples/vertical_and_extrusion.py) 将竖排轨道与独立标题、图形组合。

## 渲染一段短预览

将上一句的末音和下一句的起音放进同一窗口检查。比较多个片段时，只需预编译一次场景，再逐段导出。[分段预览示例](../../../examples/prepared_preview.py)会为每个区间写出一个 Hook。

```python
from pathlib import Path

out = Path("build/handoff.hook")
out.parent.mkdir(parents=True, exist_ok=True)
with scene.prepare() as prepared:
    out.write_bytes(prepared.export_hook(start=0.75, end=1.75))
```

## 下一步

- [设计整曲歌词布局](../tutorials/karaoke-design.md)
- [选择与注册字体](fonts.md)
- [播放与渲染 Hook](../output/hook.md)
