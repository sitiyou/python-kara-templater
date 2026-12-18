# Troubleshooting

Reproduce the problem on one short phrase. Keep the input, font, target resolution and playback timestamp fixed while changing one setting.

## Installation and imports

| Symptom | Fix |
| --- | --- |
| Unknown public import | Confirm your installed `kara-templater` version matches these docs, and check the [API reference](../reference/README.md) for current symbol names. |
| `No module named examples` or `tools` | `examples` and `tools` only exist in a repository checkout. Standalone templates import only `kara_templater`. |
| Native extension fails to load | Install the wheel for your platform in a fresh virtual environment. For an editable source build, follow the [native rebuild instructions](../contributing/setup.md). |

## Lyric input and tracks

If a track is empty, check the selected style or actor in `document.events` and check for positive karaoke timing. If a line appears twice, inspect overlapping filters and any subtitle already enabled in the host. A cue needs both a marker and a matching preset.

## Layout and fonts

Check `scene.layout().conflicts` when two singers cover each other. Match the scene to the document dimensions and give simultaneous voices separate regions. If one reading is missing, resolve its character with [the font tools](../guides/fonts.md) and pass the right collection index to the Wasm host.

## Animation and timing

Compare the first sung note and a late note. A constant error suggests an offset. An error that grows with time suggests an incorrect frame-number fallback. Check ASS centiseconds, scene seconds, CLI fade milliseconds and the frame rate used by the host.

## Shader preview and playback

A static preview needs the worker, Wasm binary, font bytes and a WebGPU or WebGL 2 context. To isolate a driver issue, add `?renderer=webgl2` to the page URL (or `&renderer=webgl2` after an existing query). Check the browser network panel for a missing resource under the deployed base path. For FFmpeg, test the libplacebo filter with a simple Hook first. For a sharp boundary in a soft glow, check both glow colours have the same border and positive blur.

If the lyrics appear twice, check whether the player is also showing the source ASS subtitle track. Disable that track when previewing the Hook.

`coverage atlas capacity exceeded` means a coverage mask could not fit in the
shared 2048×8192 px texture. Large glyphs, thick strokes, and separate waiting
and sung glows can produce many large masks. Try reducing the size, stroke
width, or blur radius. The error gives the mask dimensions and the number of
unique masks already packed. For an invalid mask, use the reported draw and
layer to locate malformed coverage data.

## Next steps

- [Import timed lyrics](../guides/documents.md)
- [Choose and register fonts](../guides/fonts.md)
- [Play and render a Hook](hook.md)
