# 卡拉 OK 特效

<!-- live-example id="independent-wipes" -->

## 高亮与着色

`SwitchHighlight` 在音节起点切换填充色，`WipeHighlight` 沿整形后的文字
扫色。`Scanline` 在当前计时单元的起音时绘制色带，并随该单元的字形缩放。
注音沿用自己的计时。`feather` 同时过渡扫色前沿的色彩和不透明度。
若要让唱前字面半透明、唱后字面不透明，把 `Track.color` 的 Alpha 设为小于 255，
并给 `WipeHighlight.color` 指定不透明的颜色。注音和描边的颜色也按此规则过渡。
`front_color` 的 Alpha 控制前沿染色强度，`Scanline.color` 的 Alpha 与
`Scanline.strength` 相乘。
`pulse` 给字形加起音动效，`Track.stroke_flash` 在起音时闪亮描边。
具体参数见[高亮参考](../../reference/tracks.md)。

把 `Track.highlight` 设为 `ContourHighlight(color=Color.hex("#78dbea"))`，让走字前沿在演唱时沿字形轮廓行进。字面上的每个位置随离它最近的轮廓点一起换成已唱色。加上 `scanline=Scanline(color=Color.hex("#fff1c8"), width=em(0.2), softness=em(0.075))`，就能在前沿叠加亮带，宽度和柔边沿轮廓测量。注音的扫色和亮带都按注音自己的计时移动。用 `reading_only=True` 时，亮带在有完整注音的单元走注音，其余单元走正文。

`pulse=ScalePulse(peak=1.1, peak_at=0.35)` 会在字形演唱时间的 35% 处平滑放大到
原尺寸的 110%，并在该段演唱结束时恢复原尺寸。

同行交接空间不足时，`TransitionPreset(fit="exit_first")` 优先留出前句的退场时长，
后句的入场使用剩余时间。

轨道的 `Gradient` 用 0–1 的归一化轴放置色标。`Glow` 和
`SecondaryOutline` 分别添加柔和光晕与第二层描边。若唱后需要另一套着色，
设置轨道的 `after_*` 参数。参见[扫色示例](../../../examples/basic_wipe.py)
与[着色参考](../../reference/paint.md)。

用 `LyricSpan.text` 选中词组，在轨道的 `effects` 中加一个 `LyricEffect`。默认同时选中正文和归属注音。只指定 `sung_outline` 就只改已唱描边，填充渐变和走字继续沿用轨道设置。

```python
word = LyricSpan.text("verse", "茜色")
effects = (
    LyricEffect(word.slice(0, 1), target="body", sung_outline=Color.hex("#FF91A4")),
    LyricEffect(word.with_reading("あかね"), target="ruby", sung_fill=Color.hex("#FF91A4")),
)
```

词组重复时，用 `occurrence=2` 选择第二处。共享注音时，从完整正文词组选取读音。可以在同一选区上叠加材质和动作。`LyricSpan()` 选整轨，`LyricSpan(chapter="coda")` 选指定章节。给默认效果设置 `binding="halo"`，后续规则可用同名绑定及 `mode="replace"` 或 `mode="remove"` 替换或停用选区上的效果。各规则按声明顺序生效。

动作的默认时钟 `syllable` 从各自音节起音开始。`span` 从词组起音开始，`release` 从词组收音开始，`display` 从歌词行实际出现时开始。用 `scene.measure(track, {"word": word})["word"]` 读取轨道排版坐标下的选区边界、正文、注音与各自时钟。字形的 `local_center` 可直接用于局部遮罩。

要在一个词收音前 40 ms 开始切片或移动，给规则设置 `relative_to=word, clock="release", clock_offset=-0.04`。在这个时点之前，仍由原轨道正常绘制该字。

用 `occurrence="all"` 选中所有互不重叠的匹配项。默认会检查选区是否切开字簇或共享注音。希望扩大到完整字簇和注音归属范围时，传入 `boundary="expand"`。用 `hit.readings_for(cell)` 可以取得一个正文字形对应的注音，包括和相邻字共用的注音。

把 `anchor=LyricAnchor(word)` 传给与歌词轨同层的 `Group`，该组就会跟随词组首字。组内坐标以字形中心为原点。要跟随注音或另一个字形，可以指定 `target="ruby"` 或从 0 起算的 `cell`。同一句在多条同层轨道中显示时，用 `LyricAnchor(word, track="harmony")` 按 ID 指定轨道。同一个装饰加上 `detach_at`，便会在指定的场景秒数取位，随后独立运动。出生时的姿态须能在编译时求值，遇到只能在 GPU 上运行的自定义动作会报错。 [可运行示例](../../../examples/phrase_overrides.py)

**从 2.1 迁移。** 原先写在 `SungAccent` 里的颜色现由 `Track.effects` 中的 `LyricEffect` 提供。选好词组与注音后，按需给出 `sung_fill` 和 `sung_outline`。原先的转场字符串 `"four_way_in"` 改为调用公开配方 `four_way_in()`。

### 临时换字和后缀重排

在从左向右的横排歌词轨上，把 `LyricReplacement` 加入 `Track.replacements`。换入的文字采用原字的已唱样式，其余歌词沿用各自的音符时间。

```python
from kara_templater import LyricReplacement, LyricSpan

title = LyricSpan.text("chorus", "Rewriter")
rewrite = LyricReplacement(title, "リライター", at="release", duration=0.6, layout="reflow")
```

词组收音后，片假名显示 0.6 秒。这段时间内，后面的正文、注音和标点一起按实测宽差移动。到时恢复原词和原位。默认的 `layout="slot"` 把新词放进原字宽，后文留在原位。替换为空字符串就能暂时隐藏文字。例如选中 `title.slice(7, 8)`，设 `relative_to=title, offset=-0.3, duration=0.2`，就能在整词开唱前短暂删去末字。同一时段对同一字位重复换字会报错。

用 `reflow_duration` 指定后续文字缓动到新位置的秒数。`motion` 控制新文字自己的入场和退场，`materials` 可绘制新文字的填充、描边或阴影，材质时钟以替换开始为零点。

### 按注音分段调整正文扫色

斜扫时，编译器将字形轮廓投影到扫色方向，让扫线在音符开始时接触首笔，结束时离开末笔。扫光、粒子释放和扫色绑定共用这条前沿。多个字共用一个音节时，倾斜的前沿可能同时扫到相邻两字。

每段注音在自己的计时区间内扫色。多个计时片段共用一次正文扫色时，`pacing="continuous"` 从第一段开始到最后一段结束匀速扫完，`pacing="notes"` 为每个片段分配等长的扫色距离，`pacing="readings"` 按每段的注音字数分配。后两种方式在休止时停住，三种方式均沿用原注音计时。

```text
{\k30}世|せ{\k40}界|か{\k20}#|い
```

「か」唱完时，「界」的 60 厘秒已经过了 40 厘秒，默认扫过三分之二。设为 `"notes"` 或 `"readings"` 时，正文扫到一半。横排中，多个正文字共用一段注音时，`"readings"` 还可以调整扫色经过字形交界处的位置。

要让其他效果跟随扫色时钟，可对横排歌词调用 `Scene.measure(track, spans, sweep="fill")`。正文的 `sweeps` 逐次给出扫色进入字形、到达中心和扫完的绝对秒数 `enter`、`center`、`complete`。时刻取自羽化和字形运动之前的扫色前沿。填色和描边各用独立时钟时，可用 `sweep="outline"` 查询描边。

### 在扫色经过时构造动作

给横排歌词的 `Track.bindings` 添加 `SweepBinding`。下面的例子用已有的歌词源 `song` 和 `WipeHighlight` 实例 `wipe`，在每次扫到正文中心时弹跳。每个字的跳高取排版高度的五分之一。

```python
from kara_templater import Animation, Keyframe, LyricSpan, Motion, SweepBinding, Track

def jump(hit):
    height = hit.target.bounds.height * 0.2
    motion = Motion((Keyframe(0), Keyframe(0.1, y=-height), Keyframe(0.2)))
    return Animation(at=hit.timing.center, motion=motion)

track = Track(song, highlight=wipe, bindings=(SweepBinding(LyricSpan(), jump),))
```

`hit.timing` 提供绝对秒数，关键帧使用相对动作起点的秒数。`hit.selection.display` 是交接排程后的行显示区间。默认查询填充，传入 `channel="outline"` 可改用描边。回调可返回一个 `Animation` 或可迭代的多个动画。返回空元组可跳过当前目标。动画可同时携带 `motion` 和 `material`。

`hit.relative(2)` 取选区内同轮扫光经过的后第二个字，越界返回 `None`。每个音节或局部扫光有自己的范围，重扫另起一轮。要跨音节查询，在 `SweepBinding` 上设置 `scope="line"`，按本行选区内所有经过的进入时刻排序，包含重扫，同刻按阅读顺序。要按阅读顺序对每个可见正文字形只调用一次，使用 `GlyphBinding(span, build)`，通过 `ctx.target.timing` 读取演唱区间。

### 用测量时长控制动画

`hit.timing.duration` 是前沿从进入到扫完当前字的秒数，`hit.timing.window.duration` 是整轮扫光的时长。下面的回调让同一轮里的宽字跳得久一些。

```python
def jump(hit):
    d = hit.timing.duration
    if d == 0:
        return ()
    motion = Motion((Keyframe(0), Keyframe(d * 0.5, y=-12), Keyframe(d)))
    return Animation(at=hit.timing.enter, motion=motion)
```

`hit.target.timing.duration` 取当前字从起音到收音的时长，包含中间的休止。`hit.selection.display.duration * 0.25` 取所在行实际显示时长的四分之一。这些数值也能直接传给 `MaterialClip` 和 `Motion.shader` 的 `duration`。要让不同起点的动作一起结束，取 `hit.selection.display.end - hit.timing.enter`，并检查结果为正。

测得的时间区间 `Interval` 可解包为起止秒数。`interval.at(0.5)` 返回场景中的中点时刻，`interval.shifted(0.1)` 将两端同时推迟 100 毫秒。

在场景序列化或编译时执行回调。先确定字体，显式提供的字体也要传给 `Scene.to_portable(fonts=...)`。更改字体、字号或排版后重新生成场景。`Scene.export_portable()` 保存数值结果和字体，Wasm 编译和 `Scene.prepare()` 后的多次窗口导出都不再调用 Python。

用 `span.body_ink_bounds().center` 将效果放在正文可见字面的中央。该几何范围排除了注音和空白。测量结果的 `timing` 仍对应原先选中的字形。

### 扫到后第二个字时消散

扫到第 3 个字时，第 1 个字开始消散，扫完第 3 个字时刚好消失。整行唱完后，末两字依次消散，各用 200 毫秒。这里用单次扫光，`wipe` 本身不设置消散。见[可运行示例](../../../examples/timed_dissolve.py)。

```python
from kara_templater import StippleDissolve, TransitionPreset

dust = StippleDissolve(lifetime=1.1)
step = 0.2

def disappear(hit):
    ahead = hit.relative(2)
    if ahead is not None:
        return dust.during(ahead.timing.interval)
    return dust.at(hit.line.end + hit.tail_index(2) * step, duration=step)

track = Track(
    song, highlight=wipe, tail=0,
    transitions=TransitionPreset(exit="none"),
    bindings=(SweepBinding(LyricSpan(), disappear, scope="line"),),
)
```

`hit.line.end` 是整行唱完的时刻。即使设置 `tail=0`，末两字也会按指定的时间完成消散。只有一个字时，唱完就开始消散。粒子可以在歌词行消失后继续飘动，记得给场景留足时间。

多个字共用注音时，注音跟随选区里最后开始消散的字。设置 `include_ruby=False` 可以保留注音。遇到重扫，每个字只选一次经过来消散。例如，每次都弹跳，最后一次跳完再消散。

```python
bounce = Motion((Keyframe(0), Keyframe(0.5, y=-12), Keyframe(1)))

def animate(hit):
    if hit.timing.duration <= 0:
        return ()
    jump = bounce.during(hit.timing.interval)
    if hit.timing == hit.target.sweeps[-1]:
        return jump, dust.at(jump.end, duration=0.2)
    return jump
```

动作和材质用 `.at(start)` 保留原有的局部时间。显式指定 `duration` 或调用 `.during(interval)` 时，关键帧从零开始等比缩放时间，着色器动作和材质改用指定的区间。整字消散的默认时长取自 `feather`。`delay` 只用于跟随扫光前沿的消散。

`Animation.end` 返回动画中最晚的明确结束时刻，粒子飘散时间另计。把 `jump.interval.shifted(0.1)` 传给另一个效果，可让它推迟 100 毫秒并保持同样的时长。读取前要给着色器动作指定时长，给材质指定时长或终点。粒子从消散开始时的字形位置释放，之后独立飘动。移动字形时建议用关键帧，编译器无法在释放时采样任意 WGSL 动作。没有扫光时，也可以在 `GlyphBinding` 中返回这些动画。

### 让退场与下一行重叠

想在下一行开唱时让当前行逐字退场，可以用 `relative_line(1)` 读取下一行的选区。两类绑定都按排版顺序，只计算同一轨道内匹配本绑定的行。负数向前查找，越界返回 `None`。

```python
from kara_templater import GlyphBinding

def leave(ctx):
    following = ctx.relative_line(1)
    start = following.line.timing.start if following is not None else ctx.line.end
    return dust.at(start + 0.04 * ctx.index, duration=0.25)

binding = GlyphBinding(LyricSpan(), leave)
```

也可以给指定的短语起名。下面让 `lead` 行的全部字形在 `answer` 行唱「声」的这段时间内消散。

```python
binding = GlyphBinding(
    LyricSpan("lead"),
    lambda ctx: dust.during(ctx.references["reply"].timing),
    references={"reply": LyricSpan.text("answer", "声")},
)
```

每个引用必须在本轨道上恰好匹配一行。`SweepBinding` 用自身的扫光通道测量引用中的字形。读取引用不会给引用的短语添加动画。

运行 `python -m examples.timed_dissolve` 导出两个版本。在 `build/timed_handoff.hook` 中，末两字先上移，下一行开唱时再依次消散。

交接时刻保持不变。绑定的动作、材质或消散有明确结束时刻时，目标字形会保留到那个时刻，其他字形各按自己的时间绘制。重叠多久由你决定。用绑定接管退场时，建议设置 `TransitionPreset(exit="none")`，避免整行淡出提前隐藏字形。组和导出窗口仍会裁剪画面。

## 扫完一个字就让它退场

用 `PostSweep()` 在填充扫完每个字时启动退场。下例多留一个字。唱到「夜空に」时，等「空」扫完，「夜」才开始沿轮廓擦除，整个动作持续 0.6 秒。

```python
from kara_templater import Color, PostSweep, Track, TransitionPreset, WipeHighlight

track = Track(
    lyrics,
    highlight=WipeHighlight(color=Color.hex("#ffcf83")),
    transitions=TransitionPreset(
        exit="unwrite", exit_timing=PostSweep(lag=1), exit_duration=0.6,
    ),
)
```

| 触发时机 | 设置 |
| --- | --- |
| 本字扫完再等 120 毫秒 | `PostSweep(delay=0.12)` |
| 扫到后一字中心 | `PostSweep(lag=1, at="center")` |
| 开始扫第三字时让第一字退场 | `PostSweep(lag=2, at="enter", tail_step=0.2)` |

`lag` 按扫色先后统计可见正文字形，跳过空白。重扫只计最后一轮，独立填充扫色也按实际前沿计时。多个扫色区间重叠时，等待后续字的动作最早在本字扫完时开始。共享注音跟随所属正文中最晚退场的字。

句尾缺少后续字时，从整句收音和最后一次填充扫完两者中较晚的时刻开始，按 `tail_step` 秒为每个末字留一段时间，默认 0.18 秒。`at="enter"`、`"center"`、`"complete"`（默认）分别取这段时间的起点、中点和终点，再加 `delay`。上表最后一例中，末两字分别在收音时和 0.2 秒后开始退场。

`exit_duration` 控制每个字的动作时长，包括 `utopia`。字与字之间的间隔由走字决定。同行交接空间不足时，默认会缩短越过交接点的动作。换成 `fade`、`rise`、`spin_flip`、`stretch_out`、`glow_out` 或 `petal` 可以保留同一节奏。见[扫后效果](../examples/component-coverage.md#扫后效果)。

使用横排 `WipeHighlight` 和默认的 `exit_unit="preset"`。整行的 `scatter_out`、`converge_out` 和自定义 `PhaseMotion` 不支持此计时。需要按笔画逐点剥落时，用 [StippleDissolve](#让粒子从走字前沿或轮廓中出现)。

## 排版与入退场

用 `ruby_font`、`ruby_size`、`ruby_border`、`ruby_bold` 和
`ruby_italic` 单独设置注音样式。用 `vertical=True` 竖排歌词，或用
`right_to_left=True` 从右向左排布。

为轨道添加 `TransitionPreset`，即可设置歌词行的入场和退场动效。例如
`TransitionPreset(enter="char_fade")` 让字符依次淡入，并沿用默认退场。
可用预设见[动作参考](../../reference/motion.md)。

多声部可为每个声部添加一条 `Track`，用 `SourceFilter` 按样式、说话人、
特效字段或章节筛选歌词。需要分区时，为各轨道指定 `region`。场景协调摆位固定的轨道
之间的交接，轨道可以分属不同组。用 `scene.layout().conflicts` 检查调整显示时间后仍重叠的歌词。导出 Hook 时，
未解决的冲突会报错并给出两句歌词的 ID 和冲突时段。参见[双轨示例](../../../examples/bilingual_tracks.py)。

## 让每排歌词依次变形

用 `morph` 指定换句的变形时长，单位为秒。每段里，各排第一句用 `enter` 入场，同排相邻的歌词通过变形交接，最后一句用 `exit` 退场。如果某排只有一句，这句同时使用入场和退场效果。省略 `morph` 时，每句各自入场和退场。

```python
track = Track(
    source=lyrics,
    rows=2,
    transitions=TransitionPreset(enter="wave_in", exit="char_drip", morph=0.35),
)
scene.add(track)
```

用 `TransitionPreset(morph=0.35, morph_matching="shape")` 将相同字形移到下一句，
其余字在原位淡入或淡出。适合重复短语出现在句中不同位置的换句。
加上 `morph_transform_mismatches=True`，其余字也会参与形变。
参见[配对相同字形](geometry.md#配对相同字形)。

用 `TransitionPreset(morph=0.65, morph_style="stipple")` 让上一句的正文和
注音散成粒子，再聚成下一句。把 `Color` 传给 `morph_accent`，可以给一部分
飞行中的粒子着色。颜色的 Alpha 控制着色强度。

把闭合的 `VectorPath` 传给 `morph_particle_shape`，可以自定义粒子轮廓。
路径等比缩放，最长的一边贴合粒子直径。省略该参数时使用圆点。

```python
from kara_templater import TransitionPreset, VectorPath

transitions = TransitionPreset(
    morph=0.65,
    morph_style="stipple",
    morph_particle_shape=VectorPath.star(4, outer_radius=1, inner_radius=0.45),
)
```

轨道默认按实际行号在同一章内配对。设为 `reset_on_chapter=False` 时可以跨章节配对。旧句会保持到变形开始，新句通常在预览起点定形。如果上一句还在唱，排版器会先推迟新句预览；剩余时间不足时缩短变形，两句演唱首尾相接时直接切换。同排两句的必需演唱时间重叠时会报告排版错误。

用 `scene.layout().tracks[0].morphs` 查看每次交接的前后两句 ID 和实际起止秒数。起止相同表示直接切换。跨轨交接不会为变形预留位置，变形可以按编排与其他轨道重叠。手动指定字形或路径的用法见[形状与变形](geometry.md)。

## 让粒子从走字前沿或轮廓中出现

给 `WipeHighlight` 传入 `wake=StippleWake()`，扫光经过字形笔画时就会释放粒子。
尾迹跟随重复音符、局部填充走字和注音计时。设 `include_ruby=False` 可把尾迹限在正文。

给 `WipeHighlight` 传入 `dissolve=StippleDissolve()`，已经扫过的笔画会逐渐剥离成飘散的粒子。
`delay` 是扫光经过后的等待时间，`feather` 是剥离持续时间，`lifetime` 是释放后粒子的寿命，单位均为秒。字形上的每个位置从扫光经过时开始计时。
重复音符会重新开始剥离。给歌词留足显示时间，让剥离能开始。设置 `include_ruby=False` 可保留注音原状。
同一条走字轨道可以同时使用尾迹和消散。

在场景中加入 `StippleVignette`，用粒子绘制插图。按时间顺序提供彼此不重叠的
`StippleMotif`。两组轮廓之间有空档时，前一组会保持到它的 `transition` 开始。
转场在下一组的 `start` 完成，最早可从当前组的 `start` 开始。时长为零时直接切换。
整组粒子的淡入淡出以第一组的 `start` 和最后一组的 `end` 为边界。

```python
from kara_templater import (
    Color, Icon, Scene, StippleDissolve, StippleMotif, StippleVignette,
    StippleWake, Track, Vec2, VectorPath, WipeHighlight, em,
)

palette = (Color.hex("#F6F3EC"), Color.hex("#D97757"), Color.hex("#B5ADA2"))
lead = Track(
    source=lyrics,
    tail=1.2,
    color=Color.hex("#CFC6B8"),
    highlight=WipeHighlight(
        color=Color.hex("#F3AA80"),
        front_color=palette[1],
        feather=em(0.14),
        wake=StippleWake(colors=palette, density=1.0, seed=7),
        dissolve=StippleDissolve(delay=0.40, feather=0.14, colors=palette, lifetime=1.1),
    ),
)
stage = StippleVignette(
    (
        StippleMotif(Icon("star", 160), 0.5, 3.0, transition=0.65, color=palette[0], accent=palette[1]),
        StippleMotif(VectorPath.circle(75), 3.0, 5.5, color=palette[1], accent=palette[2]),
    ),
    position=Vec2(960, 320),
)
scene = Scene(width=1920, height=1080).add(stage).add(lead)
```

三种效果都可通过 `particle_shape` 接收闭合的 `VectorPath`。
[粒子示例](../../../examples/stipple.py) 同时演示了自定义粒子形状、扫光尾迹、扫后消散和插图形变。
也可以用组件预览脚本直接查看每一项效果：

```sh
python -m examples.component_previews stipple-wake build/stipple-wake.hook
python -m examples.component_previews stipple-dissolve build/stipple-dissolve.hook
python -m examples.component_previews stipple-morph build/stipple-morph.hook
python -m examples.component_previews stipple-vignette build/stipple-vignette.hook
```

## 在同一行设置独立扫色

使用 `WipeHighlight` 时，把 `LyricWipe` 加入 `Track.wipes`，给选中的唱句或词组指定独立扫色。起止时间用场景秒。两个声部扫到同一个字时，可以一个扫填充，另一个扫描边。其余文字仍按音节扫色。

```python
from kara_templater import Color, LyricSpan, LyricWipe, Track, WipeHighlight

phrase = LyricSpan(line="line-42")
lead = Track(
    source=lyrics,
    highlight=WipeHighlight(Color.hex("#FF9E3D")),
    wipes=(
        LyricWipe(phrase, 10.0, 12.0, Color.hex("#FF9E3D")),
        LyricWipe(phrase, 10.5, 12.5, Color.hex("#5ECEFF"), target="outline"),
    ),
)
```

辉光跟随填充扫色，二重描边跟随主描边扫色，两层各自保留原来的笔宽和配色。启用 `scanline` 或 `front_color` 后，光效只跟随填充前沿；独立描边不会再生成一道光。整个字的缩放脉冲仍跟随演唱时间。

## 在指定时间变形矢量路径

```python
from kara_templater import PathDraw, Scene, PathMorph, Vec2, VectorPath

scene = Scene(width=640, height=360, end=2.0, fps=60)
midpoint, duration = 1.0, 0.35
start, end = midpoint - duration / 2, midpoint + duration / 2

for x, before, after in [(280, "山", "星"), (360, "河", "海")]:
    position = Vec2(x, 270)
    source = VectorPath.from_text(before, "Noto Serif CJK SC", size=72)
    target = VectorPath.from_text(after, "Noto Serif CJK SC", size=72)
    scene.add(
        PathDraw(source, 0, start, position=position),
        PathMorph(source, target, start, end, position=position, easing="smooth"),
        PathDraw(target, end, 2.0, position=position),
    )

scene.export("build/fast-text-morph.hook")
```

想用自己惯用的播放器观看，
可以用带 `libplacebo` 滤镜的 FFmpeg 和 Vulkan 将这两秒转场导出为 MP4。

```sh
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk \
  -f lavfi -i color=s=640x360:r=60:d=2 \
  -vf 'format=rgba,hwupload,libplacebo=custom_shader_path=build/fast-text-morph.hook:format=rgba,hwdownload,format=rgba' \
  -c:v libx264 -pix_fmt yuv420p build/fast-text-morph.mp4
```

如果你使用 mpv，也可以直接预览 Hook。

```sh
mpv --vo=gpu-next --glsl-shader=build/fast-text-morph.hook 'av://lavfi:color=s=640x360:r=60:d=2'
```
