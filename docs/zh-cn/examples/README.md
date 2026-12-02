# 示例脚本

先按想做的效果选择模板，再从仓库根目录运行对应命令，导出可以套用到自己歌曲上的 Hook。

## 按视觉目标查找示例

- [basic_wipe.py](../../../examples/basic_wipe.py) — 柔和走字、扫描线、辉光与双重描边
- [bilingual_tracks.py](../../../examples/bilingual_tracks.py) — 在不同区域排布两条声部轨道
- [vertical_and_extrusion.py](../../../examples/vertical_and_extrusion.py) — 竖排歌词与立体标题
- [wgsl_material.py](../../../examples/wgsl_material.py) — 在实测行位放置 WGSL 装饰
- [prepared_preview.py](../../../examples/prepared_preview.py) — 从一个预编译场景导出多个时间窗口
- [path_transform.py](../../../examples/path_transform.py) — 圆形、方形与星形轮廓之间的形变
- [text_transform.py](../../../examples/text_transform.py) — 按字配对的乐句转场

| 想做的效果 | 从这里开始 |
| --- | --- |
| 为双重描边的歌词填充扫色 | [走字与描边](../guides/karaoke-effects.md)，以及下方的 `gradient-outline-wipe` 画廊示例 |
| 分配声部、轮换歌词行、预留倒数 | [设计整曲歌词布局](../tutorials/karaoke-design.md) |
| 用图标标示起音，或让文字从固定切口滑入 | [计时与入场配方](../tutorials/effect-recipes.md) |
| 在同一句歌词上比较八种动作 | [动态研究](../tutorials/lyric-studies.md) |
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

### 行内音量条与独立星形指示灯

![行内音量条和独立星形灯同时为歌词倒数](../../examples/assets/karaoke-signals.gif)

```sh
python -m examples.component_previews count-in build/count-in.hook
```

对比紧邻正文的行内灯和独立摆放的提示。自定义图标可按实测行位添加计时矢量图形，并为图标预留空间。[注音与倒数](../guides/text-and-cues.md)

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

### 画廊搭配

用同一段计时歌词比较两组参数，再将选定的组合导出为 Hook。

## 运行画廊组合

```sh
python -m examples.component_previews gradient-outline-wipe build/gradient.hook
```

| 示例 | 观察重点 |
| --- | --- |
| `scanline-and-glow` | 停在最后一个音节的中间，观察唱前和唱后两种光晕如何过渡。试着调节扫描线的宽度和强度，比较文字的清晰度。 |
| `ruby-sweep` | 「星の声」中，「星」注作「ほし」，「声」注作「こえ」。缓慢拖过末尾的长音，对照「声」和「こえ」的扫色。 |
| `sweep-particles` | 每次起音都会产生一批星光。脚本固定了随机种子，重播和向后拖动时可以对照同一批星光的轨迹。 |
| `pulse-and-drift` | 拖过 1.2 秒和 1.4 秒的起音，观察文字放大和回落，再看最后一个音节之后整行如何滑出。 |
| `count-in` | 将时间拖到 0.8 秒查看行内提示灯。第一拍在 1.2 秒起唱，倒数使用之前的一秒。 |
| `wgsl-ribbon` | 停在色带经过字形的时刻。一次调整一个参数，然后用重置按钮与初始画面对照。 |
| `gradient-paint` | 渐变按局部像素定义。盯住同一字母的边缘看完一次上下浮动，颜色与字形保持对齐。 |
| `gradient-outline-wipe` | 第二层描边位于主描边外侧。在长音上暂停，查看唱前填充与唱后渐变之间的边界。 |
| `text-transform` | 每个字分别配对起始和目标轮廓。旧字形保持到 1.825 秒，新字形在 2.175 秒定形。拖到区间两侧可以看清首尾形状。 |

## 下一步

- [教程](../tutorials/README.md)
- [组件预览与画廊搭配](component-coverage.md)
- [播放与渲染 Hook](../output/hook.md)
