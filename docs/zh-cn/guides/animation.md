# 动画与时间控制

先选动作的时钟。整行按显示窗口入场，音节在演唱时间换色，装饰还可以使用独立区间。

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
