# 示例脚本

先按想做的效果选择模板，再从仓库根目录运行对应命令，导出可以套用到自己歌曲上的 Hook。

## 按视觉问题找反例

在仓库根目录运行 `python -m examples.component_previews stipple-wake build/test.hook`，把 `stipple-wake` 换成表中的 ID。表中既有单项组件，也有可下载的画廊配方，示范歌词各不相同。选两种做法，套到同一唱句上，固定字号和时间轴再比较。

| 视觉问题 | 对照 ID | 观察点 |
| --- | --- | --- |
| 停帧时靠什么衬出字形？ | `secondary-outline`、`print-register`、`type-soft-shadow`、`dry-ink` | 比较双边、错版印刷、柔影和墨纹，留意密笔画间的留白。 |
| 入场时怎么找到第一字？ | `entry-write`、`entry-tracking-in`、`oblique-fold`、`entry-four-way-in` | 固定预读时长，看第一字何时稳定。折页展开一半时，检查注音是否跟着正文转动。 |
| 怎么看出长音唱到哪？ | `highlight-no-wipe`、`highlight-none`、`contour-highlight`、`independent-wipes` | 对比整音节切色、水平扫色、轮廓走字和填充与描边分开走字。 |
| 什么带动字外的变化？ | `decoration-twinkle`、`stipple-wake`、`lyric-echo` | 长音中段看星点从哪里起、粉粒还跟不跟笔画、残影会不会盖到下一行。 |
| 哪个字需要强调？ | `highlight-zoom-pulse`、`sweep-press`、`lyric-badge`、`lyric-fragments` | 看长音缩放、穿越纵压、起音底牌和收音切分，区分单字与整词的受力范围。 |
| 字什么时候退净？ | `exit-unwrite`、`post-unwrite`、`post-unwrite-now`、`stipple-dissolve` | 比较行末擦除、留一字再擦、扫完即擦和逐点剥离。盯住末尾两字与共享注音。 |
| 下一句继承什么？ | `same-row-morph`、`matching-shapes`、`shape-handoff`、`stipple-morph` | 追踪重字和读音，看未匹配的字淡出、变形，还是化成点彩再重聚。 |
| 怎样用陪衬引导读拍？ | `object-group`、`vector-guide`、`cue-placement`、`cue-wipe-stepped` | 比较随字图形、句内符号和逐拍倒数，检查注音上方的空间。 |
| 双语字幕换句时保留什么？ | `puzzle-caption`、`object-group` | 看[花体标题和双语正文](../guides/objects.md)如何交替，拼图与分段柱如何跨句延续。 |

## 按视觉目标查找示例

- [basic_wipe.py](../../../examples/basic_wipe.py) — 柔和走字、扫描线、辉光与双重描边
- [bilingual_tracks.py](../../../examples/bilingual_tracks.py) — 在不同区域排布两条声部轨道
- [vertical_and_extrusion.py](../../../examples/vertical_and_extrusion.py) — 竖排歌词与立体标题
- [wgsl_material.py](../../../examples/wgsl_material.py) — 在实测行位放置 WGSL 装饰
- [prepared_preview.py](../../../examples/prepared_preview.py) — 从一个预编译场景导出多个时间窗口
- [path_morph.py](../../../examples/path_morph.py) — 圆形、方形与星形轮廓之间的形变
- [text_morph.py](../../../examples/text_morph.py) — 按字配对的乐句转场
- [stipple.py](../../../examples/stipple.py) — 用 `--effect` 单独套用前沿点彩主轨，直接运行脚本可看插图形变和扫后剥离。
- [timed_dissolve.py](../../../examples/timed_dissolve.py) — 跟随后第二个字的扫光消散，唱完后依次收尾

| 想做的效果 | 从这里开始 |
| --- | --- |
| 为双重描边的歌词填充扫色 | [走字与描边](../guides/karaoke-effects.md)，以及下方的 `gradient-outline-wipe` 画廊示例 |
| 分配声部、轮换歌词行、预留倒数 | [设计整曲歌词布局](../tutorials/karaoke-design.md) |
| 用图标标示起音，或让文字从固定切口滑入 | [计时与入场配方](../tutorials/effect-recipes.md) |
| 对照八种历史动效 | [动态研究](../tutorials/lyric-studies.md) |
| 留下残影、飘落花瓣、让粒子跟随扫色边界 | [粒子与残影](../guides/particles.md) |

## 整曲模板

### 内置卡拉 OK 特效组合

![四组歌词入场、高亮与退场特效的组合预览](../../examples/assets/karaoke-builtins.gif)

```sh
python -m kara_templater examples/karaoke.ass build/song.hook --effect examples/basic_wipe.py
python examples/bilingual_tracks.py
```

CLI 把文档传入 `build`。用整曲 ASS 替换示例文件，就能给所有计时歌词应用同一样式；主唱与和声在同一文件时按事件元数据筛选。

### 主唱与和声轨道

双轨脚本把同一组歌词分别放在上下区域，方便对照两套样式。让两个声部各唱各的歌词，见[主唱与和声教程](../tutorials/karaoke-design.md)。

## 自定义入场与计时动作

### 固定切口入场

![日语歌词从右向左滑出隐形切口](../../examples/assets/slit-reveal.gif)

歌词平移时，屏幕上的切口保持原位。[编写狭缝遮罩](../tutorials/effect-recipes.md#让乐句从狭缝中滑出显现)

### 无扫色卡拉 OK

![琥珀色小菱形在夜景画面上的中文歌词间跳跃](../../examples/assets/lyric-no-sweep.gif)

每次起音时，整个音节切换为琥珀色，菱形标记移到该音节的实测位置。[放置起音标记](../tutorials/effect-recipes.md#不用走字扫色也能标示节奏)

### 更多计时与动态脚本

[特效配方](../tutorials/effect-recipes.md) 给出了固定狭缝入场、无扫色起音标记、打字光标和尾字碎裂的写法。[动态研究](../tutorials/lyric-studies.md) 可用于比较脉冲、散开和残影在长音上的表现。

## 倒数与提示

### 对照导唱符摆位

![行内音量条和独立星形灯同时为歌词倒数](../../examples/assets/karaoke-signals.gif)

```sh
python -m examples.component_previews cue-placement build/cue-placement.hook
```

运行组件示例，对照同一套倒数灯在行内、行首上方和行首下方的效果。自定义图标可按实测行位添加计时矢量图形，并为图标预留空间。[注音与倒数](../guides/text-and-cues.md)

### 自定义猫爪倒数

四个爪印在第一拍前同时出现，轮到哪一拍，对应的爪印就先压扁，再在拍末消失。在 [paw_countdown.py](../../../examples/paw_countdown.py) 中设置第一个爪印的位置及每拍的秒数。

```sh
python -m examples.paw_countdown
```

## 矢量图形、渐变与自定义着色器

### 词组底框与装饰

![按实测范围绘制的词组底框、提示条与星芒](../../examples/assets/word-backgrounds.gif)

用歌词行的实测位置放置底框，再在前方添加提示条与星芒。见[场景对象与分组](../guides/objects.md)。

### 连续 GPU 渐变

![粉蓝渐变填充正在运动的歌词](../../examples/assets/gpu-gradient.gif)

先在组中放置底框，再添加文字；还可以为单个绘图指定一个已注册的材质。[场景对象](../guides/objects.md) · [色彩与材质](../guides/materials.md)

### 常用特效组合示例

从画廊中可运行的常用特效组合示例出发，按歌词和画面调整样式。打开组件预览，可以单独查看某项效果。

## 运行画廊组合

```sh
python -m examples.component_previews gradient-outline-wipe build/gradient.hook
```

| 示例 | 适用场景 |
| --- | --- |
| `scanline-and-glow` | 长音里需要清楚指示走字位置时使用。按正文字号调扫描线宽度和强度。 |
| `gradient-outline-wipe` | 在明暗镜头间保持字边清楚，同时用渐变突出已唱文字。按实际画面调整两层描边的配色。 |
| `ink-dust` | 暗墨细边配琥珀色走字，只有正文笔画扬起细粉。 |
| `mint-unwrite` | 浅蓝描线写入，薄荷绿扫完下一字才擦除前一字。 |
| `print-register` | 用错位朱红色版托住带墨纹的正文，注音只画一次。 |
| `oblique-fold` | 斜体正文和注音共轴折入折出，演唱中只让斜线扫过。 |
| `shape-handoff` | 单行位换句时沿用重字，其余字形依次变形。两句之间需要留出空隙。 |
| `lyric-badge` | 给当前词垫上随实测字宽变化的莓红底牌。 |
| `sweep-press` | 前沿穿过字心时正文向基线压低再回弹，注音不缩放。 |
| `lollipop` | 粗圆体、奶油白边、硬阴影与蓝扫粉，做出糖果贴纸的质感。 |
| `coral-italic` | 粗斜体、酒红偏移阴影与细珊瑚扫色，适合有推进感的唱段。 |
| `porcelain-mincho` | 象牙白明朝体、柔焦阴影与青瓷渐变，细笔画清楚，整体沉静。 |
| `cyber-neon` | 深靛蓝暗字面配霓虹青灯管边，走字点亮品红渐变、白色扫线与起音描边爆闪。 |
| `sakura-breeze` | 温润明朝体配暖金柔光前沿与樱粉渐变，音节起音飘落樱花瓣粒子。 |
| `gold-foil` | 宽字距明朝体、双层金边与斜向香槟金箔渐变，适合交响和剧场版片尾。 |
| `holo-prism` | 自定义 WGSL 全息彩虹材质随走字展开，并带流速、饱和度与光泽实时滑块。 |
| `retro-arcade` | 粗圆体双层漫画外框配硬阴影，用 `SwitchHighlight` 起音瞬间切色并弹出音符粒子。 |
| `winter-frost` | 冰雾蓝明朝体配宽柔边冰晶渐变、冷白微光与飘雪粒子，适合冬日抒情曲。 |
| `frosted-coral` | 半透明磨砂银灰明朝体柔边扫过珊瑚红辉光，配渐隐光学涟漪弧线，适合通透叠加风格。 |

下载任一画廊配方脚本，通过 `--effect` 用到自己的计时 ASS 字幕上。命令见画廊详情页。

## 下一步

- [教程](../tutorials/README.md)
- [组件预览与画廊搭配](component-coverage.md)
- [播放与渲染 Hook](../output/hook.md)
