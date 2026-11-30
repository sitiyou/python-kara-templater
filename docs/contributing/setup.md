# Set up a development environment

Install the native libraries, Rust toolchain, and Python check tools required to build kara-templater from source. Use this guide when working from a repository checkout instead of a prebuilt wheel.

## Prerequisites

Building from source requires Python 3.12 or later, a C++17 compiler, and Cargo with Rust 1.87 or later:

- **Native text extension** (`kara_templater._text_native`): links the Rust desktop font registry and layout engine from `native/text/` with FreeType, HarfBuzz, FriBidi, and Fontconfig (`libpng` is also required by FreeType/Pillow builds).
- **Rust scene core** (`native/core/`): the Python package loads the native library for lyric scheduling, tile indexing, shader translation and Hook packaging.
- **Bundled WGSL translator** (`_kara_wgsl`): compiled from the locked Rust crate in `native/wgsl/` to validate WGSL materials and translate them to GLSL for browser preview and shader playback.

Repaired wheels already bundle `_kara_wgsl` and the compiled extension so downstream users do not need a C++ or Rust toolchain.

## WebAssembly

Build the same core for a browser or worker and exercise its JavaScript bindings:

```sh
rustup target add wasm32-unknown-unknown
python -m tools.build_wasm
node native/core/test.mjs build/wasm/kara_core.wasm
```

Serve `wrapper.mjs` alongside `kara_core.wasm` and use MIME type `application/wasm` for the Wasm file.

```js
import {createLyricEngine} from "./wrapper.mjs";

const module = await WebAssembly.compileStreaming(fetch("./kara_core.wasm"));
const engine = await createLyricEngine(module);
const event = engine.readAssText(String.raw`{\k25}春|は{\k25}#|る`);
const lyric = engine.projectLyrics(event.text, event.timing, {start: 1, cues: event.cues});
// One body unit carries the two reading segments spanning 1.0 to 1.5 seconds.
```

Use `engine.prepareSceneBranch(nodes)` for a group that stays in the scene while other groups change. Each node has an `id` and a `lifetime` pair in seconds. A child names an earlier `parent` of kind `"group"`. Draws accept an integer `layer` (use `BigInt` for large values) and an `extruded` flag. A node can declare `dependencies` on visual IDs in any branch. Call `engine.joinSceneBranches(branches)` in current scene order to resolve references and intersect lifetimes. The result uses zero-based indices into the concatenated nodes. It includes dependency `order`, interleaved start/end `windows`, an inherited `referenced` flag per node, and visible `paints` in playback order with an `index` and `side` flag. Reuse a branch across joins and call its `close()` when finished.

Use `engine.scanlineStrips(path, {width, softness, rows})` to expand a moving band into disjoint clip definitions. Each path point is `[localSeconds, centerX, localUnitsPerPixel]`. A strip supplies its interval, strength, paint and host side (`sungPaint`, `sungHost`), and a local `clip` ready for `definitions.clips`. Set `sides` for paired glyphs, `sameCoverage` and `samePaint` to describe their brushes, and `reverse` for a backward wipe. Packed `clip.keyData` is a `Uint8Array` of little-endian float64 records ordered as time, left, top, right and bottom. Python accepts the same bytes in a clip definition. `rectangleAt` accepts packed data or readable keys. `editRectangle(keys, edit)` returns packed keys and preserves both sides of instantaneous resets. Use `{type:"rows", top, bottom}` to limit ink vertically, `{type:"trimEnd", time}` to hold the clipped endpoint, `{type:"release", time}` to reveal the entire drawing, or `{type:"outside", paths, offset, left}` to keep the ordinary wipe outside moving bands.

Use `engine.planHighlightPaint(layers, {tilt, scale, blendGlow})` when building glyphs with multiple paint contributions. Supply the waiting paint first, followed by the highlights. Each paint can include `border`, `blur`, `shadowX`, `opacity`, `rimWidth` and `glow` with an RGB integer color, border, blur and opacity. The plan gives the shared clip padding in glyph coordinates, the outer border and effective glow opacity per paint, and the glow's layer offset. Pass `blendGlow: true` for a single uninterrupted wipe. A non-null `blend` gives the two opacities for one continuous halo. An outer rim carries the face's shadow.

To construct editable draws, also supply `stack: "wipe"` for one timed wipe, or `stack: {projected: {body: [left, right], highlights}}`. Supply one `[priority, passes]` per highlight in input order, with each pass given as `[left, right, reverse]` in the body coordinate system. The returned `stack` starts with the waiting paint and lists highlights in stable priority order. Each entry identifies its input `paint`, number of `regions`, and zero-based `face`, optional `rim` and optional `glow` draw indices. Add `regionIndex * stride` to an index to address another region. A blended halo occupies the waiting glow slot.

Use `engine.planTimingHighlights({length, cells, units, wipe, reverse, readingUnits, vertical, studio, rightToLeft})` to plan a measured row. Give the source length and each unit’s `range` in Unicode code points. Use the same measured `cells` as `measureTextRanges`. Each unit supplies ordered `notes` as `[startSeconds, endSeconds, readingOrNull]` and its measured `axis` as `[left, right]` (top and bottom for vertical text). A null axis skips paint while retaining timing. Units can set `repeat` and one integer color or null per note in `colors`. The result gives each unit’s scanline `parts` as time and normalized progress pairs, and its paint `layers` with `[startSeconds, endSeconds, left, right, round]` passes. Wipes are enabled by default. A color change splits the unit into independently addressable segment layers.

Use `engine.prepareTimeline(clips)` to sample authored visual states in a browser. It returns a function taking a base state and local time in seconds. Each clip has `start`, `duration`, and optional `hold` and `compose` flags. For example, `engine.prepareTimeline([{start: 1, duration: 2, target: {position: [8, 4]}}])({}, 2)` returns `{position: [4, 2]}`. Sparse targets support position, scale, skew, shadow offset (`shadow`), rotation, opacity, `face_opacity`, border, blur, and RGB byte triples for fill and outline. Omitted base channels use Python's `VisualState` defaults. Use `type: "fadeIn"`, `"fadeOut"`, `"jump"` (optional `height`), or `"slide"` (`offset`, `entering`, optional `fastReveal`) for relative effects. Tweens, fades and slides accept the rates `linear`, `smooth` and `smoother`. A seek returns the supplied base fields plus the channels written at that time. For a single sparse target, `engine.interpolateState(base, target, progress)` accepts an already eased fraction, including extrapolation. RGB components round to the nearest even integer at ties and clamp to byte range.

`parseDocument(source)` returns ordered records with typed ASS event and style fields, the original column values in `fields`, and script metadata in `meta`. Event clocks use milliseconds. Integers outside JavaScript's safe range use `BigInt`. Pass the event's `text` to `readAssText` for lyric timing. After editing a record, call `serializeDocument(document)` to write the ASS text. Typed values override their original columns. Custom columns and raw sections stay in source order. Use `createDocument({width, height, styles})` to start a new script.

Use `face.shapeClusters(text, {size})` for individually animated lyrics. Each cluster includes its Unicode code-point range, advance box, ink box, and glyph range. Ligatures such as “ffi” can occupy one cluster. An uncovered character returns `null`; an unsupported split raises an error. Pass the returned clusters as `cells` to `measureTextRanges({cells, length: [...text].length, units})`, where each unit is a half-open source range. The result identifies each cell's owning unit and any units whose boundary divides a cluster.

For an animated word, call `engine.prepareTextRange({cells, length, start, end})` once with its half-open code-point range. The returned `indices` identify the selected cells in input order. At each time sample, call `range.boundsAt(index => matrix)` with the current glyph-to-script affine matrix `[a, b, c, d, tx, ty]` for each selected cell. The result is `[left, top, width, height]` in script pixels. Placed cells supply their pen `position`. Shaped clusters use their measured left edge plus `penOffset[0]`. Supply `layoutScale: [sx, sy]` for cells measured at a scale other than one.

Use `engine.mergeColorStrips(tracks)` to build band keys from adjacent local rectangle tracks. Each track is an array of `[time, [left, top, right, bottom]]` samples or a packed rectangle track. If they share clocks and vertical bounds and meet edge to edge at every key, the result supplies the spatial strip `order` and the merged `keys`. Use that order for the paints. A gap, overlap or unmatched clock returns `null`. Two keys at the same clock retain the two sides of a reset.

`readAssText` retains raw tokens, resolved styles and inline colors. `projectLyrics` returns body and reading slices in Unicode code points. Supply TTF, OTF or TTC bytes to `openFont`. Its `shape` method accepts an ordered list of open fallback faces and returns per-line glyph positions, advances and vector contours. Call `close()` on each face when its last line has been shaped. `rasterFill` produces 8-bit coverage from those contours and `maskPlanes` crops, blurs and composes coverage layers. Its optional stroke input accepts a matching grayscale mask.

Measured lines feed row scheduling. `motionShader` generates built-in playback programs. `buildRecords` and `hookTileIndex` produce the draw and tile records. `assembleShader` and `encodeHook` package shader declarations and textures for playback. Custom Python recipes can bind effects and materials during authoring. Both targets support synthetic weight and slant on supplied faces through the `bold` and `italic` text options.

To display text, pass open fonts in fallback order and use ASS alignment for the text anchor. This draw places the top-left of its text layout at (80, 480) for one second. For existing masks, pass `planes` on the draw.

```js
const face = engine.openFont(new Uint8Array(await (await fetch("./lyrics.ttf")).arrayBuffer()));
let hook;
try {
    hook = engine.exportDraws({
        width: 1280, height: 720, end: 3, fonts: [face],
        draws: [{first: 1, stop: 2, transform: [1, 0, 0, 1, 80, 480],
            text: {value: "春", size: 52, alignment: 7}}],
    });
} finally {
    face.close();
}
```

Draws can carry a continuous motion. Use `motion: {type: "tween", opacity: 0, curve: "smooth"}` to fade over a draw's interval. A target `transform` interpolates all six affine coefficients. A curve can also be a list of normalized time and progress pairs. A glyph motion applies in local coordinates before the draw transform. For example, `motion: {type: "glyph", effect: "stretch", parameters: [8, 15, 1]}` stretches around the pivot (8, 15) on entrance. Both motion types accept an absolute `start` and a `duration` in seconds when the motion and draw clocks differ.

The scene's `materials` object associates IDs with WGSL functions. On a draw, material clips run in declaration order. The default `shade` entry receives the current RGBA color, `KaraPaintContext`, and the clip's arguments. For a function with a color argument and an intensity track, use `materials: [{program: "tint", arguments: [[0.2, 0.6, 1], {keys: [[0, 0], [0.25, 1]]}]}]` on the draw and `materials: {tint: {wgsl: source}}` on the scene. Key times and clip starts are seconds from the draw's start. A repeated key time changes the value instantly.

Use a draw's `clip` to animate a rectangular reveal. For a 50-pixel left-to-right wipe in a glyph's local coordinates, supply `clip: {space: "local", bounds: [0, 0, 50, 60], keys: [[0, [0, 0, 0, 60]], [0.25, [0, 0, 50, 60]]]}`. The renderer interpolates the bounds and holds the first and last rectangles outside the key range.

For simultaneous or inherited motion, use `motion: {type: "layers", layers: [{calls: [{effect: "Jump", channels: ["position"], parameters: [8, Math.PI], start: 1, duration: .25}, {effect: "FadeOut", channels: ["opacity"], start: 1, duration: .25}]}]}`. Each layer has a local base pose. Calls write their declared channels in order and hold the endpoint by default. Call clocks are absolute seconds.

Before row allocation, `planTrackWindow({source: [8, 10], timing: [8, 10]})` returns the source display with track padding (`base`), the requested `display`, any `reserved` interval and the entrance and exit lengths. All intervals use absolute seconds. Supply `rules` for declared animations, `scheduled` for effect-generated animations, and `cues`, `required` and `optional` for additional visible intervals. A flexible scheduled effect extends the requested window and can yield to a neighboring line.

`bindLyricRules(rules, fit)` fits entrance, exit and absolute rules to the available display window. Each rule supplies `at` (absolute seconds, `"enter"` or `"exit"`), `duration` and a list of `targets` with `id`, `start`, `end` and optional `origin`. The result gives local clips for each target, the retained fraction of the authored motion, and a shared clock index for paint aliases. Fully trimmed rules return `null`.

For a sung or waiting wipe, `highlightWipe({body: [0, 50], passes: [[1, 1.25, 50]], origin: 1})` constructs the draw's local rectangle track from absolute note intervals and each pass's destination. Pass a second argument `{packed: true}` to get a clip definition with `keyData` for export, editing or sampling. Use `highlightWipeLayers(options, {haloPadding})` when the same glyph needs both `waiting` and `sung` masks. Both contain packed keys. Supplying the optional halo padding in glyph-local pixels also returns the signed `front` and its `paintKeyData` on the same local clock. For a moving scanline, `scanlineClock` resolves release frames, `scanlineSweeps` maps fractional note ranges across the body, and `scanlinePaths` clips neighboring sweeps to the glyph. `scanlineBand(path, {width, pulses})` returns local time, position and local units per canvas pixel at each knot. A pulse can be linear (`type: "linear"`, `start`, `duration`, `peakAt`, `peak`) or a zoom (`type: "zoom"`, `start`, `duration`, `note`, `exponent`).

For a line with several glyphs, `prepareScanlineRow({units, glyphs, reverse, transformed})` resolves the shared body timing and the separate reading clocks once. Each unit has `active`, `reading_only` and an absolute `end` in seconds. Each glyph supplies its `unit` index, `reading` flag, `axis: [left, width]`, `delay`, `notes` as time intervals and `parts` as `[start, end, fromProgress, toProgress]`. Call `row.bands(glyphIndex, {bounds, width, pulses})` for the local paths. Optional `glyphX`, `scale`, `origin` and `resume` map the clock and geometry as in `scanlinePaths`. Each path’s `front` and `inverseScale` refer to the returned `paintKeyData` by pair index. `disjoint` indicates whether consecutive paths have a gap. Call `row.close()` after preparing the glyphs. For halo paint, `highlightWipeFront(options)` supplies the signed edge of the waiting wipe as `{front, paintKeyData}`.

To plan a painted glyph, call `row.paint(glyphIndex, geometry, style)`. Supply ink bounds `ink: [x, y, width, height]`, the cell's top, `cellTop`, its script-space `position: [x, y]` and the band `width` in script pixels. Optional `scale: [sx, sy]`, `slope`, `pivotY`, `origin`, `resume` and `pulses` describe its transform and clock. The result adds the glyph-local vertical `rows`, an optional replacement border `pen`, and ordered `layers` to the path and paint tables. Each layer identifies the rim or face, whether it uses a pair of masks, its row limits and its paint action.

Style defaults to solid color with zero border, feather and softness. Pass `border`, `opacity`, sung and waiting `rims` (each null or `[border, opacity]`) and, for a reading, its `host: [primaryBorder, sungBorder, waitingBorder]` to share the host pen. Other modes are `brighten`, `follow_before` and `follow_after`. For custom fields, pass the corresponding `keyedPair`, `faceCompatible`, `rimCompatible`, `solidFace`, `solidRim`, `shader` or `adjustable` flags. For `outsideStrips` call `cutScanlineMasks(left, right, paths, {width})` with the masks in geometric order. For `cappedStrips` also pass the layer's `rows`. Both sides return packed `outside` rectangle keys. Capped sides also return `above` and `below` keys taken from the original masks.

For an emitter that follows the painted front, `prepareLyricFront(cells, {vertical})` returns a function from a source edge coordinate to a layout point `[x, y]`. Each cell supplies `bounds` as `[x, y, width, height]` and the `body` and `drawing` intervals as `[start, end]` on the sweep axis. Use the visible drawing interval at the cell midpoint for a tilted wipe. When cells are equally close to the projected edge, the first cell owns the point.

To carry the same wipe across a replacement word, call `replacementClock({fragment, passes, delay, reverse})` with the measured horizontal fragment bounds and linear passes `[start, end, left, right, round]`. It returns absolute time/progress pairs, including rests and repeat resets. Pass them to `replacementPaint({points, ink, glyphs, slope, padding, reverse})` for each run of text. Ink rectangles use `[left, top, right, bottom]` in run coordinates. Glyphs use `[a, b, c, d, tx, ty, clockOrigin]` with the local-to-run affine transform and clock origin in seconds. Each returned glyph has its own local `axis` and `front` range in the shared `paintKeyData`.

`planKaraokeTransitions({entry: "tilt_pop", exit: "spin_flip", timing, display, glyphs})` schedules the built-in entrance and exit in absolute seconds. Each glyph supplies its zero-based body `host` index. For reading-aware Utopia exits, include `unit`, the last delayed note `end`, whether a body glyph is `visible`, and `reading: true` on reading glyphs. Each rule identifies a glyph index or the whole line, its anchor, duration, and offset. Pass `adaptive: true` when fitting to a shared row.

For a placed row, `fitLyricRow(rules, nodes, fit)` accepts each target clock once in `nodes` as `{start, end, origin}`. The origin defaults to start. Each rule’s `targets` are indices into that array. The result contains fitted rule metadata, a clip catalog, and one ordered timeline per node. Paint aliases on the same clock can share both the clips and the timeline. Each clip identifies its source `rule` and supplies a local start, duration, hold and prefix.

Use `bindVisualTimelines(clips, nodes)` to check assembled animations. Each clip declares its channels and local clock. Each node gives its absolute clock origin, end, and an ordered `clips` array of catalog indices. Pass `referenceChannels` when a state reference also writes to the node. The returned arrays share identical clip sequences and preserve the input clip objects.

Use `planTransitionOrnaments({display, entry, exit, entryDuration, exitDuration, stagger, exitUnit, glyphs})` after allocation. Supply the fitted entrance and exit durations in seconds and the same ordered glyphs with body host indices. The result gives `scaleBorder`, absolute waiting-ink release times in glyph order, and glow or stretch passes with their copy weights and body clocks. A preset exit rounds the stagger step to whole milliseconds on the fitted window. A character exit spaces body and reading glyphs independently. Apply the release times with `releaseRectangles([{keys, origin, times}])`. Each returned byte array can be used as a clip definition’s `keyData`.

For a row with several paints per glyph, call `planGlyphPaintEdits({inks, edits})`. Each ink can supply its absolute `origin` and rectangle `keys`. Reuse the same keys object for a shared mask. Submit edits in authoring order. `{scale: [i, j]}` enables scaled borders and restarts those inks from their original masks. `{release: [time, [i, j]]}` releases their keyed masks at an absolute time. `{tint: [material, [i, j]]}` appends a material to both inks. `{clearTints: [i]}` discards tints queued for an ink whose drawing has been replaced. Each change reports its ink `index`, the requested `scaleBorder` flag, optional released `keyData` and ordered `tints`. Inks on the same source mask, origin and release sequence share the returned key data.

Use `retimeGlyphInks(inks, previous, display)` to move the row's visibility while keeping its local clocks. Both windows and each ink's `lifetime` are absolute-second pairs. An omitted `origin` uses the old lifetime start. Keyed masks trim at the new end and preserve hard resets. Pass `{trim: false}` as the fourth argument for measured source geometry that must keep its full mask. Independently timed inks retain their original objects.

`layoutRuby({body, readings, units})` arranges already shaped horizontal text. Each row supplies its `bounds` and `cells`; a reading also supplies its zero-based body unit. Each cell has a code-point range (`start`, `end`), `bounds`, optional `ink`, and an absolute `baseline` in row coordinates. Use `italicScale: [scaleX, scaleY]` for slanted glyphs. Each unit supplies its body range and optional `join` and `spill` flags. The result contains row bounds and per-cell displacements in placement order (fragment x, outline clearance x, group x, group y, reflection x). Readings share a baseline by default. `groupBaseline: true` aligns each group separately, and `rightToLeft: true` reflects cell centers while keeping glyphs upright.

`placeMeasuredRows({body, readings, units})` accepts the same rows and returns final glyph positions and boxes. Each cell also supplies its shaped `text`, pen `position: [x, y]`, and scaled horizontal `em` size in script pixels. Optional `spacing` is the scaled tracking in pixels, and `border` is the primary outline radius. Set `spaceWidthPercent` to 10–100 for Studio spacing or omit it to use shaped advances. `minOutlineGap`, `reservedBorder` and `secondaryWidth` control hard-outline clearance. Each result cell carries its final pen and ink, its cumulative clearance in `gap`, its Studio `fontAdvance` when applicable, and a half-open `sourceUnits` interval. A ligature can span several source units.

Use `rowMetrics` for row placement. Its four values are the absolute body baseline, body ascent, descent, and extra space above the body for readings, in script pixels. Each entry in `sourceUnitRanges` gives the half-open range of unit indices covered by one body cluster, including a ligature spanning several units.

For timed ASS input with template-selected fonts, call `face.layoutAssEvent(event, {size: 40})` on a dialogue record from `parseDocument`. One Rust call decodes lyric and continuation tags, shapes the body and readings, places their glyphs, and returns karaoke clocks. Use `body.cells[i].position` as the glyph's pen origin and `clocks[cell.unit].timing` for its absolute note intervals. A reading cell carries its own `timing`. `cell.unit` on the body is `null` if a timing boundary falls inside a shaped cluster. The source projection retains those unit ranges. Pass `rubyStyle` and `rubyFonts` for a dedicated reading style or font stack. For upright vertical columns set `vertical: true` and use each cell's `rotation`. The engine measures column width from 永 when covered by the supplied font stack, with cell height as fallback. `cellWidth`, `cellHeight` and `rubyWidth` accept explicit script pixels.

Use `face.layoutAssTrack(ass, {size: 40})` for a whole timed ASS file. Each entry in `lines` carries its source record index, note and display intervals in seconds, page and row, script position, and measured event layout. Pass `track.records` to select record indices and `track.region` for a rectangle in script pixels. Row count, anchoring, synchronization and preview/tail settings follow `KaraokeRows` and `Track` and use camelCase in JavaScript.

For solid body and reading fills, `face.exportAssTrack(ass, {size: 40}, {sourceFps: 24})` returns the standalone Hook as a `Uint8Array`. Rust reads, shapes, arranges and renders the track within the same call. The default export interval runs from zero through the last display window. Set `start` and `end` for a specific interval. The output options `color` and `rubyColor` take packed `0xRRGGBBAA` with ASS transparency in the low byte. Templates that draw cues or add motion can use the measured track and `exportDraws`; each text draw can select face indices from the scene font stack with `text.fonts`.

Set the layout option `border` for a round body outline. Reading outlines default to half that width and accept an override in `rubyStyle.border`. The output accepts `outlineColor`, `rubyOutlineColor`, `blur`, `shadow: [dx, dy]` and `rubyShadow` in script pixels or packed ASS colors as appropriate. Reading shadows default to half the body offset. For vector drawings, `engine.paintPath(contours, {border: 2})` returns cropped, positioned masks suitable for a draw’s `planes`.

Set `highlight` to `{type: "switch", color: 0xF9CF4500}` to change fill at note onset. Use `type: "wipe"` to sweep over the shaped glyphs. The optional `rubyColor` paints the readings, `reverse` reverses travel, `angle` sets the slant in degrees on horizontal lines, and `readingUnits: true` times the body front to its readings.


A draw can shade its coverage with `gradient: {axis: "y", fill: [[20, [240, 60, 180]], [80, [20, 100, 220]]]}`. Stop positions are script pixels and colors are 8-bit RGB. Screen-space ramps follow the canvas. Add `space: "local"` to attach a ramp to the glyph or `outline` to shade a border plane.

## Linux

Install a C/C++ toolchain, Python headers, `pkg-config`, the native development libraries, and preview fonts.

On Debian or Ubuntu:

```sh
sudo apt install build-essential python3-dev python3-venv pkg-config \
  libfreetype-dev libharfbuzz-dev libfribidi-dev libfontconfig-dev \
  libpng-dev fonts-dejavu-core fonts-noto-cjk
```

On Arch Linux:

```sh
sudo pacman -S --needed base-devel python python-pip pkgconf \
  freetype2 harfbuzz fribidi fontconfig libpng ttf-dejavu noto-fonts-cjk
```

Install Rust 1.87 or later with `rustup` so Cargo is on `PATH` (for example, `rustup default 1.87.0`). Package names vary by distribution; `setup.py` locates `freetype2`, `harfbuzz`, `fribidi`, and `fontconfig` through `pkg-config`.

From the checkout root, build and install into a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

> [!NOTE]
> Published Linux wheels target `manylinux_2_28` on x86-64 (`glibc >= 2.28`, not musl/Alpine) and keep FreeType, HarfBuzz, FriBidi, Fontconfig, `libpng`, and the C++ runtime dynamically linked. Install those host packages separately when using a wheel on Linux.

## Windows

Use x64 CPython and the MSYS2 UCRT64 toolchain. In an MSYS2 UCRT64 shell:

```sh
pacman -Syu
pacman -S --needed mingw-w64-ucrt-x86_64-gcc \
  mingw-w64-ucrt-x86_64-pkgconf mingw-w64-ucrt-x86_64-fontconfig \
  mingw-w64-ucrt-x86_64-freetype mingw-w64-ucrt-x86_64-harfbuzz \
  mingw-w64-ucrt-x86_64-fribidi
```

Complete any requested shell restart before building. Meson and Ninja are installed automatically by the build backend in [pyproject.toml](../../pyproject.toml).

In PowerShell at the checkout root (adjust the MSYS2 path if needed):

```powershell
$env:Path = "C:\msys64\ucrt64\bin;C:\msys64\usr\bin;$env:Path"
rustup toolchain install 1.87.0-x86_64-pc-windows-gnu
$env:RUSTUP_TOOLCHAIN = "1.87.0-x86_64-pc-windows-gnu"
$env:CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER = "gcc"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install delvewheel
python -m pip wheel . --no-deps --wheel-dir dist
python -m delvewheel repair --strip --no-mangle libharfbuzz-0.dll --wheel-dir wheelhouse (Get-ChildItem dist\*.whl).FullName
python -m pip install --no-index --find-links wheelhouse kara-templater
```

`delvewheel` bundles the required runtime DLLs into the repaired wheel. Verify an installed wheel outside the checkout with MSYS2 directories removed from `PATH`. Font selection on Windows uses Fontconfig and explicitly registered font files.

## Check tools and editable rebuilds

The `checks` dependency group in [pyproject.toml](../../pyproject.toml) pins Ruff and ty and installs `pytest`, `Pillow`, `setuptools`, and `fontTools`. With `uv`:

```sh
uv sync --group checks
uv run ruff check .
uv run ty check
uv run python -m pytest
```

With `pip`:

```sh
python -m pip install --group checks
```

The plain `pytest` command runs the fast core suite. Run `uv run python -m pytest tests` to run every regression, example, and documentation test.

After editing sources under `native/` in a non-editable install, rebuild the native artifacts in place with `python setup.py build_ext --inplace`. For installed-wheel checks outside the source tree, follow [Build and validate a release](releasing.md).

## Video playback and preview tools

To render or inspect Hook output, install FFmpeg with the `libplacebo` filter and a working Vulkan driver, then confirm filter support:

```sh
ffmpeg -hide_banner -h filter=libplacebo
```

Hook export itself needs only the normal Python environment; see [Play and render a Hook](../output/hook.md) for rendering commands.

Gallery GIF encoding (`tools.render_gallery`) uses FFmpeg. Continuous ASS seek validation (`tools.validate_scene_core`) also requires FFmpeg's `ass` filter. Provide the same fonts to native measurement and external players; see [Choose and register fonts](../guides/fonts.md).

## Next steps

- [Checks and documentation](checks.md)
- [Architecture](architecture.md)
- [Write and build the documentation site](documentation-site.md)
