# 动效对比研究

下方的历史动图用同一套歌词对照八种动效，涵盖短音、长音、注音与独立和声。挑一种契合歌曲气质的运动方式，先观察它在快慢音节上的表现，再决定是否与其他效果叠加。

![八种日语卡拉 OK 动效对比预览](../../examples/assets/lyric-studies.gif)

<!-- live-example id="decoration-twinkle" -->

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
| `sparkles` | 星光在可见文字上闪烁，看起来沿走字方向移动 |

## 对照起音星光与前沿点彩

下面用当前组件近似演示动图里的脉冲、散开和闪光，另加前沿点彩作对照。各组件自带示范歌词，这些命令无法逐帧复现历史 GIF。

`decoration-twinkle` 用 `ParticlePreset("twinkle")` 在音符起音时发射星点。长音可能一次发射更多星点。`stipple-wake` 用 `StippleWake` 在扫色前沿经过笔画时扬粉。长音中段留意新粉粒从哪里冒出来。

```sh
python -m examples.component_previews highlight-utopia build/pulse.hook
python -m examples.component_previews exit-scatter-out build/scatter.hook
python -m examples.component_previews decoration-twinkle build/stars.hook
python -m examples.component_previews stipple-wake build/wake.hook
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
