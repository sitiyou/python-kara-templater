# WGSL 着色器与自定义扩展

自定义扩展与内置轨道共用同一条 Rust 管线，桌面端与 WebAssembly 行为完全一致。

## 自定义 WGSL 片段材质（`ShaderPaint`）

注册签名为 `fn shade(material: vec4<f32>, ctx: KaraPaintContext, ...args) -> vec4<f32>` 的 WGSL 函数，再通过 `MaterialClip` 绑定到绘制项；传入 `PaintInput` 可在生成的 Hook / Vulkan 元数据中暴露实时可调 uniform，标量/向量字面量则直接打包进着色器数据表。

## 自定义 WGSL 运动（`ShaderMotion`）

通过 `scene.register_motion(ShaderMotion(name=..., wgsl=..., arity=...))` 注册签名为 `fn offset(p: f32, ...args) -> vec2<f32>` 的 WGSL 位移函数，并用 `Motion.shader(name, parameters=(...))` 绑定到绘制项或分组。Rust 侧使用 Naga 将其翻译为 GLSL，同时对标量 IR 求值以自动计算精确的 64×64 瓦片覆盖包络。

## 基于排版结果的自定义绘制与曲线采样

- 调用 `scene.layout()`（或 `layout_tracks([...])`）获取 Rust 计算出的精确行、音节、字形位置与显示时间窗；
- 在同一个 `Scene` 上自由追加 `PathDraw`（`VectorPath`）、`TextDraw`、`DrawGradient`、`Extrusion` 或 `Group`；
- 使用 `sample_keyframes(fn, start, end, fps=60.0)` 将任意 Python 曲线函数采样为声明式关键帧。
