# 动效对比研究

在同一套包含短音、长音、注音读音与独立和声的歌词样本上，横向对比八种卡拉 OK 动效机制。挑一种契合歌曲气质的运动方式，先观察它在快慢音节上的表现，再决定是否与其他效果叠加。

![八种日语卡拉 OK 动效对比预览](../../examples/assets/lyric-studies.gif)

## 八项研究对照

| 研究名 | 聚焦的技术点 |
| --- | --- |
| `sweep` | 静止字形、走字高亮着色与独立整行淡入淡出 |
| `emphasis` | 随音节时长自适应的缩放脉冲，叠加从上方落入的彩色副本 |
| `scatter` | 带随机种子的旋转飘散退场，在行尾依次错开 |
| `curve` | 延迟入场的弧线字形副本，搭配发光丝带拖尾 |
| `writing` | 隐藏原始字面，仅随走字前沿显形并飘起光尘粒子 |
| `petals` | 唱完后字符与注音飘散离场，花瓣粒子按各自生命周期飘落 |
| `echo` | 主基线保持静止，唱到时持续升起并淡出彩色重影副本 |
| `sparkles` | 亮星粒子紧随走字前沿，在原本可见的歌词上闪烁 |

## 内置规则与自定义曲线

```sh
python -m examples.component_previews pulse-and-drift build/pulse.hook
python -m examples.component_previews exit-scatter-out build/scatter.hook
python -m examples.component_previews sweep-particles build/stars.hook
```

用一个短音和末尾长音作对照。强调起音时用高亮脉冲，散开效果则只在退场加有种子的动作，演唱期间保持稳定。弯曲轨迹可以复用[自定义动画](custom-animation.md)里的波形函数。

## 副本、错峰退场与纯显形高亮

需要边唱边显字时，将唱前填充设为透明，唱后填充设为可见。如果整字要完全隐藏，唱前描边与阴影也要用全透明颜色，例如 `Color.hex("#00000000")`。残影则保留原字的基线，只让半透明的副本运动。[粒子与残影](../guides/particles.md)

## 独立的装饰时钟与文本时钟

![静止弧形光点与歌词按相反方向淡出](../../examples/assets/lyric-ornament.gif)

让歌词从左向右退场，同时让弧线上的光点从右向左依次熄灭。为每个光点创建一个 `PathDraw`，用各自的 `end` 控制熄灭时间。预览末尾的交接，确认最后一个光点能在下一句出现前消失。

## 下一步

- [编写自定义动画](custom-animation.md)
- [粒子、副本与残影](../guides/particles.md)
- [动画与时间控制](../guides/animation.md)
