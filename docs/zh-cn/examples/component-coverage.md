# 组件预览与画廊搭配

按组件 ID 预览单个动作，或运行同一行的画廊配方，观察这个动作如何配合其他图层。

## 对比单个组件

```sh
python -m examples.component_previews entry-fold build/fold.hook
python -m examples.component_previews oblique-fold build/oblique.hook
```

把命令中的 ID 换成下表的组件或配方 ID。可在[示例索引](README.md)按视觉目标选择对照。

## 入场

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 基础能力 | 直接切换 `entry-none` | [`enter="none"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 整行淡入 `entry-fade` | [`enter="fade"`](../../reference/motion.md#transitionpreset) | `opacity-keys` | — |
| 效果预设 | 上移 `entry-rise` | [`enter="rise"`](../../reference/motion.md#transitionpreset) | — | `lollipop` |
| 效果预设 | 滑入 `entry-slide-in` | [`enter="slide_in"`](../../reference/motion.md#transitionpreset) | `translation`、`opacity-keys` | `coral-italic` |
| 效果预设 | 四向滑入 `entry-four-way-in` | [`enter=four_way_in()`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 波浪入场 `entry-wave-in` | [`enter="wave_in"`](../../reference/motion.md#transitionpreset) | — | `sakura-breeze` |
| 效果预设 | 字距收拢 `entry-tracking-in` | [`enter="tracking_in"`](../../reference/motion.md#transitionpreset) | `type-spacing` | `gold-foil` |
| 效果预设 | 拉伸入场 `entry-stretch-in` | [`enter="stretch_in"`](../../reference/motion.md#transitionpreset) | — | `retro-arcade` |
| 效果预设 | 辉光入场 `entry-glow-in` | [`enter="glow_in"`](../../reference/motion.md#transitionpreset) | — | `cyber-neon` |
| 效果预设 | 流金显字 `entry-radial-flare` | [`scene.radial_flare()`](../../reference/scenes.md#scene) | — | — |
| 效果预设 | Utopia `entry-utopia` | [`enter="utopia"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 逐字描线 `entry-write` | [`enter="write"`](../../reference/motion.md#transitionpreset) | — | `mint-unwrite` |
| 效果预设 | 逐字淡入 `entry-char-fade` | [`enter="char_fade"`](../../reference/motion.md#transitionpreset) | `stagger`、`opacity-keys` | `winter-frost` |
| 效果预设 | 逐字倾斜 `entry-char-drip` | [`enter="char_drip"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 倾斜弹入 `entry-tilt-pop` | [`enter="tilt_pop"`](../../reference/motion.md#transitionpreset) | — | `holo-prism` |
| 效果预设 | 旋转翻转 `entry-spin-flip` | [`enter="spin_flip"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 粒子聚合 `entry-assemble-in` | [`TransitionPreset(enter='assemble_in')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 星光迸发 `entry-sparkle` | [`TransitionPreset(enter='sparkle')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 涟漪 `entry-ripple` | [`TransitionPreset(enter='ripple')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 音符 `entry-note` | [`TransitionPreset(enter='note')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 花瓣 `entry-petal` | [`TransitionPreset(enter='petal')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 镂空雪花 `entry-snow` | [`TransitionPreset(enter='snow')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 实心雪花 `entry-snow-solid` | [`TransitionPreset(enter='snow_solid')`](../../reference/tracks.md#track) | — | — |
| 用法示例 | 斜轴折页入场 `entry-fold` | [`PhaseMotion`](../../reference/motion.md#phasemotion) | — | `oblique-fold` |

## 退场

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 基础能力 | 直接切换 `exit-none` | [`exit="none"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 整行淡出 `exit-fade` | [`exit="fade"`](../../reference/motion.md#transitionpreset) | `opacity-keys` | `lollipop`、`porcelain-mincho`、`gold-foil`、`frosted-coral` |
| 效果预设 | 上移 `exit-rise` | [`exit="rise"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 滑出 `exit-slide-out` | [`exit="slide_out"`](../../reference/motion.md#transitionpreset) | `translation`、`opacity-keys` | `coral-italic` |
| 效果预设 | 拉伸退场 `exit-stretch-out` | [`exit="stretch_out"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 辉光退场 `exit-glow-out` | [`exit="glow_out"`](../../reference/motion.md#transitionpreset) | — | `cyber-neon` |
| 效果预设 | Utopia（唱完即退） `exit-utopia` | [`exit="utopia"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 逆序擦除 `exit-unwrite` | [`exit="unwrite"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 逐字淡出 `exit-char-fade` | [`exit="char_fade"`](../../reference/motion.md#transitionpreset) | `stagger`、`opacity-keys` | `sakura-breeze`、`winter-frost` |
| 效果预设 | 逐字倾斜 `exit-char-drip` | [`exit="char_drip"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 旋转翻转 `exit-spin-flip` | [`exit="spin_flip"`](../../reference/motion.md#transitionpreset) | — | `retro-arcade` |
| 效果预设 | 径向散开 `exit-scatter-out` | [`exit="scatter_out"`](../../reference/motion.md#transitionpreset) | — | `holo-prism` |
| 效果预设 | 向中心合拢 `exit-converge-out` | [`exit="converge_out"`](../../reference/motion.md#transitionpreset) | — | — |
| 效果预设 | 粒子消散 `exit-dissolve-out` | [`TransitionPreset(exit='dissolve_out')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 星光迸发 `exit-sparkle` | [`TransitionPreset(exit='sparkle')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 涟漪 `exit-ripple` | [`TransitionPreset(exit='ripple')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 音符 `exit-note` | [`TransitionPreset(exit='note')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 花瓣 `exit-petal` | [`TransitionPreset(exit='petal')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 镂空雪花 `exit-snow` | [`TransitionPreset(exit='snow')`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 实心雪花 `exit-snow-solid` | [`TransitionPreset(exit='snow_solid')`](../../reference/tracks.md#track) | — | — |

## 走字与高亮

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 用法示例 | 同一个词，两声部走字 `independent-wipes` | [`LyricWipe`](../../reference/tracks.md#lyricwipe) | — | — |
| 基础能力 | 匀速走字 `highlight-none` | [`WipeHighlight`](../../reference/tracks.md#wipehighlight) | — | `mint-unwrite`、`sweep-press`、`azure-sweep` |
| 基础能力 | 起音时整音节换色 `highlight-no-wipe` | [`SwitchHighlight`](../../reference/tracks.md#switchhighlight) | — | `retro-arcade`、`lyric-badge` |
| 效果预设 | Utopia `highlight-utopia` | [`pulse="utopia"`](../../reference/tracks.md#wipehighlight) | — | — |
| 效果预设 | 长音渐进缩放 `highlight-zoom-pulse` | [`pulse="zoom"`](../../reference/tracks.md#wipehighlight) | — | — |
| 用法示例 | 填充与描边双色走字 `duotone` | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) | — | — |
| 基础能力 | 字形轮廓走字 `contour-highlight` | [`ContourHighlight`](../../reference/tracks.md#contourhighlight) | — | — |
| 基础能力 | 起音时描边闪光 `stroke-flash` | [`Track.stroke_flash`](../../reference/tracks.md#track) | — | `cyber-neon`、`retro-arcade` |
| 用法示例 | 沿框扫光强调词语 `circumscribe` | [`PathDraw / ShaderPaint`](../../reference/scenes.md#pathdraw) | — | — |
| 用法示例 | 扫描线 `highlight-scanline` | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) | — | `scanline-and-glow`、`coral-italic`、`cyber-neon`、`gold-foil`、`oblique-fold` |
| 用法示例 | Utopia 弹动与扫描线 `highlight-utopia-scanline` | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) | — | — |
| 用法示例 | 缩放与扫描线 `highlight-zoom-pulse-scanline` | [`WipeHighlight / Scanline`](../../reference/tracks.md#wipehighlight) | — | — |
| 用法示例 | 前沿穿越时纵压回弹 `sweep-compress` | [`SweepBinding`](../../reference/scenes.md#sweepbinding) | — | `sweep-press` |

## 走字前沿与扫描线

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 基础能力 | 单色扫描线 `sweep-color` | [`Scanline.color`](../../reference/tracks.md#scanline) | — | `azure-sweep` |
| 基础能力 | 32 px 宽的扫描线 `sweep-width` | [`Scanline.width`](../../reference/tracks.md#scanline) | — | — |
| 基础能力 | 带 8 px 柔边的扫描线 `sweep-softness` | [`Scanline.softness`](../../reference/tracks.md#scanline) | — | — |
| 基础能力 | 扫描线着色强度 `sweep-strength` | [`Scanline.strength`](../../reference/tracks.md#scanline) | — | — |
| 基础能力 | 羽化走字前沿 `sweep-feather` | [`WipeHighlight.feather`](../../reference/tracks.md#wipehighlight) | — | `scanline-and-glow`、`porcelain-mincho`、`winter-frost`、`frosted-coral`、`azure-sweep` |
| 基础能力 | 倾斜的走字前沿 `sweep-angle` | [`WipeHighlight.angle`](../../reference/tracks.md#wipehighlight) | — | `coral-italic`、`gold-foil`、`oblique-fold`、`azure-sweep` |
| 基础能力 | 从右往左走字 `sweep-reverse` | [`WipeHighlight.reverse`](../../reference/tracks.md#wipehighlight) | — | — |
| 基础能力 | 扫描线只走注音 `sweep-ruby` | [`Scanline(reading_only=True)`](../../reference/tracks.md#scanline) | — | — |
| 用法示例 | 分别提亮前后色 `sweep-brighten` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 用法示例 | 跟随唱前色 `sweep-follow-before` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 用法示例 | 跟随唱后色 `sweep-follow-after` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 用法示例 | 渐变扫描线 `sweep-gradient` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 基础能力 | 走字前沿染色 `sweep-front-tint` | [`WipeHighlight.front_color`](../../reference/tracks.md#wipehighlight) | — | `sakura-breeze`、`ink-dust` |
| 效果预设 | 走字前沿点彩尾迹 `stipple-wake` | [`WipeHighlight(color=Color.hex('#f3aa80'), wake=StippleWake(seed=7))`](../../reference/tracks.md#stipplewake) | — | `ink-dust` |

## 扫后效果

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 用法示例 | 扫完即擦 `post-unwrite-now` | [`exit='unwrite', exit_timing=PostSweep()`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 留一字再擦 `post-unwrite` | [`exit='unwrite', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | `mint-unwrite` |
| 用法示例 | 翻转飘落 `post-utopia` | [`exit='utopia', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 原位淡出 `post-fade` | [`exit='fade', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 上浮淡出 `post-rise` | [`exit='rise', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 旋转翻转 `post-spin-flip` | [`exit='spin_flip', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 逐字倾斜 `post-char-drip` | [`exit='char_drip', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 拉伸残影 `post-stretch-out` | [`exit='stretch_out', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 辉光淡出 `post-glow-out` | [`exit='glow_out', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 整字粒子消散 `post-dissolve-out` | [`exit='dissolve_out', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 花瓣飘散 `post-petal` | [`exit='petal', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 用法示例 | 逐字星光 `post-sparkle` | [`exit='sparkle', exit_timing=PostSweep(lag=1)`](../../reference/motion.md#postsweep) | — | — |
| 效果预设 | 扫后字形点彩消散 `stipple-dissolve` | [`WipeHighlight(color=Color.hex('#f3aa80'), dissolve=StippleDissolve(delay=0.4))`](../../reference/tracks.md#stippledissolve) | — | — |

## 粒子与残影

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 效果预设 | 涟漪 `decoration-ripple` | [`Track(particles=ParticlePreset('ripple'), ...)`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 漂移星光 `decoration-twinkle` | [`Track(particles=ParticlePreset('twinkle'), ...)`](../../reference/tracks.md#track) | — | `holo-prism` |
| 效果预设 | 呼吸星光 `decoration-twinkle-classic` | [`Track(particles=ParticlePreset('twinkle_classic'), ...)`](../../reference/tracks.md#track) | — | — |
| 效果预设 | 音符 `decoration-note` | [`Track(particles=ParticlePreset('note'), ...)`](../../reference/tracks.md#track) | — | `retro-arcade` |
| 效果预设 | 花瓣 `decoration-petal` | [`Track(particles=ParticlePreset('petal'), ...)`](../../reference/tracks.md#track) | — | `sakura-breeze` |
| 效果预设 | 镂空雪花 `decoration-snow` | [`Track(particles=ParticlePreset('snow'), ...)`](../../reference/tracks.md#track) | — | `winter-frost` |
| 效果预设 | 实心雪花 `decoration-snow-solid` | [`Track(particles=ParticlePreset('snow_solid'), ...)`](../../reference/tracks.md#track) | — | — |
| 用法示例 | 沿弧形光带移动的亮段 `ribbon` | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) | — | — |
| 用法示例 | 起音时生成的回声副本 `lyric-echo` | [`TextDraw / Motion`](../../reference/scenes.md#textdraw) | — | — |
| 用法示例 | 沿原始动作拖出的延时副本 `echoes` | [`TextDraw / Motion`](../../reference/scenes.md#textdraw) | `backing-layer`、`opacity-keys` | — |
| 用法示例 | 延时跟随另一个对象的轨迹 `follow-object` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | — | — |
| 效果预设 | 点画意象舞台 `stipple-vignette` | [`StippleVignette / StippleMotif`](../../reference/scenes.md#stipplevignette) | — | — |

## 倒数提示

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 效果预设 | 阶梯式倒数条 `bars-cue` | [`Track.cues`](../../reference/documents.md#lyriccue) | — | — |
| 效果预设 | 行内脉动音量条 `volume-cue` | [`Track.cues`](../../reference/documents.md#lyriccue) | — | — |
| 效果预设 | 逐个熄灭的圆形倒数灯 `signal-cue` | [`Track.cues`](../../reference/documents.md#lyriccue) | — | — |
| 基础能力 | 导唱符的三种摆位 `cue-placement` | [`LyricCue · Track.cues`](../../reference/documents.md#lyriccue) | — | — |
| 效果预设 | 连续扫色 `wipe-cue` | [`Track.cues`](../../reference/documents.md#lyriccue) | — | — |
| 效果预设 | 分步扫色 `cue-wipe-stepped` | [`Track.cues`](../../reference/tracks.md#track) | — | — |
| 基础能力 | 导唱图标样式 `cue-icons` | [`Icon('petal', size=60)`](../../reference/scenes.md#icon) | — | — |
| 效果预设 | 文字倒数 `text-cue` | [`Track.cues`](../../reference/tracks.md#track) | — | — |

## 字体与字形样式

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 基础能力 | 衬线字体 `type-family` | [`Track.font`](../../reference/tracks.md#track) | — | `porcelain-mincho`、`ink-dust`、`shape-handoff`、`azure-sweep` |
| 基础能力 | 字号 `type-size` | [`size`](../../reference/tracks.md#track) | — | — |
| 基础能力 | 粗体 `type-bold` | [`bold`](../../reference/tracks.md#track) | — | `sweep-press`、`azure-sweep` |
| 基础能力 | 斜体 `type-italic` | [`italic`](../../reference/tracks.md#track) | — | `coral-italic`、`oblique-fold` |
| 基础能力 | 字距 `type-spacing` | [`spacing`](../../reference/tracks.md#track) | — | `print-register`、`lyric-badge`、`azure-sweep` |
| 基础能力 | 主描边 `type-border` | [`border`](../../reference/tracks.md#track) | — | — |
| 基础能力 | 字形模糊 `type-blur` | [`blur`](../../reference/tracks.md#track) | — | — |
| 基础能力 | 偏移阴影 `type-shadow` | [`shadow`](../../reference/tracks.md#track) | — | `lollipop`、`coral-italic`、`retro-arcade`、`print-register`、`oblique-fold` |
| 用法示例 | 柔和的偏移阴影 `type-soft-shadow` | [`Track.shadow + Track.blur`](../../reference/tracks.md#track) | `type-shadow`、`type-blur` | `porcelain-mincho`、`frosted-coral` |
| 基础能力 | 横向与纵向缩放 `type-scale` | [`TextDraw.scale`](../../reference/scenes.md#textdraw) | — | — |

## 色彩与材质

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 基础能力 | 歌词字形渐变 `lyric-gradient` | [`Gradient`](../../reference/paint.md#gradient) | — | `gradient-outline-wipe`、`lollipop`、`porcelain-mincho`、`cyber-neon`、`sakura-breeze`、`gold-foil`、`winter-frost`、`frosted-coral`、`azure-sweep` |
| 效果预设 | 枯墨 `dry-ink` | [`scene.dry_ink()`](../../reference/scenes.md#scene) | — | `print-register` |
| 基础能力 | 高亮柔光 `glow` | [`Glow`](../../reference/paint.md#glow) | — | `scanline-and-glow`、`cyber-neon`、`winter-frost`、`frosted-coral`、`azure-sweep` |
| 基础能力 | 外层描边 `secondary-outline` | [`SecondaryOutline`](../../reference/paint.md#secondaryoutline) | — | `gradient-outline-wipe`、`lollipop`、`gold-foil`、`retro-arcade` |
| 基础能力 | 可调色带 `shader-paint` | [`PaintInput`](../../reference/paint.md#paintinput) | — | `holo-prism`、`frosted-coral` |
| 基础能力 | 局部渐变 `linear-gradient` | [`DrawGradient`](../../reference/paint.md#drawgradient) | — | — |
| 用法示例 | 按音节设定走字色 `lyric-highlights` | [`LyricEffect.sung_fill`](../../reference/tracks.md#lyriceffect) | — | — |
| 用法示例 | 共享歌词配色 `karaoke-theme` | [`Track / WipeHighlight`](../../reference/tracks.md#wipehighlight) | — | — |
| 基础能力 | 带明暗变化的立体侧面 `extrusion` | [`Brush(extrusion=…)`](../../reference/paint.md#extrusion) | — | — |
| 用法示例 | 动态 WGSL 材质 `material-effect` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | `holo-prism`、`azure-sweep` |
| 基础能力 | 渐变模糊 `variable-blur` | [`VariableBlur(((0, -70), (1.5, 70)), max_blur=10, feather=44)`](../../reference/paint.md#variableblur) | — | `azure-sweep` |
| 效果预设 | 笔画显影 `ink-develop` | [`InkDevelop()`](../../reference/scenes.md#inkdevelop) | `variable-blur`、`alpha-levels` | — |
| 基础能力 | 线性空间场 `linear-field` | [`LinearField(25)`](../../reference/scenes.md#linearfield) | — | — |
| 基础能力 | 透明度阈值 `alpha-levels` | [`AlphaLevels(0.2, 0.46)`](../../reference/scenes.md#alphalevels) | — | — |

## 歌词排版

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 效果预设 | 同槽歌词变形 `same-row-morph` | [`TransitionPreset(morph=…)`](../../reference/motion.md#transitionpreset) | — | `shape-handoff` |
| 基础能力 | 换句时保留相同字形 `matching-shapes` | [`TransitionPreset(morph_matching="shape")`](../../reference/motion.md#transitionpreset) | — | — |
| 用法示例 | 让未匹配字形也参与形变 `matching-shapes-morph` | [`TransitionPreset(morph_transform_mismatches=True)`](../../reference/motion.md#transitionpreset) | — | `shape-handoff` |
| 效果预设 | 同槽歌词点彩形变 `stipple-morph` | [`TransitionPreset(morph=…, morph_style="stipple")`](../../reference/motion.md#transitionpreset) | — | — |
| 基础能力 | 交替放置歌词行 `karaoke-rows` | [`Track(source=document, rows=2)`](../../reference/tracks.md#track) | — | — |
| 基础能力 | 换字后重排歌词 `replacement-reflow` | [`LyricReplacement(LyricSpan.text('line', 'HOSHI'), 'ほし', at='release', layout='reflow', reflow_duration=0.35)`](../../reference/tracks.md#lyricreplacement) | — | — |
| 基础能力 | 带时间轴的自定义歌词符号 `vector-guide` | [`Track.symbols + LyricSymbol`](../../reference/tracks.md#track) | — | — |
| 基础能力 | 文字与矢量图形一起缩放 `object-group` | [`Group(motion=Motion(...), ...)`](../../reference/scenes.md#group) | — | — |
| 用法示例 | 实测随词底牌 `word-backplate` | [`Scene.measure / PathDraw`](../../reference/scenes.md#scene) | — | `lyric-badge` |
| 基础能力 | 底层副本 `backing-layer` | [`BackingLayer(brush, offset=…)`](../../reference/scenes.md#backinglayer) | — | — |

## 动画与轨迹

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 基础能力 | 透明度关键帧 `opacity-keys` | [`Keyframe(opacity=…)`](../../reference/motion.md#keyframe) | — | — |
| 基础能力 | 位移 `translation` | [`Keyframe(x=…, y=…)`](../../reference/motion.md#keyframe) | — | `azure-sweep` |
| 基础能力 | 倾斜 `shear` | [`Keyframe(skew_x=…)`](../../reference/motion.md#keyframe) | — | `azure-sweep` |
| 基础能力 | 交错延迟 `stagger` | [`Stagger(0.19).offsets(6)`](../../reference/scenes.md#stagger) | — | `azure-sweep` |
| 基础能力 | 绕支点旋转 `pivot-rotation` | [`Keyframe.rotation`](../../reference/motion.md#keyframe) | — | — |
| 基础能力 | 上下浮动 `shader-motion` | [`ShaderMotion`](../../reference/motion.md#shadermotion) | — | — |
| 用法示例 | 淡入 `fade-in` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `opacity-keys` | — |
| 用法示例 | 淡出 `fade-out` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `opacity-keys` | — |
| 用法示例 | 逐词回弹与逆序退场 `word-bounce` | [`TextDraw / Motion / Keyframe`](../../reference/motion.md#keyframe) | `stagger`、`translation`、`opacity-keys`、`type-blur` | — |
| 用法示例 | 滑动与淡化 `slide` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `translation`、`opacity-keys` | — |
| 用法示例 | 横向震动 `shake` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `translation` | — |
| 用法示例 | 跳起后落回 `jump` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `translation` | — |
| 用法示例 | 绕支点缩放弹动 `scale-pulse` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | — | — |
| 用法示例 | 沿曲线入场 `curve-in` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | — | — |
| 用法示例 | 漂移、缩小并淡出 `drift-out` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `translation`、`opacity-keys` | — |
| 用法示例 | 位置与缩放的双阶段补间 `tween` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | — | — |
| 用法示例 | 沿曲线路径移动 `move-along` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | — | — |
| 用法示例 | 依次淡入、跳起、淡出 `timeline` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | `translation`、`opacity-keys` | — |
| 用法示例 | 用采样关键帧改变透明度 `state-function` | [`Motion / Keyframe`](../../reference/motion.md#keyframe) | — | — |

## 路径与遮罩

| 层级 | 组件与 ID | 设置或类型 | 基础能力 | 画廊配方 ID |
| --- | --- | --- | --- | --- |
| 用法示例 | 快速字形转场 `glyph-transform` | [`PathMorph`](../../reference/scenes.md#pathmorph) | — | — |
| 基础能力 | 保持端点字形 `path-draw` | [`PathDraw`](../../reference/scenes.md#pathdraw) | — | — |
| 用法示例 | 切分并移开指定字形 `lyric-fragments` | [`LyricEffect(fragments=…)`](../../reference/tracks.md#lyricfragment) | — | — |
| 用法示例 | 矩形遮罩逐渐揭示文字 `rectangle-clip` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 用法示例 | 沿路径行进的拖尾 `trail-path` | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) | — | — |
| 用法示例 | 按笔顺逐笔书写 `write-path` | [`VectorPath / ShaderPaint`](../../reference/geometry.md#vectorpath) | — | — |
| 基础能力 | 矢量轮廓之间的变形 `morph-path` | [`PathMorph`](../../reference/scenes.md#pathmorph) | — | — |
| 用法示例 | 用 WGSL 遮罩从中央显现 `rectangle-function` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 用法示例 | 对三角形的顶点做剪切形变 `path-function` | [`PathMorph`](../../reference/scenes.md#pathmorph) | — | — |
| 用法示例 | 用圆形遮罩露出文字 `vector-clip` | [`ShaderPaint / MaterialClip`](../../reference/paint.md#shaderpaint) | — | — |
| 基础能力 | 透明度遮罩 `opacity-mask` | [`OpacityMask(feather=42)`](../../reference/scenes.md#opacitymask) | — | — |
