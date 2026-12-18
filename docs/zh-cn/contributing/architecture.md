# 项目架构

Python 和 WebAssembly 共用同一个 Rust 场景编译器，输出独立的 libplacebo Hook。

| 模块 | 源码 | 职责 |
| --- | --- | --- |
| Python 编写接口 | [`kara_templater/`](../../../kara_templater/) | `Document` 读取 ASS 或保存结构化歌词，`Track` 配置排版与特效，`Scene` 组合轨道、绘制项、组、路径和 WGSL 程序，通过 `_core.py` 调用 Rust。 |
| 便携场景编译 | [`compiler.py`](../../../kara_templater/compiler.py) | 编译序列化的场景，并为按窗口导出保留原生数据。公共包在调用方使用时加载编写和测量相关的类型。 |
| 排版与场景编译 | [`native/core/`](../../../native/core/) | 解析歌词时序，整形并定位正文与注音，协调轨道交接，再展开场景、编译绘制记录。入口见 `src/portable_scene.rs` 和 `src/portable_scene/`。 |
| 字体处理 | [`native/core/src/font/`](../../../native/core/src/font/) 与 [`native/font-geometry/`](../../../native/font-geometry/) | 整形和栅格化 OpenType 字体。桌面用 `fontdb` 查找系统字体，WebAssembly 使用调用方提供的字体字节和字面索引。 |
| WGSL | [`native/wgsl/`](../../../native/wgsl/) | 通过 Naga 将自定义材质、动作和内置粒子特效的 WGSL 校验并转换为 GLSL。 |
| Hook 打包 | [`shader.rs`](../../../native/core/src/shader.rs)、[`atlas.rs`](../../../native/core/src/atlas.rs)、[`hook_index.rs`](../../../native/core/src/hook_index.rs) | 将着色器、字形覆盖率和时空索引打包为 Hook。 |
| WebAssembly 绑定 | [`wrapper.mjs`](../../../native/core/wrapper.mjs) | 加载 Rust 核心，传入场景数据和字体，返回编译结果。 |

Cargo 在构建时编译内置粒子特效的 WGSL。内置着色器通过只读绑定访问 Hook 和两种浏览器预览后端
提供的场景记录纹理及字形蒙版图集。自定义材质 `ShaderPaint` 和动作 `ShaderMotion`
通过函数参数接收绘制上下文及特效参数。

编写模板时，可用 `Scene.layout()` 查询 Rust 计算的坐标和显示时间窗，
用 `Scene.prepare()` 复用内部场景数据以分段导出，或用
`Scene.export_portable()` 为 WebAssembly 解析桌面字体。接口见[场景参考](../../reference/scenes.md)。

排版检查和 Hook 编译共用交接排程。排程将各组的固定摆位投影到画布，并在组的
生效区间内调整轨道的显示窗口。组有空间运动或轨道声明为叠层时，轨道各自排
行并可与其他轨道重叠。同行变形在排定的窗口内绘制，无需为它预留跨轨空间。

引用同一个 `Document` 的轨道在便携场景的 `lyricSources` 中共用一份数据。
每条轨道通过 `sourceRef` 指向这份歌词，并各自配置选区、色彩、计时和排版。
编译器只解码一次共享源，各轨道准备时读取同一份歌词。
桌面编译和 `Scene.export_portable()` 都从同一份来源模型解析字体组合。
便携包给 WebAssembly 提供解析后的字体文件字节和字面索引。

## 排版后的歌词动画

轨道声明逐字或扫光绑定时，Python 一次向 Rust 请求排程后的测量结果。轨道路径、
选区和扫光通道相同的绑定共享只读测量数据。Python 按声明顺序执行回调，把每条
轨道的动作、材质和消散样式组合写入 `output.animations.definitions`。同轨的 `instances`
按顺序记录 `[sourceRecord, bodyStart, bodyEnd, at, definitionIndex]`。
正文范围左闭右开，启动时刻使用场景秒数，定义索引从零开始。
显式指定时长时，第六项记录秒数。此时关键帧使用归一化时间，不同时长可共享同一份定义。
所有回调都没有生成动画时，轨道省略这张表。

桌面与 Wasm 编译器通过源记录和正文范围定位排版字形，在静态效果之后应用各个实例。
每份关键帧定义只需准备一次，各实例按起点和时长平移、缩放时间。
整字消散按行和定义合并粒子，同步剥离扫光两侧的字面。粒子取消散起点的字形变换。
只有目标字形的末段绘制延长到动画明确指定的终点。测量结果、交接排程和其他行保持不变。
命名引用与绑定选区共用同一批测量。
省略着色器动作或材质的时长时，
取目标字形的演唱时长。字体、歌词、计时或排版有变化时需重新生成便携场景。

## 在浏览器中编写模板

运行 `uv run --no-sync python -m tools.build_wasm`，将生成的
`build/wasm/` 文件一起部署。在 Pyodide Worker 内，先将
`loadCore(wasmBytes)` 的返回值赋给 `globalThis.karaCore`，再用
`pyodide.unpackArchive(bytes, "zip")` 将 `kara_templater.zip` 解压到
Python 工作目录，最后导入 Python 包。Emscripten 下 `_core.py` 选择
`_wasm.py`，桌面 Python 使用 `_native.py` 和 ctypes。

在同步执行模板前加载所需字体。Wasm 实例负责按名称查找字体。两端共用场景遍历
逻辑，覆盖文字形状、歌词轨道、嵌套组和注音。在浏览器中填写明确的字体家族名
或 PostScript 名。找不到或无法唯一确定字体时会报错。为新的可信工程创建独立
Worker，清空字体库前先关闭预编译场景。
