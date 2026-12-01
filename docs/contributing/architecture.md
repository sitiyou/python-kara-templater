# Architecture

Python and WebAssembly use the same Rust scene compiler and emit standalone
libplacebo Hooks.

| Area | Source | Responsibility |
| --- | --- | --- |
| Python authoring | [`kara_templater/`](../../kara_templater/) | `Document` reads ASS or holds structured lyrics. `Track` configures lyric layout and effects. `Scene` collects tracks, draws, groups, paths, and WGSL programs, then calls the Rust compiler through `_core.py`. |
| Layout and scene compiler | [`native/core/`](../../native/core/) | Parse timed lyrics, shape and place body text and ruby, coordinate track handoffs, and expand scenes into compiled draw records. Start at `src/portable_scene.rs` and `src/portable_scene/`. |
| Font handling | [`native/core/src/font/`](../../native/core/src/font/) and [`native/font-geometry/`](../../native/font-geometry/) | Shape and rasterize OpenType faces. Desktop system font discovery uses `fontdb`. WebAssembly uses supplied font bytes and collection indices. |
| WGSL | [`native/wgsl/`](../../native/wgsl/) | Validate WGSL and translate custom paint and motion to GLSL via Naga. |
| Hook packaging | [`shader.rs`](../../native/core/src/shader.rs), [`atlas.rs`](../../native/core/src/atlas.rs), [`hook_index.rs`](../../native/core/src/hook_index.rs) | Package shaders, glyph coverage, and spatial and temporal lookup data into the Hook. |
| WebAssembly binding | [`wrapper.mjs`](../../native/core/wrapper.mjs) | Load the Rust core, pass scene data and font faces, and return compiled bytes. |

Use `Scene.layout()` for Rust-measured coordinates and display windows during
authoring. Use `Scene.prepare()` to retain compiled scene data across export
windows and `Scene.export_portable()` to resolve desktop fonts for WebAssembly.
See the [scene reference](../reference/scenes.md) for the API.
