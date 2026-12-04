# 特效配方

选择一个想调整的环节，如入场、起音或退场。在短乐句上运行配方，对照第一拍、长音和换句时的画面。

## 组合内置入场、高亮、退场与装饰

![四种内置入场、高亮与退场组合效果](../../examples/assets/karaoke-builtins.gif)

```python
from dataclasses import replace
from kara_templater import Color, Document, Glow, Scanline, Track, TransitionPreset, WipeHighlight, em

song = Document.load("examples/karaoke.ass")
gold = Color.hex("#ffe09a")
lead = Track(source=song, highlight=WipeHighlight(
    color=gold, feather=em(0.12), scanline=Scanline(width=em(0.16)),
))
```

```python
lead = replace(lead, transitions=TransitionPreset(enter="wave_in", exit="fade"),
               particles={"kind": "twinkle", "seed": 4})
```

## 不用走字扫色也能标示节奏

![琥珀色小菱形在夜街画面上的中文歌词间按节拍跳跃](../../examples/assets/lyric-no-sweep.gif)

在起音处切换整个音节的颜色。菱形位置取自排版后的音节中心，显示到当前片段结束。

```python
from kara_templater import Brush, Color, Document, PathDraw, Scene, SwitchHighlight, Track, Vec2, VectorPath

doc = Document.load("examples/karaoke.ass")
track = Track(source=doc, include_targets=True,
              highlight=SwitchHighlight(color=Color.hex("#ffe09a")))
scene = Scene(width=doc.width, height=doc.height).add(track)
diamond = VectorPath.polygon([(0, -6), (6, 0), (0, 6), (-6, 0)])
amber = Brush(color=Color.hex("#ffbf55"))
for row in scene.layout()["tracks"][0]["lines"]:
    rx, ry = row["position"]
    targets = row["targets"]["targets"]
    positions = {t["id"]: t["position"] for t in targets if t["role"] == "syllable"}
    for segment in targets:
        if segment["role"] == "segment":
            x, y = positions[segment["nodeId"]]
            for a, b in segment["timing"]:
                if b > a:
                    scene.add(PathDraw(diamond, a, b, brush=amber,
                                       position=Vec2(rx + x, ry + y - 44)))
scene.export("build/onsets.hook")
```

## 让乐句从狭缝中滑出显现

在每个字符最终墨迹外缘紧贴着放一道静止的隐形裁剪窗口，让字符在起唱前水平滑出并快速减速到位，呈现仿佛从画面切缝背后浮现的质感。

![日语歌词从右向左透过隐形切缝滑入就位](../../examples/assets/slit-reveal.gif)

```python
from kara_templater import Keyframe, MaterialClip, Motion, Scene, ShaderPaint, TextDraw, Vec2

scene = Scene(width=480, height=240, end=3)
scene.register_material(ShaderPaint("slit", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, edge: f32) -> vec4<f32> {
    return vec4<f32>(ink.rgb, ink.a * (1.0 - smoothstep(edge, edge + 1.0, ctx.screen.x)));
}
"""))
for i, ch in enumerate("星の庭へ"):
    x = 135 + 56*i
    scene.add(TextDraw(ch, 0, 3, position=Vec2(x, 120), size=48, font="Noto Sans CJK JP",
                       motion=Motion((Keyframe(i*0.08, x=64, easing="smooth"),
                                      Keyframe(i*0.08 + 0.36))),
                       materials=(MaterialClip("slit", arguments=(float(x+28),)),)))
scene.export("build/slit.hook")
```

## 用辉光残影衬托固定位置的歌词

入场和退场时，每个字形左右会出现辉光残影，中央正文保持清晰。

```python
from kara_templater import TransitionPreset
glow = TransitionPreset(enter="glow_in", exit="glow_out",
                        enter_duration=0.36, exit_duration=0.36)
lead = replace(lead, transitions=glow)
```

## 逐字打字显现并在唱后擦除

起唱前从左到右依次显现成形的字词单元，由一条细光标紧随最后一个可见字符移动；整行就绪后隐藏光标；唱完最后音节并短暂留白后，再沿原路径从右到左擦除。

```python
from kara_templater import PathDraw, Scene, TextDraw, Vec2, VectorPath

scene = Scene(width=480, height=240, end=3)
for i, ch in enumerate("夜空に響く"):
    at, until = 0.15 + i*0.09, 2.85 - i*0.09
    x = 126 + i*56
    scene.add(TextDraw(ch, at, until, position=Vec2(x, 120),
                       font="Noto Sans CJK JP", size=48))
    caret = VectorPath.rectangle(2, 48)
    for a, b in ((at, at+0.09), (until-0.09, until)):
        scene.add(PathDraw(caret, a, b, position=Vec2(x+27, 120)))
scene.export("build/typewriter.hook")
```

短示例使用等间距日文字符。比例字体或带注音的歌词请使用布局返回的位置。

## 让各音节从不同边缘切入汇合

用 `four_way_in()` 给歌词单元循环分配左、上、下、右四个起始方向。各单元带着注音同时滑入并渐显，在首音前一起到位。入场会按可用的时间缩短。

```python
from kara_templater import PhaseMotion, Slide, TransitionPreset, Vec2, four_way_in

vertical = PhaseMotion((Slide(Vec2(0, -0.7)), Slide(Vec2(0, 0.7))))
lead = replace(lead, transitions=TransitionPreset(
    enter="fade", enter_duration=0.48,
    enter_by_line={"verse": four_way_in(), "chorus": vertical},
))
```

把 `verse` 和 `chorus` 换成工程里的歌词行 ID。其余行沿用整轨淡入。`PhaseMotion` 也接受 `Motion` 关键帧或着色器，时间从 0 到 1，对应实际分配到的入场或退场窗口。

## 为唱前与唱后分别指定描边

在走字前沿同时切换填充色与描边色——例如唱前是白字配青色描边，唱后转为深蓝字配白色描边——并在两种状态下方都保留一层轻巧的深色阴影。当视频画面在暗部和近白高光之间频繁切镜时，双态描边能稳住可读性。

```python
lead = replace(lead, outline_color=Color.hex("#65d6f7"),
               shadow=Vec2(2, 2), shadow_color=Color.hex("#22192d"),
               highlight=WipeHighlight(color=Color.hex("#3757a5"),
                                       outline_color=Color.hex("#fffaf2")))
```

## 仅在唱完后打碎最后一个字符

长音期间保持尾字完整。唱完后，用互不重叠的局部坐标遮罩将同一文字的副本分成多带。每个副本各自移动并渐隐。

```python
from kara_templater import Keyframe, MaterialClip, Motion, Scene, ShaderPaint, TextDraw, Vec2
scene = Scene(width=480, height=240, end=3)
scene.register_material(ShaderPaint("shard", """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, lo: f32, hi: f32) -> vec4<f32> {
    let p = ctx.local.y + 0.25 * ctx.local.x;
    return vec4<f32>(ink.rgb, ink.a * select(0.0, 1.0, p >= lo && p < hi));
}
"""))
def glyph(text, x, start, end, **style):
    return TextDraw(text, start, end, position=Vec2(x, 120), size=64,
                    font="Noto Sans CJK JP", **style)
scene.add(glyph("夜", 200, 0, 3), glyph("空", 272, 0, 2))
for i, (lo, hi) in enumerate(((-1000, 18), (18, 40), (40, 1000))):
    scene.add(glyph("空", 272, 2, 3,
                    materials=(MaterialClip("shard", arguments=(float(lo), float(hi))),),
                    motion=Motion((Keyframe(2), Keyframe(3, x=(i-1)*32, y=18, opacity=0)))))
scene.export("build/shards.hook")
```

## 下一步

- [图形、裁剪与遮罩](../guides/geometry.md)
- [内置卡拉 OK 特效](../guides/karaoke-effects.md)
- [动效对比研究](lyric-studies.md)
