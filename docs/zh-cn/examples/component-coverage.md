# 组件预览与画廊搭配

打开组件预览查看单项效果，从画廊里可运行的组合出发定制自己的卡拉 OK 模板。下表列出全部 12 类组件的设置入口与 API 参考。

## 对比单个组件

```sh
python -m examples.component_previews entry-wave-in build/wave.hook
```

[组件目录](../../examples/components.toml)列出下表各张卡片的 ID。预览命令也接受[画廊配方 ID](../../examples/gallery.toml)，例如 `ink-dust`。

## 入场

| 卡片 | 设置或类型 |
| --- | --- |
| 直接切换 | [`enter="none"`](../../reference/motion.md#transitionpreset) |
| 整行淡入 | [`enter="fade"`](../../reference/motion.md#transitionpreset) |
| 上移 | [`enter="rise"`](../../reference/motion.md#transitionpreset) |
| 滑入 | [`enter="slide_in"`](../../reference/motion.md#transitionpreset) |
| 四向滑入 | [`enter=four_way_in()`](../../reference/motion.md#transitionpreset) |
| 波浪入场 | [`enter="wave_in"`](../../reference/motion.md#transitionpreset) |
| 字距收拢 | [`enter="tracking_in"`](../../reference/motion.md#transitionpreset) |
| 拉伸入场 | [`enter="stretch_in"`](../../reference/motion.md#transitionpreset) |
| 辉光入场 | [`enter="glow_in"`](../../reference/motion.md#transitionpreset) |
| 流金显字 | [`scene.radial_flare()`](../../reference/scenes.md#scene) |
| 逐字描线 | [`enter="write"`](../../reference/motion.md#transitionpreset) |
| Utopia | [`enter="utopia"`](../../reference/motion.md#transitionpreset) |
| 逐字淡入 | [`enter="char_fade"`](../../reference/motion.md#transitionpreset) |
| 逐字倾斜 | [`enter="char_drip"`](../../reference/motion.md#transitionpreset) |
| 倾斜弹入 | [`enter="tilt_pop"`](../../reference/motion.md#transitionpreset) |
| 旋转翻转 | [`enter="spin_flip"`](../../reference/motion.md#transitionpreset) |
| 粒子聚合 | [`TransitionPreset(enter='assemble_in')`](../../reference/tracks.md#track) |
| 星光迸发 | [`TransitionPreset(enter='sparkle')`](../../reference/tracks.md#track) |
| 涟漪 | [`TransitionPreset(enter='ripple')`](../../reference/tracks.md#track) |
| 音符 | [`TransitionPreset(enter='note')`](../../reference/tracks.md#track) |
| 花瓣 | [`TransitionPreset(enter='petal')`](../../reference/tracks.md#track) |
| 镂空雪花 | [`TransitionPreset(enter='snow')`](../../reference/tracks.md#track) |
| 实心雪花 | [`TransitionPreset(enter='snow_solid')`](../../reference/tracks.md#track) |

## 退场

| 卡片 | 设置或类型 |
| --- | --- |
| 直接切换 | [`exit="none"`](../../reference/motion.md#transitionpreset) |
| 整行淡出 | [`exit="fade"`](../../reference/motion.md#transitionpreset) |
| 上移 | [`exit="rise"`](../../reference/motion.md#transitionpreset) |
| 滑出 | [`exit="slide_out"`](../../reference/motion.md#transitionpreset) |
| 拉伸退场 | [`exit="stretch_out"`](../../reference/motion.md#transitionpreset) |
| 辉光退场 | [`exit="glow_out"`](../../reference/motion.md#transitionpreset) |
| 逆序擦除 | [`exit="unwrite"`](../../reference/motion.md#transitionpreset) |
| Utopia（唱完即退） | [`exit="utopia"`](../../reference/motion.md#transitionpreset) |
| 逐字淡出 | [`exit="char_fade"`](../../reference/motion.md#transitionpreset) |
| 逐字倾斜 | [`exit="char_drip"`](../../reference/motion.md#transitionpreset) |
| 旋转翻转 | [`exit="spin_flip"`](../../reference/motion.md#transitionpreset) |
| 径向散开 | [`exit="scatter_out"`](../../reference/motion.md#transitionpreset) |
| 向中心合拢 | [`exit="converge_out"`](../../reference/motion.md#transitionpreset) |
| 粒子消散 | [`TransitionPreset(exit='dissolve_out')`](../../reference/tracks.md#track) |
| 星光迸发 | [`TransitionPreset(exit='sparkle')`](../../reference/tracks.md#track) |
| 涟漪 | [`TransitionPreset(exit='ripple')`](../../reference/tracks.md#track) |
| 音符 | [`TransitionPreset(exit='note')`](../../reference/tracks.md#track) |
| 花瓣 | [`TransitionPreset(exit='petal')`](../../reference/tracks.md#track) |
| 镂空雪花 | [`TransitionPreset(exit='snow')`](../../reference/tracks.md#track) |
| 实心雪花 | [`TransitionPreset(exit='snow_solid')`](../../reference/tracks.md#track) |

## 走字与高亮

| 卡片 | 设置或类型 |
| --- | --- |
| 同一个词，两声部走字 | [`LyricWipe`](../../reference/tracks.md#lyricwipe) |
| 匀速走字 | [`WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 起音时整音节换色 | [`SwitchHighlight`](../../reference/tracks.md#switchhighlight) |
| Utopia | [`pulse="utopia"`](../../reference/tracks.md#wipehighlight) |
| 长音渐进缩放 | [`pulse="zoom"`](../../reference/tracks.md#wipehighlight) |
| 填充与描边双色走字 | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 字形轮廓走字 | [`ContourHighlight`](../../reference/tracks.md#contourhighlight) |
| 起音时描边闪光 | [`Track.stroke_flash`](../../reference/tracks.md#track) |
| 沿框扫光强调词语 | [`PathDraw`](../../reference/scenes.md#pathdraw) / [`ShaderPaint`](../../reference/paint.md#shaderpaint) |
| 扫描线 | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) |
| Utopia 弹动与扫描线 | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) |
| 缩放与扫描线 | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) |

## 走字前沿与扫描线

| 卡片 | 设置或类型 |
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
| 走字前沿点彩尾迹 | [`WipeHighlight(color=Color.hex('#f3aa80'), wake=StippleWake(seed=7))`](../../reference/tracks.md#stipplewake) |

## 扫后效果

| 卡片 | 设置或类型 |
| --- | --- |
| 扫完即擦 | [`exit="unwrite", exit_timing=PostSweep()`](../../reference/motion.md#postsweep) |
| 留一字再擦 | [`exit="unwrite", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 翻转飘落 | [`exit="utopia", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 原位淡出 | [`exit="fade", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 上浮淡出 | [`exit="rise", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 旋转翻转 | [`exit="spin_flip", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 逐字倾斜 | [`exit="char_drip", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 拉伸残影 | [`exit="stretch_out", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 辉光淡出 | [`exit="glow_out", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 整字粒子消散 | [`exit="dissolve_out", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 花瓣飘散 | [`exit="petal", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 逐字星光 | [`exit="sparkle", exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) |
| 扫后字形点彩消散 | [`WipeHighlight(color=Color.hex('#f3aa80'), dissolve=StippleDissolve(delay=0.4))`](../../reference/tracks.md#stippledissolve) |

## 粒子与残影

| 卡片 | 设置或类型 |
| --- | --- |
| 涟漪 | [`Track(particles=ParticlePreset('ripple'), ...)`](../../reference/tracks.md#track) |
| 漂移星光 | [`Track(particles=ParticlePreset('twinkle'), ...)`](../../reference/tracks.md#track) |
| 呼吸星光 | [`Track(particles=ParticlePreset('twinkle_classic'), ...)`](../../reference/tracks.md#track) |
| 音符 | [`Track(particles=ParticlePreset('note'), ...)`](../../reference/tracks.md#track) |
| 花瓣 | [`Track(particles=ParticlePreset('petal'), ...)`](../../reference/tracks.md#track) |
| 镂空雪花 | [`Track(particles=ParticlePreset('snow'), ...)`](../../reference/tracks.md#track) |
| 实心雪花 | [`Track(particles=ParticlePreset('snow_solid'), ...)`](../../reference/tracks.md#track) |
| 沿弧形光带移动的亮段 | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) |
| 起音时生成的回声副本 | [`TextDraw / Motion`](../../reference/scenes.md#textdraw) |
| 沿原始动作拖出的延时副本 | [`TextDraw / Motion`](../../reference/scenes.md#textdraw) |
| 延时跟随另一个对象的轨迹 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 点画意象舞台 | [`StippleVignette`](../../reference/scenes.md#stipplevignette) / [`StippleMotif`](../../reference/scenes.md#stipplemotif) |

## 倒数提示

| 卡片 | 设置或类型 |
| --- | --- |
| 阶梯式倒数条 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 行内脉动音量条 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 逐个熄灭的圆形倒数灯 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 导唱符的三种摆位 | [`LyricCue · Track.cues`](../../reference/documents.md#lyriccue) |
| 连续扫色 | [`Track.cues`](../../reference/documents.md#lyriccue) |
| 分步扫色 | [`Track.cues`](../../reference/tracks.md#track) |
| 导唱图标样式 | [`Icon('star', size=82)`](../../reference/scenes.md#icon) |
| 文字倒数 | [`Track.cues`](../../reference/tracks.md#track) |

## 字体与字形样式

| 卡片 | 设置或类型 |
| --- | --- |
| 衬线字体 | [`Track.font`](../../reference/tracks.md#track) |
| 字号 | [`size`](../../reference/tracks.md#track) |
| 粗体 | [`bold`](../../reference/tracks.md#track) |
| 斜体 | [`italic`](../../reference/tracks.md#track) |
| 字距 | [`spacing`](../../reference/tracks.md#track) |
| 主描边 | [`border`](../../reference/tracks.md#track) |
| 字形模糊 | [`blur`](../../reference/tracks.md#track) |
| 偏移阴影 | [`shadow`](../../reference/tracks.md#track) |
| 柔和的偏移阴影 | [`Track.shadow + Track.blur`](../../reference/tracks.md#track) |
| 横向与纵向缩放 | [`TextDraw.scale`](../../reference/scenes.md#textdraw) |

## 色彩与材质

| 卡片 | 设置或类型 |
| --- | --- |
| 歌词字形渐变 | [`Gradient`](../../reference/paint.md#gradient) |
| 枯墨 | [`scene.dry_ink()`](../../reference/scenes.md#scene) |
| 高亮柔光 | [`Glow`](../../reference/paint.md#glow) |
| 外层描边 | [`SecondaryOutline`](../../reference/paint.md#secondaryoutline) |
| 可调色带 | [`PaintInput`](../../reference/paint.md#paintinput) |
| 局部渐变 | [`DrawGradient`](../../reference/paint.md#drawgradient) |
| 按音节设定走字色 | [`LyricEffect.sung_fill`](../../reference/tracks.md#lyriceffect) |
| 共享歌词配色 | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) |
| 带明暗变化的立体侧面 | [`Brush(extrusion=…)`](../../reference/paint.md#extrusion) |
| 动态 WGSL 材质 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |

## 歌词排版

| 卡片 | 设置或类型 |
| --- | --- |
| 同槽歌词变形 | [`TransitionPreset(morph=…)`](../../reference/motion.md#transitionpreset) |
| 换句时保留相同字形 | [`TransitionPreset(morph_matching="shape")`](../../reference/motion.md#transitionpreset) |
| 让未匹配字形也参与形变 | [`TransitionPreset(morph_transform_mismatches=True)`](../../reference/motion.md#transitionpreset) |
| 同槽歌词点彩形变 | [`TransitionPreset(morph=…, morph_style="stipple")`](../../reference/motion.md#transitionpreset) |
| 交替放置歌词行 | [`Track(source=document, rows=2)`](../../reference/tracks.md#track) |
| 换字后重排歌词 | [`LyricReplacement(LyricSpan.text('line', 'HOSHI'), 'ほし', at='release', layout='reflow', reflow_duration=0.35)`](../../reference/tracks.md#lyricreplacement) |
| 带时间轴的自定义歌词符号 | [`Track.symbols + LyricSymbol`](../../reference/tracks.md#track) |
| 文字与矢量图形一起缩放 | [`Group(motion=Motion(...), ...)`](../../reference/scenes.md#group) |

## 动画与轨迹

| 卡片 | 设置或类型 |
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
| 位置与缩放的双阶段补间 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 沿曲线路径移动 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 依次淡入、跳起、淡出 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |
| 用采样关键帧改变透明度 | [`Motion / Keyframe`](../../reference/motion.md#keyframe) |

## 路径与遮罩

| 卡片 | 设置或类型 |
| --- | --- |
| 快速字形转场 | [`PathMorph`](../../reference/scenes.md#pathmorph) |
| 保持端点字形 | [`PathDraw`](../../reference/scenes.md#pathdraw) |
| 切分并移开指定字形 | [`LyricEffect(fragments=…)`](../../reference/tracks.md#lyricfragment) |
| 矩形遮罩逐渐揭示文字 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 沿路径行进的拖尾 | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) |
| 按笔顺逐笔书写 | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) |
| 矢量轮廓之间的变形 | [`PathMorph`](../../reference/scenes.md#pathmorph) |
| 用 WGSL 遮罩从中央显现 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
| 对三角形的顶点做剪切形变 | [`PathMorph`](../../reference/scenes.md#pathmorph) |
| 用圆形遮罩露出文字 | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) |
