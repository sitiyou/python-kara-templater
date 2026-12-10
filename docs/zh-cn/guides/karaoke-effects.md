# 内置卡拉 OK 特效

分别选择唱前与唱后样式、进退场动作和节奏装饰。在同一起唱短音和长音上比较每次调整。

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

扫描线只照亮当前计时单元内的字形，并在起音时与字形的缩放同步开始。注音沿用各自的时间轴。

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
