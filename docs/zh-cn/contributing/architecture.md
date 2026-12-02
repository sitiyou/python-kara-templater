# 项目架构

Python 和 WebAssembly 共用同一个 Rust 场景编译器，输出独立的 libplacebo Hook。

| 模块 | 源码 | 职责 |
| --- | --- | --- |
| Python 编写接口 | [`kara_templater/`](../../../kara_templater/) | `Document` 读取 ASS 或保存结构化歌词，`Track` 配置排版与特效，`Scene` 组合轨道、绘制项、组、路径和 WGSL 程序，通过 `_core.py` 调用 Rust。 |
| 排版与场景编译 | [`native/core/`](../../../native/core/) | 解析歌词时序，整形并定位正文与注音，协调轨道交接，再展开场景、编译绘制记录。入口见 `src/portable_scene.rs` 和 `src/portable_scene/`。 |
| 字体处理 | [`native/core/src/font/`](../../../native/core/src/font/) 与 [`native/font-geometry/`](../../../native/font-geometry/) | 整形和栅格化 OpenType 字体。桌面用 `fontdb` 查找系统字体，WebAssembly 使用调用方提供的字体字节和字面索引。 |
| WGSL | [`native/wgsl/`](../../../native/wgsl/) | 通过 Naga 校验 WGSL，并将自定义材质和动作转换为 GLSL。 |
| Hook 打包 | [`shader.rs`](../../../native/core/src/shader.rs)、[`atlas.rs`](../../../native/core/src/atlas.rs)、[`hook_index.rs`](../../../native/core/src/hook_index.rs) | 将着色器、字形覆盖率和时空索引打包为 Hook。 |
| WebAssembly 绑定 | [`wrapper.mjs`](../../../native/core/wrapper.mjs) | 加载 Rust 核心，传入场景数据和字体，返回编译结果。 |

编写模板时，可用 `Scene.layout()` 查询 Rust 计算的坐标和显示时间窗，
用 `Scene.prepare()` 复用内部场景数据以分段导出，或用
`Scene.export_portable()` 为 WebAssembly 解析桌面字体。接口见[场景参考](../../reference/scenes.md)。
