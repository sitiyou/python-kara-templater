# 架构说明

`kara-templater` v2.0 采用**单路径架构**：所有歌词解析、整形、注音排版、分页、高亮、扫描线、转场、WGSL 翻译、光栅化、图集打包和 `libplacebo` Hook 生成统一在纯 Rust（`native/core`）中实现，桌面原生库（`libkara_core.so` / `kara_core.dll` / `libkara_core.dylib`）与浏览器 WebAssembly（`kara_core.wasm`）共享 100% 相同的核心引擎。

## 分层结构

1. **极简 Python 前端（`kara_templater/`）**：
   - 不可变强类型 dataclass（`Document`、`Track`、`Scene`、`TextDraw`、`PathDraw`、`Group`、`Brush`、`Gradient`、`DrawGradient`、`Motion`、`ShaderPaint`、`ShaderMotion`、`VectorPath`、`PreparedScene`）。
   - 通过约 300 行的 `_core.py` 直接将整个场景序列化为 `portable_scene` JSON + 二进制负载交由 Rust 编译。
   - 不再维护重复的 Python 排版/特效引擎，也不再存在快/慢双路径回退。
2. **Rust 场景核心（`native/core/`）**：
   - `portable_scene/`：唯一场景展开与编译管线（`composition`、`track/*`、`layers/*`、`shapes`、`vector_shapes`、`particle`、`prepared`、`raster_cache`、`fonts`）。
   - `font/`：纯 Rust `rustybuzz` + `ttf-parser` + `unicode-bidi` + `fontdone`；非 `wasm32` 桌面目标内置 `font/system.rs`（`fontdb` + 目录 `mtime` 持久化元数据索引 + Name ID 1/16/4/6 扫描）与 `font/woff.rs`（`miniz_oxide` WOFF 1.0 解码），零 C 字体库依赖。
   - `material.rs` 与 `native/wgsl/`：内置 Naga 负责 `ShaderPaint` 与 `ShaderMotion` 的 WGSL→GLSL 翻译及位移包络计算。
   - `shader.rs`、`atlas.rs`、`hook_index.rs`：64×64 时空瓦片索引与独立 `libplacebo` Hook 打包。
3. **WebAssembly 宿主（`native/core/wrapper.mjs`）**：
   - 同一份 `portable_scene` 引擎编译至 `wasm32-unknown-unknown`，不含 `fontdb`/`miniz_oxide`，由调用方显式传入 OpenType 字体字节。
