# Play and render a Hook

A standalone Hook bundles the shader, timing data and glyph coverage. Once compiled, it can travel with the video without installing the author’s fonts on the playback machine.

Text sizes in portable scenes use canvas pixels per em for body text, ruby and standalone text.

## Export and render with FFmpeg

```sh
python -m kara_templater examples/karaoke.ass build/song.hook --fps 60
ffmpeg -init_hw_device vulkan=vk -filter_hw_device vk -i video.mp4 \
  -vf 'fps=60,format=rgba,hwupload,libplacebo=custom_shader_path=build/song.hook:format=rgba,hwdownload,format=rgba' \
  -c:v libx264 -pix_fmt yuv420p -c:a aac build/karaoke.mp4
```

The example forces a 60 fps constant-rate timeline, so the frame-number fallback and the video agree. To retain a different constant rate, use the matching `--fps` and filter rate. FFmpeg needs its libplacebo filter and a working Vulkan device.

A high estimated rendering cost produces a warning with the peak timestamp. Export still writes the Hook. Check that passage at the intended resolution and on the playback device to judge its actual speed.

`Scene(overlay=True)` lets a transparent compositor render only the occupied part of the canvas at native resolution. The Hook exposes `OVERLAY_*` parameters when there is an occupied subregion. A compositor that uses this region supplies the full canvas size. Use `PreparedScene.export_hook(overlay=...)` to override the setting for one window. This export option is independent of the [overlay track role](../guides/tracks.md), which controls layout.

## Compile in a browser

Save the scene and its resolved fonts on desktop, including each face index for a collection. The following code continues from the scene in the [quickstart](../getting-started.md).

```python
import json
from pathlib import Path
from shutil import copyfile
from kara_templater import wasm_assets_dir

out = Path("build/player")
out.mkdir(parents=True, exist_ok=True)
payload, faces = scene.export_portable()
fonts = []
for i, face in enumerate(faces):
    name = f"face-{i}.bin"
    (out / name).write_bytes(face.data)
    fonts.append({"url": name, "index": face.index})
(out / "song.json").write_text(json.dumps({"scene": payload, "fonts": fonts}), encoding="utf-8")
for name in ("wrapper.mjs", "kara_core.wasm"):
    copyfile(wasm_assets_dir() / name, out / name)
```

To redistribute the module and wrapper with their license notices, use the [standalone Wasm bundle](../contributing/setup.md#build-the-webassembly-bundle). Serve the player directory over HTTP. In a JavaScript module at the same location, load the Wasm engine and compile the Hook. A browser preview calls `core.sceneResources(scene, faces)` for shader and texture bytes. The [gallery worker](../../site/src/lib/compiler.worker.js) shows the rendering-resource path.

```js
import {loadCore} from "./wrapper.mjs";

const bytes = async url => (await fetch(url)).arrayBuffer();
const core = await loadCore(await bytes("./kara_core.wasm"));
const {scene, fonts} = await (await fetch("./song.json")).json();
const faces = [];
try {
  for (const {url, index} of fonts) faces.push(new core.FontFace(await bytes(url), index));
  const hook = core.exportDraws(scene, faces);
  console.log(hook.byteLength);
} finally {
  for (const face of faces) face.close();
}
```

The Wasm binding logs rendering-cost warnings to the console. Pass `{onWarning: displayMessage}` as the second argument to `loadCore` to show the warning in your player.

### Edit a track in JavaScript

Portable scene JSON uses `schemaVersion: 1` and camelCase field names. Use
`Scene.export_portable()` to write the scene and load it with the matching
Wasm build. If you construct a scene object in JavaScript, include
`schemaVersion: 1` at its root.

Before calling `exportDraws`, edit a portable track’s `layout.track` options or its `output` paint. This example exports a new Hook using the loaded faces.

```js
// Inside the try block above, while the font faces are open.
const track = scene.draws.find(draw => draw.track).track;
track.layout.track.rows = 2;
track.output.highlight = {type: "wipe", color: 0x68D8FF00, feather: 5};
const revised = core.exportDraws(scene, faces);
```

Packed colours use `0xRRGGBBAA`, with ASS transparency in the low byte. Python’s `Color.to_u32()` performs this conversion.

#### Rows and handoffs

Tracks alternate two rows by default. Set `layout.track.rows`, `anchor`, `align` or `rowStep` to change row placement. Use `resetOnChapter: false` to continue alternating across chapters and `centerUnpairedLastLine: false` to keep ordinary alignment for an unpaired chapter-ending line. In `linePlacements`, map source IDs to `{kind: "row", row, align}` to stay in the track's rows, or `{kind: "solo", anchor, align, region}` for independent placement. Solo lines do not advance the row cycle.

Use `{kind: "row", startSection: true}` to restart the row cycle at a line. `rowContinuity` applies within each section; set `rowContinuity: {holdUnpairedRows: false}` to let rows left from a previous set use their ordinary tails at the end of the section.

For an independent sweep, add an entry to `output.wipes` with a lyric `span`, a scene-second `time` pair, a packed `color`, and a `target` of `"fill"` or `"outline"`. [Independent lyric wipes](../guides/effects.md#sweep-the-same-line-on-independent-clocks)

#### Entry, exit and note ornaments

Use `layout.track.transitions` to schedule entrances and exits against each line’s display window. Both ends accept `none`, `fade`, `rise`, `char_fade`, `char_drip` and `spin_flip`. Choose `slide_in` or `slide_out` for horizontal motion that changes direction after the first row. Entrances also support `tilt_pop`, `wave_in` and `tracking_in`. Use `utopia` at either end for a baseline pivot and a departure timed to each lyric unit. Choose `scatter_out` for seeded outward motion or `converge_out` to bring characters together. `glow_in` and `glow_out` spread horizontal copies of each body glyph. `stretch_in` and `stretch_out` widen the glyph and its five contour bands. Set `output.shine` to color these decorations. The optional integer `seed` defaults to zero. Character effects apply to horizontal text. With `entryUnit: "character"` or `exitUnit: "character"`, reading glyphs animate individually. The preset groups readings with their host. Set `entryDuration` and `exitDuration` in seconds for line fades. For example, pass `{size: 100, track: {transitions: {entry: "tilt_pop", exit: "spin_flip"}}}` as the layout options.

Use `entry: "write"` and `exit: "unwrite"` to trace and fill each glyph on entry, then erase from the last glyph on exit. These two phases also support vertical lyrics. Set their lengths with `entryDuration` and `exitDuration` in seconds.

On a horizontal wipe track, set `exitTiming: {lag: 1, at: "complete", delay: 0, tailStep: 0.18}` to trigger each exit when the next glyph finishes its fill sweep. Set `exitDuration` in seconds per glyph. See [post-sweep timing](../guides/effects.md#start-each-exit-on-a-sweep-crossing).

Set `entry.cycle` to a list of operations. These four slide offsets use body ems and cycle across lyric units with their readings.

```json
{"entry": {"cycle": [
  {"type": "slide", "offset": [-0.6, 0], "curve": "smooth"},
  {"type": "slide", "offset": [0, -0.85], "curve": "smooth"},
  {"type": "slide", "offset": [0, 0.85], "curve": "smooth"},
  {"type": "slide", "offset": [0.6, 0], "curve": "smooth"}
]}, "entryDuration": 0.48}
```

Set `entryByLine` or `exitByLine` to a mapping from source line ID to phase. A phase accepts `target` (`both`, `body`, or `ruby`) and fractional `stagger`. A `{"type":"motion","motion":…}` operation uses normalized phase time.

Each rule in `output.effects` contains a `span`. Select by `line`, `chapter`, `phrase`, one-based `occurrence` or `"all"`, and a half-open `bounds` pair within the phrase. Use `reading` and `readingOccurrence` to narrow the owned readings. A rule can set `sungFill`, `sungOutline`, `motion`, `material`, or `fragments`. `binding` names a rule for later `mode: "replace"` or `"remove"` operations. `relativeTo` supplies a second selection for the singing clock.

Use `output.replacements` for timed edits. Each entry supplies `span`, `text`, `at`, `offset`, and `layout`; optional fields include `duration`, `relativeTo`, `motion` and `brush`. A group’s `anchor` references a span in a sibling track. Set its `target` and zero-based `cell` to choose the glyph, and optionally set `detachAt` in scene seconds. [Authoring examples and timing semantics](../guides/effects.md)

Use `layout.track.particles` for ornaments at note onsets. For example, `{particles: {kind: "twinkle", size: 0.3, colors: [0xFFCC5500]}}` emits stars at each body glyph. Supported kinds are `ripple`, `note`, `petal`, `snow`, `snow_solid`, `twinkle` and `twinkle_classic`. Size is a fraction of the glyph em and defaults to 0.4. Omit `colors` to use the sung text color. Set `rate` in particles per second to override the default count per note. Rings keep their fixed stagger. Entrances and exits also support `sparkle`, `ripple`, `note`, `petal`, `snow` and `snow_solid`. Use `assemble_in` or `dissolve_out` for fragments. The `layout.track.particles.maxParticles` limit covers all bursts on one line and defaults to 512.

Set `layout.track.transitions.fit: "preserve"` to require the authored entrance and exit durations. They can shrink by default. `layout.track.tail` requests display padding and `layout.track.particles.reserveLifetime` reserves the full duration of note-triggered particles.

#### Cue geometry and timing

Define a preset in `layout.track.cues`, then bind it by lyric line ID in `layout.track.lineCues`. For example, set `cues: {bars: {type: "bars"}}` and `lineCues: {"verse-1": [{id: "intro", preset: "bars", placement: "inline"}]}`. Add a chapter count-in with `layout.track.chapterCue: {preset: {type: "wipe"}, placement: "inline"}`. At a chapter opening with both cues, the chapter countdown leads into the line countdown. The chapter cue is skipped if there is only enough time for the line cue. See [Count-in timing](../guides/text-and-cues.md) for steps, tempo, placement and `endOffset`. Set `keepSpace: false` on a preset to close its inline gap when the cue ends. The `signal` and `wipe` presets accept `shape: "custom"` and a registered path name in `path`. Set `before`, `after` or `outlineColor` with packed 0xRRGGBBAA colors, where AA is ASS transparency. Set `reverseTiming: true` on the layout to assign timing windows in reverse body order and hide that line’s readings.

Use `type: "text"` for measured labels centered within a shared box. It displays 3, 2, 1 by default. Set `labels` to supply a string for each step, `fontSize` in script pixels, or `fonts` to index the track’s body font stack. Use `type: "wipe"` to sweep one or more icons. Set `progress: "stepped"` to advance at each step’s start, or pass local seconds and normalized positions in `front: [[0, 0], [0.5, 1], [1, 0]]`. Two keys at the same time create a jump.

Use `stepDurationHint` for the preferred step length in seconds. Use
`type: "stepWipe"` to draw a registered `path` one stroke per step.

#### Custom guide symbols

A `guideSymbols` entry replaces a single body character with your vector path while preserving its lyric timing and any reading. Supply `{path: contours, advance: 0.8}` for that character. The path coordinates are relative to the baseline, with positive y pointing down. One unit equals the body font size unless you supply `size` in script pixels. The marker itself needs no font coverage.

#### Wipes, glow and gradients

The wipe follows the horizontal reading direction and flips for reversed timing. Set `output.highlight.reverse` to choose its final direction explicitly. Set `feather` in the highlight options for a soft horizontal front measured in script pixels. Readings inherit that width unless you supply `rubyFeather`. Use `frontColor` for a colored leading edge. Both switches and wipes accept `outlineColor` and `rubyOutlineColor` for sung text.

A wipe can pulse each horizontal glyph around its baseline. Add `pulse: "utopia"` to the highlight options. Add `scanline: {color: 0xFFDCF000, width: 10, softness: 5}` to draw a luminous band across the timed glyphs. Width and softness use script pixels and default to sizes proportional to the canvas height. Set `softness: 0` for a hard edge. A scanline accepts a strength from 0 to 1 and `readingOnly: true` to limit the band to the readings of fully annotated units. Use `pulse: "zoom"` for a pulse around the glyph center with up to 0.30 seconds of release. The next note on that glyph can shorten the release. Optional `curveLevel` ranges from 0 to 5.

Use `secondaryOutline: {color, width}` for a second hard outline and `glow: {color, border, blur, opacity}` for a separate halo. Width, border and blur use script pixels. Set `afterSecondaryOutline` and `afterGlow` to change these paints on a sung note. A wipe blends the halo colors across its moving edge when both states use the same positive blur and border width. Set `blendGlow: false` for a sharp transition.

Set `gradient` for the waiting lyric face or `afterGradient` for the sung face. Each accepts RGB triples such as `{colors: [[164, 241, 255], [88, 200, 244]]}`. The default vertical ramp spans each glyph. Use `axis: "x"` for a ramp across the body text and its readings. Optional `positions` give each color a fraction of that span. The `channel` can be `fill`, `outline` or `both`. Add `units: [{text: "論理", reading: "いみ"}]` to paint only matching lyric units and their readings. Omitting the reading matches the body text alone.

## Play and seek in mpv

```sh
mpv --vo=gpu-next --sid=no --glsl-shader=build/song.hook video.mp4
```

Use the same source timeline as the lyrics. A host providing presentation timestamps evaluates the shader at each displayed frame. When a paused seek falls between frames, compare at the actual displayed frame’s timestamp. Disabling the embedded subtitle avoids displaying a second copy.

## Export a time interval

```python
from pathlib import Path
with scene.prepare() as prepared:
    for index, (start, end) in enumerate([(0, 2), (2, 4)]):
        Path(f"build/window-{index}.hook").write_bytes(prepared.export_hook(start=start, end=end))
```

The end argument is an absolute stop time. A window on the chorus keeps the song clock. Pass the start and end of the section and check it against the same timestamps in the original video.

## Continuous-time export

The compiler stores the geometry and motion timing. A 0.35-second path morph has the same endpoints at 30 and 60 fps. The renderer evaluates intermediate poses at the frames it presents. `Scene(fps=...)` sets the fallback for a renderer that supplies only frame numbers.

## Supported effects and limits

Set `max_bytes` on a Hook export to cap its packaged size. For a large song compare the same short window with and without the heaviest ornament. Font coverage and the number of overlapping draws matter independently of the duration of a hold.

## Repeated window exports

Prepare once for several window exports. The context manager releases the native resources after the last window. In a browser, reuse `new core.PreparedScene(scene, faces)`, call `compile({start, end})` per window and `close()` when finished. Keep the face handles until the scene is closed. [Prepared preview example](../../examples/prepared_preview.py)

## Next steps

- [Preview and export](README.md)
- [Troubleshooting](troubleshooting.md)
