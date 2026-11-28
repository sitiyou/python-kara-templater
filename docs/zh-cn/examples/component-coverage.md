# 组件预览与画廊搭配

组件卡片展示库提供的效果。对比时尽量沿用同一素材，每次改变一种行为。画廊展示经过渲染检查、能相互配合的效果组合。组件声明来自 `effect_components()`，以脚本分辨率计算几何默认值。

启用实时绑定的实色扫描线可以直接修改 shader 参数。其他表列组件通过场景构建更新。表中需要源码的示例注明了所需的对象、路径、回调或渲染后端。

## 倒数提示的独立选项

`WipeCue` 为图标添加连续或分步扫色。`SignalCue` 让一排图标逐个熄灭。两者共享内置图标和自定义矢量路径，也可以通过 `cue_icon()` 单独取得图标。`CueMarker.placement` 控制这两种倒数的摆放。 [文字与提示](../guides/text-and-cues.md)

| 独立选项 | 控制内容 |
| --- | --- |
| 图标 | 圆圈、星星、花瓣，或调用者提供的矢量路径。 |
| 摆放 | 随正文排版并预留行内空间，或独立摆放。 |
| 倒数动作 | 在两种颜色间扫色，或让图标逐个消失。 |
| 推进方式 | 扫色可连续或分步推进。 |
| 方向 | 决定扫色前沿的移动方向或图标消失的顺序。 |

圆圈、星星和花瓣可以共享一套扫色动画。对比图标时固定动画和摆放。对比扫色和逐个消失时固定图标和时间轴。

## 画廊条目审视

| 预览 | 用途 |
| --- | --- |
| 扫描线与双色辉光 | 画廊搭配。扫描线标出正在移动的走字前沿，辉光在长音中延续颜色过渡。 |
| 走字前沿星光粒子 | 画廊搭配。青色扫色覆盖唱过的文字，短促的星光强调走字位置。 |
| 音节脉冲与漂移退场 | 画廊搭配。轻弹强调起音，渐变延续长音，漂移提示收音。 |
| 行内与独立倒数、同步注音 | 文字与提示指南示例。分别说明摆放和共用音节边界。 |
| WGSL 彩带、局部空间渐变 | 材质指南示例。分别展示自定义着色器，以及颜色怎样跟随移动的对象。 |

## 组件库中可继续拆分的效果

| 类别 | 现有例子 | 可独立选择的项 |
| --- | --- | --- |
| 走字 | `highlight-zoom-pulse-scanline` 把轻弹和扫描线放进同一个预设。 | 扫色、扫描线、字形轻弹、起音触发。前沿染色和辉光也各自对比。 |
| 粒子 | `entry-petal`、`exit-petal`、`decoration-petal` 把花瓣绑定到不同的触发时机。 | 粒子工厂、发射位置、触发时机。`LyricParticles` 已独立提供工厂和发射位置。 |
| 字形与动画 | `typography` 设置字形样式，`LyricRule` 安排轻弹、漂移等动作。 | 基础字形、动作、触发时机。对比动作时固定歌词和时间轴。 |

已经把这些选项搭配好的内置预设见[特效指南](../guides/karaoke-effects.md)。

## 内置预设

| 类别 | 卡片与组件 ID |
| --- | --- |
| 入场 (20) | `entry-none`, `entry-fade`, `entry-slide-in`, `entry-rise`, `entry-char-fade`, `entry-char-drip`, `entry-spin-flip`, `entry-utopia`, `entry-tilt-pop`, `entry-tracking-in`, `entry-wave-in`, `entry-stretch-in`, `entry-glow-in`, `entry-assemble-in`, `entry-sparkle`, `entry-ripple`, `entry-note`, `entry-petal`, `entry-snow`, `entry-snow-solid` |
| 退场 (19) | `exit-none`, `exit-fade`, `exit-slide-out`, `exit-rise`, `exit-char-fade`, `exit-char-drip`, `exit-spin-flip`, `exit-utopia`, `exit-scatter-out`, `exit-converge-out`, `exit-stretch-out`, `exit-glow-out`, `exit-dissolve-out`, `exit-sparkle`, `exit-ripple`, `exit-note`, `exit-petal`, `exit-snow`, `exit-snow-solid` |
| 走字与高亮 (7) | `highlight-none`, `highlight-no-wipe`, `highlight-utopia`, `highlight-scanline`, `highlight-utopia-scanline`, `highlight-zoom-pulse`, `highlight-zoom-pulse-scanline` |
| 节拍装饰 (8) | `decoration-none`, `decoration-twinkle`, `decoration-twinkle-classic`, `decoration-note`, `decoration-ripple`, `decoration-petal`, `decoration-snow`, `decoration-snow-solid` |

## 独立示例

| 卡片 ID | 组件、参数或要求 |
| --- | --- |
| `default-recipe` | `entry-fade`, `exit-fade`, `highlight-utopia`, `decoration-none` |
| `duotone` | `lyric-colors.dual_outline` |
| `stroke-flash` | `stroke-flash` |
| `soft-front` | `soft-front` |
| `bars-cue` | `bars-cue` |
| `volume-cue` | `volume-cue` |
| `signal-cue` | `signal-cue` |
| `wipe-cue`、`cue-wipe-stepped` | `wipe-cue.progress` |
| `cue-icon-circle`、`cue-icon-star`、`cue-icon-petal` | `cue_icon()` 图标路径。可通过 `wipe-cue` 或 `signal-cue` 的 `shape` 选用。 |
| `text-cue` | `text-cue` |
| `fade-in` | `fade-in` |
| `fade-out` | `fade-out` |
| `slide` | `slide` |
| `jump` | `jump` |
| `scale-pulse` | `scale-pulse` |
| `curve-in` | 此卡片沿自定曲线采样缓动。 |
| `drift-out` | `drift-out` |
| `scatter-out` | 此卡片为各字形采样离场路径。内置退场提供径向散开和粒子消散。 |
| `tween` | `tween-scale.scale` 可设终点缩放。示例还指定了终点位置和两段式曲线。 |
| `move-along` | 需指定运动路径及作用对象。 |
| `lyric-highlights` | `lyric-colors` |
| `karaoke-theme` | `lyric-colors` |
| `lyric-gradient` | `lyric-gradient` |
| `linear-gradient` | `lyric-gradient.axis` |
| `glow` | `glow` |
| `secondary-outline` | `outline` |
| `extrusion` | `extrusion` |
| `material-effect` | 需编写 WGSL 并绑定需公开的可调参数。 |
| `shader-paint` | 需编写 GLSL 和相应参数。 |
| `sparkle` | `sparkle` |
| `petal` | `petal` |
| `ribbon` | 需绘制缎带路径并定义定时发射工厂。 |
| `lyric-echo` | `echo` |
| `echoes` | 需提供要复制的对象和时钟。 |
| `ruby` | `ruby-layout` |
| `karaoke-rows` | `karaoke-rows` |
| `vector-guide` | 需给出字符与矢量路径的对应关系。 |
| `rectangle-clip` | 此例在场景坐标中定义裁剪与关键帧。 |
| `trail-path` | 需绘制路径并指定尾迹长度。 |
| `write-path` | 需定义图形的笔画与笔顺。 |
| `morph-path` | 需提供可插值的起止路径。 |
| `timeline` | 需编排时间锚点和动画区间。 |
| `shader-motion` | 需成对编写 shader 和 Python 求值函数。 |
| `transform` | 此例使用自定义变换回调。 |
| `state-function` | 需编写状态回调，并声明它能修改哪些属性。 |
| `follow-object` | 需指定场景中的参照对象。 |
| `object-group` | 需编排场景分组及其子对象。 |
| `rectangle-function` | 此例用自定义函数控制移动矩形。 |
| `path-function` | 此例用自定义函数生成变化的路径。 |
| `vector-clip` | 此例使用标准 ASS 的矢量裁剪。 |
| `type-family` | `typography.fontname` |
| `type-size` | `typography.fontsize` |
| `type-bold` | `typography.bold` |
| `type-italic` | `typography.italic` |
| `type-spacing` | `typography.spacing` |
| `type-scale` | `typography.scale_x`, `typography.scale_y` |
| `type-border` | `typography.outline` |
| `type-blur` | `glyph-blur.blur` |
| `type-shadow` | `offset-shadow.x`, `offset-shadow.y` |
| `sweep-color` | `highlight-scanline.scanline_color`（可实时绑定） |
| `sweep-brighten` | `band-brighten` |
| `sweep-follow-before` | `band-follow-before` |
| `sweep-follow-after` | `band-follow-after` |
| `sweep-width` | `highlight-scanline.scanline_width`（可实时绑定） |
| `sweep-softness` | `highlight-scanline.scanline_softness`（可实时绑定） |
| `sweep-strength` | `highlight-scanline.scanline_strength`（可实时绑定） |
| `sweep-gradient` | `band-gradient` |
| `sweep-feather` | `soft-front.hook_feather` |
| `sweep-front-tint` | `soft-front.front_color` |
| `sweep-angle` | `highlight-scanline.sweep_angle` |
| `sweep-reverse` | `highlight-scanline.reverse_wipe` |
| `sweep-ruby` | `highlight-scanline.ruby_scanline` |
