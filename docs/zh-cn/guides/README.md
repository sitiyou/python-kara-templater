# 指南总览

按任务组织的指南覆盖了导入带时间轴的歌词、编写卡拉 OK 特效以及使用命令行工具。你可以先运行下面的最小模板了解整体流程，再按需查阅对应专题。

## 从带时间轴的 ASS 文件起步

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight

song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#FFE09A")))
scene = Scene(width=song.width, height=song.height).add(lead)
scene.export("build/karaoke.hook")
```

文档提供计时输入。每个轨道选择自己的声部，设置行位与外观。可再加一条带筛选条件的轨道，用于和声或译文。

## 歌词与排版

- [导入带时间轴的歌词](documents.md)
- [布置声部轨道](tracks.md)
- [编排注音与倒数提示](text-and-cues.md)
- [选择与注册字体](fonts.md)

## 特效

- [内置卡拉 OK 特效](karaoke-effects.md)
- [颜色与材质](materials.md)
- [动画与时间控制](animation.md)
- [场景对象与分组](objects.md)
- [图形、裁剪与遮罩](geometry.md)
- [粒子、副本与残影](particles.md)
- [卡拉 OK 特效](effects.md)
- [WGSL 着色器与自定义扩展](wgsl-and-extensions.md)

## 工具

- [命令行](cli.md)

## 下一步

- [核心概念](../concepts.md)
- [教程](../tutorials/README.md)
- [预览与导出](../output/README.md)
