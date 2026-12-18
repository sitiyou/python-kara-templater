# 内置卡拉 OK 特效

分别选择唱前与唱后样式、进退场动作和节奏装饰。在同一起唱短音和长音上比较每次调整。

<!-- live-example id="contour-highlight" -->

## 从走字扫色开始

```python
from dataclasses import replace
from kara_templater import Color, Document, Glow, Scanline, Track, TransitionPreset, WipeHighlight, em

song = Document.load("examples/karaoke.ass")
gold = Color.hex("#ffe09a")
lead = Track(source=song, highlight=WipeHighlight(
    color=gold, feather=em(0.12), scanline=Scanline(width=em(0.16)),
))
```

![四张 libplacebo 裁剪图对比了 36 px 与 48 px 注音上的固定羽化宽度和按字号比例羽化宽度。](../../examples/assets/relative-ruby.png)

相对羽化宽度会跟随字形尺寸。固定像素值可能覆盖大半个小注音，在较大的正文字面上却仍显得锐利。比较时停在相同的扫色进度。

## 在轨道间共享配色

![同一段紫色和声搭配两种主唱配色，分别叠加在浅色与深色画面上。](../../examples/assets/track-themes.png)

```python
harmony = replace(lead, size=36, anchor="top",
                  highlight=WipeHighlight(color=Color.hex("#ccadff")))
```

各段沿用相同的描边和字号层次，和声可改用另一种唱后颜色，合唱时仍能区分。两组配色都要在最亮与最暗的画面上检查。

![暖色高亮扫过白色歌词，每个高亮音节在深色主描边、薰衣草色外描边和紫色辉光中轻盈放大并回落。](../../examples/assets/soft-front-vocal.gif)

## 选择高亮模式

![三行同步预览对比了带脉冲的走字、平稳走字，以及起音时整个音节一起变色的效果。](../../examples/assets/highlight-motion.gif)

| 视觉效果 | 设置 |
| --- | --- |
| 保持唱前样式 | `highlight=None` |
| 起音整字换色 | `SwitchHighlight(color=gold)` |
| 连续扫色 | `WipeHighlight(color=gold)` |
| 起音弹动 | 添加 `pulse="utopia"` 或 `"zoom"` |
| 前沿发光带 | 为走字高亮添加 `scanline=Scanline(...)` |
| 前沿点彩尾迹 | 为走字高亮添加 `wake=StippleWake(...)`（见[自定义特效](effects.md#让粒子从走字前沿或轮廓中出现)） |
| 扫后点彩消散 | 为走字高亮添加 `dissolve=StippleDissolve(...)`（见[自定义特效](effects.md#让粒子从走字前沿或轮廓中出现)） |

扫描线只照亮当前计时单元内的字形，并在起音时与字形的缩放同步开始。注音沿用各自的时间轴。

## 为歌词添加柔和阴影

用 `shadow=Vec2(x, y)` 设置阴影偏移，单位是画布像素。正值向右、向下，负值向左、向上。`shadow_color` 控制阴影的颜色和不透明度。注音的偏移默认是正文的一半，也可以用 `ruby_shadow` 单独设置。

![左侧是硬边偏移阴影，右侧是软边偏移阴影，两侧的正文和注音都保持清晰。](../../examples/assets/soft-lyric-shadow.jpg)

想做出类似 CSS `text-shadow` 的软阴影，可以复制一条歌词轨道，放在原轨道下面。同一轨道的 `blur` 会一起柔化填充、描边和阴影。把副本的填充和描边设为透明，让模糊只作用于底层可见的阴影。上层照常显示清晰的歌词和走字扫色。

```python
from kara_templater import Scene, Vec2

clear = Color.hex("#00000000")
shadow_layer = replace(
    lead,
    layout_role="overlay",
    color=clear, ruby_color=clear,
    outline_color=clear, ruby_outline_color=clear,
    highlight=None,
    shadow=Vec2(3, 6), shadow_color=Color.hex("#00000080"), blur=7,
)
scene = Scene(width=song.width, height=song.height).add(shadow_layer, lead)
scene.export("build/soft-shadow.hook")
```

`layout_role="overlay"` 让两层共用同一个歌词位置。用 `shadow` 调整阴影位置，用 `blur` 调整边缘的柔和程度。

导出[组件预览](../examples/component-coverage.md#字体与字形样式)，查看走字时正文与注音后方的柔和阴影。

```sh
python -m examples.component_previews type-soft-shadow build/soft-shadow-preview.hook
```

## 入场与退场过渡

```python
lead = replace(lead, transitions=TransitionPreset(
    enter="wave_in", exit="scatter_out", exit_duration=0.35, seed=4))
```

Python 的 `Track` 省略 `transitions` 时会在显示边界直接切换。传入 `TransitionPreset()` 后，入场和退场各淡化 0.25 秒。

| 入场（`enter`） | 退场（`exit`） | 视觉效果 |
| --- | --- | --- |
| `none` | `none` | 在显示边界直接切入或切出 |
| `fade` | `fade` | 整行透明度淡入淡出 |
| `slide_in` | `slide_out` | 整行水平滑动配合透明度变化 |
| `four_way_in()` | — | 歌词单元和对应注音从四个方向滑入并渐显 |
| `rise` | `rise` | 整行向上浮动 |
| `char_fade` | `char_fade` | 逐字错开的透明度淡入淡出 |
| `char_drip` | `char_drip` | 绕字符右侧边缘垂直切变 |
| `spin_flip` | `spin_flip` | 绕字符中心缩放与切变翻转 |
| `utopia` | `utopia` | 带过冲的逐字入场。默认 `exit_unit="preset"` 时，横排正文字形会在所属歌词单元唱完后旋缩退场。 |
| `tilt_pop` | — | 带倾斜过冲的逐字入场（仅入场） |
| `tracking_in` | `converge_out` | 字距收拢入场；向歌词行中心汇聚退场 |
| `wave_in` | `scatter_out` | 错开上浮的波浪入场；确定性径向散开退场 |
| `stretch_in` | `stretch_out` | 字符横向拉伸并附带五层淡出描边残影 |
| `glow_in` | `glow_out` | 同步辉光配水平残影与清晰正文层 |
| `write` | `unwrite` | 沿每个字形的轮廓描线再填色，退场时从末字开始逆放 |

使用 `TransitionPreset(enter="write", exit="unwrite", enter_duration=0.8, exit_duration=0.8)`
在开唱前描出歌词，唱完后擦除。`stagger` 控制字形间的错峰幅度。注音默认跟随对应正文。
用 `enter_unit="character"` 或 `exit_unit="character"` 可以让注音独立错峰。
描线的顺序由当前字体或歌词符号的轮廓决定。

用 [PostSweep](effects.md#扫完一个字就让它退场) 让每个字跟随扫色退场。例如 `exit="unwrite", exit_timing=PostSweep(lag=1)` 会按走字顺序逐字擦除，并多保留一个字。

## 计时装饰与粒子

使用 `Track.particles` 在起音处添加星光或花瓣。按字形大小设置 `size`，用 `ParticlePreset.max_particles` 限制每行粒子数。[粒子与残影](particles.md)

## 组合预设与输出

![四种内置预设组合效果](../../examples/assets/karaoke-builtins.gif)

```sh
python -m examples.component_previews scanline-and-glow build/scanline.hook
```

## 下一步

- [特效配方](../tutorials/effect-recipes.md)
- [颜色与材质](materials.md)
- [动画与时间控制](animation.md)
