# 概览

`kara-templater` 读取带时间轴的歌词——通常是包含 `\k` 音节时长、可选注音（振假名）和倒数提示标记的 ASS 文件——让你用 Python 编写可复用的卡拉 OK 模板。原生渲染器和 WebAssembly 共用 OpenType 字形塑形、字形轮廓、歌词排版与 Hook 编译。JavaScript 包装器可接收带时间轴的歌词与字体字节，也可读取 Python 保存的可移植场景。[在浏览器中编译](output/hook.md#在浏览器中编译)

## 模板的基本结构

| 阶段 | API | 用途 |
| --- | --- | --- |
| 歌词与画布 | `Document`、`LyricSource` | 从 ASS 或结构化歌词取得计时与脚本坐标 |
| 声部 | `Track`、`SourceFilter` | 筛选各声部，设置排版、样式、高亮 |
| 组合 | `Scene`、`TextDraw`、`PathDraw`、`Group`、`Transform` | 将图形与动作叠加在排版后的轨道上 |
| 输出 | `export`、`export_portable`、`prepare` | 播放 Hook、在浏览器编译或分段渲染 |

## 文档导航

### 从这里开始

- [快速上手](getting-started.md) — 安装、编写模板并导出 Hook。
- [核心概念](concepts.md) — 了解时间单位、坐标和歌词的显示区间。
- [示例脚本](examples/README.md) — 按视觉目标选择可运行的示例。

### 教程

- [设计整曲歌词布局](tutorials/karaoke-design.md) — 编排双声部、注音与倒数。
- [为高亮添加自定义动画](tutorials/lyric-highlights.md) — 组合唱后颜色、光带和音节脉冲。
- [编写自定义动画](tutorials/custom-animation.md) — 用一段可复用的 WGSL 曲线移动错时星光。
- [特效配方](tutorials/effect-recipes.md) — 制作狭缝显现、打字计时和尾字碎裂。
- [动效对比研究](tutorials/lyric-studies.md) — 在短音和长音上对照八种动态研究。

### 指南

- [导入带时间轴的歌词](guides/documents.md)
- [布置声部轨道](guides/tracks.md)
- [编排注音与倒数提示](guides/text-and-cues.md)
- [选择与注册字体](guides/fonts.md)
- [内置卡拉 OK 特效](guides/karaoke-effects.md)
- [颜色与材质](guides/materials.md)
- [动画与时间控制](guides/animation.md)
- [场景对象与分组](guides/objects.md)
- [图形、裁剪与遮罩](guides/geometry.md)
- [粒子、副本与残影](guides/particles.md)
- [命令行](guides/cli.md)
- [卡拉 OK 特效](guides/effects.md)
- [WGSL 着色器与自定义扩展](guides/wgsl-and-extensions.md)

### 输出与参考

- [预览与导出](output/README.md)
- [播放与渲染 Hook](output/hook.md)
- [故障排查](output/troubleshooting.md)
- [Python API 参考](../reference/README.md)
- [模板创作技能](../../skills/kara-templater/SKILL.md) — 面向模板作者、随源码分发的卡拉 OK 模板编写技能文档。

### 开发者文档

- [开发指南](contributing/README.md) — 开发环境搭建、项目架构、检查与测试、文档站构建及发布流程。
