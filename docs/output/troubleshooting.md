# Troubleshooting

Reproduce the problem on one short phrase. Keep the input, font, target resolution and playback timestamp fixed while changing one setting.

## Installation and imports

| Symptom | Fix |
| --- | --- |
| Unknown public import | Confirm your installed `kara-templater` version matches these docs, and check the [API reference](../reference/README.md) for current symbol names. |
| `No module named examples` or `tools` | `examples` and `tools` only exist in a repository checkout. Standalone templates import only `kara_templater`. |
| Native extension fails to load | Install the matching wheel for your Python version and platform along with required native runtime libraries. See [Development setup](../contributing/setup.md). |

## Lyric input and tracks

If a track is empty, check the selected style or actor in `document.events` and check for positive karaoke timing. If a line appears twice, inspect overlapping filters and any subtitle already enabled in the host. A cue needs both a marker and a matching preset.

## Layout and fonts

Check `scene.layout()["conflicts"]` when two singers cover each other. Match the scene to the document dimensions and give simultaneous voices separate regions. If one reading is missing, resolve its character with [the font tools](../guides/fonts.md) and pass the right collection index to the Wasm host.

## Animation and timing

Compare the first sung note and a late note. A constant error suggests an offset. An error that grows with time suggests an incorrect frame-number fallback. Check ASS centiseconds, scene seconds, CLI fade milliseconds and the frame rate used by the host.

## Shader preview and playback

A static preview needs the worker, Wasm binary, font bytes and a WebGL 2 context. Check the browser network panel for a missing resource under the deployed base path. For FFmpeg, test the libplacebo filter with a simple Hook first. For a sharp boundary in a soft glow, check both glow colours have the same border and positive blur.

## Standard ASS output

If a player displays two copies, disable its ASS subtitle track while previewing the rendered Hook. For selectable subtitles, test the original ASS on its own with the same font files, script resolution and aspect ratio. See [Deliver timed ASS alongside a Hook](ass.md) for the mpv style and colour settings.

## Next steps

- [Import timed lyrics](../guides/documents.md)
- [Choose and register fonts](../guides/fonts.md)
- [Play and render a Hook](hook.md)
