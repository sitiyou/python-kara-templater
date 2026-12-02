# Architecture

`kara-templater` v2.0 uses a **single-path architecture**: all lyric parsing, shaping, ruby layout, pagination, highlights, scanlines, transitions, WGSL translation, rasterization, atlas packing, and `libplacebo` Hook codegen live once in pure Rust (`native/core`), shared identically between desktop native (`libkara_core.so` / `kara_core.dll` / `libkara_core.dylib`) and browser WebAssembly (`kara_core.wasm`).

## Layers

1. **Thin Python frontend (`kara_templater/`)**:
   - Immutable, strongly typed dataclasses (`Document`, `Track`, `Scene`, `TextDraw`, `PathDraw`, `Group`, `Brush`, `Gradient`, `DrawGradient`, `Motion`, `ShaderPaint`, `ShaderMotion`, `VectorPath`, `PreparedScene`).
   - Serializes directly to the single `portable_scene` JSON + binary wire payload via `_core.py` (~300 lines of `ctypes`).
   - No duplicated Python layout/highlight/animation engine and no dual fast/slow fallback paths.
2. **Rust scene core (`native/core/`)**:
   - `portable_scene/`: single scene expander and compiler (`composition`, `track/*`, `layers/*`, `shapes`, `vector_shapes`, `particle`, `prepared`, `raster_cache`, `fonts`).
   - `font/`: pure-Rust `rustybuzz` + `ttf-parser` + `unicode-bidi` + `fontdone` shaping & outline rasterization; on non-`wasm32` desktop targets, `font/system.rs` (`fontdb` + persistent directory-mtime metadata index + Name ID 1/16/4/6 scanning) and `font/woff.rs` (`miniz_oxide` WOFF 1.0 decoding) resolve system and registered fonts with zero C font libraries.
   - `material.rs` & `native/wgsl/`: Naga-powered WGSL→GLSL translation for both `ShaderPaint` and `ShaderMotion` (with portable scalar IR bounds evaluation for tile coverage).
   - `shader.rs`, `atlas.rs`, `hook_index.rs`: 64×64 spatial-temporal tile index and standalone `libplacebo` Hook packaging.
3. **WebAssembly host (`native/core/wrapper.mjs`)**:
   - Compiles the exact same `portable_scene` engine to `wasm32-unknown-unknown` without `fontdb` or `miniz_oxide`; callers supply explicit OpenType font bytes.
