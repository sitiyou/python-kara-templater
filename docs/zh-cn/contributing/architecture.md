# 架构概览

了解带时间轴的歌词和测量后的字形如何组成场景，并用于实时预览、着色器播放与标准 ASS 导出。修改库模块或公共接口之前，请先阅读本页。

Rust 核心读取 ASS 记录，规划场景依赖、父子可见区间及动画采样顺序。宿主回调根据捕获状态与进度计算各声明通道的值。

## 处理管线概览

```mermaid
flowchart LR
    A["ASS file"] --> D["Document"]
    P["Python construction"] --> D
    D --> L["Document text and lyric binding"]
    D --> T["Track configuration"]
    L --> S["Scene"]
    T --> S
    C["Custom objects and animations"] --> S
    S --> G["Shared evaluation and cached glyph coverage"]
    W["WGSL material functions"] --> N["Naga"]
    N --> Q["Assemble GLSL scene shader"]
    G --> Q
    Q --> B["GLSL + binary textures"]
    B --> P2["WebGL 2 live preview"]
    Q --> H["Standalone .hook package"]
    H --> R["mpv playback / FFmpeg rendering"]
    S --> O["Standard ASS Document"]
```

所有创作 API 共用一套单位体系，且不会改动调用方传入的源对象：

| 领域 | 单位与约定 |
| --- | --- |
| 原始 ASS `Line` 时间戳 | 整数毫秒 |
| `DocumentLyrics`、`Track`、`Scene`、动画、提示 | 浮点秒 |
| 布局、路径、裁剪、描边、模糊 | 脚本像素（`PlayResX` × `PlayResY`） |
| 不透明度（`Paint`、`VisualState`、对象组） | `0.0` 到 `1.0` |

## 共享文档与场景模型

- **`ass.py`**：按顺序保存 ASS 记录并序列化标准 ASS（`Document`、`Line`、`Record`、`Style`）。原始 `Line` 记录保留毫秒时间戳。
- **`document_text.py` 与 `document_lyrics.py`**：通过 Rust 事件解析和歌词投影生成带类型的正文、计时区间（`TimedTextSpan`）、注音（`RubyText`）和提示标记（`CueMarker`），并保留与原始记录的映射。导入的歌词会采用模板样式，同时保留原始标签用于筛选。`LyricSource` 既可以包装解析后的 ASS，也可以包装结构化的 `DocumentLyrics`。
- **`scene.py`**：定义 `Scene`、`TextObject`、`PathObject`、`ObjectGroup`、`AssDialogue`、`PreparedHook`，以及 `Scene.export()`、`Scene.export_resources()` 和 `Scene.ass` 入口。
- **`scene_animation.py` 与 `scene_evaluation.py`**：提供带类型声明的动画（`StateAnimation`、`AnimationSequence`、`ShaderMotion` 等）和可随机跳转的求值逻辑。Rust 确定依赖顺序、计算祖先的有效生命期，并安排各动画通道的捕获与叠加。`SceneEvaluator` 在世界坐标中组合对象组层级和引用依赖（`object_references.py`）。
- **独立的类型化扩展模块**：位于核心场景之外，包括 `geometry.py`、`group_geometry.py`、`path_geometry.py`、`path_boolean.py`、`path_layout.py`、`path_animation.py`、`path_motion.py`、`text_geometry.py`、`paint_fields.py`、`particles.py`、`cues.py` 和 `karaoke_cues.py`。
- Rust 场景索引按对象 ID 定位各分支内的节点，并检查包括原生字幕事件在内的重复 ID。工作进程可先传回歌词行根节点和已验证的层级。首次访问目标或扫色前沿时，接收进程一起还原这两项数据。子节点仍可按需读取。查询整行位置、按角色或标签选择歌词目标，以及计算 Hook 绘制顺序时都可直接使用层级索引。Rust 目标目录根据祖先节点和绘制别名筛选后代，并缓存仅按角色选择的结果。内置歌词行在调整显示时间和动画调度时可以复用目录。访问具体子节点、编辑子节点或序列化歌词行时才还原原有的子节点元组及共享对象引用。整曲 Hook 导出可在对应的绘制工作进程内还原歌词行。

## 歌词前端与内置特效

`lyrics/tracks.py` 中的 `build_lyric_scene` 负责编排多声部轨道（`Track`）的卡拉 OK 创作流程：

1. 从 `LyricSource` 输入中筛选各个独立的 `Track` 歌词流。
2. 测量歌词对象，并解析 `Track.effects` 中的计时规则。
3. 一次性构造可调用视觉对象，收集所有显式声明的视觉时间区间。
4. 为每条歌词流调用一次 `Layout.allocate`（`lyrics/placement.py`）分配行位置。
5. 将动画绑定到准备好的 `LyricLine`（`lyric_line.py`）目标上。

自定义回调可以返回 `line.schedule(...)`：动画工厂在声明时按区间解析一次，预留空间和最终别名绑定复用与 `Track` 规则相同的准备逻辑。可见性变化会保留显式的局部时钟起点，而不是重新构造工厂回调。`LyricScene` 把可供检查的 `LyricLinePlan` 挂到 `Scene` 上，且不覆盖导出逻辑。任意行数都共用同一分配器，自定义布局策略只需覆盖 `Layout.allocate`。源记录归属与同一源的视觉视图始终保持分离。

命令行默认预设（`__main__.py` 和 `_cli_preset.py`）基于同一套前端，使用预设排版和唱前/唱后着色规则。`--effect` 脚本只需导出 `tracks` 或 `build(document) -> Scene`；在导出之前，所有歌词都保持为可编辑的 `Scene` 对象。

Rust 的整轨入口位于 `native/core/src/pages/source.rs`。timed ASS 和结构化歌词共用歌词投影、正文和注音排版、显示区间计算及行分配逻辑。`portable_scene/track.rs` 根据排版结果编译进出场动画、音符脉冲、切色、斜向扫色、扫线、双描边和辉光。`cues` 模块会先按 BPM 生成倒数时钟，为行内提示分配正文与注音空间，然后把柱状、音量、灯号、扫色和文字提示编译到同一套绘制记录。可移植场景按绘制顺序组合独立排版的多条歌词轨、文字和可复用的矢量图形。浏览器模板也可以读取各行的字形、位置和时钟，自行编排动画、材质和提示图形。Python 的 `build_lyric_scene` 处理模板回调与自定义分配器。Rust 的 `particles` 模块按分配后的行时钟安排各音符和入退场的粒子。独立的 `particle` 和 `starBurst` 绘制对象使用相同的轨迹、轮廓和可见范围。桌面和 Wasm 共用多轨交接算法，按来源 ID、占位矩形和必需显示时间协调可见区间及进出场动画。

### 塑形、间距避让与走字

- `ObjectGroup` 承载变换层级、继承的不透明度与裁剪。
- `KaraokeRows` 按塑形后的字形墨迹和左右留白贴合单元格。字形局部着色与裁剪以落笔原点（pen origin）为准，它可能与单元格左边缘不同。
- 横排歌词通过 `ruby_layout/measured.rs` 传入塑形后的正文和注音单元格，每个字形保留落笔位置、墨迹框、缩放和样式。Rust 依次计算 Studio 字距、描边避让、注音基线和从右到左的镜像位置，返回最终落笔点、边界、前进宽度和来源单元范围。Python 据此构建可编辑字形，Wasm 通过 `placeMeasuredRows` 提供相同计算。
- `VectorGuide`（`Track.guide_symbols`，`lyrics/layout.py`）会在源字符处切分字体塑形段，用按 em 缩放的矢量路径和前进宽度替换原单元格，再执行避让与注音排版。它在动画绑定阶段仍作为普通歌词目标参与绑定，最后由共享叶子收集器（`_scene_tree.py`）连同着色层一起下沉为路径绘制，同时供给 Hook 与 ASS 导出。
- 歌词绑定会在注音、提示和分行之前，把 `Track` 的描边避让距离应用到塑形簇的墨迹边界上。每个簇保留累计附加距离，以便自动走字（扫色）按 `StudioSpacing` 主描边区间或原生字体前进宽度推进。
- `lyrics/highlights.py` 在塑形文本几何上测量走字进度。在 Studio 模式下，它测量字形加主硬描边，并在相邻单元格重叠时缩短终点；避让距离、次级描边和辉光绝不会拉长走字行程。`LyricHighlights` 会在内部预留装饰边缘过渡并下沉符合条件的线性裁剪，模板只需声明外观，无需为了模糊去手动补偿裁剪坐标或时钟。

可编辑歌词行与整轨编译共用 `unit_timing/clock.rs` 中的单元时钟。它根据实测墨迹，将注音的进度点对齐到对应的正文字形。`highlights/row.rs` 据此计算扫描线进度、重复演唱时的重置和逐音符着色。Python 将结果封装为可编辑的高亮对象，浏览器模板可通过 `planTimingHighlights` 取得同一行的结果。柔边纯色扫描线在兼容的擦除两侧共用着色效果；独立路径每次扫过只需一个着色器叠层，渐变色带则保留分条几何。

Rust 在 `highlights/paint.rs` 中计算裁剪留白、外描边宽度、光晕层级和扫色光晕的不透明度。Python 使用这些值构造可编辑字形。符合条件的内置歌词行在分配行位后会以紧凑的规划行（`lyrics/_planned_rows.py`）形式保留，仅持有根 `LyricLine`、已适配规则与高亮规划，直到模板访问其子节点、目标、前沿、后代引用或执行 ASS 导出时才按需物化为完整的 Python 对象树。在 Hook 导出期间，未被修改的规划行直接由 Rust 降级为可移植绘制（`portable_scene/planned_row.rs`、`output/hook/planned.py`），并通过分层片段链接按全局 `(layer, root_index)` 画家顺序与已物化绘制精确合并。Wasm 的编写接口使用同一着色方案，原生歌词轨也复用留白计算。并行构建歌词行时，工作进程预先登记已有的布局、时序和动画对象。新绘制对象保留 pickle 的引用关系，源对象引用还原到父进程中的原对象。

Rust 按分配后的可见窗口适配动态行规则与源歌词轨的转场。`bindings/row.rs` 按声明顺序将片段分配给目标，并让着色别名共用相同的片段序列。`timeline/bound.rs` 检查写入通道是否冲突、是否与状态引用重叠，以及局部片段的端点是否超出对象时钟。Python 保留不可变的动画元组和原动画对象。自定义文字构造函数与片段端点仍由宿主求值。

### 内置特效目录

`karaoke_effects.py` 将 `KaraokeEffects` 作为 `Track` 回调暴露出来，内部组合了 `LyricHighlights`、`LyricRule` 绑定以及普通粒子和路径节点。`_karaoke_motion.py` 和 `_karaoke_sprites.py` 存放私有的运动与图形配方，两者既不引入第二套时间线，也不直接编码 ASS。前沿与闪光别名共享源字形时钟，发射出的装饰粒子则拥有独立生命周期。

## 着色器编译与播放目标

`output/hook/portable.py` 把场景叶节点、共享矢量路径与动画层转换为可移植场景。`Scene.to_portable()` 提供可传给 Wasm 的描述。普通导出和预备导出共用 `portable_scene.rs` 编译器。实时查询时，宿主对当前可见对象的回调求值一次，再把几何和姿态交给同一编译器。二进制资源导出直接返回着色器、材质参数和已按行对齐的纹理。宿主负责文件写入和 Vulkan 着色器适配。每个编译线程按几何与覆盖率设置缓存最多 64 MiB 的光栅结果。`native/core/` 中的 Rust 核心负责行位和分页交接、跨轨显示窗口调整、动画时钟分段、连续动画编码、WGSL 材质及其关键帧参数编译、并行编译记录重定位、按绘制顺序组合覆盖平面、绑定共享绘制指令、建立分块时间索引、GLSL 组装与独立 Hook 封装。编译器为每个绘制对象绑定一次平面几何与着色数据，随后在各运动区间复用。Python 与 WebAssembly 调用同一批处理接口。`Scene.export_resources()` 写出着色器与二进制纹理。`Scene.preview()` 把这些资源嵌入离线 HTML 页面，与画廊共用 WebGL 2 播放器。`Scene.export()` 则把同一套着色器和数据打包给 libplacebo。

对于保存好的可移植场景，`PreparedPortableScene` 与 Wasm 的 `prepareDraws`、`prepareSceneJson` 会在 Rust 中保留展开后的场景。准备阶段解析依赖字体的文字轮廓，复制输入遮罩，并在 Rust 中为每个绘制对象的左闭右开生命期建立索引。查询区间或单个时刻时按原有绘制顺序返回可见对象。关闭原始字体后，仍可按选定区间编译时间索引、着色器和纹理图集。

桌面端编辑字形时，Rust 按字段声明重建内置文字、绘制状态和布局记录。未修改的字段保留原对象引用。新记录会丢弃旧的几何与时间线缓存，并运行对应的类校验。子类继续使用自己的构造函数。

Rust 为歌词目标的视觉子树和绘制别名建立索引。按角色、标签或显式身份选取目标时会排除已选祖先的后代，同时保留同一字形上的重复音符。规则时钟按目标顺序计算显示、音符和收尾锚点，包括逐个错开和复制图层的延迟。宿主在分配行之前用这些时钟调用动画工厂。

桌面端将已测量的字形轮廓以二进制格式直接交给 Rust。在场景请求中，具名路径数据位于像素遮罩之前。可移植 JSON 使用数值轮廓数组。桌面端导出较大场景时，可以并行光栅化未缓存的图形，再由编译器按绘制顺序排列纹理图集。

连续时间导出使用从曲首算起的秒数。每个图块按时间保存绘制列表的变化，着色器用指定时间查出当前列表，再对活跃绘制项求值。WebGL、libplacebo Hook 和 Vulkan 共用这些记录。需要 Python 解释器的回调可由宿主通过 `Scene.prepare_live_hook()` 在指定时刻求值，并按同一时间戳提交资源。首次实时查询会为绘制对象建立生命期索引，使用对象与各级父组的可见时间交集。后续查询跳过目标时间之外的子树，并按绘制顺序对活跃对象求值。详见[连续时间导出](../output/hook.md#连续时间导出)。

- **区间切分与运动**：每个叶子对象在生命周期、裁剪和动画边界处切分。已知运动区间保存端点变换与缓动；`RectangleKeyframes` 独立插值；`ShaderMotion` 着色器程序接收实例数据和片段时钟。继承的屏幕矩形轨道在后代之间共享，并按所属对象组的时钟求值；叶子裁剪则保留自身坐标空间及其在歌词走字中的作用。
- **WGSL 材质**：文本和路径对象上的 `MaterialClip` 按顺序应用。Naga（由核心链接 `native/wgsl/`）将每个不同的 WGSL 函数校验并转译为 GLSL ES 3.00，渲染器在计算完覆盖率之后再运行材质函数。材质的分派编号和 uniform 槽位按稳定顺序分配，着色器代码相同的窗口可以复用已链接的程序。每次绘制的调用列表保留模板声明的特效顺序。具名 `PaintInput` 会成为着色器 uniform，通过 `PreparedHook.material_inputs()` 和 `textures.json` 向预览宿主暴露名称和默认值。
- **覆盖率与描边**：Rust 光栅化填充轮廓，计算模糊和挤出效果，并裁切填充、阴影与描边遮罩。原生与 Wasm 目标都在 FreeType 的 26.6 定点网格上构造闭合圆角描边。普通轮廓由 fontdone 光栅化，大型轮廓使用共享的灰度扫描转换器，最多支持 FreeType 允许的 65,535 个输出点。重叠轮廓共同参与绕数计算。动态描边则在片元着色器中根据定位轮廓实时计算（`_contour_stroke.py`）。
- **稀疏分块时间线**：覆盖率遮罩按天际线算法打包进 `KARAMASK`（宽 2048 像素、最高 8192 像素），去重后的时间线、图块、曲线、材质和绘制记录打包进 `KARADATA` 浮点纹理。稀疏时间线按画家顺序索引 64×64 像素图块中的绘制项。每次绘制在多个覆盖率平面间共享变换、裁剪和不透明度；每个图块保留平面边界，并在按序合成前选择备用遮罩集。
- **开销校验与数据共享**：内置运动使用解析边界，未声明边界的几何着色器覆盖所有图块。曲线控制点、着色器参数、图块列表、材质和遮罩均跨实例共享存储。帧时钟与 GPU 资源由各播放端管理。各目标的用法见[预览与导出](../output/README.md)。

## 原生文本测量与 ASS 导出

Rust 将候选字形簇与整行整形结果逐个比对，验证字体回退、比例替代和连字能否独立绘制，并测量排版与墨迹范围，供歌词单元归属和扫色使用。原生端每次向 Rust 批量查询一段已塑形文字的控制点边界。两端共用同一套码点偏移和连字检查。

`text/measurement.py`（`text_extents`）、`text/layout.py`（`layout_document_text`）和 `_metrics.py` 封装了 C++17 扩展 `_text_native`（`native/metrics.cpp`）。Fontconfig 和 FreeType 选择主字体和回退字体。Rust 核心按字体、文字系统与双向层级分段，通过 rustybuzz 塑形并跨行定位字形。Rust 在字体坐标中分解 TrueType 和 CFF 轮廓，缩放前生成模拟粗体。模拟斜体先做剪切，再按 1/64 脚本像素取整。桌面宿主使用 FreeType 和 HarfBuzz 测量旧式字体格式。Wasm 宿主可按优先级提供多个 OpenType 字体。`text_extents` 会为每一行含字形墨迹的排版框加上 `style.outline` 边距；落笔定位使用未加边距的前进宽度；轮廓查询（`text_geometry.py`）返回脚本坐标中的闭合轮廓。 每个解释器拥有独立的 Rust 字体注册表（`native/text/`），负责注册字体优先级、缓存系统匹配结果和选择回退字体。读取传统字体格式时，Rust 为双向文字分组、定位 HarfBuzz 字形并计算行度量。桌面扩展提供 FreeType、HarfBuzz、FriBidi 和 Fontconfig 接口，两条文字路径共用 `native/font-geometry/` 的 ASS 文本规范化、亚像素舍入和闭合轮廓编码。

主字体在处理 ASS 换行、制表符和硬空格后，按首次出现的顺序返回缺少的 Unicode 码点。JavaScript 可通过 `face.missingCodePoints(text)` 查询。桌面宿主为这些码点查找系统字体和已注册字体。Rust 用选定字体的缺字符号计算字宽，需要轮廓时则报告缺失的源字符码点。

`output/ass_export.py` 实现 `Scene.ass`，即作为兼容性备选的标准 ASS 导出。它执行全场景预检、策略选择、确定性原生 ASS 下沉、源归属处理、报告生成（`AssResult`、`AssObjectReport`）和 `AssBudget` 预算检查。`AssDialogue` 在相同归属规则下保留已下沉的原始 ASS。所有 Python 回调都会在序列化之前求值，播放器收到的只是装在新 `Document` 中的普通 ASS，调用方持有的场景和源文档不会被修改。`_ass_preview.py` 和 `_raster.py` 使用 `aggdraw` 和 Pillow 在 CPU 上光栅化编译后的 ASS 绘制指令。

## 公共 API 边界

所有公共符号统一在 `kara_templater.__all__`（`kara_templater/__init__.py`）中声明。只有在模板作者确实需要时才新增公共导出，准备逻辑、下沉步骤和编译器内部结构一律保持私有。只要修改了公共签名或文档字符串，就运行 `uv run python -m tools.generate_reference` 重新生成 [API 参考](../../reference/README.md)。

## 下一步

- [检查与文档验证](checks.md)
- [配置开发环境](setup.md)
- [API 参考](../../reference/README.md)

### 定时特效组合

目标可分别声明前沿取样和跨越查询能力。一个 Cue 图标使用同一组节点身份管理唱前与唱后两片颜色。歌词目标保留字形绘制别名与高亮使用的投影。触发时刻取自排版几何和局部时钟，父级动画与跳播不会改变已绑定的时刻。

Rust 时间线调度器在每次跳播时确定捕获状态、保持与释放的通道以及叠加顺序。如果所有片段都是使用内置缓动的补间、滑动、淡入淡出或跳跃，Rust 会直接对声明的通道采样。对于自定义动画或缓动，Python 会按同一调度器给出的顺序执行回调。Wasm 通过 `prepareTimeline` 提供声明式求值，通过 `evaluateClips` 调度回调。

普通动画通道先给出基础姿态。组合操作按声明顺序读取当前姿态，并将结果传给后续操作。Hook 在适用时保留单曲线及独立着色器的编译路径。可移植的复合动作按 PTS 求值。无法转译的 Python 回调可局部采样。标准 ASS 在导出预检中判断能否用原生标签表示。

自定义位移的 WGSL 由内置 Naga 验证，同时生成带命名空间的 GLSL 函数与标量表达式指令。CPU 由这些指令求值并确定分块覆盖。模板可使用受支持的标量运算与 f32 参数写新的动作。[动画与时序](../guides/animation.md)
