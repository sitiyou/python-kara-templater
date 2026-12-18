# Architecture

Python and WebAssembly use the same Rust scene compiler and emit standalone
libplacebo Hooks.

| Area | Source | Responsibility |
| --- | --- | --- |
| Python authoring | [`kara_templater/`](../../kara_templater/) | `Document` reads ASS or holds structured lyrics. `Track` configures lyric layout and effects. `Scene` collects tracks, draws, groups, paths, and WGSL programs, then calls the Rust compiler through `_core.py`. |
| Portable compilation | [`compiler.py`](../../kara_templater/compiler.py) | Compile serialized scenes and retain native data for windowed exports. The public package loads authoring and measurement types when a caller requests them. |
| Layout and scene compiler | [`native/core/`](../../native/core/) | Parse timed lyrics, shape and place body text and ruby, coordinate track handoffs, and expand scenes into compiled draw records. Start at `src/portable_scene.rs` and `src/portable_scene/`. |
| Font handling | [`native/core/src/font/`](../../native/core/src/font/) and [`native/font-geometry/`](../../native/font-geometry/) | Shape and rasterize OpenType faces. Desktop system font discovery uses `fontdb`. WebAssembly uses supplied font bytes and collection indices. |
| WGSL | [`native/wgsl/`](../../native/wgsl/) | Validate and translate custom paint, motion and built-in stipple WGSL to GLSL via Naga. |
| Hook packaging | [`shader.rs`](../../native/core/src/shader.rs), [`atlas.rs`](../../native/core/src/atlas.rs), [`hook_index.rs`](../../native/core/src/hook_index.rs) | Package shaders, glyph coverage, and spatial and temporal lookup data into the Hook. |
| WebAssembly binding | [`wrapper.mjs`](../../native/core/wrapper.mjs) | Load the Rust core, pass scene data and font faces, and return compiled bytes. |

Cargo compiles the built-in stipple WGSL library at build time. Its read-only
bindings expose the packed scene records and glyph mask atlas that the Hook
and both browser preview backends already provide. Custom `ShaderPaint` and `ShaderMotion`
receive their rendering context and parameters through function arguments.

Use `Scene.layout()` for Rust-measured coordinates and display windows during
authoring. Use `Scene.prepare()` to retain compiled scene data across export
windows and `Scene.export_portable()` to resolve desktop fonts for WebAssembly.
See the [scene reference](../reference/scenes.md) for the API.

Layout inspection and Hook compilation use the same handoff scheduler. It
projects fixed group placements to the canvas and fits track display windows
within group lifetimes. Tracks in spatially animated groups and tracks declared
as overlays keep their internal row schedules and may overlap other tracks.
Row morphs are drawn in their scheduled windows without reserving cross-track space.

Tracks that share the same `Document` write one entry to the scene's
`lyricSources` array. Each track references it by index with `sourceRef` and
keeps its own selection, paint, timing, and layout settings. The compiler
decodes shared sources once and borrows their lyrics during track preparation.
The desktop compiler and `Scene.export_portable()` both resolve font stacks
from this source model. The portable bundle carries the resulting face bytes
and indices for WebAssembly.

## Fitted lyric animations

When a track has glyph or sweep bindings, Python requests fitted measurements
from Rust in one batch. Bindings with the same track path, span and sweep
channel share immutable measurements. Python runs callbacks in declaration
order. Each track stores distinct combinations of motion, material and dissolve style in
`output.animations.definitions`. Its ordered `instances` contain
`[sourceRecord, bodyStart, bodyEnd, at, definitionIndex]`. The body range
is half-open, the start time is in scene seconds and the definition index
is zero-based. A sixth value sets the fitted duration in seconds. Such instances
use normalized keyframes and share a definition across different lengths.
The track omits the table when no callback emits an animation.

The native and Wasm compilers match each target to a shaped body cell by
record and range. They apply the instances after static effects. Keyframe
layers are prepared once per definition and shifted and scaled for each instance.
Whole-glyph dissolves share a particle batch per line and definition. The
compiler applies the peel to both sides of the highlight. Emitted particles
use the glyph transform sampled at the start of the peel. Only the final
draws for an animated cell extend to its explicit finish. Neither measurements
nor other rows change. Named references share the same measurement batch.
Omitted shader and material durations come from the target's singing interval.
Rebuild the portable scene after changing fonts, lyrics, timing or layout.

## Browser authoring

Build with `uv run --no-sync python -m tools.build_wasm`. Serve the resulting
`build/wasm/` files together. In a Pyodide worker, assign the result of
`loadCore(wasmBytes)` to `globalThis.karaCore` before importing the Python
package. Unpack `kara_templater.zip` into the Python working directory with
`pyodide.unpackArchive(bytes, "zip")`. On Emscripten, `_core.py` selects
`_wasm.py`. Desktop Python uses `_native.py` and ctypes.

Load all requested faces before synchronous template execution. Font names
resolve inside the Wasm instance. Both platforms use the same scene traversal
for text shapes, tracks, nested groups and ruby. Use an explicit family or
PostScript name in the browser. A missing or ambiguous face raises an error.
Use a fresh worker for a new trusted project and close retained scenes before
discarding the font registry.
