# 编写自定义动画

让四颗星光沿波形穿过一行歌词。一个 WGSL 函数定义轨迹，每颗星使用自己的起始时间。

<!-- live-example id="wave-sparks" -->

## 让一排火花动起来

```python
from kara_templater import Brush, Color, Motion, PathDraw, Scene, ShaderMotion, Vec2, VectorPath

scene = Scene(width=480, height=240, end=3)
scene.register_motion(ShaderMotion("wave", """
fn offset(p: f32, height: f32) -> vec2<f32> {
    return vec2<f32>(100.0 * p, height * sin(p * 6.2831853));
}
""", arity=1))
spark = VectorPath.star(4, 8, 3)
for i in range(4):
    start = i * 0.12
    scene.add(PathDraw(spark, start, start + 2, position=Vec2(100 + i*28, 120),
                       brush=Brush(color=Color.hex("#ed92ba")),
                       motion=Motion.shader("wave", start=start, duration=2, parameters=(18,))))
scene.export("build/sparks.hook")
```

## 运动函数如何使用时间

两秒内 `p` 从 0 增至 1，横向经过 100 个脚本像素，同时完成一个正弦周期。绘图位置给出起点。每颗星的显示窗口和动作时钟一起错开，后出现的星才会从自己的起点开始。

## 定制这段动画

调整参数 18 即可改变振幅。将交替星形的振幅取反，可获得镜像波形。要把星光附着在歌词上，用 `scene.layout()` 读取实际行位和显示时间。[WGSL 示例](../../../examples/wgsl_material.py) 给每行都加了这样的装饰。

## 下一步

- [动画与时间控制](../guides/animation.md)
- [颜色与材质](../guides/materials.md)
- [动效对比研究](lyric-studies.md)
