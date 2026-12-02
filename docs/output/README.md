# Preview and export

Choose the output by where the scene will be shown. An exported Hook runs over video. The gallery player runs entirely in the browser from static assets.

## How the scene shader is built

Naga validates WGSL materials and motion. The shared Rust compiler packages the translated shaders with the glyph masks, resource tables and timing data. A static site can ship this compiler as Wasm. WebGL 2 draws the resulting preview.

| Goal | Entry point |
| --- | --- |
| Play over a video or encode it | `scene.export("build/song.hook")` |
| Get unpacked shaders and textures | `scene.export_resources("build/resources")` |
| Edit in a browser host | `scene.export_portable()` and a Wasm compiler |
| Preview several intervals | `with scene.prepare() as prepared:` |

## Preview live in a browser

Try a gallery effect, pause on a syllable and drag the time slider through its attack. The editable ribbon exposes named material controls. The full walkthrough for compiling your own scene and loading its fonts is in [Play and render a Hook](hook.md).

## Play or render right away

```sh
python -m kara_templater examples/karaoke.ass build/song.hook
mpv --vo=gpu-next --sid=no --glsl-shader=build/song.hook video.mp4
```

Use FFmpeg for a regular video that can be viewed in another player. To retain selectable text alongside a rendered overlay, keep the timed source ASS as a separate track.

## Next steps

- [Play and render a Hook](hook.md)
- [Deliver timed ASS](ass.md)
- [Troubleshooting](troubleshooting.md)
