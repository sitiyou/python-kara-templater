# 编写与构建文档站点

编写双语指南、添加画廊与组件预览，并在本地构建 Astro 和 Starlight 文档站。

## 只记录当前版本

README、指南、API 参考和示例都以当前检出的代码为准。接口变更时，直接更新对应步骤、命令和示例，删除失效的用法，核对插图与说明仍符合实际效果。旧版本文档保存在对应 Git 标签或提交中；站点只构建和发布当前文档。

## 读者分层与双语目录

公开文档面向两类读者：

- **普通用户与模板作者**：`README.md`、`docs/`、`docs/zh-cn/`、`docs/reference/`、`examples/`，以及随源码包分发的模板创作技能 `skills/kara-templater/SKILL.md`。面向用户的指南应保持内容自足，让读者无需跳转开发配置页面即可安装、编写模板并导出 Hook。
- **开发者**：`docs/contributing/` 及其中文镜像 `docs/zh-cn/contributing/`，涵盖开发环境、项目架构、检查套件、文档站构建与发布流程。

所有公开文档都应仅依赖仓库内受版本跟踪的文件，保持完整自足。

英文源文档存放在 `docs/`，简体中文镜像以完全一致的相对路径存放在 `docs/zh-cn/`。自动生成的 [API 参考](../../reference/README.md)（`docs/reference/`）仅提供英文版；访问 `/zh-cn/reference/` 时，Starlight 会自动展示英文回退页面。

如果英文页缺少对应的中文页，或中文页缺少对应的英文页，`uv run --no-sync python -m tools.check_docs` 会直接报错。该命令同时校验本地链接和 API 参考是否最新。

编写站内链接时统一使用以 `.md` 结尾的相对路径：

- 英文页之间在 `docs/` 内使用相对路径互链。
- 中文页之间在 `docs/zh-cn/` 内链接到中文对应页面。
- 位于 `docs/zh-cn/` 子目录（如 `guides/`、`contributing/`）的中文页引用英文专属内容或仓库共享文件时，按真实路径解析：API 参考用 `../../reference/...`，共享媒体用 `../../examples/assets/...`，仓库根目录文件（如 `examples/`、`skills/`、`LICENSE`）用 `../../../...`。位于 `docs/zh-cn/` 顶层的页面少一层 `../`。

## 编写文档

每篇 Markdown 文档都要以一级标题开头。新写指南时，建议按下面的顺序组织：

1. **第 1 行**：`# 标题`——简短、面向任务。英文用句首大写（如 `Lay out vocal tracks`），中文用动宾短语且不加句号（如 `布置声部轨道`）。
2. **第 3 行**：一段 1–2 句的纯文本导语（不要放链接、行内代码、列表或图片），说明读者能完成什么任务以及何时阅读本页。构建时，420 个字符以内的纯文本首段可用作页面摘要。较长的首段或带格式的导语会保留在正文中。
3. **正文**：用 `##` 分节（建议 3–7 节，避免使用 `####`）。
4. **结尾**（可选）：`## Next steps`（中文为 `## 下一步`），放 2–4 个相关链接。

提示框使用 GitHub 告警语法，站点会自动转换为 Starlight 侧注，支持 `NOTE`、`TIP`、`IMPORTANT`、`WARNING`、`CAUTION` 五种类型，每页不超过 2 处：

```md
> [!NOTE]
> 用一两句话简洁说明约束或常见误区。
```

### 英文行文规范

- **读者画像**：熟悉带时间轴的 ASS（`\k` 标签）和基础 Python，但不一定了解图形学编程的卡拉 OK 字幕作者。
- **语气与结构**：使用第二人称、祈使句和现在时（写 "Add a `Track`"，不写 "One may add"）。先展示效果，再给代码，再说明可调参数；只有在容易踩坑的地方才解释原因。
- **清晰度**：每段只讲一个意思（不超过 4 句，每句约 25 词以内）。术语首次出现时给出定义或链接到[核心概念](../concepts.md)。面向用户的页面避免使用编译器内部术语（如 `lowering`、`frontend`、`provenance`、`semantic`、`contract`、`allocator`），除非公共 API 本身使用了该词，此时应用通俗语言解释。
- **API 与默认原则**：公共 API 名称用代码字体（`Track`、`Scene.export`），不要靠首字母大写强调普通名词。先介绍 WGSL 材质、Naga 转译和实时预览，在讲解 `.hook` 的播放与压制时再介绍 libplacebo。ASS 输入语法见[导入带时间轴的歌词](../guides/documents.md)。示例中省略可选参数，除非该参数正是演示重点。文档保持与具体编辑器和制作流程解耦。
- **排版与链接**：选项和对比用表格，操作步骤用列表，原理解释用正文；链接文字直接说明目标页面，不要写 "here" 或 "this page"。

### 中文行文规范

- 面向读者用“你”，语气直接、平实，书面语但不生硬；避免翻译腔（如“被……所”“进行……操作”“对于……来说”）。
- 按中文习惯重新组织句子，不要逐字直译；信息与英文版等价，代码块保持完全一致（仅说明性注释可译为中文，不要改动标识符或测试依赖的字符串）。
- 中英文、中文与数字之间加半角空格；中文语境使用全角标点；代码、API 名称、命令和文件名保留英文并用代码格式。
- 标题用动宾短语且不加句号，链接文字描述目标页面。

### 术语表

| English | 简体中文 |
| --- | --- |
| karaoke | 卡拉 OK |
| timed lyrics / timed ASS | 带时间轴的歌词 / 带时间轴的 ASS |
| syllable / timed unit | 音节 / 计时单元 |
| karaoke wipe / sweep | 走字（扫色） |
| highlight | 高亮 |
| before / after fill | 唱前填充 / 唱后填充 |
| held note | 长音 |
| line | 歌词行 |
| ruby / reading | 注音 / 读音（日语语境可写“振假名”） |
| vocal / lead / harmony | 声部 / 主唱 / 和声 |
| `Track` | `Track`（声部轨道；首次出现时说明） |
| `Document` | `Document`（歌词文档） |
| `Scene` | `Scene`（场景） |
| Hook | Hook（libplacebo 着色器 Hook） |
| count-in / cue | 倒数 / 提示 |
| entry / exit | 入场 / 退场 |
| effect / preset / template | 特效 / 预设 / 模板 |
| material / paint | 材质 / 着色 |
| fill / outline / shadow / glow | 填充 / 描边 / 阴影 / 辉光 |
| gradient | 渐变 |
| clip / mask | 裁剪 / 遮罩 |
| particle | 粒子 |
| easing | 缓动 |
| keyframe | 关键帧 |
| canvas / script resolution | 画布 / 脚本分辨率（PlayRes） |
| render / renderer | 渲染 / 渲染器 |
| frame rate | 帧率 |
| budget | 预算（资源上限） |

## 本地构建与预览

安装[开发工具](setup.md)、Node.js 26 或更新版本、DejaVu Sans、Noto Sans CJK JP 和 Noto Serif CJK JP。构建棒棒糖预览还需要安装[持续集成使用的 Zen Maru Gothic Black](https://raw.githubusercontent.com/googlefonts/zen-marugothic/553c872b216d1290e2902a466edcdc9682f0df6a/fonts/ttf/ZenMaruGothic-Black.ttf)。笔画显影示例使用 [Pinyon Script](https://raw.githubusercontent.com/google/fonts/0b47e1b08b50836ad94e35c361000614cc7b1aa6/ofl/pinyonscript/PinyonScript-Regular.ttf)。

```sh
uv run --no-sync python -m tools.check_docs
uv run --no-sync python -m tools.build_wasm
npm --prefix site ci
npm --prefix site run build
uv run --no-sync python -m tools.check_docs_site
node site/check-previews.mjs
node site/check-editor.mjs
npm --prefix site run preview
```

产物 `build/docs-site/dist/` 是静态目录，本地提供该目录即可检查发布效果。浏览器通过共享的 Wasm Worker 编译进入视口的示例。预览按屏幕像素密度绘制，倍率最高取 2×。详情播放器至少保留场景尺寸。卡片共用透明的 GPU 绘制层，帧率下降时最低降至 1×。构建程序按源字体的字面生成子集，仅保留示例使用的字符。中英文页面、卡片、详情播放器和组件弹窗共用这些场景和字体地址。编辑 Astro 和 CSS 时可以使用开发服务器；修改指南和示例场景后重启以重新生成内容。

动态卡片在可见面积达到 40% 时循环播放，目标为 24 fps，悬停时为 30 fps，高负载时可降到 15 fps。缩略图按网格宽度和视口高度估算绘制面积，在 1× 到 2× 之间选择倍率，目标约为 150 万像素。主预览独立计时，展开工作台后暂停卡片。组件库和画廊共用播放偏好，首次访问遵循系统的「减少动态效果」设置。验证滚动和筛选时分别测试播放和暂停，并区分首次编译着色器和命中缓存的情况。

## 选择预览放在哪里

用 `group` 决定卡片在组件库中的位置。把同一类效果放在一起比较，例如「入场」同时展示直接切换、整行淡入和斜轴折页。用 `kind` 标注读者能复用的内容，供搜索和目录维护使用。

- **组件库**收录能独立控制的基础能力和可直接调用的效果预设。例如位移与透明度是基础能力，笔画显影预设则封装了笔芯、笔尖和细连笔的显现顺序。
- **用法示例**讲解怎样组合已有能力。组件库中的示例卡片可以演示一个动作，实验室适合逐步拆解或对照参数。[逐词回弹与逆序退场](../guides/animation.md#逐词回弹与逆序退场)用关键帧错开起跳时间，再叠加短暂的模糊副本。这样的组合无需另设预设。
- **特效画廊**收录能直接替换歌词和计时的完整配方。给出字体、配色、排版、入退场和换句安排。例如讲解如何用位移和遮罩实现渐进擦除时，只需保留一行字。「晴蓝走字」同样只用一行字，提供了完整的入场、音节扫色和退场，可以直接加载计时歌词。

逐帧检查入场时，先定位清晰字形出现的第一帧，再看前后各两帧。用深色背景检查微弱虚影，确认清晰字形出现时副本已结束。比较同一区域的亮度、轮廓和位置。即使总亮度相近，模糊边缘也可能不同。

## 向画廊添加效果组合

在 [component_previews.py](../../../examples/component_previews.py) 中添加场景工厂并登记到画廊。在 [gallery.toml](../../../docs/examples/gallery.toml) 填写 ID、组件 ID、静止画面时刻、关联指南和双语说明。用 `related` 列出以不同机制实现相近视觉目标的配方 ID。构建程序生成下载脚本，以及卡片和详情播放器共用的便携场景。请在双语页面检查代码并拖动进度条核对。

## 添加组件

在 [components.toml](../../../docs/examples/components.toml) 添加双语条目，并在示例脚本中实现同一 ID。对照变体沿用相同的文字和计时。用组件场景的 `start` 和 `end` 框住目标动作。动画卡片会在首帧和末帧各停留约四分之一秒。目录中的可选字段 `still` 按场景的绝对秒数选取静止画面。发布前核对静止画面和循环动画。见[组件预览](../examples/component-coverage.md)。

用 `kind` 区分基础能力（`primitive`）、效果预设（`preset`）和用法示例（`example`）。`uses` 只引用基础能力。字幕实验室的案例单独登记在 `docs/examples/caption-studies.toml` 和 `CAPTION_STUDIES`，完整配方放在画廊。

用 `static = true` 标记静态卡。每个组件和画廊配方都需要至少一个可调参数。构建时会验证修改字面量是否会改变场景，并把生效的参数提取为 Python 变量。新增参数类型时，同步更新 `tools/live_examples.py` 中的 `editable_source` 和 `site/src/lib/editor.js` 的双语标签。新配方还要在 `GalleryIndexPage.astro` 中指定分类。未指定 `still` 时，静态卡取首帧，动画卡取中点。可用 `aliases` 补充双语标题和说明未涵盖的常用搜索词。

修改任一目录后运行 `python -m tools.generate_coverage`，从组件与画廊的关联重新生成两份覆盖表。再运行 `python -m tools.check_docs` 检查内容。

## 嵌入可编辑的 Python 示例

在中英文指南的相同位置插入一行 `<!-- live-example id="stipple-wake" -->`，并在正文中保留普通代码或脚本链接。可选的 `compare="highlight-dust"` 指向同步播放的第二个示例。两边使用同一时间轴。站点在示例进入视口时加载默认场景，首次编辑时才加载 CodeMirror 和 Pyodide。

组件和画廊沿用目录 ID。独立教程从 Markdown 的 Python 代码块生成，按顺序在 `tools/live_examples.py` 的 `lessons` 中登记。检查双语代码和场景起止时间。历史截图和动图通过 `MEDIA_EXAMPLES` 关联可编辑实验，原始媒体保留作对照。构建后查看 `build/docs-site/live-coverage.json`。

编辑器检查默认以无头模式运行 Chromium，可用 `CHROMIUM` 指定可执行文件。安装 DejaVu Sans 后运行 `LOCAL_FONTS=1 node site/check-editor.mjs` 可额外检查本机字体，无需桌面或 Xvfb。测试只在临时浏览器上下文中对回环站点预授权，关闭后失效。设置 `HEADED=1` 可在桌面上观察测试过程。GPU 性能和帧间隔需在目标显示环境中单独测量。

### 验证两种预览后端

构建后在有 GPU 的开发机上运行 `npm --prefix site run check:renderers`。测试分别强制指定 WebGPU 和 WebGL 2，各自启动临时 Chromium 进程并传入 `--enable-gpu`。WebGPU 启用 Vulkan，WebGL 2 用 ANGLE 的 OpenGL 后端。指定的后端不可用时直接报错。另用 `node site/check-editor.mjs` 模拟无适配器环境，验证自动回退到 WebGL 2。

文档站默认申请硬件 WebGPU 适配器和设备，在工作线程中将场景着色器转成 WGSL。初始化失败时，控制台会记录使用 WebGL 2 的原因。Linux RDNA 4 环境下的画廊测试曾触发 GPU 队列重置，因此自动模式在该组合上使用 WebGL 2。可通过 `canvas.dataset.renderer` 检查实际后端。查询参数 `renderer=webgpu` 和 `renderer=webgl2` 用于强制指定后端。着色器错误和设备丢失会明确报告，不自动切换后端重试。

## 部署到 GitHub Pages

文档工作流在拉取请求中检查静态站，向 main 推送后通过检查才发布。GitHub Pages 的发布源选择 Actions。本地构建与校验均设置 `DOCS_BASE=/python-kara-templater/` 即可复现项目子路径。

## 下一步

- [检查与文档维护](checks.md)
- [搭建开发环境](setup.md)
- [示例脚本](../examples/README.md)
