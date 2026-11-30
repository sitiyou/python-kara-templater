# Architecture

Understand how timed lyrics and glyph measurements become a scene for live preview, shader playback, or ASS export. Read this guide before modifying library modules or public interfaces.

## Pipeline overview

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

All authoring APIs share one unit system and leave caller-owned inputs unchanged:

| Domain | Unit / convention |
| --- | --- |
| Raw ASS `Line` timestamps | Integer milliseconds |
| `DocumentLyrics`, `Track`, `Scene`, animations, cues | Floating-point seconds |
| Layout, paths, clips, outlines, blurs | Script pixels (`PlayResX` × `PlayResY`) |
| Opacity (`Paint`, `VisualState`, groups) | `0.0` to `1.0` |

## Shared document and scene model

- **`ass.py`** wraps the Rust ASS reader and writer, preserving ordered records for standard ASS (`Document`, `Line`, `Record`, `Style`). Raw `Line` records retain millisecond timestamps.
- **`document_text.py` and `document_lyrics.py`** expose the Rust event binder and lyric projection as typed Python views of text, timing spans (`TimedTextSpan`), ruby readings (`RubyText`), and cue markers (`CueMarker`) with source mappings. Imported lyrics adopt the template's styles while keeping original labels for selection. `LyricSource` wraps parsed ASS or structured `DocumentLyrics`.
- **`scene.py`** defines `Scene`, `TextObject`, `PathObject`, `ObjectGroup`, `AssDialogue`, `PreparedHook`, and the `Scene.export()`, `Scene.export_resources()`, and `Scene.ass` entry points.
- **`scene_animation.py` and `scene_evaluation.py`** provide typed animation declarations (`StateAnimation`, `AnimationSequence`, `ShaderMotion`, and friends) and seekable evaluation. Rust plans dependency order, intersects ancestor lifetimes and schedules captured and composed clip writes. Host functions sample the declared channels. `SceneEvaluator` composes group hierarchy and reference dependencies (`object_references.py`) in world coordinates.
- The Rust scene directory maps visual IDs to slots across retained branches and checks duplicates, including native dialogues. A worker can transfer the row root and its validated hierarchy before decoding its editable children. The receiver reads the targets and fronts together on first access. Reading either field preserves the deferred child stream. Root-only world queries, lyric role/tag selections and Hook painter ordering use that hierarchy. The Rust target catalog resolves ancestor and paint-alias coverage and caches role-only selections. Built-in lyric rows can reuse the catalog through visibility and scheduling changes. Resolving a descendant, editing children or serializing the row restores its original child tuple and shared object references. Full Hook exports can restore the relevant rows inside their drawing workers.
- **Independent typed extensions** sit alongside the core scene: `geometry.py`, `group_geometry.py`, `path_geometry.py`, `path_boolean.py`, `path_layout.py`, `path_animation.py`, `path_motion.py`, `text_geometry.py`, `paint_fields.py`, `particles.py`, `cues.py`, and `karaoke_cues.py`.

## Lyric frontends and built-in effects

`lyrics/tracks.py` implements `build_lyric_scene`, which orchestrates multi-track karaoke authoring:

1. Select independent `Track` streams from `LyricSource` inputs.
2. Measure lyric objects and resolve timing rules from `Track.effects`.
3. Construct callable visuals once and collect authored visual intervals.
4. Call `Layout.allocate` (`lyrics/placement.py`) once per stream to place lines.
5. Bind animations to the prepared `LyricLine` (`lyric_line.py`) targets.

Custom callables can return `line.schedule(...)`: animation factories resolve once per interval when declared, while reservation and final alias binding reuse the same preparation helpers as `Track` rules. Visibility changes keep explicit local clock origins rather than rebuilding factory callbacks. `LyricScene` attaches inspectable `LyricLinePlan` records to `Scene` without overriding export. Arbitrary row counts share the same allocator; custom placement policies override `Layout.allocate`. Source ownership and same-source visual views remain separate.

The CLI default recipe (`__main__.py` and `_cli_preset.py`) builds on this frontend with preset placement and before/after paint rules. `--effect` scripts export `tracks` or `build(document) -> Scene`; lyrics remain editable `Scene` objects until export.

The Rust source-track frontend in `native/core/src/pages/source.rs` uses the same lyric projection, shaped body and ruby layout, display padding, and row allocator for timed ASS and structured lyrics. `portable_scene/track.rs` compiles entry and exit movements, note pulses, switches, slanted wipes, scanlines, secondary outlines and glows from those placements. The `cues` module derives countdown clocks from the tempo and reserves body and reading space before pagination. Bar, volume, signal, wipe and text cues compile to the shared drawing format. A portable scene can combine independently laid-out tracks, text and reusable vector paths in painter order. Browser templates can also inspect the plan to supply their own motions, materials and cue visuals. Python's `build_lyric_scene` owns callable authoring and custom allocators. The Rust `particles` module places seeded note and transition bursts on the allocated row clock. Standalone `particle` and `starBurst` draws use the same trajectories, silhouettes and visibility bounds. The desktop and Wasm frontends share the cross-track handoff engine, including source identities, measured-box intersections, required-window conflicts and transition retiming.

### Shaping, clearance, and sweeps

- `ObjectGroup` carries transform hierarchy, inherited opacity, and clipping.
- `KaraokeRows` fits cells to shaped ink and side bearings. Glyph-local paint and clipping use the pen origin, which can differ from the cell's left edge.
- For horizontal lyrics, `ruby_layout/measured.rs` receives shaped body and reading cells with their pen positions, ink boxes, scales and per-glyph styles. It applies Studio spacing, outline clearance, ruby baselines and RTL reflection before returning the final pens, boxes, advances and source unit ranges. Python attaches these values to editable glyphs. The Wasm wrapper exposes the same operation as `placeMeasuredRows`.
- `VectorGuide` entries (`Track.guide_symbols`, `lyrics/layout.py`) split the font shaping run at the source character. Their em-scaled path and advance replace the cell before clearance and ruby placement while remaining a lyric target through animation binding. The shared leaf collector (`_scene_tree.py`) lowers them and their paint layers to path drawings for both Hook and ASS output.
- Lyric binding applies `Track` outline clearance to shaped cluster ink bounds before ruby, cues, and row allocation. Each cluster keeps cumulative extra distance so automatic sweeps follow `StudioSpacing` primary-stroke intervals or native font advances.
- `lyrics/highlights.py` measures wipe progress over shaped text geometry. In Studio mode, it measures the glyph plus primary hard stroke and shortens the endpoint where adjacent layout cells overlap. Clearance, secondary strokes, and glow never expand wipe travel distance. `LyricHighlights` reserves decorative edge transitions and lowers eligible linear clips internally so templates declare appearance rather than compensating for blur in coordinates or clocks.

Editable rows and source tracks share the unit clock in `unit_timing/clock.rs`. It aligns reading checkpoints with the measured ink of each host glyph. The row planner in `highlights/row.rs` uses that clock for scanline progress, repeat resets and per-segment colors. Python wraps the planned passes in editable highlights. Browser authors can request the same row with `planTimingHighlights`. A soft, solid-color scanline shares a tint across compatible wipe sides. Independent paths use one shader overlay per pass, while gradient bands retain their strip geometry.

Rust computes shared clipping clearance, secondary border widths, halo layer offsets and wipe blend opacities in `highlights/paint.rs`. Python materializes editable glyphs from these values. Eligible built-in rows remain as compact planned rows (`lyrics/_planned_rows.py`) after allocation, retaining their root `LyricLine`, fitted rules and prepared highlight plan while deferring full Python glyph-tree construction until children, targets, fronts or descendant references are accessed (or ASS export runs). During Hook export, untouched planned rows lower directly to portable draws in Rust (`portable_scene/planned_row.rs`, `output/hook/planned.py`) and merge with materialized draws in exact global `(layer, root_index)` painter order through layered fragment linking. The Wasm authoring wrapper exposes the same paint plan, and portable source tracks use its clearance calculation. For parallel row construction, workers share pre-existing layout, timing and animation objects through a seeded pickle memo. Newly created drawings preserve ordinary pickle identity and their source references resolve to the original parent objects.

Rust fits dynamic row rules and source-track transitions against the allocated display window. `bindings/row.rs` assigns each fitted clip to its targets in declaration order and interns identical schedules across paint aliases. `timeline/bound.rs` checks channel conflicts, reference writes and local clip endpoints against each object's clock. Python retains ordinary immutable animation tuples and the original animation objects. Custom text constructors and clip endpoints still run on the host.

### Built-in effect catalog

`karaoke_effects.py` exposes `KaraokeEffects` as a `Track` callable. It composes `LyricHighlights`, `LyricRule` bindings, and ordinary particle/path nodes. `_karaoke_motion.py` and `_karaoke_sprites.py` hold private motion and shape recipes; neither introduces a second timeline or encodes ASS. Front and flash aliases share the source glyph clock, while emitted ornaments keep independent lifetimes.

## Shader compilation and playback targets

`output/hook/portable.py` describes authored leaves, shared vector paths and motion layers for the Rust compiler. `Scene.to_portable()` exposes this description for transfer to Wasm. `portable_scene.rs` compiles it for both `Scene.export()` and `Scene.export_resources()`. Prepared exports use the same compiler. At a live query time the host evaluates active object callbacks once and passes their resolved geometry and pose to the compiler. The binary resource path returns the fragment shader, material metadata and row-aligned textures from the same compiled scene used for the standalone Hook. The host writes files and adapts the shader for Vulkan. Repeated exports cache up to 64 MiB of rasterized shapes per compiler thread, keyed by geometry and coverage settings. The prepared renderer also supports host-side callbacks and supplies object-level diagnostics. The Rust core in `native/core/` schedules row and page handoffs, resolves cross-track padding, partitions animation clocks and encodes continuous motions, compiles WGSL material functions and keyframed arguments, groups coverage planes in painter order, relocates worker records, binds shared draw commands and builds the per-tile timelines, assembles the GLSL renderer, and writes the standalone Hook. Within each draw, the compiler binds the plane geometry and paint once and reuses them across motion intervals. Python and WebAssembly call these same batch operations. `Scene.export_resources()` writes the shader and binary textures. `Scene.preview()` embeds those resources in an offline HTML player that shares its WebGL 2 code with the gallery. `Scene.export()` packages the same shader and data for libplacebo.

During desktop authoring, Rust rebuilds the declared fields of built-in text, paint and layout records when a glyph is edited. Unchanged fields retain their object identities. New records discard cached geometry and timeline samples and run their class validators. Subclasses keep their own constructors.

The native lyric binding catalog indexes each visual subtree and paint alias. Role, tag and explicit-identity selections suppress strict descendants while retaining repeated segments on a common glyph. The rule clock planner expands ordered selections into display, repeated-note or release anchors with stagger and copied visual delays. Host animation factories receive those clocks before allocation.

The desktop authoring wrapper passes measured glyph outlines directly to Rust as packed contours. Named path buffers precede the pixel masks in the binary scene request. The portable JSON representation retains numeric contour arrays. On desktop, large exports rasterize uncached shapes concurrently before the compiler places them into the atlas in painter order.

For a saved portable recipe, `PreparedPortableScene` and the Wasm `prepareDraws` and `prepareSceneJson` methods retain an expanded Rust scene. Preparation resolves font-dependent text outlines, copies input masks, and indexes half-open draw lifetimes in Rust. Window and point queries return matching leaves in painter order. Window exports can then build the selected time index, shader and texture atlas after the original font handles have closed.

Continuous exports use absolute song seconds. Each tile has a sorted timeline of changes to its draw list. The shader looks up the list at the supplied time and evaluates motion for its active draws. WebGL, the libplacebo Hook and the Vulkan wrapper share these records. For a Python callback that needs the interpreter, a host can request one instant from `Scene.prepare_live_hook()` and submit the returned resources with the same timestamp. On the first live query, the producer indexes drawable lifetimes after intersecting them with their parent groups. Later queries skip subtrees outside the requested time and evaluate active draws in paint order. See [Continuous-time export](../output/hook.md#continuous-time-export).

- **Span partitioning and motion**: each leaf splits at lifetime, clip, and animation boundaries. Known motion spans store endpoint transforms and easing; `RectangleKeyframes` interpolate independently; `ShaderMotion` programs receive per-instance data and the clip clock. Inherited screen-rectangle tracks are shared across descendants and evaluated on the owning group's clock, while leaf clips keep their own coordinate space and lyric-wipe role.
- **WGSL materials**: ordered `MaterialClip` entries on text and path objects are validated and translated to GLSL ES 3.00 once per distinct WGSL function by Naga (linked into the core from `native/wgsl/`). The renderer applies them after coverage calculation. Material dispatch IDs and uniform slots are assigned in a stable order so windows with the same shader code can reuse a linked program. The per-draw invocation list preserves the authored effect order. Named `PaintInput` values become uniforms; `PreparedHook.material_inputs()` and `textures.json` expose their names and defaults to preview hosts.
- **Coverage and strokes**: Rust rasterizes filled contours, filters blurred masks, composes extrusions, and crops fill, shadow and border planes. The native and Wasm targets construct closed round borders on FreeType’s 26.6 grid. They use fontdone for ordinary outlines and a shared grayscale scan converter for larger borders, up to the FreeType limit of 65,535 output points. Overlapping contours share one winding accumulator. Dynamic strokes evaluate in the fragment shader from positioned contours (`_contour_stroke.py`).
- **Sparse tiled timeline**: coverage masks use skyline packing in `KARAMASK` (2048 px wide, up to 8192 px high) and deduplicated timeline, tile, curve, material, and draw records pack into `KARADATA`. A sparse timeline indexes 64×64 tiled draws in painter order. Each draw shares its transform, clip, and opacity across coverage planes; tiles retain plane bounds and select alternate mask sets before compositing in order.
- **Work checks and deduplication**: built-in motions use analytic coverage. Unbounded geometry shaders are indexed in every tile. Curve knots, shader parameters, tile lists, materials, and masks share storage across instances. Each playback host owns its frame clock and GPU resources. See [Preview and export](../output/README.md) for target details.

## Native text measurement and ASS export

Rust verifies independently drawable clusters against the shaped full line, including fallback faces and proportional alternates. It also measures advance and ink ranges for lyric-unit ownership and wipes. The native host obtains positioned control hulls in one Rust call per shaped run. Both hosts use the same source offsets and ligature checks.

`text/measurement.py` (`text_extents`), `text/layout.py` (`layout_document_text`), and `_metrics.py` wrap the C++17 extension `_text_native` (`native/metrics.cpp`). Fontconfig and FreeType resolve the primary face and fallback fonts. The Rust core groups OpenType runs by face, script and bidirectional level, shapes them with rustybuzz and positions glyphs across lines. Rust decomposes TrueType and CFF outlines on the font-unit grid, applies synthetic weight before scaling, and shears synthetic italics before rounding coordinates to 1/64 script pixel. The interpreter-owned Rust registry in `native/text/` ranks registered faces, caches system matches and selects fallbacks. For legacy formats it groups bidirectional runs, positions HarfBuzz glyphs and measures lines. FreeType, HarfBuzz, FriBidi and Fontconfig are accessed through the desktop extension. Both text paths use `native/font-geometry/` for ASS text normalization, subpixel rounding and closed glyph contours. Wasm hosts supply an ordered stack of OpenType resources. `text_extents` pads each ink-bearing line's typographic box by `style.outline`; pen placement uses unpadded advances; shape queries (`text_geometry.py`) expose closed contours in script coordinates.

The primary face reports uncovered Unicode scalars in first-use order after normalizing ASS breaks, tabs and hard spaces. JavaScript exposes these as `face.missingCodePoints(text)`. On desktop the host resolves those scalars against the system and registered fonts. Rust measures the selected face’s missing-glyph advance and reports the source code point if a requested outline is missing.

`output/ass_export.py` implements `Scene.ass`, the standard ASS compatibility export. It runs whole-scene preflight, strategy selection, deterministic native ASS lowering, source ownership handling, reporting (`AssResult`, `AssObjectReport`), and `AssBudget` checks. `AssDialogue` preserves already-lowered ASS under the same provenance rules. Python author callbacks evaluate before serialization so players receive ordinary ASS in a new `Document`, leaving caller-owned scenes and sources intact. `_ass_preview.py` and `_raster.py` rasterize compiled ASS drawings on the CPU with `aggdraw` and Pillow.

## Public API boundary

All public exports are listed once in `kara_templater.__all__` (`kara_templater/__init__.py`). Export a symbol only when template authors need it; keep preparation, lowering, and compiler internals private. Regenerate the [API reference](../reference/README.md) with `uv run python -m tools.generate_reference` whenever a public signature or docstring changes.

## Next steps

- [Checks and documentation](checks.md)
- [Set up a development environment](setup.md)
- [API reference](../reference/README.md)

### Composing timed effects

A measured target exposes front sampling separately from arrival queries. A cue icon groups its waiting and sung ink under one stable ID. Decorated lyric targets retain their drawing aliases and the projection used by the highlighter. Arrival schedules use layout geometry and local clocks, so moving a parent or seeking the preview leaves the bound trigger times intact.

The Rust timeline scheduler resolves capture slots, holds, releases and composition order for each seek. When all clips are built-in tweens, slides, fades or jumps with built-in rates, Rust samples their declared channels directly. For custom animations or rates, Python evaluates the callbacks in the same scheduler order. Wasm exposes the declarative path through `prepareTimeline` and callback scheduling through `evaluateClips`.

Captured animation clips provide channel values. Ordered operations consume the resulting pose and the output of earlier operations at the same instant. Hook compilation retains the single-curve and shader paths where applicable. Portable composed motions run at PTS. Opaque Python callbacks can be sampled locally. Standard ASS decides native representability during its own preflight.

For portable custom offsets, the bundled Naga translator validates WGSL and emits both a namespaced GLSL function and a scalar expression graph. The latter evaluates bounds and CPU poses. New offsets require no renderer dispatch entry. The supported straight-line scalar operations and f32 parameters are documented in the [animation guide](../guides/animation.md#compose-actions-on-a-shared-front).
