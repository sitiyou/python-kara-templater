# Preview and export

ASS supplies the lyrics and their timing. Export the composed scene as a Hook or as separate rendering resources.

## How the scene shader is built

Naga validates WGSL materials and motion. The shared Rust compiler packages the translated shaders with the glyph masks, resource tables and timing data. A static site can ship this compiler as Wasm. The documentation site prefers WebGPU and uses WebGL 2 when WebGPU is unavailable.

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
- [Troubleshooting](troubleshooting.md)
