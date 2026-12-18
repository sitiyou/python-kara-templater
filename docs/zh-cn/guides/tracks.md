# 布置声部轨道

为需要独立排版或着色的声部分配轨道。测量歌词之前，将场景尺寸设为脚本分辨率。

<!-- live-example id="karaoke-rows" -->

## 用 Track 构建场景

每条轨道从输入中选取一组歌词，并分别设置字体、提示和特效。同一组歌词也可以放置两次。省略区域时，文档轨道使用源文档的尺寸。创建场景时沿用 ASS 的脚本分辨率，排版和测量就能使用原来的坐标。

```python
from kara_templater import Document, Scene, Track

song = Document.load("examples/karaoke.ass")
scene = Scene(width=song.width, height=song.height).add(Track(source=song))
```

轨道默认正文字号为 72 脚本像素，注音为 36 脚本像素。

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
print(layout.conflicts)
```

`Scene.layout()` 按绘制顺序测量轨道，也会测量组内的轨道。每条轨道的 `path` 是从场景逐级进入各组的序号，从零开始。摆位固定时，可用 `track.transform.point(position)` 将轨道局部坐标映射到画布；组本身有空间运动或跟随字形时，`transform` 为 `None`。`visible` 记录外层组限定的可见区间，结束为 `None` 表示无上限。自定义画布上的结构化歌词用 `Document.from_lyrics(..., width=w, height=h)` 创建文档。

用 `Track(..., id="harmony")` 为轨道设置重排后仍可引用的 ID。ID 在整个场景内唯一，包含嵌套组。通过 `scene.measure("harmony", {"verse": LyricSpan("line-2")})` 可以按名称测量轨道。同一句歌词被多条轨道复用时，测得唱句的 `ref` 指定其中一个显示实例。

样式名和演员名要与歌曲中的 ASS 事件一致。没有匹配的事件时，对应声部为空。若要用同一份歌词对比两种样式，两个轨道都可以省略筛选器，见[双轨示例](../../../examples/bilingual_tracks.py)。

结构化歌词带有 MIDI 通道时，用 `SourceFilter(midi_channels=(2,))` 可以将通道 2 的唱句放进独立轨道，用 `SourceFilter(exclude_midi_channels=(2,))` 选出其余唱句，其中包括有多个声部的唱句。一个计时片段可以各自携带 `midi_channel` 和 `color_channel`。分轨看整句的 MIDI 通道，着色看计时片段的颜色通道。

## 交错排版与单句摆位

歌词默认按上左、下右交错。设为 `rows=1` 时固定用一行并居中。用 `anchor` 将行组放在区域的顶部、中间或底部，用 `align` 统一横向对齐。`row_step` 固定相邻基线间的步距，单位为画布像素；设为 `row_reference="top"` 时，改为相邻实测歌词框（含注音）顶边的步距。要按同屏歌词的大小留出净空，请省略 `row_step`，改用 `RowFit.clearance`。

默认 `reset_on_chapter=True`，每章从第一行开启新的排版段。设为 `False` 后，跨章与普通换句一样交接；`TrackRow(start_section=True)` 仍会开启新段。两行轨道如果段尾只剩一句，默认放在上行并居中；用 `center_unpaired_last_line=False` 可沿用普通对齐。

奇数句的章节直接接唱下一章时，前章尾句和后章首句可能都落在上行。若两句的必需显示时段重叠，设 `reset_on_chapter=False` 让行位跨章继续交替。长间奏后需要重排行位时，在入唱首句使用 `TrackRow(start_section=True)`。

用 `with_line_placement` 按一个或多个源唱句 ID 指定排版。`TrackRow(row=1)` 指定轨道内的行位。`SoloLine()` 会让唱句在轨道区域内横纵居中，且跳过轨道的行位计数。用 `region`、`anchor` 或 `align` 可以调整这句的位置。

```python
from kara_templater import SoloLine

lead = lead.with_line_placement("line-42", SoloLine())
```

给轨道设置 `row_offsets={1: Vec2(0, -12)}`，可将下行抬高 12 个画布像素。`TrackRow(offset=Vec2(...))` 可在对应行位的偏移上继续微调指定唱句。独立单句沿用自己的区域和锚点。

后续唱句继续沿用原来的行序。共用行位或在画布固定位置相交的歌词，会按进退场所需时长调整 `preview` 和 `tail`，并保留必需的显示时间。如果两句仍需要占用同一固定位置，编译器会报告唱句 ID 和冲突时段。

组有位移、旋转或缩放动画时，轨道仍排自己的各行，但不参与跨轨交接。仅改变透明度时，仍按固定摆位协调。要在固定位置有意叠放，或者把歌词轨放进附着到字形的组，可用 `Track(..., layout_role="overlay")`。

`tail` 指定希望留屏到最后一个音符之后多久。设置 `tail` 后，进退场仍可按可用时间缩短。用 `TransitionPreset(fit="preserve")` 要求保留完整进退场时长。

用 `track.with_line_placement(line_id, TrackRow(start_section=True))` 在指定唱句重启行位交替。例如在同一章的间奏后重新入场。歌词特效和章首导唱继续使用原章节。

用 `row_continuity=RowContinuity()` 让每段第一组歌词同时入场，每行留到本行下一句预读之前，段末仍在各行的歌词一起退场。若末句独占上行，上一句下行会陪它退场；用 `RowContinuity(hold_unpaired_rows=False)` 可让下行按原定时间退场。

用 `RowContinuity(chapters=("verse", "chorus"))` 选择生效的章节。连续性只在各自选中的段内生效。章界和 `TrackRow(start_section=True)` 按上文规则开启新段，段间走普通交接。演唱和独立摆位的歌词保有必需的显示时段。

横排双行轨道可用 `row_fit=RowFit()` 平分较短的一对歌词的横向留白，纵向间距按同时显示的歌词测量。轨道或单句显式指定的横向对齐照常生效。指定固定 `row_step` 时，`RowFit()` 只做左右平衡，不设置 `clearance`。
用 `RowFit(balance=False, clearance=em(0.2))` 可保持默认左右位置，并在同时可见的文字框之间留出正文字号的五分之一。设置 `row_reference="top"` 时，纵向间距从上行包含注音的完整文字框测量。

| 排版字段 | 含义 |
| --- | --- |
| `timing` | 开始和结束演唱的时间，单位为场景秒 |
| `display` | 调整预读和唱后停留后的可见区间 |
| `row` | 行位，从 0 开始编号 |
| `origin` | 歌词行原点在轨道局部坐标系中的位置 |

在[组件索引](../examples/component-coverage.md)可按画廊卡片查找对应的轨道参数。

## 组合特效与挂接图形

添加装饰前，从布局读取每行最终的 `display` 和 `origin`。另一声部缩短换行时间时，装饰仍会跟随实际行位和显示窗口。后添加的装饰绘制在轨道前方。

```python
from kara_templater import PathDraw, Vec2, VectorPath

for line in layout.tracks[0].lines:
    scene.add(PathDraw(VectorPath.circle(5), *line.display, position=line.origin + Vec2(-12, 0)))
```

### 将图形挂接到计时音节

用 `scene.layout(include_syllables=True)` 取得实测音节。音节的 `bounds` 已含歌词行原点，坐标仍在轨道的局部空间内。`timing` 包含音节内的休止，`segments` 保留每个音符各自的起止时间。

```python
measured = Scene(width=w, height=h).add(lead)
for row in measured.layout(include_syllables=True).tracks[0].lines:
    for syllable in row.syllables:
        start, end = syllable.timing
        if start < end:
            position = syllable.bounds.center + Vec2(0, 28)
            measured.add(PathDraw(VectorPath.circle(4), start, end, position=position))
```

## 字符间距与描边避让

查看最宽一行连同描边和注音后的边界。`spacing` 按脚本像素加字距，`lane_gap` 控制同一行换句的时间间隔（秒）。用 `ruby_gap` 调整注音与正文的间距。

`space_width_percent` 按正文字号的百分比设置词间空格，可取 10 到 100，或设为 0 使用字体本身的空格宽度。`min_outline_gap` 以画布像素为单位，设置正文和同组注音中相邻字形的描边间距。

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
