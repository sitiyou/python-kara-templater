# 动画与时间控制

先选动作的时钟。整行按显示窗口入场，音节在演唱时间换色，装饰还可以使用独立区间。

<!-- live-example id="word-bounce" -->

## 整行与音节动作

行的进退场用 `TransitionPreset`；要跟随演唱的音节脉冲，用 `WipeHighlight(pulse="zoom", color=...)`。较长的入场应在第一个难唱音节前结束。换行拥挤时请检查实际显示区间。

## 按音符时长与字号缩放参数

扫描线宽度可用 `em(0.16)` 等相对长度，更小的注音会得到相应更窄的光带。自定义动作想持续半个音时，先用片段的结束秒数减去开始秒数，再乘 0.5。

## 内置动画、时间线与缓动

```python
from kara_templater import Keyframe, Motion, PathDraw, Scene, Vec2, VectorPath

scene = Scene(width=320, height=180, end=2)
jump = Motion((Keyframe(0, easing="smooth"), Keyframe(0.25, y=-18, easing="smooth"),
               Keyframe(0.5)))
scene.add(PathDraw(VectorPath.circle(8), 0, 2, position=Vec2(160, 90), motion=jump))
```

关键帧的时间是场景秒数。如果圆点在第 2 秒才出现并开始运动，第一个关键帧用 `Keyframe(2)`。第一个关键帧设定静止姿态，第二个让圆点上升 18 像素，第三个回到基线。关键帧上的缓动决定从该帧出发的区段。把这个动作绑定到 `Group`，组内的绘图就会一起上升和回落。

### 让字形在入场时回正

把下面的动作绑定到文字或路径上。每个字在原位从倾斜过渡到直立，全程只绘制一份轮廓。

```python
from kara_templater import Color, Keyframe, Motion

settle = Motion((
    Keyframe(0, skew_x=-0.26, fill=Color(213, 232, 255), border=0,
             outline=Color(255, 255, 255), easing="smooth"),
    Keyframe(0.35, fill=Color(47, 76, 122), border=1.5),
))
```

`skew_x` 和 `skew_y` 表示相对局部原点的错切系数。设为 `skew_x=-0.26` 时，原点上方 100 像素的点会向右移动 26 像素。省略时系数为零。

要让填色 `fill`、描边色 `outline` 或描边宽度 `border` 随时间变化，请在首帧给相应参数设定初值，后续帧省略时沿用上一次的值。颜色使用不透明 RGB，淡入淡出由 `opacity` 控制。组内的颜色和描边动画要绑定到具体绘图对象上。动态描边宽度只适用于屏幕空间描边，不能与立体挤出、可变模糊或自定义覆盖率同时使用。

### 逐词回弹与逆序退场

把原文按词拆成多个 `TextDraw`，让相邻词间隔一帧起跳。译文作为一个对象，跟随末词起跳。退场时反转原文的启动顺序，译文最后移出。

下面的示例使用 Noto Sans CJK JP。按 30 fps 从第 0 帧计数，`start` 和 `leave` 分别指定起跳帧和退场起始帧。`key` 把帧号换算成场景秒数。

```python
from dataclasses import replace
from kara_templater import Brush, Keyframe, Motion, Scene, TextDraw, Vec2

fps = 30
scene = Scene(width=800, height=240, fps=fps, end=3)

def add_word(text, x, y, start, leave, trace=False):
    def key(frame, dy, opacity=1):
        return Keyframe(frame / fps, y=dy, opacity=opacity)

    motion = Motion((
        key(start, 19, 0.35), key(start + 1, -2, 0.7),
        key(start + 6, -25), key(start + 11, 0),
        key(start + 13, 4), key(start + 18, -2), key(start + 24, 0),
        key(leave, 0), key(leave + 4, -30, 0.6), key(leave + 7, -26, 0),
    ))
    word = TextDraw(text, start / fps, (leave + 7) / fps, Vec2(x, y),
                    font="Noto Sans CJK JP", size=42, motion=motion)
    if trace:
        for offset in (-6, 0, 6):
            dy = 19 + offset
            faint = Motion((key(start - 2, dy, 0.018 / 3),
                            key(start - 1, dy, 0.052 / 3), key(start, dy, 0)))
            scene.add(replace(word, start=(start - 2) / fps, end=start / fps,
                              brush=Brush(blur=1.65), motion=faint))
    scene.add(word)

for i, text in enumerate(("夜風が", "星を", "運ぶ")):
    add_word(text, (245, 390, 510)[i], 90, 5 + i, 78 - i, trace=(i == 1))
add_word("夜风送来星光", 400, 158, 7, 79)
scene.export("build/word-bounce.hook")
```

在深色背景上逐帧看第二个词。第 4、5 帧只有虚影，第 6 帧清晰字形出现。三个模糊副本在竖直方向相隔 6 px，平分透明度，在清晰字形出现时同时结束。把 `trace` 改为 `False`，可以单独看位移动画。

`y` 的负值表示上移。每个词先上冲 25 px，回落时越过静止位置 4 px，再向上回弹 2 px。调整幅度时改这些位移值。调整节奏时改帧号，并保持关键帧时间递增。

### 缓动曲线

节拍标记需要匀速前进时使用线性插值。如果希望装饰物在半程时就接近终点，可为起始关键帧指定一组曲线节点。每对数字分别表示已用时间占比和已完成位移占比。下面的动作在前一半时间走完 85%。

```python
settle = Motion((Keyframe(0, easing=((0, 0), (0.5, 0.85), (1, 1))),
                 Keyframe(1, x=96)))
scene.add(PathDraw(VectorPath.circle(5), 0, 1, position=Vec2(36, 60), motion=settle))
```

## 编写 GPU 运动着色器

注册 `ShaderMotion`，其函数接受归一化进度，返回父坐标系下的像素偏移。使用 `Motion.shader` 按名绑定。[星光教程](../tutorials/custom-animation.md) 用一个程序复用正弦曲线。

## 让光标连续移过整句

让同一图形贯穿整句，并在每个音符交接处设置位置关键帧。这样光标跨越音符时会连续移动。遇到休止符，在休止开始和结束时使用相同位置即可停住。字符宽度不一时，用[布置声部轨道](tracks.md)中的实测音节位置替换示例位移。

```python
cursor = Motion((Keyframe(0), Keyframe(0.35, x=32), Keyframe(0.65, x=104),
                 Keyframe(0.85, x=104), Keyframe(1.6, x=176)))
scene.add(PathDraw(VectorPath.circle(4), 0, 1.6, position=Vec2(52, 136), motion=cursor))
```

## 采样与输出说明

Python 公式可以用 `sample_keyframes` 在一个短区间内采样。增加采样可更贴近急弯，同时也会保存更多姿态。用最终尺寸检查曲率最大的位置。能表示为偏移函数的运动可以直接在 GPU 上求值。

## 下一步

- [编写自定义动画](../tutorials/custom-animation.md)
- [颜色与材质](materials.md)
- [为高亮添加自定义动画](../tutorials/lyric-highlights.md)
