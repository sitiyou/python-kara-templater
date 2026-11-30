# Play and render a Hook

Export a scene as a standalone libplacebo shader hook to preview live in mpv or burn directly into video with FFmpeg. The hook bundles glyph coverage, gradients, clips, and animation parameters so the rendering machine needs neither Python nor your fonts.

For desktop overlays, `scene.export("song.hook", overlay=True)` includes conservative drawing bounds when the scene occupies part of the canvas. Supporting hosts can render that rectangle at native resolution. Ordinary players still render the entire canvas.

## Export and render with FFmpeg

![Shader gradient and eased motion](../examples/assets/gpu-gradient.gif)

The following Python example uses the authoring package and the chosen fonts. The machine that plays or encodes the Hook only needs mpv or FFmpeg with `libplacebo` and a working Vulkan device.

For a `Track`-based lyric scene, call `scene.export("song.hook")`. The self-contained example below builds a raw `Scene` with a vertical gradient and also saves a plain ASS fallback:

```python
from kara_templater import (
    Color, ColorRamp, ColorStop, Document, Lifetime, Line,
    LinearGradient, Scene, TextObject, Vec2, VisualState,
)

fallback = Document.create(width=640, height=360)
fallback.records.append(Line(
    text=r"{\an7\pos(100,140)\fs56}Sing in color", end_time=3000,
))
scene = Scene(fallback).add(TextObject(
    id="lyric", text="Sing in color", font_size=56, lifetime=Lifetime(0, 3),
    state=VisualState(position=Vec2(100, 140), border=2),
    material=LinearGradient(axis="y", space="local", fill=ColorRamp((
        ColorStop(5, Color.hex("#60E8FF")),
        ColorStop(65, Color.hex("#F075CB")),
    ))),
))
fallback.save("song.ass")
scene.export("song.hook")
```

See the full [gradient example](../../examples/gpu_gradient.py) for an animated version. To burn `song.hook` onto an opaque SDR video with a matching aspect ratio starting at song time zero:

```sh
ffmpeg -init_hw_device vulkan=vk -i video.mp4 \
  -vf 'fps=60,libplacebo=custom_shader_path=song.hook' \
  -c:v libx264 -pix_fmt yuv420p -c:a copy output.mp4
```

> [!WARNING]
> Use the Hook as the only subtitle layer. Loading the fallback `.ass` on top draws the lyrics twice. Copying audio with `-c:a copy` requires a compatible output container; otherwise re-encode with `-c:a aac`.

## Compile in a browser

Serve `kara_core.wasm` and `wrapper.mjs` from the build together. This example compiles a timed ASS file and its font into a standalone Hook with a sweep that starts at each note onset.

```js
import {createLyricEngine} from "./wrapper.mjs";

const wasm = await WebAssembly.compileStreaming(fetch("./kara_core.wasm"));
const engine = await createLyricEngine(wasm);
const ass = await (await fetch("./lyrics.ass")).text();
const bytes = await (await fetch("./lyrics.ttf")).arrayBuffer();
const face = engine.openFont(new Uint8Array(bytes));
let hook;
try {
    hook = face.exportAssTrack(ass, {size: 48}, {
        highlight: {type: "wipe", color: 0xF9CF4500},
    });
} finally {
    face.close();
}
```

Structured lyrics can carry their original absolute times in seconds. In the example below two letters share a note. Each line accepts a chapter, each unit’s range counts Unicode code points, and each segment retains its time precision and optional reading. Set `repeat: true` on a unit when each segment should sweep across the same characters again.

```js
const song = {width: 1280, height: 720, lines: [{
    id: "intro", display: [1, 2], text: "AV",
    units: [{range: [0, 2], segments: [{time: [1.0257, 1.6682], reading: "av"}]}],
}]};
const readingFace = engine.openFont(new Uint8Array(bytes));
let hookBytes;
try {
    hookBytes = readingFace.exportTrack(song, {size: 48});
} finally {
    readingFace.close();
}
```

The returned `Uint8Array` can be written directly to a `.hook` file. Use `face.layoutTrack` or `face.layoutAssTrack` to get line positions, display windows and measured body and reading cells for custom draws. Font stacks, scene draws and build instructions are in [development setup](../contributing/setup.md).

Use `track.transitions` to schedule entrances and exits against each line’s display window. Both ends accept `none`, `fade`, `rise`, `char_fade`, `char_drip` and `spin_flip`. Choose `slide_in` or `slide_out` for horizontal motion that changes direction after the first row. Entrances also support `tilt_pop`, `wave_in` and `tracking_in`. Use `utopia` at either end for a baseline pivot and a departure timed to each lyric unit. Choose `scatter_out` for seeded outward motion or `converge_out` to bring characters together. `glow_in` and `glow_out` spread horizontal copies of each body glyph. `stretch_in` and `stretch_out` widen the glyph and its five contour bands. Set `output.shine` to color these decorations. The optional integer `seed` defaults to zero. Character effects apply to horizontal text. With `entryUnit: "character"` or `exitUnit: "character"`, reading glyphs animate individually. The preset groups readings with their host. Set `entryDuration` and `exitDuration` in seconds for line fades. For example, pass `{size: 48, track: {transitions: {entry: "tilt_pop", exit: "spin_flip"}}}` as the layout options.

Use `track.particles` for ornaments at note onsets. For example, `{particles: {kind: "twinkle", size: 0.3, colors: [0xFFCC5500]}}` emits stars at each body glyph. Supported kinds are `ripple`, `note`, `petal`, `snow`, `snow_solid`, `twinkle` and `twinkle_classic`. Size is a fraction of the glyph em and defaults to 0.4. Omit `colors` to use the sung text color. Set `rate` in particles per second to override the default count per note. Rings keep their fixed stagger. Entrances and exits also support `sparkle`, `ripple`, `note`, `petal`, `snow` and `snow_solid`. Use `assemble_in` or `dissolve_out` for fragments. The `track.particles.maxParticles` limit covers all bursts on one line and defaults to 512.

Tracks paginate by default. Use `track.policy: "strict"` for continuous row rotation or `"available"` to search for a free lane starting at the next row. Both use a single row and native glyph advances by default. Set `rows`, `gap` (distance between row origins), `position`, per-row `offsets`, or `alignment`. Alignment accepts `"left"`, `"center"`, `"right"`, `"alternating"`, or one alignment per row.

Bind a lyric cue marker by its preset name in `track.cues`. For a marker named `intro`, use `{size: 48, track: {bpm: 120, cues: {intro: {type: "bars"}}}}`. The `bars`, `volume` and `signal` presets use the host font size and tempo to size and time the count-in. A structured song can supply `bpm` directly, and Python preserves `Document.bpm`. Set `lead` and `duration` in seconds for an explicit clock. Inline cues reserve room for body text and readings. Set `keepSpace: false` to close the gap when the cue ends. Independent cues accept a canvas `position: [x, y]` or a `lineEdge` of `"above"` or `"below"`. Use `shape: "star"` to select a signal lamp and `slide: [x, y]` to move it as it fades. To add a count-in to the first line of each chapter, set `track.chapterCue` to the preset name. The compiler skips lines with an existing marker or insufficient lead time. Set `reverseTiming: true` on the layout to assign timing windows in reverse body order and hide that line’s readings. Set `before`, `after` or `outlineColor` with packed 0xRRGGBBAA colors, where AA is ASS transparency.

Use `type: "text"` for measured labels centered within a shared box. It displays 3, 2, 1 by default. Set `labels` to supply a string for each step, `fontSize` in script pixels, or `fonts` to index the track’s body font stack. Use `type: "wipe"` to sweep one or more icons. Set `progress: "stepped"` to advance at each step’s start, or pass local seconds and normalized positions in `front: [[0, 0], [0.5, 1], [1, 0]]`. Two keys at the same time create a jump. `engine.sweepFront(keys, {time, position})` samples the front and returns the times and directions of all crossings at that position.

Use `face.outlineText(text, {size, alignment, fallbacks})` to turn literal text into reusable vector contours. It returns `bounds` as left, top, width and height in script pixels, the selected face indices and em ratios in `faces`, and closed `contours` suitable for `paths`. Whitespace retains its advance. The default alignment is top left, matching a Python `TextObject`.

Set `output.strokeFlash` to `true` to flash the original body contour at each body-note onset. The flash uses `output.shine`, with a 0.24-second decay clipped to the visible line. An editor can sample a rectangle track in local seconds with `engine.rectangleAt(keys, time)`. Pass `{before: true}` as the third argument for the left edge of a reset.

A template that builds custom row objects can pass `visuals` to `engine.planTrackWindow`. List parents before children and refer to a group by its zero-based `parent` index. Use `group: true` for groups and `lifetime: [start, end]` for fixed visibility. A child sharing the row's authored lifetime follows the row. Nested fixed windows intersect. List animation intervals in seconds relative to `clockStart`, which defaults to the object's start. The returned `reserved` interval includes those authored clocks. After placement, `engine.fitTransitions({timing, display, entrance, exit, adaptive})` returns the entrance and exit duration multipliers. `engine.sampleColorRamp(stops, position)` samples a list of `[scriptPosition, 0xRRGGBB]` stops with the same RGB rounding as Python’s `ColorRamp.at`.

A `guideSymbols` entry replaces a single body character with your vector path while preserving its lyric timing and any reading. Supply `{path: contours, advance: 0.8}` for that character. The path coordinates are relative to the baseline, with positive y pointing down. One unit equals the body font size unless you supply `size` in script pixels. The marker itself needs no font coverage.

Set `track.select` to choose source lines by `id`, `style`, `actor`, `effect` or structured `chapter` before font layout. Each field accepts one exact string or an array of alternatives. All specified fields must match. For example, `{select: {actor: ["Lead", "Duet"], effect: "chorus"}}` selects two vocal parts in the chorus. Editable Python tracks accept `Track(id="lead", source=SourceFilter(actor=("Lead", "Duet"), effect="chorus"))`. The filter’s `to_portable()` method supplies the same selection to a source track. Use `engine.readLyricSources(ass, {select})` to inspect the selected ASS events before opening any fonts. It returns stable IDs, record indices, original actor and effect, display bounds in seconds, and the decoded timing, cues and text runs in `textData`.

The wipe follows the horizontal reading direction and flips for reversed timing. Set `output.highlight.reverse` to choose its final direction explicitly. Set `feather` in the highlight options for a soft horizontal front measured in script pixels. Readings inherit that width unless you supply `rubyFeather`. Use `frontColor` for a colored leading edge. Both switches and wipes accept `outlineColor` and `rubyOutlineColor` for sung text.

Feather, scanline width and softness accept relative lengths. For example, `{field: "Glyph.font_size", steps: [["multiply", 0.16]]}` gives each body glyph or reading a feather proportional to its own font size. Use `Canvas.height` for a canvas-relative length. Steps run in order and support `add`, `multiply`, `divide` and `["clamp", min, max]`. In Python, pass `Glyph.font_size * 0.16` directly or call its `to_portable()` method to save the expression as JSON. For custom rules, `engine.resolveParameter(expression, context)` also reads `Note.duration` and `Animation.duration` from `noteDuration` and `animationDuration` in seconds.

A wipe can pulse each horizontal glyph around its baseline. Add `pulse: "utopia"` to the highlight options. Add `scanline: {color: 0xFFDCF000, width: 10, softness: 5}` to draw a luminous band across the timed glyphs. Width and softness use script pixels and default to sizes proportional to the canvas height. Set `softness: 0` for a hard edge. A scanline accepts a strength from 0 to 1 and `readingOnly: true` to limit the band to the readings of fully annotated units. Use `pulse: "zoom"` for a pulse around the glyph center with up to 0.30 seconds of release. The next note on that glyph can shorten the release. Optional `curveLevel` ranges from 0 to 5.

Use `secondaryOutline: {color, width}` for a second hard outline and `glow: {color, border, blur, opacity}` for a separate halo. Width, border and blur use script pixels. Set `afterSecondaryOutline` and `afterGlow` to change these paints on a sung note. A wipe blends the halo colors across its moving edge when both states use the same positive blur and border width. Set `blendGlow: false` for a sharp transition.

Set `gradient` for the waiting lyric face or `afterGradient` for the sung face. Each accepts RGB triples such as `{colors: [[164, 241, 255], [88, 200, 244]]}`. The default vertical ramp spans each glyph. Use `axis: "x"` for a ramp across the body text and its readings. Optional `positions` give each color a fraction of that span. The `channel` can be `fill`, `outline` or `both`. Add `units: [{text: "論理", reading: "いみ"}]` to paint only matching lyric units and their readings. Omitting the reading matches the body text alone.

Pass the same source, layout and output settings to `compile_track_hook` in Python. The source can also be a `Document` containing both timed ASS records and structured lyric sources. Supply collection faces as `(font_bytes, index)` and a separate `ruby_fonts` stack when the readings use a different font.

```python
from pathlib import Path
from kara_templater import Document, compile_track_hook

hook = compile_track_hook(
    Document.load("lyrics.ass"), {"size": 48},
    {"highlight": {"type": "wipe", "color": 0xF9CF4500}},
    fonts=(Path("lyrics.ttf").read_bytes(),),
)
Path("lyrics.hook").write_bytes(hook)
```

To layer a title, beat accents or another vocal track into the same Hook, use `compile_scene_hook` in Python or `engine.exportDraws` in JavaScript. Each entry in `draws` paints over preceding entries. Set the canvas, export window and frame rate on the enclosing scene. Embedded tracks accept the same source, layout and paint settings as a standalone track, with optional `fonts` and `rubyFonts` indices into the scene font stack. Each track lays out its own rows. Set `reconcileTracks: true` on the scene to shorten optional preview and tail padding between spatially overlapping sibling tracks and refit their entrance and exit animations. Layers with the same source ID can overlap. Python’s `layout_tracks(tracks, fonts=...)` and JavaScript’s `engine.layoutTracks(tracks, fonts)` return final placements and a `conflicts` list for required windows that still overlap. Templates can place custom visuals for source cue markers among these draws. Define reusable vector contours in `paths` and reference them with a draw such as `{first: 0, stop: 1, path: {shape: "star", color: 0xFFCC3300}}`. Each contour has a `start` point and `segments` of two numbers for a line or six for a cubic Bézier. Vector fills, outlines and shadows take the same paint options as text. Use `path: {icon: "star", size: 40}` for a built-in cue symbol or `path: {rectangle: [40, 12], rounded: true}` for a rounded bar. In JavaScript, `engine.cueIcon(name, size)` returns the symbol contours and `engine.spritePath(name)` returns centered unit-space particle contours.

Each `particle` draw emits one independently timed, seeded ornament. Its `kind` can be `ripple`, `note`, `petal`, `snow`, `snow_solid`, `assemble_in` or `dissolve_out`. For example, `{particle: {kind: "petal", birth: 2, duration: 1.4, position: [100, 80], box: [60, 40], em: 40, size: 12, seed: 5}}` places a petal relative to that center and birth time. Times are in seconds and dimensions are in script pixels. Use `index` to stagger rings, `entering` or `exiting` for an entrance or exit trajectory, and `color` for the packed path color with transparency in its low byte. In JavaScript, `engine.planParticle(options)` returns the resulting delay, local motion and bounds. A `starBurst` draw supports `sparkle`, `twinkle` and `twinkle_classic`. Specify `count` and an ordered `colors` array, with shared `size`, `box`, `duration`, `position` and `seed`. Each color stream paints in order. The default `maxParticles` budget is 512 per burst.

```javascript
const hook = engine.exportDraws({
    width: 1280, height: 720, end: 180, fonts: [face],
    draws: [
        {track: {source: lyrics, layout: {size: 48}}},
        {first: 0, stop: 3, transform: [1, 0, 0, 1, 640, 120],
         text: {value: "Opening", size: 56}},
    ],
});
```

### Use a scene authored in Python

Save a scene built with the Python API as UTF-8 JSON to edit or compile it on another machine. Text travels as reusable vector outlines, so this scene carries its chosen glyphs. Loading the saved bytes in a browser requires only the wrapper and Wasm module.

```python
import json
from pathlib import Path

recipe = scene.to_portable()
Path("scene.json").write_text(json.dumps(recipe, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
```

```js
const source = new Uint8Array(await (await fetch("./scene.json")).arrayBuffer());
const hook = engine.exportSceneJson(source);
```

Pass the same bytes to Python’s `compile_scene_hook`. For live editing, load the mapping with `response.json()`, edit it, then call `engine.exportDraws(recipe)`. A `{group: {first, stop, base, calls, clip, draws}}` entry intersects child lifetimes and composes their local poses. Group clip keys use seconds from the group’s `clockStart`, which defaults to `first`. A child keeps its own motion and material clock. The exported `motionLayers` array stores reusable local poses and scheduled calls. Each draw’s `layerRefs` lists their indices from outermost group to drawing. A motion layer can reuse an earlier layer’s base pose with `baseFrom` and its declared schedule with `callsFrom`. Each schedule captures against the receiving layer’s base. Repeated geometry, rectangle tracks and material calls can be stored once in `definitions.shapes`, `definitions.clips` and `definitions.materialClips`. A drawing uses `shapeRef`, `clipRef` and an ordered `materialRefs` array of zero-based indices. Times in shared clips are local to each drawing.

For drawings that share animated parents, store the parent layers’ zero-based indices once in `definitions.layerStacks`. For example, `layerStack: [3, 8]` applies the layers from stack 3 in order, followed by motion layer 8. A moving color band can likewise use `band.paletteRef` to select an array of strip paints from `definitions.bandPalettes`. The band’s boundary keys and projection stay local to the draw.

A material clip can specify a `lyricPaint` such as `{wipeTint: {front: {keys: [[0, 0], [0.5, 32]]}, axis: [1, 0], waiting: 0x336699, feather: 2}}`. The front travels 32 local pixels in half a second. Use `glowMix` with `front`, `axis`, `origin`, `sigma`, two RGB `colors` and two `alphas` for a changing halo. Use `scanline` with `front`, `inverseScale`, `axis`, `origin`, RGB `color`, `width`, `softness`, a pair of `rows`, `strength` and numeric `overlay` for a traveling band. Scanline color, width, softness and strength accept named paint inputs. The built-in shader is selected automatically. The default target is the fill for `wipeTint` and all coverage planes for the other two paints.

Material arguments can share keyframes through `{trackRange: [offset, count]}`, where both numbers count pairs in the scene’s `paintKeys` table. Each pair gives local seconds and a scalar value. Duplicate times preserve the two sides of a jump. In memory, supply the same pairs as consecutive little-endian float64 values in `paintKeyData` (Python `bytes` or JavaScript `Uint8Array`). Prepared scenes retain their own copy.

For independent rows or overlays, `compose_scene_fragments([base, row], order=...)` packages their expanded draws for one export. In JavaScript use `engine.composeSceneFragments([base, row], order)`. An order such as `[1, 0, 1]` selects the row’s first draw, the base’s first draw and the row’s second draw. Each fragment contributes all its draws in local order, including draws expanded from nested groups and tracks. Workers can supply a nondecreasing list of unsigned 32-bit painter positions for each fragment. Use `positions=[[4, 6], [2, 6]]` in Python or `{positions: [[4, 6], [2, 6]]}` as the second JavaScript argument. Rust merges the lists after draw expansion. At equal positions the earlier fragment draws first. Omit both ordering forms to concatenate fragments. Put tracks that require shared row handoffs in the same fragment. The first scene supplies the export clock and settings. All fragments share a canvas and the fonts passed at compilation. Named contours, shape and clip indices, paint key tables and pixel offsets are local to each fragment. A shared motion or material program name requires identical definitions. Pack a single fragment to transfer it between workers. The resulting bytes work in Python’s `PreparedPortableScene` and `compile_scene_hook`, and in the Wasm engine’s `prepareDraws`, `exportDraws` and `sceneResources`.

For distributed lowering, pass `(row, band)` pairs in painter order to `SceneFragmentPlan(passes, workers=4)`. JavaScript takes the same pairs in `engine.planSceneFragments(passes, {workers: 4})`. A row identifies passes that share authoring state. A null row stays with the caller. An empty or null band marks an ordinary draw. Consecutive passes in one named band go to the same producer, even across row boundaries. Group zero contains the caller's positions. Each subsequent group can be lowered independently. For a group or a previously lowered row, call `plan.positions(order, emitted, joins=joins)` (JavaScript uses `{joins}`). Supply all global positions of its source passes, the local indices that emitted draws, and the left index of each local pair examined as one band or fused wipe. The result gives the painter positions to supply when composing the fragments. A result of `None` or `null` means that the final ordering broke a required adjacency or extended a band into another producer. Lower those passes together in their final order.

Use `engine.createVectorShapes()` when many draws reuse glyph contours and paint. Call `catalog.add({shape: pathName, ...appearance})` for each vector shape. It returns a stable zero-based index and reuses the index for repeated combinations. Pass `catalog.packed()` as `vectorShapeData` to `prepareDraws` or `exportDraws`. Supply the named contours in the scene’s `paths`. If the scene also has `definitions.shapes`, add its length to each catalog index when setting `shapeRef`. A packed snapshot owns its bytes and remains valid after further additions or `catalog.close()`. Use `catalog.named()` to get editable entries for `definitions.shapes`. Python’s `Scene.to_portable()` returns these editable entries, and `compile_scene_hook` accepts the same packed table as `bytes`.

An in-memory scene can supply animated shape instances in `shapeDrawData` (Python `bytes` or JavaScript `Uint8Array`). Each little-endian record starts with six unsigned 32-bit integers giving the number of preceding entries in `draws`, shape index, motion layer index, parent stack index, clip index and material count. Use `0xffffffff` for an absent parent stack or clip. Three float64 values give `first`, `stop` and `clockStart` in seconds. The record ends with one unsigned 32-bit index per material, in application order. Positions must be nondecreasing. Records at the same position keep their order, including after the last named entry. `Scene.to_portable()` produces editable named entries.

A scene can also supply `motionLayerData` as Python `bytes` or a JavaScript `Uint8Array`. Its records interleave with `motionLayers` in the same index space. A record begins with two little-endian uint32 values giving the number of preceding named layers and the schedule. Use an earlier layer index to reuse its declared schedule, `0xffffffff` for a static layer or `0xfffffffe` for a local timeline. Next come nine float64 values for position (x, y), scale (x, y), skew (x, y), rotation, opacity and border. Two uint32 RGB colors specify fill and outline. A reused schedule captures against the receiving pose.

An inline timeline adds its float64 origin in seconds and a uint32 clip count. Each clip has a uint32 animation index into `definitions.animations`, uint32 flags, float64 local start and float64 duration in seconds. Bits 0 and 1 enable composition and disable end hold. Bits 2 and 3 append float64 progress offset and scale, in that order. Bits 8 through 15 select the curve. Zero inherits the animation's default. Values 1 through 7 mean linear, smooth, smoother, ease-in, ease-out, ease-in-out and jump. Value 8 appends a uint32 knot count and pairs of float64 time and progress. Other flag bits are reserved and must be zero. `engine.unpackMotionLayers(data, namedLayers)` expands the stream into editable scene entries.

A motion layer can supply a numeric pose as `baseValues: [[x, y, sx, sy, skewX, skewY, rotation, opacity, border], fill, outline]`. Fill and outline are 24-bit RGB integers. Geometry uses the same script-pixel, scale and degree conventions as the named `base` fields.

Set `track.includeTargets: true` when calling `face.layoutTrack` or Python’s `layout_tracks` to obtain each placed line’s `targets` catalog. It contains the source line, syllables, separate repeated timing segments, body characters, readings, cues and wipe icons. Call `engine.prepareLyricTargets(line.targets)` to query that hierarchy. Glyphs expose their glyph slot, script font size, local center and baseline. A reading carries both the source segment’s `timing` and its own `visualTiming`. A syllable’s `position` is its pivot in line coordinates.

To bind a browser-authored effect to selected lyric nodes, call `engine.prepareLyricTargets({id, parents, targets})`. Map each child ID to its parent in `parents`. Each target has an `id`, a lyric `role`, and optional `nodeId`, `tags` and paint `aliases`. The catalog’s `query({roles: ["character", "ruby"], tags: ["lead"]})` returns matching indices in target order. A selected ancestor or paint alias suppresses its descendants. Repeated segments bound to one visual node keep separate identities. Pass `targets` in a query to select explicit identities in a chosen order. Call `close()` when finished.

If the editable scene already has named branches from `prepareSceneBranch`, pass them as the second argument to `engine.prepareLyricTargets({id, targets}, branches)`. Rust reads the parent edges from those snapshots. An optional `parents` map can add independently rendered cues or override an edge. Branches are read in order. The catalog remains usable after you close them.

Pass the line's catalog as `targets` to `engine.planKaraokeTransitions({entry, exit, timing, display, targets, height, row})` to obtain measured motions for its rules. Use the script height in pixels and the allocated row index. Each rule's `motion` gives the shader effect, easing rate and numeric parameters. Numeric targets index the catalog's character and ruby entries in their original order. Body and reading pivots, shared reading extents, scatter seeds and alternating row slides follow the same rules as Python's `KaraokeEffects`.

Use `engine.lyricRuleClocks(targets, {anchor, stagger})` to time each selected target. Each target supplies a `timing` array of absolute second pairs and an optional visual `delay`. The result gives the target index, interval, note duration and stagger offset for each factory call. `timing` retains repeated notes, `after_timing` anchors to the latest note end, and `enter` and `exit` give display-relative offsets. Supply a separate `source` with its own timing and delay to drive multiple targets from the same notes.

Named highlights with linear, smooth or smoother easing retain their passes in the saved scene. A local rectangle's `highlight` contains the paint `layers`, each pass's absolute `time` and horizontal `region`, and the clip's sample `window` and `fps`. Set `reverse` on a pass to sweep from the right. Setting `reset` on a layer drops earlier rounds when the next round starts. Setting `hide` releases its coverage at the end of its last pass. A custom Python rate travels as sampled rectangle keys.

Call `engine.highlightRegions(layers, {mode})` to inspect ownership at an instant. Supply each layer's current `regions` as pairs of line coordinates. Each result pairs a strip with its owning layer indices. In `union` mode overlapping layers must agree on `appearance`. The `priority` mode selects the highest priority and checks tied appearances. The `layer` mode keeps all owners in increasing priority and requires distinct priorities on overlaps. Pass `project: {body, drawing, glyphLeft, scale, owner}` to obtain the selected layer's merged glyph-local intervals. Omit `owner` and set `complement: true` to obtain the waiting paint.

When constructing many scenes from the same vector artwork in JavaScript, use `engine.packPath(contours)` once and supply the resulting `Uint8Array` as a named entry in `paths`. Other entries can use ordinary contour arrays. The Python mapping accepts the same packed path as `bytes`. Use contour arrays when saving a scene as JSON.

For repeated seeks, prepare the song once and export any half-open interval in absolute song seconds. Preparation retains the expanded tracks, masks and font outlines. You can release the input buffers and close the fonts as soon as it returns. Change the source by preparing a new scene.

```js
const song = engine.prepareSceneJson(source);
try {
  const clip = song.exportHook({start: 36, end: 44});
  const frameResources = song.resources({start: 18, end: 19});
} finally {
  song.close();
}
```

Use `engine.prepareDraws(recipe)` for a JavaScript object with fonts or pixel masks. In Python, use `with PreparedPortableScene(recipe, fonts=fonts) as song:` and call `song.export_hook(start=36, end=44)` or `song.export_resources(directory, start=18, end=19)`. Each export uses the saved source frame rate unless you override it. Sampling already performed by the template is baked into the saved scene.

Several layers can share a schedule. Set `callsFrom` to the index of an earlier motion layer and supply the new layer’s own `base`. A call with `captureAtStart: true` freezes the channels left by previous built-in motions at its start, using the receiving layer’s base. For a custom GLSL motion that supplies a CPU capture, place the resulting pose in `captured`.

For editable animations, give a motion layer a `timeline` with an optional absolute `origin` in seconds and a `clips` array. Each clip sets local `at` and positive `duration` in seconds. The compiler orders captured clips by start time, then applies clips with `compose: true` in declaration order. Each clip holds its final value by default. Set `hold: false` to release its channels. Slides, scale pulses, drift exits and curved entrances use smooth easing by default. Other motions use linear easing. Set `curve` on a clip to supply a different named easing or knots.

A clip can supply its own `motion` or a zero-based `motionRef` into `definitions.animations`. For example, the following layer interpolates from its initial placement to the target position and starts fading 350 ms later.

```js
const layer = {
  timeline: {origin: 2, clips: [
    {at: 0, duration: 0.5, motion: {type: "tween", target: {position: [80, 24]}}},
    {at: 0.35, duration: 0.2, motion: {type: "fadeOut"}}
  ]}
};
```

Built-in motion types include `tween`, `transform`, `fadeIn`, `fadeOut`, `slide`, `jump`, `scalePulse`, `driftOut`, `curveIn` and catalog `glyph` motions. A tween names only the channels it writes, with 24-bit RGB integers for fill and outline. A transform accepts optional offset, scale, rotation, opacity and pivot. Use `parentPivot: true` for a parent-space pivot. In JS, `engine.motionProgram(motion)` returns the resolved shader name, options, scalar parameters and written channels. Inline layers, nested groups and shared motion layers all use these declarations.

For a renderer that uploads its own textures, call `engine.sceneResources(recipe)` or `engine.sceneResourcesJson(source)`. The result contains the GLSL fragment source in `shader` and two row-aligned `Uint8Array` buffers. Upload `mask` as R8 and `data` as RGBA32F. Their dimensions are in `metadata.KARAMASK` and `metadata.KARADATA`. The manifest also supplies the playback window and the uniforms, controls and default values for visible material inputs.

Declared shader motions, shader paints, WGSL materials, gradients, extruded sides and keyframed rectangles travel with the scene. A material argument such as `{input: "strength", value: 0.6}` exposes a libplacebo parameter named `kara_input_strength_0`. Python motion and rectangle callbacks are sampled at the chosen `fps` during authoring. Their saved values travel alongside continuous shader motions. `Scene.to_portable` reports unsupported objects with their IDs.

## Play and seek in mpv

Load the Hook directly in mpv while editing your template:

```sh
mpv --vo=gpu-next --gpu-api=vulkan --sid=no --glsl-shader=song.hook video.mp4
```

mpv supplies each video frame's presentation timestamp (`PTS`) in seconds. A continuous Hook evaluates the scene at that timestamp, including on a backward seek. A frame-based Hook selects the corresponding frame on its export grid. The player determines which timestamps it presents.

When a paused seek lands between two video frames, mpv can display the following frame. Its reported playback position may still be the requested time. For a frame-for-frame comparison, seek to a source frame’s PTS and compare the scene at that PTS.

Open the original video on the same timeline as the lyrics. An interval Hook exported for 36–44 seconds draws only during 36–44 seconds of that video. For hosts that leave `PTS` unset, `export(fps=...)` converts sequential frame numbers to seconds. Align the first input frame to the exported `start`.

## Export a time interval

Export a slice of a song to preview a chorus quickly or to split a very large scene into smaller files:

```python
scene.export("chorus.hook", fps=60, start=36, duration=8)
```

With FFmpeg's sequential frame counter, seek the input video to the same `start` time and match the exported `fps`:

```sh
ffmpeg -init_hw_device vulkan=vk -ss 36 -i video.mp4 -t 8 \
  -vf 'fps=60,libplacebo=custom_shader_path=chorus.hook' \
  -c:v libx264 -pix_fmt yuv420p -c:a aac chorus.mp4
```

`start` and `duration` are song seconds. The window includes its start and ends at `start + duration`, or at the end of the scene if duration is omitted.

## Continuous-time export

The default export evaluates the scene at the presentation timestamp supplied by the host, in absolute song seconds. Export accepts any nonnegative start time within the supported clock range. The same resources can be drawn at 60 Hz, 120 Hz, or at a seek target between video frames.

```python
scene.export("chorus-timed.hook", start=36.003, duration=8)
scene.export_resources("chorus-resources", start=36.003, duration=8)
scene.preview("chorus.html", start=36.003, duration=8)
```

For FFmpeg hosts that supply only sequential frame counts, set `fps` to the constant rate of the input at the filter and align its first frame to the requested start. That rate converts the frame count into seconds. The animation curves and lifetime transitions are evaluated on the resulting timestamps.

A continuous resource folder contains the WebGL scene shader, the mask and draw-data textures, and a Vulkan GLSL vertex shader and fragment wrapper. Its manifest gives the half-open interval and the Vulkan layout version. All wrappers share the same draw records and shader logic. Boundaries use float32 song seconds. If distinct authored values round to one GPU timestamp, they take effect at that timestamp in authored order.

Portable combinations of built-in motions, GLSL motion and Naga-translated WGSL materials can run on the GPU. With export() and export_resources(), opaque Python affine, opacity and drawing rectangle callbacks are sampled locally at fps. For Python callbacks, `scene.prepare_live_hook().export_frame(directory, time=seconds)` evaluates one instant in the producer process and returns shader resources for that instant. Reuse the prepared hook across queries and give each result a fresh directory. The producer shares raster coverage across those queries. Path deformation and normal rectangle clips on drawings and groups use their original callbacks. Send the same time to the shader. Delivery time for these queries includes any new masks and the updated resource upload.

A drawing or group can follow another object's world position, scale, skew, rotation or opacity. `Scene.export()` and `Scene.to_portable()` capture the referenced world pose at the export frame rate and at declared motion boundaries. Children keep their own continuous local motions. A delayed follow samples the target at the shifted time, clamped to the target lifetime. A Python `ReferenceFunction` supplies its samples during authoring. Built-in `FollowObject` relationships over supported motion layers remain editable in the saved scene.

In a portable recipe a `motionLayers` entry can declare `world: {nodes, window: [start, end], fps}`. The last node supplies the world pose. Every node has a `lifetime` and a `layer` index into earlier motion layers. Its optional `parent` and `follow.target` are indices of earlier nodes within this same list. For example, `follow: {target: 0, delay: 0.2, offset: [10, 0]}` copies the target's world position from 200 ms earlier and adds ten script pixels on the screen x-axis. Set `channels` on the follow to select additional channels and `opacityFactor` to scale the copied opacity. Use `engine.sampleTimes(start, end, fps, breakpoints)` to get the same ordered song-clock ticks and explicit boundaries for a JavaScript callback. The exporter follows dependencies from the last node and collects boundaries within the requested time window, including boundaries shifted into it by a delay. Each node's propagated boundary grid and each frame's distinct dependency samples are limited to 250,000, with two additional grid endpoints allowed.

For a callback with its own declared times, `engine.worldBreakpoints(nodes, [start, end])` returns the sorted, unique boundaries of the last node, including both window endpoints if declared. Supply each node's local `breakpoints` array and optional `parent` and `follow: {target, delay}`. Python exposes the same query through `scene.evaluator().breakpoints(object_id, window=(start, end))`. Omit the window to inspect every declared boundary.

## Supported effects and limits

The Hook shader draws text and static paths in layer order with affine transforms, opacity, normal rectangle clips, fill and outline `LinearGradient` ramps (up to 16 stops), feathered wipes, soft scanlines, blended glows, 3D `Extrusion`, custom `ShaderMotion`, and WGSL `MaterialEffect`. See [Colour and materials](../guides/materials.md), [Animation and timing](../guides/animation.md), and [Shapes, clips and masks](../guides/geometry.md) to author those effects.

How the Hook handles common karaoke features:

- **Wipes and color bands** share glyph coverage across adjacent draws with matching geometry and motion. In a soft scanline, an opaque centre can require its own border mask. The translucent strips on either side still share one coverage pass per side.
- **Animations and easings**: static draws persist until changed. Linear rectangle keyframes interpolate on the GPU. Isolated `FadeIn`, `FadeOut`, `ScalePulse`, `Slide`, `Jump`, single-easing `DriftOut`, and `Tween` over `position`, `scale`, or `opacity` export directly with `linear_rate`, `smooth_rate`, `smoother_rate`, `ease_in`, `ease_out`, `ease_in_out`, or a `ProgressCurve` (including `ProgressCurve.cubic_bezier(0.17, 0.17, 0, 1).at` with control values in 0..1).
- **Outlines and fades**: fixed outlines stay in script pixels while scaling unless you set `scale_border=True`. Fading outlined text switches masks automatically so the border does not bleed through the face.
- **Group clips**: normal screen-space `RectangleClip` masks on an `ObjectGroup` (static or `RectangleKeyframes` on the group's clock) intersect every child clip, including lyric color layers and extrusion sides.


The Hook exporter rejects `AssDialogue` records, vector clips, inverse clips, group-local clips, deformed paths (`PathObject.deform`) and unsupported animation channels or combinations. Each failure raises `SceneCompileError` with the object ID and timestamp.

To keep playback smooth, Hook export enforces hard resource limits:

| Limit | Maximum | If exceeded |
| --- | --- | --- |
| Opaque Python callback samples | 250,000 per window and callback | Shorten the window or supply a portable motion. |
| Continuous interval | `0 ≤ start < end ≤ 10,000,000` seconds | Choose endpoints that remain distinct after rounding to float32. |
| Gradient stops | `16` per ramp | Reduce stops on fill or outline. |
| Single coverage mask width | `2,048` px | Split or reduce object size. |
| Coverage atlas (`KARAMASK`) | `2,048 × 8,192` px | Export a shorter interval. |
| Data texture (`KARADATA`) | `2,048 × 8,192` `rgba32f` (67,108,864 floats, texel-aligned above 2²⁴) | Export a shorter interval. |
| Candidate planes per 64 × 64 px tile | `1,024` | Reuse masks or tighten motion bounds. |
| Per-frame pixel checks | `128 × min(scene area, 1920 × 1080)` | Reduce overlapping planes or split effects. |
| File size (`max_bytes`) | Optional positive integer | Checked before replacing the destination file. |

> [!TIP]
> Continuous export includes the draw in every tile when it cannot bound the motion between timestamps. Such motions can increase the candidate count, so check their rendering cost on the target GPU.

Because `.hook` files store textures as hexadecimal text, long or complex songs can produce large files. Compress `.hook` files for transfer and extract them before rendering.

## Repeated window exports

For a local browser player, call [`scene.preview()`](README.md#preview-live-in-a-browser). Custom preview hosts that scrub across a song can prepare the scene once and export multiple time windows without re-measuring glyphs:

```python
prepared = scene.prepare_hook()
defaults = prepared.material_inputs()
prepared.export_resources("preview-window", start=36.003, duration=8)
```

`prepared.material_inputs()` lists every named `PaintInput` default across the whole scene, including inputs that first appear later in the song. `prepared.export_resources` writes binary `.bin` textures, `textures.json`, and `scene.frag` to a new directory while reusing the resolved hierarchy and glyph cache across requests, including backward seeks. Preview hosts can update `PaintInput` uniforms declared in `textures.json` without re-exporting.

Create a new `PreparedHook` whenever you modify the `Scene`.

## Next steps

- [Preview and export](README.md)
- [Colour and materials](../guides/materials.md)
- [Animation and timing](../guides/animation.md)
- [Troubleshooting](troubleshooting.md)
