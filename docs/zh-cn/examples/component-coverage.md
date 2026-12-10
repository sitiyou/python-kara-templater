# 组件预览与画廊搭配

打开组件预览可以查看单项效果。画廊收录可直接改用的常用特效组合示例。下表列出每个组件对应的参数与类型。

## 对比单个组件

```sh
python -m examples.component_previews entry-wave-in build/wave.hook
```

保持文字不变再切换入场或退场。比较带宽和柔度时停在同一走字位置，比较注音时选同一个音节。[组件清单](../../../docs/examples/components.toml) 列出了预览脚本可接受的 ID。

下表既有 `enter="wave_in"` 等 Python 参数，也有 `layout.track.transitions.entry` 等便携场景字段。[JavaScript 示例](../output/hook.md#在-javascript-中调整轨道)演示了这些字段在轨道中的位置。

## 入场

| 卡片 | 参数或类型 |
| --- | --- |
| 直接切换 | [`enter="none"`](../../reference/motion.md#transitionpreset) |
| 整行淡入淡出 | [`enter="fade"`](../../reference/motion.md#transitionpreset) |
| 上移 | [`enter="rise"`](../../reference/motion.md#transitionpreset) |
| 滑入 | [`enter="slide_in"`](../../reference/motion.md#transitionpreset) |
| 四向滑入 | [`enter=four_way_in()`](../../reference/motion.md#transitionpreset) |
| 波浪入场 | [`enter="wave_in"`](../../reference/motion.md#transitionpreset) |
| 字距收拢 | [`enter="tracking_in"`](../../reference/motion.md#transitionpreset) |
| 拉伸入场 | [`enter="stretch_in"`](../../reference/motion.md#transitionpreset) |
| 辉光入场 | [`enter="glow_in"`](../../reference/motion.md#transitionpreset) |
| Utopia | [`enter="utopia"`](../../reference/motion.md#transitionpreset) |
| 逐字淡入淡出 | [`enter="char_fade"`](../../reference/motion.md#transitionpreset) |
| 逐字倾斜 | [`enter="char_drip"`](../../reference/motion.md#transitionpreset) |
| 倾斜弹入 | [`enter="tilt_pop"`](../../reference/motion.md#transitionpreset) |
| 旋转翻转 | [`enter="spin_flip"`](../../reference/motion.md#transitionpreset) |
| 粒子聚合 | [`layout.track.transitions.entry = assemble_in`](../../reference/tracks.md#track) |
| 星光迸发 | [`layout.track.transitions.entry = sparkle`](../../reference/tracks.md#track) |
| 涟漪 | [`layout.track.transitions.entry = ripple`](../../reference/tracks.md#track) |
| 音符 | [`layout.track.transitions.entry = note`](../../reference/tracks.md#track) |
| 花瓣 | [`layout.track.transitions.entry = petal`](../../reference/tracks.md#track) |
| 镂空雪花 | [`layout.track.transitions.entry = snow`](../../reference/tracks.md#track) |
| 实心雪花 | [`layout.track.transitions.entry = snow_solid`](../../reference/tracks.md#track) |

## 退场

| 卡片 | 参数或类型 |
| --- | --- |
| 直接切换 | [`exit="none"`](../../reference/motion.md#transitionpreset) |
| 整行淡入淡出 | [`exit="fade"`](../../reference/motion.md#transitionpreset) |
| 上移 | [`exit="rise"`](../../reference/motion.md#transitionpreset) |
| 滑出 | [`exit="slide_out"`](../../reference/motion.md#transitionpreset) |
| 拉伸退场 | [`exit="stretch_out"`](../../reference/motion.md#transitionpreset) |
| 辉光退场 | [`exit="glow_out"`](../../reference/motion.md#transitionpreset) |
| Utopia（唱完即退） | [`exit="utopia"`](../../reference/motion.md#transitionpreset) |
| 逐字淡入淡出 | [`exit="char_fade"`](../../reference/motion.md#transitionpreset) |
| 逐字倾斜 | [`exit="char_drip"`](../../reference/motion.md#transitionpreset) |
| 旋转翻转 | [`exit="spin_flip"`](../../reference/motion.md#transitionpreset) |
| 径向散开 | [`exit="scatter_out"`](../../reference/motion.md#transitionpreset) |
| 向中心合拢 | [`exit="converge_out"`](../../reference/motion.md#transitionpreset) |
| 粒子消散 | [`layout.track.transitions.exit = dissolve_out`](../../reference/tracks.md#track) |
| 星光迸发 | [`layout.track.transitions.exit = sparkle`](../../reference/tracks.md#track) |
| 涟漪 | [`layout.track.transitions.exit = ripple`](../../reference/tracks.md#track) |
| 音符 | [`layout.track.transitions.exit = note`](../../reference/tracks.md#track) |
| 花瓣 | [`layout.track.transitions.exit = petal`](../../reference/tracks.md#track) |
| 镂空雪花 | [`layout.track.transitions.exit = snow`](../../reference/tracks.md#track) |
| 实心雪花 | [`layout.track.transitions.exit = snow_solid`](../../reference/tracks.md#track) |

## 高亮

| 卡片 | 参数或类型 |
| --- | --- |
| 匀速走字 | [`WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 同一个词，两声部走字 | [`LyricWipe`](../../reference/tracks.md#lyricwipe) |
| 起音时整音节换色 | [`SwitchHighlight`](../../reference/tracks.md#switchhighlight) |
| Utopia | [`pulse="utopia"`](../../reference/tracks.md#wipehighlight) |
| 长音渐进缩放 | [`pulse="zoom"`](../../reference/tracks.md#wipehighlight) |
| 带起音脉冲的走字 | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 填充与描边双色走字 | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 起音时描边闪光 | [`Track.stroke_flash`](../../reference/tracks.md#track) |
| 带边缘染色的羽化走字 | [`WipeHighlight(feather=…)`](../../reference/tracks.md#wipehighlight) |
| 扫描线 | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) |
| Utopia 弹动与扫描线 | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) |
| 缩放与扫描线 | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) |

## 装饰

| 卡片 | 参数或类型 |
| --- | --- |
| 涟漪 | [`particles=ParticlePreset("ripple")`](../../reference/tracks.md#track) |
| 漂移星光 | [`particles=ParticlePreset("twinkle")`](../../reference/tracks.md#track) |
| 呼吸星光 | [`particles=ParticlePreset("twinkle_classic")`](../../reference/tracks.md#track) |
| 音符 | [`particles=ParticlePreset("note")`](../../reference/tracks.md#track) |
| 花瓣 | [`particles=ParticlePreset("petal")`](../../reference/tracks.md#track) |
| 镂空雪花 | [`particles=ParticlePreset("snow")`](../../reference/tracks.md#track) |
| 实心雪花 | [`particles=ParticlePreset("snow_solid")`](../../reference/tracks.md#track) |
| 走字无装饰 | [`particles=None`](../../reference/tracks.md#track) |

## 提示

| 卡片 | 参数或类型 |
| --- | --- |
| 阶梯式倒数条 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 行内脉动音量条 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 逐个熄灭的圆形倒数灯 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 同一句歌词的行内、行首上方与下方（`cue-placement`） | [`LyricCue`](../../reference/documents.md#lyriccue) |
| 连续扫色 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 分步扫色 | [`Track.cues`](../../reference/tracks.md#track) |
| 圆形图标 | [`Track.cues`](../../reference/tracks.md#track) |
| 星形图标 | [`Track.cues`](../../reference/tracks.md#track) |
| 花瓣图标 | [`Track.cues`](../../reference/tracks.md#track) |
| 文字倒数 | [`Track.cues`](../../reference/tracks.md#track) |

## 着色

| 卡片 | 参数或类型 |
| --- | --- |
| 歌词字形渐变 | [`Gradient`](../../reference/paint.md#gradient) |
| 高亮柔光 | [`Glow`](../../reference/paint.md#glow) |
| 外层描边 | [`SecondaryOutline`](../../reference/paint.md#secondaryoutline) |
| 可调色带 | [`PaintInput`](../../reference/paint.md#paintinput) |
| 局部渐变 | [`DrawGradient`](../../reference/paint.md#drawgradient) |
| 按音节设定走字色 | [`LyricEffect.sung_fill`](../../reference/tracks.md#lyriceffect) |
| 共享歌词配色 | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 带明暗变化的立体侧面 | [`Brush(extrusion=…)`](../../reference/paint.md#extrusion) |
| 动态 WGSL 材质 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |

## 排版

| 卡片 | 参数或类型 |
| --- | --- |
| 交替放置歌词行 | [`Track(rows=2)`](../../reference/tracks.md#track) |
| 同槽歌词变形 | [`TransitionPreset(morph=…)`](../../reference/motion.md#transitionpreset) |
| 换字后重排歌词 | [`LyricReplacement(layout="reflow")`](../../reference/tracks.md#lyricreplacement) |
| 带时间轴的自定义歌词符号 | [`Track.symbols`](../../reference/tracks.md#track)、[`LyricSymbol`](../../reference/tracks.md#lyricsymbol) |
| 文字与矢量图形一起缩放 | [`Group`](../../reference/scenes.md#group) |

## 排印

| 卡片 | 参数或类型 |
| --- | --- |
| 无衬线与衬线字体 | [`Track.font`](../../reference/tracks.md#track) |
| 字号 | [`size`](../../reference/tracks.md#track) |
| 常规字重与粗体 | [`bold`](../../reference/tracks.md#track) |
| 正体与斜体 | [`italic`](../../reference/tracks.md#track) |
| 字距 | [`spacing`](../../reference/tracks.md#track) |
| 主描边 | [`border`](../../reference/tracks.md#track) |
| 字形模糊 | [`blur`](../../reference/tracks.md#track) |
| 偏移阴影 | [`shadow`](../../reference/tracks.md#track) |
| 柔和的偏移阴影 | [将阴影叠在歌词下方](../guides/karaoke-effects.md#为歌词添加柔和阴影) |
| 横向与纵向缩放 | [`TextDraw.scale`](../../reference/scenes.md#textdraw) |

## 走字

| 卡片 | 参数或类型 |
| --- | --- |
| 单色扫描线 | [`Scanline.color`](../../reference/tracks.md#scanline) |
| 32 px 宽的扫描线 | [`Scanline.width`](../../reference/tracks.md#scanline) |
| 带 8 px 柔边的扫描线 | [`Scanline.softness`](../../reference/tracks.md#scanline) |
| 扫描线着色强度 | [`Scanline.strength`](../../reference/tracks.md#scanline) |
| 羽化走字前沿 | [`WipeHighlight.feather`](../../reference/tracks.md#wipehighlight) |
| 倾斜的走字前沿 | [`WipeHighlight.angle`](../../reference/tracks.md#wipehighlight) |
| 从右往左走字 | [`WipeHighlight.reverse`](../../reference/tracks.md#wipehighlight) |
| 扫描线只走注音 | [`Scanline(reading_only=True)`](../../reference/tracks.md#scanline) |
| 分别提亮前后色 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 跟随唱前色 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 跟随唱后色 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 渐变扫描线 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 走字前沿染色 | [`WipeHighlight.front_color`](../../reference/tracks.md#wipehighlight) |

## 几何

| 卡片 | 参数或类型 |
| --- | --- |
| 快速字形转场 | [`Transform`](../../reference/scenes.md#transform) |
| 切分并移开指定字形 | [`LyricFragment`](../../reference/tracks.md#lyricfragment) |
| 保持端点字形 | [`PathDraw`](../../reference/scenes.md#pathdraw) |
| 矩形遮罩逐渐揭示文字 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 沿路径行进的拖尾 | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) |
| 按笔顺逐笔书写 | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) |
| 矢量轮廓之间的变形 | [`Transform`](../../reference/scenes.md#transform) |
| 用 WGSL 遮罩从中央显现 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 对三角形的顶点做剪切形变 | [`Transform`](../../reference/scenes.md#transform) |
| 用圆形遮罩露出文字 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |

## 动作

| 卡片 | 参数或类型 |
| --- | --- |
| 绕支点左右摇摆 | [`Keyframe.rotation`](../../reference/motion.md#keyframe) |
| 上下浮动 | [`ShaderMotion`](../../reference/motion.md#shadermotion) |
| 淡入 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 淡出 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 滑动与淡化 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 横向震动 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 跳起后落回 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 绕支点缩放弹动 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 沿曲线入场 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 漂移、缩小并淡出 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 逐字散开，轨迹可复现 | [`TransitionPreset(exit="scatter_out")`](../../reference/motion.md#transitionpreset) |
| 位置与缩放的双阶段补间 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 沿曲线路径移动 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 依次淡入、跳起、淡出 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 用采样关键帧改变透明度 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |

## 粒子与残影

| 卡片 | 参数或类型 |
| --- | --- |
| 字形起音处的星光 | [`Track.particles`](../../reference/tracks.md#track) |
| 翻转飘落的花瓣 | [`Track.particles`](../../reference/tracks.md#track) |
| 沿弧形光带移动的亮段 | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) |
| 起音时生成的回声副本 | [`TextDraw / Motion`](../../reference/scenes.md#textdraw) |
| 沿原始动作拖出的延时副本 | [`TextDraw / Motion`](../../reference/scenes.md#textdraw) |
| 延时跟随另一个对象的轨迹 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |

## 下一步

- [内置卡拉 OK 特效](../guides/karaoke-effects.md)
- [示例脚本](README.md)
